#!/usr/bin/env python3
"""Print the next queued records for the nightly Claude session to read.

  python3 scripts/pipeline/show.py --pipe pipe/ --n 8 [--source pfd|lit] [--skip ID ...]
"""
import argparse
from pathlib import Path

from common import read_json

ap = argparse.ArgumentParser()
ap.add_argument("--pipe", required=True)
ap.add_argument("--n", type=int, default=8)
ap.add_argument("--source")
ap.add_argument("--skip", nargs="*", default=[])
a = ap.parse_args()
q = Path(a.pipe) / "queue"
files = sorted(q.rglob("*.json"), reverse=True) if q.exists() else []
shown = 0
for f in files:
    r = read_json(f, {})
    if (a.source and r.get("source") != a.source) or r.get("id") in a.skip:
        continue
    print("=" * 80)
    print(f"ID: {r['id']}   SOURCE: {r['source']}   YEAR: {r.get('year')}   URL: {r.get('url')}")
    if r.get("journal"):
        print(f"JOURNAL: {r['journal']}   AFFILIATIONS: {'; '.join(r.get('affiliations') or [])[:300]}")
    if r.get("sent_to"):
        print(f"SENT TO: {r['sent_to'][:300]}")
    print()
    print(r["text"])
    shown += 1
    if shown >= a.n:
        break
print("=" * 80)
print(f"shown {shown}; queue holds {len(files)}")
