"""What this computer can run: hardware check, model recommendation, Ollama engine, voices.

Used by the setup screen so ARES fits itself to whatever laptop it is installed on.
"""
from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from . import winutil

# Model tiers, smallest first. Sizes are the download sizes Ollama reports, rounded.
# need_ram is the total RAM we want before recommending the tier on a CPU-only machine;
# need_vram lets a graphics card with that much memory qualify instead.
TIERS = [
    {"model": "qwen3:1.7b", "label": "Light", "size_gb": 1.4, "need_ram": 6, "need_vram": 2,
     "note": "Fastest. Good for simple commands on small laptops."},
    {"model": "qwen3:4b", "label": "Balanced", "size_gb": 2.5, "need_ram": 12, "need_vram": 4,
     "note": "The default. Understands most everyday requests."},
    {"model": "qwen3:8b", "label": "Strong", "size_gb": 5.2, "need_ram": 24, "need_vram": 8,
     "note": "Better reasoning. Slow without a graphics card."},
    {"model": "qwen3:14b", "label": "Powerful", "size_gb": 9.3, "need_ram": 48, "need_vram": 12,
     "note": "For desktops with a strong graphics card."},
]

_hardware: dict | None = None


def _ram_gb() -> float:
    if not winutil.IS_WIN:
        return 0.0

    class Status(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32),
                    ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64)]

    status = Status()
    status.dwLength = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return round(status.ullTotalPhys / 2**30, 1)


def _cpu_name() -> str:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
    except Exception:
        return platform.processor() or "Unknown processor"


def _gpus() -> list[dict]:
    """Graphics cards and their dedicated memory (read from the registry, where 64-bit sizes live)."""
    script = r"""
$out = @()
Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}' -ErrorAction SilentlyContinue | ForEach-Object {
  $p = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue
  if ($p.DriverDesc) {
    $mem = 0
    if ($p.'HardwareInformation.qwMemorySize') { $mem = [uint64]$p.'HardwareInformation.qwMemorySize' }
    $out += [pscustomobject]@{ name = $p.DriverDesc; vram = [math]::Round($mem / 1GB, 1) }
  }
}
$out | ConvertTo-Json -Compress
"""
    try:
        raw = winutil.ps(script.replace("-ErrorAction SilentlyContinue", "-ErrorAction Ignore"), timeout=20)
        data = json.loads(raw) if raw else []
    except (winutil.WinError, ValueError):
        return []
    if isinstance(data, dict):
        data = [data]
    seen, out = set(), []
    for item in data:
        name = str(item.get("name", "")).strip()
        if name and name not in seen:
            seen.add(name)
            out.append({"name": name, "vram_gb": float(item.get("vram") or 0)})
    return out


def hardware(refresh: bool = False) -> dict:
    global _hardware
    if _hardware is None or refresh:
        gpus = _gpus() if winutil.IS_WIN else []
        # Integrated graphics share system RAM, so only count a card with its own memory.
        dedicated = max((g["vram_gb"] for g in gpus
                         if not any(w in g["name"].lower() for w in ("intel", "basic", "virtual"))), default=0.0)
        _hardware = {
            "cpu": _cpu_name(),
            "cores": os.cpu_count() or 1,
            "ram_gb": _ram_gb(),
            "gpus": gpus,
            "vram_gb": dedicated,
            "os": f"{platform.system()} {platform.release()}",
        }
    info = dict(_hardware)
    try:
        info["free_disk_gb"] = round(shutil.disk_usage(Path.home()).free / 2**30, 1)
    except OSError:
        info["free_disk_gb"] = 0.0
    return info


def recommend(info: dict) -> dict:
    """The biggest tier this machine should run comfortably, and why."""
    pick = TIERS[0]
    for tier in TIERS:
        if info["ram_gb"] >= tier["need_ram"] or info["vram_gb"] >= tier["need_vram"]:
            pick = tier
    if info["vram_gb"] >= pick["need_vram"]:
        reason = f"Your graphics card has {info['vram_gb']:g} GB of its own memory."
    else:
        reason = f"You have {info['ram_gb']:g} GB of RAM and no separate graphics card, so the model runs on the processor."
    fits = info["free_disk_gb"] >= pick["size_gb"] + 2
    return {"model": pick["model"], "label": pick["label"], "reason": reason, "disk_ok": fits}


# ---------------------------------------------------------------- Ollama engine
def ollama_exe() -> str | None:
    found = shutil.which("ollama")
    if found:
        return found
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(local) if local.exists() else None


STARTED_ENGINE: subprocess.Popen | None = None      # the Ollama process ARES itself started, if any


