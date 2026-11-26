# Red-team review, round 2: Phase 4 preparation (2026-11-20)

Reviewer: red-team-reviewer. Inputs: the files named in the brief, `KICKOFF.md` (Sections 3, 6.0, 7), `CLAUDE.md` and round 1 (`docs/reviews/phase-4-prep.md`). I did not see the builders' reasoning. I changed no code. Severities: **blocker** (fix before `make phase4` runs on real labels), **major** (fix or disclose before the Phase 4 report), **minor**.

## What I verified independently

* **Plan freeze and hash log.** Current `docs/analysis_plan.md` SHA-256 is `7924e700...892a75`. I removed the 19 dated rows of Section 13 (lines 378 to 396, all `| 2026-11-19 |` or `| 2026-11-20 |`) one at a time from the end. With none kept the hash is `1b3782f1...c227b0383f`, equal to `results/timeline/analysis_plan_v1_sha256.txt`. Keeping the first 6, 9, 16 and 19 rows gives `425e02d9...`, `ebd50bd6...`, `2d7ab1dc...` and `7924e700...`, which are the four rows of `results/timeline/analysis_plan_deviation_hashes.csv` in order. **Only Section 13 changed, rows were only appended, and no earlier row was edited after its hash was logged.**
* **No labels, no run.** `data/labels/` holds only `README.md` (and `.gitkeep`). `results/models/` has no `phase4_*` or `devsens_*` file, `results/timeline/model_freeze.json` does not exist, and there is no quarantine directory.
* **Fold file.** `data/processed/splits/blocks_v1.parquet` SHA-256 `faaec0ba...ee610`, equal to `results/timeline/split_v1_summary.csv`.
* **S18 second orbit.** `results/imagery/s1_second_orbit_plan.csv`: 328 rows, all `ok`, 0 rows with second orbit equal to the primary orbit, minimum second/primary day ratio 0.946 (rule A67 needs 0.5), 0 fold-0 sites (328 = all development sites of `blocks_v1`). `eechips.s1_month_image` filters one `relativeOrbitNumber_start` and one pass direction and applies `s1_validity_mask` (A42) per scene day before median and count (`src/bo/imagery/eechips.py` 181-196). `build_one` replaces all four S1 variables for every month and writes a separate root `ee_r1_orbit2` (`s1_second_orbit.py` 79-107). For L1-0001 I compared the stores: S2 variables identical, VV different, orbit 168 descending against primary 146 ascending. **Orbits are never mixed in one series.**
* **Quota arithmetic.** `quota_log.csv`, platform earthengine: 80.60 EECU-h logged in total; 69.94 before 2026-11-20; `ee_s1_orbit2_check` 328 rows x 9 EECU-s = 0.82 h; `ee_s1_orbit2_req` 3,936 rows (328 sites x 12 years) x 9 EECU-s = 9.84 h; 69.94 + 0.82 + 9.84 = 80.60, as in STATUS 2A.31. `devsens_inputs_estimate.csv`: 328 x 10 x 16.285 s = 14.84 h (x3 44.51), 328 x 12 x 3.0 s = 3.28 h (x3 9.84), totals 32.96 and 98.86; Sentinel Hub 8,997 / 150 = 59.98 PU per site, x 328 = 19,673 PU, two passes 39,347 PU, 4 caps at 10,000 and 7 at 6,000. All correct. The log is append-only: `git diff` shows 4,264 added lines and 0 removed. 80.60 is below the A41 November cap of 100 and the 150 EECU-h tier.
* **Numbers in the new Section 13 entries**, recomputed from the cited files:
  * `review_p1_paired.csv`: registered gaps 0.095, 0.050, 0.075; fresh one-sided upper bounds 0.042, 0.084, 0.097; zero-margin lower bounds 0.019, 0.053, 0.065; P1 (b) 0.950, companion Clopper-Pearson lower bound 0.952. All match.
  * `review_lc_selection_summary.csv`: naive L_C bias 0.026 (10.7 SE) at rho 0.5 and 0.041 (17.0 SE) at rho 0.9; 14 and 17 failing grid points; P(L_C <= 0) bias 0.013 and 0.021 against 0.115; joint rule 0 failing points, worst |bias/SE| 1.29, 1.13, 1.81. All match.
  * `precision_floor_sim_h1_level.csv`: `p_report_rule_with_dev_floor` at AUC 0.8 without signal-free negatives 0.846 (battery) and 0.894 (PV); at AUC 0.5 at most 0.002. `precision_floor_sim.csv` gives 0.866 and 0.935 at 95 %. All match.
  * `sensitivity_variants_synthetic.csv`: primary 0.815, 0.685, 0.590; Erlang 0.820, 0.720, 0.635; Viterbi 0.780, 0.605, 0.450; three-state 0.735, 0.605, 0.520. All match `docs/research/timeline_sensitivities.md` Section 2.
