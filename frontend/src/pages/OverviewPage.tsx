// Load overview: what is held and why, in one screen.
//
//   held figure  │  water light with the rule-check summary
//   what blocks billing: each open problem, its follow-up, Call / Email / Resolve by hand
//   documents: what was read, how, how many fields
//   side: activity (plain English, newest first) + the next step
//
// URL: #/loads/LD-1042?resolve=OSD_NOTED opens the resolve form for that problem.

import { useState, type FormEvent } from "react";
import { api, type LoadDetail } from "../api";
import { Fig, Quote, Tag, TaskTag, WaterLight } from "../components/ui";
import { docTypeName, exceptionName, money, when } from "../format";
import { go, href } from "../router";
import { activity, lineItems, money as held } from "../views";

export function OverviewMain({ load, resolving, onLoad }: { load: LoadDetail; resolving: string | null; onLoad: (l: LoadDetail) => void }) {
  const s = load.summary;
  const m = held(load);
  const checks = load.checks ?? [];
  const passed = checks.filter((c) => c.status === "passed" || c.status === "resolved").length;
  const open = load.exceptions.filter((e) => !e.resolved);
  const done = load.exceptions.filter((e) => e.resolved);
  const id = s.load_id;

  return (
    <>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 280px), 1fr))", gap: "var(--space-lg)" }}>
        <div className="figs" style={{ flexDirection: "column", gap: "var(--space-lg)", justifyContent: "center" }}>
          {m.held > 0
            ? <Fig label="Held until the problems are settled" value={money(m.held)} accent size="4.5rem" />
            : <Fig label="Ready to bill" value={money(m.ready)} accent size="4.5rem" />}
          <div className="figs">
            {m.held > 0 && <Fig label="Ready to bill" value={money(m.ready)} size="var(--text-3xl)" />}
            <Fig label="Margin" value={money(s.margin)} size="var(--text-3xl)" />
          </div>
        </div>
        <WaterLight style={{ minHeight: 240 }}>
          {checks.length > 0 && (
            <div className="panel" style={{ position: "absolute", left: "var(--space-lg)", right: "var(--space-lg)", bottom: "var(--space-lg)", maxWidth: 360, padding: "var(--space-md) var(--space-lg)", gap: "var(--space-2xs)" }}>
              <b style={{ fontWeight: 500 }}>{passed} of {checks.length} checks passed</b>
              <span className="small muted">
                {checks.filter((c) => c.status === "held").map((c) => c.name).join(". ") || "Every rule passed."}
              </span>
            </div>
          )}
        </WaterLight>
      </div>

      <section className="sec">
        <div className="sechead"><h2>What blocks billing</h2><a className="pill quiet sm" href={href(`/loads/${id}/lines`)}>See every line</a></div>
        {open.length === 0 ? (
          <p className="muted">Nothing. Every line is ready to bill.</p>
        ) : (
          <div className="scroll">
            <table className="stack">
              <thead><tr><th>Problem</th><th>Follow-up</th><th className="num">Holds</th><th /></tr></thead>
              <tbody>
                {open.map((e) => {
                  const task = load.tasks.find((t) => t.exception_code === e.code);
                  const holds = lineItems(load).filter((r) => r.held_by.includes(e.code)).reduce((a, r) => a + (r.customer?.amount ?? 0), 0);
                  const quote = task?.confirmations.at(-1);
                  return (
                    <tr key={e.code} className={e.code === resolving ? "lit" : undefined}>
                      <td data-l="Problem">
                        {exceptionName(e.code)}<span className="sub">{e.message}</span>
                        {quote && <Quote text={quote.quote} source={`${quote.by ?? "Carrier"} on the call, ${when(quote.at)}`} />}
                        {e.code === resolving && <ResolveForm loadId={id} code={e.code} onLoad={onLoad} />}
                      </td>
                      <td data-l="Follow-up">{task ? <TaskTag status={task.status} /> : <span className="muted">none</span>}</td>
                      <td className="num big" data-l="Holds">{money(holds)}</td>
                      <td data-l="">
                        <div className="row" style={{ justifyContent: "flex-end" }}>
                          {task && task.status !== "resolved" && (
                            <>
                              <a className="pill go sm" href={href(`/loads/${id}/call`, { task: task.id })}>Call</a>
                              <a className="pill soft sm" href={href(`/loads/${id}/email`, { task: task.id })}>Email</a>
                            </>
                          )}
                          {e.code !== resolving && (
                            <button type="button" className="pill quiet sm" onClick={() => go(`/loads/${id}`, { resolve: e.code })}>Resolve</button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {done.length > 0 && (
          <ul className="list">
            {done.map((e) => (
              <li key={e.code}><span>{exceptionName(e.code)}<span className="sub small muted" style={{ display: "block" }}>{e.resolution}</span></span><Tag kind="ok">Resolved</Tag></li>
            ))}
          </ul>
        )}
      </section>

      <section className="sec">
        <h2>Documents</h2>
        <ul className="list">
          {load.documents.map((d) => (
            <li key={d.filename}>
              <a href={href(`/loads/${id}/docs`, { file: d.filename })}>{docTypeName(d.doc_type)}</a>
              <span className="muted">{d.filename}, read with {d.parser ?? "unknown"}</span>
              <Tag kind={d.errors.length ? "held" : "ok"}>{d.errors.length ? `${d.errors.length} problem(s)` : `${Object.keys(d.fields).length} fields`}</Tag>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

function ResolveForm({ loadId, code, onLoad }: { loadId: string; code: string; onLoad: (l: LoadDetail) => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onLoad(await api.resolve(loadId, code, note.trim(), "you"));
      go(`/loads/${loadId}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} className="vstack" style={{ gap: "var(--space-xs)", marginTop: "var(--space-sm)", maxWidth: 520 }}>
      <label htmlFor="note" className="small muted">Why is this settled? It goes in the audit packet.</label>
      <input id="note" className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Customer agreed to pay in full by email" autoFocus />
      <div className="row">
        <button type="submit" className="pill go sm" disabled={busy || !note.trim()}>{busy ? "Saving" : "Mark resolved"}</button>
        <button type="button" className="pill quiet sm" onClick={() => go(`/loads/${loadId}`)}>Cancel</button>
      </div>
      {error && <div className="notice err" role="alert">{error}</div>}
    </form>
  );
}

export function OverviewSide({ load }: { load: LoadDetail }) {
  const acts = activity(load).slice(0, 8);
  const next = load.tasks.find((t) => t.status !== "resolved");
  return (
    <>
      <h2 style={{ fontSize: "var(--text-lg)" }}>Activity</h2>
      <ul className="list">
        {acts.map((a, i) => <li key={i}><span>{a.text}</span><span className="muted num">{when(a.at)}</span></li>)}
      </ul>
      {next && (
        <div className="confirm">
          <div className="row" style={{ justifyContent: "space-between" }}><b style={{ fontWeight: 500 }}>Next step</b><TaskTag status={next.status} /></div>
          <span className="small">{next.ask}</span>
          <div className="row" style={{ justifyContent: "flex-start" }}>
            <a className="pill go sm" href={href(`/loads/${load.summary.load_id}/call`, { task: next.id })}>Call {next.contact?.name ?? "the carrier"}</a>
            <a className="pill soft sm" href={href(`/loads/${load.summary.load_id}/email`, { task: next.id })}>Email</a>
          </div>
        </div>
      )}
    </>
  );
}
