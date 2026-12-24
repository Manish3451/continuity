"""Scope cascade with FAKE HTTP responses: no network, no cost.

    Jev ok           → classifier "jev"
    Jev down         → LLM answers → classifier "llm"
    both down        → file kept, flagged (never silently dropped)
    score < 0.15     → dropped; 0.15 and above → kept
"""

import json

import httpx
import pytest

from app.extraction.clients import JevClient, LLMClient
from app.extraction.parsed import Line, Page, ParsedDoc
from app.extraction.scope import classify_scope, keyword_scope


def doc(text: str, name: str = "file.pdf") -> ParsedDoc:
    lines = [Line(page=1, number=i, text=t) for i, t in enumerate(text.splitlines(), 1)]
    return ParsedDoc(filename=name, file_type="pdf", parser="test", pages=[Page(number=1, lines=lines)])


POD = doc("BILL OF LADING / PROOF OF DELIVERY\nConsignee: Ridgeway DC\nReceiver signature: J. Alvarez")
MENU = doc("Luigi's Pizza menu\nMargherita $12\nPepperoni $14", "menu.pdf")


def jev_returning(noul: float, choice: str = "pod", seen: list | None = None) -> JevClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(json.loads(request.content))
        return httpx.Response(200, json={
            "model": "jev-1.16.0",
            "answers": {
                "in_scope": {"type": "noul", "noul": noul},
                "doc_type": {"type": "choice", "choice": choice, "confidence": 0.9,
                             "probabilities": {choice: 0.95}},
            },
            "usage": {"input_tokens": 400, "output_tokens": 10},
        })
    return JevClient(api_key="test", transport=httpx.MockTransport(handler))


def failing(status: int = 500):
    return httpx.MockTransport(lambda r: httpx.Response(status, json={"detail": "down"}))


def llm_returning(prob: float, doc_type: str = "pod") -> LLMClient:
    reply = json.dumps({"in_scope_probability": prob, "doc_type": doc_type, "doc_type_confidence": 0.8})
    return LLMClient(api_key="test", model="test", transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": reply}}],
                                            "usage": {"prompt_tokens": 300, "completion_tokens": 20,
                                                      "cost": 0.0003}})))


def test_jev_request_shape():
    seen = []
    classify_scope(POD, jev=jev_returning(0.97, seen=seen), llm=llm_returning(0.9))
    body = seen[0]
    assert body["model"] == "jev-1.16.0"
    assert body["questions"]["in_scope"]["type"] == "noul"
    assert body["questions"]["doc_type"]["type"] == "choice"
    assert "pod" in body["questions"]["doc_type"]["criteria"]  # criteria is a map: option -> description
    assert "PROOF OF DELIVERY" in body["state"]


def test_jev_in_scope():
    r = classify_scope(POD, jev=jev_returning(0.97), llm=llm_returning(0.1))
    assert (r.classifier, r.keep, r.doc_type) == ("jev", True, "pod")
    assert r.cost_usd == pytest.approx(400 * 0.042 / 1e6)


@pytest.mark.parametrize("score,keep", [(0.14, False), (0.15, True), (0.4, True)])
def test_drop_threshold(score, keep):
    assert classify_scope(MENU, jev=jev_returning(score, "other"), llm=llm_returning(0.9)).keep is keep


def test_jev_down_falls_back_to_llm():
    jev = JevClient(api_key="test", transport=failing(500))
    r = classify_scope(POD, jev=jev, llm=llm_returning(0.9))
    assert r.classifier == "llm" and r.keep
    assert any("jev failed" in n for n in r.notes)


def test_jev_without_key_falls_back_to_llm():
    r = classify_scope(POD, jev=JevClient(api_key=""), llm=llm_returning(0.9))
    assert r.classifier == "llm"


def test_both_down_keeps_the_file():
    jev = JevClient(api_key="test", transport=failing(401))
    llm = LLMClient(api_key="test", model="test", transport=failing(500))
    r = classify_scope(POD, jev=jev, llm=llm)
    assert r.classifier == "none" and r.keep


def test_llm_unknown_type_becomes_other():
    jev = JevClient(api_key="")
    assert classify_scope(POD, jev=jev, llm=llm_returning(0.9, "invoice")).doc_type == "other"


def test_keyword_baseline():
    assert keyword_scope(POD).doc_type == "pod" and keyword_scope(POD).keep
    assert not keyword_scope(MENU).keep


# ---------- upload_scope (B2): keywords when sure, else the LLM ----------

LAYOUT_A_RATE_CON = ("RATE CONFIRMATION\nCarrier: X LLC\nLinehaul rate: $2,100.00\n"
                     "Detention: $75.00/hr after 2 hrs free\nLumper: Reimbursed with receipt, max $250.00")
LAYOUT_B_POD = "Delivery Receipt\nShipment ref LD-1\nQty shipped 20 ctns / Qty received 20 ctns\nSigned by receiver: R."


def test_keywords_sure_on_known_wording_no_llm_call():
    from app.extraction.scope import keyword_sure, upload_scope

    d = doc(LAYOUT_A_RATE_CON)
    assert keyword_sure(d)
    r = upload_scope(d, use_llm=True, llm=LLMClient(api_key="test", model="test", transport=failing()))
    assert (r.doc_type, r.classifier) == ("rate_confirmation", "keyword")  # the failing LLM was never needed


def test_unfamiliar_wording_asks_the_llm():
    from app.extraction.scope import keyword_sure, upload_scope

    d = doc(LAYOUT_B_POD)
    assert not keyword_sure(d)
    assert upload_scope(d, use_llm=False).keep is False  # free mode: keywords drop it
    r = upload_scope(d, use_llm=True, llm=llm_returning(0.95, "pod"))
    assert (r.doc_type, r.keep, r.classifier) == ("pod", True, "llm")


def test_llm_down_falls_back_to_keywords():
    from app.extraction.scope import upload_scope

    r = upload_scope(doc(LAYOUT_B_POD), use_llm=True,
                     llm=LLMClient(api_key="test", model="test", transport=failing()))
    assert r.classifier == "keyword" and r.notes


def test_contradictory_llm_answer_is_retried():
    from app.extraction.scope import upload_scope

    answers = iter([{"in_scope_probability": 0.97, "doc_type": "other", "doc_type_confidence": 0.5},
                    {"in_scope_probability": 0.97, "doc_type": "pod", "doc_type_confidence": 0.9}])

    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(next(answers))}}],
                                         "usage": {"prompt_tokens": 10, "completion_tokens": 10}})

    client = LLMClient(api_key="test", model="test", transport=httpx.MockTransport(handler))
    r = upload_scope(doc(LAYOUT_B_POD), use_llm=True, llm=client)
    assert (r.doc_type, r.classifier) == ("pod", "llm")