* **Circularity.** `phase4.run` still checks the whole feature table with `assert_no_registry_inputs` (846) and every fit and freeze component with `assert_model_inputs`. `load_real_inputs` reads capacity only (1306-1307). The new code paths (`variants.fit_variant`, `devsens.run`, `alt_registry_tables`) pass registry quantities only as evaluation strata; `devsens_registry_grouping.csv` holds aggregates only. The bivariate L_C rule uses R only to measure the lead, which the circularity guard allows.
* **Leakage.** `devsens.dev_only` drops every fold-0 site of `blocks_v1` from every table before targets are built (`devsens.py` 154-178), and `_oof_detector` asserts again on each fit (390-391). Timeline variants are fitted before the freeze and decoded after it (test `test_timeline_variants_run_in_the_single_fold0_run_from_frozen_components`). The S17 harmonic and the spatial-only standardiser use months up to D_END only on the plan 4.3 branch-3 path, as the primary does.
* **Dry-run writes.** `guard_output` (`phase4.py` 165-187) refuses a dry run whose out_dir or freeze path lies under `results/` or `figures/`, and refuses a real run with any non-default setting or location. `devsens.guard_output` does the same for out_dir and the S1 fold files. No module on the `run` path writes elsewhere; the writers in `dopclf`, `floor` and `variants` run only from their CLIs. Quarantine goes to `data/processed/models/` for a protected out_dir (`quarantine_dir`, 804-809).
* **MV DOP.** `dop_image_features.parquet` (263 rows) covers Bayern, Niedersachsen, NRW, Sachsen, Sachsen-Anhalt, Rheinland-Pfalz, Thüringen and Hessen only. `build_image_table` applies `drop_restricted`. MV appears in `results/` only in registry and queue counts and in a note column of `dop_queue_round1_coverage.csv` saying MV rows are omitted.
* **Coordinates and secrets.** No CSV under `results/` has a lat, lon, x, y, geometry or easting column. No credential value in `src`, `tests`, `app`, `docs` or `results`; `.env` is ignored.
* **Market.** `spreads_monthly.csv` (112 rows) flags 2026-11 (15 of 30 days) as `is_partial_month` on both bases; `capacity_link.design` now raises on a control with a missing month (71-81).
* **Tests.** `make test-all` (`uv run pytest`, slow dry runs included): **552 passed, 1 skipped, 4 xfailed, 2 warnings** in 486 s, exit 0. `make lint` (`ruff check src tests app`): all checks passed.

## Status of the round-1 findings

