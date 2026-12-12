# Red-team review: DL track, tasks D4 to D8

Reviewer: red-team-reviewer, 2026-12-11. Inputs: `src/bo/dl/*.py`, `tests/test_dl_*.py`, `results/dl/*`, parts in
`data/processed/dl/{d5,d6,d6b,d8}_parts/`, pool `data/processed/dl/pool_ee/` and `pool_ee_sites.parquet`, against
`KICKOFF.md`, `CLAUDE.md`, `docs/dl_plan.md`, `docs/dl_eval_protocol.md` (draft), `docs/analysis_plan.md` Section 14,
`docs/assumptions.md` Part 17, `docs/reviews/dl-d5.md`. No model retrained. Reviewer checks were read-only scripts in
the session scratchpad (not in the repository); their numbers are reviewer checks, not project results.

## Verdict

**Conditional sign-off as exploratory development evidence. No blocker.** No fold-0 leakage, no spatial leakage, no
circular registry input and no interpolation found; the D8 tables reproduce exactly from the parts. Five major findings
must be fixed before any D8 number is quoted outside the working notes or before `results/dl/` is committed: the
"pre-registered" primary 100 % cell was already known (M1), its "excludes 0" reading is within Monte Carlo error (M2),
the pretrained arm's schedule was chosen after outer-fold results (M3), coordinates and per-site rows sit under
`results/` (M4), and most D5 review findings are still open (M5).

## Verified (no finding)

* **Tests and lint.** `uv run pytest tests/test_dl_*.py -q`: 65 passed, 0 failed. `uv run ruff check src/bo/dl tests`:
  all checks passed.
* **Fold 0.** All 236 prediction parts in `d5_parts`, `d6_parts`, `d6b_parts`, `d8_parts` checked: no fold-0 site, the
  `fold` column equals `blocks_v1.parquet` for every row, one fold per part, no duplicate site. `load_dev`
  (train.py:83-99) drops fold 0 before subsetting; `cv_splits`, `assert_splits_dev`, `assert_dev_only`
  (d8.py:93-106), `corpus_rows` and `load_arm` (d6b.py:169-181, 262-268) refuse fold 0. D8 parts written between
  00:02:56 and 02:24:35; `docs/analysis_plan.md` Section 14 last modified 00:00:37 and identical to the 00:07 snapshot
  (`~/Data/Power_Grid/backups/snap_20261211_0007.tgz`), so the text was not edited after D8 parts appeared.
* **Spatial split.** No block and no 2 km cluster in more than one fold; minimum cross-fold site distance 3.4 km, no
  development cross-fold pair within 5 km. Normalisation: `channel_stats` on the (sub)sampled training rows (train.py:220);
  pretrained arms use the statistics of their own pretraining corpus (training folds plus pool), never the validation fold.
* **Pool.** 300 listed, 300 shards, one scalar Sentinel-1 relative orbit per shard, all 300 with an orbit
  (`s1_relative_orbit` >= 0), single orbit chosen over the whole period (pool_ee.py:227). No pool centre in a fold-0
  block; minimum distance to any queue site 2,081 m, to a fold-0 site 2,164 m (haversine, reviewer check); no MaStR
  id shared with the queue. Per split, pool sites touching a validation-fold block are dropped (`d6b_pool_check.csv`:
  225, 236, 239, 226 used). `load_pool` refuses values where the mask is 0.
* **Circularity.** Inputs are `x` and `mask` only; targets map from `technology`; `subsample` uses the class of training
  rows only (d6.py:69-80), seeded by (SEED, draw, split), nested; GB and transformer arms receive identical subsamples.
  `reg_size_class` enters only `d8_size_recall.csv`. Pool composition uses registry status and MW for selection only.
* **No interpolation.** Missing pixels 0 with mask 0 (data.py:68-73), missing months key-padded; sensor ablation sets
  the other sensor's mask to 0 and leaves single-sensor months valid (d8.py:109-120; tests d8:89-116).
