"""The audit packet: one PDF that explains a load to an auditor or a customer who disputes a bill.

    LoadState ──build_packet()──▶ PDF bytes
      1. header            load id, status, "SYNTHETIC SAMPLE" for demo data
      2. reconciliation    customer invoice lines | carrier pay lines | margin
      3. exceptions        what the rules found, the evidence, and how each was resolved
      4. follow-up calls   transcript excerpt + confirmations with the carrier's exact words
      5. audit trail       every event, who did it, when
      6. source documents  the files everything above came from

fpdf2's built-in fonts only know latin-1, so every string goes through clean() first
(e.g. "x" for the multiplication sign, "-" for the minus sign, straight quotes).
"""

from __future__ import annotations

from typing import Any

from fpdf import FPDF

from app.followup.resolve import load_status
from app.store import LoadState

INK = (28, 31, 38)
MUTED = (110, 116, 128)
LINE = (220, 223, 229)
ACCENT = (37, 99, 235)
RED = (185, 28, 28)
GREEN = (21, 128, 61)

UNICODE = {"×": "x", "−": "-", "≠": "!=", "→": "->", "←": "<-", "–": "-",
           "—": "-", "‘": "'", "’": "'", "“": '"', "”": '"', "…": "...",
           "≤": "<=", "≥": ">=", "•": "-", " ": " ", "↔": "<->"}


def clean(text: Any) -> str:
    s = "" if text is None else str(text)
    for bad, good in UNICODE.items():
        s = s.replace(bad, good)
    return s.encode("latin-1", errors="replace").decode("latin-1")


def money(x: float) -> str:
    return f"${x:,.2f}"


class Packet(FPDF):
    def __init__(self, load_id: str, demo: bool):
        super().__init__()
        self.load_id, self.demo = load_id, demo
        self.set_auto_page_break(True, margin=18)
        self.set_margins(18, 16, 18)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*MUTED)
        note = "  |  SYNTHETIC SAMPLE DATA" if self.demo else ""
        self.cell(0, 5, clean(f"Continuity AI audit packet - {self.load_id}{note}  |  page {self.page_no()}"),
                  align="C")

    # ---------- small building blocks ----------

    def text_line(self, text: Any, size: float = 10, style: str = "", color=INK, h: float = 5.5) -> None:
        self.set_font("Helvetica", style, size)
        self.set_text_color(*color)
        self.multi_cell(0, h, clean(text), align="L", new_x="LMARGIN", new_y="NEXT")

    def section(self, title: str) -> None:
        if self.get_y() > self.h - 45:
            self.add_page()
        self.ln(5)
        self.set_font("Helvetica", "B", 12)
        self.set_text_color(*INK)
        self.cell(0, 7, clean(title), new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*LINE)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(2)

    def table(self, headers: list[str], rows: list[list[Any]], widths: list[float]) -> None:
        self.set_font("Helvetica", "B", 8.5)
        self.set_text_color(*MUTED)
        for head, w in zip(headers, widths, strict=True):
            self.cell(w, 6, clean(head))
        self.ln(6)
        self.set_font("Helvetica", "", 8.5)
        self.set_text_color(*INK)
        for row in rows:
            if self.get_y() > self.h - 25:
                self.add_page()
            y = self.get_y()
            heights = []
            for i, (value, w) in enumerate(zip(row, widths, strict=True)):
                self.set_xy(self.l_margin + sum(widths[:i]), y)
                self.multi_cell(w - 2, 4.5, clean(value), align="L", new_x="RIGHT", new_y="TOP")
                heights.append(len(self.multi_cell(w - 2, 4.5, clean(value), dry_run=True, output="LINES")))
            self.set_xy(self.l_margin, y + 4.5 * max(heights) + 1.5)
            self.set_draw_color(*LINE)
            self.line(self.l_margin, self.get_y() - 0.75, self.w - self.r_margin, self.get_y() - 0.75)


# ---------- the sections ----------


def _header(pdf: Packet, state: LoadState) -> None:
    status = load_status(state)
    if state.demo:
        pdf.text_line("SYNTHETIC SAMPLE - all companies, people and numbers are made up", 8, "B", RED)
    pdf.text_line("Audit packet", 9, "", MUTED)
    pdf.text_line(f"Load {state.load_id}", 20, "B", INK, h=10)
    b = state.bundle
    who = []
    if b and b.record:
        who.append(f"Customer: {b.record.customer}")
    if b and b.rate_con:
        who.append(f"Carrier: {b.rate_con.carrier_name}")
    pdf.text_line("   |   ".join(who), 10, "", MUTED)
    label, color = ("READY TO BILL", GREEN) if status == "ready_to_bill" else ("EXCEPTIONS OPEN", RED)
    pdf.text_line(f"Status: {label}    Generated {state.updated_at:%Y-%m-%d %H:%M}", 10, "B", color)


