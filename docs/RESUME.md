> **NEW SESSION: read `docs/NEXT_SESSION.md` first (instruction sheet, 2026-12-14).**

> **START HERE (2026-12-13). State: all autonomous work done; nothing runs; waiting for the author (see the updates below).**
> * Git: work lives on branch `backup/dl-pv-track-2026-12-12` (pushed). Stay on it: `main` (d22c457) lacks this work.
>   Never commit to or merge into `main`; commit only to a backup branch and only with the author's go.
> * Read in this order: this note; `docs/STATUS.md` rows R.39 to R.42; `docs/dl_plan.md` (task rows);
>   `docs/analysis_plan.md` Section 13 (deviations DV-PV1 to DV-PV1f, D8r fold-0 rows) and Sections 16 and 17;
>   `docs/paper/dl_writeup_draft.md` (write-up; 5.2c is the D8r fold-0 result).
> * Done: PV track (signed off, `docs/reviews/pv-final.md`); O2 matching rule (DV-PV1f); D8r fold-0 one-shot
>   (valid, `docs/reviews/d8r-fold0-results.md`). Fold 0 for D8r is now spent; never rerun it.
> * Waiting for the author: (1) motivation paragraph in the write-up; (2) optional timing labels for about 30 PV
>   sites (`python -m bo.dl.pv timing-sample`); (3) the go for the PV one-shot (labels exist; see `docs/NEXT_SESSION.md`).
> * After the 2027-01-01 Earth Engine reset (December at 123.1 of 125 EECU-h): fetch the remaining 137 PV sites,
>   the 74-site large-park list and the context-matched farmland negatives (DV-PV1 (e) needs its own Section 13
>   entry first); then the PV fold-0 one-shot (Section 17.5), only with the author's go.
> * Never edit `src/bo/dl/pv.py` or the frozen Sections 16/17 (hash checked); new code goes in new modules.

> **Update 2026-12-14 01:50: runner DONE and backed up (commit 99dbc85 on the backup branch).** Re-review verdict: ready for the author's go; R2 fixes (readings 12, 13) implemented, 9 governing rows pinned, 1133 tests pass. Only open minor: R2-m4 (what a timing stop withholds; reading 6 says every fold-0 table). Nothing runs.
> **Update 2026-12-13 evening.** Closure review `docs/reviews/dl-pv-closure.md` (conditional sign-off,
> 0 blockers): all code, write-up and docs findings fixed (1116 tests then, lint clean). OPEN for the author: M-1, 9 pool
> coordinates were in `results/imagery/quota_log.csv` on the pushed backup branch; scrubbed in the working tree, still in
> branch history (rewrite or delete the branch? author decides). PV fold-0 runner built: `src/bo/dl/pv_fold0.py`
> (`check`, `requirements`, `manifest`, `run`, `finish`, `recover`, `release`), tests `tests/test_pv_fold0.py`, code review
> `docs/reviews/pv-fold0-code.md` (fix first, then fixed; re-review running). Section 13 rows of 2026-12-13 "(PV fold-0
> run)" hold readings (1) to (11); they are hash-pinned in the runner, so editing them needs a re-pin. Full-size dry run
> (fold 4 standing in) 2.6 h, meta in `data/processed/dl/pv_fold0_dryrun/`. Requirements
> (`results/dl/pv_fold0_requirements.csv`): all 82 fold-0 queue sites have author pass-1 labels and imagery (labels are
> NOT a blocker); the secondary sample needs 172 sites, 27.6 EECU-h; January demand total 49.7 EECU-h. Next: when the
> re-review says ready, back up to the backup branch; after 2027-01-01 and the author's go: `manifest --author-go`, fetch,
> `run --author-go`. Expect a stop rule to fire (dry run fired AP and macro F1), which means a mandatory leakage audit.

> **Update 2026-12-12 16:05: D8r fold-0 one-shot run DONE** (author go; results/dl/d8r_fold0_*.csv, log row d8r-3bd9da120f).
> SC minus GBp macro F1: 100 % -0.038 (97.5 % -0.172 to 0.110) inconclusive; 25 % -0.124 (-0.207 to -0.016) GB better.
> Review `docs/reviews/d8r-fold0-results.md`: valid, signed off. Write-up section 5.2c added. Backup branch
> backup/dl-pv-track-2026-12-12 (main untouched). Remaining: author reads the write-up and writes the motivation
> paragraph; PV fold 0 after the 2027-01-01 quota reset and the author's fold-0 labels; January fetches.

