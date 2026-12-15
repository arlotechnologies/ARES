import { useEffect, useState, type ReactNode } from "react";
import { api, type IntelligenceInfo } from "./api";
import type { Ares } from "./useAres";

/** Choose where ARES thinks: a model already on this laptop, or an online provider with an API key. */
export function Intelligence({ ares, ollama }: { ares: Ares; ollama: ReactNode }) {
  const [info, setInfo] = useState<IntelligenceInfo | null>(null);
  const [mode, setMode] = useState<"local" | "cloud" | null>(null);
  const [error, setError] = useState("");
  const load = () => api.intelligence()
    .then((i) => { setInfo(i); setMode((m) => m ?? "local"); })
    .catch(() => undefined);
  useEffect(() => { load(); }, []);
  if (!info || !mode) return <p className="hint">Looking for models on this laptop…</p>;

  const use = async (provider: string, model: string) => {
    setError("");
    try { await api.useModel(provider, model); await load(); ares.refresh(); }
    catch (e) { setError((e as Error).message); }
  };
  const current = (provider: string, model: string) => info.provider === provider && info.model === model;
  const found = info.local.filter((e) => e.running && e.models.length);

  return (
    <>
      <div className="mode-switch" role="radiogroup" aria-label="Where ARES thinks">
        <button role="radio" aria-checked={mode === "local"} className={mode === "local" ? "on" : ""} onClick={() => setMode("local")}>
          <b>On this laptop</b><span>Private and free. Nothing leaves the laptop.</span>
        </button>
        <button role="radio" aria-checked={mode === "cloud"} className={mode === "cloud" ? "on" : ""} onClick={() => setMode("cloud")}>
          <b>Online service too</b><span>Optional. Runs beside the laptop's model; the faster answer is used. Usually paid.</span>
        </button>
      </div>
      {error && <p className="error">{error}</p>}

      {mode === "local" ? (
        <>
          <h3>Found on this laptop</h3>
          {found.length === 0 && <p className="hint">No running model apps found yet. Ollama is set up below; LM Studio, Jan,
            llama.cpp, vLLM and GPT4All are found automatically once their local server is started.</p>}
          <div className="model-list">
            {found.flatMap((engine) => engine.models.map((model) => (
              <button key={engine.id + model} className={"model-row " + (current(engine.id, model) ? "on" : "")}
                      onClick={() => use(engine.id, model)}>
                <span className="model-name">{model}</span>
                <span className="tag">{engine.label}</span>
                {current(engine.id, model) && <span className="tag on">In use</span>}
              </button>
            )))}
          </div>
          {info.local.filter((e) => !e.running && e.installed && e.id !== "ollama").map((e) => (
            <p key={e.id} className="hint">{e.label} is installed but its server is off. Open it, start the local server, then press Look again.</p>
          ))}
          <button className="link" onClick={load}>Look again</button>
          <h3>Download a model for this laptop</h3>
          {ollama}
        </>
      ) : (
        <Cloud info={info} use={use} reload={load} />
      )}
    </>
  );
}

function Cloud({ info, use, reload }: { info: IntelligenceInfo; use: (p: string, m: string) => Promise<void>; reload: () => void }) {
  const [pick, setPick] = useState(info.online?.provider ?? "anthropic");
  const inUse = (p: string, m: string) => info.use_online && info.online?.provider === p && info.online?.model === m;
  const [key, setKey] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [model, setModel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const provider = info.cloud.find((c) => c.id === pick)!;

  useEffect(() => {
    setModels([]); setError(""); setKey("");
    setModel(info.online?.provider === pick ? info.online.model : pick === "anthropic" ? "claude-opus-5-5" : "");
    if (provider.key) api.cloudModels(pick).then((r) => setModels(r.models)).catch((e) => setError((e as Error).message));
  }, [pick]);

  const save = async () => {
    setBusy(true); setError("");
    try { const r = await api.saveKey(pick, key); setModels(r.models); setKey(""); reload(); }
    catch (e) { setError((e as Error).message); }
    setBusy(false);
  };
  const company = provider.label.replace(/ \(.*\)$/, "");

  return (
    <>
      {info.online && (
        <label className="switch">
          <span>Use {info.online.model} online<small>Off: ARES thinks only on this laptop. On: both work at once and the faster answer is used.</small></span>
          <input type="checkbox" checked={info.use_online} onChange={async (e) => { await api.setOnline(e.target.checked); reload(); }} />
        </label>
      )}
      <div className="provider-grid">
        {info.cloud.map((c) => (
          <button key={c.id} className={"provider " + (c.id === pick ? "on" : "")} onClick={() => setPick(c.id)}>
            <b>{c.label}</b>
            <span className={"tag " + (c.key ? "on" : "")}>{c.key ? `key ${c.key}` : "no key"}</span>
          </button>
        ))}
      </div>
      <div className="provider-panel">
        <p className="hint">What you say to ARES, and the names of its actions, are sent to {company} to work out what to do.
          The key is stored in Windows Credential Manager, not in a file. <a href={provider.keys} target="_blank" rel="noreferrer">Get a key</a>.</p>
        {pick === "anthropic" && <p className="hint">Claude Code and Claude subscriptions are separate from API access; ARES needs an API key.</p>}
        {pick === "openai" && <p className="hint">ChatGPT and Codex subscriptions are separate from API access; ARES needs an API key.</p>}
        <div className="row">
          <input type="password" autoComplete="off" spellCheck={false}
                 placeholder={provider.key ? `Replace the saved key (${provider.key})` : "Paste the API key"}
                 value={key} onChange={(e) => setKey(e.target.value)} aria-label="API key" />
          <button className="btn primary" disabled={busy || key.trim().length < 8} onClick={save}>{busy ? "Checking…" : "Save key"}</button>
          {provider.key && <button className="btn ghost" onClick={async () => { await api.forgetKey(pick); setModels([]); reload(); }}>Remove key</button>}
        </div>
        {models.length > 0 && (
          <div className="row">
            <select value={model} onChange={(e) => setModel(e.target.value)} aria-label="Model">
              {!models.includes(model) && <option value="">Choose a model</option>}
              {models.map((m) => <option key={m} value={m}>{m}</option>)}
            </select>
            <button className="btn primary" disabled={!model || inUse(pick, model)}
                    onClick={() => use(pick, model)}>{inUse(pick, model) ? "In use" : "Use this model too"}</button>
          </div>
        )}
        {error && <p className="error">{error}</p>}
      </div>
    </>
  );
}
