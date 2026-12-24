// A load's follow-ups: each problem we chase, who we call, where it stands, and the calls so far.

import type { LoadDetail } from "../api";
import { Empty, Quote, TaskTag } from "../components/ui";
import { exceptionName, humanize, when } from "../format";
import { href } from "../router";

export function LoadTasksMain({ load }: { load: LoadDetail }) {
  const id = load.summary.load_id;
  if (load.tasks.length === 0) {
    return <Empty title="Nothing to chase on this load.">Follow-ups appear when a rule finds something the carrier must confirm.</Empty>;
  }
  return (
    <section className="sec">
      <h2>Follow-ups</h2>
      <div className="scroll">
        <table className="stack">
          <thead><tr><th>What we need</th><th>Who</th><th>Status</th><th>Calls</th><th /></tr></thead>
          <tbody>
            {load.tasks.map((t) => {
              const calls = load.calls.filter((c) => c.task_id === t.id);
              const last = t.confirmations.at(-1);
              return (
                <tr key={t.id}>
                  <td data-l="What we need">{exceptionName(t.exception_code)}<span className="sub">{t.ask}</span>
                    {last && <Quote text={last.quote} source={`${humanize(last.type)}, ${when(last.at)}`} />}</td>
                  <td data-l="Who">{t.contact?.name ?? "Unknown"}<span className="sub">{t.contact?.phone ?? t.contact?.company ?? ""}</span></td>
                  <td data-l="Status"><TaskTag status={t.status} /></td>
                  <td data-l="Calls" className="num">{calls.length}</td>
                  <td data-l="">
                    {t.status !== "resolved" ? (
                      <div className="row actions">
                        <a className="pill go sm" href={href(`/loads/${id}/call`, { task: t.id })}>Call</a>
                        <a className="pill soft sm" href={href(`/loads/${id}/email`, { task: t.id })}>Email</a>
                      </div>
                    ) : <a className="pill quiet sm" href={href(`/loads/${id}/call`, { task: t.id })}>See call</a>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