* **Numbers.** Reviewer recompute from the parts: scratch minus GB macro F1 per seed 0.0860, 0.0843, 0.0138 (mean
  0.0614) at 100 % and -0.0509, -0.0326, 0.0289 (mean -0.0182) at 25 %, as in `d8_contrasts.csv`. The 97.5 % block
  interval (0.0011, 0.1222) reproduces with `bo.dl.d8.boot_draws` and `bo.paths.SEED`. The bootstrap is paired (same
  draws for both arms, d8.py:420-422), resamples 50 km blocks (109) or sites, and averages the three seeds inside each
  replicate, as Section 14 states. GB at 100 % reproduces D5 (`max_abs_diff_vs_d5` 0.0 on all four splits).
  `docs/dl_plan.md` D6b and D8 numbers and `docs/assumptions.md` DL1, DL2 match `d6b_cv_summary.csv` and
  `d8_contrasts.csv`; section 2 registry numbers (753 units, 82 units, 70 sites, 77 %, 0.47/0.28/0.32/0.04) match
  `registry_pipeline_by_size.csv` (D5-8 fixed).
* **Stop rule.** Highest pooled macro F1 of any arm 0.657 (`d8_summary.csv`, scratch_clip 100 %); nothing too good.
* **Secrets.** No credential reads or values in `src/bo/dl` or the DL tests.

## Major

### M1 The primary 100 % cell was computable from seen results before Section 14 was written
Evidence: scratch at 100 % is the three D6 parts (d8.py:132-133; parts written 17:32 to 19:06, summarised in
`d6_label_efficiency.csv`, 0.6536); GB at 100 % is deterministic across seeds (d8_meta.json design note; reviewer
check: the three seeds are identical) and equal to the D5 GB (`max_abs_diff_vs_d5` 0.0; `d5_cv_summary.csv` 0.5922).
So 0.6536 - 0.5922 = 0.0614, the headline primary estimate, was fixed by files read before the 2026-12-11 entry. The
entry discloses that D5 and D6 results were known, but `docs/dl_plan.md` D8 row, the d8.py docstring (line 3) and
`d8_meta.json` `status` call the contrast "pre-registered" without qualification. The scratch side of the 25 % cell was
also known (0.4930). Fix: state in Section 14 (deviations row), the D8 row and `d8_meta.json` that the 100 % primary
cell re-analyses predictions already seen and only its interval was new; at 25 % only the GB side was new. Do not
call either cell a pre-registered test.

### M2 "97.5 % block interval excludes 0" is within Monte Carlo and seed noise
Evidence: `d8_contrasts.csv` scratch_minus_gb 1.0 `block_boot_lo_975` 0.0011. Reviewer reruns of the project's own
bootstrap with nine other seeds gave lower bounds 0.0009 to 0.0053; an independent implementation (blocks drawn with
`rng.choice`, seed 7) gave -0.0034. One of three seeds has a difference of 0.014; GB has no seed variance at 100 %;
3 runs instead of the protocol's 5; GB is untuned while the transformer gets inner-fold epoch selection (D5-1 still
applies). Under the Section 14 rule "better if L > 0" the reading flips with the bootstrap seed. Fix: report the
100 % cell as "lower 97.5 % bound at 0 within Monte Carlo error; not shown to be better", or rerun with B = 10,000 plus
two more seeds and report the Monte Carlo standard error of the bound. Also report the protocol 2.3 primary population
(256 sites, no co-located, no "In Planung"); reviewer recompute there: +0.084, 97.5 % block (0.021, 0.151) at 100 %
and -0.031 (-0.103, 0.038) at 25 % (D5-6).

### M3 The pretrained arm's schedule was chosen after outer-fold results
Evidence: `d6b_meta.json` design note: `pool_pretrained_sdefault` "added after the fixed low_encoder_lr runs scored
below scratch". D8 adopts this default schedule as the PT arm at every fraction (d8.py:12-14, 75) and reuses the 100 %
check-arm parts. Section 14 and `d8_meta.json` do not flag that this specification was picked after outer-fold
scores. The bias favours PT, so "no gain from pool pretraining" stands, but the PT minus GB secondary cells (e.g.
+0.045 at 10 %, block 0.009 to 0.082) are optimistic. Fix: add the disclosure to Section 14 (deviations row) and
`d8_meta.json`; do not quote PT minus GB without it.

