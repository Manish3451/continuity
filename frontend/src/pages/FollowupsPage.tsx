// Follow-ups: every chase task on every load, by status.
//
//   tabs: Open | Calling | Waiting | Needs a person | Resolved     (#/followups?status=resolved)
//   table: load, what we need, who, amount, status, call or email
//   states: loading · empty · error

import { useCallback, useEffect, useState } from "react";
import { api, type FollowUpRow, type TaskStatus } from "../api";
import { TopBar } from "../components/Shell";
import { Empty, ErrorBox, Loading, TaskTag } from "../components/ui";
import { exceptionName, money } from "../format";
import { go, href } from "../router";

const TABS: [string, string, TaskStatus[]][] = [
  ["open", "Open", ["open", "retry"]],
  ["calling", "Calling", ["calling"]],
  ["waiting", "Waiting", ["waiting_document"]],
  ["person", "Needs a person", ["needs_human"]],
  ["resolved", "Resolved", ["resolved"]],
];

export default function FollowupsPage({ params }: { params: URLSearchParams }) {
  const [rows, setRows] = useState<FollowUpRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const tab = params.get("status") ?? "open";
  const load = useCallback(() => {
    setError(null);
    api.followups().then(setRows).catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);
  useEffect(load, [load]);

  const statuses = TABS.find(([t]) => t === tab)?.[2] ?? TABS[0][2];
  const shown = (rows ?? []).filter((r) => statuses.includes(r.status));

  return (
    <>
      <TopBar current="followups" />
      <main className="page">
        <h1 style={{ fontSize: "var(--text-2xl)" }}>Follow-ups</h1>
        <nav className="tabs" style={{ marginTop: 0 }} aria-label="Task status">
          {TABS.map(([t, label, sts]) => (
            <a key={t} href={href("/followups", { status: t === "open" ? null : t })} aria-current={t === tab ? "page" : undefined}>
              {label} {rows ? rows.filter((r) => sts.includes(r.status)).length : ""}
            </a>
          ))}
        </nav>
        {error ? (
          <ErrorBox title="Follow-ups did not load." onRetry={load}>{error}</ErrorBox>
        ) : !rows ? (
          <Loading rows={4} />
        ) : shown.length === 0 ? (
          <Empty title={tab === "open" ? "Nothing to chase." : "Nothing here."}>
            {tab === "open" ? "Every load has the evidence it needs. New problems appear here after an upload." : "No follow-ups have this status."}
          </Empty>
        ) : (
          <div className="scroll">
            <table className="stack">
              <thead><tr><th>Load</th><th>What we need</th><th>Who</th><th className="num">Amount</th><th>Status</th><th /></tr></thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.task_id} className="row-link" onClick={() => go(`/loads/${r.load_id}/call`, { task: r.task_id })}>
                    <td data-l="Load"><a href={href(`/loads/${r.load_id}`)} onClick={(e) => e.stopPropagation()}>{r.load_id}</a></td>
                    <td data-l="What we need">{exceptionName(r.exception_code)}
                      <span className="sub">{r.last_quote ? `“${r.last_quote}”` : r.ask}</span></td>
                    <td data-l="Who">{r.contact?.name ?? "Unknown"}<span className="sub">{r.contact?.company ?? ""}</span></td>
                    <td data-l="Amount" className="num big">{r.amount != null ? money(r.amount) : "–"}</td>
                    <td data-l="Status"><TaskTag status={r.status} /></td>
                    <td data-l="">
                      <div className="row actions">
                        <a className={`pill sm ${r.status === "resolved" ? "quiet" : "go"}`} href={href(`/loads/${r.load_id}/call`, { task: r.task_id })}
                          onClick={(e) => e.stopPropagation()}>{r.status === "resolved" ? "See call" : "Call"}</a>
                        {r.status !== "resolved" && (
                          <a className="pill soft sm" href={href(`/loads/${r.load_id}/email`, { task: r.task_id })}
                            onClick={(e) => e.stopPropagation()}>Email</a>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </>
  );
}
