// Upload dropzone: drop or pick many files → POST /api/upload → show what happened to each file
// (document type, in scope or dropped, errors).

import { useRef, useState } from "react";
import { api, type BatchSummary } from "../api";
import { docTypeName } from "../format";

export default function Upload({ onDone }: { onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<BatchSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function send(files: File[]) {
    if (files.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await api.upload(files));
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="stack" aria-label="Add documents">
      <div
        className="dropzone"
        data-over={over}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); send([...e.dataTransfer.files]); }}
      >
        <div>
          <h2>Drop documents here</h2>
          <p className="muted">PDF, images, CSV, Excel or Word. Files are matched to loads by load number.</p>
        </div>
        <button type="button" className="btn" onClick={() => input.current?.click()} disabled={busy} aria-busy={busy}>
          {busy ? "Reading files" : "Choose files"}
        </button>
        <input
          ref={input} type="file" multiple hidden aria-label="Choose files to upload"
          onChange={(e) => { send([...(e.target.files ?? [])]); e.target.value = ""; }}
        />
      </div>

      {error && <div className="notice notice--err" role="alert">Upload failed: {error}</div>}

      {result && result.files.length > 0 && (
        <div className="panel">
          <div className="panel-head">
            <h2>Last upload</h2>
            <span className="muted">
              {result.files.filter((f) => f.in_scope).length} read, {result.dropped.length} dropped
              {result.unassigned.length > 0 && `, ${result.unassigned.length} without a load number`}
            </span>
          </div>
          <table className="table">
            <thead>
              <tr><th>File</th><th>Read as</th><th>Result</th><th>Notes</th></tr>
            </thead>
            <tbody>
              {result.files.map((f) => (
                <tr key={f.filename}>
                  <td className="mono">{f.filename}</td>
                  <td>{f.in_scope ? docTypeName(f.doc_type) : "–"}</td>
                  <td>
                    {f.in_scope
                      ? <span className="chip chip--ready">In scope</span>
                      : <span className="chip chip--done">Dropped</span>}
                  </td>
                  <td className="muted">
                    {f.errors.length ? f.errors.join(" ") : result.unassigned.includes(f.filename) ? "No load number found" : ""}
                    {f.classifier && <span className="why">classifier: {f.classifier}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
