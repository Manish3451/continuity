"""Each test starts from the LD-1042 answer key, changes ONE thing, and checks the rules react.

    good load ──change one field──▶ reconcile ──▶ expected exception code?
"""

from datetime import datetime

from app.models import LumperReceipt
from app.rules import reconcile
from app.samples import ld1042


def codes(bundle) -> list[str]:
    return [e.code for e in reconcile(bundle).exceptions]


def clean():
    """LD-1042 with its two planted problems removed: should be ready to bill."""
    b = ld1042()
    b.pod.osd_notes = None
    b.detention[0].amount = 300.00
    return b


def test_ld1042_finds_exactly_the_two_planted_problems():
    result = reconcile(ld1042())
    assert result.status == "exceptions"
    assert sorted(codes(ld1042())) == ["DETENTION_OVERCLAIMED", "OSD_NOTED"]


def test_ld1042_money():
    result = reconcile(ld1042())
    # customer: 2850 linehaul + 180 lumper + 4 h x 85 detention
    assert result.customer_total == 2850 + 180 + 340
    # carrier: 2400 linehaul + 180 lumper + detention capped at 4 h x 75 (not the 350 claimed)
    assert result.carrier_total == 2400 + 180 + 300
    assert result.margin == 490


def test_clean_load_is_ready_to_bill():
    result = reconcile(clean())
    assert result.exceptions == []
    assert result.status == "ready_to_bill"


def test_missing_pod_blocks():
    b = clean()
    b.pod = None
    assert "POD_MISSING" in codes(b)


def test_missing_rate_con_blocks():
    b = clean()
    b.rate_con = None
    assert "RATE_CON_MISSING" in codes(b)


def test_unsigned_pod():
    b = clean()
    b.pod.receiver_signed = False
    assert codes(b) == ["POD_UNSIGNED"]


def test_short_delivery_counts_as_osd():
    b = clean()
    b.pod.pieces_delivered = 22
    assert codes(b) == ["OSD_NOTED"]


def test_not_delivered():
    b = clean()
    b.record.status = "in_transit"
    assert codes(b) == ["NOT_DELIVERED"]


def test_linehaul_mismatch():
    b = clean()
    b.record.carrier_linehaul = 2350.00
    assert codes(b) == ["LINEHAUL_MISMATCH"]


def test_lumper_over_cap():
    b = clean()
    b.lumper[0].amount = 300.00
    assert codes(b) == ["LUMPER_OVER_CAP"]


def test_lumper_not_agreed():
    b = clean()
    b.rate_con.lumper_reimbursable = False
    assert codes(b) == ["LUMPER_NOT_AGREED"]


def test_duplicate_lumper_receipt():
    b = clean()
    b.lumper.append(LumperReceipt(**b.lumper[0].model_dump()))
    assert codes(b) == ["LUMPER_DUPLICATE"]


def test_detention_without_times_has_no_evidence():
    b = clean()
    b.pod.arrived_at = None
    assert codes(b) == ["DETENTION_NO_EVIDENCE"]


def test_unclaimed_detention_is_still_billed_to_customer():
    """Accessorial recovery: carrier claimed nothing, but the POD proves 4 h of detention."""
    b = clean()
    b.detention = []
    result = reconcile(b)
    assert result.exceptions == []
    assert any("Detention" in line.description for line in result.customer_invoice)


def test_no_detention_inside_free_time():
    b = clean()
    b.detention = []
    b.pod.departed_at = datetime(2026, 12, 14, 9, 30)  # 1.5 h, inside 2 free hours
    result = reconcile(b)
    assert not any("Detention" in line.description for line in result.customer_invoice)
