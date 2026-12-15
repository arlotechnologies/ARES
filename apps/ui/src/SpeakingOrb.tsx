import { createElement, useEffect, useRef } from "react";
import type { OrbMood } from "./api";

/* Wrapper for the MIT-licensed <speaking-orb> web component (shipnotes-components),
   loaded from /assets/speaking-orb.js. The orb speaks a line with the browser's voice and
   builds a live caption from particles; when ARES's own engine is already speaking
   (voice mode), the line is shown silently so the two voices never overlap. */

interface OrbElement extends HTMLElement {
  state: string;
  say(text: string, options?: { voice?: SpeechSynthesisVoice; words?: { w: string; start: number; end: number }[] }): void;
  estimate(tokens: string[], start: number): { w: string; start: number; end: number }[];
}

const STATE: Record<OrbMood, string> = {
  idle: "listening", listening: "listening", thinking: "thinking", working: "searching", speaking: "speaking",
};
const FEMALE = /zira|aria|jenny|neerja|sonia|libby|natasha|samantha|heera|swara|female|woman/i;

/** A female voice, natural ones first; the voice chosen in Settings wins when the browser has it. */
function pickVoice(preferred: string): SpeechSynthesisVoice | undefined {
  if (!("speechSynthesis" in window)) return undefined;
  const voices = speechSynthesis.getVoices();
  const key = preferred.replace(/^Microsoft\s+/i, "").replace(/\s+Desktop$/i, "").trim().toLowerCase();
  const chosen = key && voices.find((v) => v.name.toLowerCase().includes(key));
  if (chosen) return chosen;
  const women = voices.filter((v) => FEMALE.test(v.name) && v.lang.startsWith("en"));
  return women.find((v) => /natural|neural/i.test(v.name)) ?? women[0];
}

export interface Line { id: number; text: string; seconds?: number }

export function SpeakingOrb({ mood, line, silent, voice, onEnd }: {
  mood: OrbMood; line: Line | null; silent: boolean; voice: string; onEnd: () => void;
}) {
  const ref = useRef<OrbElement | null>(null);
  const spoken = useRef(0);
  const ended = useRef(onEnd);
  ended.current = onEnd;

  useEffect(() => {
    const orb = ref.current;
    if (!orb) return;
    const done = () => ended.current();
    orb.addEventListener("end", done);
    if ("speechSynthesis" in window) speechSynthesis.getVoices();     // start loading the voice list
    return () => { orb.removeEventListener("end", done); if ("speechSynthesis" in window) speechSynthesis.cancel(); };
  }, []);

  // A new reply: speak it (or caption it silently when the engine is the one talking).
  useEffect(() => {
    const orb = ref.current;
    if (!orb || !line || line.id === spoken.current || typeof orb.say !== "function") return;
    spoken.current = line.id;
    const text = line.text.slice(0, 500);
    if (silent) {
      // The engine is speaking this line: caption it in step with the audio, without a second voice.
      const words = orb.estimate(text.trim().split(/\s+/).filter(Boolean), 0);
      const total = words.length ? words[words.length - 1].end : 0;
      const scale = line.seconds && total ? line.seconds / total : 1;
      orb.say(text, { words: words.map((w) => ({ w: w.w, start: w.start * scale, end: w.end * scale })) });
    }
    else orb.say(text, { voice: pickVoice(voice) });
  }, [line, silent, voice]);

  // Everything except speaking follows the engine's mood; speaking is driven by say().
  useEffect(() => {
    const orb = ref.current;
    if (!orb) return;
    if (mood === "speaking") return;
    if (mood !== "idle" && "speechSynthesis" in window) speechSynthesis.cancel();   // barge-in: a new turn began
    orb.setAttribute("state", STATE[mood]);
    orb.setAttribute("level", mood === "listening" ? "0.75" : mood === "idle" ? "0.18" : "0.5");
  }, [mood]);

  return createElement("speaking-orb", { ref, class: "speaking-orb", rest: "listening", state: "listening", level: "0.18" });
}
