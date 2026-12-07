# Acquisition pipeline (free tier)

No paid API. Two halves:

1. **Harvest** (`.github/workflows/nightly-harvest.yml`, 00:17 Brisbane, GitHub Actions, free):
   `harvest.py` queues new UK coroner Prevention of Future Deaths reports (PFD Toolkit dataset,
   mental-health themed) and Europe PMC quality-improvement / service-evaluation papers in mental
   health, newest first, on the `pipeline-data` branch.
2. **Curate** (scheduled Claude session, ~02:30 Brisbane, covered by the Claude subscription):
   follows `NIGHTLY_TASK.md`, reads the queue with `show.py`, writes keep/drop decisions and
   extractions with verbatim quotes, runs `stage.py`, pushes `pipeline-data`, redeploys Pages.

`stage.py` is the gate: quotes must appear verbatim in the source or the point is dropped; items
with no verified quote are dropped; PFD text is de-identified; vocab is enforced. It writes
`review/data.json` (shown at `/review/` on the Pages site) and `candidates/*.md` in the
content/items format with `verification: candidate`. Promotion to `content/items/` stays manual.

`pipeline-data` layout: `queue/<src>/` pending, `done/<src>/` decided, `state/` harvested ids,
`extractions/` decisions per session, `review/data.json`, `candidates/`.

Local test without network: `harvest.py --pipe /tmp/pipe --pfd-csv all_reports.csv --lit 0`.