def stop_engine(cfg) -> None:
    """On quit: free the model's memory, and stop Ollama only if ARES started it (another app may use it)."""
    llm = cfg["llm"]
    if llm.get("provider", "ollama") == "ollama" and llm.get("model"):
        try:
            body = json.dumps({"model": llm["model"], "keep_alive": 0}).encode("utf-8")
            request = urllib.request.Request(llm["url"].rstrip("/") + "/api/generate", data=body,
                                             headers={"Content-Type": "application/json"})
            urllib.request.urlopen(request, timeout=5).read()
        except Exception:
            pass
    global STARTED_ENGINE
    if STARTED_ENGINE and STARTED_ENGINE.poll() is None:
        subprocess.run(["taskkill", "/PID", str(STARTED_ENGINE.pid), "/T", "/F"], capture_output=True,
                       creationflags=0x08000000 if winutil.IS_WIN else 0)
    STARTED_ENGINE = None


class Models:
    """Talks to the local Ollama server: status, start, list, download with progress."""

    def __init__(self, cfg, notify=None):
        self.cfg = cfg
        self.notify = notify or (lambda event: None)
        self.pull: dict = {"active": False, "model": "", "percent": 0, "status": "", "error": ""}
        self.install: dict = {"active": False, "status": "", "error": ""}
        self._lock = threading.Lock()

    def _url(self) -> str:
        return self.cfg["llm"]["url"].rstrip("/")

    def _get(self, path: str, timeout: float = 1.0):
        with urllib.request.urlopen(self._url() + path, timeout=timeout) as reply:
            return json.loads(reply.read().decode("utf-8"))

    def running(self) -> bool:
        try:
            self._get("/api/version", 0.6)
            return True
        except Exception:
            return False

    def installed_models(self) -> list[dict]:
        try:
            data = self._get("/api/tags", 2.0)
        except Exception:
            return []
        return [{"name": m.get("name", ""), "size_gb": round(m.get("size", 0) / 1e9, 1)}
                for m in data.get("models", [])]

    def status(self) -> dict:
        running = self.running()
        models = self.installed_models() if running else []
        current = self.cfg["llm"]["model"]
        names = {m["name"] for m in models}
        return {"installed": ollama_exe() is not None, "running": running, "models": models,
                "current": current, "current_ready": current in names or current + ":latest" in names,
                "pull": dict(self.pull), "install": dict(self.install), "can_install": shutil.which("winget") is not None}

    def start_install(self) -> bool:
        """Install the Ollama engine for this user with winget, which checks the installer's hash."""
        with self._lock:
            if self.install["active"] or ollama_exe():
                return False
            self.install = {"active": True, "status": "Downloading the intelligence engine…", "error": ""}
        threading.Thread(target=self._install, daemon=True, name="ares-install-engine").start()
        return True

    def _install(self) -> None:
        try:
            winget = shutil.which("winget")
            if not winget:
                raise RuntimeError("Windows Package Manager (winget) is not available. Install Ollama from ollama.com/download.")
            done = subprocess.run(
                [winget, "install", "-e", "--id", "Ollama.Ollama", "--scope", "user", "--silent",
                 "--disable-interactivity", "--accept-source-agreements", "--accept-package-agreements"],
                capture_output=True, timeout=1800, creationflags=0x08000000 if winutil.IS_WIN else 0)
            if not ollama_exe():
                tail = done.stdout.decode("utf-8", "replace").strip().splitlines()[-1:] or ["no output"]
                raise RuntimeError(f"The installer finished but the engine was not found ({tail[0][:160]}).")
            self.install.update(status="Starting the engine…")
            self.notify({"type": "engine", **self.install})
            self.start()
            self.install.update(active=False, status="done")
        except Exception as error:
            self.install.update(active=False, status="failed", error=str(error)[:300])
        self.notify({"type": "engine", **self.install})

    def start(self) -> bool:
        """Start the engine in the background if it is installed but not running."""
        if self.running():
            return True
        exe = ollama_exe()
        if not exe:
            return False
        global STARTED_ENGINE
        STARTED_ENGINE = subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                          creationflags=0x08000000 if winutil.IS_WIN else 0)
        for _ in range(40):
            time.sleep(0.25)
            if self.running():
                return True
        return False

    def select(self, model: str) -> None:
        self.cfg["llm"]["model"] = model
        self.cfg["llm"]["enabled"] = True
        self.cfg.save()

    def start_pull(self, model: str) -> bool:
        with self._lock:
            if self.pull["active"]:
                return False
            self.pull = {"active": True, "model": model, "percent": 0, "status": "starting", "error": ""}
        threading.Thread(target=self._pull, args=(model,), daemon=True, name="ares-pull").start()
        return True

    def _pull(self, model: str) -> None:
        try:
            if not self.start():
                raise RuntimeError("The Ollama engine is not installed or did not start.")
            body = json.dumps({"model": model, "stream": True}).encode("utf-8")
            request = urllib.request.Request(self._url() + "/api/pull", data=body,
                                             headers={"Content-Type": "application/json"})
            last = 0.0
            with urllib.request.urlopen(request, timeout=3600) as reply:
                for line in reply:
                    if not line.strip():
                        continue
                    item = json.loads(line.decode("utf-8"))
                    if item.get("error"):
                        raise RuntimeError(item["error"])
                    total, done = item.get("total") or 0, item.get("completed") or 0
                    if total:
                        self.pull["percent"] = int(100 * done / total)
                    self.pull["status"] = item.get("status", "")
                    if time.time() - last > 0.5:
                        last = time.time()
                        self.notify({"type": "pull", **self.pull})
            self.pull.update(active=False, percent=100, status="done")
            self.select(model)
        except Exception as error:
            self.pull.update(active=False, status="failed", error=str(error)[:300])
        self.notify({"type": "pull", **self.pull})


