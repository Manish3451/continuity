"""The document inbox: synthetic emails built with Python's email package, no network.

    EmailMessage + demo PDFs ──as_bytes()──▶ POST /api/inbox/email (X-Inbox-Secret)
                                              └─ attachments ingested, actor "email:<from>"
    JSON {from, attachments: [base64]} ─────▶ POST /api/inbox/webhook
"""

import base64
import io
import random
from email.message import EmailMessage

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api import inbox_routes, service
from app.demo import demo_files
from app.integrations import inbox
from app.main import app
from app.store import Store, set_store

SECRET = "test-inbox-secret"
H = {"X-Inbox-Secret": SECRET}


@pytest.fixture
def client(tmp_path, monkeypatch):
    set_store(Store(tmp_path / "test.db"))
    service.LIVE.clear()
    monkeypatch.setattr(inbox_routes, "_cfg", lambda key: SECRET if key == "INBOX_SECRET" else "")
    with TestClient(app) as c:
        yield c


def png(size: tuple[int, int], noisy: bool = False) -> bytes:
    """A PNG. noisy=True makes it big (random-ish pixels do not compress)."""
    img = Image.new("RGB", size, "white")
    if noisy:
        rng = random.Random(1)
        img = Image.frombytes("RGB", size, rng.randbytes(size[0] * size[1] * 3))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def make_email(files: dict[str, bytes], message_id: str = "<pod-1@carrier.example>", logo: bool = False) -> bytes:
    msg = EmailMessage()
    msg["From"] = "Dana Dispatch <Dispatch@Carrier.Example>"
    msg["To"] = "docs@broker.example"
    msg["Subject"] = "POD for LD-1042"
    msg["Date"] = "Thu, 24 Dec 2026 09:00:00 +0000"
    if message_id:
        msg["Message-ID"] = message_id
    msg.set_content("Hi, POD attached. Thanks, Dana")
    if logo:  # an HTML body with a tiny inline logo, like most email signatures
        msg.add_alternative('<p>POD attached.</p><img src="cid:logo">', subtype="html")
        msg.get_payload()[1].add_related(png((40, 20)), maintype="image", subtype="png", cid="<logo>",
                                         filename="logo.png")
    for name, data in files.items():
        maintype, subtype = ("application", "pdf") if name.endswith(".pdf") else ("text", "csv")
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return msg.as_bytes()


def ld1042() -> dict[str, bytes]:
    return {k: v for k, v in demo_files().items() if k.startswith("LD-1042")}


# ---------- parsing ----------


def test_parse_email_keeps_attachments_and_metadata():
    mail = inbox.parse_email(make_email(ld1042()))
    assert set(mail.files) == set(ld1042())
    assert mail.files["LD-1042_pod.pdf"] == ld1042()["LD-1042_pod.pdf"]
    assert mail.sender == "dispatch@carrier.example"
    assert mail.subject == "POD for LD-1042" and mail.message_id == "<pod-1@carrier.example>"
    assert "2026" in mail.date


def test_small_inline_logo_is_skipped_but_big_image_attachment_kept():
    raw = make_email({"LD-1042_pod.pdf": ld1042()["LD-1042_pod.pdf"]}, logo=True)
    mail = inbox.parse_email(raw)
    assert set(mail.files) == {"LD-1042_pod.pdf"}
    assert mail.skipped == [{"filename": "logo.png", "reason": "small inline image (signature logo)"}]
    big = png((300, 300), noisy=True)
    assert len(big) > inbox.SMALL_INLINE_BYTES
    assert inbox.pick("photo.png", "image/png", big, inline=True) == ("photo.png", big)
    small = png((40, 20))
    assert inbox.pick("scan.png", "image/png", small, inline=False) == ("scan.png", small)  # a real attachment


def test_other_types_are_skipped_and_tiff_becomes_pdf():
    assert "not a PDF" in inbox.pick("notes.zip", "application/zip", b"PK..", inline=False)
    assert "HEIC" in inbox.pick("IMG_1.heic", "image/heic", b"x" * 20000, inline=False)
    tif = io.BytesIO()
    Image.new("RGB", (200, 100), "white").save(tif, "TIFF")
    name, data = inbox.pick("fax.tif", "image/tiff", tif.getvalue(), inline=False)
    assert name == "fax.pdf" and data.startswith(b"%PDF")


def test_same_filename_twice_gets_a_suffix():
    msg = EmailMessage()
    msg["From"] = "a@b.example"
    msg.set_content("two scans")
    for _ in range(2):
        msg.add_attachment(b"%PDF-1.4 fake", maintype="application", subtype="pdf", filename="../../scan.pdf")
    mail = inbox.parse_email(msg.as_bytes())
    assert set(mail.files) == {"scan.pdf", "scan-2.pdf"}  # and never a path