def _reconciliation(pdf: Packet, state: LoadState) -> None:
    r = state.result
    pdf.section("Reconciliation")
    if r is None:
        pdf.text_line("No result yet.", color=MUTED)
        return
    rows = [["Customer invoice", line.description, money(line.amount)] for line in r.customer_invoice]
    rows += [["Carrier pay", line.description, money(line.amount)] for line in r.carrier_pay]
    pdf.table(["Side", "Line", "Amount"], rows, [40, 100, 34])
    pdf.ln(2)
    pdf.text_line(f"Customer total {money(r.customer_total)}   -   Carrier total {money(r.carrier_total)}"
                  f"   =   Margin {money(r.margin)}", 10, "B")


def _evidence(evidence: dict) -> str:
    return ", ".join(f"{k}: {v}" for k, v in evidence.items() if v is not None) or "-"


def _exceptions(pdf: Packet, state: LoadState) -> None:
    pdf.section("Exceptions and how they were resolved")
    current = list(state.result.exceptions if state.result else [])
    firing = {e.code for e in current}
    history = [res.exception for code, res in state.resolutions.items() if code not in firing]
    if not current and not history:
        pdf.text_line("No exceptions: the rules found nothing to fix.", color=MUTED)
    for exc in current + history:
        res = state.resolutions.get(exc.code)
        tag, color = ("RESOLVED", GREEN) if res else ("OPEN", RED)
        pdf.text_line(f"{exc.code}  [{exc.severity.upper()}]  {tag}", 10, "B", color)
        pdf.text_line(exc.message, 9.5)
        pdf.text_line(f"Evidence: {_evidence(exc.evidence)}", 8.5, "", MUTED)
        if res:
            pdf.text_line(f"Resolved by {res.by} ({res.how}, {res.at:%Y-%m-%d %H:%M}): {res.note}", 8.5, "I")
        pdf.ln(2)


def _calls(pdf: Packet, state: LoadState) -> None:
    pdf.section("Follow-up calls")
    if not state.calls:
        pdf.text_line("No calls made.", color=MUTED)
    for call in state.calls:
        outcome = call.outcome or "no outcome"
        pdf.text_line(f"Call {call.id}  -  task {call.task_id}  -  {call.mode}, brain {call.brain}  -  "
                      f"{call.started_at:%Y-%m-%d %H:%M}  -  {outcome}", 9.5, "B")
        for turn in call.turns[:12]:
            who = "Agent" if turn.speaker == "agent" else "Carrier"
            pdf.text_line(f"{who}: {turn.text}", 8.5, "", INK if turn.speaker == "party" else MUTED, h=4.6)
        if len(call.turns) > 12:
            pdf.text_line(f"... {len(call.turns) - 12} more turns", 8.5, "I", MUTED)
        for c in call.confirmations:
            value = ", ".join(f"{k}: {v}" for k, v in c.value.items()) or "-"
            pdf.text_line(f'Confirmation {c.type} ({value}) - quote: "{c.quote}"', 8.5, "B", ACCENT)
        pdf.ln(2)


def _flat(v: Any) -> str:
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    if isinstance(v, dict):
        return ", ".join(f"{k}={x}" for k, x in v.items())
    return str(v)


def _audit(pdf: Packet, state: LoadState) -> None:
    pdf.section("Audit trail")
    rows = []
    for e in state.audit:
        detail = "; ".join(f"{k}: {_flat(v)}" for k, v in e.detail.items() if v not in (None, "", [], {}))
        rows.append([f"{e.at:%m-%d %H:%M}", e.actor, e.action, detail[:220]])
    pdf.table(["Time", "Who", "What", "Detail"], rows, [22, 38, 34, 80])


def _documents(pdf: Packet, state: LoadState) -> None:
    pdf.section("Source documents")
    rows = [[d.filename, d.doc_type, d.parser or "-", "; ".join(d.errors) or "ok"] for d in state.documents]
    pdf.table(["File", "Type", "Parser", "Notes"], rows, [62, 38, 24, 50])


def build_packet(state: LoadState) -> bytes:
    pdf = Packet(state.load_id, state.demo)
    pdf.add_page()
    for part in (_header, _reconciliation, _exceptions, _calls, _audit, _documents):
        part(pdf, state)
    return bytes(pdf.output())
