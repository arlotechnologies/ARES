import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ThinkingOrb, type OrbState } from "thinking-orbs";
import { VoiceBeam } from "voice-glow";
import { BorderBeam } from "border-beam";
import { api, type ConnectorInfo, type LogRow, type Memories as MemoryList, type OrbMood, type SessionDetail, type SessionList, type SystemInfo, type Voice } from "./api";
import { useAres, type Ares } from "./useAres";
import { SpeakingOrb, type Line } from "./SpeakingOrb";
import { Intelligence } from "./Intelligence";
import { VoiceGuard } from "./VoiceGuard";
import { Account } from "./Account";
import { AddApp } from "./AddApp";
import { ConnectorAvatar, ThemeCards, ThemeSwitch, isDesktop, useTheme, type Mood } from "./Look";

const ORB: Record<OrbMood, OrbState> = {
  idle: "breathing", listening: "listening", thinking: "solving", working: "working", speaking: "composing",
};
const MOOD_WORD: Record<OrbMood, string> = {
  idle: "Ready", listening: "Listening", thinking: "Thinking", working: "Working", speaking: "Speaking",
};
const PERMS: Record<string, [string, string]> = {
  microphone: ["Microphone", "Listen for the wake word"],
  files: ["Files", "Read, create, move, rename and delete inside allowed folders"],
  apps: ["Apps", "Open apps, close and minimise windows"],
  browser: ["Browser", "Open websites and search the web"],
  calendar: ["Calendar", "Local calendar and reminders"],
  system_settings: ["System settings", "Volume, brightness, theme, text size"],
  builder: ["Builder", "Create projects in the sandbox folder"],
};

/** A voice-like level for the glow while ARES listens or speaks (the real mic lives in the engine). */
function useLevel(mood: OrbMood) {
  const moodRef = useRef(mood);
  moodRef.current = mood;
  return useRef(() => {
    const t = performance.now() / 1000;
    const wave = 0.5 + 0.3 * Math.sin(t * 7.1) + 0.2 * Math.sin(t * 12.7 + 1.3);
    if (moodRef.current === "listening") return 0.25 + 0.5 * wave;
    if (moodRef.current === "speaking") return 0.2 + 0.4 * wave;
    return 0;
  }).current;
}

function Prompt({ ares, placeholder, autoFocus, revision }: { ares: Ares; placeholder: string; autoFocus?: boolean; revision?: { text: string } }) {
  const [text, setText] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (revision) { setText(revision.text); inputRef.current?.focus(); } }, [revision]);
  const level = useLevel(ares.mood);
  const submit = (event: FormEvent) => { event.preventDefault(); ares.send(text); setText(""); };
  const voiceOn = !!ares.status?.voice.running;
  // Speaking here uses the same engine microphone as the orb screen: it opens a listening window.
  const talk = () => { api.listen().catch(() => undefined); };

  return (
    <VoiceBeam
      level={level}
      theme="auto"
      colorVariant="ocean"
      reach={1.4}
      spread={1.5}
    >
      <form className="prompt" onSubmit={submit}>
        <input ref={inputRef} value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder}
               aria-label="Message ARES" autoFocus={autoFocus} autoComplete="off" />
        {voiceOn && <button className="btn ghost" type="button" onClick={talk} title="Speak instead of typing">Speak</button>}
        <button className="btn primary" disabled={!text.trim()}>Send</button>
        <button className="btn ghost" type="button" onClick={ares.stop} title="Cancel everything">Stop</button>
      </form>
    </VoiceBeam>
  );
}

function Confirm({ ares }: { ares: Ares }) {
  const pending = ares.status?.pending;
  if (!pending) return null;
  const risky = pending.tool === "delete_files" || pending.tool === "build_project";
  return (
    <BorderBeam size="md" theme="auto" colorVariant={risky ? "sunset" : "ocean"}>
      <div className="confirm" role="alertdialog" aria-label="Confirmation needed">
        <p>{pending.prompt}</p>
        <div className="row">
          {pending.challenge
            ? <span className="hint">Type or say “{pending.challenge}” to go ahead.</span>
            : <button className="btn primary" onClick={() => ares.send("yes")}>Yes</button>}
          <button className="btn" onClick={() => ares.send("no")}>No</button>
        </div>
      </div>
    </BorderBeam>
  );
}

