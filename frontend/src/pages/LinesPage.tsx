// Line items: customer invoice and carrier pay side by side, with margin, status and evidence.
//
//   figures: customer invoice · carrier pay · margin · held
//   table:   one row per line (linehaul, detention, lumper), the selected row lit, its quote under it
//   checks:  the 8 rules, passed or held
//   side:    the selected line: how it was worked out, every evidence quote, call confirmations
//
// URL: #/loads/LD-1042/lines?line=detention  (the selected line lives in the URL)

import type { LineItem, LoadDetail } from "../api";
import { Empty, Fig, LineTag, Quote, Tag } from "../components/ui";
import { docTypeShort, exceptionName, humanize, money, moneyExact, showValue, when } from "../format";
import { go, href } from "../router";
import { kindName, lineItems, money as held } from "../views";

type View = "both" | "customer" | "carrier";

function source(row: LineItem): string {
  const docs = [...new Set(row.evidence.map((e) => `${docTypeShort(e.doc_type)}${e.page ? ` p. ${e.page}` : ""}`))];
  return docs.length ? docs.join(", ") : row.customer ? "Load record" : "Rate con";
}

export function LinesMain({ load, selected, view, onSelect }: {
  load: LoadDetail; selected: string; view: View; onSelect: (k: string, v?: View) => void;
}) {
  const rows = lineItems(load);
  const s = load.summary;
  const m = held(load);
  const pct = s.customer_total ? Math.round((s.margin / s.customer_total) * 1000) / 10 : 0;
  const checks = load.checks ?? [];
  const showC = view !== "carrier";
  const showP = view !== "customer";
  const cols = 2 + (showC ? 1 : 0) + (showP ? 1 : 0) + (showC && showP ? 1 : 0);

  return (
    <>
      <div className="figs">
        <Fig label="Customer invoice" value={money(s.customer_total)} note={`${money(m.ready)} ready now`} />
        <Fig label="Carrier pay" value={money(s.carrier_total)} />
        <Fig label="Margin" value={money(s.margin)} note={`${pct} percent`} />
        <Fig label="Held" value={money(m.held)} accent note={`${rows.filter((r) => r.status === "held").length} of ${rows.length} lines`} />
      </div>

      <section className="sec">
        <div className="sechead">
          <h2>Line items</h2>
          <div className="segments" role="group" aria-label="Which side">
            {([["both", "Side by side"], ["customer", "Customer invoice"], ["carrier", "Carrier pay"]] as [View, string][]).map(([v, label]) => (
              <button key={v} type="button" aria-pressed={view === v} onClick={() => onSelect(selected, v)}>{label}</button>
            ))}
          </div>
        </div>
        {rows.length === 0 ? (
          <Empty title="No lines yet.">Upload the load record and rate con, and the lines appear here.</Empty>
        ) : (
          <div className="scroll">
            <table className="stack">
              <thead>
                <tr>
                  <th>Line and source</th>
                  {showC && <th className="num">Bill customer</th>}
                  {showP && <th className="num">Pay carrier</th>}
                  {showC && showP && <th className="num">Margin</th>}
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => {
                  const key = `${r.kind}-${i}`;
                  const lit = key === selected;
                  const q = r.evidence.find((e) => e.quote);
                  return [
                    <tr key={key} className={`row-link${lit ? " lit" : ""}`} onClick={() => onSelect(key, view)}>
                      <td data-l="Line">
                        <button type="button" className="pill quiet sm" style={{ padding: 0, height: "auto" }}
                          aria-pressed={lit} onClick={(e) => { e.stopPropagation(); onSelect(key, view); }}>
                          <b style={{ fontWeight: 500 }}>{kindName(r.kind)}</b>
                        </button>
                        <span className="sub">{(r.customer ?? r.carrier)?.description}. {source(r)}</span>
                      </td>
                      {showC && <td className="num big" data-l="Bill customer">{r.customer ? moneyExact(r.customer.amount) : "–"}</td>}
                      {showP && <td className="num big" data-l="Pay carrier">{r.carrier ? moneyExact(r.carrier.amount) : "–"}</td>}
                      {showC && showP && <td className="num" data-l="Margin">{moneyExact(r.margin)}</td>}
                      <td data-l="Status"><LineTag row={r} /></td>
                    </tr>,
                    lit && q ? (
                      <tr key={`${key}-q`} className="lit">
                        <td colSpan={cols} style={{ paddingTop: 0 }}>
                          <Quote flush text={q.quote ?? ""} source={`${docTypeShort(q.doc_type)}, page ${q.page}, line ${q.line}`} />
                        </td>
                      </tr>
                    ) : null,
                  ];
                })}
              </tbody>
              <tfoot>
                <tr>
                  <td>Total</td>
                  {showC && <td className="num big">{moneyExact(s.customer_total)}</td>}
                  {showP && <td className="num big">{moneyExact(s.carrier_total)}</td>}
                  {showC && showP && <td className="num">{moneyExact(s.margin)}</td>}
                  <td />
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </section>

      {checks.length > 0 && (
        <section className="sec">
          <div className="sechead"><h2>Rule checks</h2><span className="small muted">The rules decide. The AI only reads the documents.</span></div>
          <ul className="list">
            {checks.map((c) => (
              <li key={c.rule}>
                <span>{c.name}{c.messages[0] && c.status !== "passed" && <span className="sub small muted" style={{ display: "block" }}>{c.messages[0]}</span>}</span>
                <Tag kind={c.status === "held" ? "held" : c.status === "warning" ? "plain" : "ok"}>{humanize(c.status)}</Tag>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

/** Side panel: the selected line in full. */
export function LineSide({ load, selected }: { load: LoadDetail; selected: string }) {
  const rows = lineItems(load);
  const r = rows.find((x, i) => `${x.kind}-${i}` === selected) ?? rows[0];
  if (!r) return <p className="muted small">Pick a line to see where its numbers came from.</p>;
  const exc = load.exceptions.filter((e) => r.held_by.includes(e.code));
  const task = load.tasks.find((t) => r.held_by.includes(t.exception_code));
  return (
    <>
      <div className="callhead"><h2 style={{ fontSize: "var(--text-lg)" }}>{kindName(r.kind)}</h2><LineTag row={r} /></div>
      <div className="panel" style={{ gap: "var(--space-sm)" }}>
        <h3 style={{ fontSize: "var(--text-md)" }}>The numbers</h3>
        <dl className="kv">
          <dt>Bill customer</dt><dd className="num">{r.customer ? moneyExact(r.customer.amount) : "–"}</dd>
          <dt>Pay carrier</dt><dd className="num">{r.carrier ? moneyExact(r.carrier.amount) : "–"}</dd>
          <dt>Margin</dt><dd className="num">{moneyExact(r.margin)}</dd>
          {r.evidence.map((e) => (
            <div key={`${e.document}-${e.field}`} style={{ display: "contents" }}>
              <dt>{humanize(e.field)}</dt><dd className="num">{showValue(e.field, e.value)}</dd>
            </div>
          ))}
        </dl>
      </div>
      {exc.map((e) => (
        <div key={e.code} className="notice">
          <b style={{ fontWeight: 500 }}>{exceptionName(e.code)}.</b> {e.message}
        </div>
      ))}
      {r.evidence.some((e) => e.quote) && <h3 style={{ fontSize: "var(--text-md)" }}>Evidence</h3>}
      {r.evidence.filter((e) => e.quote).map((e) => (
        <Quote key={`${e.document}-${e.field}`} flush text={e.quote ?? ""}
          source={<a href={`#/loads/${load.summary.load_id}/docs?file=${encodeURIComponent(e.document)}`}>{docTypeShort(e.doc_type)}, page {e.page}, line {e.line}</a>} />
      ))}
      {r.confirmations.map((c, i) => (
        <Quote key={i} flush text={c.quote} source={`${c.by ?? "Carrier"} on the call, ${when(c.at)}`} />
      ))}
      <div className="row">
        {task && task.status !== "resolved" && (
          <>
            <a className="pill go sm" href={`#/loads/${load.summary.load_id}/call?task=${task.id}`}>Call {task.contact?.name ?? "the carrier"}</a>
            <a className="pill soft sm" href={href(`/loads/${load.summary.load_id}/email`, { task: task.id })}>Email</a>
          </>
        )}
        {exc.length > 0 && (
          <button type="button" className="pill soft sm" onClick={() => go(`/loads/${load.summary.load_id}`, { resolve: exc[0].code })}>
            Resolve by hand
          </button>
        )}
      </div>
    </>
  );
}