> **[Superseded by START HERE above]** Update 2026-12-12 evening (author machine): PV track and D10 write-up done and signed off, LOCAL ONLY, nothing committed.**
> Re-review `docs/reviews/pv-final.md`: sign-off, no blocker. Write-up `docs/paper/dl_writeup_draft.md` (motivation paragraph
> for the author). Deviations DV-PV1 to DV-PV1e and the interim-look disclosure in `docs/analysis_plan.md` Section 13; freeze
> hash intact. 1027 tests pass, lint clean. Waiting for the author: (1) go or no-go for the fold-0 one-shot (D8r and PV);
> (2) O2, how co-located PV at battery sites is matched to a registry reference (needed before fold 0); (3) after the
> 2027-01-01 Earth Engine reset: remaining 137 PV sites, the 74-site large-park list, and the context-matched farmland
> negatives (DV-PV1 (e), needs its own entry); (4) commit go.


# Resume point (written 2026-11-24)

> **Update 2026-12-14 (collaborator machine): website redesigned around the model track.** The static site
> in `docs/` now reports the deep learning track and the PV track: a new page `docs/dl-track.html` with the
> full model track (questions, evaluation, development tables, the fold-0 one-shot, the PV track with its
> five figures), a rebuilt `docs/index.html` with a findings band of the three result groups, two embedded
> figures and a model track row in the phase table, and `docs/progress.html` with two new workstreams and
> the fold-0 runner stream. Every number cites its results file in an HTML comment; an automated audit
> traced every number on the pages to the repository files, the dash discipline and the layout were checked
> headlessly at 1440, 800 and 380 px. Design briefs updated (`docs/website-design.md`, `docs/website.md`);
> STATUS row R.43. Nothing is committed or pushed; the commit is the author's word.

> **Update 2026-12-10, 22:00 (author machine): laptop shutdown at about 19:15 interrupted D6b.** D4 to D7b had
> finished before it (results in `results/dl/`, plan rows in `docs/dl_plan.md`). D6b (pool pretraining plus three
> fine-tuning schedules, `src/bo/dl/d6b.py`) was restarted at about 21:45 from its existing code; its jobs skip
> parts already written, so a further interruption loses only the part in progress. Still local only, nothing
> committed. Next after D6b: D8 to D10 of `docs/dl_plan.md`.

> **Update 2026-12-10 (author machine): deep learning track started, LOCAL ONLY.** The author decided to build
> a self-supervised temporal transformer in PyTorch (for an ML research job application) that monitors large
> planned MaStR projects from Sentinel time series. Plan: `docs/dl_plan.md` (approved by the author to start;
> the author decides, no prior discussion needed).
> **Nothing is committed or pushed until the author gives the exact go** (memory rule). Done: torch 2.15.0 added
> (MPS works), `src/bo/dl/data.py` with tests, tensor cache of the 410 queue sites. Next: D5 supervised
> baseline transformer on folds 1 to 4 (fold 0 untouched). Disk: about 6 GB free, so the unlabelled pool (D7)
> needs a disk decision. Open review findings on Max's step 6 and scenario outputs (H3 decision column,
> placeholder recall rows, exploratory labels) are parked until the author has talked with Max.

> **Update 2026-12-10 (collaborator machine): PHASE 4 STOPPED FOR THE AUTHOR.** The model labeller ai_v3
> (glm-5.3-flash-nvfp4, pre-registered before its first label) labelled all 410 items blind in both passes; the
> single registered run then scored fold 0 exactly once (run log `results/timeline/fold0_runs.csv`, rows `real` of
> 2026-12-10, outputs `results/models/`, commit 89de1a0) and the red-team review gave a conditional sign-off
> (`docs/reviews/phase-4.md`). The Phase 4 report is `docs/reports/phase-4.md` (STATUS rows R.28 to R.34 hold the
> full session log). Headline: PV recall 0.45 (Track A) and 0.64 (Track B), neither meets the H1 rule; Track B
> detects significantly more (+0.32 paired); battery detection not estimable on the ai_v3 training labels; battery
> timing favours Track A (paired +4.8 months); all timelines spatial only; label noise limits both technologies.
> **Everything now waits for the author:** approve the report; the go for plan step 6 (H3 registry join and lead
> time, the next one-shot fold-0 evaluation); the H2 interval and pass-1 timeline reporting fixes (review N2,
> N3); and the standing decisions (`docs/morning_inputs.md`). Phase 5 needs his approval in any case.

