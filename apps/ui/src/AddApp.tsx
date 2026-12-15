import { useState, type FormEvent } from "react";
import { api, type ConnectorInfo, type RegistryApp } from "./api";

/** Connect any app that isn't listed: search the official MCP registry and add it in one click. */
export function AddApp({ onAdded }: { onAdded: (list: ConnectorInfo[]) => void }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<RegistryApp[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [added, setAdded] = useState("");

  const search = async (event: FormEvent) => {
    event.preventDefault();
    if (!query.trim()) return;
    setBusy(true); setError(""); setAdded("");
    try { setResults(await api.searchApps(query.trim())); }
    catch (e) { setError((e as Error).message); setResults(null); }
    setBusy(false);
  };
  const add = async (app: RegistryApp) => {
    setError("");
    try { onAdded(await api.addApp(app)); setAdded(app.title); }
    catch (e) { setError((e as Error).message); }
  };

  return (
    <div className="add-app">
      <h3>Add an AI agent</h3>
      <p className="hint">Find agents for apps in the official MCP registry, such as Slack, Jira, Figma, Linear and databases.</p>
      <form className="row" onSubmit={search}>
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="For example: Slack, Trello, Postgres" aria-label="App name" />
        <button className="btn primary" disabled={busy || !query.trim()}>{busy ? "Searching…" : "Search"}</button>
      </form>
      {error && <p className="error">{error}</p>}
      {added && <p className="hint ok-text">Added {added}. It is off: add its settings with Connect account, then switch it on.</p>}
      {results && results.length === 0 && <p className="hint">Nothing in the registry for that yet. If the app publishes an
        agent command, add it under Advanced below.</p>}
      {results && results.length > 0 && (
        <div className="app-results">
          {results.map((app) => (
            <article key={app.id + app.version} className="app-result">
              <div>
                <b>{app.title}</b> <span className="hint">{app.id}</span>
                <p className="hint">{app.description}</p>
                <p className="hint">
                  Runs on this laptop with {app.runtime}{!app.runtime_ready && " (not installed)"}
                  {app.env.length > 0 && <> · needs {app.env.map((e) => e.name).join(", ")}</>}
                  {app.repository && <> · <a href={app.repository} target="_blank" rel="noreferrer">source</a></>}
                </p>
              </div>
              <button className="btn" disabled={!app.runtime_ready} onClick={() => add(app)}>Add</button>
            </article>
          ))}
          <p className="hint">Added apps run their own code on this laptop. Add only apps you trust; each stays off until you switch it on,
            and ARES still asks before anything it does.</p>
        </div>
      )}
    </div>
  );
}
