#!/usr/bin/env python3
"""Apply include / exclude decisions from the review page. Stdlib only, idempotent.

The review page (review/index.html) collects decisions on the reader's device and opens a
pre-filled GitHub issue titled "Review decisions ...". The apply-decisions workflow then runs:

  python3 scripts/pipeline/decide.py --pipe pipe/ --record issue.md --issue 12
      Parse the JSON block in the issue body and merge it into pipe/decisions.json
      ({cid: {"decision": "include"|"exclude", "note": str, "date": str, "issue": int}}).
      The latest decision for an item wins.

  python3 scripts/pipeline/decide.py --pipe pipe/ --sync --content content/items
      Make content/items match decisions.json: every included item gets
      content/items/<cid>.md from pipe/candidates/<cid>.md (verification: candidate); a pipeline
      item that is now excluded is removed. Hand-written items (CP/PF/PP) are never touched.

stage.py reads decisions.json too, so excluded items stay in the curated set (new sources of the
same lesson fold into them as corroboration rather than coming back as new items) but are no
longer shown as waiting.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

from common import read_json, write_json

CID = re.compile(r"^(PFD-\d{4}-\d{3,5}|LIT-\d{4,12})$")
DECISIONS = {"include", "exclude"}


def parse_body(text: str) -> dict:
    """Return {cid: (decision, note)} from the first JSON object in a ```json block (or bare)."""
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S) or re.search(r"(\{.*\})", text, re.S)
    if not m:
        raise ValueError("no JSON block found in the issue body")
    raw = json.loads(m.group(1))
    raw = raw.get("decisions", raw)
    out = {}
    for cid, v in raw.items():
        if isinstance(v, str):
            v = [v, ""]
        dec, note = (v + ["", ""])[:2] if isinstance(v, list) else (v.get("decision"), v.get("note", ""))
        dec = {"i": "include", "e": "exclude"}.get(dec, dec)
        if CID.match(cid) and dec in DECISIONS:
            out[cid] = (dec, str(note or "")[:1000])
    return out


def record(pipe: Path, body_file: Path, issue: int | None) -> dict:
    new = parse_body(body_file.read_text(encoding="utf-8"))
    path = pipe / "decisions.json"
    allx = read_json(path, {}) or {}
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=10))).date().isoformat()
    for cid, (dec, note) in new.items():
        allx[cid] = {"decision": dec, "note": note, "date": today, "issue": issue}
    write_json(path, dict(sorted(allx.items())))
    return new


def promoted_md(cand: str) -> str:
    """Candidate file -> content/items file. Unquote JSON-quoted scalars so build.py reads them plainly."""
    head, sep, body = cand.partition("\n---\n")
    lines = []
    for line in head.splitlines():
        k, s, v = line.partition(": ")
        if s and v.startswith('"') and v.endswith('"'):
            try:
                v = json.loads(v)
            except json.JSONDecodeError:
                pass
            line = f"{k}: {v}"
        lines.append(line)
    return "\n".join(lines) + sep + body


def sync(pipe: Path, content: Path) -> tuple[list[str], list[str], list[str]]:
    decisions = read_json(pipe / "decisions.json", {}) or {}
    added, removed, missing = [], [], []
    for cid, d in decisions.items():
        dest = content / f"{cid}.md"
        if d.get("decision") == "include":
            src = pipe / "candidates" / f"{cid}.md"
            if not src.exists():
                missing.append(cid)
                continue
            text = promoted_md(src.read_text(encoding="utf-8"))
            if not dest.exists() or dest.read_text(encoding="utf-8") != text:
                dest.write_text(text, encoding="utf-8")
                added.append(cid)
        elif d.get("decision") == "exclude" and dest.exists() and CID.match(cid):
            dest.unlink()
            removed.append(cid)
    return added, removed, missing


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipe", required=True)
    ap.add_argument("--record", help="file holding the issue body")
    ap.add_argument("--issue", type=int)
    ap.add_argument("--sync", action="store_true")
    ap.add_argument("--content", default="content/items")
    a = ap.parse_args()
    pipe = Path(a.pipe)
    if a.record:
        try:
            new = record(pipe, Path(a.record), a.issue)
        except (ValueError, json.JSONDecodeError) as e:
            print(f"could not read decisions: {e}", file=sys.stderr)
            return 2
        inc = sum(1 for d, _ in new.values() if d == "include")
        print(f"recorded {len(new)} decisions: {inc} include, {len(new) - inc} exclude")
    if a.sync:
        added, removed, missing = sync(pipe, Path(a.content))
        print(f"promoted {len(added)}: {' '.join(added) or '-'}")
        print(f"removed {len(removed)}: {' '.join(removed) or '-'}")
        if missing:
            print(f"no candidate file for {len(missing)}: {' '.join(missing)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
