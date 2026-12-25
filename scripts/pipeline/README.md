# Acquisition pipeline (free tier)

No paid API. **Nothing runs on a schedule since 2026-12-25**: the coroner reports are all read, the
harvest is manual only, and the curation session is switched off. Two halves, if it is needed again:

1. **Harvest** (`.github/workflows/nightly-harvest.yml`, manual run, GitHub Actions, free):
   `harvest.py` queues new UK coroner Prevention of Future Deaths reports (PFD Toolkit dataset,
   mental-health themed), newest first, on the `pipeline-data` branch. Europe PMC papers are
   off by default since 2026-12-23; set the `lit` and `topics` inputs on a manual run to queue some.
2. **Curate** (Claude session, covered by the Claude subscription):
   follows `NIGHTLY_TASK.md`, reads the queue with `show.py`, writes keep/drop decisions and
   extractions with verbatim quotes, runs `stage.py`, pushes `pipeline-data`, redeploys Pages.

`stage.py` is the gate: quotes must appear verbatim in the source or the point is dropped; items
with no verified quote are dropped; PFD text is de-identified; vocab is enforced. It writes
`review/data.json` (shown at `/review/` on the Pages site) and `candidates/*.md` in the
content/items format with `verification: candidate`.

**Review and promotion.** On `/review/` the reader marks each curated item Include or Exclude
(saved in the browser), then Submit opens a pre-filled issue titled "Review decisions ...". When
the repo owner opens it, `.github/workflows/apply-decisions.yml` runs `decide.py`: decisions go
into `pipeline-data:decisions.json`, included candidates are copied to `content/items/<cid>.md`
on main, pipeline items later excluded are removed, Pages redeploys, and the issue is closed.
Excluded items stay in the curated set so new sources of the same lesson merge into them
instead of coming back. To re-run one: dispatch the workflow with the issue number.

**Failure patterns.** `content/patterns/*.md` holds the wording of each recurring failure and
`content/patterns/reports.json` which reports show it. Curation runs tag every PFD report with
pattern ids; `patterns.py --pipe pipe/` merges the tags, re-checks every quote and rewrites the JSON.
Then run `scripts/build.py`.

`pipeline-data` layout: `queue/<src>/` pending, `done/<src>/` decided, `state/` harvested ids,
`extractions/` decisions per session, `decisions.json` reviewer include/exclude, `review/data.json`, `candidates/`.

Local test without network: `harvest.py --pipe /tmp/pipe --pfd-csv all_reports.csv --lit 0`.
