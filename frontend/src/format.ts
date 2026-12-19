// Small formatting helpers: money, dates, and plain-English names for codes.

const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 0, maximumFractionDigits: 2 });
const usdCents = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2 });

/** $3,370 (no cents when whole) */
export const money = (n: number | null | undefined) => (n == null ? "–" : usd.format(n));
/** $3,370.00 (always cents, for invoice lines) */
export const moneyExact = (n: number | null | undefined) => (n == null ? "–" : usdCents.format(n));

/** "Dec 15, 09:12" */
export function when(iso: string | null | undefined): string {
  if (!iso) return "–";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
}

/** "09:12:04" */
export function clock(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleTimeString("en-US", { hour12: false });
}

/** DETENTION_OVERCLAIMED → "Detention overclaimed" */
export function humanize(code: string): string {
  const s = code.replace(/_/g, " ").toLowerCase();
  const fixed = s.replace(/\bosd\b/g, "OS&D").replace(/\bpod\b/g, "POD").replace(/\bid\b/g, "ID");
  return fixed.charAt(0).toUpperCase() + fixed.slice(1);
}

// Plain names for exception codes, where the code alone is unclear.
const EXCEPTION_NAMES: Record<string, string> = {
  DETENTION_OVERCLAIMED: "Detention over the rate con",
  DETENTION_NO_EVIDENCE: "Detention without in/out times",
  OSD_NOTED: "Damage noted on POD",
  POD_MISSING: "POD missing",
  POD_UNSIGNED: "POD not signed",
  LINEHAUL_MISMATCH: "Linehaul differs from TMS",
  LUMPER_OVER_CAP: "Lumper above cap",
  LUMPER_DUPLICATE: "Duplicate lumper receipt",
  LUMPER_NOT_AGREED: "Lumper not on rate con",
  DELIVERY_DATE_MISMATCH: "Delivery date differs",
  LUMPER_DATE_MISMATCH: "Lumper date differs",
  RATE_CON_MISSING: "Rate con missing",
  LOAD_RECORD_MISSING: "Not in TMS export",
  NOT_DELIVERED: "Not delivered yet",
};
export const exceptionName = (code: string) => EXCEPTION_NAMES[code] ?? humanize(code);

const DOC_NAMES: Record<string, string> = {
  rate_confirmation: "Rate confirmation",
  pod: "Proof of delivery",
  lumper_receipt: "Lumper receipt",
  detention_receipt: "Detention invoice",
  load_csv: "TMS export",
};
const DOC_SHORT: Record<string, string> = {
  rate_confirmation: "Rate con", pod: "POD", lumper_receipt: "Lumper", detention_receipt: "Detention", load_csv: "TMS export",
};
/** Short name for tabs: "Rate con", "POD" */
export const docTypeShort = (t: string | null) => (t ? (DOC_SHORT[t] ?? humanize(t)) : "Unknown");
export const docTypeName = (t: string | null) => (t ? (DOC_NAMES[t] ?? humanize(t)) : "Unknown type");

/** Render any field / evidence value as short text. */
export function showValue(key: string, v: unknown): string {
  if (v == null) return "–";
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "number") {
    if (/hours|pieces|rows|count/.test(key)) return String(v);
    if (/amount|linehaul|claimed|allowed|cap|max|rate|tms|rate_con/.test(key)) return moneyExact(v);
    return String(v);
  }
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T/.test(v)) return v.slice(11, 16);
  return String(v);
}
