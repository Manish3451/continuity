"""Document inbox: carriers email PODs and receipts, we pull out the attachments and ingest them.

    raw email (.eml bytes) ──parse_email()──▶ Email(meta, files, skipped)
                                                │
       keep: PDF, JPG/PNG, CSV                  │   skip: tiny inline images (signature logos),
       convert: TIFF (fax) ──▶ one PDF          │         HEIC (no reader installed), everything else
                                                ▼
    seen(store, message_id)? ── yes ──▶ "duplicate", nothing ingested
          │ no
          ▼
    service.ingest(store, files, actor="email:<from address>") ──▶ BatchSummary
          └─ remember(store, message_id)    (table inbox_messages in the same SQLite file)

The HTTP part (secret check, the two endpoints) is in app/api/inbox_routes.py.
"""

from __future__ import annotations

import hashlib
import io
import sqlite3
from dataclasses import dataclass, field
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr
from pathlib import PurePath

from app.store import Store

SMALL_INLINE_BYTES = 10_000  # inline images under ~10 KB are logos and icons, not documents

# extension -> what it is. Only types our parsers read (app/extraction/parsers.py), plus TIFF,
# which we turn into a PDF because fax-to-email services send scanned PODs as multi-page TIFFs.
KEEP = {".pdf": "pdf", ".jpg": "image", ".jpeg": "image", ".png": "image", ".csv": "csv",
        ".tif": "tiff", ".tiff": "tiff"}
MIME_EXT = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png", "text/csv": ".csv",
            "image/tiff": ".tif", "image/heic": ".heic"}


@dataclass
class Email:
    """What we took out of one email."""

    sender: str  # just the address, lower case: "dispatch@carrier.com"
    subject: str = ""
    date: str = ""
    message_id: str = ""
    files: dict[str, bytes] = field(default_factory=dict)  # filename -> bytes, ready for ingest()
    skipped: list[dict[str, str]] = field(default_factory=list)  # [{"filename", "reason"}]

    def meta(self) -> dict:
        return {"from": self.sender, "subject": self.subject, "date": self.date, "message_id": self.message_id,
                "attachments": list(self.files), "skipped": self.skipped}


# ---------- picking attachments ----------


def attachment_name(part_name: str | None, content_type: str, n: int) -> str:
    """The attachment's own name, or attachment-<n>.<ext> when the sender gave none."""
    if part_name:
        return PurePath(part_name.replace("\\", "/")).name or f"attachment-{n}"  # never a path
    return f"attachment-{n}{MIME_EXT.get(content_type, '')}"


def unique_name(name: str, taken: dict[str, bytes]) -> str:
    """Two attachments called scan.pdf become scan.pdf and scan-2.pdf."""
    if name not in taken:
        return name
    stem, suffix = PurePath(name).stem, PurePath(name).suffix
    i = 2
    while f"{stem}-{i}{suffix}" in taken:
        i += 1
    return f"{stem}-{i}{suffix}"


def tiff_to_pdf(data: bytes) -> bytes:
    """Every page of a (fax) TIFF into one PDF, so the normal PDF + OCR path reads it."""
    from PIL import Image, ImageSequence

    with Image.open(io.BytesIO(data)) as img:
        pages = [p.convert("RGB") for p in ImageSequence.Iterator(img)]
    out = io.BytesIO()
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:])
    return out.getvalue()


def pick(name: str, content_type: str, data: bytes, inline: bool) -> tuple[str, bytes] | str:
    """Keep one attachment: returns (filename, bytes) to keep, or the reason it was skipped."""
    ext = PurePath(name).suffix.lower() or MIME_EXT.get(content_type, "")
    kind = KEEP.get(ext)
    if ext == ".heic" or content_type == "image/heic":
        return "HEIC photos are not supported yet: ask for JPG or PDF"
    if kind is None:
        return f"not a PDF, image or CSV ({content_type})"
    if kind in ("image", "tiff") and inline and len(data) < SMALL_INLINE_BYTES:
        return "small inline image (signature logo)"
    if not PurePath(name).suffix:
        name += ext
    if kind == "tiff":
        try:
            return PurePath(name).stem + ".pdf", tiff_to_pdf(data)
        except Exception:  # a broken TIFF must not stop the other attachments
            return "TIFF could not be opened"
    return name, data


def parse_email(raw: bytes) -> Email:
    """Read a raw RFC 822 email (.eml) and keep the attachments we can read."""
    msg: EmailMessage = BytesParser(policy=policy.default).parsebytes(raw)  # type: ignore[assignment]
    out = Email(sender=parseaddr(str(msg.get("From", "")))[1].lower(), subject=str(msg.get("Subject", "")),
                date=str(msg.get("Date", "")), message_id=str(msg.get("Message-ID", "")).strip())
    n = 0
    for part in msg.walk():
        if part.is_multipart() or (part.get_content_maintype() == "text" and not part.get_filename()):
            continue  # containers, and the email's own text/HTML body
        n += 1
        content_type = part.get_content_type()
        name = attachment_name(part.get_filename(), content_type, n)
        data = part.get_payload(decode=True) or b""
        # Inline = shown inside the HTML body: marked "inline", has no disposition, or has a Content-ID
        # the HTML points at (<img src="cid:...">). Many mail apps mark signature logos all three ways.
        inline = part.get_content_disposition() != "attachment" or bool(part.get("Content-ID"))
        kept = pick(name, content_type, data, inline)
        if isinstance(kept, str):
            out.skipped.append({"filename": name, "reason": kept})
        else:
            out.files[unique_name(kept[0], out.files)] = kept[1]
    if not out.message_id:  # no Message-ID header: the same bytes twice still count as one email
        out.message_id = "sha256:" + hashlib.sha256(raw).hexdigest()
    return out


def files_fingerprint(files: dict[str, bytes]) -> str:
    """A stand-in id for webhook posts that carry no Message-ID: same files, same id."""
    h = hashlib.sha256()
    for name in sorted(files):
        h.update(name.encode() + b"\0" + hashlib.sha256(files[name]).digest())
    return "sha256:" + h.hexdigest()


# ---------- which emails we already ingested (same SQLite file as the store) ----------


def _db(store: Store) -> sqlite3.Connection:
    db = sqlite3.connect(store.path)
    db.execute("CREATE TABLE IF NOT EXISTS inbox_messages (message_id TEXT PRIMARY KEY, sender TEXT, at TEXT)")
    return db


def seen(store: Store, message_id: str) -> bool:
    with _db(store) as db:
        return db.execute("SELECT 1 FROM inbox_messages WHERE message_id = ?", (message_id,)).fetchone() is not None


def remember(store: Store, message_id: str, sender: str) -> None:
    with _db(store) as db:
        db.execute("INSERT OR IGNORE INTO inbox_messages VALUES (?, ?, datetime('now'))", (message_id, sender))
