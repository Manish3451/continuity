// Mock backend: a fake server that lives in the browser, so the UI works without FastAPI.
// Used when VITE_MOCK=1 or when /api/health does not answer. ALL DATA HERE IS SYNTHETIC.
//
//   api.ts ──(backend down)──▶ mockApi ──▶ in-memory loads + a tiny keyword "agent"
//
// The keyword agent copies the real rule: a confirmation must quote the carrier's exact words.
// "Call with Earshot" is faked too: a scripted call appears in load.calls a turn at a time.
// "Call by phone" is not faked: phone_ready is false here, as on a server without Twilio keys.

import {
  mailtoUrl,
  type Api, type AuditEvent, type BatchSummary, type CallRecord, type Confirmation, type ConfirmationType,
  type DocumentInfo, type EmailDraft, type FieldValue, type FollowUpTask, type LoadDetail, type LoadExceptionView,
  type LoadSummary, type Persona,
} from "./api";

const now = () => new Date().toISOString().slice(0, 19);
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const clone = <T>(x: T): T => JSON.parse(JSON.stringify(x));

// ---------- synthetic demo loads ----------

function field(value: unknown, page: number, line: number, quote: string): FieldValue {
  return { value, source: "rules", evidence: { page, line, quote } };
}

function doc(filename: string, doc_type: string, fields: Record<string, FieldValue>): DocumentInfo {
  return { filename, doc_type, parser: "pypdf", in_scope: true, classifier: "keyword", fields, errors: [] };
}

const ALWAYS: ConfirmationType[] = ["NO_ANSWER", "CALLBACK", "WRONG_CONTACT", "ESCALATE"];

const CHRIS = {
  name: "Chris Malone", role: "dispatcher", company: "Prairie Line Carriers LLC",
  phone: "(555) 014-2290", email: "dispatch@prairieline.example",
};