/* ------------------------------------------------------------------ orb screen */
function OrbScreen({ ares, open }: { ares: Ares; open: () => void }) {
  const reply = ares.last;
  const [line, setLine] = useState<Line | null>(null);
  const seen = useRef(reply);              // do not re-speak the reply that was on screen before this view opened
  const voice = ares.status?.voice;
  const listening = !!voice?.running;
  useEffect(() => {
    if (!listening && reply && reply !== seen.current && reply.text)
      setLine((old) => ({ id: (old?.id ?? 0) + 1, text: reply.text }));
    seen.current = reply;
  }, [reply, listening]);
  useEffect(() => {
    if (ares.spoken) setLine({ id: 100000 + ares.spoken.id, text: ares.spoken.text, seconds: ares.spoken.seconds });
  }, [ares.spoken]);
  const micAllowed = !!ares.status?.permissions.microphone;
  const allowMic = async () => {
    ares.setStatus(await api.permission("microphone", true));
    window.setTimeout(ares.refresh, 900);  // the microphone loop takes a moment to start
  };
  const tap = () => { if (listening) api.listen().catch(() => undefined); };
  const label = listening || ares.mood !== "idle" ? MOOD_WORD[ares.mood] : voice?.available && !micAllowed ? "Microphone off" : "Ready";
  return (
    <main className="orb-screen">
      <header className="top">
        <span className="brand">ARES</span>
        <div className="top-actions">
          <ThemeSwitch ares={ares} />
          <button className="btn ghost" onClick={open}>Dashboard</button>
        </div>
      </header>
      <section className="stage">
        <button className="orb-tap lens" onClick={tap} disabled={!listening}
                aria-label={listening ? "Tap to talk to ARES" : "ARES"}>
          <SpeakingOrb mood={ares.mood} line={line} silent={listening}
                       voice={ares.status?.voice.tts_voice ?? ""} onEnd={ares.settle} />
        </button>
        {/* One fixed text area under the orb: nothing below or above it moves when a reply arrives. */}
        <div className="speech">
          <p className="mood">{label}</p>
          <p className="heard">{ares.heard ? `“${ares.heard}”` : " "}</p>
          <p key={reply?.text ?? ""} className={"note " + (reply?.kind ?? "") + (reply && reply.kind !== "confirm" && ares.mood !== "speaking" ? " shown" : "")}>
            {reply && reply.kind !== "confirm" ? reply.text : " "}
          </p>
        </div>
        <Confirm ares={ares} />
      </section>
      <footer className="dock voice-dock">
        {voice?.available && !micAllowed && (
          <button className="pill-cta" onClick={allowMic}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" /></svg>
            Let ARES hear you
          </button>
        )}
        {listening && <p className="hint center">Say “ARES” to wake ARES, or tap the orb and speak. It returns to standby after 8 seconds of silence.</p>}
      </footer>
    </main>
  );
}

/* ------------------------------------------------------------------ chat */
function Chat({ ares }: { ares: Ares }) {
  const [revision, setRevision] = useState<{text: string}>();
  // Bring back today's conversation once, when the chat opens empty.
  useEffect(() => {
    if (ares.messages.length) return;
    api.sessions().then((list) => {
      const today = list.sessions.find((x) => x.current);
      if (today) api.session(today.id).then((d) => ares.restore(d.entries)).catch(() => undefined);
    }).catch(() => undefined);
  }, []);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [ares.messages.length, ares.mood]);
  const busy = ares.mood === "thinking" || ares.mood === "working";
  return (
    <div className="chat"><header className="conversation-head"><h1>Conversation</h1><span>{ares.status?.voice.running ? "Voice on · Say ARES" : "Voice off"}</span></header>
      <div className="thread">
        {ares.messages.length === 0 && (
          <div className="empty">
            <ThinkingOrb state="breathing" size={64} theme="auto" />
            <h2>Talk to ARES</h2>
            <p>Say “ARES” and wait for the chime, or type a message below.</p>
          </div>
        )}
        {ares.messages.map((m) => (
          <div key={m.id} className={`msg ${m.from} ${m.kind ?? ""}`}>
            <div className="bubble"><div className="bubble-text">{m.text}</div>
              {m.from === "you" && <button className="link" disabled={busy || !!ares.status?.pending} onClick={() => setRevision({text: m.text})}>Revise message</button>}
              {m.from === "ares" && (
                <span className="bubble-foot">
                  {m.tool && <span className="tag on">{m.tool.replace(/_/g, " ")}</span>}
                  <button className="link" onClick={() => navigator.clipboard?.writeText(m.text)} title="Copy">Copy</button>
                </span>
              )}
            </div>
          </div>
        ))}
        {busy && (
          <div className="msg ares"><div className="bubble thinking">
            <ThinkingOrb state={ORB[ares.mood]} size={20} theme="auto" /> {MOOD_WORD[ares.mood]}…
          </div></div>
        )}
        <Confirm ares={ares} />
        <div ref={end} />
      </div>
      <div className="chat-bar">
        {ares.messages.length > 0 && <button className="link" onClick={ares.newChat}>New chat</button>}
      </div>
      <Prompt ares={ares} placeholder="Message ARES" revision={revision} autoFocus />
    </div>
  );
}

/* ------------------------------------------------------------------ setup */
function useSystem(pullTick: number) {
  const [info, setInfo] = useState<SystemInfo | null>(null);
  const load = () => api.system().then(setInfo).catch(() => undefined);
  useEffect(() => { load(); }, [pullTick]);
  return { info, reload: load };
}

