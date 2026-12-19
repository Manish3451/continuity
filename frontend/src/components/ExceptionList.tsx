// Exceptions column: why the load is blocked, the numbers behind it, where it stands
// (open / waiting on carrier / needs a person / resolved by whom), and the actions:
// show the source line, call the carrier, or resolve by hand with a note.

import { useState, type FormEvent } from "react";
import { api, type FollowUpTask, type LoadDetail, type LoadExceptionView } from "../api";
import { exceptionName, humanize, showValue, when } from "../format";
import { TaskChip } from "./Chip";

type Props = {
  load: LoadDetail;
  activeCode: string | null;
  onEvidence: (code: string) => void;
  onCall: (taskId: string) => void;
  onResolved: (load: LoadDetail) => void;
};

export default function ExceptionList({ load, activeCode, onEvidence, onCall, onResolved }: Props) {
  const open = load.exceptions.filter((e) => !e.resolved);
  const done = load.exceptions.filter((e) => e.resolved);
  return (
    <section className="panel" aria-label="Exceptions">
      <div className="panel-head">
        <h2>Exceptions</h2>
        <span className="muted">{open.length} open</span>
      </div>
      {load.exceptions.length === 0 && (
        <div className="panel-body">
          <p>No exceptions. This load is ready to bill.</p>
        </div>
      )}
      {[...open, ...done].map((e) => (
        <ExceptionItem
          key={e.code}
          e={e}
          task={load.tasks.find((t) => t.id === e.task_id) ?? null}
          loadId={load.summary.load_id}
          active={activeCode === e.code}
          onEvidence={onEvidence}
          onCall={onCall}
          onResolved={onResolved}
        />
      ))}
    </section>
  );
}

function ExceptionItem({ e, task, loadId, active, onEvidence, onCall, onResolved }: {
  e: LoadExceptionView; task: FollowUpTask | null; loadId: string; active: boolean;
  onEvidence: (code: string) => void; onCall: (taskId: string) => void; onResolved: (l: LoadDetail) => void;
}) {
  const [resolving, setResolving] = useState(false);
  const evidence = Object.entries(e.evidence).filter(([, v]) => v !== null && v !== "");

  return (
    <article className="exc" data-severity={e.severity} data-resolved={e.resolved} data-active={active}>
      <div className="exc-title">
        <h3>{exceptionName(e.code)}</h3>
        {e.resolved ? <span className="chip chip--done">Resolved</span>
          : task ? <TaskChip status={task.status} />
          : <span className={`chip ${e.severity === "block" ? "chip--blocked" : "chip--warn"}`}>{e.severity === "block" ? "Blocks billing" : "Check"}</span>}
      </div>
      <p className="exc-msg">{e.message}</p>

      {evidence.length > 0 && (
        <dl className="kv">
          {evidence.map(([k, v]) => (
            <div key={k} style={{ display: "contents" }}>
              <dt>{humanize(k)}</dt>
              <dd>{showValue(k, v)}</dd>
            </div>
          ))}
        </dl>
      )}

      <StateLine e={e} task={task} />

      {!e.resolved && (
        <div className="exc-actions">
          {task && !["resolved", "calling"].includes(task.status) && (
            <button type="button" className="btn btn--primary btn--sm" onClick={() => onCall(task.id)}>
              Call carrier
            </button>
          )}
          {task?.status === "calling" && (
            <button type="button" className="btn btn--sm" onClick={() => onCall(task.id)}>Open call</button>
          )}
          <button type="button" className="btn btn--sm" onClick={() => onEvidence(e.code)} aria-pressed={active}>
            Show evidence
          </button>
          <button type="button" className="btn btn--quiet btn--sm" onClick={() => setResolving((v) => !v)} aria-expanded={resolving}>
            Resolve by hand
          </button>
        </div>
      )}
      {e.resolved && (
        <div className="exc-actions">
          <button type="button" className="linkbtn" style={{ fontSize: "var(--text-xs)" }} onClick={() => onEvidence(e.code)}>
            Show evidence
          </button>
        </div>
      )}

      {resolving && <ResolveForm loadId={loadId} code={e.code} onDone={(l) => { setResolving(false); onResolved(l); }} />}
    </article>
  );
}

/** One line saying where the exception stands, and who closed it and how. */
function StateLine({ e, task }: { e: LoadExceptionView; task: FollowUpTask | null }) {
  if (e.resolved) return <p className="exc-state">{e.resolution ?? "Resolved."}</p>;
  if (!task) return null;
  const last = task.confirmations[task.confirmations.length - 1];
  const contact = task.contact?.name ?? "the carrier";
  switch (task.status) {
    case "waiting_document":
      return <p className="exc-state">Waiting on {contact}{task.due ? `, due ${when(task.due)}` : ""}{last ? `: "${last.quote}"` : ""}</p>;
    case "needs_human":
      return <p className="exc-state">Needs a person to decide{last ? `. ${contact} said: "${last.quote}"` : "."}</p>;
    case "retry":
      return <p className="exc-state">No answer yet, call again. Attempts: {task.attempts}</p>;
    case "calling":
      return <p className="exc-state">A call with {contact} is in progress.</p>;
    default:
      return <p className="exc-state">Next: call {contact}{task.contact?.company ? ` at ${task.contact.company}` : ""}.</p>;
  }
}

function ResolveForm({ loadId, code, onDone }: { loadId: string; code: string; onDone: (l: LoadDetail) => void }) {
  const [note, setNote] = useState("");
  const [user, setUser] = useState(() => localStorage.getItem("continuity.user") ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(ev: FormEvent) {
    ev.preventDefault();
    if (!note.trim() || !user.trim()) { setError("Add a note and your name, so the audit trail says who decided and why."); return; }
    setBusy(true);
    setError(null);
    try {
      localStorage.setItem("continuity.user", user.trim());
      onDone(await api.resolve(loadId, code, note.trim(), user.trim()));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="stack" style={{ marginTop: 12, gap: 8 }}>
      <div>
        <label className="label" htmlFor={`note-${code}`}>Note for the audit trail</label>
        <textarea id={`note-${code}`} name="note" className="textarea" value={note} onChange={(e) => setNote(e.target.value)}
          placeholder="e.g. Customer agreed to pay in full, damage under $50" autoFocus />
      </div>
      <div>
        <label className="label" htmlFor={`user-${code}`}>Your name</label>
        <input id={`user-${code}`} name="name" autoComplete="name" className="input" value={user} onChange={(e) => setUser(e.target.value)} />
      </div>
      {error && <p className="neg" role="alert" style={{ fontSize: "var(--text-xs)" }}>{error}</p>}
      <div>
        <button type="submit" className="btn btn--sm" disabled={busy} aria-busy={busy}>{busy ? "Saving" : "Mark resolved"}</button>
      </div>
    </form>
  );
}
