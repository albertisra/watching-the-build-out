# Task tree: workstreams, tasks, open work

Internal working document, written 2026-12-09. It is a complete inventory of the project's open
tasks as a structured work breakdown, assembled from the current planning and status files. It is
not a publication artifact. `docs/STATUS.md` stays the single source of truth; this file only
restructures it and points at what is left.

**Update (orchestrator, 2026-12-14, after the December sessions):** the tree below keeps its 2026-12-09
statuses; this block amends them with what has since happened, and section W8 adds the work the tree did
not know about. (1) W1 is done: ai_v3 labelled all 410 items in pass 1 and all 359 with an orthophoto in
pass 2 (`docs/STATUS.md` rows R.28, R.29). (2) W2 is done through the run and the review: the registered
run scored fold 0 once on 2026-12-10 (W2.4, R.34), the plan step 6 ran with all eight lead cells not
estimable (W2.5, R.36), the red-team review and the phase report exist (W2.6a, W2.6b); W2.6c, the author's
approval, stays `blocked_waiting_author`. (3) W4.3 is done: the scenario stage ran on the step 6 outputs
(R.37) and the H4 primary outcome reads inconclusive (`results/scenarios/pipeline_gap_rho.csv`); W4.2 is
done (the SC9 tables are complete). (4) W5.1 stays open; the executed link found no association beyond the
shared trend (`results/market/association_note.md`). (5) W3 stays open at the author's screen-rule
decisions. (6) W6.5 changed shape: the site is rebuilt around the model track (`docs/dl-track.html`,
commit b86cb60 on the backup branch) and the PV figures are embedded; the Phase 4 figures follow after the
report's approval. (7) The backup branch `backup/dl-pv-track-2026-12-12` holds the December work; M-1 of
`docs/reviews/dl-pv-closure.md` (nine pool coordinates in the pushed branch history) waits for the
author's decision. (8) New open items are in W8 and in `docs/morning_inputs.md` item 0 (updated
2026-12-14).

**Same-day update (orchestrator, 2026-12-09, after this tree was assembled):** four items landed
while the tree was being written and update it as follows. (1) The screen-rule decision menu now
exists (`docs/research/scan_screen_decision.md`, STATUS row R.22), so the author decisions of W3.2
have decision material with options, costs and recommendations, and W3.3a's calibration cost is
superseded: 4.72 to 9.44 GB over 24 months (planning), not the older "order 1 to 3 GB" reading.
(2) The block-level screen score is implemented and tested
(`src/bo/imagery/screen_score.py`, `tests/test_screen_score.py`, 12 tests, STATUS row R.24), so W3.4
has its scoring code; theta_screen stays a bracket. (3) The valid-set decision of the menu (row (c),
the A29 blacklist) amends the draft's own text and is one of the W3.2 decisions. (4) The one-page
summary of W2.6d is drafted (`docs/paper/one_page_summary.md`, STATUS row R.26): a first draft for
the author per the KICKOFF instruction to draft it now, no result claimed, motivation placeholder
left for him; the fold-0 numbers slot in when the registered run and its review are done.

Every status below traces to a file and row or section named in the source column. No status is
invented and no number is filled from memory: every number names the file it comes from. Where no
source file states a status, the subtask is marked open and the source names where I looked. No
file under `data/labels`, `data/processed` or `results/features` was read for this tree.

Status values: `done`, `in_preparation`, `open`, `blocked_waiting_author`. No task is
`in_preparation` at the moment of writing; the value stays in this legend because the source files
use it for preparation phases that have since completed.

Owners are the author, the orchestrator, or a named agent role from `docs/workflow/claude-agents/`.
The runbook steps of W1 and W2 are executed by the author on his machine (`docs/runbook_ai_v3_phase4.md`
is addressed to the person who runs the steps, and `docs/morning_inputs.md` item 1 returns the task
to the author). Inside that chain, sequenced steps are marked open with their predecessor in
blocked_on; only chain heads that currently wait for the author carry `blocked_waiting_author`.
`blocked_on` is empty when nothing blocks a task beyond its own sequence.

Files read for this tree: `KICKOFF.md`, `docs/analysis_plan.md`, `docs/STATUS.md`,
`docs/RESUME.md`, `docs/morning_inputs.md`, `docs/decisions_pending.md`,
`docs/PLAN_AND_CHECKLIST.md`, `docs/runbook_ai_v3_phase4.md`,
`docs/research/scan_screen_rule.md`, `docs/research/scan_design_options.md`.

## W1 Model labeller ai_v3

ai_v3 labels all 410 queue items, pass 1 and pass 2, and replaces ai_v2 unconditionally
(`docs/analysis_plan.md` Section 13, entry of 2026-12-03, item (c)). Current blocker, exactly as
`docs/STATUS.md` row R.14 states it:

> the recorded model (Section 13, 2026-12-04: GLM 5.3, provider unibwm_ai_forge) **has no image
> input in the agent harness**; every attempt to view `s2_true.png`, `s2_true_zoom.png`, `s1_vv.png`
> returns "this model does not support image input" (verified by the orchestrator on the same tool).
> The labeller answered `unsure` (confidence 1, empty events) for all 20 items instead of guessing
> and reported the failure. **Nothing was written to the label store** (the writer was never run;
> the store holds 0 ai_v3 rows); the answers file is kept under `invalid_attempt_2026-12-09/` with
> a README and must never be ingested. ... **Machine-owner decision of 2026-12-09: ai_v3 returns to
> the author's machine with a vision-capable model, recorded in a new Section 13 row before the
> first label; the registered fallback stays open for the author.**

