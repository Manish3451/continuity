// Typed client for the backend API (docs/CONTRACT.md, section "A → D").
// Every screen talks to the server through these functions only.
//
//   screen ──calls──▶ api.loads() ──fetch──▶ /api/loads   (real backend)
//                                   └──or──▶ mock.ts       (VITE_MOCK=1, or /api/health failed)

import { authHeaders, forget, signedIn, withToken } from "./auth";
import { mockApi } from "./mock";

// ---------- shapes (match docs/CONTRACT.md and backend/app/followup/models.py) ----------

export type Health = {
  llm: boolean; jev: boolean; vlm: boolean; ocr: boolean; brain: "llm" | "keyword";
  earshot: boolean; // is the Earshot voice-agent app reachable (docs/EARSHOT_HANDOFF.md)
  phone_ready?: boolean; // Twilio keys + a public https URL are set (docs/PHONE.md)
  // Optional Google sign-in (docs/LOGIN_AND_INBOX.md). The URL and anon key are public by design.
  auth_required?: boolean;
  supabase_url?: string;
  supabase_anon_key?: string;
};

export type LoadSummary = {
  load_id: string;
  customer: string | null;
  carrier: string | null;
  status: "ready_to_bill" | "exceptions";
  open_exceptions: number;
  open_tasks: number;
  customer_total: number;
  carrier_total: number;
  margin: number;
  at_risk: number; // money held up by open BLOCK exceptions
  held_total?: number; // only the lines that are really blocked (Sprint A)
  ready_total?: number;
  updated_at: string;
};

export type FileResult = {
  filename: string;
  doc_type: string | null;
  in_scope: boolean;
  classifier: string | null;
  errors: string[];
  parser?: string; // which reader: "pypdf", "rapidocr", "csv"...
  scope_score?: number | null; // 0..1, how sure we are it is a freight document
  fields?: number;
  pages?: number;
};

export type BatchSummary = {
  loads: LoadSummary[];
  dropped: string[];
  unassigned: string[];
  files: FileResult[];
};

export type Evidence = { page: number; line: number; quote: string };
export type FieldValue = { value: unknown; source: string; evidence: Evidence | null };

export type DocumentInfo = {
  filename: string;
  doc_type: string | null;
  parser: string | null;
  in_scope: boolean | number; // the backend may send a 0..1 score; truthy = in scope
  classifier: string | null;
  fields: Record<string, FieldValue>;
  errors: string[];
};

export type LoadExceptionView = {
  code: string;
  severity: "block" | "warn";
  message: string;
  evidence: Record<string, unknown>;
  follow_up: string | null;
  resolved: boolean;
  resolution: string | null;
  task_id: string | null;
};

export type Line = { description: string; amount: number };

export type ConfirmationType =
  | "POD_WILL_SEND" | "POD_SENT" | "POD_UNAVAILABLE"
  | "DETENTION_ACCEPTED" | "DETENTION_DISPUTED"
  | "TIMES_CONFIRMED" | "WILL_SEND_SIGNED_TIMES"
  | "RECEIPT_WILL_SEND" | "AMOUNT_CORRECTED" | "DAMAGE_DETAILS"
  | "NO_ANSWER" | "CALLBACK" | "WRONG_CONTACT" | "ESCALATE";

export type Contact = {
  name: string | null;
  role: string;
  company: string | null;
  phone: string | null;
  email: string | null;
};

export type TaskStatus = "open" | "calling" | "waiting_document" | "needs_human" | "resolved" | "retry";

export type Confirmation = {
  type: ConfirmationType;
  value: Record<string, unknown>;
  quote: string; // the carrier's exact words
  turn_index: number; // which turn of the call holds the quote
  call_id: string;
  by: string | null;
  at: string;
};

export type FollowUpTask = {
  id: string;
  load_id: string;
  exception_code: string;
  contact: Contact | null;
  ask: string;
  facts: Record<string, unknown>;
  allowed: ConfirmationType[];
  status: TaskStatus;
  due: string | null;
  attempts: number;
  confirmations: Confirmation[];
  created_at: string;
};