| ID | Status | Evidence |
|---|---|---|
| B1 | **fixed and verified** | `guard_output` checks the freeze path for every non-real run (`phase4.py` 171-178) and is called before anything is computed (819). `test_dry_run_with_default_freeze_path_is_refused` covers synthetic inputs and a temporary label store, with `freeze_path=None` and a path under `results/`, and asserts that nothing was written. |
| B2 | **fixed and verified** | `design.cell_level` (98.75 % for the two H1 primary sets and their variants, 95 % otherwise) feeds `floor_check`, the largest-class `prf_table` and `h1_cells` (`phase4.py` 562-573, 605-610). The level is a column of the floor table. Tests `test_floor_level_is_the_registered_cell_level` and `test_floor_check_level_changes_the_lift_bound`. |
| M1 | **fixed and verified** (author confirmation open) | Section 13 row 387 states the gaps, the 0.005 to spare and that 0.10 is post hoc, and fixes the wording "original criterion failed; information-limited". The companion P1 (c) is new and also post hoc in its 0.10 threshold; the entry says the fresh results were seen before it was logged. The author has not yet confirmed P1 and P4. See n6. |
| M2 | **fixed and verified** | Row 388 replaces P7 (c) with the L_C margin of a bivariate NPMLE, backed by A91 and `review_lc_selection_summary.csv` (numbers checked above). |
| M3 | **fixed and verified** | Row 391 discloses the shared DOP. The decision table carries `*_pass1_truth` columns (`phase4.py` 716-729) and `paired_track_difference` has pass-1 rows (1049-1050). |
| M4 | **fixed, with an inaccurate statement** | `fold0_open_dop__with_dop_flight`, `phase4_dop_coverage.csv` per set and state, and the M15 restriction are implemented (`phase4.py` 995, 1051-1071). Row 391 says Berlin and Bremen have no dated flight; they have year editions. See n4. |
| M5 | **fixed and verified** | `stop_rule` covers every fold-0 set, track and method (`phase4.py` 777-801); `test_stop_rule_checks_track_a_on_all_of_fold0`. |
| M6 | **partly fixed** | The 300-label gate cannot be lowered on the real store (`run` 820, `guard_output` 183-186, test 219-232). The agreement file is required and tied to the pass-1 store hash, and the noise flag is carried into the H2 tables and the decision table. But the 30-pair minimum of row 396 is not enforced at the Phase 4 gate. See n1. |
| M7 | **fixed and verified** | `sensitivities.REGISTER` lists every fold-0 sensitivity as `in_run`; none is `pending_timeline`; `check_ready` refuses on pending entries or missing Section 13 titles. Development-only ones are logged in row 395. S6 and S8 remain `input_missing`; see n7. |
| M8 | **fixed, with a degenerate primary variant** | The author's `dop_identity` is the primary source (`trackb.author_contradicted`), the classifier at 0.3, 0.5, 0.7 is the sensitivity, and `_counts` counts a contradicted detection once (`metrics.py` 21-31). See n5. |
| m1 | fixed | Row 390 cites `p_report_rule_with_dev_floor` 0.866 and 0.935. |
| m2 | fixed | `tests/test_timeline_models.py` 367-401 encode P1 (a), P1 (b), P4 (a), P4 (b); `simulation_checks.csv` carries `p1a_*`, `p1b_*`, `p4a_*`, `p4b_*` rows. P1 (c) has no test; see n8. |
| m3 | partly fixed | A88 and M1 are updated, the `npmle.py`, `design.py` and `phase4.py` strings are gone. Still stale: `docs/decisions_pending.md` lines 3-5 ("Nothing below has been applied ... unchanged"); see n9 for new stale text. |
| m4 | fixed | STATUS row 4.0a now names the superseded counts and the current SHA. |
| m5 | fixed | Row 392 logs the branches; `h1_rule` returns "inconclusive (no interval)" (`phase4.py` 482-498); `test_h1_rule_without_interval_is_inconclusive`. |
| m6 | fixed | `_paired_timeline` raises `LeakageError` on different targets and counts unmatched events (501-529); test exists. |
| m7 | fixed | `phase4_timeline_exclusions.csv` and a `colocated` timeline run (1133-1146); `test_h2_exclusions_and_colocated_report`. |
| m8 | fixed | Timeline components carry their own track (`phase4.py` 926-931); `test_freeze_marks_timeline_track`. |
| m9 | fixed | `quarantine_dir` (804-809); `test_quarantine_never_under_results`. |
| m10 | fixed | Partial-month flag, NaN-control error, and row 393 for the cap date. |
| m11 | fixed | `make lint` runs `ruff check src tests app` (Makefile 16-17). |

## New findings

### Blockers

None.

### Major