function ld1042(): LoadDetail {
  const t = "2026-12-15T09:12:00";
  return {
    summary: {
      load_id: "LD-1042", customer: "Ridgeway Grocers Inc", carrier: "Prairie Line Carriers LLC",
      status: "exceptions", open_exceptions: 2, open_tasks: 2, customer_total: 3370, carrier_total: 2880,
      margin: 490, at_risk: 3370, updated_at: t,
    },
    exceptions: [
      {
        code: "DETENTION_OVERCLAIMED", severity: "block",
        message: "Detention claimed $350.00, rate con allows $300.00 (6 h at receiver − 2 h free = 4 h × $75.00/h).",
        evidence: { claimed: 350, allowed: 300, hours_at_receiver: 6, free_hours: 2, rate: 75 },
        follow_up: "carrier: confirm detention amount or send proof of extra time",
        resolved: false, resolution: null, task_id: "T-1042-DET",
      },
      {
        code: "OSD_NOTED", severity: "block",
        message: "POD notes a problem: 2 cartons damaged. Decide: invoice in full, invoice with deduction, or open a claim.",
        evidence: { osd_notes: "2 cartons damaged", pieces_expected: 24, pieces_delivered: 24 },
        follow_up: null, resolved: false, resolution: null, task_id: "T-1042-OSD",
      },
    ],
    customer_invoice: [
      { description: "Linehaul", amount: 2850 },
      { description: "Detention 4 h × $85.00", amount: 340 },
      { description: "Lumper (re-billed at cost)", amount: 180 },
    ],
    carrier_pay: [
      { description: "Linehaul", amount: 2400 },
      { description: "Detention 4 h × $75.00 (allowed)", amount: 300 },
      { description: "Lumper reimbursement", amount: 180 },
    ],
    documents: [
      doc("LD-1042_rate_confirmation.pdf", "rate_confirmation", {
        load_id: field("LD-1042", 1, 5, "Load #: LD-1042"),
        carrier_name: field("Prairie Line Carriers LLC", 1, 4, "Carrier: Prairie Line Carriers LLC"),
        linehaul: field(2400, 1, 8, "Linehaul rate: $2,400.00"),
        detention_rate_per_hour: field(75, 1, 9, "Detention: $75.00/hr after 2 hrs free"),
        detention_free_hours: field(2, 1, 9, "Detention: $75.00/hr after 2 hrs free"),
        lumper_reimbursable: field(true, 1, 10, "Lumper: Reimbursed with receipt, max $250.00"),
        lumper_max: field(250, 1, 10, "Lumper: Reimbursed with receipt, max $250.00"),
        dispatcher_name: field("Chris Malone", 1, 11, "Dispatcher: Chris Malone (555) 014-2290"),
        dispatcher_phone: field("(555) 014-2290", 1, 11, "Dispatcher: Chris Malone (555) 014-2290"),
      }),
      doc("LD-1042_pod.pdf", "pod", {
        load_id: field("LD-1042", 1, 3, "Load #: LD-1042"),
        delivery_date: field("2026-12-14", 1, 7, "Delivered: 12/14/2026"),
        arrived_at: field("2026-12-14T08:00:00", 1, 8, "Time in: 08:00"),
        departed_at: field("2026-12-14T14:00:00", 1, 9, "Time out: 14:00"),
        pieces_expected: field(24, 1, 6, "Pieces: 24 cartons"),
        pieces_delivered: field(24, 1, 10, "Pieces received: 24"),
        osd_notes: field("2 cartons damaged", 1, 11, "Exceptions (OS&D): 2 cartons damaged"),
        receiver_signed: field(true, 1, 12, "Receiver signature: J. Alvarez (signed)"),
      }),
      doc("LD-1042_detention_receipt.pdf", "detention_receipt", {
        load_id: field("LD-1042", 1, 5, "Load #: LD-1042"),
        hours_claimed: field(6, 1, 6, "Hours at receiver: 6"),
        amount: field(350, 1, 7, "Detention charge: $350.00"),
      }),
      doc("LD-1042_lumper_receipt.pdf", "lumper_receipt", {
        facility: field("Ridgeway DC #4, Dallas TX", 1, 3, "Facility: Ridgeway DC #4, Dallas TX"),
        date: field("2026-12-14", 1, 4, "Date: 12/14/2026"),
        load_id: field("LD-1042", 1, 5, "Reference / Load #: LD-1042"),
        amount: field(180, 1, 7, "Amount paid: $180.00"),
      }),
      doc("loads.csv", "load_csv", {
        customer: field("Ridgeway Grocers Inc", 1, 2, "LD-1042,Ridgeway Grocers Inc,delivered,2026-12-14,2400.0,2850.0,2.0,85.0,yes"),
        rows: { value: 1, source: "table", evidence: null },
      }),
    ],
    tasks: [
      {
        id: "T-1042-DET", load_id: "LD-1042", exception_code: "DETENTION_OVERCLAIMED", contact: CHRIS,
        ask: "Ask them to accept $300 detention (4 billable hours at $75) or send proof of the extra time.",
        facts: { load_id: "LD-1042", carrier: "Prairie Line Carriers LLC", claimed: 350, allowed: 300, hours_at_receiver: 6, free_hours: 2, rate: 75 },
        allowed: ["DETENTION_ACCEPTED", "DETENTION_DISPUTED", ...ALWAYS], status: "open", due: null,
        attempts: 0, confirmations: [], created_at: t,
      },
      {
        id: "T-1042-OSD", load_id: "LD-1042", exception_code: "OSD_NOTED", contact: CHRIS,
        ask: "Ask how many cartons were damaged, whether the receiver accepted them, and whether there are photos.",
        facts: { load_id: "LD-1042", carrier: "Prairie Line Carriers LLC", osd_notes: "2 cartons damaged", pieces_expected: 24 },
        allowed: ["DAMAGE_DETAILS", ...ALWAYS], status: "open", due: null, attempts: 0, confirmations: [], created_at: t,
      },
    ],
    calls: [],
    audit: [
      { at: "2026-12-15T09:11:40", load_id: "LD-1042", actor: "system", action: "documents_uploaded", detail: { files: 5 } },
      { at: "2026-12-15T09:12:00", load_id: "LD-1042", actor: "system", action: "exception_found", detail: { code: "DETENTION_OVERCLAIMED" } },
      { at: "2026-12-15T09:12:00", load_id: "LD-1042", actor: "system", action: "exception_found", detail: { code: "OSD_NOTED" } },
      { at: "2026-12-15T09:12:01", load_id: "LD-1042", actor: "system", action: "task_created", detail: { task: "T-1042-DET" } },
      { at: "2026-12-15T09:12:01", load_id: "LD-1042", actor: "system", action: "task_created", detail: { task: "T-1042-OSD" } },
    ],
  };
}