export type CallTurn = { speaker: "agent" | "party" | string; text: string; at: string };

export type CallRecord = {
  id: string;
  task_id: string;
  load_id: string;
  brain: string;
  mode: string;
  status: "active" | "ended" | string;
  turns: CallTurn[];
  confirmations: Confirmation[];
  outcome: ConfirmationType | null;
  started_at: string;
  ended_at: string | null;
  cost_usd: number;
};

export type AuditEvent = {
  at: string;
  load_id: string;
  actor: string;
  action: string;
  detail: Record<string, unknown>;
};

export type LoadDetail = {
  summary: LoadSummary;
  exceptions: LoadExceptionView[];
  customer_invoice: Line[];
  carrier_pay: Line[];
  documents: DocumentInfo[];
  tasks: FollowUpTask[];
  calls: CallRecord[];
  audit: AuditEvent[];
  line_items?: LineItem[]; // Sprint A: optional so an older server still works
  checks?: Check[];
  activity?: Activity[];
};

// ---------- Sprint A shapes (backend/app/api/views.py) ----------

export type LineKind = "linehaul" | "detention" | "lumper" | "other";
export type LineEvidence = {
  document: string; doc_type: string; field: string; value: unknown;
  page: number | null; line: number | null; quote: string | null;
};
export type LineItem = {
  kind: LineKind;
  customer: Line | null;
  carrier: Line | null;
  margin: number;
  status: "ready" | "held" | "confirmed";
  held_by: string[];
  resolved_by: string | null;
  evidence: LineEvidence[];
  confirmations: { type: ConfirmationType; quote: string; by: string | null; at: string; value: Record<string, unknown> }[];
};
export type Check = {
  rule: string; name: string; status: "passed" | "held" | "warning" | "resolved"; codes: string[]; messages: string[];
};
export type Activity = { at: string; actor: string; action: string; text: string };
export type FollowUpRow = {
  task_id: string; load_id: string; exception_code: string; ask: string; status: TaskStatus;
  attempts: number; due: string | null; contact: Contact | null; amount: number | null;
  message: string | null; last_quote: string | null; created_at: string;
};
export type DocumentText = {
  filename: string; doc_type?: string; parser?: string; in_scope?: number; error?: string;
  pages: { number: number; needs_ocr: boolean; lines: { number: number; text: string; confidence: number }[] }[];
  fields: { name: string; value: unknown; source: string | null; page: number | null; line: number | null; quote: string | null }[];
};

export type Persona = { id: string; description: string };

export type StartCallResponse = { call: CallRecord; agent_text: string };
export type TurnResponse = {
  agent_text: string;
  done: boolean;
  confirmations: Confirmation[];
  call: CallRecord;
  load: LoadDetail;
};
export type CallAndLoad = { call: CallRecord; load: LoadDetail };
/** Earshot took the call job. The page opens `ws_url` (the live call); its CallRecord id will be "earshot-<job_id>". */
export type EarshotJob = { job_id: string; url: string; ws_url: string };
/** Twilio is dialling. The CallRecord (mode "phone") fills in as the call goes; poll the load to see it. */
export type PhoneCall = { call: CallRecord; twilio_sid: string };

/** Sprint C1: a chase email draft (backend/app/followup/email.py). Continuity does not send it. */
export type EmailDraft = { to: string; subject: string; body: string; mailto: string };
/** What the person really sent, if they edited the draft. */
export type EmailSent = { to?: string; subject?: string; user?: string };
export type TaskAndLoad = { task: FollowUpTask; load: LoadDetail };

// ---------- the client ----------