# ---------------------------------------------------------------- voices
_VOICES = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object {
  [pscustomobject]@{ name = $_.VoiceInfo.Name; gender = "$($_.VoiceInfo.Gender)"; language = $_.VoiceInfo.Culture.Name }
} | ConvertTo-Json -Compress
"""
_voices: list[dict] | None = None


def voices() -> list[dict]:
    """Voices installed in Windows, female ones first."""
    global _voices
    if _voices is None:
        try:
            data = json.loads(winutil.ps(_VOICES, timeout=30) or "[]")
        except (winutil.WinError, ValueError):
            data = []
        if isinstance(data, dict):
            data = [data]
        for voice in data:
            voice["engine"] = "windows"
            voice["label"] = str(voice.get("name", "")).replace("Microsoft ", "").replace(" Desktop", "")
        _voices = sorted(data, key=lambda v: (v.get("gender") != "Female", v.get("name", "")))
    from .voice import NEURAL_VOICES, neural_ready
    neural = []
    if neural_ready():
        neural = [{"name": key, "label": label, "gender": "Female", "language": language, "engine": "neural"}
                  for key, (label, language) in NEURAL_VOICES.items()]
    return neural + list(_voices)


# ---------------------------------------------------------------- natural voice files
VOICE_FILES = {   # official release of kokoro-onnx; sizes let the download show progress and be checked
    "kokoro-v1.0.onnx": ("https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx", 325505369),
    "voices-v1.0.bin": ("https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin", 28214398),
}


class VoiceDownload:
    """Downloads the natural voice model (about 350 MB) with progress."""

    def __init__(self, notify=None, files: dict | None = None, event: str = "voice_download"):
        self.notify = notify or (lambda event: None)
        self.files = files if files is not None else VOICE_FILES
        self.event = event
        self.state = {"active": False, "percent": 0, "status": "", "error": ""}
        self._lock = threading.Lock()

    def start(self) -> bool:
        with self._lock:
            if self.state["active"]:
                return False
            self.state = {"active": True, "percent": 0, "status": "Downloading the natural voice…", "error": ""}
        threading.Thread(target=self._run, daemon=True, name="ares-voice-download").start()
        return True

    def _run(self) -> None:
        from .voice import voices_dir
        folder = voices_dir()
        folder.mkdir(parents=True, exist_ok=True)
        total = sum(size for _, size in self.files.values())
        done, last = 0, 0.0
        try:
            for name, (url, size) in self.files.items():
                target = folder / name
                if target.exists() and target.stat().st_size == size:
                    done += size
                    continue
                partial = folder / (name + ".part")
                with urllib.request.urlopen(url, timeout=60) as reply, open(partial, "wb") as out:
                    while True:
                        chunk = reply.read(1 << 20)
                        if not chunk:
                            break
                        out.write(chunk)
                        done += len(chunk)
                        self.state["percent"] = min(99, int(100 * done / total))
                        if time.time() - last > 0.5:
                            last = time.time()
                            self.notify({"type": self.event, **self.state})
                if partial.stat().st_size != size:
                    partial.unlink(missing_ok=True)
                    raise RuntimeError(f"{name} did not download completely. Try again.")
                partial.replace(target)
            self.state.update(active=False, percent=100, status="done")
        except Exception as error:
            self.state.update(active=False, status="failed", error=str(error)[:300])
        self.notify({"type": self.event, **self.state})

