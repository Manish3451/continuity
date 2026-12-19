"""Reconciliation: plain, deterministic rules over a LoadBundle. No AI in this file.

Each rule is a small function:   LoadBundle  ──▶  list[LoadException]   (empty list = all good)

    reconcile(bundle)
      ├─ run every rule in RULES      → exceptions
      ├─ build carrier pay            (what we owe the carrier)
      ├─ build customer invoice       (what we bill the customer, incl. recovered accessorials)
      └─ status = "ready_to_bill" if no BLOCK exception, else "exceptions"

Why deterministic? An LLM may READ a document, but money decisions must be exact, repeatable
and explainable: "claimed $350, the rate con allows $300" is arithmetic, not judgement.
"""

from __future__ import annotations

from collections.abc import Callable

from app.models import (
    InvoiceLine,
    LoadBundle,
    LoadException,
    LoadResult,
    Severity,
)

CENT = 0.01  # tolerance for money comparisons


# ---------- helpers ----------


def wait_hours(bundle: LoadBundle) -> float | None:
    """Hours the truck spent at the receiver, from the POD's in/out times."""
    pod = bundle.pod
    if pod is None or pod.arrived_at is None or pod.departed_at is None:
        return None
    return round((pod.departed_at - pod.arrived_at).total_seconds() / 3600, 2)


def billable_hours(total: float, free: float) -> float:
    """Detention is only paid for time beyond the free hours."""
    return max(0.0, round(total - free, 2))


def carrier_detention_allowed(bundle: LoadBundle) -> float | None:
    """What the rate con lets the carrier charge for detention, or None if we can't tell."""
    hours = wait_hours(bundle)
    rc = bundle.rate_con
    if hours is None or rc is None:
        return None
    return round(billable_hours(hours, rc.detention_free_hours) * rc.detention_rate_per_hour, 2)


# ---------- the rules ----------


def rule_required_documents(b: LoadBundle) -> list[LoadException]:
    out = []
    if b.record is None:
        out.append(LoadException(
            code="LOAD_RECORD_MISSING", severity=Severity.BLOCK,
            message=f"No TMS record for {b.load_id}: we don't know the customer rate.",
        ))
    if b.rate_con is None:
        out.append(LoadException(
            code="RATE_CON_MISSING", severity=Severity.BLOCK,
            message="Rate confirmation is missing: carrier pay can't be checked.",
            follow_up="carrier: send signed rate confirmation",
        ))
    if b.pod is None:
        out.append(LoadException(
            code="POD_MISSING", severity=Severity.BLOCK,
            message="Proof of delivery is missing: the customer will not pay without it.",
            follow_up="carrier/driver: send signed POD",
        ))
    return out


def rule_load_delivered(b: LoadBundle) -> list[LoadException]:
    if b.record and b.record.status.lower() != "delivered":
        return [LoadException(
            code="NOT_DELIVERED", severity=Severity.BLOCK,
            message=f"TMS status is '{b.record.status}', not 'delivered'.",
            evidence={"status": b.record.status},
        )]
    return []


def rule_pod_signed(b: LoadBundle) -> list[LoadException]:
    if b.pod and not b.pod.receiver_signed:
        return [LoadException(
            code="POD_UNSIGNED", severity=Severity.BLOCK,
            message="POD has no receiver signature.",
            follow_up="carrier/driver: send the signed copy of the POD",
        )]
    return []


def rule_pod_osd(b: LoadBundle) -> list[LoadException]:
    """Over / short / damaged: the customer may short-pay or file a claim, so a human decides."""
    pod = b.pod
    if pod is None:
        return []
    short = (
        pod.pieces_expected is not None
        and pod.pieces_delivered is not None
        and pod.pieces_delivered != pod.pieces_expected
    )
    if pod.osd_notes or short:
        return [LoadException(
            code="OSD_NOTED", severity=Severity.BLOCK,
            message=f"POD notes a problem: {pod.osd_notes or 'piece count differs'}. "
                    "Decide: invoice in full, invoice with deduction, or open a claim.",
            evidence={"osd_notes": pod.osd_notes,
                      "pieces_expected": pod.pieces_expected,
                      "pieces_delivered": pod.pieces_delivered},
        )]
    return []


def rule_linehaul_matches(b: LoadBundle) -> list[LoadException]:
    if b.rate_con and b.record and abs(b.rate_con.linehaul - b.record.carrier_linehaul) > CENT:
        return [LoadException(
            code="LINEHAUL_MISMATCH", severity=Severity.BLOCK,
            message=f"Rate con says ${b.rate_con.linehaul:,.2f} but TMS says ${b.record.carrier_linehaul:,.2f}.",
            evidence={"rate_con": b.rate_con.linehaul, "tms": b.record.carrier_linehaul},
        )]
    return []


def rule_delivery_date_matches(b: LoadBundle) -> list[LoadException]:
    if b.pod and b.record and b.record.delivery_date and b.pod.delivery_date != b.record.delivery_date:
        return [LoadException(
            code="DELIVERY_DATE_MISMATCH", severity=Severity.WARN,
            message=f"POD delivery date {b.pod.delivery_date} ≠ TMS {b.record.delivery_date}.",
            evidence={"pod": str(b.pod.delivery_date), "tms": str(b.record.delivery_date)},
        )]
    return []