**n1. The 30-pair relabel minimum is not enforced where it matters, and the Makefile advertises a way round it.**
* Evidence: row 396 (a) of the plan says the agreement "is computed only with at least 30 blind pairs". `relabel_agreement.run` and the CLI accept `--min-pairs` (`src/bo/labelling/relabel_agreement.py` 287-322), and the Makefile help says "refuses below 30 pairs (MIN_PAIRS=n to change)" (Makefile 49-50). `label_quality.load_agreement`, the Phase 4 gate, only checks `n_pairs > 0` on the `start_label` row (`src/bo/models/label_quality.py` 67-68). `tests/test_relabel_agreement.py` 142-147 shows the path: a table written with `min_pairs=10` passes `load_agreement`. So `make relabel-agreement MIN_PAIRS=5` followed by `make phase4` consumes the single fold-0 run with an agreement below the registered minimum. The assumption M20 does not mention the 30-pair minimum.
* Fix: in `load_agreement`, require the pooled `start_label` `share_within_1_month` row to have `n_pairs >= relabel_agreement.MIN_BLIND_PAIRS` (or count distinct sites, see the n_pairs note in the module docstring, which counts a co-located item twice in `all`). Remove `MIN_PAIRS` from the Makefile target or let it write only outside `results/`. Add a test that a 10-pair table is refused by `phase4.run` in the monkeypatched real-run test (`tests/test_phase4.py` 235-261). Add the minimum to M20.

**n2. The single fold-0 run is guaranteed against writes to `results/`, not against a second evaluation of fold 0 on the real labels.**
* Evidence: `is_real_inputs` decides only by `labels_dir == paths.LABELS` and the `synthetic` flag (`phase4.py` 157-158). A copy of `data/labels/` in any other folder, with `load_real_inputs()` features, is a "dry run": `guard_output` lets it write to a temporary out_dir and freeze, and `run` then evaluates fold 0 in full on the real labels. `tests/test_phase4.py` 235-261 does the equivalent by monkeypatching `paths.LABELS`. Nothing records that fold 0 was evaluated outside the registered run.
* Second gap: the freeze is written at line 932 and fold 0 is evaluated afterwards; the outputs are written only at the end (1264-1267). Any exception between 932 and 1264 on a real-data case that the synthetic fixture does not reach leaves the write-once freeze in place without any output. `main` does not check for an existing freeze before hours of development (1318-1329), and the only recovery is deleting the freeze by hand, which plan 9 would count as a second fold-0 run with no log.
* Fix:
  * In `guard_output`, refuse a non-real run whose label store shares any `label_id` with `paths.LABELS` (or whose `pass1_store_sha256` equals the real one), unless the features are flagged synthetic.
  * Write an append-only `results/timeline/fold0_runs.csv` row (timestamp, label hash, freeze hash, status) before the first fold-0 prediction and update it at the end, so any attempt is visible.
  * Before the real run, rehearse the whole code path on the real labels with fold 4 standing in for fold 0 (fold 0 dropped, outputs and freeze under `data/processed/`), so code errors surface before the freeze. Refuse in `main` if the freeze already exists. Log the rehearsal and the recovery rule in Section 13 before labels.

### Minor

**n3. Second-orbit stores carry stale provenance.** `build_one` copies the primary store's attributes and changes only orbit, direction, rule and series (`s1_second_orbit.py` 99-105). In `data/chips/ee_r1_orbit2/L1-0001.zarr`, `s1_validity_mask` still describes the primary store ("in-place masking of cached values ... no refetch", 1,831 masked VV pixels), and `s1_orbit_candidates_orbit_dir_ndates` is the primary's. The S1 data itself is masked server-side per scene day. Fix: overwrite or drop these attributes in `build_one`. Also `check_one` writes `primary_days = 0` for a site without a second orbit (61); write the real primary days.

**n4. Row 391 misstates the DOP date coverage of Berlin and Bremen.** It lists Berlin and Bremen among states "without a dated flight". `dop_chips_queue_round1_view.parquet` gives all 6 Berlin and 5 Bremen chips a `year_edition` date (`flight_year` 2024 and 2023), and `results/labels/dop_queue_round1_coverage.csv` counts them under `n_year_edition`. `dopclf.flight_month` reads only `flight_date` and `production_date` (90-95), so these 11 chips are dropped although they are usable for identity. M15 says nothing about year editions. Fix: correct the wording in the next Section 13 entry. Then either register the exclusion of year-only editions, or give them a month rule (for example December of the edition year as an upper bound) as a sensitivity. Either way, do it before labels.

