// The Sprint A shapes, with a browser-side fallback.
//
//   server sends line_items / checks / activity  ──▶ use them as they are
//   server does not (mock mode, older backend)    ──▶ build them here with the same rules as
//                                                     backend/app/api/views.py
//
// Which exception holds which line (keep in step with views.py):
//   LINEHAUL_MISMATCH → linehaul   LUMPER_* → lumper   DETENTION_* → detention
//   any other BLOCK → every line   WARN → nothing

import type { Activity, LineItem, LineKind, LoadDetail } from "./api";
import { humanize } from "./format";

const KINDS: LineKind[] = ["linehaul", "detention", "lumper"];

export function lineKind(description: string): LineKind {
  const d = description.toLowerCase();
  return KINDS.find((k) => d.includes(k)) ?? "other";
}

export function codeKind(code: string): LineKind | "all" {
  if (code === "LINEHAUL_MISMATCH") return "linehaul";
  if (code.startsWith("LUMPER")) return "lumper";
  if (code.startsWith("DETENTION")) return "detention";
  return "all";
}

export function lineItems(d: LoadDetail): LineItem[] {
  if (d.line_items) return d.line_items;
  const open = d.exceptions.filter((e) => !e.resolved && e.severity === "block");
  const group = (lines: LoadDetail["customer_invoice"]) => {
    const out: Record<string, typeof lines> = {};
    lines.forEach((l) => (out[lineKind(l.description)] ??= []).push(l));
    return out;
  };
  const cust = group(d.customer_invoice);
  const carr = group(d.carrier_pay);
  const rows: LineItem[] = [];
  for (const kind of [...KINDS, "other"] as LineKind[]) {
    const a = cust[kind] ?? [];
    const b = carr[kind] ?? [];
    for (let i = 0; i < Math.max(a.length, b.length); i++) {
      const held = open.filter((e) => ["all", kind].includes(codeKind(e.code))).map((e) => e.code);
      const resolved = d.exceptions.some((e) => e.resolved && codeKind(e.code) === kind);
      rows.push({
        kind, customer: a[i] ?? null, carrier: b[i] ?? null,
        margin: Math.round(((a[i]?.amount ?? 0) - (b[i]?.amount ?? 0)) * 100) / 100,
        status: held.length ? "held" : resolved ? "confirmed" : "ready",
        held_by: held, resolved_by: resolved ? "confirmation" : null, evidence: [], confirmations: [],
      });
    }
  }
  return rows;
}

export function money(d: LoadDetail): { held: number; ready: number } {
  if (d.summary.held_total != null && d.summary.ready_total != null) {
    return { held: d.summary.held_total, ready: d.summary.ready_total };
  }
  const rows = lineItems(d);
  const held = rows.filter((r) => r.status === "held").reduce((s, r) => s + (r.customer?.amount ?? 0), 0);
  const total = rows.reduce((s, r) => s + (r.customer?.amount ?? 0), 0);
  return { held, ready: total - held };
}

export function activity(d: LoadDetail): Activity[] {
  if (d.activity) return d.activity;
  return [...d.audit].reverse().map((a) => ({ at: a.at, actor: a.actor, action: a.action, text: humanize(a.action) }));
}

/** "Linehaul", "Detention", "Lumper" */
export const kindName = (k: LineKind) => (k === "other" ? "Other" : k.charAt(0).toUpperCase() + k.slice(1));