function ModelSetup({ ares }: { ares: Ares }) {
  const done = ares.pull && !ares.pull.active ? ares.pull.status : "";
  const { info, reload } = useSystem(done === "done" ? 1 : 0);
  const [custom, setCustom] = useState("");
  const [error, setError] = useState("");
  if (!info) return <p className="hint">Checking this laptop…</p>;
  const { hardware: hw, engine, recommended, tiers } = info;
  const pull = ares.pull ?? engine.pull;
  const have = new Set(engine.models.map((m) => m.name));
  const act = async (work: () => Promise<unknown>) => {
    setError("");
    try { await work(); } catch (e) { setError((e as Error).message); }
    reload(); ares.refresh();
  };
  return (
    <>
      <div className="facts">
        <div><span>Processor</span>{hw.cpu}</div>
        <div><span>Memory</span>{hw.ram_gb} GB</div>
        <div><span>Graphics</span>{hw.gpus.map((g) => g.name).join(", ") || "None found"}</div>
        <div><span>Free disk</span>{hw.free_disk_gb} GB</div>
      </div>
      <p className="hint">{recommended.reason} Recommended: <b>{recommended.label}</b>.
        {!recommended.disk_ok && " Free some disk space first."}</p>

      {!engine.installed ? (
        <div className="notice">
          <b>The intelligence engine is not installed yet.</b>
          <p>ARES uses Ollama, which is free and open source (MIT licence), to think on this laptop. It is about
            1 GB and installs for you only, without administrator rights.</p>
          {(() => {
            const job = ares.jobs.engine ?? engine.install;
            if (job?.active) return <p className="hint">{job.status}</p>;
            return <>
              {job?.status === "failed" && <p className="error">{job.error}</p>}
              <div className="row">
                {engine.can_install
                  ? <button className="btn primary" onClick={() => act(api.installEngine)}>Install it for me</button>
                  : <a className="btn primary" href="https://ollama.com/download" target="_blank" rel="noreferrer">Get it from ollama.com</a>}
                <button className="btn" onClick={reload}>Check again</button>
              </div>
            </>;
          })()}
        </div>
      ) : !engine.running ? (
        <div className="notice">
          <b>The intelligence engine is installed but not running.</b>
          <div className="row"><button className="btn primary" onClick={() => act(api.startEngine)}>Start it</button></div>
        </div>
      ) : null}

      <div className="tiers">
        {tiers.map((tier) => {
          const ready = have.has(tier.model);
          const current = engine.current === tier.model && ready;
          const loading = pull.active && pull.model === tier.model;
          return (
            <div key={tier.model} className={"tier" + (tier.model === recommended.model ? " best" : "") + (current ? " current" : "")}>
              <div className="tier-head">
                <b>{tier.label}</b>
                {tier.model === recommended.model && <span className="tag">Recommended</span>}
                {current && <span className="tag on">In use</span>}
              </div>
              <p>{tier.note}</p>
              <span className="hint">{tier.size_gb} GB</span>
              {loading ? (
                <div className="bar" aria-label="Download progress"><i style={{ width: pull.percent + "%" }} /><em>{pull.percent}%</em></div>
              ) : ready ? (
                <button className="btn" disabled={current} onClick={() => act(() => api.select(tier.model))}>
                  {current ? "Selected" : "Use this"}</button>
              ) : (
                <button className="btn primary" disabled={!engine.running || pull.active}
                        onClick={() => act(() => api.pull(tier.model))}>Download</button>
              )}
            </div>
          );
        })}
      </div>
      <details className="advanced"><summary>Advanced</summary>
      <form className="row custom" onSubmit={(e) => { e.preventDefault(); if (custom.trim()) act(() => api.pull(custom.trim())); }}>
        <input value={custom} onChange={(e) => setCustom(e.target.value)} placeholder="Any other Ollama model, e.g. llama3.2:3b"
               aria-label="Other model name" />
        <button className="btn" disabled={!engine.running || pull.active || !custom.trim()}>Download</button>
      </form></details>
      {pull.status === "failed" && <p className="error">{pull.error}</p>}
      {error && <p className="error">{error}</p>}
    </>
  );
}

function Permissions({ ares, guided, folders = true }: { ares: Ares; guided?: boolean; folders?: boolean }) {
  const status = ares.status;
  const [roots, setRoots] = useState<string | null>(null);
  const [sandbox, setSandbox] = useState<string | null>(null);
  const [note, setNote] = useState("");
  if (!status) return null;
  const save = async () => {
    try {
      const list = (roots ?? status.file_roots.join("\n")).split("\n").map((s) => s.trim()).filter(Boolean);
      ares.setStatus(await api.folders(list, (sandbox ?? status.sandbox_dir).trim()));
      setRoots(null); setSandbox(null); setNote("Saved.");
    } catch (e) { setNote((e as Error).message); }
  };
  return (
    <>
      <div className="full-access">
        <div>
          <b>Let ARES run this laptop by voice</b>
          <p className="hint">Turns on every switch below and allows all your personal folders (Desktop, Documents,
            Downloads, Pictures, Music, Videos). ARES still asks before anything risky, sends deleted files to the
            Recycle Bin, and never handles passwords, payments or security settings.</p>
        </div>
        <button className="btn primary" onClick={async () => { ares.setStatus(await api.fullAccess()); setRoots(null); setSandbox(null); setNote("Everything is allowed."); }}>
          Allow everything</button>
      </div>
      {guided && <details className="advanced"><summary>Step-by-step help</summary>
        <ol className="guide">
          <li>Press <b>Allow everything</b> to finish this step in one click, or use the switches to choose one by one.</li>
          <li><b>Microphone</b> lets ARES hear you. Without it you can only type in the dashboard.</li>
          <li><b>Files</b> works only inside the folders listed under Allowed folders. Add or remove lines to change them.</li>
          <li><b>Apps</b>, <b>Browser</b> and <b>System settings</b> let ARES open things and change volume, brightness and theme.</li>
          <li><b>Builder</b> creates projects only inside the sandbox folder shown at the bottom.</li>
          <li>Press <b>Next</b>. You can change any of this later in Dashboard, Permissions.</li>
        </ol></details>}
      <p className="hint">These switches cannot be changed by a spoken or typed command.</p>
      <div className="switches">
        {Object.entries(status.permissions).map(([name, on]) => (
          <label key={name} className="switch">
            <span>{PERMS[name]?.[0] ?? name}<small>{PERMS[name]?.[1]}</small></span>
            <input type="checkbox" checked={on}
                   onChange={async (e) => ares.setStatus(await api.permission(name, e.target.checked))} />
          </label>
        ))}
      </div>
      {folders && <>
      <h3>Allowed folders</h3>
      <p className="hint">One per line. File commands work only inside these. Deleting inside a OneDrive folder also removes the cloud copy.</p>
      <textarea rows={3} spellCheck={false} aria-label="Allowed folders"
                value={roots ?? status.file_roots.join("\n")} onChange={(e) => setRoots(e.target.value)} />
      <h3>Sandbox folder for “build me…”</h3>
      <input spellCheck={false} aria-label="Sandbox folder"
             value={sandbox ?? status.sandbox_dir} onChange={(e) => setSandbox(e.target.value)} />
      <div className="row"><button className="btn primary" onClick={save}>Save folders</button><span className="hint">{note}</span></div>
      </>}
    </>
  );
}

