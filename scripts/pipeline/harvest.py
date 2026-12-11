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

MH_TITLE = ('(TITLE:psychiatr* OR TITLE:"mental health" OR TITLE:"mental illness" OR TITLE:psychosis OR '
            'TITLE:psychotic OR TITLE:schizophreni* OR TITLE:"self-harm" OR TITLE:suicid* OR TITLE:depress* OR '
            'TITLE:bipolar OR TITLE:clozapine OR TITLE:"eating disorder" OR TITLE:anorexia OR TITLE:dementia OR '
            'TITLE:delirium OR TITLE:"substance use" OR TITLE:"mental disorder*")')
BASE = 'AND HAS_ABSTRACT:y AND SRC:MED'

# General feed: QI and service evaluations with a mental health term in the TITLE (cuts the
# gynae/ortho QI noise of the first nights), newest first.
LIT_QUERY = (
    '(TITLE_ABS:"quality improvement" OR TITLE_ABS:"service evaluation" OR TITLE_ABS:"service improvement" OR '
    'TITLE_ABS:"clinical audit" OR TITLE_ABS:"model of care" OR TITLE_ABS:"service model" OR '
    'TITLE_ABS:"pilot programme" OR TITLE_ABS:"pilot program" OR TITLE_ABS:"before and after") '
    f'AND {MH_TITLE} {BASE} AND PUB_YEAR:[2015 TO 2026]'
)

MH_ANY = ('(TITLE_ABS:psychiatr* OR TITLE_ABS:"mental health" OR TITLE_ABS:"mental illness" OR TITLE_ABS:psychos* '
          'OR TITLE_ABS:schizophreni* OR TITLE_ABS:suicid* OR TITLE_ABS:depress* OR TITLE_ABS:bipolar)')
OUTCOME = '(TITLE_ABS:evaluat* OR TITLE_ABS:outcome* OR TITLE_ABS:reduc* OR TITLE_ABS:improv* OR TITLE_ABS:effect*)'

