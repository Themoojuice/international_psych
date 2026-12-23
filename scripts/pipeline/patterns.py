#!/usr/bin/env python3
"""Failure patterns distilled from UK coroner (PFD) reports. Stdlib only, idempotent.

  patterns.py --codebook                 print the pattern ids and definitions used when reading
  patterns.py --pipe pipe/               rebuild content/patterns/reports.json, check every quote
  patterns.py --pipe pipe/ --import F    also merge a "pattern-id: 23-0371 ..." text file

content/patterns/<id>.md holds the wording. content/patterns/reports.json holds which report
shows which pattern: what is already there, plus the `patterns` list on each PFD decision in
pipe/extractions/*.json. Quotes in the pattern files must appear word for word in the record.
"""
import argparse
import re
import sys
from pathlib import Path

from common import ROOT, deidentify, norm, read_json, slug_names, write_json

DIR = ROOT / "content" / "patterns"
REPORTS = DIR / "reports.json"
QUOTE = re.compile(r"^> (.+)\n> `(\d{4}-\d{4})`$", re.M)


def load_patterns() -> dict[str, dict]:
    out = {}
    for p in DIR.glob("*.md"):
        head, _, body = p.read_text(encoding="utf-8").partition("\n---\n")
        meta = dict(line.split(": ", 1) for line in head.splitlines()[1:])
        out[meta["id"]] = {**meta, "body": body}
    return dict(sorted(out.items(), key=lambda kv: int(kv[1]["order"])))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codebook", action="store_true")
    ap.add_argument("--pipe")
    ap.add_argument("--import", dest="imp")
    a = ap.parse_args()
    pats = load_patterns()
    if a.codebook:
        for k, m in pats.items():
            print(f"{k}: {m['code']}")
        return 0
    if not a.pipe:
        ap.error("--pipe is required unless --codebook is given")

    pipe = Path(a.pipe)
    coded = {k: set(v["patterns"]) for k, v in (read_json(REPORTS, {}) or {}).get("reports", {}).items()}
    errors, read = [], set()
    if a.imp:
        for line in Path(a.imp).read_text().splitlines():
            k, _, ids = line.partition(":")
            for i in ids.split():
                coded.setdefault(f"20{i}", set()).add(k.strip())
    for ef in sorted((pipe / "extractions").glob("*.json")):
        batch = read_json(ef, [])
        for d in batch.get("items", []) if isinstance(batch, dict) else batch:
            if not str(d.get("id", "")).startswith("pfd-"):
                continue
            read.add(d["id"][4:])
            if d.get("patterns"):
                coded.setdefault(d["id"][4:], set()).update(d["patterns"])

    def record(rid):
        return read_json(pipe / "done" / "pfd" / f"{rid}.json") or read_json(pipe / "queue" / "pfd" / f"{rid}.json")

    reports = {}
    for rid, ks in sorted(coded.items(), reverse=True):
        bad = ks - set(pats)
        if bad:
            errors.append(f"{rid}: unknown pattern {sorted(bad)}")
        rec = record(rid)
        if rec is None:
            errors.append(f"{rid}: no source record")
            continue
        if ks & set(pats):
            reports[rid] = {"url": rec["url"], "patterns": [k for k in pats if k in ks]}
    for k, m in pats.items():
        quotes = QUOTE.findall(m["body"])
        if not quotes:
            errors.append(f"{k}: no quotes")
        for q, rid in quotes:
            if norm(q) not in norm((record(rid) or {}).get("text", "")):
                errors.append(f"{k}: quote not in {rid}: {q[:60]}")
            rec = record(rid) or {}
            if deidentify(q, rec.get("names", []) + slug_names(rec.get("url", ""))) != q:
                errors.append(f"{k}: quote from {rid} holds a name, date or address: {q[:60]}")
            if k not in coded.get(rid, ()):
                errors.append(f"{k}: quotes {rid}, which is not coded to it")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    years = sorted(r[:4] for r in read)
    write_json(REPORTS, {"read": len(read), "from": years[0], "to": years[-1], "reports": reports})
    print(f"{len(pats)} patterns; {len(reports)} of {len(read)} reports read show at least one")
    for k in pats:
        print(f"  {sum(k in r['patterns'] for r in reports.values()):4d}  {k}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
