// Call drawer: call the carrier about one exception's follow-up task.
//
//   who we call + what the agent asks + which confirmations count
//   primary:  Call with Earshot  (the user's voice-agent app, in a new tab; docs/EARSHOT_HANDOFF.md)
//               POST /tasks/{id}/earshot ─▶ open url ─▶ poll GET /loads/{id} every 2 s
//               ─▶ show CallRecord "earshot-<job_id>" until it has ended_at (or the drawer closes)
//   secondary: Simulate (pick a persona)  |  Talk (browser voice)  |  Type
//   transcript ──▶ confirmation cards (type, value, exact quote) ──▶ load updates when resolved
//
// URL: #/loads/LD-1042?call=<task id>. Esc closes (and hangs up an active call).

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, type CallRecord, type EarshotJob, type FollowUpTask, type LoadDetail, type Persona } from "../api";
import { TaskChip } from "../components/Chip";
import { exceptionName, humanize, showValue } from "../format";
import ConfirmationCard from "./ConfirmationCard";
import Transcript from "./Transcript";
import { useSpeech } from "./useSpeech";

type Mode = "simulate" | "talk" | "type";
const STEP_MS = 700; // pace of the simulated transcript, one turn at a time
const POLL_MS = 2000; // how often we re-read the load while Earshot runs the call
const isEarshot = (c: CallRecord | null) => !!c && c.id.startsWith("earshot-");

type Props = { task: FollowUpTask; load: LoadDetail; onLoad: (l: LoadDetail) => void; onClose: () => void };

