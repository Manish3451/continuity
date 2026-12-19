"""The data shapes. Every later step fills these in; the rules only ever read these.

    file ──read──▶ Document (type + fields) ──group by load──▶ LoadBundle ──rules──▶ LoadResult

Extraction (regex today, LLM later) must produce exactly these shapes, so the rules never
care how a document was read.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class DocType(StrEnum):
    RATE_CON = "rate_confirmation"
    POD = "pod"
    LUMPER = "lumper_receipt"
    DETENTION = "detention_receipt"
    LOAD_CSV = "load_csv"


# ---------- one shape per document type ----------


class RateCon(BaseModel):
    """Broker ↔ carrier agreement: what the BROKER PAYS the carrier."""

    load_id: str
    carrier_name: str
    linehaul: float  # agreed freight rate, USD
    detention_free_hours: float = 2.0  # waiting time that is not paid
    detention_rate_per_hour: float = 0.0
    lumper_reimbursable: bool = True  # broker pays the lumper back, with a receipt
    lumper_max: float | None = None  # cap, if the rate con names one
    dispatcher_name: str | None = None  # who to call at the carrier (follow-up calls)
    dispatcher_phone: str | None = None
    dispatcher_email: str | None = None


class POD(BaseModel):
    """Proof of delivery: the bill of lading signed at the receiver."""

    load_id: str
    delivery_date: date
    arrived_at: datetime | None = None  # truck in at the receiver (used for detention)
    departed_at: datetime | None = None  # truck out
    receiver_signed: bool
    pieces_expected: int | None = None
    pieces_delivered: int | None = None
    osd_notes: str | None = None  # over / short / damaged remarks, e.g. "2 cartons damaged"


class LumperReceipt(BaseModel):
    load_id: str
    amount: float
    date: date
    facility: str | None = None


class DetentionReceipt(BaseModel):
    """The carrier's detention claim."""

    load_id: str
    amount: float
    hours_claimed: float | None = None


class LoadRecord(BaseModel):
    """One row of the broker's TMS export: the customer side (what the broker BILLS)."""

    load_id: str
    customer: str
    status: str  # "delivered", "in_transit", ...
    delivery_date: date | None = None
    carrier_linehaul: float  # what the TMS says we pay the carrier; should equal the rate con
    customer_linehaul: float  # what the customer pays us
    customer_detention_free_hours: float = 2.0
    customer_detention_rate_per_hour: float = 0.0
    customer_pays_lumper: bool = True  # lumper is re-billed to the customer at cost


# ---------- grouping and results ----------


class LoadBundle(BaseModel):
    """Everything we have for one load. Missing documents are None."""

    load_id: str
    record: LoadRecord | None = None
    rate_con: RateCon | None = None
    pod: POD | None = None
    lumper: list[LumperReceipt] = Field(default_factory=list)
    detention: list[DetentionReceipt] = Field(default_factory=list)


class Severity(StrEnum):
    BLOCK = "block"  # cannot invoice until resolved
    WARN = "warn"  # invoice can go, but a human should look


class LoadException(BaseModel):
    """One problem found by one rule. Named LoadException so it never clashes with Python's Exception."""

    code: str  # stable id, e.g. "DETENTION_OVERCLAIMED"
    severity: Severity
    message: str  # plain English for the billing person
    evidence: dict = Field(default_factory=dict)  # the numbers behind the message
    follow_up: str | None = None  # who to chase, for the later voice/email step


class InvoiceLine(BaseModel):
    description: str
    amount: float


class LoadResult(BaseModel):
    load_id: str
    status: str  # "ready_to_bill" or "exceptions"
    exceptions: list[LoadException]
    customer_invoice: list[InvoiceLine]  # what we would bill the customer
    carrier_pay: list[InvoiceLine]  # what we owe the carrier

    @property
    def customer_total(self) -> float:
        return round(sum(x.amount for x in self.customer_invoice), 2)

    @property
    def carrier_total(self) -> float:
        return round(sum(x.amount for x in self.carrier_pay), 2)

    @property
    def margin(self) -> float:
        return round(self.customer_total - self.carrier_total, 2)
