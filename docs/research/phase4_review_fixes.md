# Phase 4 preparation: fixes for the red-team review (detector, pipeline and market findings)

Written 2026-11-19 by the ml-engineer, in answer to `docs/reviews/phase-4-prep.md`. No label existed at any point
(`data/labels/` holds only its README). Findings M1, M2 and the timeline minors (m2; the `npmle.py`, A88 and
`decisions_pending.md` parts of m3) belong to the changepoint-statistician and are not touched here. STATUS rows
(m4) are the orchestrator's.

`docs/analysis_plan.md` is not edited. Section 6 below holds five Section 13 entries ready to paste. The code
refuses the real run until the first four are in Section 13 (`bo.models.sensitivities.REQUIRED_PLAN_ENTRIES`
matches their bold titles), so no rule introduced here can reach the labels before it is logged.

## 1. Blockers

**B1. A dry run can no longer write the freeze, or anything else, into `results/` or `figures/`.**
`phase4.guard_output` now runs first in `run`, before any label is read, and checks the output directory and the
freeze path (`freeze_path_of`).
* A dry run (synthetic inputs, or a label store other than `data/labels`) is refused if either path lies under
  `results/` or `figures/`. The default freeze path is `results/timeline/model_freeze.json`, so a dry run must pass
  its own.
* A run on the real labels must write to `results/models/` and the shared freeze, with `Phase4Settings()`
  unchanged. A real-label run into a temporary directory is refused too: it would look at fold 0 on the real
  labels outside the single run (`RealRunSettingsError`).
* Tests in `tests/test_phase4.py`:
  * `test_dry_run_with_default_freeze_path_is_refused` runs the fixture with `freeze_path=None` and an out_dir in
    tmp. It asserts `OutputLocationError`, that the freeze file did not appear and that nothing was computed.
  * `test_real_labels_only_in_the_registered_run`.

**B2. The lift test uses the registered cell level, from one source.**
* Source of truth: `design.cell_level(set, track)` returns 98.75 % (Bonferroni over 4) for the H1 primary cells
  and 95 % otherwise. The primary cells are Track A on `fold0_all` and Track B on `fold0_open_dop`
  (`design.H1_PRIMARY_SET`).
* Sensitivity and subset variants of a primary cell are named `<cell>__<variant>` and keep the cell's level, so
  that the plan 11 robustness check compares like with like.
* `evaluate_sets` passes this level to `floor_check` and to the largest-class `prf_table`. The decision table
  reads the level back from those rows. `phase4_precision_floor.csv` carries `level`.
* Tests: `test_floor_level_is_the_registered_cell_level` checks every floor and largest-class row against
  `design.cell_level`. `test_floor_check_level_changes_the_lift_bound` checks that the wider level lowers the
  lift bound.
* Power at the registered level. `uv run python -m bo.models.floor h1-level` writes
  `results/models/precision_floor_sim_h1_level.csv` (synthetic, design prevalence; `make precision-floor` now runs
  it as well).
  * AUC 0.8: the rule with the floor-constrained theta (`p_report_rule_with_dev_floor`) reports in 0.846 of runs
    for battery and 0.894 for PV. At 95 % the values are 0.866 and 0.935 (`precision_floor_sim.csv`). These are
    the B = 500 values. They are superseded by the B = 2,000 rerun in Section 9 (0.832 and 0.903; 0.860 and 0.928).
  * No signal: at most 0.002.

## 2. Major

**M3. The shared DOP is disclosed, and pass-1 truth is reported next to the primary.**
* `phase4_paired_track_difference.csv` gains the columns `population` and `truth`. It holds the pass-1-truth
  paired difference (`truth = pass1`) next to the primary (`pass2`).
* The decision table gains `track_a_pass1_truth`, `track_b_pass1_truth` and `recommendation_pass1_truth`
  (national monitoring), plus `evidence_pass1_truth` and `recommendation_pass1_truth` (small sites).
* Every row of the decision table carries a `note` naming the shared chip.
* Entry 3 below logs the limitation and the rule.

**M4. DOP coverage is reported, and a secondary comparison is run on targets that have a flight.**
* `_attach_strata` adds `has_dop_flight` (a usable DOP flight up to D_END) and `flight_date_known`.
* `phase4_dop_coverage.csv` gives the number of targets, targets with a flight and targets with a known flight
  date. It covers each evaluation set and technology, and the fold-0 open-DOP targets by federal state (aggregate
  counts only).
* New evaluation set `fold0_open_dop__with_dop_flight`, with its paired comparison (`population =
  with_dop_flight`) and decision-table columns `*_with_dop_flight`.
* Entry 3 pre-registers it as secondary.

**M5. The stop rule covers every fold-0 summary set, track and method.**
* `phase4.stop_rule` is now a tested function. It reads every fold-0 timeline summary set, both tracks and both
  methods, so Track A on the targets outside open-DOP states is included. It also reads every fold-0 recall set.
* Split and subset variants need n >= 10, so that one target cannot fire an audit (assumption M21). The pooled
  sets have no minimum.
* Test: `test_stop_rule_checks_track_a_on_all_of_fold0`.

