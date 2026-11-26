# Red-team review, round 3: Phase 4 preparation, focused check (2026-11-20)

Reviewer: red-team-reviewer. Inputs: code, tests and result files; `KICKOFF.md`, `CLAUDE.md`, round 2 (`docs/reviews/phase-4-prep-r2.md`). I did not read the fixers' notes as evidence and changed no code. Severities as in round 2: **blocker** (fix before `make phase4` on real labels), **major** (fix or disclose before the Phase 4 report), **minor**.

## What I ran

* `make lint` (`ruff check src tests app`): all checks passed.
* Targeted tests, not the full suite (the orchestrator runs `make test-all`): `uv run pytest tests/test_relabel_agreement.py tests/test_phase4.py tests/test_timeline_models.py -k "relabel or agreement or copied or crash or rehearsal or robustness or contradiction or p1 or p4 or freeze or dry_run or quarantine"`, with `test_real_labels_only_in_the_registered_run` deselected because it writes to the real run log (see n12). Result: 38 passed, exit 0. `results/timeline/fold0_runs.csv` had 15 lines before and after my run.
* No test that writes into `data/labels/` or scores fold 0 was run. `data/labels/` holds only `README.md`; `results/timeline/model_freeze.json` does not exist.

## Plan hash log and the three new Section 13 entries

* Current `docs/analysis_plan.md` SHA-256 `ff6ab97a8f1f83cb...950ff931b`, equal to the last row of `results/timeline/analysis_plan_deviation_hashes.csv`.
* Section 13 now has 22 rows dated 2026-11-19 or 2026-11-20 (plan lines 378 to 399). Dropping all 22 gives `1b3782f1...c227b0383f`, equal to `results/timeline/analysis_plan_v1_sha256.txt`. Keeping the first 19 gives `7924e700...d892a75`, the previous logged hash. So **only Section 13 changed, the three new rows (397, 398, 399) were appended, and no earlier row or section was edited.**
* Row 397 (Berlin and Bremen) checked against `data/processed/labels/dop_chips_queue_round1_view.parquet`: Berlin 6 and Bremen 5 chips are `year_edition`; Baden-Württemberg 31, Brandenburg 33 and Schleswig-Holstein 25 have no date. Correct.
* Row 398 (floor at B = 2,000): see below. Correct.
* Row 399 (a) to (g) describes what the code does, with the exceptions in n12 and n14.

## Precision floor at B = 2,000

`results/models/precision_floor_sim.csv` (88 rows) and `precision_floor_sim_h1_level.csv` (22 rows) both have `n_boot` = 2000 in every row, `n_sim` 1000. At AUC 0.8, design prevalence (battery 0.341, PV 0.366), no signal-free positives:

| quantity | battery | PV | file |
|---|---|---|---|
| `p_report_rule_with_dev_floor`, 95 % | 0.860 | 0.928 | `precision_floor_sim.csv` |
| `p_report_rule`, 95 % | 0.848 | 0.923 | same |
| `p_report_rule_with_dev_floor`, 98.75 % | 0.832 | 0.903 | `precision_floor_sim_h1_level.csv` |
| AUC 0.5, design prevalence, max over both columns | 0.001 | 0.001 | `precision_floor_sim.csv` |
| AUC 0.5, max over all prevalence cells | 0.007 (prevalence 0.5) | 0.007 | same |

All match row 398 and the table in `docs/research/precision_floor.md` lines 43 to 61 (also 0.366/0.596 and 0.925/0.932 for 31 % signal-free positives). These are modelled (synthetic simulation) quantities. One stale sentence remains (n13).

## Status of the round-2 findings

