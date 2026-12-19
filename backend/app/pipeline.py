"""The whole flow for a batch of files:

    files ─▶ parse ─▶ scope ─▶ extract ─▶ group by load id ─▶ reconcile ─▶ results

Load matching is simple for now: documents share a bundle when their load ids match after
removing spaces and dashes ("LD-1042" == "ld 1042"). Documents with no load id are listed
as unassigned, never silently dropped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.extraction.extract import Extraction, extract
from app.extraction.parsers import ParseError, parse_file
from app.extraction.scope import ScopeResult, classify_scope, keyword_scope
from app.models import POD, DetentionReceipt, LoadBundle, LoadRecord, LoadResult, LumperReceipt, RateCon
from app.rules import reconcile


@dataclass
class FileReport:
    filename: str
    scope: ScopeResult | None = None
    extraction: Extraction | None = None
    error: str | None = None


@dataclass
class BatchResult:
    files: list[FileReport] = field(default_factory=list)
    loads: list[LoadResult] = field(default_factory=list)
    unassigned: list[str] = field(default_factory=list)  # in-scope files with no load id
    dropped: list[str] = field(default_factory=list)  # out of scope

    @property
    def cost_usd(self) -> float:
        return sum((f.scope.cost_usd if f.scope else 0) + (f.extraction.cost_usd if f.extraction else 0)
                   for f in self.files)


def load_key(load_id: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", load_id.upper())


def process(files: dict[str, bytes], scope: str = "keyword", mode: str = "rules") -> BatchResult:
    """scope: "keyword" (free) or "model" (Jev → LLM). mode: "rules", "llm" or "rules+llm"."""
    out = BatchResult()
    bundles: dict[str, LoadBundle] = {}

    def bundle(load_id: str) -> LoadBundle:
        return bundles.setdefault(load_key(load_id), LoadBundle(load_id=load_id))

    for name, data in files.items():
        rep = FileReport(filename=name)
        out.files.append(rep)
        try:
            doc = parse_file(name, data)
        except ParseError as e:
            rep.error = str(e)
            continue
        rep.scope = keyword_scope(doc) if scope == "keyword" else classify_scope(doc)
        if not rep.scope.keep:
            out.dropped.append(name)
            continue
        rep.extraction = ex = extract(doc, rep.scope.doc_type, mode=mode)
        if not ex.records:
            out.unassigned.append(name)
            continue
        for rec in ex.records:
            b = bundle(rec.load_id)
            if isinstance(rec, LoadRecord):
                b.record = rec
            elif isinstance(rec, RateCon):
                b.rate_con = rec
            elif isinstance(rec, POD):
                b.pod = rec
            elif isinstance(rec, LumperReceipt):
                b.lumper.append(rec)
            elif isinstance(rec, DetentionReceipt):
                b.detention.append(rec)
    out.loads = [reconcile(b) for b in bundles.values()]
    return out