**M6. The gate cannot be lowered, and the relabel agreement must exist first.**
* On the real labels the settings must equal `Phase4Settings()`, so `min_labels`, `n_boot`, the sensitivities and
  the grids cannot change. The label gate then uses `design.MIN_LABELLED_SITES`.
* The run then requires `results/labels/relabel_agreement.csv` (`bo.models.label_quality`, assumption M20). The
  file must be computed on the current pass-1 store: its `labels_sha256` must equal the SHA-256 of the sorted
  pass-1 label ids, so any later pass-1 label or relabel forces a recompute. It must also hold a `start_label`
  `share_within_1_month` row with relabel pairs.
* The plan 5 noise floor is implemented. Below 0.7, every H2 row of the technology carries `label_noise =
  limited by label noise` (`phase4_timeline_errors_summary.csv`, decision-table timing rows,
  `phase4_label_noise_floor.csv`).
* `main` refuses with exit code 2 before loading inputs.
* Open: the agreement table is not produced yet. `bo.labelling.agreement` still pairs the schema v2 columns
  `start_month` and `complete_month`. Its owner (labeling-tool-builder) must write the contract in the
  `label_quality` docstring.
* Tests: `test_real_run_needs_relabel_agreement_and_ready_sensitivities` (repository paths redirected to tmp;
  missing file, stale hash, then pending sensitivities; nothing written) and `test_label_noise_flag_in_h2_tables`.

**M7. Every pre-registered sensitivity that needs fold 0 runs inside the single fold-0 run.**
* `bo.models.sensitivities.REGISTER` lists each sensitivity with its handling. It is written to
  `phase4_sensitivity_register.csv`.
* Refits keep the frozen hyperparameters and window variant and change one factor (assumption M18). theta is
  reselected on development out-of-fold scores. Every refit and every reselected theta is a component of the one
  freeze.
* Detector variants: `onset_clear` (refit on clear-onset targets, scored against clear-onset pass-2 truth),
  `no_experimental` (F5, now on fold 0 as well), `isotonic` (M6, with fold-0 reliability tables and Brier),
  `variant_other` (M7, M13), `dop_area_only` (M11, with its own frozen DOP classifier), `plain_f1` (M10) and
  `detection_rule_k1`, `detection_rule_k3` (S22).
* Variants scored from the frozen models:
  * `pass1_truth`;
  * `floor_0.4`, `floor_0.6` (M10);
  * `contradiction_author` and `contradiction_classifier_{0.3,0.5,0.7}` (M9);
  * `flight_date_known` (M15) and `with_dop_flight` (M4);
  * `low_confidence_dropped` and `bracket_midpoint` (S4);
  * `size_threshold_5mw`, `size_threshold_10mw` (S11);
  * `s2_only_usable` (M4 assumption);
  * `seed_*` (S21; assumption M19: the fits are deterministic, tested, so the seed enters through the
    bootstrap);
  * 40, 80 and 160 m cells in `phase4_fp_per_1000km2.csv` (M12).
* Timeline variants: `no_dop_emission` (M16), `bracket_midpoint`, `low_confidence_dropped`, and S' (event
  `S_prime` against the struct bracket, S5 and plan 7.2).
* `phase4_sensitivity_h1.csv` gives, per sensitivity, track and technology, the floor status, the plan 7.1
  decision and `decision_unchanged` against the primary.
* Development only, because they need inputs that do not exist yet: S1, S2 with M3, S6, S7, S8, S18, F1, F2, F4,
  S9 and S10 (entry 1).
* Pending, the statistician's part: S3, S15, S16 (the grid {12, 24, 48, 96} has no middle value) and S17. The real
  run refuses while any of them is pending (`SensitivityNotReadyError`).
* Tests: `test_fold0_sensitivities_run_in_the_single_run`, `test_sensitivity_readiness_checks_section_13`,
  `test_detector_is_deterministic_across_seeds`.

**M8. The contradiction source is the author's answer, and a contradiction counts once.**
* `trackb.author_contradicted`: a target is contradicted if its pass-2 `dop_identity` is `contradicts` and its
  pass-2 truth for the technology over H is 0. The classifier version (`trackb.dop_contradicted`) is a
  sensitivity at 0.3, 0.5 and 0.7.
* `metrics._counts` now applies the same rule as `floor._one`. The contradiction overrides the truth, so a
  contradicted detection is one false positive. It is no longer also counted as a false negative.
* Under pass-2 truth the author source changes nothing, because a contradicted target is already negative there.
  The variant therefore matters on pass-1 truth, which is where KICKOFF 6.0 applies to Track A. Both truths are in
  `phase4_metrics_dop_contradiction.csv`, with `n_detections_contradicted`.
* Assumption M9 is rewritten. Entry 2 logs the change.
* Tests: `test_contradicted_detection_counts_once`, `test_author_contradiction_uses_the_pass2_answer`.

## 3. Minor findings in scope

* **m1.** Entry 2 cites `p_report_rule_with_dev_floor` (0.866 and 0.935), which is the column of the registered
  rule.
* **m3.**
  * `design.py` no longer says "binding once logged".
  * `phase4.decision_table` no longer says "Section 13 draft".
  * Assumption M1 now says CHOSEN (struct, unknown) and names the sensitivities.