| ID | Status | Evidence |
|---|---|---|
| n1 | **fixed and verified** | `label_quality.load_agreement` (`src/bo/models/label_quality.py` 74-84) refuses unless every pooled `all` row has `n_blind_pairs >= MIN_BLIND_PAIRS` (30) and every row has `min_pairs >= 30`; single source `relabel_agreement.MIN_BLIND_PAIRS` (line 46). `relabel_agreement.run` refuses a `min_pairs` below 30 for any path under `results/` (291-301); the CLI has no `--min-pairs` (317-333); the Makefile target (49-50) has no `MIN_PAIRS`. `tests/test_phase4.py` 254-257 drives `phase4.run` in the monkeypatched real-run setting with `n_blind=10` and with `min_pairs=10` and expects refusal; it passed. `n_blind_pairs` counts (site, labeller) pairs after the filter, so a co-located item is not double counted. M20 states the minimum. Residual: a hand-edited CSV would pass, which is outside the threat model. |
| n2 (copied store) | **fixed and verified** | `guard_output` (`phase4.py` 306-312) refuses any non-real, non-rehearsal run whose store shares a `label_id` with `paths.LABELS`, regardless of the `synthetic` flag, before anything is computed. `test_copied_real_label_store_is_refused_wherever_it_sits` (716-728) copies a store elsewhere and is refused, and a fresh store passes. Residual: the key is `label_id`, not content (n15). |
| n2 (run log) | **fixed, with a test-suite leak** | `RunLog.event` appends only (`mode="a"`, header only for a new file; 240-257). `run` (982-1009) logs `started` after the guard, then `freeze_written` (1128), `fold0_scoring` (1131) before the first fold-0 prediction, and one of `completed`, `stopped`, `refused`, `failed`; `BaseException` covers interrupts. But the test suite writes `real` rows into the registered log (n12), and refusals raised by `guard_output` or `FreezeExistsError` are not logged (n14). |
| n2 (freeze recovery) | **fixed, never deletes; one gap** | `run` refuses before any computation if the freeze exists (990-992), and `main` checks it before the gate (1528-1530). `recover_freeze` (265-293) needs a reason, a freeze and a last non-rehearsal attempt ending in `failed`; it renames to `<stem>.failed_<attempt>.json` (`Path.rename`, no unlink anywhere in `phase4.py`) and appends a `recovery` row that says whether fold 0 had been scored. `test_crash_after_freeze_is_logged_and_recovered_without_deletion` (731-761) passed. Gap: a hard kill leaves no `failed` row and no logged recovery path (n16). |
| n2 (rehearsal) | **fixed; not tested end to end** | `rehearsal_inputs` (198-211) drops every fold-0 site of the input fold table from features, splits, meta, sizes and DOP images and relabels fold 4 as 0. `check_rehearsal` (214-226) refuses an out_dir or freeze outside `data/processed/models/rehearsal/` and any site of the primary `blocks_v1` fold 0 in any input table. Labels of fold-0 sites are read, but targets are keyed on the feature table (`targets.monthly_targets`, `keys`), and splits are filtered to target sites (`phase4.py` 1031-1038), so no fold-0 site is predicted or scored. Outputs and quarantine go under the rehearsal out_dir (1458, 971-976). **One write under `results/` remains:** the rehearsal appends `rehearsal` rows to `results/timeline/fold0_runs.csv` (`run_log_path`, 234-237). That is the logging round 2 asked for and holds no fold-0 result, but it contradicts a literal "writes nothing under `results/`". The test (764-779) checks only `rehearsal_inputs` and `guard_output`; no test runs `run` in rehearsal mode (n17). |
| n3 | **fixed and verified** | `own_attrs` (`s1_second_orbit.py` 50-63) writes its own `s1_validity_mask` and candidate attributes. `data/chips/ee_r1_orbit2/L1-0001.zarr` now says "server-side per scene day ... not applied in place" and `{"second": [168, "descending", 559], "primary": [146, 566]}`. `s1_second_orbit_plan.csv`: 328 rows, all `ok`, 0 rows with `primary_days` 0 (minimum 519). |
| n4 | **fixed and verified** | Row 397; exclusion of year-only editions is the registered rule. |
| n5 | **fixed and verified** | `PASS1_SUFFIX` variants judged against the pass-1 primary (`phase4.py` 622-634, 1273-1287); the pass-2 author row carries the note "identical to the primary by construction". `test_contradiction_sensitivity_is_judged_on_pass1_truth` passed. |
| n6 | **open, report-time** | The 0.003 margin is in `docs/research/timeline_review_fixes.md` line 26 but nowhere in STATUS or a report checklist. Carry it to the Phase 4 report. |
| n7 | **open, report-time** | S6 and S8 remain `input_missing` (STATUS 2A.30). No report exists yet; carry forward. |
| n8 | **fixed and verified** | `test_p1c_companion_criterion_passes_and_fails_on_the_bound` (`tests/test_timeline_models.py` 447-473) tests pass, fail and the strictness case; passed. |
| n9 | **fixed and verified** | `docs/decisions_pending.md` 1-3, `docs/research/timeline_sensitivities.md` 44-47, `sensitivities.py` (no "drafted"), M9 row: all current. |
| n10 | **fixed and verified** | B = 2,000 in both files; row 398. Stale sentence in n13. |
| n11 | **fixed and verified** | `robust_to_shared_dop` (`phase4.py` 934-937), nullable where no pass-1 recommendation exists; `test_decision_table_flags_robustness_to_the_shared_dop` passed. |

