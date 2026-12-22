// Audit packet: the real PDF the server builds, beside a checklist of what it contains.
// Sending by email is not built yet (Sprint C), so the page says so instead of faking a Send button.

import { api, type LoadDetail } from "../api";
import { Tag } from "../components/ui";
import { docTypeName, money } from "../format";
import { money as held } from "../views";

export function PacketMain({ load }: { load: LoadDetail }) {
  const url = api.packetUrl(load.summary.load_id);
  return (
    <section className="sec">
      <div className="sechead"><h2>Packet preview</h2><span className="small muted">Rebuilt every time you open it</span></div>
      <iframe className="pdf" src={url} title={`Audit packet for ${load.summary.load_id}`} />
    </section>
  );
}

export function PacketSide({ load }: { load: LoadDetail }) {
  const m = held(load);
  const url = api.packetUrl(load.summary.load_id);
  const calls = load.calls.filter((c) => c.confirmations.length > 0);
  return (
    <>
      <h2 style={{ fontSize: "var(--text-lg)" }}>In this packet</h2>
      <ul className="list">
        <li><span>Summary and invoice</span><Tag kind="ok">Included</Tag></li>
        {load.documents.map((d) => <li key={d.filename}><span>{docTypeName(d.doc_type)}</span><Tag kind="ok">Included</Tag></li>)}
        <li><span>Rule checks and resolutions</span><Tag kind="ok">Included</Tag></li>
        {calls.length > 0 && <li><span>{calls.length} call(s) with quotes</span><Tag kind="ok">Included</Tag></li>}
        {m.held > 0 && <li><span>{money(m.held)} still held</span><Tag kind="held">Open</Tag></li>}
      </ul>
      <a className="pill go" href={url} target="_blank" rel="noreferrer">Open PDF</a>
      <p className="small muted">Sending it to the customer by email comes in Sprint C. For now, open the PDF and attach it yourself.</p>
    </>
  );
}
