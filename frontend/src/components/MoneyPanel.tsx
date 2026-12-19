// Money column: what we bill the customer, what we pay the carrier, and the margin we keep.

import type { LoadDetail, Line } from "../api";
import { money, moneyExact } from "../format";

export default function MoneyPanel({ load }: { load: LoadDetail }) {
  const s = load.summary;
  return (
    <section className="panel" aria-label="Money">
      <div className="panel-head"><h2>Money</h2></div>
      <div className="panel-body stack">
        <Lines title="Bill customer" lines={load.customer_invoice} total={s.customer_total} />
        <Lines title="Pay carrier" lines={load.carrier_pay} total={s.carrier_total} />
      </div>
      <div className="margin-plate">
        <span>Margin</span>
        <span className="figure">{money(s.margin)}</span>
      </div>
    </section>
  );
}

function Lines({ title, lines, total }: { title: string; lines: Line[]; total: number }) {
  return (
    <table className="table money">
      <caption className="section-title" style={{ textAlign: "left" }}>{title}</caption>
      <tbody>
        {lines.length === 0 && <tr><td className="muted">No lines yet</td></tr>}
        {lines.map((l, i) => (
          <tr key={i}>
            <td>{l.description}</td>
            <td className="num">{moneyExact(l.amount)}</td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr><td>Total</td><td className="num">{moneyExact(total)}</td></tr>
      </tfoot>
    </table>
  );
}