def rule_lumper(b: LoadBundle) -> list[LoadException]:
    out = []
    seen = set()
    for r in b.lumper:
        key = (r.amount, r.date)
        if key in seen:
            out.append(LoadException(
                code="LUMPER_DUPLICATE", severity=Severity.BLOCK,
                message=f"Two lumper receipts for ${r.amount:,.2f} on {r.date}: likely a duplicate.",
                evidence={"amount": r.amount, "date": str(r.date)},
            ))
        seen.add(key)
        if b.rate_con and not b.rate_con.lumper_reimbursable:
            out.append(LoadException(
                code="LUMPER_NOT_AGREED", severity=Severity.BLOCK,
                message=f"Lumper ${r.amount:,.2f} submitted, but the rate con does not reimburse lumpers.",
                evidence={"amount": r.amount},
            ))
        elif b.rate_con and b.rate_con.lumper_max is not None and r.amount > b.rate_con.lumper_max + CENT:
            out.append(LoadException(
                code="LUMPER_OVER_CAP", severity=Severity.BLOCK,
                message=f"Lumper ${r.amount:,.2f} is above the rate con cap of ${b.rate_con.lumper_max:,.2f}.",
                evidence={"amount": r.amount, "cap": b.rate_con.lumper_max},
            ))
        if b.pod and r.date != b.pod.delivery_date:
            out.append(LoadException(
                code="LUMPER_DATE_MISMATCH", severity=Severity.WARN,
                message=f"Lumper receipt dated {r.date}, delivery was {b.pod.delivery_date}.",
                evidence={"receipt": str(r.date), "delivery": str(b.pod.delivery_date)},
            ))
    return out


def rule_detention(b: LoadBundle) -> list[LoadException]:
    if not b.detention:
        return []
    claimed = round(sum(d.amount for d in b.detention), 2)
    hours = wait_hours(b)
    if hours is None:
        return [LoadException(
            code="DETENTION_NO_EVIDENCE", severity=Severity.BLOCK,
            message=f"Detention ${claimed:,.2f} claimed, but the POD has no in/out times to prove it.",
            evidence={"claimed": claimed},
            follow_up="carrier: send POD with in/out times signed by the receiver",
        )]
    allowed = carrier_detention_allowed(b)
    if allowed is not None and claimed > allowed + CENT:
        rc = b.rate_con
        return [LoadException(
            code="DETENTION_OVERCLAIMED", severity=Severity.BLOCK,
            message=f"Detention claimed ${claimed:,.2f}, rate con allows ${allowed:,.2f} "
                    f"({hours:g} h at receiver − {rc.detention_free_hours:g} h free = "
                    f"{billable_hours(hours, rc.detention_free_hours):g} h × ${rc.detention_rate_per_hour:,.2f}/h).",
            evidence={"claimed": claimed, "allowed": allowed, "hours_at_receiver": hours,
                      "free_hours": rc.detention_free_hours, "rate": rc.detention_rate_per_hour},
            follow_up="carrier: confirm detention amount or send proof of extra time",
        )]
    return []


RULES: list[Callable[[LoadBundle], list[LoadException]]] = [
    rule_required_documents,
    rule_load_delivered,
    rule_pod_signed,
    rule_pod_osd,
    rule_linehaul_matches,
    rule_delivery_date_matches,
    rule_lumper,
    rule_detention,
]


# ---------- money: what we pay and what we bill ----------


def build_carrier_pay(b: LoadBundle) -> list[InvoiceLine]:
    rc = b.rate_con
    if rc is None:
        return []
    lines = [InvoiceLine(description="Linehaul (rate con)", amount=rc.linehaul)]
    if rc.lumper_reimbursable:
        for r in b.lumper:
            amount = min(r.amount, rc.lumper_max) if rc.lumper_max is not None else r.amount
            lines.append(InvoiceLine(description=f"Lumper reimbursement ({r.date})", amount=amount))
    if b.detention:
        claimed = round(sum(d.amount for d in b.detention), 2)
        allowed = carrier_detention_allowed(b)
        pay = claimed if allowed is None else min(claimed, allowed)  # never pay more than allowed
        lines.append(InvoiceLine(description="Detention (capped at rate con terms)", amount=pay))
    return lines


def build_customer_invoice(b: LoadBundle) -> list[InvoiceLine]:
    """Accessorial RECOVERY happens here: detention is billed from the POD's times,
    even if the carrier never claimed it, because the customer's terms allow it."""
    rec = b.record
    if rec is None:
        return []
    lines = [InvoiceLine(description="Linehaul", amount=rec.customer_linehaul)]
    if rec.customer_pays_lumper:
        for r in b.lumper:
            lines.append(InvoiceLine(description=f"Lumper (at cost, {r.date})", amount=r.amount))
    hours = wait_hours(b)
    if hours is not None and rec.customer_detention_rate_per_hour > 0:
        bill_h = billable_hours(hours, rec.customer_detention_free_hours)
        if bill_h > 0:
            lines.append(InvoiceLine(
                description=f"Detention ({bill_h:g} h × ${rec.customer_detention_rate_per_hour:,.2f}/h)",
                amount=round(bill_h * rec.customer_detention_rate_per_hour, 2),
            ))
    return lines


def reconcile(bundle: LoadBundle) -> LoadResult:
    exceptions = [e for rule in RULES for e in rule(bundle)]
    blocked = any(e.severity == Severity.BLOCK for e in exceptions)
    return LoadResult(
        load_id=bundle.load_id,
        status="exceptions" if blocked else "ready_to_bill",
        exceptions=exceptions,
        customer_invoice=build_customer_invoice(bundle),
        carrier_pay=build_carrier_pay(bundle),
    )
