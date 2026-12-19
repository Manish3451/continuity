// Calls made on this load: when, how (simulated / voice / typed), which brain, and the outcome.

import type { LoadDetail } from "../api";
import { humanize, when } from "../format";
import { href } from "../router";

export default function CallHistory({ load }: { load: LoadDetail }) {
  if (load.calls.length === 0) return null;
  return (
    <section className="panel" aria-label="Calls">
      <div className="panel-head"><h2>Calls</h2><span className="muted">{load.calls.length}</span></div>
      <div className="panel-body">
        <ol className="timeline">
          {[...load.calls].reverse().map((c) => (
            <li key={c.id}>
              <time dateTime={c.started_at}>{when(c.started_at)}</time>
              <span>
                <a href={href(`/loads/${load.summary.load_id}`, { call: c.task_id })}>{c.outcome ? humanize(c.outcome) : "No outcome"}</a>
                <span className="why">{c.mode.replace("simulated:", "simulated, ")}; agent {c.brain}; {c.turns.length} turns</span>
              </span>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