function VoiceSettings({ ares }: { ares: Ares }) {
  const [voices, setVoices] = useState<Voice[]>([]);
  const [micHint, setMicHint] = useState("");
  const [device, setDevice] = useState("");
  useEffect(() => { if (ares.jobs.mic_check?.status) setMicHint(ares.jobs.mic_check.status); }, [ares.jobs.mic_check]);
  const [natural, setNatural] = useState(true);
  const job = ares.jobs.voice_download;
  useEffect(() => {
    api.voices().then((v) => { setVoices(v.voices); setNatural(v.natural_ready); }).catch(() => undefined);
  }, [job?.status]);
  const status = ares.status;
  if (!status) return null;
  const chosen = status.voice.tts_voice || voices[0]?.name || "";
  return (
    <>
      <p className="hint">ARES answers aloud in a female voice. Natural voices sound best; Windows voices answer a little faster.</p>
      {!natural && (
        <div className="notice">
          <b>Get the natural voice</b>
          <p className="hint">A free, open-source voice that sounds far more human than the Windows voice. About 350 MB, downloaded once.</p>
          {job?.active
            ? <div className="bar" aria-label="Download progress"><i style={{ width: (job.percent ?? 0) + "%" }} /><em>{job.percent ?? 0}%</em></div>
            : <div className="row"><button className="btn primary" onClick={() => api.downloadVoice()}>Download</button></div>}
          {job?.status === "failed" && <p className="error">{job.error}</p>}
        </div>
      )}
      <div className="row">
        <select value={chosen} aria-label="Voice" onChange={async (e) => ares.setStatus(await api.voice(e.target.value))}>
          {voices.map((v) => <option key={v.name} value={v.name}>{v.label} · {v.engine === "neural" ? "natural" : "Windows"} · {v.language}</option>)}
        </select>
        <button className="btn" onClick={() => api.say("Hey, I’m ARES. This is how I sound.")}>Hear it</button>
      </div>
      <p className="hint">{status.voice.running ? "The microphone is on: say “ARES” and a command. It returns to standby after 8 seconds of silence."
        : status.voice.available ? status.voice.reason || "Turn on the Microphone permission to use voice."
        : status.voice.reason}</p>
      <section className="notice">
        <h3>Microphone check</h3><p>Try a phrase in your normal voice, then repeat it softly. Each check previews one sentence.</p>
        <button className="btn" disabled={!status.voice.running} onClick={async () => {
          try { const result = await api.checkMic(); setDevice(result.device); setMicHint(result.status); }
          catch (error) { setMicHint((error as Error).message); }
        }}>Check microphone</button>
        {device && <small> {device}</small>}<p aria-live="polite">{micHint}</p>
      </section>
      <VoiceGuard ares={ares} />
    </>
  );
}


function Welcome({ ares, begin }: { ares: Ares; begin: () => void }) {
  const [line, setLine] = useState<Line | null>(null);
  const said = useRef(false);
  useEffect(() => {
    if (said.current) return;
    said.current = true;
    const timer = window.setTimeout(() => api.greet().catch(() => undefined), 700);
    return () => window.clearTimeout(timer);
  }, []);
  useEffect(() => {
    if (ares.spoken) setLine({ id: ares.spoken.id, text: ares.spoken.text, seconds: ares.spoken.seconds });
  }, [ares.spoken]);
  return (
    <section className="welcome">
      <div className="lens small"><SpeakingOrb mood={ares.mood} line={line} silent voice="" onEnd={ares.settle} /></div>
      <p className="eyebrow">Welcome</p>
      <h1 className="display">Hey, I’m ARES.</h1>
      <p className="lede">The intelligence behind this laptop. Just talk to me, and I’ll take care of the rest.</p>
      <button className="btn primary big" onClick={begin}>Begin</button>
    </section>
  );
}

