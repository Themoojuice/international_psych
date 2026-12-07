#!/usr/bin/env python3
"""Pitfalls miner, pilot: UK coroners' Prevention of Future Deaths (PFD) reports.

Pipeline (one run):
  harvest  -> download the PFD Toolkit dataset, keep mental-health reports not
              seen before, newest first, capped; write each to data/raw/pfd/
  screen   -> cheap model decides keep/drop with a one-line reason
  extract  -> stronger model writes a generalised pitfall; every failure point
              must carry a verbatim quote from the report
  check    -> each quote must appear in the source text; failures are dropped,
              never repaired; candidates with no surviving quote are dropped
  stage    -> survivors go to content/candidates/ with verification: candidate,
              quotes de-identified; run log + summary to data/pipeline/runs/

Nothing here touches content/items/ or main. The workflow opens a PR.

  python3 scripts/pipeline/run_pfd.py --dry-run          # harvest + selection only, no API calls
  python3 scripts/pipeline/run_pfd.py --mock-llm         # full path with a fake model (tests plumbing)
  ANTHROPIC_API_KEY=... python3 scripts/pipeline/run_pfd.py --max-screen 150 --max-extract 40 --max-usd 5

Data: PFD Toolkit dataset (github.com/Sam-Osian/PFD-toolkit), itself scraped from
judiciary.uk; reports are public under the Open Government Licence (recalled, to confirm).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from vocab import THEMES  # noqa: E402

DATA_URL = "https://github.com/Sam-Osian/PFD-toolkit/releases/download/dataset-latest/all_reports.csv"
RAW_DIR = ROOT / "data" / "raw" / "pfd"
RUNS_DIR = ROOT / "data" / "pipeline" / "runs"
SEEN_DIR = ROOT / "data" / "pipeline" / "seen"
CAND_DIR = ROOT / "content" / "candidates"

SCREEN_MODEL = os.environ.get("SCREEN_MODEL", "claude-haiku-5-5")
EXTRACT_MODEL = os.environ.get("EXTRACT_MODEL", "claude-opus-5-5")
# USD per million tokens (input, output). Update if pricing changes.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}

MH_FLAGS = ("theme_mental_health_services", "theme_physical_health_in_mental_health")
MIN_QUOTE_CHARS = 30

# --------------------------------------------------------------------------- harvest


def load_dataset(cache: Path) -> list[dict]:
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        print(f"downloading {DATA_URL}", flush=True)
        with urllib.request.urlopen(DATA_URL, timeout=120) as r:
            cache.write_bytes(r.read())
    csv.field_size_limit(10**9)
    with cache.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def seen_ids() -> set[str]:
    """IDs already processed: this checkout plus every pipeline/* branch on origin,
    so unmerged nightly PRs are not re-processed."""
    ids: set[str] = set()
    for p in SEEN_DIR.glob("pfd-*.txt"):
        ids.update(x.strip() for x in p.read_text().splitlines() if x.strip())
    try:
        refs = subprocess.run(
            ["git", "for-each-ref", "--format=%(refname)", "refs/remotes/origin/pipeline/"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout.split()
        for ref in refs:
            ls = subprocess.run(["git", "ls-tree", "--name-only", ref, "data/pipeline/seen/"],
                                cwd=ROOT, capture_output=True, text=True).stdout.split()
            for path in ls:
                if Path(path).name.startswith("pfd-"):
                    txt = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT,
                                         capture_output=True, text=True).stdout
                    ids.update(x.strip() for x in txt.splitlines() if x.strip())
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    return ids


def select(rows: list[dict], seen: set[str], cap: int, since: str) -> list[dict]:
    out = []
    for r in rows:
        rid = (r.get("id") or "").strip()
        if not re.fullmatch(r"\d{4}-\d{4}", rid) or rid in seen:
            continue
        if not any(r.get(k) == "True" for k in MH_FLAGS):
            continue
        if rid[:4] < since[:4]:
            continue
        if len((r.get("concerns") or "").strip()) < 200:
            continue
        out.append(r)
    out.sort(key=lambda r: r["id"], reverse=True)  # id is YYYY-NNNN: newest first
    return out[:cap]


def source_text(r: dict) -> str:
    return (
        f"REPORT {r['id']} | area: {r.get('area','')} | sent to: {r.get('receiver','')}\n\n"
        f"CIRCUMSTANCES OF THE DEATH:\n{(r.get('circumstances') or '').strip()}\n\n"
        f"CORONER'S CONCERNS:\n{(r.get('concerns') or '').strip()}\n"
    )


# --------------------------------------------------------------------------- LLM

THEME_KEYS = sorted(THEMES)

SCREEN_SYSTEM = """You screen UK coroners' Prevention of Future Deaths reports for an Australian psychiatry compendium of clinical pitfalls.

KEEP a report only if the coroner's concerns contain a lesson that a psychiatrist or mental health service in Australia could act on: a failure in assessment, risk formulation, observation, medication, physical health care of mental health patients, discharge or transitions, family involvement, communication between teams, restrictive practice, or similar clinical or service process.

DROP if the concerns are purely about physical health care unrelated to mental illness, purely local estates or administrative issues with no transferable lesson, purely about police, prisons or roads with no mental health service component, or too vague to yield a specific lesson.

Answer with keep (true/false) and one short reason."""

SCREEN_SCHEMA = {
    "type": "object",
    "properties": {"keep": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["keep", "reason"],
    "additionalProperties": False,
}

EXTRACT_SYSTEM = f"""You turn a UK coroner's Prevention of Future Deaths report into one de-identified clinical pitfall for an Australian psychiatry compendium read by psychiatrists in Queensland.

Rules:
- Title: the pitfall as an action, e.g. "Discharging after a single low-risk screen without collateral from family". Under 15 words.
- Lesson: 2 to 4 sentences, generalised so it teaches beyond this case. Never include names, ages, dates, places smaller than a region, or anything that could identify the deceased, family or staff.
- failure_points: 1 to 4 specific failures. Each must have a "quote" copied EXACTLY, character for character, from the report text (one or two contiguous sentences, at least 40 characters). Do not paraphrase, join separate passages, fix typos, or add ellipses. A failure point with an inexact quote will be discarded automatically.
- setting: the service type and country, e.g. "Community mental health team, England".
- themes: 1 to 3 from the allowed list.
- qld_transferability: 1 to 3 sentences on whether this risk applies in Queensland public mental health services (Mental Health Act 2016, community teams, ED pathways). Say plainly if it is mainly a UK-specific structure. Mark this as judgement.
- scores, each 1 to 5: actionable (could a QLD service change practice tomorrow), evidence (how well the report establishes the failure caused or contributed), surprising (relative to standard RANZCP-trained practice), transferable (fit to QLD).
If the report has no transferable clinical lesson, set usable to false and fill the rest minimally.

Allowed themes: {", ".join(THEME_KEYS)}"""

EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "usable": {"type": "boolean"},
        "title": {"type": "string"},
        "lesson": {"type": "string"},
        "setting": {"type": "string"},
        "themes": {"type": "array", "items": {"type": "string", "enum": THEME_KEYS}},
        "failure_points": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"point": {"type": "string"}, "quote": {"type": "string"}},
                "required": ["point", "quote"],
                "additionalProperties": False,
            },
        },
        "qld_transferability": {"type": "string"},
        "scores": {
            "type": "object",
            "properties": {k: {"type": "integer", "enum": [1, 2, 3, 4, 5]}
                           for k in ("actionable", "evidence", "surprising", "transferable")},
            "required": ["actionable", "evidence", "surprising", "transferable"],
            "additionalProperties": False,
        },
    },
    "required": ["usable", "title", "lesson", "setting", "themes", "failure_points",
                 "qld_transferability", "scores"],
    "additionalProperties": False,
}


class Meter:
    def __init__(self, max_usd: float):
        self.max_usd = max_usd
        self.usage: dict[str, list[int]] = {}

    def add(self, model: str, usage) -> None:
        u = self.usage.setdefault(model, [0, 0, 0])
        u[0] += (getattr(usage, "input_tokens", 0) or 0) + (getattr(usage, "cache_read_input_tokens", 0) or 0) \
            + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
        u[1] += getattr(usage, "output_tokens", 0) or 0
        u[2] += 1

    def usd(self) -> float:
        total = 0.0
        for m, (i, o, _) in self.usage.items():
            pi, po = PRICES.get(m, (5.0, 25.0))  # unknown model: assume Opus-ish
            total += i / 1e6 * pi + o / 1e6 * po
        return total

    def over(self) -> bool:
        return self.usd() >= self.max_usd


class LLM:
    def __init__(self, meter: Meter):
        import anthropic  # imported here so --dry-run needs no SDK
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(max_retries=4)
        self.meter = meter
        self.fallbacks_ok = True

    @staticmethod
    def _json(resp) -> dict | None:
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None

    def screen(self, src: str) -> tuple[dict | None, str]:
        resp = self.client.messages.create(
            model=SCREEN_MODEL,
            max_tokens=4000,
            system=SCREEN_SYSTEM,
            messages=[{"role": "user", "content": src}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCREEN_SCHEMA}},
        )
        self.meter.add(SCREEN_MODEL, resp.usage)
        return self._json(resp), resp.stop_reason

    def extract(self, src: str) -> tuple[dict | None, str]:
        kwargs = dict(
            model=EXTRACT_MODEL,
            max_tokens=16000,
            system=EXTRACT_SYSTEM,
            messages=[{"role": "user", "content": src}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": EXTRACT_SCHEMA}},
        )
        resp = None
        if self.fallbacks_ok:
            try:
                resp = self.client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
            except (self.anthropic.BadRequestError, TypeError) as e:
                print(f"  fallbacks unavailable ({type(e).__name__}); continuing without", flush=True)
                self.fallbacks_ok = False
        if resp is None:
            resp = self.client.messages.create(**kwargs)
        self.meter.add(resp.model or EXTRACT_MODEL, resp.usage)
        return self._json(resp), resp.stop_reason


class MockLLM:
    """Deterministic stand-in: keeps every other report and quotes real sentences,
    plus one deliberately fake quote, so the span check is exercised."""

    def __init__(self, meter: Meter):
        self.meter = meter
        self.n = 0

    def screen(self, src):
        self.n += 1
        return {"keep": self.n % 2 == 1, "reason": "mock"}, "end_turn"

    def extract(self, src):
        concerns = src.split("CORONER'S CONCERNS:", 1)[1]
        sents = [s.strip() for s in re.split(r"(?<=[.])\s+", concerns) if len(s.strip()) > 50][:2]
        fps = [{"point": "mock point", "quote": s} for s in sents]
        fps.append({"point": "fabricated", "quote": "This sentence does not appear anywhere in the report text."})
        return {
            "usable": True, "title": "Mock pitfall title", "lesson": "Mock lesson.",
            "setting": "Mental health service, England", "themes": ["service"],
            "failure_points": fps, "qld_transferability": "Mock (judgement).",
            "scores": {"actionable": 3, "evidence": 3, "surprising": 2, "transferable": 3},
        }, "end_turn"


# --------------------------------------------------------------------------- check + de-identify

_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                         "–": "-", "—": "-", " ": " "})


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.translate(_QUOTES)).strip().lower()


def quote_ok(quote: str, src: str) -> bool:
    q = norm(quote)
    return len(q) >= MIN_QUOTE_CHARS and q in norm(src)


MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"


def identifiers(r: dict) -> list[str]:
    """Name tokens for the deceased, from 'investigation into the death of X'."""
    m = re.search(r"death of ([A-Z][\w'\-]+(?: [A-Z][\w'\-]+){0,4})", r.get("investigation") or "")
    names = []
    if m:
        names = [t for t in m.group(1).split() if len(t) > 2 and t not in {"Baby", "The"}]
    return names


def deidentify(text: str, names: list[str]) -> str:
    for n in names:
        text = re.sub(rf"\b{re.escape(n)}\b", "[name]", text)
    text = re.sub(r"\b(Mr|Mrs|Ms|Miss|Mx|Dr|Master)\.? [A-Z][\w'\-]+", "[name]", text)
    text = re.sub(rf"\b\d{{1,2}}(st|nd|rd|th)? ({MONTHS}) \d{{4}}\b", "[date]", text)
    text = re.sub(rf"\b({MONTHS}) \d{{4}}\b", "[date]", text)
    text = re.sub(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", "[date]", text)
    text = re.sub(r"\baged? \d{1,3}\b", "aged [n]", text)
    return text


def leaks(text: str, names: list[str]) -> bool:
    return any(re.search(rf"\b{re.escape(n)}\b", text) for n in names)


# --------------------------------------------------------------------------- stage


def yaml_str(s: str) -> str:
    return json.dumps(s.replace("\n", " ").strip(), ensure_ascii=False)


def write_candidate(r: dict, ex: dict, fps: list[dict], today: str) -> Path:
    cid = f"PFD-{r['id']}"
    sc = ex["scores"]
    themes = [t for t in ex.get("themes", []) if t in THEMES][:3] or ["service"]
    lines = [
        "---",
        f"id: {cid}",
        "type: pitfall",
        f"title: {yaml_str(ex['title'])}",
        "countries: [GB]",
        f"themes: [{', '.join(themes)}]",
        "evidence: evaluation",
        "provenance: pipeline-pfd",
        "verification: candidate",
        f"sources: [{r['url']}]",
        f"setting: {yaml_str(ex['setting'])}",
        f"scores: actionable={sc['actionable']} evidence={sc['evidence']} "
        f"surprising={sc['surprising']} transferable={sc['transferable']}",
        f"source_report: {r['id']}",
        f"added: {today}",
        "---",
        "",
        ex["lesson"].strip(),
        "",
        "**Failure points (quoted from the coroner's report, de-identified):**",
        "",
    ]
    for fp in fps:
        lines.append(f"- {fp['point'].strip()}")
        lines.append(f"  > {fp['quote'].strip()}")
    lines += [
        "",
        f"**Transferability to QLD (judgement):** {ex['qld_transferability'].strip()}",
        "",
        "<!-- Auto-extracted by scripts/pipeline/run_pfd.py. Review before moving to content/items/. -->",
        "",
    ]
    CAND_DIR.mkdir(parents=True, exist_ok=True)
    p = CAND_DIR / f"{cid}.md"
    p.write_text("\n".join(lines), encoding="utf-8")
    return p


# --------------------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-screen", type=int, default=150)
    ap.add_argument("--max-extract", type=int, default=40)
    ap.add_argument("--max-usd", type=float, default=5.0)
    ap.add_argument("--since", default="2018", help="earliest report year")
    ap.add_argument("--dataset", default=str(Path.home() / ".cache" / "pfd" / "all_reports.csv"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--mock-llm", action="store_true")
    ap.add_argument("--run-id", default=dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M"))
    a = ap.parse_args()

    today = dt.date.today().isoformat()
    rows = load_dataset(Path(a.dataset))
    seen = seen_ids()
    batch = select(rows, seen, a.max_screen, a.since)
    pool = len(select(rows, seen, 10**9, a.since))
    print(f"dataset {len(rows)} reports; unseen mental-health pool {pool}; this run {len(batch)}", flush=True)
    if a.dry_run:
        for r in batch[:10]:
            print(" ", r["id"], (r.get("area") or "")[:30], "|", (r.get("concerns") or "")[:90].replace("\n", " "))
        return 0
    if not batch:
        print("nothing new")
        return 0

    meter = Meter(a.max_usd)
    llm = MockLLM(meter) if a.mock_llm else LLM(meter)
    run_dir = RUNS_DIR / f"pfd-{a.run_id}"
    run_dir.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    log = (run_dir / "log.jsonl").open("w", encoding="utf-8")
    stats = dict(screened=0, kept=0, extracted=0, unusable=0, refused=0, errors=0,
                 staged=0, quotes_total=0, quotes_failed=0, leak_dropped=0, no_quote_dropped=0)
    processed: list[str] = []
    stop_reason = "completed"
    candidates: list[str] = []

    for r in batch:
        if meter.over():
            stop_reason = f"cost cap ${a.max_usd:.2f} reached"
            break
        if stats["extracted"] + stats["unusable"] + stats["refused"] >= a.max_extract:
            stop_reason = f"extract cap {a.max_extract} reached"
            break
        rid = r["id"]
        src = source_text(r)
        (RAW_DIR / f"{rid}.json").write_text(json.dumps(
            {k: r.get(k) for k in ("url", "id", "date", "area", "receiver", "circumstances", "concerns")},
            ensure_ascii=False, indent=1), encoding="utf-8")
        entry = {"id": rid, "url": r["url"]}
        try:
            sc, why = llm.screen(src)
            stats["screened"] += 1
            processed.append(rid)
            if why == "refusal" or sc is None:
                entry.update(stage="screen", outcome="refusal" if why == "refusal" else "bad-json")
                stats["refused" if why == "refusal" else "errors"] += 1
                continue
            entry.update(keep=sc["keep"], screen_reason=sc["reason"])
            if not sc["keep"]:
                entry["outcome"] = "dropped-at-screen"
                continue
            stats["kept"] += 1
            ex, why = llm.extract(src)
            if why == "refusal" or ex is None:
                entry["outcome"] = "refusal" if why == "refusal" else f"bad-json ({why})"
                stats["refused" if why == "refusal" else "errors"] += 1
                continue
            if not ex.get("usable"):
                entry["outcome"] = "unusable"
                stats["unusable"] += 1
                continue
            stats["extracted"] += 1
            names = identifiers(r)
            fps = []
            for fp in ex.get("failure_points", []):
                stats["quotes_total"] += 1
                if quote_ok(fp["quote"], src):
                    fps.append({"point": deidentify(fp["point"], names),
                                "quote": deidentify(fp["quote"], names)})
                else:
                    stats["quotes_failed"] += 1
                    entry.setdefault("failed_quotes", []).append(fp["quote"][:200])
            if not fps:
                entry["outcome"] = "dropped-no-verified-quote"
                stats["no_quote_dropped"] += 1
                continue
            prose = " ".join([ex["title"], ex["lesson"], ex["setting"], ex["qld_transferability"]]
                             + [f["point"] for f in fps])
            if leaks(prose, names):
                entry["outcome"] = "dropped-identifier-leak"
                stats["leak_dropped"] += 1
                continue
            p = write_candidate(r, ex, fps, today)
            stats["staged"] += 1
            candidates.append(p.stem)
            entry.update(outcome="staged", candidate=p.name, title=ex["title"], scores=ex["scores"])
        except Exception as e:  # keep the run going; log and move on
            stats["errors"] += 1
            entry.update(outcome="error", error=f"{type(e).__name__}: {e}"[:300])
            print(f"  {rid}: {entry['error']}", flush=True)
            if type(e).__name__ in {"AuthenticationError", "PermissionDeniedError"}:
                stop_reason = "API key rejected"
                break
        finally:
            if "outcome" in entry or "keep" in entry:
                log.write(json.dumps(entry, ensure_ascii=False) + "\n")
                print(f"  {rid}: {entry.get('outcome')}", flush=True)
    log.close()

    SEEN_DIR.mkdir(parents=True, exist_ok=True)
    (SEEN_DIR / f"pfd-{a.run_id}.txt").write_text("\n".join(processed) + "\n")

    usd = meter.usd()
    per100 = usd / max(stats["screened"], 1) * 100
    usage_lines = "\n".join(f"| {m} | {c} | {i:,} | {o:,} |" for m, (i, o, c) in meter.usage.items())
    keep_rate = stats["kept"] / max(stats["screened"], 1)
    summary = f"""## PFD pitfalls run {a.run_id}

Source: UK coroners' Prevention of Future Deaths reports (PFD Toolkit dataset), mental-health themed, newest first.
Stopped: {stop_reason}. Unseen pool before this run: {pool}.

| Step | Count |
|---|---|
| Screened | {stats['screened']} |
| Kept at screen | {stats['kept']} ({keep_rate:.0%}) |
| Extracted as usable | {stats['extracted']} |
| Judged unusable at extraction | {stats['unusable']} |
| Quotes checked / failed span check | {stats['quotes_total']} / {stats['quotes_failed']} |
| Dropped: no verified quote | {stats['no_quote_dropped']} |
| Dropped: identifier leak | {stats['leak_dropped']} |
| Refusals / errors | {stats['refused']} / {stats['errors']} |
| **Staged candidates** | **{stats['staged']}** |

| Model | Calls | Input tokens | Output tokens |
|---|---|---|---|
{usage_lines or '| (none) | 0 | 0 | 0 |'}

Estimated cost: **${usd:.2f}** (about ${per100:.2f} per 100 reports screened, at list prices in the script).

Precision is not measured automatically: review the candidates and note how many you would keep. Full decision log: `data/pipeline/runs/pfd-{a.run_id}/log.jsonl`.

### Candidates
""" + ("\n".join(f"- `content/candidates/{c}.md`" for c in candidates) or "- none") + "\n"
    (run_dir / "summary.md").write_text(summary, encoding="utf-8")
    print(summary)
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a") as f:
            f.write(f"staged={stats['staged']}\nscreened={stats['screened']}\nsummary={run_dir / 'summary.md'}\n")
    if stats["screened"] == 0 and stats["errors"]:
        print("::error::every API call failed; see log above", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