**n5. The author-sourced contradiction variant on pass-2 truth is identical to the primary by construction.** `author_contradicted` flags a target only if its pass-2 truth is already 0 (`trackb.py` 130-135), and `_counts` then sets truth to 0. On the pass-2 truth this changes nothing. Yet the H1 sensitivity table is built only for `truth_name == "pass2"` (`phase4.py` 1089-1090), so `contradiction_author` will always show `decision_unchanged = True`. That reads as robustness. Fix: build the H1 sensitivity rows of the M9 variants on the pass-1 truth, where the contradiction can change a decision, or label the pass-2 author row "identical by construction".

**n6. P1 (c) passes by 0.003 against a threshold that was itself chosen post hoc.** The winter-gap upper bound is 0.097 against 0.10 (`review_p1_paired.csv`). `docs/research/timeline_review_fixes.md` line 26 says so, but Section 13 row 387 only says "passes". The fresh point gap under winter gaps (0.0825) is larger than the registered one (0.075). The companion is stricter in interval terms, not in its threshold. Fix: in the Phase 4 report, state the 0.003 margin and that both P1 (a) and P1 (c) use the post hoc 0.10, next to the zero-margin result.

**n7. S6 and S8 will be reported as `input_missing`.** The development-only protocol (row 395) allows this, but plan 11 pre-registers them. The free-quota estimate (`devsens_inputs_estimate.csv`) puts them beyond the November EE limit set for this task, and beyond one Sentinel Hub monthly cap. Fix: list S6 and S8 in the Phase 4 report as pre-registered and not run, with the quota reason. Do not describe the sensitivity programme as complete.

**n8. P1 (c) and the P1 (b) companion have no test.** `tests/test_timeline_models.py` 367-386 tests P1 (a) and P1 (b) only. Fix: add tests on the fresh streams, or at least on the `review_p1_paired.csv` columns.

**n9. Stale text.**
* `docs/decisions_pending.md` lines 3-5 (round-1 m3).
* `docs/research/timeline_sensitivities.md` line 46 says the four entries "stay `pending_timeline`"; they are `in_run`.
* `src/bo/models/sensitivities.py` 10 and 15 call the Section 13 entries "drafted".
* The M9 assumption row says the entry is "drafted in `docs/research/phase4_review_fixes.md`"; it is logged (row 390).

**n10. The floor simulations use B = 500.** `precision_floor_sim*.csv` have `n_boot` 500; the real run uses 2,000. The reported probabilities at 98.75 % depend on tail quantiles of the bootstrap. Fix: state B in the floor entry, or rerun the AUC 0.8 rows at B = 2,000.

**n11. The decision table has no robustness flag for the two truths.** Row 391 says "a decision is called robust to this only if both truths give it". `decision_table` writes `recommendation` and `recommendation_pass1_truth` side by side (`phase4.py` 716-746) but no column that states agreement, so the registered robustness call is left to the reader. Fix: add `robust_to_shared_dop = recommendation == recommendation_pass1_truth` (and the same for the small-sites columns).

## Honesty of the post hoc changes

* P1: disclosed as post hoc, with the gaps and the margin. The companion threshold is also post hoc (n6).
* P4: unchanged since round 1 and still awaiting the author.
* L_C: changed after a simulation that exposed a real bias. Well supported.
* Floor level: a bug fix toward the registered rule. The 98.75 % numbers were seen before logging, and the entry says so.
* Rows 394 to 396: they fix rules the plan left open, before any label existed.

Every entry states what had been seen. I found no criterion changed silently and no earlier row edited.

## Verdict

**No blocker. Sign-off is conditional.** B1 and B2 are fixed and verified, and nothing writes into `results/` or the freeze from a dry run. Before `make phase4` runs on real labels, fix **n1** (enforce the 30-pair relabel minimum at the Phase 4 gate) and **n2** (close the copied-label-store path to a second fold-0 evaluation, log every fold-0 attempt, and rehearse the code path before the freeze). I would grade both blocking if labels existed today. Before the Phase 4 report: M6 (through n1), the author's confirmation of P1 and P4, and the minor findings n3 to n11.