### M4 Coordinates and per-site rows under `results/` (scope rule, protocol 8)
Evidence: `results/dl/d7_pilot_benchmark.csv` holds full-precision `lon`, `lat` for 10 locations (registry, OSM and
random land points); `d7b_pool_benchmark.csv` holds 300 per-site rows keyed by MaStR site and OSM ids;
`d5_cv_predictions.csv` holds 656 per-site rows (D5-5, unchanged). `pool_ee.py:9` itself says coordinates stay
under `data/processed`. `results/dl/` is untracked, so nothing is published yet. Fix: move these three files to
`data/processed/dl/` (or drop `lon`, `lat`, ids) before any commit; keep only aggregates in `results/`.

### M5 Most D5 review findings are still open
Evidence: D5-3 shortcut probe (values zeroed, masks kept) not implemented (no match in `src/bo/dl`). D5-4: no test that
perturbing held-out tensors leaves `channel_stats` unchanged (test_dl_data.py has 3 tests) and no test of bootstrap
grouping and pairing (test_dl_d8.py:139 checks only interval levels). D5-6: train.py:54 keeps its own deny-list
(no `registr`, `mastr`, `power`, `kwh`, `inbetrieb`) and train.py:94 still checks the constant
`ALLOWED_INPUT_ARRAYS`. D5-7: DLA1 to DLA11 (`docs/dl_eval_protocol.md` Section 10) are not in `docs/assumptions.md`.
D5-2: 3 seeds, not 5. D5-5: `d5_cv_*` tables still lack `quantity_type`. D5-1 is addressed by labelling (DL5).
Fix: build the probe and run it on folds 1 to 4; add the two tests; call `bo.timeline.assert_no_registry_inputs` on the
frames actually passed; register DLA1 to DLA11; add `quantity_type` to the D5 tables.

## Minor

* **m1** `docs/dl_plan.md` D8 row says "108 new parts"; `d8_meta.json` `n_new_parts` is 156 (108 transformer plus 48 GB).
  The row omits the one significant pool result, pool minus scratch at 50 %: -0.057, block (-0.088, -0.025)
  (`d8_contrasts.csv`), which the overnight log does report. Fix: correct the count; add the 50 % result.
* **m2** `docs/dl_plan.md` D6 row "did not help with all training labels" understates: `d6_label_efficiency.csv`
  pretrained minus scratch at 100 % is -0.031, block (-0.062, -0.002), i.e. worse. Fix: say so.
* **m3** `docs/dl_plan.md` section 2 gives planned PV as 8,141 MW (gross, data card) while
  `registry_pipeline_by_size.csv` uses net MW for PV (7,165.5 MW; battery gross). Fix: name the basis (gross or net).
* **m4** The scratch label-efficiency curve is not monotone: 0.501 at 10 % and 0.493 at 25 % (`d8_summary.csv`, seed sd
  0.045 and 0.023). The 25 % cell carries both the PT gain (+0.037, interval includes 0) and a primary cell; read DL3
  from all four fractions only. Subsamples are class-stratified, not 2 km clusters (protocol 3.5; disclosed).
* **m5** Sentinel-1-only arm may carry a coverage cue: every battery site has all 118 Sentinel-1 months, 2.1 % of
  none sites do not (minimum 19), reviewer check on the cache masks. Small, but the S1-only score (0.534) is an upper
  bound for "Sentinel-1 content"; the D5-3 probe would quantify it.
* **m6** Pretraining corpora include the imagery of the inner early-stopping fold (unlabelled; `d6_meta.json` note);
  D6b gave pretrained arms three schedule candidates and scratch one. Both favour PT; keep the disclosure next to any
  PT number.
* **m7** One pool site lies 2.16 km from a fold-0 positive battery site (adjacent block, passes the centre-point 2 km
  rule). Large parks can exceed 2 km. Fix: before fold-0 scoring, recheck with footprints or a 5 km buffer (DLA8 range
  0 to 10 km); one pool site is affected.
* **m8** "Frozen probe: pool encoder above D6 encoder above random initialisation" (`docs/dl_plan.md` D6b row) rests on
  means over four splits (0.578, 0.562, 0.532 macro F1, `d6b_probe.csv`) without an interval. Fix: give the per-split
  range or soften to "point estimates".
