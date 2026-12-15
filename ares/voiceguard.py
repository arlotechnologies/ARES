"""Clear hearing and owner-only voice, both on this laptop.

- Noise filtering (on by default): GTCRN, a 0.5 MB speech-enhancement model, removes traffic, fans and
  chatter from each sentence before it is transcribed. faster-whisper's built-in voice detector then
  drops anything that is not speech.
- Owner-only voice (optional, off by default): CAM++, a 30 MB speaker-recognition model, turns a voice
  into a 512-number voiceprint. The owner records three short sentences once; afterwards ARES only acts
  on sentences whose voiceprint is close enough to the owner's. The voiceprint stays in the ARES folder.

Both run through sherpa-onnx (Apache-2.0). Models are downloaded on demand into <LOCALAPPDATA>/ARES/voices.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

from .config import home

RATE = 16000
GUARD_FILES = {   # official sherpa-onnx releases; exact sizes let the download be checked
    "gtcrn_simple.onnx": ("https://github.com/k2-fsa/sherpa-onnx/releases/download/speech-enhancement-models/gtcrn_simple.onnx", 535638),
    "campplus_en_voxceleb.onnx": ("https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx", 29596979),
}
ENROLL_SAMPLES = 3
ENROLL_LINES = ("ARES, what time is it?", "ARES, open my documents folder.", "ARES, remind me in ten minutes.")


def models_dir() -> Path:
    from .voice import voices_dir
    return voices_dir()


def _have(name: str) -> bool:
    path = models_dir() / name
    return path.exists() and path.stat().st_size == GUARD_FILES[name][1]


def ready() -> bool:
    """sherpa-onnx is installed and both models are present."""
    try:
        import sherpa_onnx  # noqa: F401
    except Exception:
        return False
    return all(_have(name) for name in GUARD_FILES)


class Guard:
    def __init__(self, cfg):
        self.cfg = cfg
        self._lock = threading.Lock()
        self._denoiser = None
        self._extractor = None
        self.samples: list = []           # owner sentences collected while enrolling
        self.enrolling = False

    # ------------------------------------------------------------ settings
    @property
    def settings(self) -> dict:
        voice = self.cfg["voice"]
        return {"noise_filter": bool(voice.get("noise_filter", True)), "owner_only": bool(voice.get("owner_only", False)),
                "threshold": float(voice.get("owner_threshold", 0.55)), "stt_online": bool(voice.get("stt_online", True))}

    def set(self, noise_filter: bool | None = None, owner_only: bool | None = None, threshold: float | None = None,
            stt_online: bool | None = None) -> None:
        voice = self.cfg["voice"]
        if stt_online is not None:
            voice["stt_online"] = bool(stt_online)
        if threshold is not None:
            voice["owner_threshold"] = min(0.8, max(0.4, float(threshold)))
        if noise_filter is not None:
            voice["noise_filter"] = bool(noise_filter)
        if owner_only is not None:
            if owner_only and not self.enrolled():
                raise ValueError("Teach ARES your voice first.")
            voice["owner_only"] = bool(owner_only)
        self.cfg.save()

    # ------------------------------------------------------------ models
    def _load(self):
        import sherpa_onnx as so
        with self._lock:
            if self._denoiser is None and _have("gtcrn_simple.onnx"):
                model = so.OfflineSpeechDenoiserModelConfig(
                    gtcrn=so.OfflineSpeechDenoiserGtcrnModelConfig(model=str(models_dir() / "gtcrn_simple.onnx")), num_threads=2)
                self._denoiser = so.OfflineSpeechDenoiser(so.OfflineSpeechDenoiserConfig(model=model))
            if self._extractor is None and _have("campplus_en_voxceleb.onnx"):
                self._extractor = so.SpeakerEmbeddingExtractor(so.SpeakerEmbeddingExtractorConfig(
                    model=str(models_dir() / "campplus_en_voxceleb.onnx"), num_threads=2))

    def clean(self, audio):
        """Remove background noise from one sentence (16 kHz float32). Returns the audio unchanged if unavailable."""
        if not self.settings["noise_filter"] or not _have("gtcrn_simple.onnx"):
            return audio
        import numpy as np
        try:
            self._load()
        except ImportError:
            return audio
        if self._denoiser is None:
            return audio
        out = self._denoiser.run(audio, RATE)
        return np.asarray(out.samples, dtype=np.float32)

    def embed(self, audio):
        import numpy as np
        self._load()
        if self._extractor is None:
            raise RuntimeError("The voice recognition model is not downloaded.")
        stream = self._extractor.create_stream()
        stream.accept_waveform(RATE, audio)
        stream.input_finished()
        vector = np.asarray(self._extractor.compute(stream), dtype=np.float32)
        return vector / (np.linalg.norm(vector) or 1.0)

    # ------------------------------------------------------------ the owner's voiceprint
    @staticmethod
    def _print_path() -> Path:
        return home() / "voiceprint.json"

    def enrolled(self) -> bool:
        return self._print_path().exists()

    def forget(self) -> None:
        self._print_path().unlink(missing_ok=True)
        self.cfg["voice"]["owner_only"] = False
        self.cfg.save()

    def start_enrolment(self) -> None:
        if not ready():
            raise ValueError("Download the voice models first.")
        self.samples, self.enrolling = [], True

    def add_sample(self, audio) -> int:
        """Add one sentence while enrolling. Returns how many are still needed (0 = saved)."""
        if len(audio) < RATE * 1.0:
            return ENROLL_SAMPLES - len(self.samples)       # too short to learn from: ask again
        self.samples.append(self.embed(audio))
        if len(self.samples) < ENROLL_SAMPLES:
            return ENROLL_SAMPLES - len(self.samples)
        import numpy as np
        mean = np.mean(self.samples, axis=0)
        mean = mean / (np.linalg.norm(mean) or 1.0)
        self._print_path().write_text(json.dumps({"model": "campplus_en_voxceleb", "vector": [round(float(v), 6) for v in mean]}),
                                      encoding="utf-8")
        self.samples, self.enrolling = [], False
        return 0

    def similarity(self, audio) -> float:
        import numpy as np
        stored = np.asarray(json.loads(self._print_path().read_text(encoding="utf-8"))["vector"], dtype=np.float32)
        return float(np.dot(self.embed(audio), stored))

    def is_owner(self, audio) -> tuple[bool, float]:
        """Owner-only check. When the feature is off (or not set up) everyone is accepted."""
        settings = self.settings
        if not settings["owner_only"] or not self.enrolled() or not ready():
            return True, 1.0
        score = self.similarity(audio)
        return score >= settings["threshold"], score