# Topic library (plan W2, theme x setting). Rotated nightly, relevance-ranked, any year from
# 2005, so seminal international evaluations surface rather than only this month's papers.
TOPICS = [
    ("crisis alternatives", '(TITLE_ABS:"crisis house" OR TITLE_ABS:"crisis resolution" OR TITLE_ABS:"home treatment team" OR TITLE_ABS:"crisis caf*" OR TITLE_ABS:"safe haven")'),
    ("open dialogue / need-adapted", '(TITLE_ABS:"open dialogue" OR TITLE_ABS:"need-adapted")'),
    ("restrictive practice reduction", '(TITLE_ABS:safewards OR TITLE_ABS:"high and intensive care" OR TITLE_ABS:"seclusion reduction" OR TITLE_ABS:"restraint reduction" OR TITLE_ABS:"six core strategies" OR TITLE_ABS:"no force first")'),
    ("peer workforce", '(TITLE_ABS:"peer support worker*" OR TITLE_ABS:"peer worker*" OR TITLE_ABS:"lived experience workforce") AND ' + MH_TITLE),
    ("clozapine services", '(TITLE:clozapine) AND (TITLE_ABS:clinic OR TITLE_ABS:"point-of-care" OR TITLE_ABS:service OR TITLE_ABS:implementation OR TITLE_ABS:underuse OR TITLE_ABS:uptake)'),
    ("assertive outreach / FACT", '(TITLE_ABS:"assertive community treatment" OR TITLE_ABS:"flexible assertive" OR TITLE_ABS:"FACT team*" OR TITLE_ABS:"intensive case management")'),
    ("early intervention models", '(TITLE_ABS:"early intervention" OR TITLE_ABS:"first episode") AND TITLE:psychos* AND (TITLE_ABS:service OR TITLE_ABS:model OR TITLE_ABS:programme)'),
    ("task sharing (LMIC)", '(TITLE_ABS:"task sharing" OR TITLE_ABS:"task-sharing" OR TITLE_ABS:"task shifting" OR TITLE_ABS:"lay health worker*" OR TITLE_ABS:"lay counsellor*" OR TITLE_ABS:"friendship bench")'),
    ("collaborative / stepped care", '(TITLE_ABS:"collaborative care" OR TITLE_ABS:"stepped care") AND ' + MH_TITLE),
    ("ECT services", '(TITLE:ECT OR TITLE:electroconvulsive) AND (TITLE_ABS:service OR TITLE_ABS:audit OR TITLE_ABS:access OR TITLE_ABS:registry OR TITLE_ABS:"quality register")'),
    ("lithium practice", 'TITLE:lithium AND (TITLE_ABS:monitoring OR TITLE_ABS:audit OR TITLE_ABS:prescribing OR TITLE_ABS:registry)'),
    ("physical health in SMI", '(TITLE_ABS:"physical health" OR TITLE_ABS:cardiometabolic OR TITLE_ABS:"metabolic monitoring") AND (TITLE:schizophreni* OR TITLE:"severe mental illness" OR TITLE:psychos* OR TITLE:antipsychotic*)'),
    ("suicide prevention systems", '(TITLE_ABS:"zero suicide" OR TITLE_ABS:"brief contact intervention*" OR TITLE_ABS:"caring contacts" OR TITLE_ABS:"aftercare" OR TITLE_ABS:"safety planning intervention") AND TITLE:suicid*'),
    ("police / ambulance co-response", '(TITLE_ABS:"co-response" OR TITLE_ABS:"street triage" OR TITLE_ABS:"crisis intervention team*" OR TITLE_ABS:"mental health triage") AND (TITLE_ABS:police OR TITLE_ABS:ambulance OR TITLE_ABS:paramedic*)'),
    ("catatonia and NMS practice", '(TITLE:catatoni* OR TITLE:"neuroleptic malignant") AND (TITLE_ABS:management OR TITLE_ABS:lorazepam OR TITLE_ABS:ECT OR TITLE_ABS:outcome* OR TITLE_ABS:recognition)'),
    ("perinatal services", '(TITLE_ABS:"mother and baby unit*" OR TITLE_ABS:perinatal) AND ' + MH_TITLE + ' AND (TITLE_ABS:service OR TITLE_ABS:model OR TITLE_ABS:outcome*)'),
    ("ED and liaison models", '(TITLE_ABS:"emergency department" OR TITLE_ABS:liaison OR TITLE_ABS:"consultation-liaison") AND ' + MH_TITLE + ' AND (TITLE_ABS:model OR TITLE_ABS:pathway OR TITLE_ABS:"length of stay")'),
    ("community treatment orders and compulsion", '(TITLE_ABS:"community treatment order*" OR TITLE_ABS:"involuntary admission*" OR TITLE_ABS:"compulsory admission*") AND (TITLE_ABS:reduc* OR TITLE_ABS:trend* OR TITLE_ABS:variation OR TITLE_ABS:intervention)'),
    ("digital and telepsychiatry services", '(TITLE_ABS:telepsychiatry OR TITLE_ABS:"telehealth" OR TITLE_ABS:"video consultation*") AND ' + MH_TITLE + ' AND (TITLE_ABS:rural OR TITLE_ABS:remote OR TITLE_ABS:service)'),
    ("Indigenous and culturally adapted services", '(TITLE_ABS:Indigenous OR TITLE_ABS:Aboriginal OR TITLE_ABS:Maori OR TITLE_ABS:"First Nations" OR TITLE_ABS:"culturally adapted") AND ' + MH_TITLE + ' AND (TITLE_ABS:service OR TITLE_ABS:program* OR TITLE_ABS:model)'),
    ("non-English: service evaluations", '(TITLE_ABS:psychiatr* OR TITLE_ABS:"mental health") AND (TITLE_ABS:service OR TITLE_ABS:evaluation OR TITLE_ABS:"quality improvement" OR TITLE_ABS:model) AND NOT LANG:"eng"', "P_PDATE_D desc"),
    ("non-English: clinical practice", '(TITLE_ABS:schizophreni* OR TITLE_ABS:depress* OR TITLE_ABS:bipolar OR TITLE_ABS:clozapine OR TITLE_ABS:lithium) AND (TITLE_ABS:practice OR TITLE_ABS:treatment OR TITLE_ABS:management) AND NOT LANG:"eng"', "P_PDATE_D desc"),
]


DRY_LINES: list[str] = []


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


