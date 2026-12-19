// Status chips: a load's status and a task's status, in plain words.

import type { LoadSummary, TaskStatus } from "../api";

export function LoadChip({ s, waiting }: { s: LoadSummary; waiting?: boolean }) {
  if (s.status === "ready_to_bill") return <span className="chip chip--ready">Ready to bill</span>;
  if (waiting) return <span className="chip chip--waiting">Waiting on carrier</span>;
  return <span className="chip chip--blocked">Blocked</span>;
}

const TASK: Record<TaskStatus, [string, string]> = {
  open: ["Open", "chip--blocked"],
  calling: ["On a call", "chip--waiting"],
  waiting_document: ["Waiting on carrier", "chip--waiting"],
  retry: ["Call again", "chip--waiting"],
  needs_human: ["Needs a person", "chip--human"],
  resolved: ["Resolved", "chip--done"],
};

export function TaskChip({ status }: { status: TaskStatus }) {
  const [label, cls] = TASK[status] ?? [status, "chip--warn"];
  return <span className={`chip ${cls}`}>{label}</span>;
}
