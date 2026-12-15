# Review: January preparation code (2026-12-15)

Reviewer: red-team-reviewer. Scope: `src/bo/dl/pv_fold0.py` (reading (14), re-pin), `src/bo/dl/pv_fold0_fetch.py`,
`src/bo/imagery/quota.py` header change, `src/bo/dl/pv_farmland.py`, their tests, and
`results/dl/{january_quota_plan,pv_farmland_draw_counts,pv_farmland_refit_check}.csv`. Specification: CLAUDE.md,
`docs/analysis_plan.md` Section 13 rows of 2026-12-15, DV-PV1 (e), DV-PV1b, 17.5; `docs/assumptions.md` A95.
No network, no Earth Engine, no `--author-go`, no fold-0 imagery, labels or registry dates read. Nothing in the
repository was written except this file (my check scripts ran from the scratchpad and wrote no project file).

## What I ran

| Check | Result |
|---|---|
| `make test` | 1168 passed, 3 skipped, 25 deselected (slow), 4 xfailed, exit 0 (253 s) |
| `make lint` | All checks passed |
| `uv run python -m bo.dl.pv_fold0 check` | `freeze_ok` true, `governing_rows_n` 10, `blocking_pv_rows` 0, `one_shot_ok` true |
| Farmland exclusions recomputed from `load_context()` and the private `pv_farmland_negatives.parquet` (counts only) | 200 points, 200 in the fetch list (same ids, positions agree to 2e-9 m); folds recomputed from blocks_v1: 46/49/55/50, 200 of 200 match the stored fold, none in fold 0; chip footprints touching a fold-0 block: 0; points within 5 km of a fold-0 candidate or fold-0 queue site: 0 (minimum 5.19 km, also 5.19 km to any held-out row in a fold-0 block regardless of flags); within 2 km of a queue, pool or PV-track site: 0 (minimum 2.02 km); within 300 m of a registry ground-PV site: 0 (minimum 359 m); within 300 m of a mapped PV polygon: 0 (minimum 930 m); outside the 1 to 5 km ring: 0 (1.07 to 4.99 km, equal to the stored distances); WorldCover class 40: 200 of 200; inside Germany: 200 |
| Held-out v1 rows in a fold-0 block (recomputed) but flagged neither `in_fold0_block` nor `near_fold0_site` | 0, so the farmland 5 km rule covers every possible 17.5 sample site |
| Fold-0 candidate ids vs existing shards | 4973 fold-0 candidate pool ids: 0 existing shards in `pv_ee/`, 0 overlaps with the PV2 or large fetch lists, 0 duplicate pool ids |
| Refit reproduction (spot-check, in memory) | GBt seed 22 split 3 and lr5, vv_median split 2: max abs diff 0.0, "yes", as in `results/dl/pv_farmland_refit_check.csv` rows 11, 22, 26 |
| Negative controls of the same check | wrong grid entry: max abs diff 0.217, "no"; split 3 trained without fold 4: 0.627, "no"; GBt with seed 99 instead of 22: 0.0, "yes" (see m1) |
| Appending rows to the arrays | `gb_features` and `baseline_feature_table` of the development rows unchanged, so scoring with farmland rows appended cannot shift the development features |
| Draw counts arithmetic | 105, 112, 126, 116 positives give 46, 49, 55, 50 by largest remainder (sum 200); 200 x 0.1607 = 32.14 EECU-h, under the 33 cap |

## Blocking

None.

## Major

**M1. The January plan lists a fetch that its own command cannot run.** `results/dl/january_quota_plan.csv` row 2
(`pv2_remaining`, 137 sites, 22.02 EECU-h, `python -m bo.dl.pv_ee`, stage `dl_pv_ee_req`) is marked
`fits_under_limit` True and `fits_task_cap` True. The stage's task cap is `TASK_CAP_H = 65.0`
(`src/bo/dl/pv_ee.py:26`), and `pool_ee.task_and_month_use` (`src/bo/dl/pool_ee.py:184-192`) sums the stage over
all time, not per month. The quota log already holds 64.93 EECU-h for `dl_pv_ee_req`
(`results/imagery/quota_log.csv`, my sum), so `Budget.reserve` refuses the first site (64.93 + 0.16 > 65) and the
fetch stops with `eecu_or_net_budget` after zero sites. This is fail-safe (no overspend), but the plan the author
will approve says the opposite. `january_plan` (`src/bo/dl/pv_fold0_fetch.py:131-171`) sets `task_cap_eecu_h` only
for the farmland row and never reads per-stage logged use.
Fix: in `january_plan`, read each stage's cap and its logged all-time use and report `remaining_task_cap_eecu_h`;
for the 137 PV2 sites, either a new January stage name with its own cap or a raised `TASK_CAP_H`, as an author
decision recorded in `docs/STATUS.md` (and an assumptions row) before the fetch; then regenerate the CSV.

## Minor

**m1. GBt seeds do nothing, so the reproduction check cannot confirm the seed.** `make_gbp`
(`src/bo/dl/d8r.py:239-244`) builds `HistGradientBoostingClassifier(early_stopping=False, ...)`; without early
stopping or subsampling `random_state` is unused, and my seed-99 refit reproduces the seed-22 part exactly. The
check still discriminates grid entry and training rows (negative controls above), so the "reproduced" claim of
`pv_farmland_refit_check.csv` holds, but the five GBt runs 20 to 24 are one model: `recall_table` will report
`n_runs` 5 for GBt where the run mean is over identical vectors. This is pre-existing and also applies to the
development GBt results. Fix: state in the farmland write-up (and the PV-track text) that GBt runs are identical
copies; report `n_runs` as distinct score vectors.

