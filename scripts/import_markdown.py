#!/usr/bin/env python3
"""One-off migration: source/global_psychiatry_compendium.md -> content/**.

Run once (already done for the initial import). Re-running overwrites
content/ files, so don't run it after hand-editing content.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tag_table import TAGS  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "source" / "global_psychiatry_compendium.md"
OUT = ROOT / "content"

SYMBOLS = {
    r"\approx": "≈", r"\ge": "≥", r"\le": "≤", r"\times": "×",
    r"\rightarrow": "→", r"\alpha": "α", r"\beta": "β", r"\mu": "μ",
    r"^\circ": "°", r"\%": "%", r"\,": "\u2009", "\\ ": " ",
}


def _math(expr: str) -> str:
    s = expr
    s = re.sub(r"\\text\{([^{}]*)\}", r"\1", s)
    for k, v in SYMBOLS.items():
        s = s.replace(k, v)
    s = s.replace("--", "–")
    s = re.sub(r"\^\{([^{}]*)\}", r"<sup>\1</sup>", s)
    s = re.sub(r"_\{([^{}]*)\}", r"<sub>\1</sub>", s)
    s = re.sub(r"\^([A-Za-z0-9+\-])", r"<sup>\1</sup>", s)
    s = re.sub(r"_([A-Za-z0-9])", r"<sub>\1</sub>", s)
    s = s.replace("{", "").replace("}", "").replace("\\", "")
    return s


def delatex(text: str) -> str:
    return re.sub(r"\$([^$]+)\$", lambda m: _math(m.group(1)), text)


def slug(s: str) -> str:
    s = re.sub(r"[*_`]", "", s.lower())
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:60].rstrip("-")


def fm(d: dict) -> str:
    lines = ["---"]
    for k, v in d.items():
        if v is None or v == "" or v == []:
            continue
        if isinstance(v, list):
            lines.append(f"{k}: [{', '.join(v)}]")
        else:
            lines.append(f"{k}: {v}")
    lines.append("---")
    return "\n".join(lines) + "\n"


LENS = {
    "Most Interesting": "interesting",
    "Most Surprising": "surprising",
    "Most Useful": "useful",
}

ITEM_RE = re.compile(r"^\d+\.\s+\*\*`(PP|CP|PF)(\d+)`\s+—\s+(.+?):\*\*\s+(.*)$")
TYPE_OF = {"PP": "practice-point", "CP": "pearl", "PF": "pitfall"}


def section_meta(h2: str):
    name = re.sub(r"\s*\(`[^)]*`\)\s*$", "", h2).strip()
    name = re.sub(r"^[A-F]\.\s+", "", name)
    lens = None
    for k, v in LENS.items():
        if k in name:
            lens = v
    if lens is None:
        if "High-Yield" in name:
            lens = "bedside"
        elif "Wave III" in name:
            lens = "wave3"
        else:
            lens = "wave2"
    return name, lens


def parse_tags(raw: str):
    parts = [p.strip() for p in raw.split("|")]
    loc, themes, evidence, programs = parts
    countries = [t for t in loc.split() if not t.startswith("@")]
    regions = [t[1:] for t in loc.split() if t.startswith("@")]
    programs = [p.strip() for p in programs.split(";") if p.strip()]
    return countries, regions, themes.split(), evidence, programs


def main():
    lines = SRC.read_text(encoding="utf-8").splitlines()
    (OUT / "items").mkdir(parents=True, exist_ok=True)
    (OUT / "playbook").mkdir(parents=True, exist_ok=True)
    (OUT / "longform").mkdir(parents=True, exist_ok=True)

    # locate parts
    part_idx = {}
    for i, l in enumerate(lines):
        m = re.match(r"^# Part ([IVX]+):", l)
        if m:
            part_idx[m.group(1)] = i
    method_start = next(i for i, l in enumerate(lines) if l.startswith("## Methodological Frame"))

    # ---- top 10
    top10 = {}
    for l in lines[part_idx["IV"]:part_idx["V"]]:
        m = re.match(r"^(\d+)\.\s+\*\*`([A-Z]+\d+)`\s+—\s+(.+?):\*\*\s+(.*)$", l)
        if m:
            top10[m.group(2)] = (int(m.group(1)), delatex(m.group(4)).strip())

    # ---- items (Parts I-III)
    h2 = h3 = None
    n = 0
    for l in lines[part_idx["I"]:part_idx["IV"]]:
        if l.startswith("## "):
            h2, h3 = l[3:].strip(), None
            continue
        if l.startswith("### "):
            h3 = l[4:].strip()
            continue
        m = ITEM_RE.match(l)
        if not m:
            continue
        prefix, num, title, body = m.groups()
        iid = f"{prefix}{num}"
        section, lens = section_meta(h2)
        countries, regions, themes, evidence, programs = parse_tags(TAGS[iid])
        meta = {
            "id": iid,
            "type": TYPE_OF[prefix],
            "title": delatex(title).strip(),
            "lens": lens,
            "section": section + (f" › {h3}" if h3 else ""),
            "countries": countries,
            "regions": regions,
            "themes": themes,
            "evidence": evidence,
            "programs": programs,
            "provenance": "contains-recalled" if "(recalled)" in body else "claimed-retrieved",
            "verification": "unverified",
            "added": "2026-11-28",
        }
        if iid in top10:
            meta["top10"] = str(top10[iid][0])
            meta["top10_rationale"] = top10[iid][1]
        text = fm(meta) + "\n" + delatex(body).strip() + "\n\n<!-- sources: add citations below as a list of links/DOIs -->\n"
        (OUT / "items" / f"{iid}.md").write_text(text, encoding="utf-8")
        n += 1
    print(f"items: {n}")

    # ---- playbook (Part V)
    PB_META = [
        ("DK", "EASE"), ("FI", "Open Dialogue"), ("NO", "Bergen 4-Day Treatment"),
        ("NO", "Basal Exposure Therapy"), ("JP", "Morita therapy"), ("JP", "Tojisha-Kenkyu"),
        ("JP", "Naikan"), ("US", "LEAP"), ("CA US", "McGill Cultural Consultation"),
        ("AU", "Clinical Yarning"), ("NZ", "Te Whare Tapa Whā"), ("WS TO FJ NZ", "Fonofale / Talanoa"),
        ("DE", "Basic Symptoms"), ("ES", "Barcelona psychoeducation"),
        ("GB", "Distress Brief Intervention"), ("ZW", "Friendship Bench"),
        ("@mena", "Islamic clinical framing"), ("IL", "SIX Cs"), ("IN", "Family co-admission"),
        ("@latam", ""),
    ]
    entries = []
    group = None
    cur = None
    for l in lines[part_idx["V"]:part_idx["VI"]]:
        if l.startswith("## "):
            group = re.sub(r"^\d+\.\s+", "", l[3:].strip())
            continue
        m = re.match(r"^\* \*\*(.+?):\*\*\s*$", l)
        if m:
            cur = {"name": delatex(m.group(1)), "group": group, "strategy": "", "phrases": []}
            entries.append(cur)
            continue
        if cur is None or not l.strip():
            continue
        s = l.strip()
        ms = re.match(r"^\* \*Strategy:\*\s*(.*)$", s)
        if ms:
            cur["strategy"] = delatex(ms.group(1))
            continue
        mv = re.match(r"^\* \*Verbatim turns of phrase(?:\s*\(([^)]*)\))?:\*\s*(.*)$", s)
        if mv:
            label, rest = mv.group(1), mv.group(2)
            if label and label.startswith("applied"):
                cur["strategy"] += f" *Applied {label[len('applied'):].strip()}.*"
                label = None
            if rest:
                cur["phrases"].append((label or "", delatex(rest)))
            continue
        mp = re.match(r"^(?:\*|\d+\.)\s+(.*)$", s)
        if mp:
            t = mp.group(1)
            lab = ""
            ml = re.match(r"^\*\*(.+?):\*\*\s*(.*)$", t)
            if ml:
                lab, t = ml.group(1), ml.group(2)
            else:
                ml = re.match(r"^\*\((.+?)\):\*\s*(.*)$", t)
                if ml:
                    lab, t = ml.group(1), ml.group(2)
            cur["phrases"].append((lab, delatex(t)))
    assert len(entries) == len(PB_META), (len(entries), [e["name"] for e in entries])
    for i, (e, (loc, prog)) in enumerate(zip(entries, PB_META), 1):
        countries = [t for t in loc.split() if not t.startswith("@")]
        regions = [t[1:] for t in loc.split() if t.startswith("@")]
        pid = f"PB{i}"
        meta = {
            "id": pid, "name": e["name"], "group": e["group"],
            "countries": countries, "regions": regions,
            "programs": [prog] if prog else [],
            "strategy": e["strategy"],
        }
        body = "\n\n".join(
            (f"> **{lab}:** {txt}" if lab else f"> {txt}") for lab, txt in e["phrases"]
        )
        (OUT / "playbook" / f"{pid}.md").write_text(fm(meta) + "\n" + body + "\n", encoding="utf-8")
    print(f"playbook: {len(entries)}")

    # ---- longform
    def block(a, b):
        return delatex("\n".join(lines[a:b]).strip()) + "\n"

    lf = []
    intro_end = part_idx["I"]
    method = block(method_start + 1, intro_end).rstrip().rstrip("-").rstrip() + "\n"
    lf.append(("about-method", "The global analogue comparator", "about", method))

    def subsections(part, nxt, group):
        a, b = part_idx[part], part_idx[nxt] if nxt else len(lines)
        heads = [i for i in range(a, b) if lines[i].startswith("## ")]
        for j, h in enumerate(heads):
            end = heads[j + 1] if j + 1 < len(heads) else b
            title = re.sub(r"^\d+\.\s+", "", lines[h][3:].strip())
            body = block(h + 1, end).rstrip()
            body = re.sub(r"\n-{3,}\s*$", "", body).rstrip() + "\n"
            # demote ### to #### inside page
            lf.append((f"{group}-{slug(delatex(title))}", delatex(title), group, body))

    subsections("VI", "VII", "deep-dive")
    atlas_body = block(part_idx["VII"] + 1, part_idx["VIII"]).rstrip()
    atlas_body = re.sub(r"\n-{3,}\s*$", "", atlas_body).rstrip() + "\n"
    lf.append(("atlas-matrix", "Global innovation summary matrix", "atlas", atlas_body))
    subsections("VIII", None, "bedside")

    for k, (lid, title, grp, body) in enumerate(lf, 1):
        meta = {"id": lid, "title": title, "group": grp, "order": str(k)}
        (OUT / "longform" / f"{k:02d}-{lid}.md").write_text(fm(meta) + "\n" + body, encoding="utf-8")
    print(f"longform: {len(lf)}")


if __name__ == "__main__":
    main()
