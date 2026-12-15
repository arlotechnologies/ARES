import { useEffect, useState } from "react";
import { BotAvatar } from "bot-avatars";
import { api, type Theme } from "./api";
import type { Ares } from "./useAres";

/** True when this page is the ARES desktop window (opened by ares.desktop), not a browser tab. */
export const isDesktop = () => new URLSearchParams(location.search).get("app") === "desktop";

/** Follows the saved preference; "system" follows Windows' light or dark setting live. */
export function useTheme(pref: Theme | undefined): "light" | "dark" {
  const query = "(prefers-color-scheme: dark)";
  const [system, setSystem] = useState<"light" | "dark">(() => (matchMedia(query).matches ? "dark" : "light"));
  useEffect(() => {
    const media = matchMedia(query);
    const update = () => setSystem(media.matches ? "dark" : "light");
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  const resolved = !pref || pref === "system" ? system : pref;
  useEffect(() => {
    document.documentElement.dataset.theme = resolved;
    document.documentElement.style.colorScheme = resolved;
  }, [resolved]);
  return resolved;
}

const ICONS: Record<Theme, JSX.Element> = {
  system: <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="12" rx="2.5" /><path d="M8 20h8M12 16v4" /></svg>,
  light: <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4" /><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" /></svg>,
  dark: <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" /></svg>,
};
const NAMES: Record<Theme, string> = { system: "Match Windows", light: "Light", dark: "Dark" };

export function ThemeSwitch({ ares }: { ares: Ares }) {
  const current = ares.status?.theme ?? "system";
  return (
    <div className="theme-switch" role="radiogroup" aria-label="Appearance">
      {(Object.keys(NAMES) as Theme[]).map((t) => (
        <button key={t} role="radio" aria-checked={current === t} title={NAMES[t]} className={current === t ? "on" : ""}
                onClick={async () => ares.setStatus(await api.theme(t))}>{ICONS[t]}</button>
      ))}
    </div>
  );
}

export function ThemeCards({ ares }: { ares: Ares }) {
  const current = ares.status?.theme ?? "system";
  return (
    <div className="theme-cards" role="radiogroup" aria-label="Appearance">
      {(Object.keys(NAMES) as Theme[]).map((t) => (
        <button key={t} role="radio" aria-checked={current === t} className={"theme-card " + (current === t ? "on" : "")}
                onClick={async () => ares.setStatus(await api.theme(t))}>
          <span className={"swatch " + t}><i /><i /><i /></span>
          <span className="theme-name">{ICONS[t]} {NAMES[t]}</span>
        </button>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ AI agent avatars
   Every agent gets its own body, colour and accessory, so no two look alike. They follow
   the pointer with their eyes, hop when clicked, look around while switched on and doze while off. */
type Avatar = { type: string; color?: string; hat?: string; glasses?: string; headphones?: boolean; bowTie?: boolean; shading?: string };
const AVATARS: Record<string, Avatar> = {
  whatsapp: { type: "puddle", color: "#25D366" },
  gmail: { type: "cloud", color: "#EA4335", bowTie: true },
  google_meet: { type: "circle", color: "#00A884", headphones: true },
  spotify: { type: "blob", color: "#1DB954", headphones: true },
  youtube: { type: "clover", color: "#FF2D2D", hat: "party" },
  github: { type: "cat", color: "#3D4450", glasses: "round" },
  discord: { type: "droid", color: "#5865F2", headphones: true },
  twitter: { type: "triangle", color: "#1F1F23", glasses: "shades" },
  linkedin: { type: "square", color: "#0A66C2", bowTie: true },
  maps: { type: "drop", color: "#34A853", hat: "beanie" },
  notion: { type: "pebble", color: "#EDEAE4", glasses: "square" },
  sheets: { type: "flower", color: "#0F9D58" },
  calculator: { type: "hexagon", color: "#FF8A5B", glasses: "round" },
  converter: { type: "pill", color: "#6C63FF" },
  clipboard: { type: "ghost" },
  processes: { type: "mech", color: "#64748B" },
  sysinfo: { type: "alien", color: "#A3E635" },
  calendar: { type: "star", color: "#FFC83D", hat: "beret" },
  weather: { type: "cloud", color: "#7DD3FC" },
  news: { type: "square", color: "#F97316", glasses: "square" },
  music: { type: "blob", color: "#EC4899", headphones: true },
  timer: { type: "circle", color: "#F59E0B" },
  translate: { type: "alien", color: "#22D3EE", glasses: "round" },
  screen: { type: "mech", color: "#8B5CF6" },
  wifi: { type: "drop", color: "#38BDF8" },
  power: { type: "hexagon", color: "#EF4444" },
  windows: { type: "square", color: "#0078D4", hat: "crown" },
  chatgpt: { type: "droid", color: "#10A37F", headphones: true },
  grok: { type: "alien", color: "#384252", glasses: "round" },
};
const SPARE = ["clover", "flower", "triangle", "blob", "circle", "drop", "star", "droid", "alien", "hexagon", "cat", "cloud", "pill", "pebble", "puddle"];

function pick(name: string): Avatar {
  if (AVATARS[name]) return AVATARS[name];
  let hash = 0;
  for (const ch of name) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return { type: SPARE[hash % SPARE.length], color: `hsl(${hash % 360} 70% 58%)` };
}

/** How a connector feels right now; each mood is a different body language. */
export type Mood = "asleep" | "idle" | "happy" | "busy" | "sad";

const MOTION: Record<Mood, Record<string, unknown>> = {
  // switched off: head down, lids shut, slow breaths
  asleep: { state: "sleeping", speed: 0.8 },
  // on and waiting: looks round the room, glances at you, an occasional spinning jump
  idle: { state: "default", turn: 1.35, jumpEvery: 7, jumpHeight: 24, jumpSquashEase: "bouncy", whirl: 0 },
  // just switched on: a burst of joy, big bouncy hops with a spin and a motion trail
  happy: { state: "working", speed: 1.35, jumpHeight: 36, jumpSpin: 1, jumpSquash: 1.4, jumpSquashEase: "bouncy",
           jumpRiseEase: "bouncy", whirl: 1, whirlLength: 1.3 },
  // one of its actions is running: hopping, smiling, the odd laugh
  busy: { state: "working", speed: 1.15, jumpHeight: 22, whirl: 0.6 },
  // something went wrong: head hung, colour drained, no hopping
  sad: { state: "default", paused: true, pose: { yaw: -0.15, pitch: -0.5 }, brightness: 0.82, saturation: 0.7, interactive: false },
};

export function ConnectorAvatar({ name, mood, size = 60, look }: { name: string; mood: Mood; size?: number; look?: Avatar }) {
  const a = look ?? pick(name);   // the server's look, shared with the on-screen avatar
  const motion = MOTION[mood];
  return (
    <BotAvatar type={a.type as never} color={a.color} hat={(a.hat ?? "none") as never}
               glasses={(a.glasses ?? "none") as never} headphones={a.headphones} bowTie={a.bowTie}
               face="mouth" size={size} shading="plastic" depth={1.05} roundness={0.95}
               rim={0.9} spread={1.05} saturation={1.35}
               theme="auto" aria-label={`${name} AI agent, ${mood}`} {...(motion as object)} />
  );
}
