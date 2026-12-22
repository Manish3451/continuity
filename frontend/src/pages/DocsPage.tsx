// Documents: the file as Continuity read it, each line numbered, lines that gave a field highlighted.
//
//   [Rate con] [POD] [Lumper] [TMS export]      ← one button per uploaded file
//   page 1:  1  RATE CONFIRMATION
//            9  Line Haul Rate: $2,400.00       ← highlighted: the "linehaul" field came from here
//   side: the fields table (value, which line, how it was read) + link to the original file
//
// URL: #/loads/LD-1042/docs?file=LD-1042_rate_con.pdf&field=linehaul

import { useEffect, useState } from "react";
import { api, type DocumentText, type LoadDetail } from "../api";
import { ErrorBox, Loading } from "../components/ui";
import { docTypeName, docTypeShort, humanize, showValue } from "../format";
import { go } from "../router";

export function useDocText(loadId: string, file: string | undefined) {
  const [text, setText] = useState<DocumentText | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!file) return;
    setText(null);
    setError(null);
    api.documentText(loadId, file).then(setText).catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, [loadId, file]);
  return { text, error };
}

export function DocsMain({ load, file, field, text, error }: {
  load: LoadDetail; file: string | undefined; field: string | null; text: DocumentText | null; error: string | null;
}) {
  const id = load.summary.load_id;
  const hits = new Map<string, string[]>(); // "page:line" -> field names
  text?.fields.forEach((f) => {
    if (f.page == null || f.line == null) return;
    const k = `${f.page}:${f.line}`;
    hits.set(k, [...(hits.get(k) ?? []), f.name]);
  });
  const pick = text?.fields.find((f) => f.name === field);

  return (
    <>
      <div className="row" role="group" aria-label="Documents">
        {load.documents.map((d) => (
          <button key={d.filename} type="button" className={`pill sm ${d.filename === file ? "soft" : "quiet"}`}
            aria-pressed={d.filename === file} onClick={() => go(`/loads/${id}/docs`, { file: d.filename })}>
            {docTypeShort(d.doc_type)}
          </button>
        ))}
      </div>
      {!file ? (
        <p className="muted">This load has no documents yet.</p>
      ) : error ? (
        <ErrorBox title="Could not read this document.">{error}</ErrorBox>
      ) : !text ? (
        <Loading rows={6} />
      ) : (
        <div className="panel" style={{ maxWidth: 760 }}>
          <div className="between">
            <h2 style={{ fontSize: "var(--text-xl)" }}>{docTypeName(text.doc_type ?? null)}</h2>
            <a className="small" href={api.documentUrl(id, file)} target="_blank" rel="noreferrer">Open the original file</a>
          </div>
          {text.error && <div className="notice err">{text.error}</div>}
          {text.pages.map((p) => (
            <div key={p.number} className="doc-lines">
              <span className="small muted">Page {p.number}{p.needs_ocr ? ", scanned: read with OCR" : ""}</span>
              <ol>
                {p.lines.map((ln) => {
                  const names = hits.get(`${p.number}:${ln.number}`) ?? [];
                  const on = names.length > 0 && (!pick || names.includes(pick.name));
                  return (
                    <li key={ln.number} className={`${on ? "hit" : ""}${ln.confidence < 0.8 ? " low" : ""}`}>
                      <span className="n">{ln.number}</span>
                      <span className="t">{ln.text}</span>
                      <span className="small muted">{names.map(humanize).join(", ")}{ln.confidence < 1 ? ` ${Math.round(ln.confidence * 100)}%` : ""}</span>
                    </li>
                  );
                })}
              </ol>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

export function DocsSide({ load, file, field, text }: { load: LoadDetail; file: string | undefined; field: string | null; text: DocumentText | null }) {
  const doc = load.documents.find((d) => d.filename === file);
  if (!doc) return null;
  const id = load.summary.load_id;
  return (
    <>
      <h2 style={{ fontSize: "var(--text-lg)" }}>{text?.fields.length ?? Object.keys(doc.fields).length} fields read</h2>
      <dl className="kv">
        <dt>Read with</dt><dd>{text?.parser ?? doc.parser ?? "–"}</dd>
        <dt>Freight document</dt><dd>{typeof doc.in_scope === "number" ? `${Math.round(doc.in_scope * 100)} percent sure` : doc.in_scope ? "yes" : "no"}</dd>
        <dt>Pages</dt><dd>{text?.pages.length ?? "–"}</dd>
      </dl>
      {doc.errors.length > 0 && <div className="notice err">{doc.errors.join(" ")}</div>}
      <div className="scroll">
        <table className="fields">
          <thead><tr><th>Field</th><th>Value</th><th className="num">Line</th></tr></thead>
          <tbody>
            {(text?.fields ?? []).map((f) => (
              <tr key={f.name} className={`row-link${f.name === field ? " lit" : ""}`} onClick={() => go(`/loads/${id}/docs`, { file, field: f.name })}>
                <td><button type="button" className="pill quiet sm fieldbtn" onClick={(e) => { e.stopPropagation(); go(`/loads/${id}/docs`, { file, field: f.name }); }}>{humanize(f.name)}</button></td>
                <td>{showValue(f.name, f.value)}<span className="sub small">{f.source === "llm" ? "read by AI, quote checked" : f.source === "rules" ? "read by rules" : f.source ?? ""}</span></td>
                <td className="num">{f.page != null ? `${f.page}:${f.line}` : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <span className="small muted">Every value has to match a quote that really exists in the file. Pick a field to see its line.</span>
    </>
  );
}