> **Update 2026-12-09, evening (collaborator machine):** the day's autonomous work is complete; everything left
> needs the author's decisions or the ai_v3 labels. Done since the morning: the P7 (d) rerun discharged on the
> cohort's real bounds (`src/bo/timeline/cohort_bounds.py`, Section 8 of the simulation diagnosis, STATUS R.19);
> a six-agent round with the task tree (`docs/TASK_TREE.md`, 65 sourced subtasks), the screen-rule decision menu
> (`docs/research/scan_screen_decision.md`, with a Section 13 template; it caught the p2 bug in the draft), the
> tested block-score code (`src/bo/imagery/screen_score.py`), three licence and source rechecks (HEDWIG
> determination read in full; storage statistics unchanged; Saarland DOP now open under dl-de/by-2.0, verified),
> and the one-page summary draft (`docs/paper/one_page_summary.md`, KICKOFF Phase 4 instruction, no result
> claimed). The website now holds the detailed work log with status-tagged tasks (`docs/progress.html`) and
> the screen-rule subpage (`docs/screen-rule.html`). Fast suite 804 passed, 2 skipped, 4 xfailed; ruff clean;
> label store untouched (960 rows, 0 ai_v3; agreement table reproduces byte-identically). Commits a97c98e,
> 8f871fb, efb5b1b, 990aa68, 6520f6b (not pushed). **Waiting for the author:** the vision-capable model for
> ai_v3 (runbook Section 2), the screen-rule decisions (menu, `docs/research/scan_screen_decision.md`), the
> calibration fetch go, the Saarland and Hamburg DOP go, the S2 pilot chips call, the P1/P4 and fresh-clone
> confirmations (`docs/morning_inputs.md`).

> **Update 2026-12-09 (collaborator machine):** the runbook cannot run here. The data bundle is present and
> the environment is green (full suite 763 passed after the symlink layout was restored; lint clean; gate
> ready: 82 of 82 author pass 1, 71 of 71 pass 2), but the pilot batch `v2_batch_00` showed that the recorded
> ai_v3 model (GLM 5.3, Section 13 row of 2026-12-04) has no image input in this machine's agent harness: the
> labeller cannot view the panel images and answered `unsure` for all 20 items. Nothing entered the label store
> (0 ai_v3 rows); the invalid attempt is kept under
> `data/processed/model_labeller_ai_v3_raw/invalid_attempt_2026-12-09/`. Decision of 2026-12-09 (machine owner
> and orchestrator): **ai_v3 returns to the author's machine with a vision-capable model**, recorded in a new
> Section 13 row before the first label. The registered fallback of entry (d) (Phase 4 on ai_v2) stays open for
> the author. This machine continues with the non-vision work: the analysis workbench (`make analyse`,
> `app/analyse_app.py`, `src/bo/analysis/`), the website progress subpage (docs/progress.html) and
> documentation (`docs/STATUS.md` rows R.13 ff.).

> **Update 2026-12-03: start with `docs/runbook_ai_v3_phase4.md`.** The author's fold-0 labels are complete
> (82 pass 1, 71 pass 2, 23 blind repeats). The Phase 4 rehearsal showed that the ai_v2 training labels cannot
> support the battery analyses. The stronger model labeller `ai_v3` was pre-registered (plan Section 13,
> 2026-12-03) and runs on Max's machine, followed by the single `make phase4` run. The runbook gives every step.
> The sections below are older and are kept for context.