function simpleLoad(id: string, customer: string, carrier: string, cust: number, carr: number,
  exceptions: LoadExceptionView[], tasks: FollowUpTask[], updated: string): LoadDetail {
  const open = exceptions.filter((e) => !e.resolved);
  return {
    summary: {
      load_id: id, customer, carrier, status: open.some((e) => e.severity === "block") ? "exceptions" : "ready_to_bill",
      open_exceptions: open.length, open_tasks: tasks.length, customer_total: cust, carrier_total: carr,
      margin: cust - carr, at_risk: open.some((e) => e.severity === "block") ? cust : 0, updated_at: updated,
    },
    exceptions,
    customer_invoice: [{ description: "Linehaul", amount: cust }],
    carrier_pay: [{ description: "Linehaul", amount: carr }],
    documents: [
      doc(`${id}_rate_confirmation.pdf`, "rate_confirmation", {
        load_id: field(id, 1, 5, `Load #: ${id}`),
        carrier_name: field(carrier, 1, 4, `Carrier: ${carrier}`),
        linehaul: field(carr, 1, 8, `Linehaul rate: $${carr.toLocaleString("en-US", { minimumFractionDigits: 2 })}`),
      }),
    ],
    tasks, calls: [],
    audit: [{ at: updated, load_id: id, actor: "system", action: "documents_uploaded", detail: { files: 3 } }],
  };
}

function demoLoads(): LoadDetail[] {
  const podTask: FollowUpTask = {
    id: "T-1044-POD", load_id: "LD-1044", exception_code: "POD_MISSING",
    contact: { name: "Dana Ortiz", role: "dispatcher", company: "Bluegate Transport Inc", phone: "(555) 018-4471", email: null },
    ask: "Ask them to send the signed POD for LD-1044, and by when.",
    facts: { load_id: "LD-1044", carrier: "Bluegate Transport Inc" },
    allowed: ["POD_WILL_SEND", "POD_SENT", "POD_UNAVAILABLE", ...ALWAYS], status: "open", due: null,
    attempts: 0, confirmations: [], created_at: "2026-12-16T14:02:00",
  };
  return [
    ld1042(),
    simpleLoad("LD-1043", "Halvorsen Paper Co", "Redline Freight LLC", 2140, 1780, [], [], "2026-12-15T10:30:00"),
    simpleLoad("LD-1044", "Ridgeway Grocers Inc", "Bluegate Transport Inc", 1960, 1625, [{
      code: "POD_MISSING", severity: "block", message: "No proof of delivery. The customer will not pay without a signed POD.",
      evidence: {}, follow_up: "carrier: send the signed POD", resolved: false, resolution: null, task_id: "T-1044-POD",
    }], [podTask], "2026-12-16T14:02:00"),
    simpleLoad("LD-1045", "Corbin Outdoor Supply", "Prairie Line Carriers LLC", 3020, 2550, [{
      code: "DELIVERY_DATE_MISMATCH", severity: "warn", message: "POD delivery date 2026-12-16 ≠ TMS 2026-12-15.",
      evidence: { pod: "2026-12-16", tms: "2026-12-15" }, follow_up: null, resolved: false, resolution: null, task_id: null,
    }], [], "2026-12-17T08:45:00"),
  ];
}

// ---------- the in-memory store ----------

let store: Record<string, LoadDetail> = {};
const calls: Record<string, CallRecord> = {};

function refresh(load: LoadDetail) {
  const open = load.exceptions.filter((e) => !e.resolved);
  const blocked = open.some((e) => e.severity === "block");
  const s = load.summary;
  s.open_exceptions = open.length;
  s.open_tasks = load.tasks.filter((t) => t.status !== "resolved").length;
  s.customer_total = load.customer_invoice.reduce((a, l) => a + l.amount, 0);
  s.carrier_total = load.carrier_pay.reduce((a, l) => a + l.amount, 0);
  s.margin = Math.round((s.customer_total - s.carrier_total) * 100) / 100;
  s.status = blocked ? "exceptions" : "ready_to_bill";
  s.at_risk = blocked ? s.customer_total : 0;
  s.updated_at = now();
}

