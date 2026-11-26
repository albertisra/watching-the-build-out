# Resume point (written 2026-11-24)

Read this first in any new session. When the author says "keep going", continue from the section
"Next actions" below. `docs/STATUS.md` is the detailed log; this file is the short handover.

## Where the project stands

* Phases 0 to 2: done and approved (`docs/decisions_pending.md`).
* Phase 3: features, labelling app and model labels done. Waiting only on the author's fold-0 labels.
* Phase 4: all code, guards, pass criteria and the run procedure are built and tested
  (`make test-all`: 586 passed, 2 skipped, 4 xfailed; `make lint` clean). Not run yet.
* Phases 5 to 8: not started.
* No agent is running. Subagents keep no memory between sessions; each one is restarted from the
  files listed below with a self-contained brief.

## The only blocker

The author labels the 82 fold-0 test sites: `make label`, then http://127.0.0.1:8501
(`app/config/labelling.toml`: `fold0_only = true`, `relabel_fraction = 0.25`). The app is not
running after the terminal closes; start it again with `make label`. Check progress by counting
author rows in `data/labels/` without showing the author any AI label.

Blindness: the author must not open `docs/research/signatures.md`, `results/features/`,
STATUS row 3.3e, or the AI labels in `data/labels/labels.csv` before finishing.

## Next actions, in order

1. While labels are missing: nothing autonomous to do. Remind the author of `docs/morning_inputs.md`.
2. Once all 82 fold-0 sites carry author labels (pass 2 where `dop_usable`):
   1. `make relabel-agreement` (author self-consistency).
   2. `make model-author-agreement` (ai_v2 vs author, needs at least 30 pairs).
   3. Rehearsal: `phase4 --rehearse` (never touches fold 0).
   4. The single registered run: `make phase4`. Run log `results/timeline/fold0_runs.csv` is
      append-only; recovery only via `--recover --reason`.
   5. `red-team-reviewer` on the outputs and the spec only, written to `docs/reviews/phase-4.md`.
   6. Phase 4 report in the CLAUDE.md format; wait for the author's approval.
3. Phase 5 (national scan, scenarios): Sentinel Hub quota resets in December; Earth Engine at
   80.60 of 150 EECU-h. S2 pilot chips after the December reset.
4. Phase 6 market link: layer built (`make market`); SMARD licence under legal review.
5. Phases 7 and 8: review, write-up, polish.

## Per agent: where each left off

| Agent | State | Next |
|---|---|---|
| ml-engineer | `src/bo/models/{phase4,floor,dopclf,timeline_hook,label_quality,sensitivities,devsens,label_sources}.py` done; gate uses `dop_usable` | agreement tables, rehearsal, `make phase4` |
| changepoint-statistician | `src/bo/timeline/{variants,review_checks,npmle}.py` done; P1 to P7 logged | rerun `registry_mix` with the real bound distribution and resolve the combined-censoring NPMLE bias before H3 |
| labeling-tool-builder | app in fold-0 mode; `src/bo/labelling/{relabel_agreement,model_labels,panels,chipview}.py` | none until the author has labelled |
| model labeller ai_v2 | complete: 410 pass-1 rows, 362 pass-2 rows; ai_v1 retired | none. Briefs and raw answers kept in `data/processed/model_labeller_ai_v2_raw/` (outside the repo) |
| imagery-engineer | S18 fetched; S6 and S8 not run (quota, author decision) | Phase 5 national scan after the December reset |
| orthophoto-engineer | DOP chips done; MV chips kept but unused | none |
| market-analyst | `src/bo/data/{energy_charts,smard,market_checks,market_raw}.py`, `src/bo/market/` | Phase 6; recheck SMARD licence |
| registry-data-engineer, remote-sensing-physicist | done | none |
| red-team-reviewer | `docs/reviews/phase-4-prep*.md`, round 3 conditional sign-off, n12 to n17 fixed | review after `make phase4` |
| writer, figure-maker, project-narrator | not started | Phase 7 and 8 |

## Open author decisions (`docs/morning_inputs.md`)

* Confirm or reverse P1/P4, the label mapping, Phases 1 and 2.
* `CLAUDE.md`: "make test" to "make test-all" before phase reports?
* Push to GitHub (only on "push", after a fresh publication audit). Last push: commit aa3f0e5 on 2026-11-26, after a publication audit; `HANDOVER.md` added for anyone continuing the work.

## Parked idea: project website

The author wants a GitHub Pages project page, modelled on the structure of
https://m-bsquared.github.io/CorvusGCS/ (sticky nav, hero with buttons, fact strip, numbered
workflow, figure-backed features, background story, footer). Deferred until there are results.
Plan: page plus a polished README; pipeline as numbered steps; figures only from `results/`;
aggregates only, no per-site coordinates or MV data; motivation left as a placeholder for the
author; build locally, push only on "push".

## Standing rules (also in CLAUDE.md and memory)

Credentials only in `.env`, never read or printed. No invented numbers. Free services only; stop
before quota overruns or downloads above 50 GB. Utility scale and aggregates only. Section 13 of
`docs/analysis_plan.md` is append-only, each new row hashed into
`results/timeline/analysis_plan_deviation_hashes.csv`. Never edit `KICKOFF.md`; edit `CLAUDE.md`
only with the author's say. Commit or push only when asked.
