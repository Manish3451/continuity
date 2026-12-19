// Documents column: pick a document, see every extracted field, and see the source lines
// with the quoted line highlighted (page and line number), plus a link to the original file.
//
//   field "amount" = $350 ──evidence──▶ page 1, line 7: "Detention charge: $350.00"  (highlighted)

import { useEffect, useRef, useState } from "react";
import { api, type DocumentInfo, type LoadDetail } from "../api";
import { knownLines } from "../evidence";
import { docTypeName, docTypeShort, humanize, showValue } from "../format";

/** What to highlight: a document and some of its fields; `others` = more documents with evidence. */
export type Focus = { filename: string; fields: string[]; others: string[] };

export default function DocumentsPanel({ load, focus, onFocus }: { load: LoadDetail; focus: Focus | null; onFocus: (f: Focus | null) => void }) {
  const docs = load.documents;
  const [selected, setSelected] = useState<string | null>(docs.find((d) => d.in_scope)?.filename ?? docs[0]?.filename ?? null);

  useEffect(() => {
    if (focus) setSelected(focus.filename);
  }, [focus]);

  const doc = docs.find((d) => d.filename === selected) ?? null;

  return (
    <section className="panel" aria-label="Documents">
      <div className="panel-head">
        <h2>Documents</h2>
        <span className="muted">{docs.length} on file</span>
      </div>
      {docs.length === 0 ? (
        <div className="panel-body"><p>No documents for this load yet. Add them from the loads page.</p></div>
      ) : (
        <div className="panel-body stack">
          <div className="segments" role="tablist" aria-label="Documents">
            {docs.map((d) => (
              <button key={d.filename} type="button" role="tab" className="segment" aria-selected={d.filename === selected}
                onClick={() => { setSelected(d.filename); if (focus?.filename !== d.filename) onFocus(null); }} title={d.filename}>
                {docTypeShort(d.doc_type)}
              </button>
            ))}
          </div>
          {doc && <DocumentView loadId={load.summary.load_id} doc={doc} focus={focus?.filename === doc.filename ? focus : null} onFocus={onFocus} />}
        </div>
      )}
    </section>
  );
}

function DocumentView({ loadId, doc, focus, onFocus }: { loadId: string; doc: DocumentInfo; focus: Focus | null; onFocus: (f: Focus | null) => void }) {
  const fields = Object.entries(doc.fields);
  const lines = knownLines(doc);
  const hitFields = new Set(focus?.fields ?? []);
  const firstHit = fields.find(([k]) => hitFields.has(k))?.[1].evidence;
  const page = firstHit?.page ?? 1;
  const original = `${api.documentUrl(loadId, doc.filename)}#page=${page}`;
  const hitRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    hitRef.current?.scrollIntoView({ block: "nearest" });
  }, [focus]);

  return (
    <div className="stack">
      <div className="flex items-baseline justify-between gap-3 flex-wrap">
        <div>
          <h3>{docTypeName(doc.doc_type)} <span className="mono muted" style={{ fontWeight: 400 }}>{doc.filename}</span></h3>
          <p className="muted" style={{ fontSize: "var(--text-xs)" }}>
            read by {doc.parser ?? "unknown parser"}{doc.classifier ? `, typed by ${doc.classifier}` : ""}
          </p>
        </div>
        <a href={original} target="_blank" rel="noreferrer">Open original, page {page}</a>
      </div>

      {!doc.in_scope && <div className="notice">Not a freight document, so it was dropped from billing.</div>}
      {doc.errors.length > 0 && <div className="notice notice--err">{doc.errors.join(" ")}</div>}

      {focus && focus.others.length > 0 && (
        <p className="muted" style={{ fontSize: "var(--text-xs)" }}>
          Also evidence for this exception:{" "}
          {focus.others.map((f, i) => (
            <span key={f}>
              {i > 0 && ", "}
              <button type="button" className="linkbtn" onClick={() => onFocus({ ...focus, filename: f, fields: [], others: [focus.filename, ...focus.others.filter((o) => o !== f)] })}>
                {f}
              </button>
            </span>
          ))}
        </p>
      )}

      {fields.length > 0 && (
        <table className="table docfields">
          <thead>
            <tr><th>Field</th><th>Value</th><th>Source</th><th className="num">Page, line</th></tr>
          </thead>
          <tbody>
            {fields.map(([name, f]) => (
              <tr key={name} className={f.evidence ? "row-link" : ""} aria-selected={hitFields.has(name)}
                tabIndex={f.evidence ? 0 : undefined}
                onClick={() => f.evidence && onFocus({ filename: doc.filename, fields: [name], others: [] })}
                onKeyDown={(e) => { if (e.key === "Enter" && f.evidence) onFocus({ filename: doc.filename, fields: [name], others: [] }); }}>
                <td>{humanize(name)}</td>
                <td className="mono">{showValue(name, f.value)}</td>
                <td className="muted">{f.source}</td>
                <td className="num">{f.evidence ? `p${f.evidence.page} l${f.evidence.line}` : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {lines.length > 0 && (
        <div>
          <p className="section-title">Source lines quoted by the extractor</p>
          <div className="source" role="list" aria-label={`Source lines of ${doc.filename}`}>
            {lines.map((l, i) => {
              const prev = lines[i - 1];
              const gap = prev && (prev.page !== l.page || l.line - prev.line > 1);
              const hit = l.fields.some((f) => hitFields.has(f));
              return (
                <div key={`${l.page}:${l.line}`}>
                  {(gap || (i === 0 && l.line > 1)) && <div className="source-gap" aria-hidden="true">…</div>}
                  <div className="source-line" role="listitem" data-hit={hit} ref={hit ? hitRef : undefined}>
                    <span className="ln">p{l.page} {String(l.line).padStart(2, " ")}</span>
                    <span>{l.text}</span>
                  </div>
                </div>
              );
            })}
          </div>
          <p className="muted" style={{ fontSize: "var(--text-xs)", marginTop: 4 }}>
            Only lines that hold an extracted value are shown. Open the original for the whole page.
          </p>
        </div>
      )}
    </div>
  );
}
