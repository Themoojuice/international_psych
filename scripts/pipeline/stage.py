#!/usr/bin/env python3
"""Check and stage extractions, then rebuild the review page data. Stdlib only, idempotent.

Reads every pipe/extractions/*.json (written by the nightly Claude session; format in
scripts/pipeline/NIGHTLY_TASK.md), checks each against its source record, and writes:

  pipe/review/data.json      what review/index.html shows
  pipe/candidates/*.md       accepted items in the content/items format (verification: candidate)
  queue/ -> done/            records that have a decision are moved out of the queue

Include / exclude decisions made on the review page live in pipe/decisions.json (written by
decide.py); each curated item carries its decision so the page can hide decided items.

Checks: every quote must appear verbatim in the source text (whitespace and curly quotes
normalised) or the point is dropped; an item with no surviving quote is dropped; PFD text is
de-identified and any item still containing the deceased's name is dropped; themes and
countries are restricted to scripts/vocab.py.

  python3 scripts/pipeline/stage.py --pipe pipe/
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
from pathlib import Path

from common import COUNTRIES, THEMES, deidentify, leaks, quote_ok, read_json, slug_names, write_json

TYPES = {"pitfall", "pearl", "practice-point"}
MIN_SCORE = 13          # sum of the four 1-5 scores; below this an item is logged, not staged
DUP_THRESHOLD = 0.5     # word-set overlap on title + lesson that counts as the same lesson
STOP = set("""a an and are as at be been before but by can do does for from has have in into is it its
not of on or so that the their them then there these they this to was were when where which while who
will with without after any all also more most no only other over same than through under up very what
patient patients staff service services team teams mental health care""".split())


def words(text: str) -> set[str]:
    import re
    return {w for w in re.findall(r"[a-z][a-z\-]{2,}", text.lower()) if w not in STOP}


def overlap(a: set[str], b: set[str]) -> float:
    return len(a & b) / max(1, min(len(a), len(b)))
SCORE_KEYS = ("actionable", "evidence", "surprising", "transferable")


def load_record(pipe: Path, rid: str):
    src, _, key = rid.partition("-")
    for sub in ("queue", "done"):
        p = pipe / sub / src / f"{key}.json"
        if p.exists():
            return p, read_json(p)
    return None, None


def yq(s: str) -> str:
    return json.dumps((s or "").replace("\n", " ").strip(), ensure_ascii=False)


def candidate_md(item: dict) -> str:
    sc = item["scores"]
    lines = [
        "---",
        f"id: {item['cid']}",
        f"type: {item['type']}",
        f"title: {yq(item['title'])}",
        f"countries: [{', '.join(item['countries'])}]",
        f"themes: [{', '.join(item['themes'])}]",
        f"evidence: {item['evidence']}",
        f"provenance: pipeline-{item['source']}",
        "verification: candidate",
        "sources: [" + ", ".join(dict.fromkeys(
            [item["url"]] + ([f"https://doi.org/{item['doi']}"] if item.get("doi") else [])
            + [c["url"] for c in item.get("corroborating", [])])) + "]",
        f"setting: {yq(item['setting'])}",
        "scores: " + " ".join(f"{k}={sc[k]}" for k in SCORE_KEYS),
        f"added: {item['date']}",
        "---",
        "",
        item["lesson"],
        "",
        "**Supporting quotes from the source:**",
        "",
    ]
    for p in item["points"]:
        lines += [f"- {p['point']}", f"  > {p['quote']}"]
    if item.get("corroborating"):
        lines += ["", f"**Also seen in {len(item['corroborating'])} other source(s):**", ""]
        lines += [f"- {c['url']}" for c in item["corroborating"]]
    lines += ["", f"**Transferability to QLD (judgement):** {item['qld']}", ""]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipe", required=True)
    a = ap.parse_args()
    pipe = Path(a.pipe)

    curated, log, runs = [], [], []
    decided: set[str] = set()
    for ef in sorted((pipe / "extractions").glob("*.json")):
        batch = read_json(ef, [])
        if isinstance(batch, dict):
            batch = batch.get("items", [])
        date = ef.stem[:10]
        counts = dict(decided=0, kept=0, accepted=0, dropped_quotes=0, dropped_other=0,
                      quotes=0, quotes_failed=0)
        for d in batch:
            rid = str(d.get("id", ""))
            path, rec = load_record(pipe, rid)
            if rec is None or rid in decided:
                continue
            decided.add(rid)
            counts["decided"] += 1
            entry = {"id": rid, "title": rec.get("title"), "url": rec.get("url"), "date": date,
                     "reason": (d.get("reason") or "")[:300]}
            if not d.get("keep"):
                log.append({**entry, "outcome": "screened out"})
                continue
            counts["kept"] += 1
            names = rec.get("names", [])
            pfd = rec["source"] == "pfd"
            scrub_names = names + [n for n in slug_names(rec["url"]) if n not in names]

            def scrub(t):  # papers carry no patient names, and author or model names are wanted
                return deidentify(t.strip(), scrub_names) if pfd else t.strip()

            points = []
            for p in d.get("points", []) or []:
                counts["quotes"] += 1
                if quote_ok(p.get("quote", ""), rec["text"]):
                    points.append({"point": scrub(p.get("point", "")),
                                   "quote": scrub(p["quote"])})
                else:
                    counts["quotes_failed"] += 1
            if not points:
                counts["dropped_quotes"] += 1
                log.append({**entry, "outcome": "dropped: no quote matched the source"})
                continue
            prose = " ".join(str(d.get(k, "")) for k in ("title", "lesson", "setting", "qld_transferability"))
            prose += " " + " ".join(p["point"] for p in points)
            typ = d.get("type") if d.get("type") in TYPES else ("pitfall" if rec["source"] == "pfd" else "pearl")
            scores = d.get("scores") or {}
            if leaks(prose, names) or not d.get("title") or not d.get("lesson"):
                counts["dropped_other"] += 1
                log.append({**entry, "outcome": "dropped: identifier or missing fields"})
                continue
            scores_clean = {k: max(1, min(5, int(scores.get(k, 3) or 3))) for k in SCORE_KEYS}
            ws = words(d["title"] + " " + d["lesson"])
            same = None
            want = str(d.get("same_as") or "").strip()
            for prev in curated:
                if (want and prev["cid"] == want) or overlap(ws, prev["_words"]) >= DUP_THRESHOLD:
                    same = prev
                    break
            if same is not None:
                same["corroborating"].append({"url": rec["url"], "id": rid, "title": rec.get("title"),
                                              "date": date, "quote": points[0]["quote"]})
                counts["corroborated"] = counts.get("corroborated", 0) + 1
                log.append({**entry, "outcome": f"merged: same lesson as {same['cid']}", "cid": same["cid"]})
                continue
            if sum(scores_clean.values()) < MIN_SCORE:
                counts["below_bar"] = counts.get("below_bar", 0) + 1
                log.append({**entry, "outcome": f"below bar (score {sum(scores_clean.values())})"})
                continue
            countries = [c for c in (d.get("countries") or [rec.get("country")]) if c in COUNTRIES]
            item = {
                "cid": ("PFD-" if rec["source"] == "pfd" else "LIT-") + rid.split("-", 1)[1],
                "id": rid,
                "source": rec["source"],
                "type": typ,
                "title": scrub(d["title"]),
                "lesson": scrub(d["lesson"]),
                "setting": (d.get("setting") or "").strip(),
                "countries": countries,
                "country_text": (d.get("country_text") or "").strip(),
                "themes": [t for t in (d.get("themes") or []) if t in THEMES][:3] or ["service"],
                "evidence": d.get("evidence") if d.get("evidence") in
                {"rct", "meta", "registry", "evaluation", "guideline", "qualitative", "practice", "heuristic"}
                else ("evaluation"),
                "points": points[:4],
                "qld": scrub(d.get("qld_transferability") or ""),
                "scores": scores_clean,
                "corroborating": [],
                "cluster": (d.get("cluster") or "").strip().lower()[:60],
                "_words": ws,
                "url": rec["url"],
                "doi": rec.get("doi"),
                "source_title": rec.get("title") if rec["source"] == "lit" else None,
                "journal": rec.get("journal"),
                "year": rec.get("year"),
                "date": date,
            }
            item["score"] = sum(item["scores"].values())
            curated.append(item)
            counts["accepted"] += 1
            log.append({**entry, "outcome": "accepted", "cid": item["cid"]})
        # move decided records out of the queue
        for rid in list(decided):
            src, _, key = rid.partition("-")
            q = pipe / "queue" / src / f"{key}.json"
            if q.exists():
                (pipe / "done" / src).mkdir(parents=True, exist_ok=True)
                shutil.move(str(q), pipe / "done" / src / f"{key}.json")
        runs.append({"file": ef.name, "date": date, **counts})

    labels = read_json(pipe / "clusters.json", {}) or {}
    decisions = read_json(pipe / "decisions.json", {}) or {}
    for it in curated:
        d = decisions.get(it["cid"])
        if d:
            it["decision"] = d.get("decision")
            it["decision_note"] = d.get("note", "")
            it["decided"] = d.get("date")
        if not it.get("cluster") and labels.get(it["cid"]):
            it["cluster"] = str(labels[it["cid"]]).strip().lower()[:60]
        it.pop("_words", None)
        it["seen_in"] = 1 + len(it["corroborating"])

    cand_dir = pipe / "candidates"
    if cand_dir.exists():
        shutil.rmtree(cand_dir)
    cand_dir.mkdir(parents=True)
    for it in curated:
        (cand_dir / f"{it['cid']}.md").write_text(candidate_md(it), encoding="utf-8")

    queue = []
    for p in sorted((pipe / "queue").rglob("*.json")) if (pipe / "queue").exists() else []:
        r = read_json(p, {})
        queue.append({"id": r.get("id"), "source": r.get("source"), "title": r.get("title"),
                      "url": r.get("url"), "year": r.get("year"), "journal": r.get("journal"),
                      "preview": deidentify(r.get("preview") or "", (r.get("names") or []) + slug_names(r.get("url")))
                      if r.get("source") == "pfd" else r.get("preview"), "harvested": r.get("harvested")})
    harvested = {s: len((pipe / "state" / f"harvested-{s}.txt").read_text().split())
                 if (pipe / "state" / f"harvested-{s}.txt").exists() else 0 for s in ("pfd", "lit")}
    write_json(pipe / "review" / "data.json", {
        "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
        "harvested": harvested,
        "runs": runs,
        "curated": sorted(curated, key=lambda x: (x["date"], x["score"]), reverse=True),
        "min_score": MIN_SCORE,
        "log": log[-2000:],
        "queue": queue,
    })
    print(f"staged {len(curated)} curated items from {len(runs)} extraction files; "
          f"{len(queue)} records still queued")
    for r in runs[-3:]:
        print(" ", r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