function DesktopAccess({ ares }: { ares: Ares }) {
  const [custom, setCustom] = useState(false);
  const all = Object.values(ares.status?.permissions ?? {}).every(Boolean);
  return (
    <>
      <div className="access-hero">
        <b>Let ARES work across this laptop</b>
        <p className="hint">Apps, files, browser, calendar, settings and your microphone. ARES still asks before anything
          risky, sends deleted files to the Recycle Bin, and never touches passwords, payments or security settings.</p>
        <div className="row">
          <button className="btn primary" disabled={all} onClick={async () => ares.setStatus(await api.fullAccess())}>
            {all ? "Everything is allowed" : "Allow"}</button>
          <button className="btn ghost" onClick={() => setCustom(!custom)}>{custom ? "Hide choices" : "Choose for myself"}</button>
        </div>
      </div>
      {custom && <div className="switches">
        {Object.entries(ares.status?.permissions ?? {}).map(([name, on]) => (
          <label key={name} className="switch">
            <span>{PERMS[name]?.[0] ?? name}<small>{PERMS[name]?.[1]}</small></span>
            <input type="checkbox" checked={on}
                   onChange={async (e) => ares.setStatus(await api.permission(name, e.target.checked))} />
          </label>
        ))}
      </div>}
    </>
  );
}

function Setup({ ares, finish }: { ares: Ares; finish: () => void }) {
  const [step, setStep] = useState(0);
  const desktop = isDesktop();
  const steps: [string, string, ReactNode][] = [
    ["Welcome", "", null],
    ["Appearance", "Pick a look. Matching Windows follows your light or dark setting by itself.", <ThemeCards ares={ares} />],
    ["Access", "What ARES may do on this laptop. You can change it any time in the dashboard.",
      desktop ? <DesktopAccess ares={ares} /> : <Permissions ares={ares} guided />],
    ["Intelligence", "Think on this laptop with a local model, or connect an online provider with your API key.", <Intelligence ares={ares} ollama={<ModelSetup ares={ares} />} />],
    ["Voice", "How ARES sounds when it answers you.", <VoiceSettings ares={ares} />],
  ];
  const last = step === steps.length - 1;
  if (step === 0) return <main className="setup onboarding"><Welcome ares={ares} begin={() => setStep(1)} /></main>;
  return (
    <main className="setup onboarding">
      <div className="progress" aria-label={`Step ${step} of ${steps.length - 1}`}>
        {steps.slice(1).map(([name], i) => <span key={name} className={i + 1 === step ? "on" : i + 1 < step ? "past" : ""} />)}
      </div>
      <h1 className="display small">{steps[step][0]}</h1>
      <p className="lede">{steps[step][1]}</p>
      <section className="card">{steps[step][2]}</section>
      <div className="row end">
        <button className="btn ghost" onClick={finish}>Skip for now</button>
        <button className="btn" onClick={() => setStep(step - 1)}>Back</button>
        <button className="btn primary" onClick={() => (last ? finish() : setStep(step + 1))}>{last ? "Start using ARES" : "Continue"}</button>
      </div>
    </main>
  );
}

/* ------------------------------------------------------------------ activity + settings */
function Activity() {
  const [rows, setRows] = useState<LogRow[] | null>(null);
  useEffect(() => { api.log().then(setRows).catch(() => setRows([])); }, []);
  if (!rows) return <p className="hint">Loading…</p>;
  if (!rows.length) return <p className="hint">Nothing yet. Everything ARES does, refuses or cancels is recorded here.</p>;
  return (
    <div className="tablewrap"><table>
      <thead><tr><th>Time</th><th>You said</th><th>Tool</th><th>Result</th></tr></thead>
      <tbody>{rows.map((r, i) => (
        <tr key={i}>
          <td>{new Date(r.ts * 1000).toLocaleString([], { dateStyle: "short", timeStyle: "short" })}</td>
          <td>{r.text}</td><td>{r.tool ?? "—"}</td>
          <td><span className={"tag " + r.outcome}>{r.outcome}</span> {r.message}</td>
        </tr>))}</tbody>
    </table></div>
  );
}

