// Talks to the local ARES server. Every call carries the session token from the page.
const TOKEN = document.querySelector<HTMLMetaElement>('meta[name="ares-token"]')?.content ?? "";

export type OrbMood = "idle" | "listening" | "thinking" | "working" | "speaking";

export interface Reply {
  kind: "done" | "chat" | "confirm" | "refused" | "clarify" | "cancelled" | "error" | "unknown";
  text: string;
  tool?: string | null;
  challenge?: string | null;
}

export interface SessionSummary {
  id: string; started: number; first: string; requests: number; done: number; not_done: number; minutes: number;
  top: string[]; done_items: string[]; not_done_items: { said: string; why: string }[]; current?: boolean;
}
export interface SessionList { enabled: boolean; folder: string; sessions: SessionSummary[] }
export interface SessionDetail extends SessionSummary {
  entries: { t: number; said: string; kind: string; reply: string; tool: string }[];
}
export interface LocalEngine { id: string; label: string; running: boolean; installed?: boolean; base: string; models: string[] }
export interface CloudProvider { id: string; label: string; keys: string; key: string }
export interface IntelligenceInfo { provider: string; model: string; local: LocalEngine[]; cloud: CloudProvider[];
  online: { provider: string; model: string } | null; use_online: boolean }
export interface RegistryApp {
  id: string; title: string; description: string; version: string; repository: string; command: string[];
  env: { name: string; help: string; secret: boolean; required: boolean }[]; runtime: string; runtime_ready: boolean;
}
export type Theme = "system" | "light" | "dark";
export interface Status {
  theme: Theme;
  avatar?: boolean;
  permissions: Record<string, boolean>;
  file_roots: string[];
  sandbox_dir: string;
  dry_run: boolean;
  pending: { prompt: string; challenge: string | null; tool: string } | null;
  llm: boolean;
  model: string;
  setup_done: boolean;
  destructive_left: number;
  voice: { available: boolean; running: boolean; reason: string; tts_voice: string };
  connectors?: ConnectorInfo[];
}

export interface ConnectorTool { name: string; description: string; risk: string }
export interface ConnectorInfo {
  name: string; title: string; kind: "built-in" | "plugin" | "mcp"; trusted?: boolean;
  description: string; note: string; enabled: boolean; error: string;
  tools: ConnectorTool[];
  fields?: { name: string; label: string; secret: boolean; help: string; placeholder: string; set: boolean; value: string }[];
  account?: { ok: boolean; message: string } | null;
  avatar?: { type: string; color: string; hat?: string; glasses?: string; headphones?: boolean; bowTie?: boolean };
}

export interface Tier { model: string; label: string; size_gb: number; note: string }
export interface Pull { active: boolean; model: string; percent: number; status: string; error: string }
export interface Job { active: boolean; percent?: number; status: string; error: string }
export interface Engine {
  installed: boolean; running: boolean; current: string; current_ready: boolean;
  models: { name: string; size_gb: number }[]; pull: Pull; install: Job; can_install: boolean;
}
export interface VoiceList { voices: Voice[]; natural_ready: boolean; download: Job }
export interface SystemInfo {
  hardware: { cpu: string; cores: number; ram_gb: number; vram_gb: number; free_disk_gb: number;
              gpus: { name: string; vram_gb: number }[]; os: string };
  recommended: { model: string; label: string; reason: string; disk_ok: boolean };
  tiers: Tier[];
  engine: Engine;
}
export interface Voice { name: string; label: string; gender: string; language: string; engine: string }
export interface Memories { facts: { id: number; ts: number; text: string }[]; city: string;
  obsidian: { enabled: boolean; vault: string; open_uri: string } }
export interface LogRow { ts: number; text: string; tool: string | null; outcome: string; message: string }

