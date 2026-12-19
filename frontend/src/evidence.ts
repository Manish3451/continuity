// Links an exception to the document lines that prove it.
//
//   DETENTION_OVERCLAIMED ──▶ detention invoice: amount, hours   +   POD: time in, time out
//
// The contract gives each extracted field an evidence {page, line, quote}; this file says which
// fields belong to which exception, so one click can show the exact source line.

import type { DocumentInfo, Evidence } from "./api";

const LINKS: Record<string, [docType: string, field: string][]> = {
  DETENTION_OVERCLAIMED: [["detention_receipt", "amount"], ["detention_receipt", "hours_claimed"], ["pod", "arrived_at"], ["pod", "departed_at"], ["rate_confirmation", "detention_rate_per_hour"]],
  DETENTION_NO_EVIDENCE: [["detention_receipt", "amount"], ["pod", "arrived_at"], ["pod", "departed_at"]],
  OSD_NOTED: [["pod", "osd_notes"], ["pod", "pieces_expected"], ["pod", "pieces_delivered"]],
  POD_UNSIGNED: [["pod", "receiver_signed"]],
  LINEHAUL_MISMATCH: [["rate_confirmation", "linehaul"]],
  LUMPER_OVER_CAP: [["lumper_receipt", "amount"], ["rate_confirmation", "lumper_max"]],
  LUMPER_NOT_AGREED: [["lumper_receipt", "amount"], ["rate_confirmation", "lumper_reimbursable"]],
  LUMPER_DUPLICATE: [["lumper_receipt", "amount"], ["lumper_receipt", "date"]],
  LUMPER_DATE_MISMATCH: [["lumper_receipt", "date"], ["pod", "delivery_date"]],
  DELIVERY_DATE_MISMATCH: [["pod", "delivery_date"]],
};

export type SourceRef = { filename: string; field: string; evidence: Evidence };

/** Every quoted source line behind one exception, in a stable order. */
export function sourcesFor(code: string, docs: DocumentInfo[]): SourceRef[] {
  const out: SourceRef[] = [];
  for (const [docType, field] of LINKS[code] ?? []) {
    for (const d of docs) {
      const ev = d.doc_type === docType ? d.fields[field]?.evidence : null;
      if (ev) out.push({ filename: d.filename, field, evidence: ev });
    }
  }
  return out;
}

/** The lines we know of one document (from its fields' quotes), sorted by page and line. */
export function knownLines(doc: DocumentInfo): { page: number; line: number; text: string; fields: string[] }[] {
  const byKey = new Map<string, { page: number; line: number; text: string; fields: string[] }>();
  for (const [name, f] of Object.entries(doc.fields)) {
    if (!f.evidence) continue;
    const key = `${f.evidence.page}:${f.evidence.line}`;
    const row = byKey.get(key) ?? { page: f.evidence.page, line: f.evidence.line, text: f.evidence.quote, fields: [] };
    row.fields.push(name);
    byKey.set(key, row);
  }
  return [...byKey.values()].sort((a, b) => a.page - b.page || a.line - b.line);
}
