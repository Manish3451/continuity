"""Parser router that learns (the Toolwise idea): which parser actually works, per kind of file?

    parse_file tries a chain:  pdf → [pypdf, rapidocr, vlm, llmwhisperer, azure_layout]
        every attempt is recorded:
            (file_type, doc_type, parser) → tries, successes, mean confidence, seconds, cost
        saved to backend/data/router_stats.json

    order("pdf", chain)  → the same parsers, best first, with one rule:
        FREE parsers stay in front (they cost nothing to try) unless they keep failing:
        at least 5 tries and under 20% success → they move behind the paid ones.

doc_type is "any" at parse time (scope runs after parsing); callers that know the document
type can record it too. Reordering is off by default (ROUTER_REORDER=1 turns it on).
Inside the test suite nothing is written to disk.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from app import config

STATS_NAME = "router_stats.json"  # inside config.data_dir(), backend/data by default
PAID = {"vlm", "llmwhisperer", "azure_layout", "llamaparse"}
MIN_TRIES = 5  # don't judge a parser on fewer tries than this
FAILING = 0.2  # success rate under this = "keeps failing"
UNKNOWN = 0.5  # success rate we assume for a parser never tried


@dataclass
class Stat:
    tries: int = 0
    successes: int = 0
    confidence_sum: float = 0.0
    seconds_sum: float = 0.0
    cost_usd: float = 0.0

    @property
    def success_rate(self) -> float:
        return self.successes / self.tries if self.tries else UNKNOWN

    @property
    def mean_confidence(self) -> float:
        return self.confidence_sum / self.tries if self.tries else 0.0

    @property
    def mean_seconds(self) -> float:
        return self.seconds_sum / self.tries if self.tries else 0.0


def parser_name(parser) -> str:
    return getattr(parser, "router_name", None) or parser.__name__.replace("parse_", "").replace("pdf_", "")


class Router:
    def __init__(self, path: Path | None = None):
        self.path = path
        self.stats: dict[str, Stat] = {}
        if path and path.exists():
            try:
                self.stats = {k: Stat(**v) for k, v in json.loads(path.read_text()).items()}
            except (ValueError, TypeError):
                self.stats = {}  # a broken stats file is not worth crashing over

    @staticmethod
    def key(file_type: str, doc_type: str, parser: str) -> str:
        return f"{file_type}|{doc_type}|{parser}"

    def stat(self, file_type: str, parser: str, doc_type: str = "any") -> Stat:
        return self.stats.get(self.key(file_type, doc_type, parser), Stat())

    def record(self, file_type: str, parser: str, success: bool, confidence: float = 0.0,
               seconds: float = 0.0, cost_usd: float = 0.0, doc_type: str = "any") -> None:
        s = self.stats.setdefault(self.key(file_type, doc_type, parser), Stat())
        s.tries += 1
        s.successes += int(success)
        s.confidence_sum += confidence
        s.seconds_sum += seconds
        s.cost_usd += cost_usd
        self.save()

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({k: asdict(v) for k, v in self.stats.items()}, indent=1))

    def failing(self, file_type: str, name: str, doc_type: str) -> bool:
        s = self.stat(file_type, name, doc_type)
        return s.tries >= MIN_TRIES and s.success_rate < FAILING

    def order(self, file_type: str, chain: list, doc_type: str = "any") -> list:
        """Free parsers that work first, then paid ones, then free ones that keep failing.

        Inside each group: best success rate first; ties keep the original order (sorted is stable).
        """
        def group(p) -> int:
            name = parser_name(p)
            if name in PAID:
                return 1
            return 2 if self.failing(file_type, name, doc_type) else 0

        return sorted(chain, key=lambda p: (group(p), -self.stat(file_type, parser_name(p), doc_type).success_rate))

    def table(self) -> list[dict]:
        """Rows for a report or an API: one per (file type, doc type, parser)."""
        rows = []
        for k, s in sorted(self.stats.items()):
            file_type, doc_type, parser = k.split("|")
            rows.append({"file_type": file_type, "doc_type": doc_type, "parser": parser, "tries": s.tries,
                         "success_rate": round(s.success_rate, 3), "mean_confidence": round(s.mean_confidence, 3),
                         "mean_seconds": round(s.mean_seconds, 3), "cost_usd": round(s.cost_usd, 6)})
        return rows


_router: Router | None = None


def router() -> Router:
    """One router per process. In tests it lives in memory only."""
    global _router
    if _router is None:
        _router = Router(None if "PYTEST_CURRENT_TEST" in os.environ else config.data_dir() / STATS_NAME)
    return _router


def reorder_enabled() -> bool:
    return config.get("ROUTER_REORDER", "0") == "1"