function ConnectorsSettings({ ares }: { ares: Ares }) {
  const [list, setList] = useState<ConnectorInfo[] | null>(null);
  // Short-lived feelings: joy when switched on, busy while one of its actions runs.
  const [moments, setMoments] = useState<Record<string, { mood: Mood; until: number }>>({});
  const [, tick] = useState(0);
  const feel = (name: string, mood: Mood, ms: number) => {
    setMoments((m) => ({ ...m, [name]: { mood, until: Date.now() + ms } }));
    window.setTimeout(() => tick((n) => n + 1), ms + 50);
  };
  const lastTool = ares.last?.tool ?? ares.status?.pending?.tool;
  useEffect(() => {
    const owner = list?.find((c) => c.tools.some((t) => t.name === lastTool));
    if (owner) feel(owner.name, "busy", 3000);
  }, [ares.last, ares.status?.pending?.tool]);
  const moodOf = (c: ConnectorInfo): Mood => {
    if (c.error) return "sad";
    if (!c.enabled) return "asleep";
    const moment = moments[c.name];
    return moment && moment.until > Date.now() ? moment.mood : "idle";
  };
  const [mcpName, setMcpName] = useState("");
  const [mcpCmd, setMcpCmd] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = () => api.connectors().then(setList).catch(() => setList([]));
  useEffect(() => { load(); }, []);

  const toggle = async (name: string, value: boolean) => {
    setError("");
    try {
      const connector = list?.find((item) => item.name === name);
      if (value && connector && connector.kind !== "built-in" && !connector.trusted) {
        const command = connector.kind === "mcp" ? connector.description : `Local plugin file: ${connector.name}.py`;
        const approved = window.confirm(`Trust ${connector.title}?\n\nSource: ${connector.note || connector.name}\n${command}\n\nThis code runs with your Windows account permissions. ARES folder permissions do not sandbox it. Continue?`);
        if (!approved) return;
        setList(await api.trustConnector(name, true));
      }
      setList(await api.enableConnector(name, value));
      if (value) feel(name, "happy", 2200);
    } catch (e: any) {
      setError(e.message || "Failed to change connector state.");
      load();
    }
  };

  const addMcp = async (e: FormEvent) => {
    e.preventDefault();
    if (!mcpName.trim() || !mcpCmd.trim()) return;
    setBusy(true);
    setError("");
    try {
      setList(await api.addMcpConnector(mcpName.trim(), mcpCmd.trim()));
      setMcpName("");
      setMcpCmd("");
    } catch (e: any) {
      setError(e.message || "Failed to add MCP connector.");
    } finally {
      setBusy(false);
    }
  };

  const removeMcp = async (name: string) => {
    setError("");
    try {
      setList(await api.removeMcpConnector(name));
    } catch (e: any) {
      setError(e.message || "Failed to remove MCP connector.");
    }
  };

  if (!list) return <p className="hint">Loading AI agents…</p>;

  return (
    <>
      <p className="hint">AI agents give ARES tools for apps and services. Actions still pass through ARES permissions and confirmations.</p>
      <section className="agent-launchers" aria-labelledby="web-agents-title">
        <h3 id="web-agents-title">Open a chat agent</h3>
        <div className="agent-launcher-grid">
          <article className="agent-launcher">
            <ConnectorAvatar name="chatgpt" mood="idle" size={64} />
            <div><b>ChatGPT</b><p className="hint">Open the official ChatGPT website.</p></div>
            <a className="btn" href="https://chatgpt.com" target="_blank" rel="noopener noreferrer">Open ChatGPT</a>
          </article>
          <article className="agent-launcher">
            <ConnectorAvatar name="grok" mood="idle" size={64} />
            <div><b>Grok</b><p className="hint">Open the official Grok website.</p></div>
            <a className="btn" href="https://grok.com" target="_blank" rel="noopener noreferrer">Open Grok</a>
          </article>
        </div>
        <p className="hint">To let ARES use ChatGPT or Grok while carrying out actions, configure its API access under Intelligence. Provider API usage may be billed.</p>
      </section>
      {error && <p className="error">{error}</p>}
      <div className="connector-grid">
        {list.map((c) => (
          <article key={c.name} className={"connector " + (c.enabled ? "on" : "")}>
            <div className="connector-head">
              <ConnectorAvatar name={c.name} mood={moodOf(c)} look={c.avatar} />
              <input type="checkbox" checked={c.enabled} aria-label={`${c.title} on or off`}
                     onChange={(e) => toggle(c.name, e.target.checked)} />
            </div>
            <b>{c.title}</b>
            <p className="hint">{c.description}</p>
            {c.note && <p className="connector-note">{c.note}</p>}
            {c.error && <p className="error">{c.error}</p>}
            <Account c={c} onChange={setList} />
            {c.enabled && c.tools.length > 0 && <p className="connector-tools">{c.tools.length} action{c.tools.length === 1 ? "" : "s"}: {c.tools.map((t) => t.name.replace(/_/g, " ")).join(", ")}</p>}
            <div className="connector-foot">
              <span className="tag">{c.kind}</span>
              {c.kind === "mcp" && <button className="link danger" onClick={() => removeMcp(c.name)}>Remove</button>}
            </div>
          </article>
        ))}
      </div>

      <AddApp onAdded={setList} />
      <details className="advanced"><summary>Advanced: add an AI agent by its command</summary>
      <p className="hint">Run a Model Context Protocol agent on this laptop.</p>
      <form onSubmit={addMcp} style={{ marginTop: 8 }}>
        <div className="row">
          <input placeholder="Name (e.g. github, sqlite)" value={mcpName} onChange={(e) => setMcpName(e.target.value)} style={{ flex: "0 0 200px" }} />
          <input placeholder="Command (e.g. npx -y @modelcontextprotocol/server-filesystem C:\Users\you)" value={mcpCmd} onChange={(e) => setMcpCmd(e.target.value)} style={{ flex: 1 }} />
          <button className="btn primary" disabled={busy || !mcpName.trim() || !mcpCmd.trim()}>Add AI agent</button>
        </div>
      </form>
      </details>

      <h3>Python plugins</h3>
      <p className="hint">Drop a single-file Python agent into your ARES <code>plugins/</code> folder. It appears above and runs only when enabled.</p>
    </>
  );
}