export default function CallDrawer({ task, load, onLoad, onClose }: Props) {
  const lastCall = [...load.calls].reverse().find((c) => c.task_id === task.id) ?? null;
  const [mode, setMode] = useState<Mode>("simulate");
  const [call, setCall] = useState<CallRecord | null>(lastCall);
  const [shown, setShown] = useState(lastCall?.turns.length ?? 0); // turns revealed so far
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [persona, setPersona] = useState("cooperative");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resolvedNote, setResolvedNote] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const closeBtn = useRef<HTMLButtonElement>(null);
  const timer = useRef<number | null>(null);
  const [earshotUp, setEarshotUp] = useState<boolean | null>(null); // null = still checking
  const [job, setJob] = useState<EarshotJob | null>(null); // the Earshot call we are waiting on
  const [tabBlocked, setTabBlocked] = useState(false);
  // "live" = a call THIS drawer drives turn by turn. An Earshot call is driven by Earshot, so it is never "live" here.
  const live = call?.status === "active" && !isEarshot(call);
  const waiting = job !== null && !(isEarshot(call) && call?.ended_at);
  const partyName = task.contact?.name ?? "Carrier";

  useEffect(() => {
    api.personas().then(setPersonas).catch(() => setPersonas([]));
    api.health().then((h) => setEarshotUp(!!h.earshot)).catch(() => setEarshotUp(false));
    closeBtn.current?.focus();
    return () => { if (timer.current) window.clearInterval(timer.current); };
  }, []);

  /** After any response: show the call, and if the exception closed, update the load. */
  const applyLoad = useCallback((next: LoadDetail) => {
    const before = load.exceptions.find((e) => e.code === task.exception_code);
    const after = next.exceptions.find((e) => e.code === task.exception_code);
    if (before && after && !before.resolved && after.resolved) setResolvedNote(after.resolution ?? "Exception resolved.");
    onLoad(next);
  }, [load, task.exception_code, onLoad]);

  // The polling timer below must always call the newest applyLoad (it compares with the newest load).
  const applyLoadRef = useRef(applyLoad);
  useEffect(() => { applyLoadRef.current = applyLoad; }, [applyLoad]);

  // ----- Earshot: poll the load every 2 s until the Earshot call has ended (or the drawer closes) -----
  useEffect(() => {
    if (!job) return;
    const id = `earshot-${job.job_id}`;
    let stopped = false;
    const poll = window.setInterval(async () => {
      try {
        const next = await api.load(task.load_id);
        if (stopped) return;
        const rec = next.calls.find((c) => c.id === id);
        if (rec) {
          setCall(rec);
          setShown(rec.turns.length);
        }
        applyLoadRef.current(next);
        if (rec?.ended_at) window.clearInterval(poll);
      } catch {
        /* a missed poll is fine; the next one tries again */
      }
    }, POLL_MS);
    return () => { stopped = true; window.clearInterval(poll); };
  }, [job, task.load_id]);

  const run = useCallback(async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  }, []);

  // ----- talk mode: browser voice -----
  const sendTurn = useCallback((text: string) => run(async () => {
    if (!call) return;
    // Show the carrier's words at once, then the agent's answer.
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
      // Reveal the finished call one turn at a time, then update the load.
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
        if (n >= total) {
          window.clearInterval(timer.current!);
          timer.current = null;
          applyLoad(r.load);
        }
      }, STEP_MS);
    });
  }

  async function callWithEarshot() {
    // Open the tab now, inside the click: browsers block window.open after an await.
    const tab = window.open("", "_blank");
    await run(async () => {
      setResolvedNote(null);
      setTabBlocked(false);
      try {
        const j = await api.startEarshot(task.id);
        if (tab) {
          tab.opener = null; // the Earshot page gets no handle back to this one
          tab.location.href = j.url;
        }
        else setTabBlocked(!window.open(j.url, "_blank"));
        setCall(null);
        setShown(0);
        setJob(j);
      } catch (e) {
        tab?.close();
        throw e;
      }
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

  // Keyboard: Esc closes (hangs up first); in Talk mode, hold Space to talk.
  useEffect(() => {
    const inField = (t: EventTarget | null) => (t as HTMLElement)?.closest?.("input, textarea, select");
    function down(e: KeyboardEvent) {
      if (e.key === "Escape") { if (live) hangUp(); onClose(); }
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
  const contact = task.contact;
  const facts = Object.entries(task.facts).filter(([k]) => k !== "load_id" && k !== "carrier");

  return (
    <>
      <div className="scrim" onClick={onClose} aria-hidden="true" />
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="call-title">
        <div className="drawer-head">
          <div>
            <h2 id="call-title">Call carrier</h2>
            <p className="muted" style={{ fontSize: "var(--text-xs)" }}>
              <span className="mono">{task.load_id}</span>, {exceptionName(task.exception_code)}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <TaskChip status={task.status} />
            <button ref={closeBtn} type="button" className="btn btn--quiet btn--sm" onClick={onClose} aria-label="Close call panel">
              Close <kbd>Esc</kbd>
            </button>
          </div>
        </div>

        <div className="drawer-body">
          {/* who + what */}
          <section>
            <dl className="kv" style={{ marginTop: 0, fontSize: "var(--text-sm)" }}>
              <dt>Calling</dt>
              <dd style={{ fontFamily: "var(--font-body)", fontWeight: 700 }}>{contact?.name ?? "Unknown contact"}{contact?.role ? `, ${contact.role}` : ""}</dd>
              <dt>Company</dt><dd style={{ fontFamily: "var(--font-body)" }}>{contact?.company ?? load.summary.carrier ?? "–"}</dd>
              <dt>Phone</dt><dd>{contact?.phone ? <a href={`tel:${contact.phone}`}>{contact.phone}</a> : "not on the rate con"}</dd>
              {task.attempts > 0 && <><dt>Attempts</dt><dd>{task.attempts}</dd></>}
            </dl>
          </section>

          <section>
            <p className="section-title">The agent will ask</p>
            <p>{task.ask}</p>
            {facts.length > 0 && (
              <dl className="kv">
                {facts.map(([k, v]) => (
                  <div key={k} style={{ display: "contents" }}><dt>{humanize(k)}</dt><dd>{showValue(k, v)}</dd></div>
                ))}
              </dl>
            )}
            <p className="section-title" style={{ marginTop: 12 }}>Answers it can record</p>
            <div className="flex flex-wrap gap-1">
              {task.allowed.map((a) => <span key={a} className="tag">{humanize(a)}</span>)}
            </div>
            <p className="muted" style={{ fontSize: "var(--text-xs)", marginTop: 8 }}>
              Every answer must quote the carrier’s exact words. The agent never agrees to more than the rate con allows.
            </p>
          </section>

          {/* primary: the Earshot voice agent */}
          <section className="panel panel-body stack" style={{ gap: 8 }} aria-label="Call with Earshot">
            {earshotUp === false ? (
              <p className="muted" style={{ fontSize: "var(--text-sm)", margin: 0 }}>
                Start Earshot on :8000 to call with your voice agent.
              </p>
            ) : waiting ? (
              <>
                <span className="mic" data-state="speaking" role="status">
                  <span className="mic-light" aria-hidden="true" />
                  {call && isEarshot(call) ? "Earshot call in progress, updating every 2 s" : "Waiting for the Earshot call…"}
                </span>
                <p className="muted" style={{ fontSize: "var(--text-xs)", margin: 0 }}>
                  Earshot opened in a new tab. Press Start there and answer as {partyName}.{" "}
                  <a href={job.url} target="_blank" rel="noreferrer">{tabBlocked ? "Open Earshot" : "Reopen the tab"}</a>
                  {" "}<span className="mono">{job.job_id}</span>
                </p>
              </>
            ) : (
              <>
                <p style={{ margin: 0 }}>Your Earshot voice agent makes the call in a new tab. You play the dispatcher; answers land here.</p>
                <div>
                  <button type="button" className="btn btn--primary" onClick={callWithEarshot}
                    disabled={busy || live || earshotUp === null} aria-busy={busy}>
                    {busy && !live ? "Opening Earshot" : job ? "Call again with Earshot" : "Call with Earshot"}
                  </button>
                </div>
              </>
            )}
          </section>

          {/* secondary: test inside Continuity */}
          <p className="section-title" style={{ margin: 0 }}>Or test the call here</p>
          <div className="segments" role="group" aria-label="Call mode">
            {([["simulate", "Simulate"], ["talk", "Talk"], ["type", "Type"]] as [Mode, string][]).map(([id, label]) => (
              <button key={id} type="button" className="segment" aria-pressed={mode === id} disabled={live && mode !== id}
                onClick={() => setMode(id)}>{label}</button>
            ))}
          </div>

          {mode === "simulate" && !live && (
            <section className="stack" style={{ gap: 8 }}>
              <fieldset className="panel" style={{ margin: 0, padding: 0 }}>
                <legend className="visually-hidden">Simulated dispatcher</legend>
                {(personas.length ? personas : [{ id: "cooperative", description: "Cooperative dispatcher" }]).map((p) => (
                  <label key={p.id} className="persona">
                    <input type="radio" name="persona" value={p.id} checked={persona === p.id} onChange={() => setPersona(p.id)} />
                    <span><b style={{ fontWeight: 500 }}>{humanize(p.id)}</b><span className="why">{p.description}</span></span>
                  </label>
                ))}
              </fieldset>
              <div>
                <button type="button" className="btn btn--primary" onClick={simulate} disabled={busy || timer.current !== null} aria-busy={busy}>
                  {busy ? "Calling" : "Run simulated call"}
                </button>
              </div>
            </section>
          )}

          {mode === "talk" && !live && (
            <section className="stack" style={{ gap: 8 }}>
              <p>You play the dispatcher. The agent speaks through your speakers; hold the button (or Space) while you answer.</p>
              {!speech.canListen && (
                <div className="notice">This browser has no speech recognition (try Chrome, Edge or Safari). You can still hear the agent and type your replies.</div>
              )}
              <div>
                <button type="button" className="btn btn--primary" onClick={() => startLive("talk")} disabled={busy} aria-busy={busy}>
                  {busy ? "Connecting" : "Start voice call"}
                </button>
              </div>
            </section>
          )}

          {mode === "type" && !live && (
            <div>
              <button type="button" className="btn btn--primary" onClick={() => startLive("type")} disabled={busy} aria-busy={busy}>
                {busy ? "Connecting" : "Start typed call"}
              </button>
            </div>
          )}

          {error && <div className="notice notice--err" role="alert">{error}</div>}

          {/* transcript + confirmations */}
          {call && (
            <section className="stack">
              <div className="flex items-baseline justify-between gap-2">
                <p className="section-title" style={{ margin: 0 }}>
                  {live || (isEarshot(call) && !call.ended_at) ? "Live call" : "Last call"}, {call.mode.replace("simulated:", "simulated, ").replace("earshot:", "Earshot, ")}, agent {call.brain}
                </p>
                {call.status === "ended" && <span className="tag">{call.outcome ? humanize(call.outcome) : "No outcome, retry later"}</span>}
              </div>
              <Transcript turns={turns} confirmations={confirmations} partyName={partyName} interim={speech.interim} />
              {confirmations.map((c, i) => <ConfirmationCard key={i} c={c} />)}
              {resolvedNote && shown >= (call.turns.length ?? 0) && (
                <div className="notice notice--ok" role="status">Exception resolved and the load is updated. {resolvedNote}</div>
              )}
            </section>
          )}
        </div>

        {/* controls for a live call */}
        {live && (
          <div className="drawer-foot" style={{ flexDirection: "column", alignItems: "stretch" }}>
            {mode === "talk" && speech.canListen ? (
              <>
                <div className="flex justify-between items-center">
                  <span className="mic" data-state={speech.state} role="status">
                    <span className="mic-light" aria-hidden="true" />
                    {speech.state === "listening" ? "Listening" : speech.state === "speaking" ? "Agent speaking" : busy ? "Agent thinking" : "Mic off"}
                  </span>
                  <span className="muted" style={{ fontSize: "var(--text-xs)" }}>en-US, in your browser</span>
                </div>
                <button
                  type="button" className="btn ptt" aria-pressed={speech.state === "listening"} disabled={busy}
                  onPointerDown={(e) => { e.preventDefault(); speech.start(); }}
                  onPointerUp={() => speech.stop()} onPointerLeave={() => speech.state === "listening" && speech.stop()}
                >
                  {speech.state === "listening" ? "Release to send" : "Hold to talk"} <kbd>Space</kbd>
                </button>
                {speech.error && <p className="neg" style={{ fontSize: "var(--text-xs)" }} role="alert">{speech.error}</p>}
              </>
            ) : (
              <form onSubmit={submitTyped} className="flex gap-2">
                <label htmlFor="reply" className="visually-hidden">Your reply as the dispatcher</label>
                <input id="reply" name="reply" autoComplete="off" className="input" value={typed} onChange={(e) => setTyped(e.target.value)}
                  placeholder={`Reply as ${partyName}`} autoFocus disabled={busy} />
                <button type="submit" className="btn" disabled={busy || !typed.trim()}>Send</button>
              </form>
            )}
            <button type="button" className="btn btn--quiet btn--sm" onClick={hangUp} disabled={busy} style={{ alignSelf: "flex-start" }}>
              Hang up
            </button>
          </div>
        )}
      </aside>
    </>
  );
}
