// Loads (home): totals, filter tabs, the loads table, and the upload dropzone.
//
//   ┌ totals: loads · ready · blocked · [ $ held up ] ┐
//   ├ tabs: All | Blocked | Ready to bill | Waiting   ┤
//   └ table (j/k to move, Enter to open)              ┘
//
// For blocked loads we also fetch the detail, to show WHY (the exception names) in the table.

import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type LoadDetail, type LoadSummary } from "../api";
import { LoadChip } from "../components/Chip";
import Upload from "../components/Upload";
import { exceptionName, money, when } from "../format";
import { go, href } from "../router";

type Filter = "all" | "blocked" | "ready" | "waiting";
const FILTERS: [Filter, string][] = [["all", "All"], ["blocked", "Blocked"], ["ready", "Ready to bill"], ["waiting", "Waiting on carrier"]];
const WAITING = new Set(["calling", "waiting_document", "retry"]);
const DEMO_FLAG = "continuity.demo";

export default function LoadsPage({ params, onDemo }: { params: URLSearchParams; onDemo: (v: boolean) => void }) {
  const [loads, setLoads] = useState<LoadSummary[] | null>(null);
  const [details, setDetails] = useState<Record<string, LoadDetail>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showUpload, setShowUpload] = useState(false);
  const [cursor, setCursor] = useState(0);
  const filter = (params.get("filter") as Filter) || "all";

  const refresh = useCallback(async () => {
    try {
      setError(null);
      const list = await api.loads();
      setLoads(list);
      onDemo(list.length > 0 && (localStorage.getItem(DEMO_FLAG) === "1" || list.some((l) => l.load_id === "LD-1042")));
      // Details for loads with open work, so the table can say why and who we wait on.
      const open = list.filter((l) => l.open_exceptions > 0 || l.open_tasks > 0);
      const got = await Promise.all(open.map((l) => api.load(l.load_id).catch(() => null)));
      setDetails(Object.fromEntries(got.filter((d): d is LoadDetail => d !== null).map((d) => [d.summary.load_id, d])));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [onDemo]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function loadDemo() {
    setBusy(true);
    try {
      await api.demoReset();
      localStorage.setItem(DEMO_FLAG, "1");
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const isWaiting = (l: LoadSummary) =>
    l.status !== "ready_to_bill" && (details[l.load_id]?.tasks ?? []).some((t) => WAITING.has(t.status));

  const counts = useMemo(() => {
    const list = loads ?? [];
    return {
      all: list.length,
      blocked: list.filter((l) => l.status === "exceptions").length,
      ready: list.filter((l) => l.status === "ready_to_bill").length,
      waiting: list.filter(isWaiting).length,
      atRisk: list.reduce((a, l) => a + (l.at_risk || 0), 0),
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loads, details]);

  const shown = useMemo(() => {
    const list = [...(loads ?? [])].sort((a, b) => (b.at_risk || 0) - (a.at_risk || 0) || a.load_id.localeCompare(b.load_id));
    if (filter === "blocked") return list.filter((l) => l.status === "exceptions");
    if (filter === "ready") return list.filter((l) => l.status === "ready_to_bill");
    if (filter === "waiting") return list.filter(isWaiting);
    return list;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loads, details, filter]);

  // Keyboard: j/k or arrows move, Enter opens, 1-4 switch tabs, u opens upload.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select, [contenteditable]") || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "j" || e.key === "ArrowDown") { setCursor((c) => Math.min(c + 1, shown.length - 1)); e.preventDefault(); }
      else if (e.key === "k" || e.key === "ArrowUp") { setCursor((c) => Math.max(c - 1, 0)); e.preventDefault(); }
      else if (e.key === "Enter" && shown[cursor] && t.tagName !== "BUTTON" && t.tagName !== "A") go(`/loads/${shown[cursor].load_id}`);
      else if (["1", "2", "3", "4"].includes(e.key)) go("/", { filter: FILTERS[Number(e.key) - 1][0] });
      else if (e.key === "u") setShowUpload(true);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [shown, cursor]);

  useEffect(() => setCursor(0), [filter]);

  // ----- states: error, loading, empty, full -----
  if (error && !loads) {
    return (
      <div className="empty notice--err" role="alert">
        <h1>Could not load the loads</h1>
        <p>{error}. Is the backend running on port 8000?</p>
        <div style={{ marginTop: 16 }}>
          <button type="button" className="btn" onClick={refresh}>Try again</button>
        </div>
      </div>
    );
  }

  if (!loads) return <LoadingTable />;

  if (loads.length === 0) {
    return (
      <div className="stack">
        <h1>Loads</h1>
        <div className="empty">
          <h2>No loads yet</h2>
          <p>Drop the documents for a load (rate con, POD, lumper and detention receipts, TMS export), or load the synthetic demo set.</p>
          <div style={{ marginTop: 16 }}>
            <button type="button" className="btn btn--primary" onClick={loadDemo} disabled={busy} aria-busy={busy}>
              {busy ? "Loading demo data" : "Load demo data"}
            </button>
          </div>
        </div>
        <Upload onDone={refresh} />
      </div>
    );
  }

  return (
    <div className="stack">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h1>Loads</h1>
        <div className="flex gap-2">
          <button type="button" className="btn btn--quiet" onClick={loadDemo} disabled={busy} aria-busy={busy}>
            {busy ? "Resetting" : "Reset demo data"}
          </button>
          <button type="button" className="btn btn--primary" onClick={() => setShowUpload((v) => !v)} aria-expanded={showUpload}>
            Add documents
          </button>
        </div>
      </div>

      {showUpload && <Upload onDone={refresh} />}

      <dl className="totals" style={{ margin: 0 }}>
        <div className="total"><dt>Loads</dt><dd>{counts.all}</dd></div>
        <div className="total"><dt>Ready to bill</dt><dd>{counts.ready}</dd></div>
        <div className="total"><dt>Blocked</dt><dd>{counts.blocked}</dd></div>
        <div className="total total--plate">
          <dt>Held up by open exceptions</dt>
          <dd>{money(counts.atRisk)}</dd>
          <div className="sub">customer billing on {counts.blocked} blocked {counts.blocked === 1 ? "load" : "loads"}</div>
        </div>
      </dl>

      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="segments" role="tablist" aria-label="Filter loads">
          {FILTERS.map(([id, label]) => (
            <a key={id} role="tab" className="segment" aria-selected={filter === id} href={href("/", { filter: id === "all" ? null : id })}>
              {label} <span className="count">{counts[id]}</span>
            </a>
          ))}
        </div>
        <p className="muted" style={{ fontSize: "var(--text-xs)" }}>
          <kbd>j</kbd> <kbd>k</kbd> move, <kbd>Enter</kbd> open, <kbd>1</kbd> to <kbd>4</kbd> filter, <kbd>u</kbd> upload
        </p>
      </div>

      {error && <div className="notice notice--err" role="alert">{error}</div>}

      {shown.length === 0 ? (
        <div className="empty">
          <h2>Nothing here</h2>
          <p>No loads match this filter.</p>
        </div>
      ) : (
        <div style={{ overflowX: "auto" }}>
          <table className="table">
            <thead>
              <tr>
                <th>Load</th><th>Customer</th><th>Carrier</th><th>Status</th><th>Open exceptions</th>
                <th className="num">Tasks</th><th className="num">Customer total</th><th className="num">Margin</th><th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((l, i) => {
                const d = details[l.load_id];
                const why = d?.exceptions.filter((e) => !e.resolved).map((e) => exceptionName(e.code)) ?? [];
                return (
                  <tr key={l.load_id} className="row-link" aria-selected={i === cursor} onClick={() => go(`/loads/${l.load_id}`)}>
                    <td><a className="load-id" href={href(`/loads/${l.load_id}`)} onClick={(e) => e.stopPropagation()}>{l.load_id}</a></td>
                    <td>{l.customer ?? "–"}</td>
                    <td>{l.carrier ?? "–"}</td>
                    <td><LoadChip s={l} waiting={isWaiting(l)} /></td>
                    <td>
                      <span className="mono">{l.open_exceptions}</span>
                      {why.length > 0 && <span className="why">{why.join(", ")}</span>}
                    </td>
                    <td className="num">{l.open_tasks}</td>
                    <td className="num">{money(l.customer_total)}</td>
                    <td className={`num ${l.margin < 0 ? "neg" : ""}`}>{money(l.margin)}</td>
                    <td className="muted" style={{ whiteSpace: "nowrap" }}>{when(l.updated_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function LoadingTable() {
  return (
    <div className="stack" aria-busy="true" aria-label="Loading loads">
      <h1>Loads</h1>
      <div className="totals" style={{ height: 76 }} />
      {[0, 1, 2, 3, 4].map((i) => (
        <span key={i} className="skeleton" style={{ height: 28 }} />
      ))}
    </div>
  );
}