def harvest_lit(pipe: Path, cap: int, max_pages: int = 40, query: str | None = None, sort: str | None = "P_PDATE_D desc",
                topic: str | None = None, priority: int = 1, seen: set | None = None, dry: bool = False) -> list[str]:
    if cap <= 0:
        return []
    seen = load_seen(pipe, "lit") if seen is None else seen
    cursor, new, scanned, total = "*", [], 0, None
    use_sort = bool(sort)
    for _ in range(max_pages):
        params = {"query": query or LIT_QUERY, "format": "json", "resultType": "core",
                  "pageSize": "100", "cursorMark": cursor}
        if use_sort:
            params["sort"] = sort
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
                "priority": priority,
                "topic": topic,
                "language": w.get("language"),
            }
            if dry:
                line = f"  [{topic or 'general'}] {rec['year']} {(w.get('language') or '')} {journal[:28]} | {title[:110]}"
                print(line)
                DRY_LINES.append(line)
            else:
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
    if not dry:
        add_seen(pipe, "lit", new)
    msg = f"lit[{topic or 'general'}]: {total} hits, scanned {scanned}, queued {len(new)}"
    print(msg)
    DRY_LINES.append(msg)
    return [f"lit-{x}" for x in new]


def harvest_topics(pipe: Path, n_topics: int, per_topic: int, dry: bool = False) -> list[str]:
    """Rotate through TOPICS, a few per night, relevance-ranked, so the library is covered in ~a week."""
    if n_topics <= 0 or per_topic <= 0:
        return []
    cur_p = pipe / "state" / "topic-cursor.txt"
    start = int(cur_p.read_text().strip() or 0) if cur_p.exists() else 0
    seen = load_seen(pipe, "lit")
    out = []
    for k in range(n_topics):
        name, q, *opt = TOPICS[(start + k) % len(TOPICS)]
        order = opt[0] if opt else "CITED desc"  # non-English: newest first (most-cited there is psychometrics)
        query = f"({q}) AND {MH_ANY} AND {OUTCOME} {BASE} AND PUB_YEAR:[2005 TO 2026]"
        try:  # most-cited first: the seminal evaluations of each model, then down the list night by night
            out += harvest_lit(pipe, per_topic, max_pages=5, query=query, sort=order, topic=name,
                               priority=2, seen=seen, dry=dry)
        except Exception as e:
            print(f"::warning::topic {name}: {type(e).__name__}: {e}")
    if not dry:
        cur_p.parent.mkdir(parents=True, exist_ok=True)
        cur_p.write_text(str((start + n_topics) % len(TOPICS)))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipe", required=True)
    ap.add_argument("--pfd", type=int, default=60)
    ap.add_argument("--lit", type=int, default=120)
    ap.add_argument("--topics", type=int, default=6, help="topic queries per night")
    ap.add_argument("--per-topic", type=int, default=8)
    ap.add_argument("--pfd-csv")
    ap.add_argument("--dry-run", action="store_true", help="query and print, write nothing")
    a = ap.parse_args()
    pipe = Path(a.pipe)
    errors = []
    jobs = (("pfd", lambda: harvest_pfd(pipe, 0 if a.dry_run else a.pfd, a.pfd_csv)),
            ("lit", lambda: harvest_lit(pipe, 15 if a.dry_run else a.lit, dry=a.dry_run)),
            ("topics", lambda: harvest_topics(pipe, len(TOPICS) if a.dry_run else a.topics,
                                              4 if a.dry_run else a.per_topic, dry=a.dry_run)))
    for name, fn in jobs:
        try:
            fn()
        except Exception as e:  # one source failing shouldn't sink the other
            errors.append(f"{name}: {type(e).__name__}: {e}")
            print(f"::warning::{errors[-1]}")
    if a.dry_run:  # surface results as annotations (readable via the checks API)
        chunk = []
        for i, line in enumerate(DRY_LINES):
            chunk.append(line.replace("%", "%25"))
            if len(chunk) == 14 or i == len(DRY_LINES) - 1:
                print("::notice::" + "%0A".join(chunk))
                chunk = []
    queued = sum(1 for _ in (pipe / "queue").rglob("*.json")) if (pipe / "queue").exists() else 0
    print(f"queue now holds {queued} records")
    return 1 if len(errors) == len(jobs) else 0


if __name__ == "__main__":
    raise SystemExit(main())
