"""Follow-up tasks and resolution, without HTTP and without any call agent.

    LD-1042 answer key ──▶ LoadState ──▶ tasks ──confirmation──▶ apply_confirmation ──▶ check the load
"""

from datetime import datetime

import pytest

from app.followup.models import ALWAYS_ALLOWED, Confirmation, ConfirmationType, TaskStatus
from app.followup.resolve import apply_confirmation, load_status, open_exceptions, refresh, resolve_manually
from app.followup.tasks import tasks_for
from app.models import POD, LumperReceipt
from app.rules import reconcile
from app.samples import ld1042
from app.store import DocRecord, LoadState

C = ConfirmationType


def doc(name: str, *records) -> DocRecord:
    return DocRecord(filename=name, doc_type="test", records=[
        {"kind": type(r).__name__, "data": r.model_dump(mode="json")} for r in records])


def state_from(bundle) -> LoadState:
    state = LoadState(load_id=bundle.load_id)
    state.documents = [doc("rc.pdf", bundle.rate_con), doc("loads.csv", bundle.record)]
    if bundle.pod:
        state.documents.append(doc("pod.pdf", bundle.pod))
    state.documents += [doc(f"lumper{i}.pdf", r) for i, r in enumerate(bundle.lumper)]
    state.documents += [doc(f"det{i}.pdf", r) for i, r in enumerate(bundle.detention)]
    refresh(state)
    return state


def confirm(type_, quote="yes that's fine", **value) -> Confirmation:
    return Confirmation(type=type_, value=value, quote=quote, turn_index=1, call_id="call_test", by="Chris Malone")


def codes(state) -> list[str]:
    return sorted(e.code for e in open_exceptions(state))


# ---------- tasks ----------


def test_tasks_from_ld1042():
    b = ld1042()
    tasks = {t.exception_code: t for t in tasks_for(reconcile(b), b)}
    assert set(tasks) == {"OSD_NOTED", "DETENTION_OVERCLAIMED"}
    det = tasks["DETENTION_OVERCLAIMED"]
    assert det.id == "LD-1042:DETENTION_OVERCLAIMED"
    assert det.contact.name == "Chris Malone" and det.contact.phone == "(555) 010-4477"
    assert det.contact.company == "Prairie Line Carriers LLC"
    assert det.facts["claimed"] == 350 and det.facts["allowed"] == 300 and det.facts["load_id"] == "LD-1042"
    assert "$300.00" in det.ask and "$350.00" in det.ask
    assert C.DETENTION_ACCEPTED in det.allowed and all(a in det.allowed for a in ALWAYS_ALLOWED)
    assert C.DAMAGE_DETAILS in tasks["OSD_NOTED"].allowed


def test_refresh_never_duplicates_tasks():
    state = state_from(ld1042())
    refresh(state)
    refresh(state)
    assert len(state.tasks) == 2


# ---------- confirmations ----------


def test_detention_accepted_resolves_and_sets_carrier_pay():
    state = state_from(ld1042())
    task = state.task("LD-1042:DETENTION_OVERCLAIMED")
    events = apply_confirmation(state, task, confirm(C.DETENTION_ACCEPTED, "$300 is fine", amount=300))
    assert task.status == TaskStatus.RESOLVED
    assert codes(state) == ["OSD_NOTED"]
    assert "DETENTION_OVERCLAIMED" not in [e.code for e in state.result.exceptions]  # the rule stops firing
    detention = [x for x in state.result.carrier_pay if x.description.startswith("Detention")]
    assert detention[0].amount == 300
    assert state.resolutions["DETENTION_OVERCLAIMED"].how == "confirmation"
    assert any(e.action == "confirmation" and e.detail["quote"] == "$300 is fine" for e in events)


def test_detention_accepted_above_allowed_goes_to_a_human():
    state = state_from(ld1042())
    task = state.task("LD-1042:DETENTION_OVERCLAIMED")
    apply_confirmation(state, task, confirm(C.DETENTION_ACCEPTED, amount=325))
    assert task.status == TaskStatus.NEEDS_HUMAN
    assert "DETENTION_OVERCLAIMED" in codes(state)
    assert "detention" not in state.overrides


@pytest.mark.parametrize("type_", [C.POD_WILL_SEND, C.POD_SENT])
def test_pod_promises_wait_for_the_document(type_):
    b = ld1042()
    b.pod = None
    state = state_from(b)
    task = state.task("LD-1042:POD_MISSING")
    apply_confirmation(state, task, confirm(type_, by="tomorrow"))
    assert task.status == TaskStatus.WAITING_DOCUMENT
    assert "POD_MISSING" in codes(state)
    if type_ == C.POD_WILL_SEND:
        assert task.due is not None and task.due > datetime.now()