function audit(load: LoadDetail, actor: string, action: string, detail: Record<string, unknown>) {
  const e: AuditEvent = { at: now(), load_id: load.summary.load_id, actor, action, detail };
  load.audit.push(e);
}

function findTask(taskId: string): [LoadDetail, FollowUpTask] {
  for (const load of Object.values(store)) {
    const t = load.tasks.find((x) => x.id === taskId);
    if (t) return [load, t];
  }
  throw new Error(`task ${taskId} not found`);
}

function summaries(): LoadSummary[] {
  return Object.values(store).map((l) => clone(l.summary));
}

// ---------- email drafts (a short copy of backend/app/followup/email.py) ----------

const EMAIL_SUBJECT: Record<string, string> = {
  POD_MISSING: "signed POD needed", POD_UNSIGNED: "signed POD needed", OSD_NOTED: "damage noted on the POD",
  LINEHAUL_MISMATCH: "linehaul rate does not match", RATE_CON_MISSING: "signed rate con needed",
  LUMPER_OVER_CAP: "lumper above the rate con cap", LUMPER_DUPLICATE: "possible duplicate lumper receipt",
  DETENTION_OVERCLAIMED: "detention amount does not match the rate con",
  DETENTION_NO_EVIDENCE: "in and out times needed for detention",
};

function mockDraft(task: FollowUpTask): EmailDraft {
  const name = task.contact?.name?.split(" ")[0];
  const carrier = task.facts.carrier ? ` (${String(task.facts.carrier)})` : "";
  const body = [
    name ? `Hi ${name},` : "Hello,", "",
    `We are closing out billing for load ${task.load_id}${carrier}. We need one thing from you.`, "",
    "What we need:", `- ${task.ask}`, "",
    "To settle it:", "- Reply to this email with the answer or the document.", "",
    `Please keep ${task.load_id} in the subject line when you reply.`, "",
    "Thank you,", "[Your name]", "[Your brokerage], billing", "[Your phone]",
  ].join("\n");
  const to = task.contact?.email ?? "";
  const subject = `${task.load_id}: ${EMAIL_SUBJECT[task.exception_code] ?? "follow-up needed"}`;
  return { to, subject, body, mailto: mailtoUrl(to, subject, body) };
}

// ---------- the keyword agent (a copy of the free baseline's idea) ----------

function opening(task: FollowUpTask): string {
  const f = task.facts as Record<string, number | string>;
  const who = task.contact?.name ? `Hi ${task.contact.name.split(" ")[0]}, this` : "Hi, this";
  const intro = `${who} is the billing assistant for Sample Freight Brokerage, an automated agent, calling about load ${task.load_id}.`;
  if (task.exception_code === "DETENTION_OVERCLAIMED")
    return `${intro} Your detention invoice says $${f.claimed}, but the POD shows ${f.hours_at_receiver} hours at the receiver, which is ${Number(f.hours_at_receiver) - Number(f.free_hours)} billable hours at $${f.rate}, so $${f.allowed}. Can you confirm $${f.allowed}?`;
  if (task.exception_code === "OSD_NOTED")
    return `${intro} The POD notes "${f.osd_notes}". How many pieces were damaged, did the receiver accept them, and do you have photos?`;
  if (task.exception_code.startsWith("POD"))
    return `${intro} We still need the signed POD. Can you send it, and by when?`;
  return `${intro} ${task.ask}`;
}

/** The one question the agent needs answered, for when the reply did not answer it. */
function question(task: FollowUpTask): string {
  const f = task.facts as Record<string, number | string>;
  if (task.exception_code === "DETENTION_OVERCLAIMED") return `Can you confirm $${f.allowed} for detention on ${task.load_id}, or send proof of the extra time?`;
  if (task.exception_code === "OSD_NOTED") return "How many pieces were damaged, did the receiver accept them, and are there photos?";
  if (task.exception_code.startsWith("POD")) return "When can you send the signed POD?";
  return task.ask;
}

