// One typed confirmation from a call: the type, its value, and the carrier's exact words.

import type { Confirmation } from "../api";
import { humanize, showValue } from "../format";

export default function ConfirmationCard({ c }: { c: Confirmation }) {
  const value = Object.entries(c.value).filter(([, v]) => v !== null && v !== "");
  return (
    <article className="confirm" aria-label={`Confirmation: ${humanize(c.type)}`}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <b style={{ fontWeight: 500 }}>{humanize(c.type)}</b>
        <span className="small muted">turn {c.turn_index}</span>
      </div>
      {value.length > 0 && (
        <dl className="kv">
          {value.map(([k, v]) => (
            <div key={k} style={{ display: "contents" }}><dt>{humanize(k)}</dt><dd>{showValue(k, v)}</dd></div>
          ))}
        </dl>
      )}
      {c.quote && <blockquote>“{c.quote}” {c.by ? `${c.by}` : ""}</blockquote>}
    </article>
  );
}
