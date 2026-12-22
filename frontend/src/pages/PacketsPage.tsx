// Packets: every load's audit packet in one list, with whether it is ready to send.

import { api } from "../api";
import { TopBar } from "../components/Shell";
import { Empty, Loading, Tag } from "../components/ui";
import { useData } from "../data";
import { money } from "../format";
import { href } from "../router";

export default function PacketsPage() {
  const { loads } = useData();
  return (
    <>
      <TopBar current="packets" />
      <main className="page">
        <h1 style={{ fontSize: "var(--text-2xl)" }}>Audit packets</h1>
        <p className="muted" style={{ marginTop: "calc(var(--space-lg) * -1)" }}>One PDF per load: summary, invoice, rule checks, call quotes and every document.</p>
        {!loads ? <Loading rows={4} /> : loads.length === 0 ? (
          <Empty title="No loads yet." action={<a className="pill go sm" href={href("/upload")}>Upload a load</a>}>Packets appear once a load has documents.</Empty>
        ) : (
          <div className="scroll">
            <table className="stack">
              <thead><tr><th>Load</th><th>Customer</th><th className="num">Invoice</th><th>Ready to send</th><th /></tr></thead>
              <tbody>
                {loads.map((l) => {
                  const held = l.held_total ?? l.at_risk;
                  return (
                    <tr key={l.load_id}>
                      <td data-l="Load"><a href={href(`/loads/${l.load_id}/packet`)}>{l.load_id}</a></td>
                      <td data-l="Customer">{l.customer ?? "Unknown"}</td>
                      <td data-l="Invoice" className="num big">{money(l.customer_total)}</td>
                      <td data-l="Ready">{held > 0 ? <Tag kind="held">{money(held)} still held</Tag> : <Tag kind="ok">Yes</Tag>}</td>
                      <td data-l=""><a className="pill quiet sm" href={api.packetUrl(l.load_id)} target="_blank" rel="noreferrer">Open PDF</a></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </>
  );
}
