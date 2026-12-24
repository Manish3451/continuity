// Upload: drop files, each one is sent on its own so its row shows real progress.
//
//   drop zone (water light)
//   one row per file: waiting → reading → done (type, reader, pages, fields) | left out | error
//
// Files are matched to loads by load number on the server, so sending them one by one still
// builds the same loads as sending them together.
//
//   "Or forward an email": text only, how the email inbox works (backend/app/api/inbox_routes.py)

import { useRef, useState } from "react";
import { api, type FileResult } from "../api";
import { TopBar } from "../components/Shell";
import { Tag, WaterLight } from "../components/ui";
import { useData } from "../data";
import { docTypeName } from "../format";
import { href } from "../router";

type Row = { name: string; state: "waiting" | "reading" | "done" | "error"; result?: FileResult; loads?: string[]; error?: string };

export default function UploadPage() {
  const { refreshLoads } = useData();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [rows, setRows] = useState<Row[]>([]);
  const busy = rows.some((r) => r.state === "waiting" || r.state === "reading");

  async function send(files: File[]) {
    if (!files.length) return;
    const start: Row[] = files.map((f) => ({ name: f.name, state: "waiting" }));
    setRows((r) => [...start, ...r]);
    const update = (name: string, patch: Partial<Row>) => setRows((r) => r.map((x) => (x.name === name ? { ...x, ...patch } : x)));
    for (const f of files) {
      update(f.name, { state: "reading" });
      try {
        const out = await api.upload([f]);
        update(f.name, { state: "done", result: out.files[0], loads: out.loads.map((l) => l.load_id) });
      } catch (e) {
        update(f.name, { state: "error", error: e instanceof Error ? e.message : String(e) });
      }
    }
    refreshLoads();
  }

  const touched = [...new Set(rows.flatMap((r) => r.loads ?? []))];

  return (
    <>
      <TopBar current="upload" />
      <main className="page" style={{ maxWidth: 960 }}>
        <div>
          <h1 style={{ fontSize: "var(--text-2xl)" }}>Upload a load</h1>
          <p className="muted" style={{ marginTop: "var(--space-2xs)" }}>Drop the rate con, POD, receipts and your load export. Continuity sorts and reads them.</p>
        </div>
        <div className="drop" data-over={over}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); send([...e.dataTransfer.files]); }}>
          <WaterLight style={{ minHeight: 180, display: "flex", alignItems: "center", justifyContent: "center" }}>
            <span className="panel" style={{ position: "relative", padding: "var(--space-md) var(--space-lg)", flexDirection: "row", alignItems: "center", gap: "var(--space-md)" }}>
              <span>Drop files here, or</span>
              <button type="button" className="pill go sm" onClick={() => input.current?.click()}>Choose files</button>
            </span>
          </WaterLight>
          <input ref={input} type="file" multiple hidden aria-label="Choose files to upload"
            onChange={(e) => { send([...(e.target.files ?? [])]); e.target.value = ""; }} />
        </div>

        {rows.length > 0 && (
          <section className="sec">
            <div className="sechead"><h2>{rows.length} file(s)</h2><span className="small muted">PDF, JPG, PNG, CSV, XLSX or DOCX</span></div>
            <ul className="list">
              {rows.map((r) => {
                const res = r.result;
                const left = res && !res.in_scope;
                const pct = r.state === "done" || r.state === "error" ? 100 : r.state === "reading" ? 50 : 0;
                return (
                  <li key={r.name} style={{ display: "grid", gridTemplateColumns: "minmax(0,1.4fr) minmax(0,1fr) minmax(0,1fr) auto", gap: "var(--space-md)", alignItems: "center" }}>
                    <span><b style={{ fontWeight: 500 }}>{r.name}</b>
                      <span className="sub small muted" style={{ display: "block" }}>{res ? (res.in_scope ? docTypeName(res.doc_type) : "Not a freight document") : r.state === "reading" ? "Reading" : "Waiting"}</span></span>
                    <span className="muted small">{res?.parser ? `Read with ${res.parser}${res.pages ? `, ${res.pages} page(s)` : ""}` : ""}</span>
                    <span>
                      <span className="bar-track"><span className="bar-fill" style={{ width: `${pct}%` }} /></span>
                      <span className="small muted">
                        {r.error ?? (res?.errors.length ? res.errors.join(" ") : res?.in_scope ? `${res.fields ?? 0} fields` : left && res.scope_score != null ? `${Math.round(res.scope_score * 100)} percent sure it is freight` : "")}
                      </span>
                    </span>
                    {r.state === "error" || res?.errors.length ? <Tag kind="person">Problem</Tag>
                      : left ? <Tag>Left out</Tag>
                      : r.state === "done" ? <Tag kind="ok">Done</Tag>
                      : <Tag kind="held">{r.state === "reading" ? "Reading" : "Waiting"}</Tag>}
                  </li>
                );
              })}
            </ul>
          </section>
        )}

        <ForwardEmail />

        {!busy && touched.length > 0 && (
          <div className="row">
            {touched.map((id) => <a key={id} className="pill go" href={href(`/loads/${id}`)}>Open {id}</a>)}
          </div>
        )}
      </main>
    </>
  );
}

/** Short how-to for the email inbox. Text only, no backend call. */
function ForwardEmail() {
  const base = window.location.origin;
  return (
    <section className="sec inbox" aria-labelledby="inbox-title">
      <div className="sechead"><h2 id="inbox-title">Or forward an email</h2></div>
      <p className="muted">
        Carriers can email PODs and receipts instead. Once the app is deployed, an inbound-email service
        (Postmark, SendGrid or Mailgun) receives mail at an address you pick and posts it here. PDF, JPG,
        PNG, TIFF and CSV attachments are read, small signature logos are skipped, and the same email
        twice is read once.
      </p>
      <dl className="kv">
        <dt>Webhook</dt><dd>{base}/api/inbox/webhook</dd>
        <dt>Raw email</dt><dd>{base}/api/inbox/email</dd>
        <dt>Header</dt><dd>X-Inbox-Secret, the INBOX_SECRET value on the server</dd>
      </dl>
      <p className="small muted">The inbox stays off until INBOX_SECRET is set. Setup steps are in docs/LOGIN_AND_INBOX.md.</p>
    </section>
  );
}
