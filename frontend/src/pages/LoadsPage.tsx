// Loads (home): the money held up, then every load with its problems and the next step.
//
//   figures: held up · ready to bill · open follow-ups
//   filter:  All | Held | Ready     (in the URL: #/?filter=held)
//   table:   load, customer and carrier, problems, held, status
//   states:  loading (skeleton) · empty (load demo or upload) · error (try again)

import { useEffect, useState } from "react";
import { api, type LoadDetail } from "../api";
import { TopBar } from "../components/Shell";
import { Empty, ErrorBox, Fig, Loading, Tag } from "../components/ui";
import { useData } from "../data";
import { exceptionName, money, when } from "../format";
import { go, href } from "../router";

type Filter = "all" | "held" | "ready";

export default function LoadsPage({ params }: { params: URLSearchParams }) {
  const { loads, loadsError, refreshLoads } = useData();
  const [details, setDetails] = useState<Record<string, LoadDetail>>({});
  const [busy, setBusy] = useState(false);
  const [openTasks, setOpenTasks] = useState(0);
  const filter = (params.get("filter") as Filter) || "all";

  useEffect(() => {
    if (!loads) return;
    const open = loads.filter((l) => l.open_exceptions > 0);
    Promise.all(open.map((l) => api.load(l.load_id).catch(() => null))).then((got) =>
      setDetails(Object.fromEntries(got.filter((d): d is LoadDetail => !!d).map((d) => [d.summary.load_id, d]))));
    api.followups().then((r) => setOpenTasks(r.filter((x) => x.status !== "resolved").length)).catch(() => setOpenTasks(0));
  }, [loads]);

  async function loadDemo() {
    setBusy(true);
    try { await api.demoReset(); await refreshLoads(); } finally { setBusy(false); }
  }

  const heldOf = (l: NonNullable<typeof loads>[number]) => l.held_total ?? l.at_risk;
  const readyOf = (l: NonNullable<typeof loads>[number]) => l.ready_total ?? (l.status === "ready_to_bill" ? l.customer_total : 0);
  const rows = (loads ?? []).filter((l) => filter === "all" || (filter === "held" ? heldOf(l) > 0 : heldOf(l) === 0));
  const heldLoads = (loads ?? []).filter((l) => heldOf(l) > 0);

  return (
    <>
      <TopBar current="loads" />
      <main className="page">
        <div className="sechead">
          <h1 style={{ fontSize: "var(--text-2xl)" }}>Loads</h1>
          {loads && loads.length > 0 && (
            <div className="segments" role="group" aria-label="Filter loads">
              {([["all", `All ${loads.length}`], ["held", `Held ${heldLoads.length}`], ["ready", `Ready ${loads.length - heldLoads.length}`]] as [Filter, string][]).map(([f, label]) => (
                <button key={f} type="button" aria-pressed={filter === f} onClick={() => go("/", { filter: f === "all" ? null : f })}>{label}</button>
              ))}
            </div>
          )}
        </div>

        {loadsError ? (
          <ErrorBox title="Loads did not load." onRetry={refreshLoads}>{loadsError}. Your data is safe.</ErrorBox>
        ) : !loads ? (
          <Loading rows={5} />
        ) : loads.length === 0 ? (
          <Empty title="No loads yet." action={
            <div className="row">
              <button type="button" className="pill soft sm" onClick={loadDemo} disabled={busy}>{busy ? "Loading" : "Load 5 sample loads"}</button>
              <a className="pill go sm" href={href("/upload")}>Upload a load</a>
            </div>}>
            Upload a load’s rate con, POD, receipts and your load export, and Continuity checks them.
          </Empty>
        ) : (
          <>
            <div className="figs">
              <Fig label="Held up" value={money(heldLoads.reduce((s, l) => s + heldOf(l), 0))} accent note={`on ${heldLoads.length} load(s)`} />
              <Fig label="Ready to bill" value={money(loads.reduce((s, l) => s + readyOf(l), 0))} note="clean lines on every load" />
              <Fig label="Open follow-ups" value={openTasks} note={<a href={href("/followups")}>See them</a>} />
            </div>
            <div className="scroll">
              <table className="stack">
                <thead><tr><th>Load</th><th>Customer and carrier</th><th>Problems</th><th className="num">Held</th><th className="num">Total</th><th>Status</th><th>Updated</th></tr></thead>
                <tbody>
                  {rows.map((l) => {
                    const d = details[l.load_id];
                    const problems = d?.exceptions.filter((e) => !e.resolved).map((e) => exceptionName(e.code)).join(", ");
                    const held = heldOf(l);
                    return (
                      <tr key={l.load_id} className="row-link" onClick={() => go(`/loads/${l.load_id}`)}>
                        <td data-l="Load"><a href={href(`/loads/${l.load_id}`)} onClick={(e) => e.stopPropagation()}>{l.load_id}</a></td>
                        <td data-l="Customer">{l.customer ?? "Unknown"}<span className="sub">{l.carrier ?? ""}</span></td>
                        <td data-l="Problems" className={problems ? undefined : "muted"}>{problems || (l.open_exceptions ? `${l.open_exceptions} open` : "None")}</td>
                        <td data-l="Held" className="num big">{held > 0 ? money(held) : "–"}</td>
                        <td data-l="Total" className="num">{money(l.customer_total)}</td>
                        <td data-l="Status">{held > 0 ? (l.open_tasks ? <Tag kind="held">{l.open_tasks} to chase</Tag> : <Tag kind="person">Needs a person</Tag>) : <Tag kind="ok">Ready to bill</Tag>}</td>
                        <td data-l="Updated" className="muted">{when(l.updated_at)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {rows.length === 0 && <p className="muted">No loads match this filter.</p>}
          </>
        )}
      </main>
    </>
  );
}
