// Status strip in the top bar: says honestly what is running (LLM agent or the free keyword one,
// OCR, mock backend) and labels synthetic demo data.

import { usingMock, type Health } from "../api";

export default function StatusStrip({ health, demo }: { health: Health | null; demo: boolean }) {
  if (!health) return <div className="statusstrip">connecting</div>;
  const agent = health.brain === "llm" ? "LLM" : "keyword (free)";
  return (
    <div className="statusstrip" role="status" aria-live="polite">
      <span>
        agent: <b>{agent}</b>
      </span>
      <span className="hide-sm">
        OCR: <b>{health.ocr ? "on" : "off"}</b>
      </span>
      <span className="hide-sm">
        vision LLM: <b>{health.vlm ? "on" : "off"}</b>
      </span>
      {usingMock && <span className="tag" title="The backend did not answer, so the browser is running a mock">mock backend</span>}
      {demo && <span className="tag tag--synthetic">Synthetic demo data</span>}
    </div>
  );
}
