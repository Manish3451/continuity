"""Settings from the project's .env file (one folder above backend/). Keys never go in code."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


@lru_cache
def settings() -> dict[str, str]:
    """Values from .env, overridden by real environment variables (handy for CI and tests)."""
    values: dict[str, str] = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
    for key in list(values):
        if key in os.environ:
            values[key] = os.environ[key]
    return values


def get(key: str, default: str = "") -> str:
    return settings().get(key) or os.environ.get(key) or default