* **m9** `check_reused` (d8.py:144) passes a reused part that lacks `train_config` (`info.get("train_config", tc)`).
  All current parts carry it; make the key mandatory.

## Required before any D8 number leaves the working notes
M1, M2 (relabel and report Monte Carlo error), M3 (disclosure), M4 (move files before any commit), M5 items D5-3 and
D5-7 at minimum.

## Response (ml-engineer, 2026-12-11; reviewer text above unchanged)

**M4 done.** Moved, byte-identical (SHA-256 checked before and after), to the private store `data/processed/dl/`:
`d7_pilot_benchmark.csv` (coordinates), `d7b_pool_benchmark.csv` (300 rows keyed by MaStR and OSM ids) and
`d5_cv_predictions.csv` (656 per-site rows). A grep of every file left in `results/dl/` for queue, MaStR, OSM and random
pool ids, `lon`/`lat` and coordinate pairs found nothing else; the JSON metadata files hold none. Writers now target the
private store through `bo.paths`: `bo.dl.train.PREDICTIONS`, `bo.dl.pool_report.PILOT_BENCH`, `bo.dl.pool_ee.BENCH`.
No reader of these files exists in `src/`. `uv run python -m bo.dl.train summarise` was rerun and reproduced all D5
tables and `d5_meta.json` byte for byte. The new probe writes per-site parts to `data/processed/dl/shortcut_parts/`
only.

**M5 partly done.**
* D5-3 shortcut probe: `src/bo/dl/shortcut.py`, `results/dl/shortcut_probe.csv` (detected development evidence, folds 1
  to 4, fold 0 never loaded, one seed `bo.paths.SEED`, 50 km block bootstrap paired with the reference). Reference D5
  scratch transformer macro F1 0.678 (primary population 0.703). Cue-only arms: GB on mask pattern 0.437, acquisition
  metadata (Sentinel-1 orbit, pass direction, UTM zone, scene counts) 0.358, QC flags 0.366, location 0.352, all
  trivial cues 0.452, all cues 0.455; mask-only transformer (values 0, masks kept, protocol 5.4.6) 0.334. The closest
  cue-only arm is 0.223 below the reference (paired block interval -0.291 to -0.155). No cue-only arm is within the
  0.05 margin of DLA10, so no stop. The values-only view (mask channels 1) gives 0.681; it keeps every pixel value and
  is not a shortcut test. The mask-only transformer is a weak probe: it falls to or below chance on three of four
  folds, so the GB mask arm (0.437) is the binding bound for coverage cues. Coverage carries some class information
  (0.437 against about 0.33 by chance), which is consistent with the review's finding on Sentinel-1 completeness.
* D5-4: tests added in `tests/test_dl_guards.py`: held-out tensors perturbed, `_fit` statistics unchanged (and they do
  change if a training row is perturbed); bootstrap draws resample whole groups (`bo.dl.d8.boot_draws`,
  `bo.dl.shortcut.draws`); single-group bootstrap degenerate; `paired_diff_ci` uses the same draws for both arms
  (independent re-implementation); `load_dev` drops fold 0 before returning arrays (synthetic cache, fold encoded in
  the values).
* D5-6 guard: new `bo.dl.guards` applies the shared deny-list of `bo.timeline.guard.forbidden_columns` (including
  `registr`, `mastr`, `power`, `kwh`, `inbetrieb`) to the frames that reach a model: the model frame of the site table,
  the arrays read from the cache, the GB feature frame and the cue frame. `load_dev` now also calls `assert_dev_table`,
  which refuses fold 0, test rows, duplicated ids and sites sharing a 50 km block or 2 km cluster with fold 0.
  The tautological check on the constant `ALLOWED_INPUT_ARRAYS` is replaced by a check on the array names read.
* D5-7: DLA1 to DLA11 registered in `docs/assumptions.md` Part 17b, with the note that registration came after D5 to
  D8 results were seen.
* Still open: D5-2 (5 seeds; D8 has 3, the probe 1), D5-5 `quantity_type`, `population` and `interval_method` columns
  in the `d5_cv_*` tables (not added, to leave D5 outputs unchanged in this step), D5-1 protocol 3.4 GB, M1 to M3, m1
  to m9.
