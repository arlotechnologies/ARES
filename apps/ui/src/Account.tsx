import { useState } from "react";
import { api, type ConnectorInfo } from "./api";

/** Connect a connector to the user's real account: tokens go to Windows Credential Manager, then it is tested. */
export function Account({ c, onChange }: { c: ConnectorInfo; onChange: (list: ConnectorInfo[]) => void }) {
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!c.fields?.length) return null;
  const connected = c.account?.ok;

  const connect = async () => {
    setBusy(true); setError("");
    try { onChange(await api.configureConnector(c.name, values)); setValues({}); setOpen(false); }
    catch (e) { setError((e as Error).message); }
    setBusy(false);
  };

  return (
    <div className="account">
      <div className="account-line">
        <span className={"tag " + (connected ? "on" : c.account ? "error" : "")}>
          {connected ? c.account!.message : c.account ? "Not connected" : "No account yet"}</span>
        <button className="link" onClick={() => setOpen(!open)}>{open ? "Close" : connected ? "Change" : "Connect account"}</button>
        {c.account && <button className="link danger" onClick={async () => onChange(await api.disconnectConnector(c.name))}>Disconnect</button>}
      </div>
      {open && (
        <form className="account-form" onSubmit={(e) => { e.preventDefault(); connect(); }}>
          {c.fields.map((f) => (
            <label key={f.name}>
              <span>{f.label[0].toUpperCase() + f.label.slice(1)}
                {f.help && <> · <a href={f.help} target="_blank" rel="noreferrer">where to get it</a></>}</span>
              <input type={f.secret ? "password" : "text"} autoComplete="off" spellCheck={false}
                     placeholder={f.secret && f.set ? "Saved. Leave empty to keep it." : f.placeholder}
                     value={values[f.name] ?? (f.secret ? "" : f.value)}
                     onChange={(e) => setValues({ ...values, [f.name]: e.target.value })} />
            </label>
          ))}
          <p className="hint">Tokens and passwords are kept in Windows Credential Manager on this laptop, never in a file.</p>
          <div className="row"><button className="btn primary" disabled={busy}>{busy ? "Checking…" : "Connect"}</button></div>
          {error && <p className="error">{error}</p>}
        </form>
      )}
    </div>
  );
}
