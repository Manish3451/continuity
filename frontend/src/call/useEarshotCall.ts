// The in-app voice call: Earshot's agent speaks in the voice you picked and leads the call; you answer
// into your mic as the carrier. Everything happens on this page; Earshot runs underneath.
//
//   CallPage ─ POST /api/tasks/{id}/earshot ─▶ Continuity ─▶ Earshot: job (load, ask, allowed answers)
//      │◀──────────────── {job_id, ws_url} ──────────────────┘
//      └─ WebSocket ws_url?code=<your sign-in token>  (same Google login as Earshot)
//           ─▶ {"type":"start", "case":"freight_followup", "awb": job_id, "voice": "uk_female"}
//           ─▶ mic: 16 kHz 16-bit PCM, nonstop            ◀─ agent's voice: 24 kHz PCM chunks
//           ◀─ {"type":"state"|"transcript"|"agent"|"barge_in"|"error", ...}   (05-earshot duplex_routes.py)
//   Confirmations go Earshot ─▶ Continuity by webhook; the page sees them by re-reading the load.
import { useEffect, useRef, useState } from "react";
import { authHeaders, token } from "../auth";
import { MicStreamer, Player } from "./earshotAudio";

export type Voice = "us_female" | "us_male" | "us_female_2" | "us_male_2" | "uk_female" | "uk_male";
/** The six English voices Earshot allows on a freight call (05-earshot backend/app/rescue/agent.py SPEAKERS). */
export const VOICES: { id: Voice; name: string; accent: string }[] = [
  { id: "us_female", name: "Ava", accent: "US English, female" },
  { id: "us_male", name: "Michael", accent: "US English, male" },
  { id: "us_female_2", name: "Bella", accent: "US English, female" },
  { id: "us_male_2", name: "Ryan", accent: "US English, male" },
  { id: "uk_female", name: "Emma", accent: "UK English, female" },
  { id: "uk_male", name: "George", accent: "UK English, male" },
];

export type LiveLine = { who: "agent" | "party"; text: string };
export type LiveState = "idle" | "connecting" | "listening" | "hearing" | "thinking" | "speaking" | "ended";

export function useEarshotCall() {
  const [state, setState] = useState<LiveState>("idle");
  const [lines, setLines] = useState<LiveLine[]>([]);
  const [partial, setPartial] = useState("");
  const [error, setError] = useState<string | null>(null);
  const ws = useRef<WebSocket | null>(null);
  const mic = useRef<MicStreamer | null>(null);
  const player = useRef<Player | null>(null);

  useEffect(() => () => hangUp(), []); // leaving the page ends the call

  function onMessage(m: MessageEvent) {
    if (m.data instanceof ArrayBuffer) {
      player.current?.push(m.data);
      return;
    }
    const e = JSON.parse(m.data);
    if (e.type === "state") setState(e.state);
    else if (e.type === "partial") setPartial(e.text);
    else if (e.type === "transcript") {
      setPartial("");
      if (e.text) setLines((ls) => [...ls, { who: "party", text: e.text }]);
    } else if (e.type === "transcript_merged") {
      setLines((ls) => {
        const i = ls.map((l) => l.who).lastIndexOf("party");
        return i < 0 ? ls : ls.map((l, j) => (j === i ? { who: "party", text: e.text } : l));
      });
    } else if (e.type === "turn_taken_back") {
      setLines((ls) => {
        const a = ls.map((l) => l.who).lastIndexOf("agent");
        return a < 0 ? ls : ls.filter((_, i) => i !== a);
      });
    } else if (e.type === "barge_in") player.current?.stop(); // you talked over the agent: silence it now
    else if (e.type === "agent" && e.turn?.say) setLines((ls) => [...ls, { who: "agent", text: e.turn.say }]);
    else if (e.type === "error") setError(e.message);
  }

  async function start(wsUrl: string, jobId: string, voice: Voice) {
    hangUp();
    setError(null);
    setLines([]);
    setPartial("");
    setState("connecting");
    try {
      player.current = new Player();
      await player.current.resume(); // inside the click: browsers only play audio after one
      await authHeaders(); // refreshes the sign-in token if it is about to expire
      const t = token();
      const sock = new WebSocket(t ? `${wsUrl}?code=${encodeURIComponent(t)}` : wsUrl);
      sock.binaryType = "arraybuffer";
      sock.onmessage = onMessage;
      sock.onclose = (ev) => {
        if (ev.code === 4401) setError("Earshot did not accept the sign-in. Sign out, sign in again, and retry.");
        setState((s) => (s === "connecting" ? "idle" : "ended"));
      };
      await new Promise<void>((ok, fail) => {
        sock.onopen = () => ok();
        sock.onerror = () => fail(new Error("Could not reach Earshot's voice service."));
      });
      ws.current = sock;
      mic.current = new MicStreamer();
      await mic.current.start((pcm) => sock.readyState === WebSocket.OPEN && sock.send(pcm));
      sock.send(JSON.stringify({ type: "start", case: "freight_followup", awb: jobId, voice }));
    } catch (e) {
      const err = e as Error;
      setError(err.name === "NotAllowedError" ? "Microphone blocked: allow it from the icon left of the address bar." : err.message);
      hangUp();
      setState("idle");
    }
  }

  function hangUp() {
    mic.current?.stop();
    mic.current = null;
    player.current?.stop();
    ws.current?.close();
    ws.current = null;
    setState((s) => (s === "idle" || s === "connecting" ? s : "ended"));
  }

  const active = state !== "idle" && state !== "ended";
  return { state, active, lines, partial, error, start, hangUp };
}