The Blockers table of `docs/STATUS.md` says the same in one line: "ai_v3 needs a vision-capable
model on the author's machine (the collaborator harness passes no images, row R.14); a new
Section 13 row must precede the first label". It blocks "Phase 4 single run (agreement, rehearsal,
`make phase4`) and everything after it"; owner: author.

### W1.1 Machine prerequisites (author's machine)

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W1.1a `git pull`, `uv sync --frozen`, `make setup-data`; verify the data bundle `power_grid_processed_2026-12-03.tar` (1.8 GB) with its `.sha256` file and extract it to `~/Data/Power_Grid/`; `make test-all` and `make lint` pass; `make label-progress` shows 82 of 82 pass 1 and 71 of 71 pass 2, with the gate not ready because no ai_v3 label exists yet | open | author | empty (runnable any time on the author's machine) | `docs/runbook_ai_v3_phase4.md` Sections 1 and 1.4; counts: `docs/morning_inputs.md` item 1, `docs/STATUS.md` row R.20 |

### W1.2 Record the model before the first label

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W1.2a Append the Section 13 row naming the vision-capable model, per the runbook template (`docs/analysis_plan.md` Section 13 is append-only; hash appended to `results/timeline/analysis_plan_deviation_hashes.csv`); commit and push before labelling starts, so the timestamp shows it came first | blocked_waiting_author | author | vision-capable model on the author's machine (`docs/STATUS.md` Blockers section) | `docs/runbook_ai_v3_phase4.md` Section 2; `docs/STATUS.md` Blockers section and row R.14; `docs/morning_inputs.md` item 1 |

### W1.3 Isolate the labeller

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W1.3a Copy `data/processed/label_panels/` to a folder outside the repository; give each labeller agent only that folder, its brief (with the panels path placeholder filled) and its batch file, with the Read and Write tools only; no shell, no web, no repository access; write raw answer files outside the repository, never into `data/labels/` | open | author | W1.2a (sequence) | `docs/runbook_ai_v3_phase4.md` Section 3; `docs/PLAN_AND_CHECKLIST.md` section 5 (ai_v3 labelling block) |

### W1.4 Pass 1 (Sentinel only), all 21 batches

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W1.4a Pilot batch `v2_batch_00`, pass 1, with the exact runbook prompt; write via `python -m bo.labelling.model_labels write --labeller ai_v3`; refused items are relabelled in the same batch and written again; check each agent report for the blindness statement | open | author | W1.2a, W1.3a | `docs/runbook_ai_v3_phase4.md` Section 4; `docs/PLAN_AND_CHECKLIST.md` section 5 |
| W1.4b Cost stop (Section 13 item (d) of the ai_v3 entry of 2026-12-03): report the usage of batch 00 scaled to 21 batches and both passes; if the full run would exceed the author's free usage, it stops and the author decides on the remaining 20 batches | blocked_waiting_author | author | batch 00 usage measured (W1.4a) | `docs/analysis_plan.md` Section 13, entry of 2026-12-03, item (d); `docs/PLAN_AND_CHECKLIST.md` section 5 |
| W1.4c Batches 01 to 20 of pass 1 (parallelisable); finish pass 1 for all 410 items before any pass 2 starts | open | author | the author's go after the cost stop (W1.4b) | `docs/runbook_ai_v3_phase4.md` Section 4; `docs/PLAN_AND_CHECKLIST.md` section 5 |

### W1.5 Pass 2 (orthophoto)

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W1.5a Pass 2 per batch with `BRIEF_P2.md`; input is the batch's pass-1 answers file, output `answers_v3_p2_batch_NN.json`; items without `pass2/panel.json` are skipped; pass 1 must already be in the store; same write command, refused items corrected | open | author | W1.4c (all 410 pass-1 items written) | `docs/runbook_ai_v3_phase4.md` Section 5; `docs/PLAN_AND_CHECKLIST.md` section 5 |

### W1.6 Invalid attempt documentation and registered fallback

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W1.6a Keep the invalid collaborator-machine attempt under `data/processed/model_labeller_ai_v3_raw/invalid_attempt_2026-12-09/` (answers file plus README); it must never be ingested; the label store holds 0 ai_v3 rows | done | orchestrator | empty | `docs/STATUS.md` row R.14; `docs/RESUME.md` update of 2026-12-09; `docs/morning_inputs.md` item 1 |
| W1.6b Registered fallback of entry (d): if ai_v3 cannot be completed, Phase 4 runs on ai_v2 as registered before the ai_v3 entry, and the ai_v3 entry is reported as abandoned; the fallback stays open for the author | open | author | empty (the author's option, available at any time) | `docs/analysis_plan.md` Section 13, entry of 2026-12-03, item (d); `docs/morning_inputs.md` item 1; `docs/STATUS.md` row R.14 |

## W2 Phase 4 completion (runbook Sections 6 to 9)

Context: the Phase 4 code, guards and pass criteria are built and tested, and the whole path ran
end to end on a scratch copy of the store (`docs/runbook_ai_v3_phase4.md` Section 6, with three
further bug fixes of 2026-12-03, `docs/STATUS.md` rows L.9, L.10, L.11). The author's fold-0 labels
are complete (82 pass 1, 71 pass 2, 23 blind repeats; `docs/morning_inputs.md` item 1). The Phase 4
acceptance items of `KICKOFF.md` Section 7 are detector results for both tracks with
cross-validation and recall-versus-size curves, timeline comparison in both tracks, the lead-time
distribution, the track decision table, and reviewer sign-off. The single run waits for the ai_v3
labels (`docs/STATUS.md` Phase overview row 4).

### W2.1 Development-only sensitivities on the new labels

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W2.1a `make dev-sensitivities` after all ai_v3 labels are written (S1, S2 with M3, S6, S7, S8, S18, F1, F2, F4, S9, S10 on development folds 1 to 4 only; a variant whose input table does not exist is reported as `input_missing`; S6 and S8 are `input_missing`, see W7.2) | open | author | ai_v3 labels (W1.5a) | `docs/runbook_ai_v3_phase4.md` Section 6; `docs/analysis_plan.md` Section 13, entry of 2026-11-20 (development-only sensitivity protocol) |

### W2.2 Gate and agreement tables

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W2.2a `make label-progress`: the gate is ready once the ai_v3 development labels are complete (today it reports 82 of 82 author pass 1, 71 of 71 pass 2, 0 ai_v3 rows, gate not ready) | open | author | ai_v3 labels (W1.5a) | `docs/runbook_ai_v3_phase4.md` Sections 1.4 and 7; `docs/STATUS.md` rows R.13, R.20 |
| W2.2b `make relabel-agreement` (author self-consistency, 23 pairs, 2 of them Sentinel-only). The committed table `results/labels/relabel_agreement.csv` exists and was reproduced byte-identically on the collaborator machine (empty git diff). The runbook re-runs it as a check, and only after the bundle is unpacked, because without the fold table the committed block-bootstrap version would be overwritten by a degraded one | done | orchestrator (table produced and reproduced); re-run by the runbook executor | empty | `docs/STATUS.md` rows L.4, R.20; `docs/runbook_ai_v3_phase4.md` Section 7; `docs/PLAN_AND_CHECKLIST.md` section 5 |
| W2.2c `make model-author-agreement` (ai_v3 against the author on fold 0, 82 pairs; minimum 30 pairs; never used to choose between ai_v2 and ai_v3, the choice was fixed in advance). Today the command refuses as registered on 0 ai_v3 pairs without writing anything; the ai_v2 table showed class agreement 0.49 and kappa 0.33 on 82 pairs | open | author | ai_v3 fold-0 labels (W1.5a) | `docs/runbook_ai_v3_phase4.md` Section 7; `docs/analysis_plan.md` Section 13, entries of 2026-11-20 (c) and 2026-12-03 (c); `docs/STATUS.md` rows R.20, L.4 |

### W2.3 Rehearsal

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W2.3a `uv run python -m bo.models.phase4 --rehearse`, repeated until it completes; it never touches fold 0; every code fix gets a test and a STATUS row, and a fix that changes an analysis gets a Section 13 row before the next attempt. The last rehearsal on ai_v2 labels stopped at battery timeline tuning | open | author | ai_v3 labels (W1.5a) | `docs/runbook_ai_v3_phase4.md` Section 7; `docs/STATUS.md` row L.5; `docs/PLAN_AND_CHECKLIST.md` section 5 |
| W2.3b Check the battery counts in the rehearsal outputs under `data/processed/models/rehearsal/`: dated development starts against the 40 required (the ai_v2 labels held 17 battery sites and 14 dated battery starts) | open | author | W2.3a | `docs/runbook_ai_v3_phase4.md` Sections 0 and 7 |

### W2.4 The single registered run

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W2.4a `make phase4`, run once, never repeated, never rerun to check; `results/timeline/fold0_runs.csv` is append-only; recovery only with `--recover --reason`; fold-0 results are not looked at before completion and logging; the plan 3.5 stop rule fires only at n of at least 10 targets in a set, smaller perfect scores go to `stop_rule_small_n` and are reported as small-sample | open | author | W2.1a, W2.2a, W2.2c, W2.3a, W2.3b (the runbook chain; `docs/STATUS.md` Phase overview row 4: the single registered run waits for the ai_v3 labels) | `docs/runbook_ai_v3_phase4.md` Section 8; `docs/analysis_plan.md` Section 13, entries of 2026-11-20 and 2026-12-04; `docs/PLAN_AND_CHECKLIST.md` section 5 |
| W2.4b If the run ends with `LeakageAuditStop` (plan 3.5, for example recall 1.0 in a size class): quarantine the outputs, do not rerun, audit for leakage as plan 3.5 describes, write the finding to `docs/reviews/phase-4.md`, and report to the author before anything else | open | author | fires only if the stop triggers in W2.4a | `docs/runbook_ai_v3_phase4.md` Section 8; `docs/analysis_plan.md` Section 3.5 |

### W2.5 Registry join, H3 and the track decision table

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W2.5a Registry join and H3, the lead-time distribution (plan Section 9 step 6; like step 5 it runs once). The P7 (d) rerun with the cohort's real bound distribution is already discharged, and the H3-eligible fold-0 positives are 51 (39 primary, 12 secondary) | open | changepoint-statistician (timeline owner; `docs/STATUS.md` rows 4.0b, R.19) | the single run (W2.4a) | `docs/analysis_plan.md` Section 9; `docs/STATUS.md` row R.19; `KICKOFF.md` Section 7, Phase 4 acceptance (lead-time distribution estimated) |
| W2.5b Present the track decision table (KICKOFF 6.0; the rules are pre-registered in plan Section 13) to the author, who decides how to weight the tracks in Phase 5 | open | orchestrator (table); author (decision) | the single run (W2.4a) | `KICKOFF.md` Section 7, Phase 4 acceptance; `docs/analysis_plan.md` Section 13, entry of 2026-11-19 (track decision table rules) |

### W2.6 Review, report, approval

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W2.6a Red-team review of the Phase 4 outputs: the reviewer gets only the outputs (`results/`, `figures/`) and the specification (`KICKOFF.md`, `docs/analysis_plan.md`), never the builder's reasoning; findings go to `docs/reviews/phase-4.md` | open | red-team-reviewer | the single run (W2.4a, W2.5) | `docs/runbook_ai_v3_phase4.md` Section 9.1; `docs/RESUME.md` next actions item 2.6 |
| W2.6b Phase 4 report in the CLAUDE.md phase report format; every number names its results file; detected and modelled quantities labelled as such; S6 and S8 reported as not run (quota) | open | author (runbook executor) | the review (W2.6a) | `docs/runbook_ai_v3_phase4.md` Section 9.2; `CLAUDE.md` phase report format; `docs/decisions_pending.md` (S6 and S8 item) |
| W2.6c The author approves Phase 4; Phase 5 starts only after the approval | blocked_waiting_author | author | the report (W2.6b) | `docs/runbook_ai_v3_phase4.md` Section 9.3; `KICKOFF.md` Section 7 |
| W2.6d One-page summary of the minimum viable project, so the author can apply while the rest continues; no file records it as written yet | open | writer | fold-0 headline numbers exist (W2.4a) | `KICKOFF.md` Section 7, Phase 4; `docs/workflow/claude-agents/writer.md` |

## W3 Screen rule decision (Phase 5 discovery, staged option D)

Context: the team decision of 2026-12-04 took staged option D from the decision menu: stage 1 is
the national SCL-only pre-screen over the 20 km candidate grid on Planetary Computer, projected
18.59 GB, 2.5 h and 1,023 requests, the first national-scope row inside the 50 GB byte cap
(planning quantities, `results/imagery/scan_design_options_planning.csv`, option
`D_stage1_national`; `docs/decisions_pending.md`). A screen rule must be designed and pre-registered
in plan Section 13 before stage 1 runs, and stage 2, the four-band read of the flagged cells, is
decided only after the flagged fraction f is measured.

### W3.1 Design draft, decision menu and design decision

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W3.1a Decision menu built: options A to D with two measured four-band anchors (Bremen and Saarland), the measured SCL-only anchor, and all costs as planning quantities | done | imagery-engineer | empty | `docs/research/scan_design_options.md` (header and options); `docs/STATUS.md` rows 5P.7, 5P.10 |
| W3.1b Design decision on the menu: staged option D, decided 2026-12-04 by the team, options A and B not taken, pilot states (option C) may complement the staged start | done | author (team decision) | empty | `docs/decisions_pending.md`, "Decided 2026-12-04 (team)", item 1; `docs/STATUS.md` rows R.11, and decision of 2026-12-04 |
| W3.1c Screen-rule draft written: primary score per cell is the year-over-year not-vegetated (SCL class 5) gain over the growing season, with a dark-plus-bare sensitivity (S-scr-1); the score works on blocks inside the cell (proposal 100 m, sensitivity 200 m); theta_screen is to be chosen on the 328 development areas only, fold 0 untouched; recall floor 0.9 as a proposal. Status of the draft: proposal, not pre-registered, nothing run, nothing fetched | done | orchestrator | empty | `docs/research/scan_screen_rule.md` (status line and sections 3, 4); `docs/STATUS.md` rows R.17 |
| W3.1d Draft corrected on two facts: the `ee_r1` stores hold clear-pixel counts only, so calibration needs a one-off platform-matched SCL-only read; and a cell-level not-vegetated fraction cannot see a 10 ha site inside a 20 km cell, so the score works on blocks from the same reads | done | orchestrator | empty | `docs/STATUS.md` row R.18; `docs/research/scan_screen_rule.md` sections 2 and 3 |

### W3.2 Author decisions on the draft

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W3.2a theta_screen and the recall floor (0.9 is a proposal) | blocked_waiting_author | author | calibration output for theta (W3.4a); the recall floor is a direct choice | `docs/research/scan_screen_rule.md` Section 5, item 1 |
| W3.2b Block size (100 m is a proposal; 200 m the sensitivity) | blocked_waiting_author | author | empty | `docs/research/scan_screen_rule.md` Section 5, item 2 |
| W3.2c Growing-season window (April to September is a proposal) | blocked_waiting_author | author | empty | `docs/research/scan_screen_rule.md` Section 5, item 3 |
| W3.2d n_valid floor: the A5 count or the Cloud Score+ count (both exist in the stores) | blocked_waiting_author | author | empty | `docs/research/scan_screen_rule.md` Section 5, item 4 |
| W3.2e Whether stage 2 also reads the flagged cells' orthophotos where states are open (Track B; the draft leaves Track B out of stage 2) | blocked_waiting_author | author | empty | `docs/research/scan_screen_rule.md` Section 5, item 6 |

### W3.3 Calibration fetch

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W3.3a One-off SCL-only Planetary Computer read of the 410 queue areas at 20 m, two growing seasons, order 1 to 3 GB (planned through the counting proxy, logged in `results/imagery/quota_log.csv`); label-free; waits for the author's go under the quota rule, and the calibration needs the ai_v3 labels with their dated events | blocked_waiting_author | imagery-engineer | the author's go (quota rule); the ai_v3 labels (W1.5a) | `docs/research/scan_screen_rule.md` sections 2, 4 and Section 5 item 5; `docs/STATUS.md` row R.18 |

### W3.4 Calibration and the choice of theta_screen

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W3.4a Compute the block-level score for every sub-window of the 328 development areas; choose theta_screen as the smallest value whose block-level recall of labelled construction years is at least 0.9 on the development positives; report the flagged share on the development negatives and the agricultural false positives among them | open | imagery-engineer (scan work; the draft itself was written by the orchestrator, `docs/STATUS.md` rows R.17, R.18) | the calibration fetch (W3.3a) and the ai_v3 labels (W1.5a) | `docs/research/scan_screen_rule.md` Section 4, items 1 and 2; `docs/RESUME.md` per-agent table (imagery-engineer: run the option the author chooses) |
| W3.4b Bound-check f: scale the development flagged share to the national grid and compare with the budget line (f below about 0.041 on the Saarland anchor or 0.028 on the Bremen anchor, planning); if it exceeds the line, raise theta_screen and report the recall loss; the author decides the trade-off before the national run | open | imagery-engineer (measurement); author (trade-off decision) | W3.4a | `docs/research/scan_screen_rule.md` Section 4, item 3; `docs/research/scan_design_options.md`, option D (budget lines) |

### W3.5 Pre-registration

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W3.5a Pre-register theta_screen, the recall, the development flagged fraction and the rule text in plan Section 13 before stage 1 runs (Section 13 is append-only, hash appended) | open | orchestrator | W3.4a, W3.4b and the author decisions (W3.2) | `docs/research/scan_screen_rule.md` Section 4, item 4; `docs/decisions_pending.md`, "Decided 2026-12-04 (team)", item 1 |

### W3.6 Stage 1 national SCL pre-screen

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W3.6a Run stage 1: national SCL-only pre-screen over the 20 km candidate grid, 12 months, on Planetary Computer (projected 18.59 GB and 2.5 h, planning, inside the 50 GB rule; the Sentinel Hub alternative projects 50,081 processing units against the 9,500 monthly cap, so the measured route is Planetary Computer) | open | imagery-engineer | pre-registration (W3.5a) and the author's Phase 4 approval (W2.6c) | `docs/decisions_pending.md`, "Decided 2026-12-04 (team)", item 1; `docs/research/scan_design_options.md`, option D stage 1; `docs/research/scan_screen_rule.md` Section 1 |

### W3.7 Measured flagged fraction f and the stage 2 decision

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W3.7a Deliver the measured flagged fraction f of cells (a measurement, not a planning variable; today no screen rule and no measured f exist) | open | imagery-engineer | the stage 1 run (W3.6a) | `docs/research/scan_screen_rule.md` Section 1; `docs/decisions_pending.md`, "Decided 2026-12-04 (team)", item 1 |
| W3.7b Stage 2 decision: the four-band read of the flagged cells, decided only after f is measured, within the caps or with an explicit author budget exception (stage 2 alone fits the 50 GB rule only if f is below about 0.028 on the Bremen anchor or 0.041 on the Saarland anchor, planning; f = 0.05 already projects 61.32 GB on the cheaper anchor) | blocked_waiting_author | author | f measured (W3.7a) | `docs/decisions_pending.md`, "Decided 2026-12-04 (team)", item 1; `docs/research/scan_design_options.md`, option D stage 2 |

## W4 Phase 5 after approval

Context: Phase 5 preparation is done (scenario machinery with the plan 7.5 uncertainty layer, SC1 to
SC12; national scan planner with measured anchors; `docs/STATUS.md` rows 5P.1 to 5P.10). Phase 5
starts only after the author approves Phase 4 (`docs/runbook_ai_v3_phase4.md` Section 9.3).

### W4.1 Discovery scans

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W4.1a Track A national discovery scan, complete within budget (staged option D: stage 1 per W3.6a, stage 2 if decided per W3.7b) | open | imagery-engineer | W3 (screen rule chain) and the author's Phase 4 approval (W2.6c) | `KICKOFF.md` Section 7, Phase 5 acceptance; `docs/PLAN_AND_CHECKLIST.md` section 5; `docs/decisions_pending.md`, "Decided 2026-12-04 (team)", item 1 |
| W4.1b Track B regional scan; each scan, Track A and Track B, gets a sample validated against DOP and the author's labels, with false-positive rates; pilot states (option C) may complement the staged start; the Hessen question stays open for any later Track B scan (W7.1) | open | imagery-engineer (execution); author (design choices) | the author's Phase 4 approval (W2.6c); the stage 2 decision (W3.7b) | `KICKOFF.md` Section 7, Phase 5 acceptance; `docs/decisions_pending.md`, "Decided 2026-12-04 (team)", item 1 |

### W4.2 SC9 outputs into the timeline producer

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W4.2a The Phase 4 timeline producer writes the draw files, the posterior and pipeline tables with `block_id`, and the areas table that `bo.scenarios` expects (SC1, SC9); the scenario machinery refuses real runs until the Phase 4 duration draws exist | open | changepoint-statistician | the single run (W2.4a) | `docs/RESUME.md` per-agent table (changepoint-statistician); `docs/STATUS.md` row 5P.8 (open item: the producer must now write `block_id` and the areas table); `docs/PLAN_AND_CHECKLIST.md` section 5 |

### W4.3 Scenarios with the real duration draws and the H4 pipeline gap

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W4.3a Run the capacity scenarios on the real inputs (durations, recall curve, posteriors, areas, commitments; the real run refuses while naming all 8 missing inputs): construction stock U(t) with recall correction, the A14 footprint-to-capacity calibration, the 12 to 24 month operational-capacity Monte Carlo with 5/50/95 bands, and the plan 7.5 uncertainty layer with rho and the secondary outcomes (SC12) | open | changepoint-statistician | the Phase 4 duration draws (W4.2a) | `docs/RESUME.md` item 3 and per-agent table; `docs/STATUS.md` rows 5P.1, 5P.8, 5P.9; `KICKOFF.md` Section 7, Phase 5 acceptance (capacity scenarios with uncertainty bands) |
| W4.3b Quantify the H4 pipeline gap | open | changepoint-statistician | the scenarios (W4.3a) and the discovery scan (W4.1) | `KICKOFF.md` Section 7, Phase 5 acceptance; `docs/analysis_plan.md` Section 7.5; `docs/PLAN_AND_CHECKLIST.md` section 5 |

## W5 Phase 6 closure

Context: the pre-registered H5 link is executed (2026-11-30) on downloaded production controls; all
three spread metrics have 95 percent intervals spanning zero, so the write-up states that no
association beyond the shared trend was found (`docs/STATUS.md` row 6P.2; `docs/morning_inputs.md`
item 2.4). The Phase 6 figures are built (`docs/STATUS.md` row 6P.3).

### W5.1 Author review of the executed H5 link

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W5.1a The author reviews `results/market/association_note.md` and the figures (gas and carbon stay named confounders, R9) | blocked_waiting_author | author | the author's review | `docs/morning_inputs.md` item 2.4; `docs/STATUS.md` Phase 6 overview row ("author review pending") and row 6P.2; `docs/decisions_pending.md` item 7; `docs/RESUME.md` item 4 |

### W5.2 SMARD price licence review

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W5.2a Close the SMARD wholesale price licence review (running externally as HEDWIG) before any price-derived number is published; recheck before publication; it also gates price-derived figures on the website (W6.5a) | open | market-analyst (recheck); the review itself runs externally | the external legal review has not closed | `docs/morning_inputs.md` item 3; `docs/STATUS.md` rows 6P.1, 6P.2; `docs/PLAN_AND_CHECKLIST.md` section 6, item 4; `docs/RESUME.md` per-agent table (market-analyst) |

### W5.3 Optional country extension

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W5.3a The country extension is done only if the author asks for it | open | author | empty (author option) | `KICKOFF.md` Section 7, Phase 6 acceptance |

## W6 Phases 7 and 8

Context: both phases are not started (`docs/STATUS.md` Phase overview rows 7 and 8).

### W6.1 Phase 7 independent review

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W6.1a `red-team-reviewer` performs a full review of the repository and the paper | open | red-team-reviewer | the Phase 4 and 5 results (W2, W4) and the paper draft (W6.2a) | `KICKOFF.md` Section 7, Phase 7; `docs/STATUS.md` Phase overview row 7 |

### W6.2 Write-up

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W6.2a `writer` drafts the paper, the summary and the README in `docs/paper/`; `figure-maker` finalises the figures and image panels. Author order in every published artifact: Albert Israel first, Maximilian Böck second; the motivation paragraph stays a placeholder for the author; every number cites its results file in an HTML comment | open | writer (figures: figure-maker) | the results (W2, W4) and the author's go | `KICKOFF.md` Section 7, Phase 7 and Section 8; `docs/workflow/claude-agents/writer.md`; `docs/STATUS.md` decision of 2026-12-01; `docs/RESUME.md` per-agent table (writer, figure-maker, project-narrator) |
| W6.2b Phase 7 acceptance: every number in the text maps to a file; no blocking findings remain; the scope rule is confirmed for every published figure and table | open | red-team-reviewer (review); orchestrator (integration) | W6.1a, W6.2a | `KICKOFF.md` Section 7, Phase 7 acceptance |

### W6.3 Phase 8 polish

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W6.3a One-command rebuild: `make all` is already rebuilt as the Phase 8 one-command rebuild | done | orchestrator | empty | `docs/STATUS.md` row R.5; `KICKOFF.md` Section 7, Phase 8 |
| W6.3b Optional dashboard | open | orchestrator | the results (W2, W4) | `KICKOFF.md` Section 7, Phase 8 |
| W6.3c Repository hygiene: licence file, attribution, citation file, data card for the published benchmark in its allowed aggregated form; `CITATION.cff` exists and the author was asked to confirm name and email (contact details stay out until W6.5b) | open | orchestrator; author (confirmation) | the published artifacts (W6.2a) | `KICKOFF.md` Section 7, Phase 8; `docs/STATUS.md` rows R.4, R.6 |
| W6.3d Two CV bullet variants and a three-sentence project description, using only numbers that exist in `results/` | open | writer | the results (W2, W4) | `KICKOFF.md` Section 7, Phase 8; `docs/workflow/claude-agents/writer.md` |

### W6.4 Publication audit and push

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W6.4a Fresh publication audit before every push (no credential, no absolute local path, no per-site coordinate, nothing derived from the Mecklenburg-Vorpommern orthophotos); push only on the author's "push"; the last push was commit 767b487 on 2026-12-07; commits from the collaborator machine carry the MBB noreply identity | open (standing rule, repeats before every push) | orchestrator | empty | `docs/runbook_ai_v3_phase4.md` Section 10; `docs/RESUME.md` open decisions; `docs/morning_inputs.md` item 3; `docs/reviews/publication-audit.md`; `docs/STATUS.md` row R.6 |

### W6.5 Website filling and contact details

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W6.5a Fill the static skeleton in `website/` with results in Phase 7 and 8 (the skeleton and the progress subpage exist, placeholders name the future results files); the GitHub Pages switch is a later step; aggregates only, no per-site coordinates or MV data; price-derived figures stay off the page until the SMARD review closes (W5.2a) | open | orchestrator | the results (W2, W4); W5.2a for price-derived figures | `docs/decisions_pending.md`, "Decided 2026-12-04 (team)", item 2; `docs/STATUS.md` rows R.11, R.12, R.16; `docs/PLAN_AND_CHECKLIST.md` section 6, item 5 |
| W6.5b Contact details (email, ORCID) are filled in as the very last task before publication | open | author | deliberately last, by the decision of 2026-12-01 | `docs/STATUS.md` decision of 2026-12-01; `docs/morning_inputs.md` item 3; `docs/PLAN_AND_CHECKLIST.md` section 5 (Phase 7 item) |

## W7 Standing research gaps and author confirmations

### W7.1 Hessen DOP question

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W7.1a Whether Hessen belongs in a later Track B scan: its orthophoto is open and coded in `src/bo/imagery/dop.py` since 2026-11-19 (`docs/STATUS.md` row 2B.9) and it is costed in the menu (78 tiles, 103.99 GB on the Bremen anchor or 72.05 GB on the Saarland anchor, planning), but the brief's 12-state list omits it; the author decides | open | author | relevant once a Track B scan is scheduled (W4.1b) | `docs/decisions_pending.md`, "Decided 2026-12-04 (team)", item 1; `docs/research/scan_design_options.md`, option B and "What this menu does not decide"; `docs/PLAN_AND_CHECKLIST.md` section 6, item 1 |

### W7.2 S6 and S8 development sensitivities (quota)

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W7.2a S6 (alternative SCL rule; Cloud Score+ thresholds 10, 30, 50) and S8 (two-month S2 pooled-pixel medians) stay not run, by the author decision of 2026-11-20: the Earth Engine estimate was 32.96 EECU-h at batch cost and 98.86 at the logged x3 convention against a 15 EECU-h limit, and the Sentinel Hub alternative needs at least 39,347 PU, about four months of free quota; they are reported as not run (quota) in the Phase 4 report (W2.6b); S18 (second S1 orbit) was fetched | open (stays not run unless the author allocates quota) | author (decision); imagery-engineer (execution if run) | quota or an explicit author decision | `docs/decisions_pending.md` (S6 and S8 item, and item 8); `docs/STATUS.md` rows 2A.30, 2A.31; `docs/RESUME.md` per-agent table (imagery-engineer) |

### W7.3 Author confirmations of decisions taken under delegation

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W7.3a Confirm or reverse P1 and P4, the timeline criteria changed after the synthetic diagnostics were seen (the P1 tolerance has 0.005 to spare; the author is asked to confirm P1 and P4 explicitly in the Phase 4 report) | blocked_waiting_author | author | the Phase 4 report (W2.6b) | `docs/morning_inputs.md` item 2.1; `docs/analysis_plan.md` Section 13, entry of 2026-11-19 (P1 disclosure and companion criterion) |
| W7.3b Confirm the label mapping: construction counts from the structures month; uncertain months stay unknown; pass 2 is the evaluation truth | blocked_waiting_author | author | empty | `docs/morning_inputs.md` item 2.2; `docs/decisions_pending.md` item 3 (label mapping) |
| W7.3c Confirm Phases 1 and 2 as approved | blocked_waiting_author | author | empty | `docs/morning_inputs.md` item 2.3; `docs/decisions_pending.md` (Phases 1 and 2 approval) |

### W7.4 Fresh-clone test rule

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W7.4a Confirm the rule that tests needing produced data skip with a reason naming the file and the producing stage, so `make test-all` passes after clone and `uv sync --frozen` (no assertion weakened) | blocked_waiting_author | author | empty | `docs/morning_inputs.md` item 3; `docs/RESUME.md` open decisions; `docs/STATUS.md` decision of 2026-11-30 |

### W7.5 CLAUDE.md make-test question

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W7.5a Whether CLAUDE.md changes "make test" to "make test-all" before phase reports (CLAUDE.md is edited only with the author's say) | blocked_waiting_author | author | empty | `docs/morning_inputs.md` item 3; `docs/RESUME.md` open decisions and standing rules |

### W7.6 S2 pilot chips after the December Sentinel Hub reset (conflicting statements)

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W7.6a The two planning documents disagree: `docs/decisions_pending.md` records under the author's delegation that the S2 pilot chips follow after the December Sentinel Hub reset, while `docs/RESUME.md` says the S2 pilot chips stay cancelled (`docs/STATUS.md` row 3.5f, decision of 2026-11-19) and the Sentinel Hub pilot stores stay as a cross-check. An explicit call is needed before any December Sentinel Hub use | open | orchestrator (call); author (quota owner) | the conflicting entries; December Sentinel Hub quota is reserved | `docs/decisions_pending.md` (Phases 1 and 2 approval paragraph); `docs/RESUME.md` item 3; `docs/STATUS.md` row 3.5f and decision of 2026-11-30 |

## W8 The model track: deep learning and PV (December 2026, started by the author's decision of 2026-12-10)

This section records the work that happened after the tree was written. Statuses trace to the files named.
Fold 0 is never loaded by any development run; the one fold-0 scoring is the registered D8r one-shot.

| Subtask | Status | Owner | Blocked on | Source |
|---|---|---|---|---|
| W8.1 Plan, protocol and environment (torch 2.15.0, MPS) | done | orchestrator | empty | `docs/dl_plan.md` tasks D1 to D3; `docs/dl_eval_protocol.md` |
| W8.2 Tensor cache, transformer, training, evaluation machinery | done | orchestrator | empty | `docs/dl_plan.md` tasks D4, D5; `src/bo/dl/{data,model,train}.py` |
| W8.3 Pretraining experiments (D6, D6b, pool fetch D7/D7b) | done: no gain at 10, 50 and 100 % of the labels, inconclusive +0.037 at 25 % | orchestrator | empty | `docs/dl_plan.md` tasks D6, D6b, D7; `results/dl/d8_contrasts.csv`; `results/dl/d7b_pool_summary.csv` |
| W8.4 Label efficiency and ablations (D8), cleanup and shortcut probe (D8c) | done: exploratory, review M1 to M3 recorded; best cue-only 0.455 against 0.678 | orchestrator | empty | `docs/dl_plan.md` tasks D8, D8c; `docs/reviews/dl-d8.md`; `results/dl/shortcut_probe.csv` |
| W8.5 Confirmatory comparison D8r against the tuned physics feature detector, pre-registered Section 16 | done: +0.027 at 100 % (-0.041 to 0.094), inconclusive; -0.017 at 25 % | orchestrator | empty | `docs/analysis_plan.md` Section 16; `results/dl/d8r_contrasts.csv` |
| W8.6 The one fold-0 scoring of the frozen D8r configuration (author go) | done: -0.038 at 100 % inconclusive, -0.124 at 25 % GB better; review valid; fold 0 spent for D8r | orchestrator | empty | `results/dl/fold0_runs.csv`, `d8r_fold0_contrasts.csv`; `docs/reviews/d8r-fold0-results.md` |
| W8.7 Monthly state head (D9) | stopped at the registered label gate: 34 dated starts and 33 completions against 40 and 40 | orchestrator | empty | `docs/dl_plan.md` task D9; `results/dl/d9_feasibility.csv` |
| W8.8 PV track pre-registration and build (PV1 to PV3) | done | orchestrator | empty | `docs/dl_plan.md` PV rows; `docs/analysis_plan.md` Section 17; `results/dl/pv_fold_counts.csv` |
| W8.9 PV Task A, Task B and leads (PV4), stop rule and leakage audit | done: stop fired (AP >= 0.99), audit clean, Task A exploratory; lead readings supported, L_R reported as a bound (at least 3.6 months), L_C 2.8 months (1.2 to 3.7) | orchestrator | empty | `results/dl/pv_meta.json`, `pv_dev_taskA_by_group.csv`, `pv_taskB_lead.csv`, `pv_lead_diagnostics.csv`; `docs/reviews/pv-leakage-audit.md`, `pv-results.md`, `pv-final.md` |
| W8.10 Write-up draft (D10) and closure review | done as draft; motivation paragraph waits for the author | orchestrator; author | author's motivation paragraph | `docs/paper/dl_writeup_draft.md`; `docs/reviews/dl-writeup.md`, `dl-pv-closure.md` |
| W8.11 PV fold-0 runner (check, requirements, manifest, run, finish, recover, release) | done and re-reviewed; dry run 2.6 h with fold 4 standing in | orchestrator | empty | `src/bo/dl/pv_fold0.py`; `docs/reviews/pv-fold0-code.md`; `docs/RESUME.md` update of 2026-12-13 |
| W8.12 January fetches and the PV fold-0 one-shot | blocked_waiting_author | author (go); orchestrator (run) | 2027-01-01 Earth Engine reset; author's three-step go; Section 13 entry for DV-PV1 (e) before the negatives; optional R2-m4 wording (both drafts in `docs/research/pv_fold0_prep_notes.md`) | `results/dl/pv_fold0_requirements.csv`; `results/dl/pv2_fetch_summary.csv`; `docs/analysis_plan.md` Section 17.5 |
| W8.13 Optional author timing labels on about 30 PV1 parks | blocked_waiting_author | author | empty | `docs/analysis_plan.md` Section 17.4; `docs/morning_inputs.md` item 0.5 |
| W8.14 Website rebuilt around the model track | done (commit b86cb60 on the backup branch, not pushed) | orchestrator | empty | `docs/dl-track.html`; `docs/STATUS.md` row R.43 |