async function call<T>(path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { headers: { "X-ARES-Token": TOKEN } };
  if (body !== undefined) {
    init.method = "POST";
    init.headers = { ...init.headers, "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  const reply = await fetch(path, init);
  const data = await reply.json();
  if (!reply.ok) throw new Error(data.error ?? "ARES is not answering.");
  return data as T;
}

export const api = {
  checkMic: () => call<{ status: string; device: string }>("/api/microphone/check", {}),
  state: () => call<Status>("/api/state"),
  system: () => call<SystemInfo>("/api/system"),
  voices: () => call<VoiceList>("/api/voices"),
  installEngine: () => call<Engine>("/api/engine/install", {}),
  downloadVoice: () => call<Job>("/api/voice/download", {}),
  theme: (theme: Theme) => call<Status>("/api/theme", { theme }),
  sessions: () => call<SessionList>("/api/sessions"),
  session: (id: string) => call<SessionDetail>("/api/sessions/" + encodeURIComponent(id)),
  deleteSession: (id: string) => call<{ ok: boolean }>("/api/sessions/delete", { id }),
  keepHistory: (value: boolean) => call<{ ok: boolean }>("/api/sessions/enable", { value }),
  openSessions: () => call<{ ok: boolean }>("/api/sessions/open_folder", {}),
  intelligence: () => call<IntelligenceInfo>("/api/intelligence"),
  saveKey: (provider: string, key: string) => call<{ models: string[]; key: string }>("/api/intelligence/key", { provider, key }),
  forgetKey: (provider: string) => call<{ ok: boolean }>("/api/intelligence/forget", { provider }),
  cloudModels: (provider: string) => call<{ models: string[] }>("/api/intelligence/models", { provider }),
  useModel: (provider: string, model: string) => call<{ ok: boolean }>("/api/intelligence/use", { provider, model }),
  voiceGuard: () => call<any>("/api/voiceguard"),
  downloadGuard: () => call<any>("/api/voiceguard/download", {}),
  guardSettings: (s: { noise_filter?: boolean; owner_only?: boolean; threshold?: number; stt_online?: boolean }) => call<any>("/api/voiceguard/settings", s),
  startEnrol: () => call<any>("/api/voiceguard/enrol", {}),
  cancelEnrol: () => call<any>("/api/voiceguard/cancel", {}),
  forgetVoice: () => call<any>("/api/voiceguard/forget", {}),
  greet: () => call<{ ok: boolean }>("/api/greet", {}),
  learning: () => call<{ rules: unknown[] }>("/api/learning"),
  memories: () => call<Memories>("/api/memories"),
  forgetMemory: (id: number) => call<Memories>("/api/memories/delete", { id }),
  setCity: (city: string) => call<Memories>("/api/memories/city", { city }),
  setObsidian: (enabled: boolean) => call<Memories>("/api/obsidian", { enabled }),
  exportLearning: () => call<{ path: string; count: number }>("/api/learning/export", {}),
  importLearning: (url: string) => call<{ added: number }>("/api/learning/import", { url }),
  setOnline: (value: boolean) => call<{ use_online: boolean }>("/api/intelligence/online", { value }),
  quit: () => call<{ ok: boolean }>("/api/quit", {}),
  log: () => call<LogRow[]>("/api/log"),
  command: (text: string) => call<Reply>("/api/command", { text }),
  stop: () => call<Reply>("/api/stop", {}),
  permission: (name: string, value: boolean) => call<Status>("/api/permission", { name, value }),
  folders: (roots: string[], sandbox: string) => call<Status>("/api/folders", { roots, sandbox }),
  dryRun: (value: boolean) => call<Status>("/api/dry_run", { value }),
  startEngine: () => call<Engine>("/api/engine/start", {}),
  pull: (model: string) => call<Engine>("/api/model/pull", { model }),
  select: (model: string) => call<Engine>("/api/model/select", { model }),
  voice: (name: string) => call<Status>("/api/voice", { name }),
  fullAccess: () => call<Status>("/api/full_access", {}),
  listen: () => call<{ ok: boolean }>("/api/listen", {}),
  say: (text: string) => call<{ ok: boolean }>("/api/say", { text }),
  setupDone: (value = true) => call<Status>("/api/setup_done", { value }),
  connectors: () => call<ConnectorInfo[]>("/api/connectors"),
  enableConnector: (name: string, value: boolean) => call<ConnectorInfo[]>("/api/connectors/enable", { name, value }),
  trustConnector: (name: string, value: boolean) => call<ConnectorInfo[]>("/api/connectors/trust", { name, value }),
  configureConnector: (name: string, values: Record<string, string>) => call<ConnectorInfo[]>("/api/connectors/configure", { name, values }),
  searchApps: (q: string) => call<RegistryApp[]>("/api/connectors/registry?q=" + encodeURIComponent(q)),
  addApp: (entry: RegistryApp) => call<ConnectorInfo[]>("/api/connectors/registry/add", { entry }),
  disconnectConnector: (name: string) => call<ConnectorInfo[]>("/api/connectors/disconnect", { name }),
  addMcpConnector: (name: string, command: string) => call<ConnectorInfo[]>("/api/connectors/mcp/add", { name, command }),
  removeMcpConnector: (name: string) => call<ConnectorInfo[]>("/api/connectors/mcp/remove", { name }),
  events: () => new EventSource("/events?token=" + encodeURIComponent(TOKEN)),
};
