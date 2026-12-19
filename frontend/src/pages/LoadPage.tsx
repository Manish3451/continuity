// Load detail: everything about one load on one screen.
//
//   ┌ exceptions ─────┬ documents + source lines ─┬ money · packet · calls · audit ┐
//   │ why it's blocked│ the exact quoted line     │ what we bill / pay / keep      │
//   └ Call carrier ──▶ opens the call drawer (?call=<task id> in the URL)          ┘

import { useCallback, useEffect, useState } from "react";
import { api, type LoadDetail } from "../api";
import CallDrawer from "../call/CallDrawer";
import { LoadChip } from "../components/Chip";
import AuditTimeline from "../components/AuditTimeline";
import DocumentsPanel, { type Focus } from "../components/DocumentsPanel";
import ExceptionList from "../components/ExceptionList";
import MoneyPanel from "../components/MoneyPanel";
import CallHistory from "../components/CallHistory";
import { money } from "../format";
import { go, href } from "../router";
import { sourcesFor } from "../evidence";

export default function LoadPage({ loadId, params }: { loadId: string; params: URLSearchParams }) {
  const [load, setLoad] = useState<LoadDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [focus, setFocus] = useState<Focus | null>(null);
  const [activeCode, setActiveCode] = useState<string | null>(null);
  const callTask = params.get("call");

  const fetchLoad = useCallback(async () => {
    try {
      setError(null);
      setLoad(await api.load(loadId));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [loadId]);

  useEffect(() => {
    fetchLoad();
  }, [fetchLoad]);

  /** Show the source lines behind one exception in the document view. */
  const showEvidence = useCallback((code: string) => {
    if (!load) return;
    setActiveCode(code);
    const refs = sourcesFor(code, load.documents);
    if (refs.length === 0) { setFocus(null); return; }
    const first = refs[0].filename;
    setFocus({
      filename: first,
      fields: refs.filter((r) => r.filename === first).map((r) => r.field),
      others: [...new Set(refs.map((r) => r.filename))].filter((f) => f !== first),
    });
  }, [load]);

  if (error && !load) {
    return (
      <div className="empty notice--err" role="alert">
        <h1>Could not open {loadId}</h1>
        <p>{error}</p>
        <div className="flex gap-2" style={{ marginTop: 16 }}>
          <button type="button" className="btn" onClick={fetchLoad}>Try again</button>
          <a className="btn btn--quiet" href={href("/")}>Back to loads</a>
        </div>
      </div>
    );
  }

  if (!load) return <LoadingDetail loadId={loadId} />;

  const s = load.summary;
  const task = load.tasks.find((t) => t.id === callTask) ?? null;
  const waiting = load.tasks.some((t) => ["calling", "waiting_document", "retry"].includes(t.status));

  return (
    <div className="stack">
      <nav aria-label="Breadcrumb" className="muted" style={{ fontSize: "var(--text-xs)" }}>
        <a href={href("/")}>Loads</a> / <span className="mono">{s.load_id}</span>
      </nav>

      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="mono">{s.load_id}</h1>
            <LoadChip s={s} waiting={waiting} />
          </div>
          <p className="muted" style={{ marginTop: 4 }}>
            {s.customer ?? "Unknown customer"}, hauled by {s.carrier ?? "unknown carrier"}
          </p>
        </div>
        <div className="flex items-center gap-4">
          {s.at_risk > 0 && (
            <p>
              <span className="muted">Held up </span>
              <span className="figure neg">{money(s.at_risk)}</span>
            </p>
          )}
          <a className="btn" href={api.packetUrl(s.load_id)} target="_blank" rel="noreferrer">
            Download audit packet
          </a>
        </div>
      </div>

      <div className="detail-grid">
        <ExceptionList
          load={load}
          activeCode={activeCode}
          onEvidence={showEvidence}
          onCall={(taskId) => go(`/loads/${s.load_id}`, { call: taskId })}
          onResolved={setLoad}
        />
        <DocumentsPanel load={load} focus={focus} onFocus={setFocus} />
        <div className="col-money stack">
          <MoneyPanel load={load} />
          <CallHistory load={load} />
          <AuditTimeline events={load.audit} />
        </div>
      </div>

      {task && (
        <CallDrawer
          task={task}
          load={load}
          onLoad={setLoad}
          onClose={() => { go(`/loads/${s.load_id}`); fetchLoad(); }}
        />
      )}
    </div>
  );
}

function LoadingDetail({ loadId }: { loadId: string }) {
  return (
    <div className="stack" aria-busy="true" aria-label={`Loading ${loadId}`}>
      <h1 className="mono">{loadId}</h1>
      <div className="detail-grid">
        {[0, 1, 2].map((i) => (
          <div key={i} className="panel panel-body stack">
            <span className="skeleton" style={{ width: "60%" }} />
            <span className="skeleton" />
            <span className="skeleton" style={{ width: "80%" }} />
          </div>
        ))}
      </div>
    </div>
  );
}
