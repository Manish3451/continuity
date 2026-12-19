// Audit timeline: every event on the load, newest first: who did what, and the quote if any.

import type { AuditEvent } from "../api";
import { exceptionName, humanize, when } from "../format";

function describe(e: AuditEvent): string {
  const d = e.detail ?? {};
  const parts: string[] = [];
  if (typeof d.code === "string") parts.push(exceptionName(d.code));
  if (typeof d.type === "string") parts.push(humanize(d.type));
  if (typeof d.quote === "string" && d.quote) parts.push(`"${d.quote}"`);
  if (typeof d.note === "string") parts.push(d.note);
  if (typeof d.files === "number") parts.push(`${d.files} files`);
  return parts.join(". ");
}

export default function AuditTimeline({ events }: { events: AuditEvent[] }) {
  const list = [...events].reverse();
  return (
    <section className="panel" aria-label="Audit trail">
      <div className="panel-head">
        <h2>Audit trail</h2>
        <span className="muted">{events.length} events</span>
      </div>
      <div className="panel-body">
        {list.length === 0 ? <p className="muted">Nothing recorded yet.</p> : (
          <ol className="timeline">
            {list.map((e, i) => (
              <li key={i}>
                <time dateTime={e.at}>{when(e.at)}</time>
                <span>
                  <span className="actor">{e.actor}</span> {humanize(e.action).toLowerCase()}
                  {describe(e) && <span className="why">{describe(e)}</span>}
                </span>
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}
