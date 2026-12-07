# Acquisition pipeline

Workstream W1/W3 pilot from the acquisition plan. One adaptor so far:

- `run_pfd.py` — UK coroners' Prevention of Future Deaths reports (via the PFD Toolkit
  dataset), mental-health themed, newest first. Run by `.github/workflows/pfd-pitfalls.yml`.

Every run: harvest → `data/raw/pfd/` → screen (Haiku 5.5) → extract with verbatim quotes
(Opus 5.5) → span check (quotes must appear in the source; failures dropped) → de-identify →
`content/candidates/PFD-*.md` with `verification: candidate` → PR. `data/pipeline/runs/<run>/`
holds the full decision log and a summary with token counts and estimated cost.
`data/pipeline/seen/` records processed report IDs so runs don't repeat.

Candidates are not read by `build.py` and never appear on the site. To promote one, move it to
`content/items/` with a new ID (and drop the `candidate` status) after review.

Caps: `--max-screen`, `--max-extract`, `--max-usd` (estimated from list prices in the script).
Local checks without an API key: `--dry-run` (selection only) and `--mock-llm` (fake model).
