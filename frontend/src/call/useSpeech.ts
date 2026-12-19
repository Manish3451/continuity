// Browser voice for the "Talk" mode: you play the carrier's dispatcher.
//
//   hold to talk ──▶ SpeechRecognition (en-US) ──text──▶ POST /api/calls/{id}/turn
//   agent_text   ◀── speechSynthesis (en-US voice) ◀──────────────┘
//
// Both APIs are built into the browser (free, no key). SpeechRecognition exists in Chrome, Edge
// and Safari (as webkitSpeechRecognition); Firefox has none, so the panel falls back to typing.

import { useCallback, useEffect, useRef, useState } from "react";

// Minimal types: TypeScript's DOM library does not ship SpeechRecognition.
type RecognitionResult = { isFinal: boolean; 0: { transcript: string } };
type RecognitionEvent = { resultIndex: number; results: ArrayLike<RecognitionResult> };
interface Recognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start(): void;
  stop(): void;
  abort(): void;
  onresult: ((e: RecognitionEvent) => void) | null;
  onend: (() => void) | null;
  onerror: ((e: { error: string }) => void) | null;
}
type RecognitionCtor = new () => Recognition;

function recognitionCtor(): RecognitionCtor | null {
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export type MicState = "idle" | "listening" | "speaking";

function pickVoice(): SpeechSynthesisVoice | null {
  const voices = window.speechSynthesis?.getVoices() ?? [];
  const us = voices.filter((v) => v.lang.replace("_", "-") === "en-US");
  const preferred = /Samantha|Google US English|Aria|Jenny|Natural|Online/i;
  return us.find((v) => preferred.test(v.name)) ?? us[0] ?? voices.find((v) => v.lang.startsWith("en")) ?? null;
}

export function useSpeech(onFinal: (text: string) => void) {
  const canListen = typeof window !== "undefined" && recognitionCtor() !== null;
  const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;
  const [state, setState] = useState<MicState>("idle");
  const [interim, setInterim] = useState("");
  const [error, setError] = useState<string | null>(null);
  const rec = useRef<Recognition | null>(null);
  const heard = useRef("");
  const finalCb = useRef(onFinal);
  finalCb.current = onFinal;

  // Voices load asynchronously in Chrome; asking once warms the list.
  useEffect(() => {
    if (!canSpeak) return;
    window.speechSynthesis.getVoices();
    const on = () => window.speechSynthesis.getVoices();
    window.speechSynthesis.addEventListener("voiceschanged", on);
    return () => {
      window.speechSynthesis.removeEventListener("voiceschanged", on);
      window.speechSynthesis.cancel();
      rec.current?.abort();
    };
  }, [canSpeak]);

  /** Speak the agent's line; resolves when it finishes (or at once without TTS). */
  const speak = useCallback((text: string) => new Promise<void>((resolve) => {
    if (!canSpeak || !text) return resolve();
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "en-US";
    const v = pickVoice();
    if (v) u.voice = v;
    u.rate = 1.02;
    u.onstart = () => setState("speaking");
    u.onend = u.onerror = () => { setState((s) => (s === "speaking" ? "idle" : s)); resolve(); };
    window.speechSynthesis.speak(u);
  }), [canSpeak]);

  /** Push-to-talk pressed: stop the agent talking (barge-in) and start listening. */
  const start = useCallback(() => {
    const Ctor = recognitionCtor();
    if (!Ctor || rec.current) return;
    if (canSpeak) window.speechSynthesis.cancel();
    setError(null);
    heard.current = "";
    setInterim("");
    const r = new Ctor();
    r.lang = "en-US";
    r.continuous = true;
    r.interimResults = true;
    r.onresult = (e) => {
      let finals = "";
      let partial = "";
      for (let i = 0; i < e.results.length; i++) {
        const res = e.results[i];
        if (res.isFinal) finals += res[0].transcript;
        else partial += res[0].transcript;
      }
      heard.current = (finals + " " + partial).trim();
      setInterim(heard.current);
    };
    r.onerror = (e) => {
      if (e.error !== "aborted" && e.error !== "no-speech") {
        setError(e.error === "not-allowed" ? "Microphone blocked. Allow it in the browser, or type instead." : `Speech error: ${e.error}`);
      }
    };
    r.onend = () => {
      rec.current = null;
      setState("idle");
      const text = heard.current.trim();
      setInterim("");
      if (text) finalCb.current(text);
    };
    rec.current = r;
    try {
      r.start();
      setState("listening");
    } catch {
      rec.current = null;
    }
  }, [canSpeak]);

  /** Push-to-talk released: stop listening; onend sends what was heard. */
  const stop = useCallback(() => {
    rec.current?.stop();
  }, []);

  return { canListen, canSpeak, state, interim, error, speak, start, stop };
}