@pytest.mark.parametrize("type_", [C.DAMAGE_DETAILS, C.ESCALATE])
def test_damage_and_escalate_need_a_human(type_):
    state = state_from(ld1042())
    task = state.task("LD-1042:OSD_NOTED")
    apply_confirmation(state, task, confirm(type_, pieces=2, accepted=True))
    assert task.status == TaskStatus.NEEDS_HUMAN
    assert "OSD_NOTED" in codes(state)


def test_disputed_detention_needs_a_human():
    state = state_from(ld1042())
    task = state.task("LD-1042:DETENTION_OVERCLAIMED")
    apply_confirmation(state, task, confirm(C.DETENTION_DISPUTED, claimed_hours=7, will_send_proof=True))
    assert task.status == TaskStatus.NEEDS_HUMAN


def test_pod_unavailable_needs_a_human():
    b = ld1042()
    b.pod = None
    state = state_from(b)
    task = state.task("LD-1042:POD_MISSING")
    apply_confirmation(state, task, confirm(C.POD_UNAVAILABLE, reason="driver lost it"))
    assert task.status == TaskStatus.NEEDS_HUMAN


@pytest.mark.parametrize("type_", [C.NO_ANSWER, C.CALLBACK])
def test_no_answer_and_callback_retry(type_):
    state = state_from(ld1042())
    task = state.task("LD-1042:OSD_NOTED")
    apply_confirmation(state, task, confirm(type_, when="tomorrow"))
    assert task.status == TaskStatus.RETRY and task.attempts == 1


def test_wrong_contact_updates_the_contact():
    state = state_from(ld1042())
    task = state.task("LD-1042:OSD_NOTED")
    apply_confirmation(state, task, confirm(C.WRONG_CONTACT, correct_name="Sam Ito", correct_phone="(555) 010-9999"))
    assert task.status == TaskStatus.RETRY
    assert task.contact.name == "Sam Ito" and task.contact.phone == "(555) 010-9999"


def test_confirmation_type_not_allowed_is_rejected():
    state = state_from(ld1042())
    task = state.task("LD-1042:OSD_NOTED")
    events = apply_confirmation(state, task, confirm(C.DETENTION_ACCEPTED, amount=1))
    assert events[0].action == "confirmation_rejected"
    assert task.status == TaskStatus.OPEN and not task.confirmations


def test_lumper_amount_corrected_under_cap_resolves():
    b = ld1042()
    b.pod.osd_notes = None
    b.detention[0].amount = 300
    b.lumper = [LumperReceipt(load_id="LD-1042", amount=300, date=b.pod.delivery_date)]
    state = state_from(b)
    task = state.task("LD-1042:LUMPER_OVER_CAP")
    apply_confirmation(state, task, confirm(C.AMOUNT_CORRECTED, "it was 240", amount=240))
    assert task.status == TaskStatus.RESOLVED
    assert load_status(state) == "ready_to_bill"


# ---------- documents and people ----------


def test_pod_arrival_resolves_pod_missing():
    b = ld1042()
    pod = b.pod
    b.pod = None
    state = state_from(b)
    assert "POD_MISSING" in codes(state)
    state.documents.append(doc("pod.pdf", pod))
    refresh(state)
    assert "POD_MISSING" not in codes(state)
    assert state.resolutions["POD_MISSING"].how == "documents"
    assert state.task("LD-1042:POD_MISSING").status == TaskStatus.RESOLVED


def test_manual_resolve_stays_until_the_evidence_changes():
    state = state_from(ld1042())
    resolve_manually(state, "OSD_NOTED", "maria", "Customer accepted the damage, invoice in full")
    assert "OSD_NOTED" not in codes(state)
    assert any(e.actor == "user:maria" for e in state.audit)
    assert state.task("LD-1042:OSD_NOTED").status == TaskStatus.RESOLVED
    refresh(state)
    assert "OSD_NOTED" not in codes(state)  # same evidence: still resolved
    new_pod = POD(**{**ld1042().pod.model_dump(), "osd_notes": "5 cartons damaged"})
    state.documents = [d for d in state.documents if d.filename != "pod.pdf"] + [doc("pod.pdf", new_pod)]
    refresh(state)
    assert "OSD_NOTED" in codes(state)  # new facts: reopened
    assert state.task("LD-1042:OSD_NOTED").status == TaskStatus.OPEN


def test_manual_resolve_unknown_code():
    state = state_from(ld1042())
    with pytest.raises(KeyError):
        resolve_manually(state, "NOPE", "maria", "x")


def test_both_resolved_means_ready_to_bill():
    state = state_from(ld1042())
    apply_confirmation(state, state.task("LD-1042:DETENTION_OVERCLAIMED"),
                       confirm(C.DETENTION_ACCEPTED, amount=300))
    resolve_manually(state, "OSD_NOTED", "maria", "ok")
    assert load_status(state) == "ready_to_bill"
