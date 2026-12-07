#!/usr/bin/env python3
"""Nightly harvest (free, no LLM). Adds new records to the queue on the data branch.

Sources
  pfd  UK coroners' Prevention of Future Deaths reports, mental-health themed
       (PFD Toolkit dataset: github.com/Sam-Osian/PFD-toolkit), newest first -> pitfalls
  lit  Europe PMC (includes PubMed) quality-improvement / service-evaluation papers
       in mental health, newest first -> pearls and practice points

  python3 scripts/pipeline/harvest.py --pipe pipe/ [--pfd 60] [--lit 120]
  python3 scripts/pipeline/harvest.py --pipe pipe/ --pfd-csv local.csv --lit 0   # offline test

Each queue record: pipe/queue/<source>/<id>.json with the exact text later quotes are
checked against. pipe/state/harvested-<source>.txt lists every id ever queued.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from common import deidentify, pfd_names, write_json

PFD_URL = "https://github.com/Sam-Osian/PFD-toolkit/releases/download/dataset-latest/all_reports.csv"
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
UA = {"User-Agent": "international-psych-compendium/0.1 (github.com/Themoojuice/international_psych)"}

LIT_QUERY = (
    '(TITLE_ABS:"quality improvement" OR TITLE_ABS:"service evaluation" OR '
    'TITLE_ABS:"service improvement" OR TITLE_ABS:"clinical audit" OR TITLE_ABS:"model of care" OR '
    'TITLE_ABS:"service model" OR TITLE_ABS:"pilot programme" OR TITLE_ABS:"pilot program") '
    'AND (TITLE_ABS:"mental health" OR TITLE_ABS:psychiatr* OR TITLE_ABS:psychosis OR '
    'TITLE_ABS:"self-harm" OR TITLE_ABS:schizophrenia OR TITLE_ABS:depression OR TITLE_ABS:clozapine) '
    'AND HAS_ABSTRACT:y AND SRC:MED AND PUB_YEAR:[2015 TO 2026]'
)


def get(url: str, timeout=120) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("unreachable")


def load_seen(pipe: Path, source: str) -> set[str]:
    p = pipe / "state" / f"harvested-{source}.txt"
    return set(p.read_text().split()) if p.exists() else set()


def add_seen(pipe: Path, source: str, ids: list[str]) -> None:
    p = pipe / "state" / f"harvested-{source}.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as f:
        for i in ids:
            f.write(i + "\n")


# --------------------------------------------------------------------------- PFD

MH_FLAGS = ("theme_mental_health_services", "theme_physical_health_in_mental_health")


def harvest_pfd(pipe: Path, cap: int, csv_path: str | None) -> list[str]:
    if cap <= 0:
        return []
    if csv_path:
        raw = Path(csv_path).read_bytes()
    else:
        raw = get(PFD_URL, timeout=300)
    csv.field_size_limit(10**9)
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines(keepends=True)))
    seen = load_seen(pipe, "pfd")
    pool = []
    for r in rows:
        rid = (r.get("id") or "").strip()
        if not re.fullmatch(r"\d{4}-\d{4}", rid) or rid in seen or rid < "2016":
            continue
        if not any(r.get(k) == "True" for k in MH_FLAGS):
            continue
        if len((r.get("concerns") or "").strip()) < 200:
            continue
        pool.append(r)
    pool.sort(key=lambda r: r["id"], reverse=True)
    new = []
    for r in pool[:cap]:
        names = pfd_names(r.get("investigation", ""))
        themes = sorted(k[6:] for k, v in r.items() if k.startswith("theme_") and v == "True"
                        and not k.startswith("theme_sent_to"))
        rec = {
            "id": f"pfd-{r['id']}",
            "source": "pfd",
            "url": r["url"],
            "title": f"Prevention of Future Deaths report {r['id']} ({(r.get('area') or '').strip()})",
            "year": r["id"][:4],
            "country": "GB",
            "sent_to": (r.get("receiver") or "").strip(),
            "source_themes": themes,
            "names": names,  # used by stage.py to scrub; never shown
            "text": "CIRCUMSTANCES:\n" + (r.get("circumstances") or "").strip()
                    + "\n\nCORONER'S CONCERNS:\n" + (r.get("concerns") or "").strip(),
            "preview": deidentify((r.get("concerns") or "").strip()[:700], names),
            "harvested": dt.date.today().isoformat(),
        }
        write_json(pipe / "queue" / "pfd" / f"{r['id']}.json", rec)
        new.append(rec["id"])
    add_seen(pipe, "pfd", [x[4:] for x in new])
    print(f"pfd: {len(pool)} unseen mental-health reports, queued {len(new)}")
    return new


# --------------------------------------------------------------------------- Europe PMC

def strip_tags(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def harvest_lit(pipe: Path, cap: int, max_pages: int = 40) -> list[str]:
    if cap <= 0:
        return []
    seen = load_seen(pipe, "lit")
    cursor, new, scanned, total = "*", [], 0, None
    use_sort = True
    for _ in range(max_pages):
        params = {"query": LIT_QUERY, "format": "json", "resultType": "core",
                  "pageSize": "100", "cursorMark": cursor}
        if use_sort:
            params["sort"] = "P_PDATE_D desc"
        try:
            data = json.loads(get(EPMC + "?" + urllib.parse.urlencode(params)))
        except Exception as e:
            if use_sort:
                print(f"lit: sorted query failed ({e}); retrying unsorted")
                use_sort = False
                continue
            raise
        total = data.get("hitCount", total)
        results = data.get("resultList", {}).get("result", [])
        for w in results:
            scanned += 1
            pmid = w.get("pmid") or w.get("id")
            if not pmid or pmid in seen:
                continue
            abstract = strip_tags(w.get("abstractText", ""))
            if len(abstract) < 400:
                continue
            title = strip_tags(w.get("title", ""))
            journal = (w.get("journalInfo", {}).get("journal", {}) or {}).get("title") or w.get("journalTitle", "")
            affs = []
            for a in (w.get("authorList", {}) or {}).get("author", [])[:3]:
                for aff in (a.get("authorAffiliationDetailsList", {}) or {}).get("authorAffiliation", []):
                    if aff.get("affiliation"):
                        affs.append(aff["affiliation"])
            rec = {
                "id": f"lit-{pmid}",
                "source": "lit",
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                "doi": w.get("doi"),
                "title": title,
                "journal": journal,
                "year": str(w.get("pubYear", "")),
                "affiliations": affs[:3],
                "text": f"TITLE: {title}\n\nABSTRACT: {abstract}",
                "preview": abstract[:700],
                "harvested": dt.date.today().isoformat(),
            }
            write_json(pipe / "queue" / "lit" / f"{pmid}.json", rec)
            new.append(pmid)
            seen.add(pmid)
            if len(new) >= cap:
                break
        nxt = data.get("nextCursorMark")
        if len(new) >= cap or not results or not nxt or nxt == cursor:
            break
        cursor = nxt
        time.sleep(0.5)
    add_seen(pipe, "lit", new)
    print(f"lit: {total} hits, scanned {scanned}, queued {len(new)}")
    return [f"lit-{x}" for x in new]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipe", required=True)
    ap.add_argument("--pfd", type=int, default=60)
    ap.add_argument("--lit", type=int, default=120)
    ap.add_argument("--pfd-csv")
    a = ap.parse_args()
    pipe = Path(a.pipe)
    errors = []
    for name, fn in (("pfd", lambda: harvest_pfd(pipe, a.pfd, a.pfd_csv)), ("lit", lambda: harvest_lit(pipe, a.lit))):
        try:
            fn()
        except Exception as e:  # one source failing shouldn't sink the other
            errors.append(f"{name}: {type(e).__name__}: {e}")
            print(f"::warning::{errors[-1]}")
    queued = sum(1 for _ in (pipe / "queue").rglob("*.json")) if (pipe / "queue").exists() else 0
    print(f"queue now holds {queued} records")
    return 1 if len(errors) == 2 else 0


if __name__ == "__main__":
    raise SystemExit(main())
