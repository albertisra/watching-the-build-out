# Red-team review: Phase 4 preparation (2026-11-19)

Reviewer: red-team-reviewer. Inputs: the files named in the brief, `KICKOFF.md` (Sections 3, 6.0, 7) and `CLAUDE.md`. I did not see the builders' reasoning. I changed no code. Severities: **blocker** (fix before `make phase4` runs on real labels, because fold 0 runs once and the freeze is write-once), **major** (fix or disclose before the Phase 4 report), **minor**.

## What I verified independently

* **Freeze hash.** I rebuilt the frozen text by deleting every `| 2026-11-19 |` row from Section 13 of `docs/analysis_plan.md`. Its SHA-256 is `1b3782f1...c227b0383f`, which equals `results/timeline/analysis_plan_v1_sha256.txt`. Deleting only the last three rows gives `425e02d9...`, deleting none gives `ebd50bd6...`; both equal the rows of `results/timeline/analysis_plan_deviation_hashes.csv`. **Only Section 13 changed since the freeze.**
* **Labels.** `data/labels/` holds only `README.md`. There are no `phase4_*` files in `results/models/`, and `results/timeline/model_freeze.json` does not exist.
* **Fold file** (`data/processed/splits/blocks_v1.parquet`, SHA-256 `faaec0ba...`, matching `results/timeline/split_v1_summary.csv`). It has 410 unique queue ids. No block or cluster spans two folds. The closest pair of sites in different folds is 3,407 m apart, against 640 m chips, so no chips overlap across folds.
* **MV.** `data/processed/features/dop_image_features.parquet` (263 rows) holds no Mecklenburg-Vorpommern item. `open_dop_states()` excludes MV, Hamburg and Saarland. No result file carries MV-DOP-derived values; MV appears only in queue counts derived from the registry (`results/labels/queue_round1_summary.csv`).
* **Coordinates.** No CSV under `results/` has a lat, lon, x, y or geometry column.
* **Circularity.** Model inputs pass `guards.assert_model_inputs`, which applies the allow-list, the plan 3.2 deny patterns, `registry_columns()` and the label-metadata deny-list. `load_real_inputs` reads capacity only (`gross_kw`, `net_kw`, `usable_kwh`) and joins it only in `_attach_strata`. No registry date is read anywhere in `phase4.py`. Track A targets, the threshold and the timeline use pass 1 only (`TRACK_LABEL_PASS["A"]`; `TRACK_PASSES` refuses `post_dop` for A). The paired detector comparison raises if the two tracks hold different target sets (`phase4.py` 667-668).
* **Mapping constants.** `PRIMARY_MAPPING = {onset: struct, brackets: unknown}`, `TRACK_LABEL_PASS` and `date_metric_eligible` (`targets.py` 289-309) implement the label-mapping entry of Section 13 (plan line 380). With `unknown` brackets the months in [earliest, latest) are NaN and the month `latest` is 1, which is correct. `coord_coarse` is set from the dp1 and dp2 rows of `results/labels/queue_coarse_coordinates.csv` (`exposure.load_coarse_ids`), so L1-0138 is flagged and the dp3 items are not.
* **Numbers I recomputed**
  * `precision_floor_sim.csv`: no-signal reporting at most 0.005 under both variants. AUC 0.8 at the design prevalence: `p_report_rule` 0.845 and 0.926, `p_report_rule_with_dev_floor` 0.866 and 0.935. Lift-only reporting at no signal: 0.078 at prevalence 0.195.
  * `diag_npmle_support_summary.csv`: `registry_mix` truncation-aware has max abs bias/SE 2.49, 1.47 and 2.16 with 0 failing grid points; sup-error ratios are 0.511 and 0.483.
  * `diag_npmle_support_oracle.csv`: the largest gaps are 0.332, 0.843 and 1.930.
  * `diag_hmm_recovery.csv`: 0.79 against 0.885 Bayes at SNR 2 without gaps; 0.95 at SNR 3.
  * Market: 61,368 hours before the switch (2,557 × 24); 39,460 quarter-hours (411 × 96 + 4 for DST); 8 days of 23 h and 9 days of 25 h; 424 + 59 = 483 SMARD files, as in STATUS 6P.1.
  * Every number matches its cited file, apart from the items listed below.
