# Global Psychiatry Compendium

A browsable field guide to practice points, clinical pearls and pitfalls from psychiatric services around the world, plus a verbatim-phrasing playbook, pharmacology deep dives and bedside tips.

It's a static site: plain HTML, CSS and JavaScript reading one JSON file. No framework, no build server, nothing to install to view it.

## Deploying (GitHub Pages)

1. Repo **Settings → Pages**.
2. *Source*: **Deploy from a branch**. *Branch*: `main`, folder `/ (root)`. Save.
3. The site appears at `https://themoojuice.github.io/international_psych/` within a minute or two.

To preview locally: `python3 -m http.server` in the repo root, then open <http://localhost:8000>. (Opening `index.html` straight from disk won't work because browsers block `fetch` on `file://`.)

## What's on the site

| Page | What it is |
|---|---|
| **Browse** | All 200 items with faceted filters (type, region, country, theme, evidence claimed, named model/service, original section, provenance) and full-text search. Filter state lives in the URL, so any view is shareable. |
| **Item view** | Slide-over panel with the full text, tags, related items, matching phrasebook entries, and edit/issue links. ← → step through the current result list. |
| **Top 10** | The compendium's ranked core items with rationale. |
| **Atlas** | Region cards (flagship exports, core lever, reality check) and a country index. |
| **Failure patterns** | Recurring ways care failed in UK coroner reports, each with a check for your own ward, quotes and links to the reports. |
| **Phrasebook** | The verbatim phrasing playbook, grouped by region, with copy buttons. |
| **Deep dives / Bedside** | The long-form syntheses and chips 'n' tips, rendered with tables. |

Keyboard: `/` search, `r` random item, `←`/`→` (or `j`/`k`) previous/next, `Esc` close.

## How the content is stored

```
content/
  items/PP41.md        one file per item (practice points PP, pearls CP, pitfalls PF)
  playbook/PB1.md      one file per phrasebook technique
  longform/NN-*.md     deep dives, atlas matrix, bedside tips, method note
scripts/
  vocab.py             controlled vocabularies: countries, regions, themes, evidence types
  build.py             content/ -> data/compendium.json (stdlib only)
  import_markdown.py   one-off migration from source/ (don't re-run; it overwrites content/)
source/
  global_psychiatry_compendium.md   the original master document, kept for provenance
data/compendium.json   generated; the only file the site reads
```

An item file looks like this:

```markdown
---
id: PP41
type: practice-point            # practice-point | pearl | pitfall
title: Compress severe OCD exposure into four consecutive days (*Bergen 4-Day Treatment*, Norway)
lens: wave2                      # original section grouping
section: Scandinavia, Japan, Continental Europe & Global South Wave › Scandinavia
countries: [NO]                  # ISO alpha-2; see scripts/vocab.py
regions: []                      # only for items without a country, e.g. [global] or [mena]
themes: [psychotherapy]
evidence: meta                   # rct | meta | registry | evaluation | guideline | qualitative | practice | heuristic
programs: [Bergen 4-Day Treatment]   # named models/services; items sharing one are linked
provenance: claimed-retrieved    # or contains-recalled
verification: unverified         # unverified | partial | verified | disputed
sources: [https://doi.org/10.xxxx/yyyy, https://pubmed.ncbi.nlm.nih.gov/12345678/]
added: 2026-11-28
---

Body text in Markdown. Mark claims from memory with `(recalled)`; reference other items as `PF22`.
```

Lists are `[a, b, c]` on one line; don't use commas inside list values.

### Editing

- **On GitHub**: open any file under `content/`, edit, commit. The *Build data* workflow regenerates `data/compendium.json` on `main` automatically. Every item page on the site has an *Edit on GitHub* link.
- **Locally**: edit, then `python3 scripts/build.py`. It fails loudly on unknown country/theme/evidence keys or a mismatched id. Add new vocabulary to `scripts/vocab.py` first.

### What the tags mean (and don't)

- **Evidence claimed** records the kind of evidence the item itself cites. It is not a GRADE rating, and it is not verification.
- **Verification** starts at `unverified` for every imported item. The original text mixes literature retrieval with clinical memory, and several figures, trial names and 2025–2026 dates have not been checked against primary sources. Move an item to `verified` only once each specific figure has a source in `sources:`.

Not clinical guidance. Default jurisdiction is Australia (TGA/PBS, RANZCP, Queensland *Mental Health Act 2016*).
