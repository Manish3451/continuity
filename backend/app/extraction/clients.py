"""Two small HTTP clients: Jev (TypeSafe AI) and an OpenAI-compatible LLM (OpenRouter).

Plain httpx, no SDKs, so every request body is visible. Both share one CostMeter with a
hard cap (LLM_MAX_COST_USD), so a bug can never run up a bill.

Jev request  : {"model", "state": <document text>, "questions": {name: {"type": "noul"|"choice", ...}}}
Jev response : {"model", "answers": {name: {"type": ..., "noul"|"choice"...}}, "usage": {"input_tokens", ...}}
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app import config

RETRYABLE = {408, 429, 500, 502, 503, 504, 529}
JEV_URL = "https://api.typesafe.ai/v1/systemone"
JEV_MODEL = "jev-1.16.0"  # pinned, as the docs recommend for production
JEV_USD_PER_M_INPUT = 0.042  # list price; output tokens are free. (Launch discount ignored: we over-estimate.)
LLM_URL = "https://openrouter.ai/api/v1/chat/completions"


class ClientError(RuntimeError):
    """The call failed (after retries) or the service isn't configured."""


class BudgetExceeded(ClientError):
    pass


@dataclass
class CostMeter:
    limit_usd: float
    spent_usd: float = 0.0
    calls: int = 0

    def check(self) -> None:
        if self.spent_usd >= self.limit_usd:
            raise BudgetExceeded(f"spent ${self.spent_usd:.4f} of the ${self.limit_usd:.2f} cap")

    def add(self, usd: float) -> None:
        self.calls += 1
        self.spent_usd += usd


_meter: CostMeter | None = None


def meter() -> CostMeter:
    """One meter per process, shared by every client."""
    global _meter
    if _meter is None:
        _meter = CostMeter(limit_usd=float(config.get("LLM_MAX_COST_USD", "2.0")))
    return _meter


def _post(http: httpx.Client, url: str, body: dict, retries: int = 2) -> dict:
    last = "unknown error"
    for attempt in range(retries + 1):
        try:
            r = http.post(url, json=body)
            if r.status_code in RETRYABLE:
                last = f"HTTP {r.status_code}: {r.text[:200]}"
            elif r.status_code >= 400:
                raise ClientError(f"HTTP {r.status_code}: {r.text[:300]}")
            else:
                data = r.json()
                if isinstance(data, dict) and "error" in data:  # some providers send 200 + error
                    last = str(data["error"])[:300]
                else:
                    return data
        except httpx.TransportError as e:
            last = f"{type(e).__name__}: {e}"
        if attempt < retries:
            time.sleep(0.5 * 2**attempt)
    raise ClientError(f"failed after {retries + 1} attempts: {last}")


# ---------- Jev ----------


@dataclass
class JevResult:
    answers: dict[str, dict[str, Any]]
    input_tokens: int
    cost_usd: float
    model: str


class JevClient:
    def __init__(self, api_key: str | None = None, transport: httpx.BaseTransport | None = None):
        self.api_key = api_key if api_key is not None else config.get("TYPESAFE_API_KEY")
        self.http = httpx.Client(
            timeout=30, transport=transport,
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )

    def ask(self, state: str | dict, questions: dict[str, dict]) -> JevResult:
        if not self.api_key:
            raise ClientError("TYPESAFE_API_KEY is not set")
        meter().check()
        data = _post(self.http, JEV_URL, {"model": JEV_MODEL, "state": state, "questions": questions})
        try:
            answers = data["answers"]
            tokens = int(data["usage"]["input_tokens"])
        except (KeyError, TypeError, ValueError) as e:
            raise ClientError(f"unexpected Jev response: {str(data)[:300]}") from e
        cost = tokens * JEV_USD_PER_M_INPUT / 1_000_000
        meter().add(cost)
        return JevResult(answers=answers, input_tokens=tokens, cost_usd=cost, model=data.get("model", JEV_MODEL))


# ---------- LLM (OpenRouter) ----------


@dataclass
class LLMResult:
    content: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    model: str


class LLMClient:
    def __init__(self, api_key: str | None = None, model: str | None = None,
                 transport: httpx.BaseTransport | None = None):
        self.api_key = api_key if api_key is not None else config.get("LLM_API_KEY")
        self.model = model or config.get("LLM_MODEL", "anthropic/claude-haiku-5.5")
        self.http = httpx.Client(
            timeout=60, transport=transport,
            headers={"Authorization": f"Bearer {self.api_key}", "X-Title": "continuity"},
        )

    def chat(self, messages: list[dict], max_tokens: int = 400, json_mode: bool = False) -> LLMResult:
        if not self.api_key:
            raise ClientError("LLM_API_KEY is not set")
        meter().check()
        body: dict[str, Any] = {
            "model": self.model, "messages": messages, "temperature": 0, "max_tokens": max_tokens,
            "usage": {"include": True},  # OpenRouter returns the real cost of the call
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        data = _post(self.http, LLM_URL, body)
        try:
            content = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError) as e:
            raise ClientError(f"unexpected LLM response: {str(data)[:300]}") from e
        usage = data.get("usage") or {}
        cost = float(usage.get("cost") or 0.0)
        meter().add(cost)
        return LLMResult(content=content, input_tokens=usage.get("prompt_tokens", 0),
                         output_tokens=usage.get("completion_tokens", 0), cost_usd=cost,
                         model=data.get("model", self.model))


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def parse_json(text: str) -> dict[str, Any]:
    """Read a JSON object from a model reply, tolerating ```json fences and extra words."""
    m = _FENCE.search(text)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ClientError(f"no JSON object in reply: {text[:200]!r}")
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError as e:
        raise ClientError(f"invalid JSON in reply: {e}") from e