* **Tests.** `make test`: 461 passed, 1 skipped, 4 xfailed, 2 warnings (128.7 s). `make lint` (`ruff check src tests`): all checks passed. `ruff check app` also passes.

## Findings

### Blockers

**B1. A dry run can write the write-once freeze into `results/`.**
* Evidence: `src/bo/models/phase4.py` 590-591 writes the freeze to `s.freeze_path or freeze.FREEZE_PATH`, which is `results/timeline/model_freeze.json`. `guard_output` (128-134) checks only `out_dir`. A run with `synthetic=True`, or with a temporary label store, and default settings therefore writes a freeze for a synthetic model into `results/timeline/`. `bo.timeline.guard.write_model_freeze` (guard.py 106-107) then refuses every later freeze, which locks the real run.
* The tests avoid this only because `_settings` passes `freeze_path=tmp` (`tests/test_phase4.py` 125).
* Fix:
  * In `run`, apply `guard_output` to the freeze path as well. A non-real run must not write the freeze anywhere under `paths.RESULTS`.
  * Add a test that runs the fixture with `freeze_path=None` and an out_dir in tmp, and asserts that `OutputLocationError` is raised and that no freeze file exists.

**B2. The precision-floor lift test runs at 95 % instead of the registered level of the cell.**
* Evidence: `floor.floor_check` defaults to `level=0.95` (`floor.py` 86), and `evaluate_sets` calls it without a level (`phase4.py` 369).
* The registered rule (plan Section 13, line 384, "level of the cell") is defined in `docs/research/precision_floor.md` line 80: "98.75 % for the four H1 primary cells, 95 % otherwise". The fold-0 technology × track cells on `fold0_all` (Track A) and `fold0_open_dop` (Track B) are the H1 primary cells, and the decision table depends on their floor status.
* Fix: pass `level=design.bonferroni_level(design.H1_PRIMARY_CELLS)` for those set and track pairs, and write the level into `phase4_precision_floor.csv`. Add a test.

### Major

**M1. The P1 recovery tolerance was set after the gap it must cover was seen, with 0.005 to spare. The change was also made under blanket delegation.**
* Evidence: `results/timeline/diag_hmm_recovery.csv` shows HMM 0.79 against Bayes 0.885 without gaps. The gap is 0.095, and the new tolerance is 0.10 (plan line 382). The other gaps are 0.050 and 0.075.
* The entry discloses that criteria changed after diagnostics were seen, but it does not state that the chosen tolerance only just covers the observed no-gap gap.
* `docs/decisions_pending.md` item 5 marked P4 "your call" for the author. P1, P3 and P4 were then accepted by the orchestrator under the author's general delegation.
* Defensibility:
  * P3 and P7(a), the bug fix, are defensible.
  * P4 is defensible in substance, because a bias test against MC SE is better than an arbitrary sup error.
  * P1 as worded reads as a pass that was fitted to the result.
* Fix:
  * Add the observed gaps (0.095, 0.050, 0.075) and the fact that 0.10 was chosen after seeing them to the P1 entry.
  * Report the 6.4 outcome as "original criterion failed; information-limited per the Bayes comparison", not as "passed".
  * Ask the author to confirm P1 and P4 explicitly in the phase report.

**M2. P7(c) drops the conditioning of L_C on R <= T_x without evidence.**
* Evidence: plan line 386(c) says "L_C is never truncated at T_x - S". Registry-sampled sites are selected on R <= T_x (plan 7.3).
* For L_C that selection still acts through the joint law of (R, C). Sites that have started but are neither registered nor commissioned by T_x are missing, and they are exactly the long L_C.
* `registry_mix` (A90; diagnosis Section 6) simulates registry leads as truncated and never censored, so it covers L_R only. No simulation supports the L_C rule.
* Fix: before H3, extend `registry_mix` with a joint (R, C) generator under R <= T_x selection and test L_C bias with and without conditioning. Otherwise keep the plan's conditioning for L_C, or report L_C as a lower bound with this limitation named.

