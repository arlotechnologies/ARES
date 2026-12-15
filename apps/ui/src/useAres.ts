import { useCallback, useEffect, useRef, useState } from "react";
import { api, type OrbMood, type Pull, type Reply, type Status } from "./api";

export interface Message { id: number; from: "you" | "ares"; text: string; kind?: Reply["kind"]; tool?: string | null }

let nextId = 1;

/** One shared connection to ARES: status, orb mood, conversation, and actions. */
export function useAres() {
  const [status, setStatus] = useState<Status | null>(null);
  const [mood, setMood] = useState<OrbMood>("idle");
  const [messages, setMessages] = useState<Message[]>([]);
  const [last, setLast] = useState<Reply | null>(null);
  const [heard, setHeard] = useState("");
  const [pull, setPull] = useState<Pull | null>(null);
  const [jobs, setJobs] = useState<Record<string, { active: boolean; percent?: number; status: string; error: string }>>({});
  const [spoken, setSpoken] = useState<{ id: number; text: string; seconds?: number } | null>(null);
  const [offline, setOffline] = useState(false);
  const typing = useRef(false);            // a typed command is in flight: its reply comes from fetch
  const settle = useRef<number | undefined>(undefined);

  const refresh = useCallback(async () => {
    try { setStatus(await api.state()); setOffline(false); } catch { setOffline(true); }
  }, []);

  const show = useCallback((reply: Reply) => {
    setLast(reply);
    if (reply.text) setMessages((m) => [...m, { id: nextId++, from: "ares", text: reply.text, kind: reply.kind, tool: reply.tool }]);
    window.clearTimeout(settle.current);
    if (reply.kind === "confirm") { setMood("listening"); return; }
    setMood("speaking");
    // Fallback only: the orb reports the real end of speech through settle().
    settle.current = window.setTimeout(() => setMood("idle"), Math.min(40000, 2500 + reply.text.length * 90));
  }, []);

  const send = useCallback(async (text: string) => {
    const clean = text.trim();
    if (!clean) return;
    typing.current = true;
    setHeard(clean);
    setMessages((m) => [...m, { id: nextId++, from: "you", text: clean }]);
    setMood("thinking");
    try { show(await api.command(clean)); }
    catch { show({ kind: "error", text: "ARES is not answering. Is it still running?" }); }
    finally { typing.current = false; refresh(); }
  }, [refresh, show]);

  const stop = useCallback(async () => {
    typing.current = true;
    try { show(await api.stop()); } catch { /* shown as offline by refresh */ }
    finally { typing.current = false; refresh(); }
  }, [refresh, show]);

  useEffect(() => {
    // In the desktop window, tell ARES the window is still open; closing it quits ARES completely.
    if (new URLSearchParams(location.search).get("app") !== "desktop") return;
    const ping = () => fetch("/api/ping?token=" + encodeURIComponent(document.querySelector<HTMLMetaElement>('meta[name="ares-token"]')?.content ?? "")).catch(() => undefined);
    ping();
    const timer = window.setInterval(ping, 4000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    refresh();
    const source = api.events();
    source.onmessage = (message) => {
      const event = JSON.parse(message.data);
      if (event.type === "pull") { setPull(event as Pull); return; }
      if (["engine", "voice_download", "guard_download", "enrol", "voice_rejected", "mic_check"].includes(event.type)) {
        setJobs((j) => ({ ...j, [event.type]: event }));
        if (event.status === "done") refresh();
        return;
      }
      if (event.type === "spoken") {         // the engine's voice has just started a sentence
        window.clearTimeout(settle.current);
        setMood("speaking");
        setSpoken({ id: nextId++, text: event.text, seconds: event.seconds ?? undefined });
        settle.current = window.setTimeout(() => setMood("idle"), ((event.seconds ?? 6) + 1.5) * 1000);
        return;
      }
      if (event.type === "state") {
        // "idle" arrives right after a reply; let the speaking animation finish instead.
        if (event.state !== "idle") { window.clearTimeout(settle.current); setMood(event.state); }
        return;
      }
      if (typing.current) return;          // typed commands are rendered from their own reply
      if (event.type === "heard") {
        setHeard(event.text);
        setMessages((m) => [...m, { id: nextId++, from: "you", text: event.text }]);
      } else if (event.type === "response") {
        show(event as Reply); refresh();
      } else if (event.type === "announce") {
        show({ kind: "done", text: event.text });
      }
    };
    source.onerror = () => setOffline(true);
    source.onopen = () => setOffline(false);
    return () => source.close();
  }, [refresh, show]);

  /** The orb finished speaking a line. */
  const settleNow = useCallback(() => { window.clearTimeout(settle.current); setMood((m) => (m === "speaking" ? "idle" : m)); }, []);

  /** Start a fresh conversation on screen (the History tab keeps the record). */
  const newChat = useCallback(() => setMessages([]), []);
  /** Bring back today's conversation after the window was closed. */
  const restore = useCallback((entries: { said: string; reply: string; kind: string; tool: string }[]) => {
    setMessages((m) => m.length ? m : entries.flatMap((e) => [
      { id: nextId++, from: "you" as const, text: e.said },
      { id: nextId++, from: "ares" as const, text: e.reply, kind: e.kind as Reply["kind"], tool: e.tool || null }]));
  }, []);

  return { status, mood, messages, last, heard, pull, jobs, spoken, offline, send, stop, refresh, setStatus, settle: settleNow, newChat, restore };
}

export type Ares = ReturnType<typeof useAres>;
