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


def slug_names(url: str) -> list[str]:
    """Names from a PFD report URL (…/amy-example-prevention-of-future-deaths-report/).

    Some reports have the name redacted or missing in the text fields but not in the URL.
    """
    m = re.search(r"/([a-z\-]+?)-?(?:\d+-)?prevention-of-future-deaths", url or "")
    return [t.title() for t in m.group(1).split("-") if len(t) > 2] if m else []


GIVEN_NAMES = {w for w in (Path(__file__).parent / "given_names.txt").read_text(encoding="utf-8").splitlines()
               if w and not w.startswith("#")}
# Ordinary words that also start somebody's name ("The" / Theodore): never treated as a short form.
_ORDINARY = set("""
add aid aim all amber and anti any apple are arm arms art bail ban bank bar barn bath bear beat bed
bell better big bin bit black book booth boy bra bridge brother burn bus but call came can candid
car card care cars case cater chat chest class cliff clot com come concept constant cope cord core
cost court cross cry culver day days dead deny desire die died dip dome don done drew drive dry dust
eat end etc ever fair fall far fed felt find fit for frank frankly free full gain gas gender glad
good grace great green gun had hard harm has hatch heat her hip his hit home how hub hung ill jam
just keen kin kind kit kits land lane late law lay lead leave led leg less let lies line lip lit
living lock locks log lot love low made mail major make male man manner map mark market mass may
maybe mcg mean men met mild mile mind miss mode modest mood much must natal net new nil non nor norm
north not novel now one oral pan park part past pay pen per pick pin pipe pop port pre pro provide
ran rash rather ray read red ref renal ring rip rock roll rolling room sad sale same sat scarf sea
see seek seeking seem set sets shame share sharp she shield short sign single sit six small sole
some son south speak stab stable staff steel step store storm string sum summer sure tab ten than
the there tie tier ties top trace tree try turn van vice vital walk wall warn water way web week
well west wheel white why will with won wood yes yet you young was his this then there their
""".split())
_CAP = re.compile(r"\b(?!Rio\b)[A-Z][a-z]{2,}\b(?!-)(?!['\u2019]s (?:Law|Rule)\b)")
_STREET = "Lane|Road|Street|Close|Avenue|Drive|Crescent|Terrace|Gardens"


def deidentify(text: str, names: list[str]) -> str:
    """Scrub known names, their short forms (Zee for Zeeshan, plural surnames) and any common given name."""
    for n in names:
        text = re.sub(rf"\b{re.escape(n)}s?\b", "[name]", text)
    known = [n.lower() for n in names]

    def cap(m):
        w = m.group(0)
        short = w.lower() not in _ORDINARY and any(n != w.lower() and n.startswith(w.lower()) for n in known)
        return "[name]" if w in GIVEN_NAMES or short else w

    text = _CAP.sub(cap, text)
    text = re.sub(r"\b(Mr|Mrs|Ms|Miss|Mx|Dr|Master)\.? (?:[A-Z][\w'\-]+|\[name\])", "[name]", text)
    text = re.sub(rf"\b\d+[a-z]? (?:[A-Z][a-z]+|\[name\]) ({_STREET})\b", "[address]", text)
    text = re.sub(rf"\b\d{{1,2}}(st|nd|rd|th)? ({MONTHS})(,? \d{{4}})?\b", "[date]", text)
    text = re.sub(rf"\b({MONTHS}) \d{{4}}\b", "[date]", text)
    text = re.sub(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", "[date]", text)
    text = re.sub(r"\baged? \d{1,3}\b", "aged [n]", text)
    return re.sub(r"\[name\](?: \[name\])+", "[name]", text)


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