* **m5.**
  * `h1_rule` returns "inconclusive (no interval)" when n < 10, not "not supported". It returns "evidence against"
    when an existing upper bound is below 0.8.
  * The two unregistered small-sites branches are logged in entry 4.
  * Test: `test_h1_rule_without_interval_is_inconclusive`.
* **m6.**
  * `_paired_timeline` raises `LeakageError` if the two sides hold different targets.
  * An event inside one side's series but outside the other's is counted in `n_unmatched_events` and is no longer
    dropped silently.
  * Test: `test_paired_timeline_refuses_different_targets`.
* **m7.**
  * `phase4_timeline_exclusions.csv` counts per track and technology the present, co-located,
    `registry_date_exposed`, `coord_coarse` and eligible targets (`timeline_hook.date_exclusions`).
  * Co-located targets are decoded and reported separately as sensitivity `colocated` (plan 2.6).
* **m8.** Timeline components are frozen with their own track. Test: `test_freeze_marks_timeline_track`.
* **m9.** Quarantined outputs of a real run go to `data/processed/models/quarantine_leakage_audit/`
  (`quarantine_dir`). Test: `test_quarantine_never_under_results`.
* **m10.**
  * `capacity_link.design` raises if a pre-registered control has a missing month. A zero-variance break dummy is
    still left out and named in `regressors`.
  * `spreads.monthly_summary` adds `n_days_in_series`, `n_calendar_days` and `is_partial_month`, and
    `monthly_panel` drops partial months.
  * `results/market/spreads_monthly.csv` was rebuilt from the cached daily tables with the same function. Every
    earlier column is unchanged; 2026-11 (15 of 30 days) is flagged on both bases.
  * The cap date is entry 5.
  * Assumption MK11. Tests in `tests/test_market.py`.
* **m11** (lint of `app/`) is outside the brief and is left to the orchestrator.

## 4. Assumptions added or changed (`docs/assumptions.md`)

* Changed: M1 and M9.
* New: M17 (cell level), M18 (one-factor refits), M19 (seed sensitivity), M20 (relabel prerequisite), M21 (stop
  rule scope), M22 (low confidence = 1) and MK11 (partial months).

## 5. Open problems

1. The relabel agreement producer for schema v3 does not exist, and the real run is blocked on it (M6).
2. S3, S15, S16 and S17 need timeline variants from the statistician. S16 also needs a definition of the "grid
   middle".
3. The development-only sensitivities of entry 1 have no code yet; they need the alternative fold, feature and
   site tables first.
4. The sensitivity variants raise the dry-run time of `tests/test_phase4.py` from about 101 s to about 193 s.
5. Pass 2 also trains the Track B DOP classifier. A classifier trained on pass-1 targets would remove the shared
   information from the Track B input itself. It is not pre-registered and is not run.

## 6. Section 13 entries, ready to paste