> **Update 2026-12-04 (collaborator machine):** the runbook has started here. The model of ai_v3 is recorded
> (plan Section 13, 2026-12-04; commit f00aaa9, pushed before any ai_v3 label exists): GLM 5.3 (B300), one
> inherited model for every batch agent and both passes. Waiting for the author's private data bundle
> `power_grid_processed_2026-12-03.tar` (1.8 GB, sha256 to be checked, never through GitHub). The moment it sits
> in `~/Data/Power_Grid/`, the runbook continues: verify the hash, extract, `make test-all`, isolate the panels
> outside the repository, pilot batch `v2_batch_00` (cost stop), then all batches. The review-mode fix of the
> same session (fold-0 gate and id prefill, commit 7297f9c) is merged and pushed.

Read this first in any new session. When the author says "keep going", continue from the section
"Next actions" below. `docs/STATUS.md` is the detailed log; this file is the short handover.

## Where the project stands

* Phases 0 to 2: done and approved (`docs/decisions_pending.md`).
* Phase 3: features, labelling app and model labels done. Waiting only on the author's fold-0 labels.
* Phase 4: all code, guards, pass criteria and the run procedure are built and tested
  (`make test-all`: 726 passed, 8 skipped, 4 xfailed; `make lint` clean). Not run yet.
* Phase 5: preparation done 2026-11-30 and 2026-12-01 (`docs/STATUS.md`, rows 5P.1 to 5P.10):
  scenario machinery including the full plan 7.5 uncertainty layer with rho and every secondary
  outcome, and the national scan planner with three measured anchors (Bremen and Saarland
  four-band, Saarland SCL-only). All four scan design options are costed in
  `docs/research/scan_design_options.md`; the author chooses the design.
* Phase 6: production controls downloaded and the pre-registered descriptive link executed
  (row 6P.2): all three spread metrics have 95 % intervals spanning zero, so the write-up must
  state that no association beyond the shared trend was found. Figures built (row 6P.3). Author
  review pending.
* Phases 7 and 8: not started.
* No agent is running. Subagents keep no memory between sessions; each one is restarted from the
  files listed below with a self-contained brief.

## The only blocker

The author labels the 82 fold-0 test sites: `make label`, then http://127.0.0.1:8501
(`app/config/labelling.toml`: `fold0_only = true`, `relabel_fraction = 0.25`). He started on 2026-12-02
(commit 0eb14fa: 2 of 82 sites done, pass 1 and pass 2) under the labeller id **"AI"** (his initials);
every tool auto-detects the store's single human id, and since app version 0.2.1 the app prefills that id,
warns when a different one is typed, and shows fold-0 coverage, pace and a rough remaining time in the sidebar
(counts and durations only). He must keep the same id in every session. The app is not
running after the terminal closes; start it again with `make label`. Check progress with
`make label-progress`: counts only, no label answer and no AI label is ever shown.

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
3. Phase 5 (national scan, scenarios): the scan needs the author's budget or design decision (see
   `docs/morning_inputs.md`); scenario machinery refuses real runs until the Phase 4 duration draws
   exist. Sentinel Hub quota resets in December; Earth Engine at 80.60 of 150 EECU-h. S2 pilot chips
   stay cancelled (row 3.5f).
4. Phase 6 market link: executed (`results/market/association_note.md`); the SMARD price licence
   review (HEDWIG) must close before price-derived numbers are published.
5. Phases 7 and 8: review, write-up, polish.

## Per agent: where each left off