**M3. Pass-2 truth shares information with the Track B input, so the paired comparison favours Track B. This is not disclosed.**
* Evidence:
  * Pass 2 is the truth for both tracks (plan line 381; `phase4.py` 522).
  * The Track B DOP classifier is trained on pass-2 targets (`dopclf.flight_targets` on `tgt["B"]`, `phase4.py` 536 and 225).
  * On fold 0 the classifier reads the same DOP chip the author saw when making the pass-2 truth.
* KICKOFF 6.0 calls the DOP an independent check for Track A, but it is not independent of Track B.
* Fix:
  * Name this in the Section 13 limitation or the decision-table notes.
  * Write the pass-1-truth paired difference (`fold0_open_dop_pass1_truth` exists, but `paired_difference` and the decision table use only pass-2 sets) next to the primary in `phase4_paired_track_difference.csv` and the decision table.

**M4. About 100 "open-DOP" items have no usable DOP flight, so Track B equals Track A on them.**
* Evidence: `dop_chips_queue_round1_view.parquet` shows that every chip from Baden-Württemberg (31), Brandenburg (33), Schleswig-Holstein (25), Berlin (6) and Bremen (5) has neither a flight date nor a production date. `dopclf.build_image_table` (98-119) drops them: 263 image rows against 363 open-DOP queue items in `split_v1_summary.csv`.
* `trackb.open_dop_flags` (123-130) still marks these states open. They therefore enter `fold0_open_dop` and the paired comparison with an empty DOP slot, which dilutes any Track B effect.
* Fix:
  * Report `n` with a usable dated DOP flight per evaluation set.
  * Add a pre-registered secondary paired comparison restricted to targets with at least one usable flight. Log it in Section 13 before labels are used.
  * State the gap in the Track B results.

**M5. The plan 3.5 stop rule does not check Track A on all of fold 0.**
* Evidence: `phase4.py` 790 filters the MdAE stop condition to `set == "fold0_open_dop"`. Track A errors on the targets of the non-open-DOP states are summarised under `"fold0_all (Track B: open-DOP)"` (728), and the rule never inspects that set.
* Fix: apply the condition to every fold-0 summary set and track, and add a test that triggers it on Track A outside open-DOP states.

**M6. The 300-label gate can be lowered on a real run.**
* Evidence: `run` uses `s.min_labels` (`phase4.py` 97, 514). `guard_output` allows writing to `results/` whenever the label store is `data/labels`, regardless of `min_labels`. So a real run with 50 labels could consume the single fold-0 run and the freeze.
* Nothing checks that the blind relabel subset exists, although KICKOFF Section 7 (Phase 3 acceptance) and plan 5 ask for consistency to be measured first. The plan 5 noise-floor flag ("limited by label noise") is not implemented anywhere in `src/`.
* Fix:
  * When the output goes to `results/`, require `min_labels >= design.MIN_LABELLED_SITES`.
  * Require `results/labels/relabel_agreement.csv` before the run.
  * Carry the noise-floor flag into the H2 tables.

**M7. Pre-registered sensitivities that need fold 0 are missing from the one-time fold-0 run.**
* Evidence: `phase4.py` never imports `SENSITIVITY_ONSET`, so the clear-onset sensitivity registered in plan line 380(a) is not run. The following also have no code path:
  * M9 at 0.3 and 0.7;
  * M15 (dated flights only);
  * M16 (no DOP emission);
  * M12 (40 m and 160 m cells);
  * S4 (drop low-confidence labels, bracket midpoint);
  * S22 (detection rule of 1 and 3 months).
* Plan 9 runs fold 0 once, and any rerun is logged as a deviation.
* Fix: compute these sensitivities inside the same `run`, from the frozen models where possible, or log in Section 13 before labels which ones are deferred and how they will touch fold 0.

**M8. The M9 contradiction variant uses a model output as truth and counts one error twice.**
* Evidence: `phase4.py` 683-689 defines "DOP contradicts" by the Track B classifier (`dop_p < 0.5`), which is a detected quantity. The author's own pass-2 answer `dop_identity == "contradicts"` is already loaded in `primary_labels`.
* `metrics._counts` (24-29) counts a detected, contradicted true target both as FP and as FN. In `floor._one` (72-74) it also removes the target from the positives.
* Fix: use the author's `dop_identity` as the contradiction source (classifier-based as a sensitivity), count a contradicted detection once, and document the counting in M9.