| Date | Section | Change | Reason | Results seen? |
|---|---|---|---|---|
| 2026-11-19 | 3.5, 5, 9, 11 | **Fold-0 sensitivity scope.** Every pre-registered sensitivity that needs fold-0 results is computed inside the single fold-0 run from components frozen before fold 0 (`bo.models.sensitivities.REGISTER`, written to `phase4_sensitivity_register.csv`): refits change one factor and keep the frozen hyperparameters and window variant, theta is reselected on development out-of-fold scores (clear onset of entry 2026-11-19 (a), F5, M6 isotonic, M7/M13 other variant, M11 area-only classifier, M10 plain F1 theta, S22 with k = 1 and 3); the others score the frozen models (pass-1 truth, M9, M10 floors 0.4 and 0.6, M12 cells 40 and 160 m, M15, S4 low confidence = 1 and bracket midpoint for H1 and H2, S5 S', S11 at 5 and 10 MW(p), M4 S2-only usable months, M16 without the DOP emission, S21 seeds SEED + 1 to SEED + 3 through the bootstrap because the fits are deterministic). A sensitivity of an H1 primary cell keeps the cell's interval level. S1, S2 (with M3), S6, S7, S8, S18, F1, F2, F4, S9 and S10 need another fold file, feature table or site table; they are run on the development folds out of fold only and never touch fold 0. S3, S15, S16 and S17 must be wired before the run, which refuses while any is pending. The plan 3.5 stop rule applies to every fold-0 summary set, track and method; split and subset variants need n >= 10. The run needs `results/labels/relabel_agreement.csv` computed on the current pass-1 label store (plan 5) and marks H2 rows "limited by label noise" below 0.7 | plan 9 runs fold 0 once, so a sensitivity computed later would be a second fold-0 run; review M5, M6, M7 (`docs/reviews/phase-4-prep.md`) | no (`data/labels/` holds no label file) |
| 2026-11-19 | 7.1, 10, KICKOFF 6.0 | **Precision-floor level and DOP contradiction counting.** (a) The lift test of the precision floor and the largest-class intervals use the level of the cell, 98.75 % for the four H1 primary cells (Track A on all of fold 0, Track B on the fold-0 open-DOP targets) and 95 % otherwise, from one function (`design.cell_level`). The 2026-11-19 floor entry quoted 0.845 and 0.926 from the plain-theta column; the registered rule (floor-constrained theta) passes a detector with AUC 0.8 in 0.866 (battery) and 0.935 (PV) of runs at 95 % (`results/models/precision_floor_sim.csv`, `p_report_rule_with_dev_floor`) and in 0.846 and 0.894 at 98.75 %, with no-signal reporting at most 0.002 (`results/models/precision_floor_sim_h1_level.csv`). (b) The primary source of a DOP contradiction of a Track A detection (KICKOFF 6.0, assumption M9) is the author's pass-2 answer: `dop_identity` = contradicts and pass-2 truth 0 for the technology over H; the Track B classifier at 0.3, 0.5 and 0.7 is the sensitivity. A contradiction overrides the truth of the target, so a contradicted detection counts as one false positive, never as a true positive and not also as a false negative. Reported on pass-2 and pass-1 truth | the code ran the floor at 95 % for every cell; the earlier contradiction used a detected quantity as truth and counted one error twice (review B2, M8, m1) | no (`data/labels/` holds no label file); synthetic floor simulation at 98.75 % seen |
| 2026-11-19 | 4.1, 7.1, 12, KICKOFF 6.0 | **Track B evidence that shares the DOP with the truth.** The primary evaluation truth (pass 2) was made after the author saw the DOP chip that the Track B classifier reads, and the classifier is trained on pass-2 targets, so the paired comparison is not independent of the Track B input and can favour Track B. The paired Track B minus Track A difference and every decision-table rule are therefore also reported on the pass-1 truth, next to the primary; a decision is called robust to this only if both truths give it. Secondary pre-registered comparison: the fold-0 open-DOP targets with at least one usable dated DOP flight up to 2026-10 (`fold0_open_dop__with_dop_flight`), with the number of targets with and without a flight per evaluation set and per state (`phase4_dop_coverage.csv`); M15 restricts it further to published flight dates | open-DOP states without a dated flight (Baden-Württemberg, Brandenburg, Schleswig-Holstein, Berlin, Bremen in `dop_chips_queue_round1_view.parquet`) give Track B an empty slot and dilute the comparison (review M3, M4) | no (`data/labels/` holds no label file) |
| 2026-11-19 | KICKOFF 6.0, 7.1 | **Decision-table branches outside the registered rule.** Small sites: if the paired interval shows no difference, Track A fails the floor and Track B passes it, the table reads "Track B (Track A below floor)"; if the paired interval cannot be estimated (n < 10 or fewer than 2 blocks), it reads "inconclusive (paired interval not estimable)". National monitoring: a largest-class interval that cannot be estimated gives "inconclusive (no interval)", never "not supported"; an existing adjusted upper bound below 0.8 gives "evidence against" (plan 7.1). Timing: no estimable interval gives "inconclusive" | the registered rule did not cover these cases (review m5) | no (`data/labels/` holds no label file) |
| 2026-11-19 | 7.6 | **Price cap date.** The cap change of 7.6 is dated by delivery day 2022-05-11 (trading day 2022-05-10), as in MK4 and `bo.market`; months the price series covers only in part (first and current month) are flagged and left out of the association, and a pre-registered control with a missing month stops the fit | the plan named the trading day and the code the delivery day; both agree with `docs/research/market_data.md` fact 32 (review m10) | no (no association has been fitted; the controls are not downloaded) |

## 7. Follow-up 2026-11-20: development-only sensitivities and m11

Written by the ml-engineer. `docs/analysis_plan.md` and `src/bo/models/sensitivities.py` are not edited.

* `bo.models.devsens` implements the eight development-only rows of `sensitivities.REGISTER` (S1; S2 with M3; S6;
  S7; S8; S18; F1, F2, F4; S9, S10). `devsens.dev_only` removes every fold-0 site of `blocks_v1` from every table
  before any target is built; fits, DOP slots, timeline populations, site tables and the S1 fold files are checked
  again. Test `tests/test_devsens.py::test_no_fold0_site_in_any_fit_or_output` records every site the detector, the
  DOP classifier and the timeline fit see and asserts that none is in fold 0.
* Protocol: assumptions M23 to M26. Outputs `results/models/devsens_{status,h1,h1_size,h1_delta,h2,h2_delta,
  fold_summary,reference_config}.csv` and `devsens_meta.json`; S1 fold files `data/processed/splits/
  devsens_blocks_{25km,100km,state}.parquet`. `make dev-features` builds the S7, F1, F2 and F4 tables from the
  cached `ee_r1` chips (development sites only); `make dev-sensitivities` runs everything. Not run on real data:
  `data/labels/` holds no label.
* S6 (SCL blacklist, CLD 10/30/50), S8 (two-month composites) and S18 (second orbit) need new composites or a second
  Sentinel-1 orbit in the chip store. The cached stores do not carry them (only `s2_clear_count_alt` counts). Until
  the imagery engineer writes `data/processed/features/features_ee_r1__<variant>.parquet` in the allow-list schema,
  their status in `devsens_status.csv` is `input_missing`. That needs Earth Engine quota, so the author has to decide.
* `bo.features.site.FeatureConfig` gains `trail_window`, `trail_min_valid` and `keep_bright`. The defaults leave
  the primary table unchanged (tested).
* m11: `make lint` now checks `src tests app`. `make test` skips the long Phase 4 dry runs (marker `slow`, set in
  `tests/conftest.py` for tests using the `dry` or `dev_run` fixtures). `make test-all` runs the whole suite.

### Section 13 entry, ready to paste

| Date | Section | Change | Reason | Results seen? |
|---|---|---|---|---|
| 2026-11-20 | 4.1, 4.2, 11 | **Development-only sensitivity protocol.** S1 (blocks 25 km, 100 km, by state), S2 with M3 (hold-out 6 and 24 months), S6, S7, S8, S18, F1, F2, F4, S9 and S10 run in `bo.models.devsens` on development folds 1 to 4 only. Every fold-0 site of `blocks_v1` is removed from every input before targets are built. S1 re-blocks the development sites with the primary 2 km clusters kept atomic and balances them over four folds by the primary rule. Each variant changes one factor. It keeps the development-choice hyperparameters, window variant and timeline configuration (M23). theta of each development fold is selected under the precision floor on the other folds' out-of-fold scores. S2 fits up to DEV_END minus h and scores the h months ending DEV_END against the same protocol at 12 months (M26). S9 and S10 re-score the reference models with registry sites rebuilt at 100 m and 1,000 m (M25). Intervals and paired variant-minus-reference deltas use the block bootstrap over the primary 50 km blocks at 95 %. A variant whose input table does not exist is reported as `input_missing` | plan 9 runs fold 0 once, so these sensitivities cannot use it (entry "Fold-0 sensitivity scope") | no (`data/labels/` holds no label file) |

## 8. Follow-up 2026-11-20: timeline variants wired, S9/S10 tables on the real registry

* `phase4.timeline_variants` follows Section 3 of `docs/research/timeline_sensitivities.md`. For each track and
  technology it fits every variant of `bo.timeline.variants.VARIANTS` on the development fitting sites before the
  freeze: S3 (five variants), S15, S16 and S17. S16 is retuned with `tune_s16` on the development-fold objective.
* Each fit is a freeze component `timeline_<tech>_track<T>__<variant>`.
* Fold 0 is decoded once, after `guard_test_fold`. Track B uses the frozen primary DOP emission. The errors enter
  `phase4_timeline_errors_summary.csv` under `sensitivity = <variant>`.
* The register entries S3, S15, S16 and S17 are now `in_run`, so `sensitivities.pending()` is empty.
* Test: `tests/test_phase4.py::test_timeline_variants_run_in_the_single_fold0_run_from_frozen_components`. It
  checks that every fit ran before the freeze file existed and every decode after it. The dry fixture uses 2 of
  the 27 S16 grid points, for speed only.
* `make dev-registry` (`devsens registry-check`) rebuilt the registry sites from the real `registry_units.parquet`.
  No labels or models are used, and only aggregates are written, to `results/registry/devsens_registry_grouping.csv`.
  The 300 m rebuild reproduces the primary 1,241 battery and 5,790 PV sites, with 0 queue-item size changes.

## 9. Round-2 review fixes (2026-11-20): n1, n2, n4, n5, n10, n11; text parts of m3 and n9

Answer to `docs/reviews/phase-4-prep-r2.md`, by the ml-engineer. n3 (imagery) and n8 (statistician) are not
touched. `docs/analysis_plan.md` is not edited. Section 13 is append-only, so the corrections below are new rows.

* **n1.** `relabel_agreement` writes `n_blind_pairs` and `min_pairs` on every row.
  * `label_quality.load_agreement` refuses a table whose pooled rows rest on fewer than `MIN_BLIND_PAIRS` (30)
    pairs, or that was built with a lower minimum. That constant is the only source of the value.
  * A table built below 30 may not be written under `results/`. The CLI flag `--min-pairs` and the Makefile
    `MIN_PAIRS` are removed.
  * Tests: `test_phase4_gate_refuses_a_table_below_the_registered_minimum`, and the real-run test refuses tables
    with 10 pairs or a minimum of 10. M20 is updated.
* **n2.** Five changes:
  * Content guard. A dry run whose label store shares any label id with `data/labels` is refused, wherever the
    copy sits (`CopiedLabelStoreError`).
  * Run log. Every attempt appends `started`, `freeze_written`, `fold0_scoring` and then `completed`, `stopped`,
    `refused` or `failed` to the append-only `results/timeline/fold0_runs.csv`. Dry runs log to their own out_dir.
  * Existing freeze. `run` and `main` refuse when a freeze already exists.
  * Recovery. `--recover --reason TEXT` (`recover_freeze`) works only after a `failed` attempt. It renames the
    freeze to `model_freeze.failed_<attempt>.json` and logs a `recovery` row. That row says whether fold 0 had
    been scored. Nothing is ever deleted.
  * Rehearsal. `--rehearse` (`rehearsal_inputs`) runs the whole path on the real labels with the primary fold 0
    removed and development fold 4 standing in. Outputs and its own freeze go under `data/processed/models/rehearsal/`.
  * Tests: `test_copied_real_label_store_is_refused_wherever_it_sits`,
    `test_crash_after_freeze_is_logged_and_recovered_without_deletion` and
    `test_rehearsal_drops_fold0_and_writes_only_under_processed`.
* **n5.** The H1 sensitivity rows of the M9 contradiction variants are now also built on the pass-1 truth
  (`contradiction_<source>_pass1truth`).
  * These rows are compared with the `pass1_truth` row (column `reference`).
  * The pass-2 `contradiction_author` row carries the note "identical to the primary by construction".
  * Test: `test_contradiction_sensitivity_is_judged_on_pass1_truth`.
* **n10.** The floor simulations now use B = 2,000 (`floor.simulate` default `design.N_BOOT`). The rerun used
  `make precision-floor`. Where the numbers are cited, they are updated in `docs/research/precision_floor.md` and
  Section 1 above. At AUC 0.8 and the design prevalence, `p_report_rule_with_dev_floor` is:
  * 95 %: 0.860 for battery and 0.928 for PV (B = 500 gave 0.866 and 0.935);
  * 98.75 %: 0.832 for battery and 0.903 for PV (0.846 and 0.894);
  * plain rule at 95 %: 0.848 and 0.923 (0.845 and 0.926);
  * no signal: at most 0.001 at the design prevalence and at most 0.007 over all prevalence cells (was "at or
    below 0.5 %").
  * Files: `results/models/precision_floor_sim.csv` and `results/models/precision_floor_sim_h1_level.csv`
    (column `n_boot` = 2000).
* **n11.** The decision table now has `robust_to_shared_dop`: the pass-2 and pass-1 recommendations agree. It is
  empty where a row has no pass-1 column. Test: `test_decision_table_flags_robustness_to_the_shared_dop`.
* **m3, n9.** Stale text is fixed in four places:
  * `docs/decisions_pending.md` header;
  * `docs/research/timeline_sensitivities.md` Section 3 (now: wired, `in_run`);
  * the `sensitivities.py` docstring ("logged", not "drafted");
  * assumption M9 (logged in Section 13).

### Section 13 entries, ready to paste

| Date | Section | Change | Reason | Results seen? |
|---|---|---|---|---|
| 2026-11-20 | 4.1, 12, KICKOFF 6.0 | **Correction: DOP dates of Berlin and Bremen.** The row of 2026-11-19 "Track B evidence that shares the DOP with the truth" lists Berlin and Bremen among open-DOP states without a dated flight. That is wrong. Their 11 queue chips (Berlin 6, Bremen 5) carry a year edition (2024 and 2023; `dop_chips_queue_round1_view.parquet`, `date_type` = year_edition). Corrected rule: a year-only edition gives no flight month. `dopclf.flight_month` reads only the flight date and the production date. These chips therefore never enter the Track B slot or the DOP emission, and their targets count as without a usable dated flight in `phase4_dop_coverage.csv` and `fold0_open_dop__with_dop_flight`. Of the states the earlier row named, Baden-Württemberg, Brandenburg and Schleswig-Holstein have no date at all; Berlin and Bremen have a year edition only. The exclusion is the registered rule. No month rule for year editions is run | the earlier row misstated the coverage (review r2 n4) | no (`data/labels/` holds no label file) |
| 2026-11-20 | 7.1, 10 | **Correction: precision-floor simulation at B = 2,000.** The rows of 2026-11-19 "Precision floor" and "Precision-floor level and DOP contradiction counting" quote a simulation with B = 500. Rerun with the B of the real run (2,000), at AUC 0.8 and the design prevalence: the registered rule (floor-constrained theta) reports in 0.860 (battery) and 0.928 (PV) of runs at 95 % and in 0.832 and 0.903 at 98.75 %; the plain-theta rule in 0.848 and 0.923 at 95 %; a no-signal detector in at most 0.001 at the design prevalence and at most 0.007 in any prevalence cell (`results/models/precision_floor_sim.csv`, `results/models/precision_floor_sim_h1_level.csv`). The rule is unchanged | the probabilities depend on bootstrap tail quantiles (review r2 n10) | synthetic simulation only, seen before logging |
| 2026-11-20 | 5, 9 | **Relabel minimum, single-run log, rehearsal and recovery.** (a) The Phase 4 gate refuses a relabel agreement table built with fewer than 30 blind pairs or with a lower minimum (`relabel_agreement.MIN_BLIND_PAIRS`). (b) Fold 0 is scored on the real labels only in the registered run. Any label store that shares a label id with `data/labels` counts as the real store. (c) Every attempt is appended to `results/timeline/fold0_runs.csv`: started, freeze written, fold-0 scoring, then completed, stopped, refused or failed. (d) Before the real run, the whole code path is rehearsed on the real labels without fold 0, with development fold 4 standing in, under `data/processed/models/rehearsal/`. (e) Recovery after a failed attempt: the freeze is renamed, never deleted, and a recovery row with the reason is logged. If fold 0 had been scored, the next run is a second fold-0 evaluation and is reported as such in a new Section 13 row. (f) The M9 contradiction sensitivity is judged on the pass-1 truth against the pass-1 primary. On the pass-2 truth the author-sourced variant is identical to the primary by construction. (g) A KICKOFF 6.0 decision counts as robust to the shared DOP only where `robust_to_shared_dop` is true | review r2 n1, n2, n5, n11 | no (`data/labels/` holds no label file) |

## 10. Round-3 review fixes (2026-11-20): n12 to n17

Answer to `docs/reviews/phase-4-prep-r3.md`, by the ml-engineer. `docs/analysis_plan.md` is not edited.

* **n12.** The suite no longer writes to the registered run log.
  * `test_real_labels_only_in_the_registered_run` and `test_make_target_refuses_without_labels` now redirect
    `paths.RESULTS` and the shared freeze to tmp, as the copied-store test does.
  * An autouse fixture in `tests/conftest.py` fails any test that changes the existence or content of
    `results/timeline/fold0_runs.csv`. The path is fixed from the repository root, so redirecting `paths.RESULTS`
    does not hide a write.
  * The old file held 7 attempts written by tests: `started` then `refused` (`InsufficientLabelsError`), labels
    hash of the empty store. Its rows are unchanged; the file was renamed to
    `results/timeline/fold0_runs_test_artefacts_2026-11-20.csv`, with a note next to it
    (`fold0_runs_test_artefacts_2026-11-20.README.md`). The registered log starts empty.
* **n13.** `docs/research/precision_floor.md` Section 2 now states B = 2,000.
* **n14.** Refusals before `started` are logged as `refused` rows in the shared log, but only when the attempt
  concerns the real labels. Four cases:
  * the real store (guard, settings, location, existing freeze);
  * a copy of it (`copied_store`);
  * a rehearsal;
  * `main`'s own gate and freeze refusals.

  A refused dry run on other labels writes nothing.
* **n15.** The copied-store guard now has three tests:
  * label ids;
  * a SHA-256 of each row's answers without ids or timestamps (`label_content_keys`), which catches a store
    rebuilt from the real answers with new ids;
  * for a non-synthetic dry run, any primary fold-0 site in its features or splits.
* **n16.** `recover_freeze(..., unterminated=True)` (CLI `--recover --unterminated --reason ...`) recovers an
  attempt with no terminal event after a hard kill. The operator first makes sure no run is alive.
  * The recovery row names the attempt as unterminated and keeps the disclosure of a second fold-0 evaluation.
  * Without the flag, such an attempt is refused. A `recovery` event counts as terminal, so one attempt is never
    recovered twice.
  * Test: `test_hard_kill_after_freeze_needs_the_explicit_unterminated_recovery`.
* **n17.** `test_rehearsal_runs_end_to_end_without_fold0` runs `run(rehearsal_inputs(fixture), ...)` on the
  synthetic fixture, with `paths.PROCESSED` and `paths.RESULTS` redirected. The labels of fold-0 items are
  present and their features absent. It asserts:
  * the run completes;
  * outputs and the freeze stay under the rehearsal dir;
  * the log holds `rehearsal` rows only, ending `completed`;
  * no output cell holds a fold-0 site id.

  `--rehearse` passes the relabel agreement table when it exists.
  * The test found a bug the dry runs could not reach. The Track B out-of-fold loop (`phase4._oof`) failed on an
    empty development fold, which the rehearsal produces when it moves fold 4 to the test slot. Empty folds are
    now skipped, as the Track A path already did.

### Section 13 entry, ready to paste

| Date | Section | Change | Reason | Results seen? |
|---|---|---|---|---|
| 2026-11-20 | 5, 9 | **Run log scope and recovery after a hard kill.** Amends (c) to (e) of the row "Relabel minimum, single-run log, rehearsal and recovery". (c) The run log records every attempt on the real labels: the real store, any store sharing a label id or a label answer with it, and the rehearsal. That includes attempts refused before they start (guard, settings, location, existing freeze, gate). Dry runs on other labels are not logged there. (d) A rehearsal appends `rehearsal` rows to `results/timeline/fold0_runs.csv`. These rows are its only write under `results/`. (e) Recovery also covers an attempt without a terminal event (hard kill after the freeze), but only with the explicit `--unterminated` flag, after the operator has made sure no run is alive. The freeze is renamed, never deleted. The logged row names the attempt as unterminated, and the fold-0 disclosure rule is unchanged. The rows in `results/timeline/fold0_runs_test_artefacts_2026-11-20.csv` were written by the test suite before any label existed (7 attempts, all `refused`, empty-store labels hash). They are not attempts of the registered run | review r3 n12, n14, n16, n17 | no (`data/labels/` holds no label file) |

## 11. Model-assisted labels for the development folds (2026-11-20)

The ml-engineer's implementation of the last Section 13 row of `docs/analysis_plan.md`. Nothing under
`src/bo/labelling/` or `app/` was edited. The label source comes from the schema v4 column `label_source` of
`bo.labelling.labels`.

* `bo.models.label_sources.assemble` returns, per track, the model labeller's (`ai_v1`) labels for development
  items and the author's labels for fold-0 items. The model's fold-0 labels are never loaded. `assert_sources`
  checks the table again. Training, tuning, theta, the DOP classifier and every freeze component therefore see
  model labels only on folds 1 to 4. Every fold-0 metric, the paired comparison and the KICKOFF 6.0 table see
  author labels only.
* Every table with an evaluation `set` carries `truth_source`. Development sets read "model labels (ai_v1):
  training targets, not evaluation truth". `devsens_*` tables carry the same column.
* New gate (`label_sources.check_gate`), replacing the 300-label gate:
  * every fold-0 item has an author pass-1 label, and pass 2 where a DOP chip exists;
  * every development item has the same from the model labeller;
  * the author's self-relabel table exists on the current store, with no minimum;
  * `results/labels/model_author_agreement.csv` (same contract as `relabel_agreement.csv`) has at least 30 pairs
    (`n_blind_pairs`) on the current store.

  `Phase4Settings.min_labels` is removed.
* Part (e): the in-run sensitivity `train_high_confidence` refits detectors and timelines on development items
  whose model label has item confidence 3 (assumption M27). It keeps the frozen hyperparameters and timeline
  configuration, reselects theta, is frozen, and scores fold 0 against author labels. It is registered in
  `sensitivities.REGISTER`.
* Tests:
  * `test_gate_needs_author_fold0_and_model_development_labels`;
  * `test_assembled_labels_take_fold0_from_the_author_only`;
  * `test_model_fold0_labels_never_reach_a_fit_threshold_or_freeze`: two stores that differ only in deliberately
    wrong model labels on fold 0 give identical freeze components, thresholds and fold-0 metrics;
  * `test_high_confidence_training_sensitivity_runs_in_the_single_run`.
* The rehearsal (`--rehearse`) reads model labels only. The stand-in fold 4 keeps its model labels as stand-in
  truth, and its tables say so. No author label is read, so the rehearsal never sees fold-0 truth.
* Open, for the labeling-tool-builder:
  * `relabel_agreement.compute_agreement` and `run` still refuse below 30 pairs. Part (d) wants the author's
    self-relabel table with no minimum, and at a share of 0.25 of 82 items that is about 20 pairs, so the builder
    cannot yet write the table the gate now accepts.
  * Nothing produces `model_author_agreement.csv` yet.

## 12. Blank DOP chips count as no DOP (2026-11-24)

The ml-engineer's follow-up to the blank-DOP fix. `src/bo/labelling/`, `app/` and `docs/analysis_plan.md` are not
edited.

* One definition of a usable DOP chip: `bo.labelling.chipview.dop_usable`. `load_real_inputs` passes it as
  `Phase4Inputs.dop_usable`, and `phase4.dop_usability` applies it. The labelling side reports 5 unusable chips of
  391: L1-0193, L1-0195, L1-0401, L1-0406, and L1-0143 in Mecklenburg-Vorpommern. Those counts come from the
  labelling owner and were not recomputed here.
* Gate: pass 2 is required only for items whose chip is usable (`label_sources.check_gate`, fed by `dop_usability`).
* Pass-2 (`dop_review`) rows of any labeller for an item whose chip is not usable are ignored at read time
  (`targets.primary_labels(unusable_dop=...)`). The store stays append-only.
  * Track B falls back to pass 1, flagged `label_pass_used = pre_dop`.
  * The item has no `dop_identity`, so it cannot be an author-sourced DOP contradiction.
  * Track A targets are unchanged.
* Unusable chips are also removed from the Track B DOP slot input (`dop_images`). Development sensitivities
  (`devsens`) apply the same rule.
* Report: `phase4_trackb_label_pass.csv` gives, for fold 0 (author) and the development folds (model):
  * pass 2 used;
  * pass-1 fallback without a usable DOP;
  * pass-2 rows ignored because the chip is unusable.

  `phase4_meta.json` adds `n_dop_chips_unusable`.
* `label_sources.source_of` now accepts other model labellers (for example `ai_v2`) through the `label_source`
  column. Only `ai_v1` labels are training targets. An `ai_v1` row marked `author` stops the run.
* Tests: `test_gate_needs_pass2_only_where_the_dop_chip_is_usable` and
  `test_pass2_rows_of_unusable_chips_are_ignored_and_counted`. The second includes an `ai_v2` pass-2 row on a blank
  fold-0 chip.

### Section 13 entry, ready to paste

| Date | Section | Change | Reason | Results seen? |
|---|---|---|---|---|
| 2026-11-24 | 4.1, 5, 6.3, KICKOFF 6.0 | **Blank DOP chips count as no DOP.** A DOP chip is usable only if `bo.labelling.chipview.dop_usable` is true. That is the one definition shared by the app, the panel exporter and Phase 4. An item whose chip is not usable is treated as an item without a DOP. (a) The Phase 4 gate requires pass 2 only where the chip is usable. (b) Pass-2 rows of any labeller for such an item are ignored when labels are read; the store is append-only and keeps them. Track B targets and the evaluation truth fall back to pass 1, flagged `pre_dop`, and the item carries no DOP identity answer. (c) The chip enters neither the Track B DOP slot nor the DOP emission. (d) `phase4_trackb_label_pass.csv` counts, for fold 0 and the development folds, the items using pass 2, the pass-1 fallbacks and the ignored pass-2 rows. At the time of writing the labelling side reports 5 unusable chips of 391 (L1-0193, L1-0195, L1-0401, L1-0406, L1-0143) | a blank chip shows nothing, so a pass-2 answer given on it carries no DOP information and must not count as DOP-informed truth | no (no fold-0 metric computed) |
