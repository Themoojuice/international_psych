#!/usr/bin/env python3
"""Build data/compendium.json from content/**/*.md.

No dependencies beyond the Python 3.9+ standard library.

  python3 scripts/build.py           # build
  python3 scripts/build.py --check   # fail if data/compendium.json is stale (CI)
"""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from vocab import COUNTRIES, EVIDENCE, REGIONS, THEMES, TYPES, VERIFICATION  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
OUT = ROOT / "data" / "compendium.json"

LIST_KEYS = {"countries", "regions", "themes", "programs", "sources"}
ERRORS = []


def parse_file(path: Path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        ERRORS.append(f"{path}: missing frontmatter")
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ": " not in line and not line.endswith(":"):
            ERRORS.append(f"{path}: bad frontmatter line: {line!r}")
            continue
        k, _, v = line.partition(":")
        k, v = k.strip(), v.strip()
        if k in LIST_KEYS:
            if v.startswith("[") and v.endswith("]"):
                v = [x.strip() for x in v[1:-1].split(",") if x.strip()]
            else:
                v = [v] if v else []
        elif len(v) > 1 and v[0] == v[-1] == '"':
            try:
                v = json.loads(v)
            except json.JSONDecodeError:
                pass
        meta[k] = v
    body = re.sub(r"<!--.*?-->", "", m.group(2), flags=re.S).strip()
    return meta, body


def check(path, meta, key, vocab, many=True):
    vals = meta.get(key, [] if many else None)
    for v in (vals if many else [vals]):
        if v is not None and v not in vocab:
            ERRORS.append(f"{path.name}: unknown {key} {v!r}")


def build():
    items, playbook, longform = [], [], []

    for p in sorted((CONTENT / "items").glob("*.md")):
        meta, body = parse_file(p)
        check(p, meta, "countries", COUNTRIES)
        check(p, meta, "regions", REGIONS)
        check(p, meta, "themes", THEMES)
        check(p, meta, "evidence", EVIDENCE, many=False)
        check(p, meta, "type", TYPES, many=False)
        check(p, meta, "verification", VERIFICATION, many=False)
        if meta.get("id") != p.stem:
            ERRORS.append(f"{p.name}: id {meta.get('id')!r} does not match filename")
        regions = list(dict.fromkeys(
            [COUNTRIES[c][1] for c in meta.get("countries", []) if c in COUNTRIES]
            + meta.get("regions", [])
        )) or ["global"]
        item = {
            "id": meta.get("id"),
            "num": int(re.sub(r"\D", "", meta.get("id", "0")) or 0),
            "type": meta.get("type"),
            "title": meta.get("title", ""),
            "lens": meta.get("lens"),
            "section": meta.get("section"),
            "countries": meta.get("countries", []),
            "regions": regions,
            "themes": meta.get("themes", []),
            "evidence": meta.get("evidence"),
            "programs": meta.get("programs", []),
            "provenance": meta.get("provenance"),
            "verification": meta.get("verification", "unverified"),
            "sources": meta.get("sources", []),
            "added": meta.get("added"),
            "body": body,
        }
        if meta.get("top10"):
            item["top10"] = int(meta["top10"])
            item["top10Rationale"] = meta.get("top10_rationale", "")
        items.append(item)

    for p in sorted((CONTENT / "playbook").glob("*.md"), key=lambda x: int(re.sub(r"\D", "", x.stem))):
        meta, body = parse_file(p)
        check(p, meta, "countries", COUNTRIES)
        check(p, meta, "regions", REGIONS)
        phrases = []
        for chunk in re.split(r"\n\s*\n", body):
            chunk = chunk.strip()
            if not chunk:
                continue
            chunk = re.sub(r"^>\s?", "", chunk, flags=re.M)
            lab = ""
            m = re.match(r"^\*\*(.+?):\*\*\s*(.*)$", chunk, re.S)
            if m:
                lab, chunk = m.group(1), m.group(2)
            phrases.append({"label": lab, "text": chunk})
        regions = list(dict.fromkeys(
            [COUNTRIES[c][1] for c in meta.get("countries", []) if c in COUNTRIES]
            + meta.get("regions", [])
        )) or ["global"]
        playbook.append({
            "id": meta["id"], "name": meta.get("name"), "group": meta.get("group"),
            "countries": meta.get("countries", []), "regions": regions,
            "programs": meta.get("programs", []), "strategy": meta.get("strategy", ""),
            "phrases": phrases,
        })

    for p in sorted((CONTENT / "longform").glob("*.md")):
        meta, body = parse_file(p)
        longform.append({
            "id": meta["id"], "title": meta.get("title"), "group": meta.get("group"),
            "order": int(meta.get("order", 0)), "body": body,
        })

    # ---- failure patterns (coroner reports)
    patterns = []
    coded = json.loads((CONTENT / "patterns" / "reports.json").read_text(encoding="utf-8"))
    item_ids = {i["id"] for i in items}
    for p in sorted((CONTENT / "patterns").glob("*.md")):
        meta, body = parse_file(p)
        if meta.get("id") != p.stem or not all(meta.get(k) for k in ("title", "group", "order", "check")):
            ERRORS.append(f"{p.name}: needs matching id, title, group, order and check")
            continue
        quotes = [{"text": q, "report": r} for q, r in re.findall(r"^> (.+)\n> `(\d{4}-\d{4})`$", body, re.M)]
        patterns.append({
            "id": meta["id"], "order": int(meta["order"]), "group": meta["group"], "title": meta["title"],
            "check": meta["check"], "body": re.sub(r"^>.*\n?", "", body, flags=re.M).strip(), "quotes": quotes,
            "reports": [{"id": r, "url": v["url"], **({"item": f"PFD-{r}"} if f"PFD-{r}" in item_ids else {})}
                        for r, v in coded["reports"].items() if meta["id"] in v["patterns"]],
        })
    patterns.sort(key=lambda x: x["order"])
    known = {x["id"] for x in patterns}
    for r, v in coded["reports"].items():
        for k in set(v["patterns"]) - known:
            ERRORS.append(f"patterns/reports.json: {r} has unknown pattern {k!r}")

    # ---- relationships
    by_id = {i["id"]: i for i in items}
    for it in items:
        refs = [r for r in re.findall(r"`((?:PP|CP|PF)\d+)`", it["body"] + it.get("top10Rationale", "")) if r in by_id and r != it["id"]]
        for r in refs:
            if it["id"] not in by_id[r].setdefault("_backrefs", []):
                by_id[r]["_backrefs"].append(it["id"])
        it["_refs"] = refs

    prog_index = defaultdict(list)
    for it in items:
        for pr in it["programs"]:
            prog_index[pr].append(it["id"])

    for it in items:
        scored = Counter()
        for pr in it["programs"]:
            for o in prog_index[pr]:
                scored[o] += 10
        for r in it["_refs"] + it.get("_backrefs", []):
            scored[r] += 8
        for o in items:
            if o["id"] == it["id"]:
                continue
            shared_c = set(it["countries"]) & set(o["countries"])
            shared_t = set(it["themes"]) & set(o["themes"])
            if shared_c and shared_t:
                scored[o["id"]] += 2 * len(shared_c) + len(shared_t)
            elif len(shared_t) >= 2:
                scored[o["id"]] += len(shared_t) - 1
        scored.pop(it["id"], None)
        it["related"] = [k for k, _ in scored.most_common(6)]
        it.pop("_refs", None)
        it.pop("_backrefs", None)

    # ---- atlas rows from the summary matrix
    ATLAS_REGIONS = [
        ["nordic"], ["nordic", "westeurope"], ["eastasia", "southasia"], ["westeurope", "easteurope"],
        ["northamerica"], ["mena"], ["latam"], ["ssa", "southasia", "oceania"],
    ]
    atlas = []
    matrix = next((l for l in longform if l["id"] == "atlas-matrix"), None)
    if matrix:
        rows = [r for r in matrix["body"].splitlines() if r.startswith("| **")]
        for r, regs in zip(rows, ATLAS_REGIONS):
            cells = [c.strip() for c in r.strip().strip("|").split("|")]
            atlas.append({
                "name": cells[0].strip("*"), "regions": regs,
                "flagship": cells[1], "lever": cells[2], "realityCheck": cells[3],
            })

    if ERRORS:
        print("\n".join(ERRORS), file=sys.stderr)
        sys.exit(1)

    items.sort(key=lambda i: (list(TYPES).index(i["type"]), i["num"]))
    for i in items:
        i.pop("num")

    data = {
        "meta": {
            "title": "Global Psychiatry Compendium",
            "counts": dict(Counter(i["type"] for i in items)),
        },
        "vocab": {
            "regions": REGIONS,
            "countries": {k: {"name": v[0], "region": v[1]} for k, v in COUNTRIES.items()},
            "themes": THEMES,
            "evidence": EVIDENCE,
            "types": {k: {"prefix": v[0], "label": v[1]} for k, v in TYPES.items()},
            "verification": VERIFICATION,
            "lenses": {
                "interesting": "Most interesting", "surprising": "Most surprising",
                "useful": "Most useful", "bedside": "High-yield bedside",
                "wave2": "Regional wave II", "wave3": "Regional wave III",
                "worldwide": "Unusual service models",
            },
        },
        "items": items,
        "playbook": playbook,
        "longform": longform,
        "atlas": atlas,
        "patterns": {"read": coded["read"], "from": coded["from"], "to": coded["to"],
                     "matched": len(coded["reports"]), "list": patterns},
    }
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def main():
    out = build()
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != out:
            print("data/compendium.json is stale: run python3 scripts/build.py", file=sys.stderr)
            sys.exit(1)
        print("data/compendium.json is up to date")
        return
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(out, encoding="utf-8")
    d = json.loads(out)
    print(f"built {len(d['items'])} items, {len(d['playbook'])} playbook entries, "
          f"{len(d['longform'])} long-form pages -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