export interface Api {
  health(): Promise<Health>;
  demoReset(): Promise<BatchSummary>;
  upload(files: File[]): Promise<BatchSummary>;
  loads(): Promise<LoadSummary[]>;
  load(id: string): Promise<LoadDetail>;
  documentUrl(loadId: string, filename: string): string;
  packetUrl(loadId: string): string;
  resolve(loadId: string, code: string, note: string, user: string): Promise<LoadDetail>;
  personas(): Promise<Persona[]>;
  startCall(taskId: string, mode: "text" | "voice"): Promise<StartCallResponse>;
  turn(callId: string, text: string): Promise<TurnResponse>;
  endCall(callId: string): Promise<CallAndLoad>;
  simulate(taskId: string, persona: string): Promise<CallAndLoad>;
  startEarshot(taskId: string): Promise<EarshotJob>;
  followups(): Promise<FollowUpRow[]>;
  documentText(loadId: string, filename: string): Promise<DocumentText>;
  emailDraft(taskId: string): Promise<EmailDraft>;
  markEmailSent(taskId: string, sent?: EmailSent): Promise<TaskAndLoad>;
  startPhone(taskId: string): Promise<PhoneCall>;
}

/** Error with the server's message, so screens can show what broke. */
export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = { ...(init?.headers as Record<string, string> | undefined), ...(await authHeaders()) };
  const res = await fetch(path, { ...init, headers });
  if (res.status === 401 && signedIn()) {
    forget(); // the sign-in expired or was revoked: reload shows the sign-in page
    window.location.reload();
  }
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* body was not JSON; keep the status text */
    }
    throw new ApiError(res.status, message);
  }
  return res.json() as Promise<T>;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const enc = encodeURIComponent;

export const realApi: Api = {
  health: () => request("/api/health"),
  demoReset: () => request("/api/demo/reset", { method: "POST" }),
  upload: (files) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    return request("/api/upload", { method: "POST", body: form });
  },
  loads: () => request("/api/loads"),
  load: (id) => request(`/api/loads/${enc(id)}`),
  // Plain links cannot send a header, so these carry the sign-in token in the URL (only when signed in).
  documentUrl: (loadId, filename) => withToken(`/api/loads/${enc(loadId)}/documents/${enc(filename)}`),
  packetUrl: (loadId) => withToken(`/api/loads/${enc(loadId)}/packet.pdf`),
  resolve: (loadId, code, note, user) =>
    request(`/api/loads/${enc(loadId)}/exceptions/${enc(code)}/resolve`, json({ note, user })),
  personas: () => request("/api/personas"),
  startCall: (taskId, mode) => request(`/api/tasks/${enc(taskId)}/calls`, json({ mode })),
  turn: (callId, text) => request(`/api/calls/${enc(callId)}/turn`, json({ text })),
  endCall: (callId) => request(`/api/calls/${enc(callId)}/end`, { method: "POST" }),
  simulate: (taskId, persona) => request(`/api/tasks/${enc(taskId)}/simulate`, json({ persona })),
  startEarshot: (taskId) => request(`/api/tasks/${enc(taskId)}/earshot`, { method: "POST" }),
  followups: () => request("/api/followups"),
  documentText: (loadId, filename) => request(`/api/loads/${enc(loadId)}/documents/${enc(filename)}/text`),
  emailDraft: (taskId) => request(`/api/tasks/${enc(taskId)}/email`),
  markEmailSent: (taskId, sent) => request(`/api/tasks/${enc(taskId)}/email/sent`, json(sent ?? {})),
  startPhone: (taskId) => request(`/api/tasks/${enc(taskId)}/phone`, { method: "POST" }),
};

/** mailto: link (RFC 6068), the same encoding as the backend: %20 spaces, %0D%0A line breaks. */
export function mailtoUrl(to: string, subject: string, body: string): string {
  const crlf = body.replace(/\r?\n/g, "\r\n");
  return `mailto:${encodeURIComponent(to.trim()).replace(/%40/g, "@")}?subject=${enc(subject)}&body=${enc(crlf)}`;
}

// Which client is live. Decided once at start-up by connect().
export let api: Api = realApi;
export let usingMock = false;

/**
 * Pick the backend: mock if VITE_MOCK=1, or if /api/health does not answer.
 * Returns the health flags so the status strip can show what is running.
 */
export async function connect(): Promise<Health> {
  if (import.meta.env.VITE_MOCK === "1") {
    api = mockApi;
    usingMock = true;
    return mockApi.health();
  }
  try {
    return await realApi.health();
  } catch {
    api = mockApi;
    usingMock = true;
    return mockApi.health();
  }
}
