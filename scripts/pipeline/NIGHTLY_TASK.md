# Nightly curation task (for the scheduled Claude session)

You are curating candidate items for a psychiatry compendium read by psychiatrists in
Queensland. A free GitHub Actions job has already harvested tonight's records into the
queue on the `pipeline-data` branch. Your job: screen and extract them, run the checker,
push, and redeploy the review page. You do the reading and judgement yourself; there is no
API key and no paid model.

## Setup

```bash
cd <repo checkout of themoojuice/international_psych, main branch>
git fetch origin pipeline-data main
git worktree add pipe origin/pipeline-data 2>/dev/null || (cd pipe && git checkout --detach origin/pipeline-data)
cd pipe && git checkout -B pipeline-data origin/pipeline-data && cd ..
python3 scripts/pipeline/stage.py --pipe pipe/      # idempotent; shows what is queued
```

## Before you start: know what is already in the collection

`python3 scripts/pipeline/show.py --pipe pipe/ --index` lists every curated item grouped by
cluster. Read it first. If any items show "(no cluster)", give each one a short cluster label
(2-5 words, lower case, e.g. "unescorted leave decisions", "post-discharge follow-up",
"clozapine physical health") by writing `pipe/clusters.json` as `{"PFD-2026-0041": "unescorted leave decisions", ...}`.
Reuse labels; aim for clusters that a psychiatrist would recognise as one recurring lesson.

Items marked `[EXCLUDED by reviewer]` are lessons Dr Brendan has rejected; treat their clusters as
low value and do not keep near-duplicates of them as new items (set `same_as` or drop). Items
marked `[INCLUDED on main site]` show what he values; corroborating them with `same_as` is useful.
`pipe/decisions.json` (written by the apply-decisions workflow) holds the notes he left; leave it
alone, and never edit `content/items/` from this task.

## Loop

**Read coroner (PFD) reports only.** Dr Brendan chose on 2026-12-23 to finish these and to stop the
bulk reading of papers, so leave everything in `queue/lit/` alone. Work through up to **100 reports**
or until none are left. If there are none, stop there and say so in one line.

0. `python3 scripts/pipeline/patterns.py --codebook` lists the failure patterns used below.
1. `python3 scripts/pipeline/show.py --pipe pipe/ --source pfd --n 8 --skip <ids already in tonight's file>`
2. For each record decide and, if kept, extract (rules below).
3. Append the decisions to `pipe/extractions/<YYYY-MM-DD>-<HHMM>.json` (one file per session,
   a JSON list). Use today's date in Australia/Brisbane.
4. Every ~25 records: `python3 scripts/pipeline/stage.py --pipe pipe/`, then commit and push
   `pipe/` to `pipeline-data` (see Publish). Partial progress must survive if you run out of time.

## Failure patterns: tag every report, kept or dropped

Every PFD decision, **including the ones you drop**, carries `"patterns": [...]`: 0 to 3 ids from the
codebook that the coroner's concerns actually show. A report dropped as a near-duplicate is still
evidence that a failure recurs, and these tags are the only record of that. Tag from the report text,
not from your reason line. Use `[]` for prison-only, police-only and similar reports. Never stretch a
definition to fit. If a mental health failure recurs and no id covers it, use `[]` and describe
it in `"new_pattern": "one line"`.

## Decision format

```json
{"id": "pfd-2026-0371", "keep": false, "reason": "Purely ambulance response times; no mental health lesson", "patterns": []}
{"id": "pfd-2021-0123", "keep": false, "reason": "Same lesson as an existing item", "patterns": ["family-not-heard", "thin-discharge"]}
{"id": "lit-41234567", "keep": true, "reason": "...",
 "type": "pearl",                      // pitfall | pearl | practice-point
 "title": "Under 15 words, phrased as the action",
 "lesson": "2-4 sentences, generalised, specific numbers where the source gives them",
 "setting": "Acute inpatient unit, Netherlands",
 "countries": ["NL"],                  // ISO2, only codes in scripts/vocab.py COUNTRIES
 "country_text": "Netherlands",        // free text, for countries not in the vocab
 "themes": ["coercion"],               // 1-3 keys from scripts/vocab.py THEMES
 "evidence": "evaluation",             // rct|meta|registry|evaluation|guideline|qualitative|practice|heuristic
 "points": [{"point": "What happened / what worked", "quote": "exact sentence from the source"}],
 "qld_transferability": "1-3 sentences, your judgement",
 "cluster": "short recurring-lesson label, reused from --index where it fits",
 "same_as": "PFD-2026-0041",          // optional: set when this is the SAME lesson as an existing item
 "scores": {"actionable": 4, "evidence": 3, "surprising": 3, "transferable": 4}}
```

## Inclusion rules

Keep only what a Queensland psychiatrist or public mental health service could act on.

- **PFD reports (pitfalls):** keep if the coroner's concerns hold a transferable lesson about
  assessment, risk formulation, observation, medication, physical health of mental health
  patients, discharge and transitions, family involvement, inter-team communication,
  restrictive practice. Drop purely physical-health, estates, police-only, prison-only or
  vague concerns.
- **Literature (pearls / practice points):** keep QI projects, service evaluations and service
  models in mental health that report an outcome (even a before/after audit) and describe a
  change a service could copy. Drop protocols without results, pure prevalence surveys,
  education-only evaluations measuring satisfaction, and anything with no actionable change.
- **Target a keep rate of about 20%.** Be strict: a short, excellent list beats a long, mediocre one.
- **Novelty first.** Before keeping, check the index. If the lesson is already there, either set
  `same_as` to that item (the checker adds this source as corroboration, which is valuable:
  "seen in 4 coroner reports" makes a pitfall stronger) or drop it. Keep a near-duplicate as a
  new item only when it adds a genuinely different, specific action.
- **Prefer pearls with numbers and named models.** A keeper names what was done, by whom,
  and what changed, with the figure from the source. "Improved staff confidence" alone is not a keeper.
- **Non-English records** (LANGUAGE not eng): judge them on the English abstract; these are the
  least-competed seam, so keep good ones even if the setting is unfamiliar. Say the country.
- The checker drops anything scoring under 13 in total. Score honestly; don't inflate to pass.

## Extraction rules

- Every point needs a `quote` copied **exactly** from the record text: one or two
  contiguous sentences, at least 40 characters. No paraphrase, no ellipses, no joined
  fragments. `stage.py` drops points whose quote is not found, and drops the item if none survive.
- PFD: never write names, ages, dates or places smaller than a region. The checker scrubs
  quotes, but your own prose must already be clean, or the item is dropped.
- Scores, 1-5: actionable (could a QLD service change practice tomorrow), evidence (how well
  the source supports the claim), surprising (relative to standard RANZCP-trained practice),
  transferable (fit to QLD, Mental Health Act 2016).
- `qld_transferability` is judgement. Say plainly when a structure is UK- or US-specific.

## Publish

```bash
python3 scripts/pipeline/stage.py --pipe pipe/
cd pipe && git add -A && git commit -m "Curate $(date +%F): <n> decisions" && git push origin pipeline-data && cd ..
gh api -X POST repos/themoojuice/international_psych/actions/workflows/pages.yml/dispatches -f ref=main
```

If the push is rejected (the review-decisions workflow also writes this branch), run
`git pull --rebase origin pipeline-data`; on a conflict in `review/` or `candidates/`, take
either side, re-run `stage.py`, amend and push again. Never drop `decisions.json` changes.

Push only to `pipeline-data`. Never push to `main` or open a PR from this task.
End with a four-line summary: records decided, items accepted, items merged as corroboration,
quotes that failed the check.
