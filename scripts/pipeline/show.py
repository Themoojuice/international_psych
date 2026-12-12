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
ap.add_argument("--index", action="store_true", help="print curated items grouped by cluster, then exit")
a = ap.parse_args()
if a.index:
    import collections
    d = read_json(Path(a.pipe) / "review" / "data.json", {}) or {}
    groups = collections.defaultdict(list)
    for it in d.get("curated", []):
        groups[it.get("cluster") or "(no cluster)"].append(it)
    for name, its in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        print(f"## {name} ({len(its)})")
        for it in its:
            seen = f" [seen in {it.get('seen_in', 1)}]" if it.get("seen_in", 1) > 1 else ""
            dec = {"exclude": " [EXCLUDED by reviewer]", "include": " [INCLUDED on main site]"}.get(it.get("decision"), "")
            print(f"  {it['cid']}: {it['title']}{seen}{dec}")
    print(f"\n{len(d.get('curated', []))} curated items; minimum score {d.get('min_score')}")
    raise SystemExit(0)
q = Path(a.pipe) / "queue"
files = sorted(q.rglob("*.json"), reverse=True) if q.exists() else []
recs = [read_json(f, {}) for f in files]
recs.sort(key=lambda r: (r.get("priority", 1), r.get("harvested", ""), r.get("id", "")), reverse=True)
shown = 0
for r in recs:
    if (a.source and r.get("source") != a.source) or r.get("id") in a.skip:
        continue
    print("=" * 80)
    print(f"ID: {r['id']}   SOURCE: {r['source']}   YEAR: {r.get('year')}   URL: {r.get('url')}")
    if r.get("topic"):
        print(f"TOPIC QUERY: {r['topic']}   LANGUAGE: {r.get('language') or 'eng'}")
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
