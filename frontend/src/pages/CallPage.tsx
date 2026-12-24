// Call page: one follow-up task, called by the agent. The logic is the old call drawer's, laid out
// as the approved mock-up: queue │ transcript + reply box │ how to call + what was captured.
//
//   primary:  Call with the voice agent, ON THIS PAGE (Earshot underneath; call/useEarshotCall.ts)
//               pick a voice ─▶ POST /tasks/{id}/earshot ─▶ WebSocket to Earshot (mic in, agent's voice out)
//               the agent leads the call; poll GET /loads/{id} every 2 s for the confirmations it records
//   phone:    Call by phone (Twilio; docs/PHONE.md), disabled until /api/health says phone_ready
//               POST /tasks/{id}/phone ─▶ poll GET /loads/{id} every 2 s ─▶ CallRecord (mode "phone") fills in
//   test it here: Simulate (persona) | Talk (browser voice) | Type
//   every confirmation quotes the carrier's exact words; the load updates when an exception closes
//
// URL: #/loads/LD-1042/call?task=<task id>. Esc hangs up and goes back to the load's follow-ups.

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, type CallRecord, type EarshotJob, type FollowUpTask, type LoadDetail, type Persona } from "../api";
import ConfirmationCard from "../call/ConfirmationCard";
import { useEarshotCall, VOICES, type Voice } from "../call/useEarshotCall";
import Transcript from "../call/Transcript";
import { useSpeech } from "../call/useSpeech";
import { ThreePane } from "../components/Shell";
import { TaskTag } from "../components/ui";
import { exceptionName, humanize, showValue } from "../format";
import { go, href } from "../router";

type Mode = "simulate" | "talk" | "type";
const STEP_MS = 700; // pace of the simulated transcript, one turn at a time
const POLL_MS = 2000; // how often we re-read the load while Earshot runs the call
const isEarshot = (c: CallRecord | null) => !!c && c.id.startsWith("earshot-");
const isPhone = (c: CallRecord | null) => !!c && c.mode === "phone";