| Agent | State | Next |
|---|---|---|
| ml-engineer | `src/bo/models/{phase4,floor,dopclf,timeline_hook,label_quality,sensitivities,devsens,label_sources}.py` done; gate uses `dop_usable` | agreement tables, rehearsal, `make phase4` |
| changepoint-statistician | `src/bo/timeline/{variants,review_checks,npmle}.py` done; P1 to P7 logged; scenario machinery including the plan 7.5 uncertainty layer and rho built 2026-11-30 and 2026-12-01 (`src/bo/scenarios/`, SC1 to SC11) | rerun `registry_mix` with the real bound distribution and resolve the combined-censoring NPMLE bias before H3; in Phase 4, write the draw files, the posterior and pipeline tables with `block_id` and the areas table that `bo.scenarios` expects (SC1, SC9) |
| labeling-tool-builder | app in fold-0 mode; `src/bo/labelling/{relabel_agreement,model_labels,panels,chipview}.py` | none until the author has labelled |
| model labeller ai_v2 | complete: 410 pass-1 rows, 362 pass-2 rows; ai_v1 retired | none. Briefs and raw answers kept in `data/processed/model_labeller_ai_v2_raw/` (outside the repo) |
| imagery-engineer | S18 fetched; S6 and S8 not run (quota, author decision); scan planner and options menu built, Saarland anchor measured (`src/bo/imagery/{scan_plan,scan_options}.py`, `docs/research/scan_design_options.md`) | run the option the author chooses; a two-stage SCL pre-screen needs its own benchmark variant before it can be costed |
| orthophoto-engineer | DOP chips done; MV chips kept but unused | none |
| market-analyst | production controls, the H5 link and the Phase 6 figures executed (`results/market/association_note.md`, `figures/market/`) | author review; recheck the SMARD price licence before publication |
| registry-data-engineer, remote-sensing-physicist | done | none |
| red-team-reviewer | `docs/reviews/phase-4-prep*.md`, round 3 conditional sign-off, n12 to n17 fixed; phase-5-prep review of the 2026-11-30 build in `docs/reviews/phase-5-prep.md` | review after `make phase4` |
| writer, figure-maker, project-narrator | not started | Phase 7 and 8. Author order for the paper and every published artifact: Albert Israel first, Maximilian Böck second; contact details are filled in only as the very last task before publication (STATUS decision of 2026-12-01) |

## Open author decisions (`docs/morning_inputs.md`)

* Confirm or reverse P1/P4, the label mapping, Phases 1 and 2.
* Review the H5 link outcome: no association beyond the shared trend (`results/market/association_note.md`).
* Confirm the fresh-clone test rule (data-dependent tests skip with a reason; STATUS decision of 2026-11-30).
* `CLAUDE.md`: "make test" to "make test-all" before phase reports?
* Decided 2026-12-04, closed: Phase 5 discovery design (staged option D: national SCL pre-screen first,
  stage 2 on a measured flagged fraction; `docs/decisions_pending.md`); the plan 3.5 stop-rule minimum
  (n of at least 10 in every set, smaller perfect scores flagged as small-sample; author entry in Section 13,
  commit 18268f9).
* Push to GitHub (only on "push", after a fresh publication audit). Last push: commit 767b487 on 2026-12-07, the
  website upgrade (the "How it works" flow diagram and the phase status table). Earlier the same day: ad0f227
  and 98d5fad (the team decisions of 2026-12-04, the website skeleton, LFS for benign artifacts, the team
  working documents). A same-session mini-audit checked each diff for secrets, per-site data, MV derivations,
  absolute paths, dashes and emails. The next push again needs "push" and a fresh audit.

## Parked idea: project website (skeleton built 2026-12-04, served from docs/ since 2026-12-10)

A GitHub Pages project page, modelled on the structure of
https://m-bsquared.github.io/CorvusGCS/ (sticky nav, hero with buttons, fact strip, numbered
workflow, figure-backed features, background story, footer). The site lives in `docs/`
(`docs/index.html`, `docs/progress.html`, `docs/screen-rule.html`, `docs/styles.css`; one static page plus
two subpages, no JavaScript, no external requests; placeholders name the future results files;
brief in `docs/website-design.md`, procedure in `docs/website.md`). Since 2026-12-10 the site is in the
folder GitHub Pages can serve directly (Settings, Pages, Deploy from a branch, `main`, folder `/docs`;
`docs/.nojekyll` keeps the files served verbatim). The Pages switch and the push are the author's word;
price derived figures stay off the page until the SMARD licence review closes. Aggregates only,
no per-site coordinates or MV data; motivation left as a placeholder for the author; build locally,
push only on "push".

## Standing rules (also in CLAUDE.md and memory)

Credentials only in `.env`, never read or printed. No invented numbers. Free services only; stop
before quota overruns or downloads above 50 GB. Utility scale and aggregates only. Section 13 of
`docs/analysis_plan.md` is append-only, each new row hashed into
`results/timeline/analysis_plan_deviation_hashes.csv`. Never edit `KICKOFF.md`; edit `CLAUDE.md`
only with the author's say. Commit or push only when asked.
