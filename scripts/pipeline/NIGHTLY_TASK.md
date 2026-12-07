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

## Loop

Work through the queue, newest first, up to **100 records** or until it is empty.

1. `python3 scripts/pipeline/show.py --pipe pipe/ --n 8 --skip <ids already in tonight's file>`
2. For each record decide and, if kept, extract (rules below).
3. Append the decisions to `pipe/extractions/<YYYY-MM-DD>-<HHMM>.json` (one file per session,
   a JSON list). Use today's date in Australia/Brisbane.
4. Every ~25 records: `python3 scripts/pipeline/stage.py --pipe pipe/`, then commit and push
   `pipe/` to `pipeline-data` (see Publish). Partial progress must survive if you run out of time.

## Decision format

```json
{"id": "pfd-2026-0371", "keep": false, "reason": "Purely ambulance response times; no mental health lesson"}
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
- Expect to keep roughly a third. Be strict: a short, excellent list beats a long, mediocre one.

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

Push only to `pipeline-data`. Never push to `main` or open a PR from this task.
End with a three-line summary: records decided, items accepted, quotes that failed the check.
