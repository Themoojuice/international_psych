"""Shared helpers for the acquisition pipeline (stdlib only)."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from vocab import COUNTRIES, THEMES  # noqa: E402,F401

MIN_QUOTE_CHARS = 30
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                         "–": "-", "—": "-", " ": " "})


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").translate(_QUOTES)).strip().lower()


def quote_ok(quote: str, src: str) -> bool:
    q = norm(quote)
    return len(q) >= MIN_QUOTE_CHARS and q in norm(src)


def pfd_names(investigation: str) -> list[str]:
    """Name tokens of the deceased, from 'investigation into the death of X'."""
    m = re.search(r"death of ([A-Z][\w'\-]+(?: [A-Z][\w'\-]+){0,4})", investigation or "")
    if not m:
        return []
    return [t for t in m.group(1).split() if len(t) > 2 and t not in {"Baby", "The", "Master"}]


def deidentify(text: str, names: list[str]) -> str:
    for n in names:
        text = re.sub(rf"\b{re.escape(n)}\b", "[name]", text)
    text = re.sub(r"\b(Mr|Mrs|Ms|Miss|Mx|Dr|Master)\.? [A-Z][\w'\-]+", "[name]", text)
    text = re.sub(rf"\b\d{{1,2}}(st|nd|rd|th)? ({MONTHS}),? \d{{4}}\b", "[date]", text)
    text = re.sub(rf"\b({MONTHS}) \d{{4}}\b", "[date]", text)
    text = re.sub(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", "[date]", text)
    text = re.sub(r"\baged? \d{1,3}\b", "aged [n]", text)
    return text


def leaks(text: str, names: list[str]) -> bool:
    return any(re.search(rf"\b{re.escape(n)}\b", text) for n in names)


def read_json(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
