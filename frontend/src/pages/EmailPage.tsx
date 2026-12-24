// Email page (Sprint C1): a chase email draft for one follow-up task. Continuity does not send it.
//
//   queue │ To, Subject, Body (editable)            │ what we need, who, emails marked sent
//         │ [Copy] [Open in mail app] [Mark as sent] │ Call instead
//
//   GET  /api/tasks/{id}/email       the draft (templates, numbers and quotes from the papers)
//   POST /api/tasks/{id}/email/sent  audit "email_marked_sent", task waits for the reply
//
// URL: #/loads/LD-1043/email?task=<task id>

import { useEffect, useState } from "react";
import { api, mailtoUrl, type FollowUpTask, type LoadDetail } from "../api";
import { ThreePane } from "../components/Shell";
import { ErrorBox, Loading, TaskTag } from "../components/ui";
import { exceptionName, when } from "../format";
import { href } from "../router";

type Notice = { kind: "ok" | "err" | "plain"; text: string } | null;

export default function EmailPage({ load, task, onLoad }: { load: LoadDetail; task: FollowUpTask; onLoad: (l: LoadDetail) => void }) {
  const id = load.summary.load_id;
  const [to, setTo] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [busy, setBusy] = useState(false);

  const fetchDraft = () => {
    setError(null);
    setReady(false);
    api.emailDraft(task.id)
      .then((d) => { setTo(d.to); setSubject(d.subject); setBody(d.body); setReady(true); })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };
  useEffect(fetchDraft, [task.id]); // only when the task changes, not on every edit

  async function copy() {
    try {
      await navigator.clipboard.writeText(body);
      setNotice({ kind: "ok", text: "Copied the email text. Paste it into your mail app." });
    } catch {
      const box = document.getElementById("email-body") as HTMLTextAreaElement | null;
      box?.select();
      setNotice({ kind: "plain", text: "Your browser blocked copying. The text is selected: press Ctrl+C or Cmd+C." });
    }
  }

  async function markSent() {
    setBusy(true);
    try {
      const out = await api.markEmailSent(task.id, { to, subject, user: "you" });
      onLoad(out.load);
      setNotice({ kind: "ok", text: out.task.status === "waiting_document"
        ? "Marked as sent. This follow-up now waits for their reply."
        : "Marked as sent. It is in the audit log." });
    } catch (e) {
      setNotice({ kind: "err", text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  const sent = load.audit.filter((a) => a.action === "email_marked_sent" && a.detail.task_id === task.id).reverse();
  const contact = task.contact;
  const name = contact?.name ?? "the carrier";

  const main = (
    <>
      <div className="lhead">
        <div>
          <h1>Email {name}</h1>
          <p>{[contact?.company ?? load.summary.carrier, `about ${id}`].filter(Boolean).join(", ")}</p>
        </div>
        <div className="row">
          <TaskTag status={task.status} />
          <a className="pill quiet sm" href={href(`/loads/${id}/followups`)}>Back</a>
        </div>
      </div>
      <div className="notice">
        Continuity does not send email yet. Check the draft, then copy it or open it in your mail app.
        After you send it, press Mark as sent.
      </div>

      {error ? (
        <ErrorBox title="The draft did not load." onRetry={fetchDraft}>{error}</ErrorBox>
      ) : !ready ? (
        <Loading rows={6} />
      ) : (
        <form className="vstack email" onSubmit={(e) => e.preventDefault()}>
          <div className="field">
            <label htmlFor="email-to">To</label>
            <input id="email-to" className="input" type="email" value={to} onChange={(e) => setTo(e.target.value)}
              placeholder="dispatcher@carrier.com" autoComplete="off" />
            {!to && <span className="small muted">No email on the rate con. Type the dispatcher's address.</span>}
          </div>
          <div className="field">
            <label htmlFor="email-subject">Subject</label>
            <input id="email-subject" className="input" value={subject} onChange={(e) => setSubject(e.target.value)} autoComplete="off" />
          </div>
          <div className="field">
            <label htmlFor="email-body">Body</label>
            <textarea id="email-body" className="textarea" value={body} onChange={(e) => setBody(e.target.value)}
              rows={Math.min(24, Math.max(10, body.split("\n").length + 1))} spellCheck />
            <span className="small muted">Replace the parts in square brackets with your own details.</span>
          </div>
          <div className="row">
            <button type="button" className="pill soft" onClick={copy}>Copy</button>
            <a className="pill go" href={mailtoUrl(to, subject, body)}>Open in mail app</a>
            <button type="button" className="pill soft" onClick={markSent} disabled={busy}>{busy ? "Saving" : "Mark as sent"}</button>
          </div>
          {notice && <div className={`notice${notice.kind === "plain" ? "" : ` ${notice.kind}`}`} role={notice.kind === "err" ? "alert" : "status"}>{notice.text}</div>}
        </form>
      )}
    </>
  );

  const side = (
    <>
      <h2 style={{ fontSize: "var(--text-lg)" }}>What we need</h2>
      <div className="confirm">
        <div className="row" style={{ justifyContent: "space-between" }}><b style={{ fontWeight: 500 }}>{exceptionName(task.exception_code)}</b><TaskTag status={task.status} /></div>
        <span className="small">{task.ask}</span>
      </div>
      <h3 style={{ fontSize: "var(--text-md)" }}>Who</h3>
      <dl className="kv">
        <dt>Name</dt><dd>{contact?.name ?? "Unknown"}</dd>
        <dt>Company</dt><dd>{contact?.company ?? "Unknown"}</dd>
        <dt>Email</dt><dd className="wrap">{contact?.email ?? "Not on the rate con"}</dd>
        <dt>Phone</dt><dd className="num">{contact?.phone ?? "Not on the rate con"}</dd>
      </dl>
      <h3 style={{ fontSize: "var(--text-md)" }}>Emails marked sent</h3>
      {sent.length === 0 ? <p className="small muted">None yet.</p> : (
        <ul className="list">
          {sent.map((a, i) => <li key={i}><span className="wrap">{String(a.detail.subject ?? "Email")}</span><span className="muted num">{when(a.at)}</span></li>)}
        </ul>
      )}
      {task.status !== "resolved" && (
        <div className="row">
          <a className="pill soft sm" href={href(`/loads/${id}/call`, { task: task.id })}>Call {name} instead</a>
        </div>
      )}
    </>
  );

  return <ThreePane loadId={id} tab="followups" side={side}>{main}</ThreePane>;
}
