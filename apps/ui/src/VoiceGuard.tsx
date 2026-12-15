import { useEffect, useState } from "react";
import { api } from "./api";
import type { Ares } from "./useAres";

interface GuardState {
  noise_filter: boolean; owner_only: boolean; threshold: number; ready: boolean; enrolled: boolean; enrolling: boolean;
  stt_online: boolean; stt_online_key: boolean;
  lines: string[]; voice_running: boolean; download: { active: boolean; percent?: number; status: string; error: string };
}

/** Clear hearing (noise filter, on by default) and owner-only voice (optional, off by default). */
export function VoiceGuard({ ares }: { ares: Ares }) {
  const [g, setG] = useState<GuardState | null>(null);
  const [error, setError] = useState("");
  const download = ares.jobs.guard_download;
  const enrol = ares.jobs.enrol as unknown as { left?: number } | undefined;
  const load = () => api.voiceGuard().then(setG).catch(() => undefined);
  useEffect(() => { load(); }, [download?.status, enrol?.left]);
  if (!g) return null;

  const act = async (work: () => Promise<unknown>) => {
    setError("");
    try { await work(); } catch (e) { setError((e as Error).message); }
    load();
  };
  const busy = download?.active ?? g.download.active;
  const left = g.enrolling ? (enrol?.left ?? 3) : 0;

  return (
    <div className="guard">
      <h3>Hearing</h3>
      <label className="switch"><span>Online listening (Groq)<small>{g.stt_online_key
          ? "Sentences spoken to ARES are sent to Groq for the most accurate words. Other talk in the room stays on this laptop."
          : "Add a Groq key in Intelligence to use this. Until then ARES listens on this laptop only."}</small></span>
        <input type="checkbox" checked={g.stt_online} disabled={!g.stt_online_key}
               onChange={(e) => act(() => api.guardSettings({ stt_online: e.target.checked }))} /></label>
      {!g.ready ? (
        <div className="notice">
          <b>Add stronger noise cleanup</b>
          <p className="hint">ARES already screens for speech locally. These optional free models (about 30 MB) can further clean traffic and fan noise,
            and let ARES learn your voice.</p>
          {busy
            ? <div className="bar" aria-label="Download progress"><i style={{ width: (download?.percent ?? 0) + "%" }} /><em>{download?.percent ?? 0}%</em></div>
            : <div className="row"><button className="btn primary" onClick={() => act(api.downloadGuard)}>Download</button></div>}
          {(download?.status === "failed") && <p className="error">{download.error}</p>}
        </div>
      ) : (
        <>
          <label className="switch"><span>Noise filter<small>Cleans up each sentence before ARES reads it. Best left on.</small></span>
            <input type="checkbox" checked={g.noise_filter} onChange={(e) => act(() => api.guardSettings({ noise_filter: e.target.checked }))} /></label>
          <label className="switch"><span>Only my voice<small>{g.enrolled ? "ARES ignores other people, the TV and videos."
              : "Teach ARES your voice first, then switch this on."}</small></span>
            <input type="checkbox" checked={g.owner_only} disabled={!g.enrolled}
                   onChange={(e) => act(() => api.guardSettings({ owner_only: e.target.checked }))} /></label>

          {g.enrolling ? (
            <div className="enrol">
              <b>Say each sentence aloud, one at a time</b>
              <ol>{g.lines.map((line, i) => <li key={line} className={i < 3 - left ? "done" : i === 3 - left ? "now" : ""}>{line}</li>)}</ol>
              <p className="hint">{left} to go. Speak normally, at your usual distance.</p>
              <button className="btn ghost" onClick={() => act(api.cancelEnrol)}>Cancel</button>
            </div>
          ) : (
            <div className="row">
              <button className="btn" disabled={!g.voice_running} onClick={() => act(api.startEnrol)}>
                {g.enrolled ? "Teach my voice again" : "Teach ARES my voice"}</button>
              {g.enrolled && <button className="btn ghost" onClick={() => act(api.forgetVoice)}>Forget my voice</button>}
              {!g.voice_running && <span className="hint">Turn the microphone on first.</span>}
            </div>
          )}

          {g.enrolled && (
            <label className="strictness"><span>How strict<small>Stricter rejects other voices more often, but may
              sometimes miss you in a noisy room.</small></span>
              <input type="range" min={0.4} max={0.8} step={0.05} value={g.threshold}
                     onChange={(e) => act(() => api.guardSettings({ threshold: Number(e.target.value) }))} /></label>
          )}
        </>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