# ---------- POST /api/inbox/email ----------


def test_email_upload_ingests_with_email_actor(client):
    out = client.post("/api/inbox/email", headers=H,
                      files={"file": ("pod.eml", make_email(ld1042()), "message/rfc822")}).json()
    assert out["duplicate"] is False
    assert [x["load_id"] for x in out["loads"]] == ["LD-1042"]
    assert out["email"]["from"] == "dispatch@carrier.example"
    assert set(out["email"]["attachments"]) == set(ld1042())
    audit = client.get("/api/loads/LD-1042").json()["audit"]
    assert any(a["actor"] == "email:dispatch@carrier.example" and a["action"] == "documents_uploaded" for a in audit)


def test_raw_rfc822_body_works_too(client):
    r = client.post("/api/inbox/email", content=make_email(ld1042()),
                    headers={**H, "Content-Type": "message/rfc822"})
    assert r.status_code == 200 and r.json()["loads"][0]["load_id"] == "LD-1042"


def test_same_message_id_is_ingested_once(client):
    raw = make_email(ld1042())
    first = client.post("/api/inbox/email", content=raw, headers={**H, "Content-Type": "message/rfc822"}).json()
    again = client.post("/api/inbox/email", content=raw, headers={**H, "Content-Type": "message/rfc822"}).json()
    assert first["duplicate"] is False and again["duplicate"] is True and again["loads"] == []
    audit = client.get("/api/loads/LD-1042").json()["audit"]
    assert sum(a["action"] == "documents_uploaded" for a in audit) == 1


def test_no_message_id_dedupes_on_content(client):
    raw = make_email(ld1042(), message_id="")
    h = {**H, "Content-Type": "message/rfc822"}
    assert client.post("/api/inbox/email", content=raw, headers=h).json()["duplicate"] is False
    assert client.post("/api/inbox/email", content=raw, headers=h).json()["duplicate"] is True


@pytest.mark.parametrize("headers", [{}, {"X-Inbox-Secret": "wrong"}])
def test_missing_or_wrong_secret_is_401(client, headers):
    r = client.post("/api/inbox/email", content=make_email(ld1042()),
                    headers={**headers, "Content-Type": "message/rfc822"})
    assert r.status_code == 401
    assert client.get("/api/loads").json() == []  # nothing ingested


def test_unset_secret_is_503(client, monkeypatch):
    monkeypatch.setattr(inbox_routes, "_cfg", lambda key: "")
    for path, kw in [("/api/inbox/email", {"content": b"x", "headers": {**H, "Content-Type": "message/rfc822"}}),
                     ("/api/inbox/webhook", {"json": {"from": "a@b.c"}, "headers": H})]:
        r = client.post(path, **kw)
        assert r.status_code == 503 and r.json()["detail"] == "inbox not configured"


def test_wrong_content_type_is_415(client):
    r = client.post("/api/inbox/email", json={"x": 1}, headers=H)
    assert r.status_code == 415


# ---------- POST /api/inbox/webhook ----------


def webhook_body(files: dict[str, bytes], **extra) -> dict:
    return {"from": "Dana <dispatch@carrier.example>", "subject": "POD", **extra,
            "attachments": [{"filename": k, "content_base64": base64.b64encode(v).decode()} for k, v in files.items()]}


def test_webhook_json_ingests(client):
    out = client.post("/api/inbox/webhook", headers=H, json=webhook_body(ld1042(), message_id="<w-1@x>")).json()
    assert out["duplicate"] is False and out["loads"][0]["load_id"] == "LD-1042"
    assert out["email"]["from"] == "dispatch@carrier.example"
    again = client.post("/api/inbox/webhook", headers=H, json=webhook_body(ld1042(), message_id="<w-1@x>")).json()
    assert again["duplicate"] is True


def test_webhook_inline_logo_skipped_and_bad_base64_400(client):
    body = webhook_body(ld1042())
    body["attachments"].append({"filename": "logo.png", "content_base64": base64.b64encode(png((40, 20))).decode(),
                                "content_type": "image/png", "content_id": "logo"})
    out = client.post("/api/inbox/webhook", headers=H, json=body).json()
    assert out["email"]["skipped"][0]["filename"] == "logo.png"
    bad = {"from": "a@b.c", "attachments": [{"filename": "x.pdf", "content_base64": "not base64!!"}]}
    assert client.post("/api/inbox/webhook", headers=H, json=bad).status_code == 400


def test_webhook_needs_secret(client):
    assert client.post("/api/inbox/webhook", json=webhook_body(ld1042())).status_code == 401
