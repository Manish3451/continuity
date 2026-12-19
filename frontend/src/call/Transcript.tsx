// Live transcript of a call. A carrier line that holds a confirmation's quote gets the
// quote highlighted, so you can see the exact words the update is based on.

import { useEffect, useRef, type ReactNode } from "react";
import type { CallTurn, Confirmation } from "../api";

/** Split `text` around `quote` (case and spacing ignored) so the quote can be wrapped in <mark>. */
export function splitQuote(text: string, quote: string): [string, string, string] | null {
  const q = quote.trim().replace(/\s+/g, " ").toLowerCase();
  if (!q) return null;
  const flat = text.replace(/\s+/g, " ");
  const at = flat.toLowerCase().indexOf(q);
  if (at < 0) return null;
  return [flat.slice(0, at), flat.slice(at, at + q.length), flat.slice(at + q.length)];
}

export default function Transcript({ turns, confirmations, partyName, interim }: {
  turns: CallTurn[]; confirmations: Confirmation[]; partyName: string; interim?: string;
}) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [turns.length, interim]);

  return (
    <div className="transcript" aria-live="polite" aria-label="Call transcript">
      {turns.map((t, i) => {
        const quotes = confirmations.filter((c) => c.turn_index === i);
        let body: ReactNode = t.text;
        for (const c of quotes) {
          const parts = splitQuote(t.text, c.quote);
          if (parts) body = <>{parts[0]}<mark className="quote">{parts[1]}</mark>{parts[2]}</>;
        }
        return (
          <div key={i} className="turn" data-speaker={t.speaker}>
            <span className="who">{t.speaker === "agent" ? "Agent" : partyName} <span className="idx">#{i}</span></span>
            <p className="said">{body}</p>
          </div>
        );
      })}
      {interim && (
        <div className="turn" data-speaker="party">
          <span className="who">{partyName}</span>
          <p className="said muted">{interim}</p>
        </div>
      )}
      <div ref={end} />
    </div>
  );
}