## New findings

### Blockers

None.

### Major

**n12. The test suite writes `real` attempts into the registered fold-0 run log.**
* Evidence: `tests/test_phase4.py` 229-231 calls `phase4.run(real, paths.RESULTS / "models", Phase4Settings())` on the real store while fewer than 300 labels exist. The guard passes (real path, registered settings), so `run` appends `started` and `refused` rows with `mode=real` to `results/timeline/fold0_runs.csv` before `check_label_gate` raises. The file holds 8 such attempts (07:18 to 07:43 UTC on 2026-11-20); the last pair appeared while the orchestrator's `make test-all` was running and my own run (with that test deselected) added none. Every suite run adds two more. Row 399 (c) makes this file the audit trail of every attempt; test noise labelled `real` weakens it, and `recover_freeze` reads the last `real` attempt from it.
* Fix: in that test, monkeypatch `paths.RESULTS` (and `freeze.FREEZE_PATH`) to `tmp_path`, as `test_real_run_needs_relabel_agreement_and_ready_sensitivities` does. Do not delete the existing rows (append-only); append a note in the next Section 13 entry or a `detail` row that the 2026-11-20 refused attempts with labels hash `e3b0c442...` (the empty store) came from the test suite. Add a test asserting that the suite leaves the real log unchanged.

### Minor

**n13. Stale B in `docs/research/precision_floor.md` line 39:** "500 block-bootstrap replicates per run" contradicts line 43 (B = 2,000). Fix the sentence.

**n14. Refusals before `started` are not in the run log.** `CopiedLabelStoreError`, `OutputLocationError`, `RealRunSettingsError` (from `guard_output`) and `FreezeExistsError` (990-992) raise before `RunLog` exists, and `main` refuses on the gate without calling `run`. None scores fold 0, so this is harmless for leakage, but row 399 (c) says "every attempt". Either log a `refused` row for a real-store attempt refused by the guard or the freeze check, or narrow the wording in the next Section 13 entry.

**n15. The copied-store guard keys on `label_id`.** A store rebuilt from the real answers with new ids (export and re-import, a schema migration) is not detected. Fix: also refuse a non-rehearsal dry run that is not synthetic and whose features or splits contain any `queue_id` of the primary fold 0 (`primary_fold0_ids`), which closes the path by content.

**n16. A hard kill after the freeze has no logged recovery.** After SIGKILL, OOM or power loss the last event is `freeze_written` or `fold0_scoring`, never `failed`, so `recover_freeze` refuses (282-283) and the only route left is moving the freeze by hand. Fix: let `recover_freeze` accept a last attempt without a terminal event when given an explicit flag (for example `--unterminated`), log it as such, and keep the fold-0 disclosure rule; test it.

**n17. The rehearsal path is not exercised end to end.** No test calls `run` with `rehearsal_inputs`. The labels then hold sites with no feature rows, which the synthetic dry runs never produce; `_site_info`, `author_contradicted` and the label counts in the meta (1421, 1443) see them. Also `main --rehearse` passes no `relabel_agreement_path`, so the noise-flag branch with a real agreement table, which the real run uses after the freeze, is not rehearsed. Fix: add a test that runs `run(rehearsal_inputs(fixture), rehearsal_dir()/..., ...)` with `paths.PROCESSED` and `paths.RESULTS` redirected, and asserts that it completes, writes only under the rehearsal dir plus `rehearsal` rows in the log, and that no output holds a primary fold-0 site. Pass `label_quality.agreement_path()` in `--rehearse` when the file exists. Also state in row 399 (d), or the next entry, that a rehearsal appends to `results/timeline/fold0_runs.csv`.

## Verdict

**Sign-off for Phase 4 preparation, conditional on n12.** n1 is fixed: the 30-pair minimum is enforced at the Phase 4 gate and cannot be lowered from the Makefile or the CLI. n2 is fixed in substance: a copied store is refused by content, every attempt that reaches `run` is logged append-only, the freeze is never deleted, and the rehearsal does not score fold 0 and writes its outputs only under `data/processed/models/rehearsal/` (its log rows are the one write under `results/`). The plan hash chain is intact, with only Section 13 appended, and the B = 2,000 floor numbers match `results/models/`. No finding is blocking today because no label exists. Fix n12 before any further `make test-all` run is counted as clean, and before `make phase4`. Fix n16 and n17 before the real run. n13 to n15 and the report-time items n6 and n7 can wait for the Phase 4 report.