**m2. Preflight task-cap check ignores earlier use of the same stage.** `run_fetch`
(`src/bo/dl/pv_fold0_fetch.py`, `if est > task_cap`) compares only the new estimate with the cap. The runtime
`Budget` (all-time stage use) does stop at the cap, so the cap holds, but a resumed farmland run can pass the
preflight, initialise Earth Engine and then stop part-way. Fix: refuse when `stage_used + est > task_cap`, using
`P.task_and_month_use(log, stage)[0]`, and add a test.

**m3. Quota notes call every list "fold0".** `_batch_row` notes are `f"fold0 batch ids ..."` and the `check_note`
text is `"fold0 fetch batch ..."` for the large and farmland lists too (`run_fetch`, shared by `run_list`). The stage
column is right, but the note misdescribes the rows in a tracked file. Fix: build the note from `stage` or the
list name.

**m4. The 125 EECU-h January limit is not recorded.** `AUTHOR_LIMIT_H = 125.0` is commented "December raise";
`docs/RESUME.md:13` mentions 125 only for December, and I found no entry in `docs/STATUS.md` or
`docs/assumptions.md` saying the raised limit applies in January. Under CLAUDE.md rule 12 the code should not
assume a raise carries over. Fix: record the author's January limit before the first fetch, or default to the
pre-raise value until he confirms.

**m5. The large-park list has no task cap.** `LISTS["large"]` has `None` (falls back to 125). Its fetch is not
covered by a Section 13 row (analysis plan, list item 3 of the PV target rules: the v2 list enters only through a
deviation entry). Fetching does not use it, but a cap makes a runaway impossible. Fix: cap at 12 EECU-h
(74 x 0.1607 = 11.89) and cite the author decision that authorises the fetch.

**m6. No cross-process guard.** `Budget` is per process and reads the month total once at start. Two fetch
commands started together could each see the same headroom. With current caps the worst case is bounded
(fold-0 at most 174 sites = 27.96, large 11.89, farmland 33, PV2 0 until M1 is resolved), well under 125, so the
risk is low. Fix: document "one fetch at a time" in the module docstring, or take a lock file in `run_fetch`.

**m7. Fold-0 sample ids will enter a tracked file.** Per-request quota rows (`ESTIMATE batch x3, {pid} ...`) and
the batch row go to `results/imagery/quota_log.csv`, which is tracked. No coordinates are written (the
`check_note` guard and `test_batch_note_has_ids_only_and_guard_refuses_coordinates` cover that), and the ids are
public OSM way ids, consistent with existing practice for development sites. They do publish which sites form the
fold-0 sample. Fix (optional): log a hash of the fold-0 pool id in the tracked note and keep the mapping private.

**m8. Cropland at one pixel; registry exclusion on unit points.** A95 records this and says no sensitivity was run.
A park built after 2021 that is neither in OSM nor in the registry with coordinates, or a large registered park
whose point lies more than 300 m from the chip centre, could sit inside a farmland chip and act as a mislabelled
negative. Fix: before scoring, apply the chip-share cropland rule A95 already offers, or list the number of
farmland points whose 2026 Sentinel-2 chip shows a PV-like spectral cue, as a count.

**m9. Stale constant comment.** `src/bo/dl/pv_farmland.py:102` says "200 x 0.1607 <= 32 EECU-h"; the corrected row
gives 32.14 with cap 33. `EECU_H_PER_SITE` is hard-coded rather than `pool_ee.SITE_COST_S / 3600`. Fix: import the
constant and correct the comment.

## Conformance notes (no finding)

- Reading (14): `timing_stop_fired` reads only stops with `task_a_set == "task_b_step1_struct"`; `taska_stopped` is
  fixed before the Task B stops are appended (`pv_fold0.py:1980` vs `:1997`), so a timing stop cannot change Task A;
  both lead p-values go to 1 before Holm and both readings become "not read (timing stop fired)", including the
  tail branch; values stay in `taskB_lead`; any stop still withholds every table. Matches the row. Tests cover all
  of this. The new pin covers the 2026-12-15 row; the farmland rows are correctly not matched by the pattern.
- Fold-0 isolation of the farmland work: the draw reads fold-0 coordinates only to exclude them; `pv._setup`
  loads folds 1 to 4 only (verified: folds present [1, 2, 3, 4]); `fit_transformer` raises on unlabelled or fold-0
  training rows; `splits_rows` trains on labelled rows only, so farmland rows (y = -1) are scored, never trained on;
  PT encoders exclude their validation fold and fold 0 (`load_pt`), so dev positives and farmland points are equally
  unseen by the encoder.
- Shards: fold-0 sample to `pv_ee/` under `pv_ee.pool_id(id)`, the path `pv_fold0` manifest and preflight read;
  large and farmland lists to `pv_ee_large/` and `pv_ee_farmland/`; no development loader globs `pv_ee/`.
- Quota: month total is read across all stages; `--max-eecu-h` above 125 is refused; runtime month cap equals the
  cap; fold-0 list capped at 174 sites. The guard works on logged estimates (batch mean x3), not on Earth Engine
  billing, as before.
- `quota.py` header change: append mode places the file position at the end, so `tell() == 0` only for a new or
  empty log; tested.
- No coordinate columns in the three new results files; `assert_no_coordinates` guards every farmland table.

## Verdict

Sign-off for the reading (14) change, the re-pin, the farmland draw and the refit check: no blocking findings,
exclusions verified on the drawn points, reproduction claim verified with working negative controls.
Before the January fetches, fix M1 (the plan's PV2 row cannot run as written) and record m4 (January limit).
The minor items can follow.