/* ------------------------------------------------------------------ learning */
function Learning() {
  const [count, setCount] = useState<number | null>(null);
  const [url, setUrl] = useState("");
  const [note, setNote] = useState("");
  useEffect(() => { api.learning().then((r) => setCount(r.rules.length)).catch(() => undefined); }, [note]);
  const act = async (work: () => Promise<string>) => { try { setNote(await work()); } catch (e) { setNote((e as Error).message); } };
  return (
    <div className="learning">
      <h3>Learning</h3>
      <p className="hint">ARES learns on this laptop: when it works out a new way of asking and you confirm it, that phrase
        works instantly next time. {count !== null && `It has learned ${count} so far.`}</p>
      <div className="row">
        <button className="btn" onClick={() => act(async () => { const r = await api.exportLearning(); return `Saved ${r.count} shareable phrases to ${r.path}. Nothing personal is included.`; })}>
          Export a shareable pack</button>
      </div>
      <form className="row" onSubmit={(e) => { e.preventDefault(); act(async () => `Added ${(await api.importLearning(url)).added} new phrases.`); }}>
        <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https:// link to a pack someone shared" aria-label="Pack link" />
        <button className="btn" disabled={!url.startsWith("https://")}>Import</button>
      </form>
      {note && <p className="hint">{note}</p>}
    </div>
  );
}

function Memories() {
  const [mem, setMem] = useState<MemoryList | null>(null);
  const [city, setCity] = useState<string | null>(null);
  const [note, setNote] = useState("");
  useEffect(() => { api.memories().then(setMem).catch(() => undefined); }, []);
  const act = async (work: () => Promise<MemoryList>, done: string) => {
    try { setMem(await work()); setNote(done); } catch (e) { setNote((e as Error).message); }
  };
  if (!mem) return null;
  return (
    <div className="learning memories">
      <h3>What ARES remembers</h3>
      <p className="hint">Things you asked ARES to remember, kept on this laptop and used to answer you. Say
        “remember that…” to add one, or “forget…” to remove it.</p>
      <div className="obsidian-row">
        <label className="switch solo-inline"><span>Keep in Obsidian</span>
          <input type="checkbox" checked={mem.obsidian.enabled}
            onChange={(e) => act(() => api.setObsidian(e.target.checked), e.target.checked ? "Saved to your vault." : "No longer writing to the vault. Its notes are kept.")} /></label>
        {mem.obsidian.enabled && <a className="link" href={mem.obsidian.open_uri}>Open in Obsidian</a>}
      </div>
      <p className="hint">{mem.obsidian.enabled
        ? <>Notes are in <b>{mem.obsidian.vault}</b>: About me, plus a note per day of conversations and briefings. Edits you make to About me come back to ARES.</>
        : <>Writes these memories, your conversations and briefings as notes in <b>{mem.obsidian.vault}</b>, so you can read and edit them in Obsidian.</>}</p>
      <form className="row" onSubmit={(e) => { e.preventDefault(); act(() => api.setCity(city ?? mem.city), "Saved."); setCity(null); }}>
        <input value={city ?? mem.city} onChange={(e) => setCity(e.target.value)} placeholder="Your city, for weather and the morning briefing" aria-label="Your city" />
        <button className="btn" disabled={city === null || city.trim() === mem.city}>Save city</button>
      </form>
      {mem.facts.length === 0
        ? <p className="hint">Nothing yet.</p>
        : <ul className="memory-list">
            {mem.facts.map((f) => (
              <li key={f.id}><span>{f.text}</span>
                <button className="link danger" onClick={() => act(() => api.forgetMemory(f.id), "Forgotten.")} aria-label={`Forget: ${f.text}`}>Forget</button></li>
            ))}
          </ul>}
      {note && <p className="hint" role="status">{note}</p>}
    </div>
  );
}