export default function CallPage({ load, task, onLoad }: { load: LoadDetail; task: FollowUpTask; onLoad: (l: LoadDetail) => void }) {
  const lastCall = [...load.calls].reverse().find((c) => c.task_id === task.id) ?? null;
  const [mode, setMode] = useState<Mode>("simulate");
  const [call, setCall] = useState<CallRecord | null>(lastCall);
  const [shown, setShown] = useState(lastCall?.turns.length ?? 0);
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [persona, setPersona] = useState("cooperative");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resolvedNote, setResolvedNote] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const timer = useRef<number | null>(null);
  const [earshotUp, setEarshotUp] = useState<boolean | null>(null);
  const [job, setJob] = useState<EarshotJob | null>(null);
  const [voice, setVoice] = useState<Voice>(() => (localStorage.getItem("voice") as Voice) || "us_female");
  const voiceCall = useEarshotCall();
  const [phoneReady, setPhoneReady] = useState(false);
  // The Twilio call we are watching (also one still running when the page is reopened).
  const [phoneCallId, setPhoneCallId] = useState<string | null>(isPhone(lastCall) && lastCall?.status === "active" ? lastCall.id : null);
  // "live" = a call THIS page drives turn by turn. Earshot and phone calls are driven elsewhere.
  const live = call?.status === "active" && !isEarshot(call) && !isPhone(call);
  const phoneActive = isPhone(call) && call?.status === "active";
  const waiting = job !== null && !(isEarshot(call) && call?.ended_at);
  const partyName = task.contact?.name ?? "Carrier";
  const id = load.summary.load_id;

  useEffect(() => {
    api.personas().then(setPersonas).catch(() => setPersonas([]));
    api.health().then((h) => { setEarshotUp(!!h.earshot); setPhoneReady(h.phone_ready === true); })
      .catch(() => setEarshotUp(false));
    return () => { if (timer.current) window.clearInterval(timer.current); };
  }, []);

  const applyLoad = useCallback((next: LoadDetail) => {
    const before = load.exceptions.find((e) => e.code === task.exception_code);
    const after = next.exceptions.find((e) => e.code === task.exception_code);
    if (before && after && !before.resolved && after.resolved) setResolvedNote(after.resolution ?? "Exception resolved.");
    onLoad(next);
  }, [load, task.exception_code, onLoad]);
  const applyLoadRef = useRef(applyLoad);
  useEffect(() => { applyLoadRef.current = applyLoad; }, [applyLoad]);

  // Earshot: poll the load until the Earshot call has ended (or the page closes)
  useEffect(() => {
    if (!job) return;
    const callId = `earshot-${job.job_id}`;
    let stopped = false;
    const poll = window.setInterval(async () => {
      try {
        const next = await api.load(task.load_id);
        if (stopped) return;
        const rec = next.calls.find((c) => c.id === callId);
        if (rec) { setCall(rec); setShown(rec.turns.length); }
        applyLoadRef.current(next);
        if (rec?.ended_at) window.clearInterval(poll);
      } catch { /* a missed poll is fine; the next one tries again */ }
    }, POLL_MS);
    return () => { stopped = true; window.clearInterval(poll); };
  }, [job, task.load_id]);

  // Phone: poll the load until the phone call's record has ended (or the page closes)
  useEffect(() => {
    if (!phoneCallId) return;
    let stopped = false;
    const poll = window.setInterval(async () => {
      try {
        const next = await api.load(task.load_id);
        if (stopped) return;
        const rec = next.calls.find((c) => c.id === phoneCallId);
        if (rec) { setCall(rec); setShown(rec.turns.length); }
        applyLoadRef.current(next);
        if (rec?.status === "ended") window.clearInterval(poll);
      } catch { /* a missed poll is fine; the next one tries again */ }
    }, POLL_MS);
    return () => { stopped = true; window.clearInterval(poll); };
  }, [phoneCallId, task.load_id]);

  const run = useCallback(async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  }, []);

  const sendTurn = useCallback((text: string) => run(async () => {
    if (!call) return;
    setCall({ ...call, turns: [...call.turns, { speaker: "party", text, at: new Date().toISOString() }] });
    setShown((n) => n + 1);
    const r = await api.turn(call.id, text);
    setCall(r.call);
    setShown(r.call.turns.length);
    applyLoad(r.load);
    if (mode === "talk") await speech.speak(r.agent_text);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [call, mode, applyLoad, run]);

  const speech = useSpeech((text) => sendTurn(text));

  async function startLive(kind: "talk" | "type") {
    await run(async () => {
      setResolvedNote(null);
      const r = await api.startCall(task.id, kind === "talk" ? "voice" : "text");
      setCall(r.call);
      setShown(r.call.turns.length);
      if (kind === "talk") await speech.speak(r.agent_text);
    });
  }

  async function simulate() {
    await run(async () => {
      setResolvedNote(null);
      const r = await api.simulate(task.id, persona);
      setCall(r.call);
      setShown(0);
      if (timer.current) window.clearInterval(timer.current);
      const total = r.call.turns.length;
      const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (reduce || total === 0) { setShown(total); applyLoad(r.load); return; }
      let n = 0;
      timer.current = window.setInterval(() => {
        n += 1;
        setShown(n);
        if (n >= total) { window.clearInterval(timer.current!); timer.current = null; applyLoad(r.load); }
      }, STEP_MS);
    });
  }

  async function callWithVoice() {
    localStorage.setItem("voice", voice);
    await run(async () => {
      setResolvedNote(null);
      const j = await api.startEarshot(task.id); // Earshot now holds the job: load, ask, allowed answers
      setCall(null);
      setShown(0);
      setJob(j); // the poll below picks up the confirmations Earshot sends back
      await voiceCall.start(j.ws_url, j.job_id, voice);
    });
  }

  async function callByPhone() {
    await run(async () => {
      setResolvedNote(null);
      const r = await api.startPhone(task.id);
      setCall(r.call);
      setShown(r.call.turns.length);
      setPhoneCallId(r.call.id);
    });
  }

  async function hangUp() {
    if (!call || !live) return;
    await run(async () => {
      window.speechSynthesis?.cancel();
      const r = await api.endCall(call.id);
      setCall(r.call);
      setShown(r.call.turns.length);
      applyLoad(r.load);
    });
  }

  function submitTyped(e: FormEvent) {
    e.preventDefault();
    const t = typed.trim();
    if (!t || !live) return;
    setTyped("");
    sendTurn(t);
  }

  // Esc: hang up and go back. Talk mode: hold Space to talk.
  useEffect(() => {
    const inField = (t: EventTarget | null) => (t as HTMLElement)?.closest?.("input, textarea, select");
    function down(e: KeyboardEvent) {
      if (e.key === "Escape" && !inField(e.target)) { if (live) hangUp(); go(`/loads/${id}/followups`); }
      if (e.code === "Space" && mode === "talk" && live && !e.repeat && !inField(e.target)) { e.preventDefault(); speech.start(); }
    }
    function up(e: KeyboardEvent) {
      if (e.code === "Space" && mode === "talk" && !inField(e.target)) { e.preventDefault(); speech.stop(); }
    }
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => { window.removeEventListener("keydown", down); window.removeEventListener("keyup", up); };
  });

  const turns = call?.turns.slice(0, shown) ?? [];
  const confirmations = (call?.confirmations ?? []).filter((c) => c.turn_index < shown);
  const facts = Object.entries(task.facts).filter(([k]) => k !== "load_id" && k !== "carrier");
  const contact = task.contact;

  const main = (
    <>
      <div className="lhead">
        <div>
          <h1>Call with {partyName}</h1>
          <p>{[contact?.company ?? load.summary.carrier, contact?.phone, `about ${id}`].filter(Boolean).join(", ")}</p>
        </div>
        <div className="row">
          <TaskTag status={task.status} />
          {live && <button type="button" className="pill go sm" onClick={hangUp} disabled={busy}>End call</button>}
          <a className="pill quiet sm" href={href(`/loads/${id}/followups`)}>Back <kbd>Esc</kbd></a>
        </div>
      </div>
      <p className="muted" style={{ marginTop: "calc(var(--space-md) * -1)" }}>{exceptionName(task.exception_code)}: {task.ask}</p>

      {voiceCall.state !== "idle" && !(voiceCall.state === "ended" && call?.ended_at) ? (
        <section className="vstack" style={{ maxWidth: 760 }}>
          <div className="between">
            <span className="mic" data-state={voiceCall.state === "speaking" ? "speaking" : voiceCall.state === "hearing" ? "listening" : "idle"} role="status">
              <span className="mic-light" aria-hidden="true" />
              {{ connecting: "Connecting", listening: "Your turn: speak as the carrier", hearing: "Hearing you", thinking: "Agent thinking",
                speaking: `${VOICES.find((v) => v.id === voice)?.name ?? "Agent"} speaking`, ended: "Call ended", idle: "" }[voiceCall.state]}
            </span>
            {voiceCall.active && <button type="button" className="pill go sm" onClick={voiceCall.hangUp}>End call</button>}
          </div>
          <div className="turns" aria-live="polite" aria-label="Call transcript">
            {voiceCall.lines.map((l, i) => (
              <div key={i} className={`turn${l.who === "party" ? " them" : ""}`}>
                <span className="who">{l.who === "agent" ? VOICES.find((v) => v.id === voice)?.name ?? "Agent" : `You, as ${partyName}`}</span>
                {l.text}
              </div>
            ))}
            {voiceCall.partial && <div className="turn them" style={{ opacity: 0.7 }}><span className="who">You, as {partyName}</span>{voiceCall.partial}</div>}
          </div>
          {voiceCall.error && <div className="notice err" role="alert">{voiceCall.error}</div>}
          {resolvedNote && <div className="notice ok" role="status">The problem is resolved and the load is updated. {resolvedNote}</div>}
        </section>
      ) : call ? (
        <section className="vstack" style={{ maxWidth: 760 }}>
          <span className="small muted">
            {live || phoneActive || (isEarshot(call) && !call.ended_at) ? "Live call" : "Last call"}, {call.mode.replace("simulated:", "simulated, ").replace("earshot:", "Earshot, ")}, agent {call.brain}
            {call.status === "ended" && `, ${call.outcome ? humanize(call.outcome) : "no outcome, call again later"}`}
          </span>
          <Transcript turns={turns} confirmations={confirmations} partyName={partyName} interim={speech.interim} />
          {resolvedNote && shown >= call.turns.length && (
            <div className="notice ok" role="status">The problem is resolved and the load is updated. {resolvedNote}</div>
          )}
        </section>
      ) : (
        <p className="muted">No call yet. Start one from the panel on the right.</p>
      )}

      {live && (
        <div className="vstack" style={{ maxWidth: 760, gap: "var(--space-sm)" }}>
          {mode === "talk" && speech.canListen ? (
            <>
              <div className="between">
                <span className="mic" data-state={speech.state} role="status"><span className="mic-light" aria-hidden="true" />
                  {speech.state === "listening" ? "Listening" : speech.state === "speaking" ? "Agent speaking" : busy ? "Agent thinking" : "Mic off"}</span>
                <span className="small muted">en-US, in your browser</span>
              </div>
              <button type="button" className="pill go ptt" aria-pressed={speech.state === "listening"} disabled={busy}
                onPointerDown={(e) => { e.preventDefault(); speech.start(); }}
                onPointerUp={() => speech.stop()} onPointerLeave={() => speech.state === "listening" && speech.stop()}>
                {speech.state === "listening" ? "Release to send" : "Hold to talk"} <kbd>Space</kbd>
              </button>
              {speech.error && <div className="notice err" role="alert">{speech.error}</div>}
            </>
          ) : (
            <form onSubmit={submitTyped} className="row" style={{ flexWrap: "nowrap" }}>
              <label htmlFor="reply" className="visually-hidden">Your reply as the dispatcher</label>
              <input id="reply" autoComplete="off" className="input" value={typed} onChange={(e) => setTyped(e.target.value)}
                placeholder={`Reply as ${partyName}`} autoFocus disabled={busy} />
              <button type="submit" className="pill go" disabled={busy || !typed.trim()}>Send</button>
            </form>
          )}
        </div>
      )}
      {error && <div className="notice err" role="alert">{error}</div>}
    </>
  );

  const side = (
    <>
      <h2 style={{ fontSize: "var(--text-lg)" }}>Captured on this call</h2>
      {confirmations.length === 0 ? <p className="small muted">Nothing yet. A confirmation only counts if it quotes the carrier’s exact words.</p>
        : confirmations.map((c, i) => <ConfirmationCard key={i} c={c} />)}

      <h3 style={{ fontSize: "var(--text-md)" }}>Call with the voice agent</h3>
      {earshotUp === false ? (
        <p className="small muted">The voice service (Earshot) is not reachable right now. Try again in a minute.</p>
      ) : voiceCall.active ? (
        <p className="small muted">{VOICES.find((v) => v.id === voice)?.name} leads the call. Answer into your mic as {partyName}.
          What the carrier agrees to shows up here as it is recorded.</p>
      ) : (
        <div className="vstack" style={{ gap: "var(--space-xs)" }}>
          <fieldset style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
            <legend className="small muted" style={{ marginBottom: "var(--space-2xs)" }}>Voice</legend>
            {VOICES.map((v) => (
              <label key={v.id} className="persona">
                <input type="radio" name="voice" value={v.id} checked={voice === v.id} onChange={() => setVoice(v.id)} />
                <span><b>{v.name}</b><span className="why">{v.accent}</span></span>
              </label>
            ))}
          </fieldset>
          <button type="button" className="pill go" onClick={callWithVoice} disabled={busy || live || earshotUp === null}>
            {busy ? "Starting the call" : job ? "Call again" : "Start the call"}
          </button>
          <p className="small muted">Uses your mic. The agent speaks first and says it is an automated assistant.</p>
        </div>
      )}

      <h3 style={{ fontSize: "var(--text-md)" }}>Call by phone</h3>
      {phoneActive ? (
        <span className="mic" data-state="speaking" role="status"><span className="mic-light" aria-hidden="true" />
          Phone call in progress, updating every 2 s</span>
      ) : (
        <div className="vstack" style={{ gap: "var(--space-xs)" }}>
          <button type="button" className="pill soft" onClick={callByPhone} disabled={!phoneReady || busy || live || waiting}
            aria-describedby="phone-why">
            {phoneCallId ? "Call again by phone" : "Call by phone"}
          </button>
          <p id="phone-why" className="small muted phone-note">
            {phoneReady ? `Twilio dials ${contact?.phone ?? "the contact"}. The agent says first that it is automated.`
              : "Needs a Twilio number (not set up yet)"}
          </p>
        </div>
      )}

      <h3 style={{ fontSize: "var(--text-md)" }}>Or test it here</h3>
      <div className="segments" role="group" aria-label="Call mode">
        {([["simulate", "Simulate"], ["talk", "Talk"], ["type", "Type"]] as [Mode, string][]).map(([m, label]) => (
          <button key={m} type="button" aria-pressed={mode === m} disabled={live && mode !== m} onClick={() => setMode(m)}>{label}</button>
        ))}
      </div>
      {mode === "simulate" && !live && (
        <>
          <fieldset style={{ border: 0, margin: 0, padding: 0 }}>
            <legend className="visually-hidden">Simulated dispatcher</legend>
            {(personas.length ? personas : [{ id: "cooperative", description: "Cooperative dispatcher" }]).map((p) => (
              <label key={p.id} className="persona">
                <input type="radio" name="persona" value={p.id} checked={persona === p.id} onChange={() => setPersona(p.id)} />
                <span><b style={{ fontWeight: 500 }}>{humanize(p.id)}</b><span className="why">{p.description}</span></span>
              </label>
            ))}
          </fieldset>
          <button type="button" className="pill soft" onClick={simulate} disabled={busy || timer.current !== null}>{busy ? "Calling" : "Run simulated call"}</button>
        </>
      )}
      {mode === "talk" && !live && (
        <>
          <p className="small">You play the dispatcher. Hold the button (or Space) while you answer.</p>
          {!speech.canListen && <div className="notice">This browser has no speech recognition (try Chrome, Edge or Safari). You can still hear the agent and type.</div>}
          <button type="button" className="pill soft" onClick={() => startLive("talk")} disabled={busy}>{busy ? "Connecting" : "Start voice call"}</button>
        </>
      )}
      {mode === "type" && !live && (
        <button type="button" className="pill soft" onClick={() => startLive("type")} disabled={busy}>{busy ? "Connecting" : "Start typed call"}</button>
      )}

      <h3 style={{ fontSize: "var(--text-md)" }}>What the agent knows</h3>
      <dl className="kv">
        {facts.map(([k, v]) => <div key={k} style={{ display: "contents" }}><dt>{humanize(k)}</dt><dd>{showValue(k, v)}</dd></div>)}
        <dt>Can record</dt><dd>{task.allowed.map(humanize).join(", ")}</dd>
      </dl>
    </>
  );

  return <ThreePane loadId={id} tab="followups" side={side}>{main}</ThreePane>;
}