### Minor

* **m1.** The Section 13 floor entry (plan line 384) quotes 0.845 and 0.926, which are `p_report_rule` with the plain theta. The registered rule uses the floor-constrained theta, whose values are 0.866 and 0.935 (`precision_floor_sim.csv`, column `p_report_rule_with_dev_floor`). Fix: cite the matching column in the next entry.
* **m2.** The registered P1 and P4 criteria are not encoded as tests. `tests/test_timeline_models.py` 253-262 still tests the old 0.90 rule (strict xfail), and 281-290 the old 0.05 sup error (`combined` is `run=False`). `simulation_checks.csv` still prints the old thresholds. Fix: add tests and CSV rows for P1 (a), P1 (b), P4 (a) and P4 (b).
* **m3.** Stale text:
  * `docs/decisions_pending.md` lines 3-5 ("Nothing below has been applied ... unchanged");
  * `docs/assumptions.md` M1 (line 229, "NOT CHOSEN") and A88 (line 182, tolerance 0.05);
  * `npmle.py` 131 (P4 "awaiting the author");
  * `design.py` 75 ("binding once logged");
  * `phase4.py` 427 ("Section 13 draft").
* **m4.** `docs/STATUS.md` row 4.0a (line 126) gives open-DOP 74/73/69/73/73, 137 blocks, 82 sites per fold and SHA `a2a4d1e2...`. The current `split_v1_summary.csv` has 74/73/69/74/73, 136 blocks, 83 and 81 sites in folds 3 and 4, and SHA `faaec0ba...`. Row 3.3e explains the change, but row 4.0a should point to it.
* **m5.** Decision-table branches outside the registered rule (`phase4.py` 461-473): "Track B (Track A below floor)" when there is no significant difference, and "inconclusive" when there is no interval. A largest-class interval that is NaN because n < 10 gives "not supported" rather than "inconclusive" (438). Fix: log these branches in Section 13 before labels.
* **m6.** `_paired_timeline` (320) silently drops unmatched targets in an inner merge. It should raise, as the detector comparison does.
* **m7.** The H2 exclusion counts (flagged, co-located) and the separate co-located H2 report (plan 2.6) are not produced. `date_population` drops these targets silently.
* **m8.** Timeline components are frozen with `"track": "A"` hard-coded (`phase4.py` 588). The Track B fusion is visible only inside the config.
* **m9.** Outputs that hit the stop rule are quarantined inside `results/models/quarantine_leakage_audit/` (801), so they still sit under `results/`. Fix: write them under `data/processed/`.
* **m10.** Market:
  * `capacity_link.design` (68) silently drops any control with a NaN month, which bypasses the "pre-registered controls missing" error.
  * `spreads_monthly.csv` includes the partial month 2026-11 (15 days) without a partial flag.
  * The plan names the cap change as 2022-05-10 (trading day), while MK4 and the code use 2022-05-11 (delivery day). Both are consistent with fact 32, but the plan text should name which.
* **m11.** `make lint` covers `src tests` only, not `app/` (app is currently clean).

## Not found

The brief listed several hazards. I found no evidence of any of these:
* registry dates in features;
* a test-fold site in any fit;
* months after 2025-10 in any fit outside the plan 4.3 branch-3 path;
* Track A trained on pass 2;
* different target sets across tracks in the detector comparison;
* MV DOP in any input or result;
* per-site coordinates in `results/`;
* causal language in the market layer.

The DST handling is correct. Local delivery days and grid checks give 23, 24 and 25 hours, and hours are aggregated by UTC hour. The resolution switch is marked `post_switch` and kept as a separate basis. The licence statements match `docs/research/market_data.md`, including the HEDWIG caveat. The market layer makes no link to detections.

## Verdict

**No sign-off.** Blocking findings: **B1** (a dry run can write the write-once freeze into `results/`) and **B2** (the floor level differs from the registered rule). Also resolve or disclose M1 to M8 before the Phase 4 report.