/* ------------------------------------------------------------------ history (this laptop only) */
function History() {
  const [list, setList] = useState<SessionList | null>(null);
  const [open, setOpen] = useState<SessionDetail | null>(null);
  const load = () => api.sessions().then(setList).catch(() => setList({ enabled: true, folder: "", sessions: [] }));
  useEffect(() => { load(); }, []);
  if (!list) return <p className="hint">Loading…</p>;
  const when = (t: number) => new Date(t * 1000).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  return (
    <>
      <div className="history-head">
        <p className="hint">Every conversation with ARES, kept on this laptop only. ARES works out what was done and what was not
          from the conversation itself.</p>
        <label className="switch solo-inline"><span>Keep history</span>
          <input type="checkbox" checked={list.enabled} onChange={async (e) => { await api.keepHistory(e.target.checked); load(); }} /></label>
      </div>
      {isDesktop() && <button className="link" onClick={() => api.openSessions()}>Open the Sessions folder</button>}
      {list.sessions.length === 0 && <p className="hint">No sessions yet.</p>}
      <div className="sessions">
        {list.sessions.map((s) => (
          <article key={s.id} className={"session " + (open?.id === s.id ? "open" : "")}>
            <button className="session-head" onClick={async () => setOpen(open?.id === s.id ? null : await api.session(s.id))}>
              <span className="session-when">{when(s.started)}{s.current && <span className="tag on">now</span>}</span>
              <span className="session-first">“{s.first}”</span>
              <span className="session-stats">
                <span className="tag done">{s.done} done</span>
                {s.not_done > 0 && <span className="tag error">{s.not_done} not done</span>}
                <span className="hint">{s.requests} request{s.requests === 1 ? "" : "s"} · {s.minutes} min</span>
              </span>
            </button>
            {open?.id === s.id && (
              <div className="session-body">
                <div className="session-cols">
                  <div><h3>Done</h3>{open.done_items.length ? <ul>{open.done_items.map((d, i) => <li key={i}>{d}</li>)}</ul> : <p className="hint">Nothing changed on the laptop.</p>}</div>
                  <div><h3>Not done</h3>{open.not_done_items.length ? <ul>{open.not_done_items.map((d, i) => <li key={i}><b>{d.said}</b> — {d.why}</li>)}</ul> : <p className="hint">Everything asked for was handled.</p>}</div>
                </div>
                <h3>Conversation</h3>
                <div className="transcript">
                  {open.entries.map((e, i) => (
                    <div key={i} className="turn">
                      <span className="hint">{new Date(e.t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
                      <p><b>You</b> {e.said}</p>
                      <p className={"reply-" + e.kind}><b>ARES</b> {e.reply}</p>
                    </div>
                  ))}
                </div>
                <div className="row end"><button className="btn ghost" onClick={async () => { await api.deleteSession(s.id); setOpen(null); load(); }}>Delete this session</button></div>
              </div>
            )}
          </article>
        ))}
      </div>
    </>
  );
}

type Tab = "chat" | "history" | "model" | "permissions" | "connectors" | "voice" | "activity";
const TABS: [Tab, string][] = [
  ["chat", "Chat"],
  ["history", "History"],
  ["model", "Intelligence"],
  ["permissions", "Permissions"],
  ["connectors", "AI agents"],
  ["voice", "Voice"],
  ["activity", "Activity"],
];

function Dashboard({ ares, close, rerun }: { ares: Ares; close: () => void; rerun: () => void }) {
  const [tab, setTab] = useState<Tab>("chat");
  const status = ares.status;
  const quit = async () => {
    if (!window.confirm("Are you sure you want to quit ARES and close the app?")) return;
    try { await api.quit(); } catch { /* ARES is already closing */ }
    window.close();
  };
  // No speaking orb on this screen, so let the small orb settle shortly after a reply.
  useEffect(() => {
    if (ares.mood !== "speaking") return;
    const timer = window.setTimeout(ares.settle, 1400);
    return () => window.clearTimeout(timer);
  }, [ares.mood, ares.settle]);
  return (
    <div className="dash">
      <aside>
        <button className="orb-button" onClick={close} title="Back to the orb">
          <ThinkingOrb state={ORB[ares.mood]} size={64} theme="auto" />
          <span>ARES</span>
        </button>
        <nav>{TABS.map(([id, name]) => (
          <button key={id} className={tab === id ? "on" : ""} aria-current={tab === id} onClick={() => setTab(id)}>{name}</button>
        ))}</nav>
        <div className="side-foot">
          <span className="status-line"><span className={"dot " + (status?.llm ? "ok" : "")} />{status?.llm ? "Intelligence ready" : "Intelligence off"}</span>
          <span className="status-line"><span className={"dot " + (status?.voice.running ? "ok" : "")} />{status?.voice.running ? "Voice on" : "Voice off"}</span>
          <ThemeSwitch ares={ares} />
          <button className="link" onClick={rerun}>Run setup again</button>
          <button className="link" onClick={quit}>Quit ARES</button>
        </div>
      </aside>
      <section className="pane">
        {tab === "chat" ? <Chat ares={ares} /> : (
          <div className="scroll">
            <h1>{TABS.find(([id]) => id === tab)?.[1]}</h1>
            <div className="card">
              {tab === "model" && <Intelligence ares={ares} ollama={<ModelSetup ares={ares} />} />}
              {tab === "permissions" && <>
                <Permissions ares={ares} />
                <label className="switch solo"><span>Dry run<small>Show what would happen, change nothing</small></span>
                  <input type="checkbox" checked={!!status?.dry_run}
                         onChange={async (e) => ares.setStatus(await api.dryRun(e.target.checked))} /></label>
              </>}
              {tab === "connectors" && <ConnectorsSettings ares={ares} />}
              {tab === "voice" && <VoiceSettings ares={ares} />}
              {tab === "activity" && <Activity />}
              {tab === "history" && <><History /><Memories /><Learning /></>}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}

export function App() {
  const ares = useAres();
  useTheme(ares.status?.theme);
  const [view, setView] = useState<"orb" | "dash">("dash");
  const [setup, setSetup] = useState<boolean | null>(null);
  useEffect(() => { if (ares.status && setup === null) setSetup(!ares.status.setup_done); }, [ares.status, setup]);
  const finish = async () => { try { ares.setStatus(await api.setupDone()); } catch { /* stays local */ } setSetup(false); setView("dash"); };

  if (ares.offline && !ares.status) return <main className="offline"><h1>ARES is not running</h1><p className="hint">Start it again, then reload this page.</p></main>;
  if (!ares.status || setup === null) return <main className="offline"><ThinkingOrb state="connecting" size={64} theme="auto" /></main>;
  if (setup) return <Setup ares={ares} finish={finish} />;
  return view === "orb"
    ? <OrbScreen ares={ares} open={() => setView("dash")} />
    : <Dashboard ares={ares} close={() => setView("orb")} rerun={() => setSetup(true)} />;
}
