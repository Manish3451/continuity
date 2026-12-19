// One typed confirmation from a call: the type, its value, and the carrier's exact words.

import type { Confirmation } from "../api";
import { humanize, showValue } from "../format";

export default function ConfirmationCard({ c }: { c: Confirmation }) {
  const value = Object.entries(c.value).filter(([, v]) => v !== null && v !== "");
  return (
    <article className="confirm" aria-label={`Confirmation ${humanize(c.type)}`}>
      <div className="confirm-head">
        <span>{humanize(c.type)}</span>
        <span className="mono">turn #{c.turn_index}</span>
      </div>
      <div className="confirm-body">
        {value.length > 0 && (
          <dl className="kv" style={{ marginTop: 0 }}>
            {value.map(([k, v]) => (
              <div key={k} style={{ display: "contents" }}>
                <dt>{humanize(k)}</dt>
                <dd>{showValue(k, v)}</dd>
              </div>
            ))}
          </dl>
        )}
        {c.quote && (
          <p className="confirm-quote">
            <span className="muted">{c.by ?? "Carrier"} said </span>
            <mark className="quote">"{c.quote}"</mark>
          </p>
        )}
      </div>
    </article>
  );
}