/** The sentence in `text` that contains the match, so the quote is the carrier's own words. */
function sentenceWith(text: string, re: RegExp): string {
  const parts = text.split(/(?<=[.!?])\s+/);
  return (parts.find((p) => re.test(p)) ?? text).trim();
}

type Found = { type: ConfirmationType; value: Record<string, unknown>; quote: string };

function understand(task: FollowUpTask, text: string): Found | null {
  const t = text.toLowerCase();
  const allow = (c: ConfirmationType) => task.allowed.includes(c);
  const q = (re: RegExp) => sentenceWith(text, re);
  if (/wrong (person|number)|not (me|my load)|don'?t handle/.test(t) && allow("WRONG_CONTACT"))
    return { type: "WRONG_CONTACT", value: {}, quote: q(/wrong|not|handle/i) };
  if (/call (me )?back|callback|later|busy/.test(t) && allow("CALLBACK"))
    return { type: "CALLBACK", value: { when: /tomorrow/.test(t) ? "tomorrow" : "later" }, quote: q(/back|later|busy/i) };
  if (task.exception_code === "DETENTION_OVERCLAIMED") {
    const amount = t.match(/\$?\s?(\d{3})/);
    if (/(fine|ok|okay|yes|yeah|sure|agree|works|accept)/.test(t) && !/\b(no|not|dispute)\b/.test(t))
      return { type: "DETENTION_ACCEPTED", value: { amount: amount ? Number(amount[1]) : task.facts.allowed }, quote: q(/fine|ok|yes|yeah|sure|agree|works|accept|\d{3}/i) };
    if (/\b(no|not|dispute|wait|actually|proof)\b/.test(t))
      return { type: "DETENTION_DISPUTED", value: { will_send_proof: /proof|send/.test(t), reason: "carrier disputes the hours" }, quote: q(/no|not|dispute|proof|hours/i) };
  }
  if (task.exception_code === "OSD_NOTED" && /(carton|piece|damag|crush|photo)/.test(t)) {
    const n = t.match(/(\d+|two|three|one)\s+(carton|piece|box)/);
    const words: Record<string, number> = { one: 1, two: 2, three: 3 };
    return {
      type: "DAMAGE_DETAILS",
      value: { pieces: n ? (words[n[1]] ?? Number(n[1])) : null, accepted: !/refus/.test(t), photos: /photo|picture/.test(t) },
      quote: q(/carton|piece|damag|crush|photo/i),
    };
  }
  if (task.exception_code.startsWith("POD") && /(send|email|tonight|tomorrow|today)/.test(t))
    return { type: "POD_WILL_SEND", value: { by: /tomorrow/.test(t) ? "tomorrow" : /tonight/.test(t) ? "tonight" : "today" }, quote: q(/send|email|tonight|tomorrow|today/i) };
  return null;
}

function reply(found: Found | null, task: FollowUpTask): { text: string; done: boolean } {
  if (!found) return { text: `Thanks. ${question(task)}`, done: false };
  switch (found.type) {
    case "DETENTION_ACCEPTED": return { text: `Thanks, I've recorded $${found.value.amount} for detention on ${task.load_id}. Have a good day.`, done: true };
    case "DETENTION_DISPUTED": return { text: "Understood. I'll pass this to our billing team, and please send the signed in and out times. Thanks.", done: true };
    case "DAMAGE_DETAILS": return { text: "Thanks, I've noted the damage details. A person on our team will follow up on the claim. Bye for now.", done: true };
    case "POD_WILL_SEND": return { text: `Great, I've noted the POD is coming ${found.value.by}. Thank you.`, done: true };
    case "CALLBACK": return { text: "No problem, I'll call back then. Thanks.", done: true };
    case "WRONG_CONTACT": return { text: "Sorry about that. Who should I speak with about this load?", done: false };
    default: return { text: "Thanks, noted.", done: true };
  }
}

/** Apply one confirmation to the load, like backend/app/followup/resolve.py does. */
function applyConfirmation(load: LoadDetail, task: FollowUpTask, c: Confirmation) {
  task.confirmations.push(c);
  audit(load, `carrier:${c.by ?? "unknown"}`, "confirmation", { type: c.type, value: c.value, quote: c.quote });
  const ex = load.exceptions.find((e) => e.code === task.exception_code);
  if (c.type === "DETENTION_ACCEPTED" && Number(c.value.amount) <= Number(task.facts.allowed)) {
    task.status = "resolved";
    if (ex) {
      ex.resolved = true;
      ex.resolution = `agent: carrier accepted $${c.value.amount} on the call ("${c.quote}")`;
    }
    audit(load, "agent", "resolved", { code: task.exception_code });
  } else if (["POD_WILL_SEND", "POD_SENT", "RECEIPT_WILL_SEND", "WILL_SEND_SIGNED_TIMES"].includes(c.type)) {
    task.status = "waiting_document";
  } else if (["NO_ANSWER", "CALLBACK", "WRONG_CONTACT"].includes(c.type)) {
    task.status = "retry";
    task.attempts += 1;
  } else {
    task.status = "needs_human";
  }
  refresh(load);
}

function takeTurn(call: CallRecord, text: string) {
  const [load, task] = findTask(call.task_id);
  call.turns.push({ speaker: "party", text, at: now() });
  const found = understand(task, text);
  const fresh: Confirmation[] = [];
  if (found) {
    const c: Confirmation = {
      ...found, turn_index: call.turns.length - 1, call_id: call.id, by: task.contact?.name ?? null, at: now(),
    };
    call.confirmations.push(c);
    call.outcome = call.outcome ?? c.type;
    fresh.push(c);
    applyConfirmation(load, task, c);
  }
  const r = reply(found, task);
  call.turns.push({ speaker: "agent", text: r.text, at: now() });
  if (r.done) endCallRecord(call);
  return { agent_text: r.text, done: r.done, confirmations: fresh, call: clone(call), load: clone(load) };
}

function endCallRecord(call: CallRecord) {
  if (call.status === "ended") return;
  const [load, task] = findTask(call.task_id);
  call.status = "ended";
  call.ended_at = now();
  if (task.status === "calling") task.status = "open";
  const idx = load.calls.findIndex((c) => c.id === call.id);
  if (idx >= 0) load.calls[idx] = clone(call);
  else load.calls.push(clone(call));
  audit(load, "agent", "call_ended", { call: call.id, outcome: call.outcome });
  refresh(load);
}

function newCall(taskId: string, mode: string): CallRecord {
  const [load, task] = findTask(taskId);
  const call: CallRecord = {
    id: `C-${Math.random().toString(36).slice(2, 8)}`, task_id: taskId, load_id: task.load_id, brain: "keyword",
    mode, status: "active", turns: [{ speaker: "agent", text: opening(task), at: now() }], confirmations: [],
    outcome: null, started_at: now(), ended_at: null, cost_usd: 0,
  };
  calls[call.id] = call;
  task.status = "calling";
  audit(load, "agent", "call_started", { call: call.id, mode });
  return call;
}

// What each simulated dispatcher says, per exception. Synthetic scripts.
const SCRIPTS: Record<string, Record<string, string[]>> = {
  cooperative: {
    DETENTION_OVERCLAIMED: ["This is Chris speaking.", "Oh, right. Yeah, $300 is fine, go ahead with that."],
    OSD_NOTED: ["Speaking.", "Two cartons were crushed on the top row. The receiver accepted them and the driver took photos."],
    POD_MISSING: ["This is Dana.", "I'll email the signed POD tonight."],
  },
  busy_callback: { "*": ["Hello?", "I'm slammed right now, call me back tomorrow morning."] },
  disputes: {
    DETENTION_OVERCLAIMED: ["Chris here.", "No, the driver sat there closer to seven hours. I'll send you the signed out time as proof."],
    "*": ["Speaking.", "No, that's not right, I want to talk to someone at billing."],
  },
  wrong_person: { "*": ["Hello?", "Sorry, wrong person, I don't handle billing here."] },
  no_answer: { "*": [] },
};

const PERSONAS: Persona[] = [
  { id: "cooperative", description: "Dispatcher who agrees and gives clear answers" },
  { id: "busy_callback", description: "Busy dispatcher who asks for a call back" },
  { id: "disputes", description: "Dispatcher who disputes the amount and offers proof" },
  { id: "wrong_person", description: "Picks up but is the wrong contact" },
  { id: "no_answer", description: "Nobody picks up" },
];

// ---------- a pretend Earshot call (the real one runs in the Earshot app) ----------

/** Put the call's current state into its load, so polling GET /loads/{id} sees it. */
function upsertCall(load: LoadDetail, call: CallRecord) {
  const idx = load.calls.findIndex((c) => c.id === call.id);
  if (idx >= 0) load.calls[idx] = clone(call);
  else load.calls.push(clone(call));
}

const EARSHOT_STEP_MS = 2500;

function scriptEarshotCall(taskId: string, jobId: string) {
  const [load, task] = findTask(taskId);
  const lines = SCRIPTS.cooperative[task.exception_code] ?? ["Speaking.", "I'm busy, call me back tomorrow."];
  const call: CallRecord = {
    id: `earshot-${jobId}`, task_id: taskId, load_id: task.load_id, brain: "keyword", mode: "earshot:text",
    status: "active", turns: [], confirmations: [], outcome: null, started_at: now(), ended_at: null, cost_usd: 0,
  };
  // 1) the agent's opening, 2) each scripted line from "the user", 3) the end of the call.
  setTimeout(() => {
    call.turns.push({ speaker: "agent", text: opening(task), at: now() });
    if (task.status !== "resolved") task.status = "calling";
    audit(load, "earshot", "call_started", { call: call.id, mode: call.mode });
    upsertCall(load, call);
  }, 1500);
  lines.forEach((line, i) => setTimeout(() => {
    if (call.status === "ended") return;
    takeTurn(call, line); // also ends the call when the agent is done
    upsertCall(load, call);
  }, 1500 + EARSHOT_STEP_MS * (i + 1)));
  setTimeout(() => {
    if (call.status !== "ended") endCallRecord(call);
    const empty = call.confirmations.length === 0;
    if (empty && (task.status === "calling" || task.status === "open")) task.status = "retry"; // like the backend
    upsertCall(load, call);
  }, 1500 + EARSHOT_STEP_MS * (lines.length + 1));
}

// ---------- the mock API ----------

export const mockApi: Api = {
  async health() {
    return { llm: false, jev: false, vlm: false, ocr: false, brain: "keyword", earshot: true, phone_ready: false };
  },
  async demoReset(): Promise<BatchSummary> {
    await wait(400);
    store = Object.fromEntries(demoLoads().map((l) => [l.summary.load_id, l]));
    return { loads: summaries(), dropped: [], unassigned: [], files: [] };
  },
  async upload(files): Promise<BatchSummary> {
    await wait(700);
    const types: [RegExp, string][] = [[/rate/i, "rate_confirmation"], [/pod|bol/i, "pod"], [/lumper/i, "lumper_receipt"],
      [/detention/i, "detention_receipt"], [/\.csv$/i, "load_csv"]];
    const results = files.map((f) => {
      const type = types.find(([re]) => re.test(f.name))?.[1] ?? null;
      return { filename: f.name, doc_type: type, in_scope: type !== null, classifier: "keyword (mock)",
        errors: type ? [] : ["Not a freight document (mock classifier)."] };
    });
    if (!store["LD-1042"] && results.some((r) => r.in_scope)) store["LD-1042"] = ld1042();
    return { loads: summaries(), dropped: results.filter((r) => !r.in_scope).map((r) => r.filename), unassigned: [], files: results };
  },
  async loads() {
    await wait(250);
    return summaries();
  },
  async load(id) {
    await wait(200);
    const l = store[id];
    if (!l) throw new Error(`Load ${id} not found`);
    return clone(l);
  },
  documentUrl: (loadId, filename) => `/api/loads/${encodeURIComponent(loadId)}/documents/${encodeURIComponent(filename)}`,
  packetUrl: (loadId) => `/api/loads/${encodeURIComponent(loadId)}/packet.pdf`,
  async resolve(loadId, code, note, user) {
    await wait(200);
    const load = store[loadId];
    const ex = load.exceptions.find((e) => e.code === code);
    if (ex) {
      ex.resolved = true;
      ex.resolution = `user:${user}: ${note}`;
    }
    load.tasks.filter((t) => t.exception_code === code).forEach((t) => (t.status = "resolved"));
    audit(load, `user:${user}`, "resolved", { code, note });
    refresh(load);
    return clone(load);
  },
  async personas() {
    return PERSONAS;
  },
  async startCall(taskId, mode) {
    await wait(300);
    const call = newCall(taskId, mode);
    return { call: clone(call), agent_text: call.turns[0].text };
  },
  async turn(callId, text) {
    await wait(500);
    return takeTurn(calls[callId], text);
  },
  async endCall(callId) {
    const call = calls[callId];
    endCallRecord(call);
    return { call: clone(call), load: clone(findTask(call.task_id)[0]) };
  },
  async simulate(taskId, persona) {
    await wait(600);
    const [load, task] = findTask(taskId);
    const call = newCall(taskId, `simulated:${persona}`);
    const script = SCRIPTS[persona]?.[task.exception_code] ?? SCRIPTS[persona]?.["*"] ?? [];
    if (script.length === 0) {
      const c: Confirmation = { type: "NO_ANSWER", value: {}, quote: "", turn_index: 0, call_id: call.id, by: null, at: now() };
      call.turns = [{ speaker: "agent", text: "(no answer after 6 rings)", at: now() }];
      call.outcome = "NO_ANSWER";
      task.status = "retry";
      task.attempts += 1;
      audit(load, "agent", "confirmation", { type: c.type });
    }
    for (const line of script) {
      if (call.status === "ended") break;
      takeTurn(call, line);
    }
    endCallRecord(call);
    return { call: clone(call), load: clone(load) };
  },
  async startEarshot(taskId) {
    await wait(300);
    findTask(taskId); // throws if unknown, like the real 404
    const jobId = "J" + Array.from({ length: 12 }, () => Math.floor(Math.random() * 16).toString(16)).join("");
    scriptEarshotCall(taskId, jobId);
    return { job_id: jobId, url: `http://localhost:8000/?job=${jobId}#live%20call`, ws_url: "ws://localhost:8000/ws/duplex" };
  },
  async followups() {
    await wait(200);
    return Object.values(store).flatMap((l) => l.tasks.map((t) => ({
      task_id: t.id, load_id: l.summary.load_id, exception_code: t.exception_code, ask: t.ask, status: t.status,
      attempts: t.attempts, due: t.due, contact: t.contact, amount: null,
      message: l.exceptions.find((e) => e.code === t.exception_code)?.message ?? null,
      last_quote: t.confirmations.at(-1)?.quote ?? null, created_at: t.created_at,
    })));
  },
  async documentText(loadId, filename) {
    await wait(150);
    const d = store[loadId]?.documents.find((x) => x.filename === filename);
    if (!d) throw new Error(`no document ${filename}`);
    // The mock has no files, only the quoted lines behind each field: show those.
    const fields = Object.entries(d.fields).map(([name, f]) => ({
      name, value: f.value, source: f.source, page: f.evidence?.page ?? null, line: f.evidence?.line ?? null,
      quote: f.evidence?.quote ?? null,
    }));
    const lines = fields.filter((f) => f.quote).map((f) => ({ number: f.line ?? 0, text: f.quote ?? "", confidence: 1 }))
      .sort((a, b) => a.number - b.number);
    return { filename, doc_type: d.doc_type ?? undefined, parser: "mock", pages: [{ number: 1, needs_ocr: false, lines }], fields };
  },
  async emailDraft(taskId) {
    await wait(150);
    return mockDraft(findTask(taskId)[1]);
  },
  async markEmailSent(taskId, sent) {
    await wait(200);
    const [load, task] = findTask(taskId);
    const draft = mockDraft(task);
    const before = task.status;
    if (task.status === "open" || task.status === "retry") task.status = "waiting_document";
    audit(load, `user:${sent?.user ?? "you"}`, "email_marked_sent", {
      task_id: task.id, code: task.exception_code, to: sent?.to || draft.to, subject: sent?.subject || draft.subject,
      status_before: before, status_after: task.status,
    });
    refresh(load);
    return { task: clone(task), load: clone(load) };
  },
  async startPhone(taskId) {
    await wait(200);
    findTask(taskId);
    // Like the real server without Twilio keys (503). The mock never pretends to dial a phone.
    throw new Error("phone not configured: set the TWILIO_* keys in .env (docs/PHONE.md)");
  },
};
