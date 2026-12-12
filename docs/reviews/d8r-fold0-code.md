# Review: D8r fold-0 run code before the one-shot run

Reviewer: red-team-reviewer, 2026-12-12. Scope: `src/bo/dl/d8r_fold0.py`, `tests/test_d8r_fold0.py`, reused
`src/bo/dl/{d8r,train,model,data,d6,guards}.py`, dry-run outputs in the session scratchpad (`d8r_fold0_dry/`).
Specification: `docs/analysis_plan.md` Section 16 (final bullet "Frozen configuration for a single later fold-0
run", stop rules), Section 13 row "Author go for the single D8r fold-0 run" (2026-12-12), `docs/dl_eval_protocol.md`
2.3, 5.3, 5.4.7, 6.1. `run --author-go` was not executed. No fold-0 imagery, feature or class target was read by the
reviewer; `check` reads fold-0 ids, blocks and the two population filter columns only.

## What was run

* `uv run python -m bo.dl.d8r_fold0 check`: Section 16 hash OK (`1df92ee3...`), 0 D8r rows in the log (the log file
  `results/dl/fold0_runs.csv` does not exist yet), no model freeze; 328 training sites (82/82/83/81 per fold;
  96 none, 120 pv, 112 battery); 25 % subsample 82 sites for every r; fold 0: 82 sites, 27 blocks, primary 65 sites
  in 27 blocks (matches protocol 2.3: 21 + 20 + 24 = 65), all 82 in the cache and in the feature table, all role
  "test". Plan: 50 transformer fits, 330 GB fits, B = 10,000, seed 20261112, 10 MCSE repeats.
* `uv run pytest tests/test_d8r_fold0.py`: 13 passed. Full suite: see the end of this file.
* Independent recompute from the dry-run predictions (`private/d8r_fold0_predictions.csv`, stand-in fold 4, 81
  sites, primary 65 in 27 blocks, sklearn `f1_score`): arm means SC 0.7163 / 0.5610, GBp 0.6581 / 0.6042 at 100 % /
  25 %; deltas +0.0581 and -0.0431. Identical to `d8r_fold0_summary.csv` and `d8r_fold0_contrasts.csv` of the dry run.
* The body of `load_fold0` (never run by the dry run) was executed in a scratch copy with fold 4 substituted for
  fold 0 and the role check relaxed: shapes (81, 118, 8, 32, 32), 250 GBp columns, 65 primary, no missing cache
  sites; arrays, physics summaries and primary flags identical to the development loader for the same sites. So the
  fold-0 loader works and the GBp summaries do not depend on which other sites are loaded (no cross-site statistic).

## Answers to the nine questions

1. **Training config: matches.** Seeds `SEED + r`, r = 10..14 (`d8r.SEEDS_R`, disjoint from prior offsets via
   `assert_new_seeds`); fractions 1.0 and 0.25 via `d6.subsample(train_all, y, f, r, 5)` over all development rows
   (`d8r_fold0.py:602`); four early-stopping fits, each development fold once as the stopping fold
   (`train_sc`, :354-357), D5 `TrainConfig` defaults and `model_config`; refit on all training rows for
   `median_epoch` = median of the four best epochs rounded half up via `Decimal` (:98-107, tests cover x.5 cases);
   `_fit` computes `channel_stats` from its own `train_idx` (train.py:239), so each stopping fit uses its three folds
   and the refit uses the (sub)sampled training sites of folds 1 to 4. Early stopping monitors the class-weighted
   validation loss on all rows of the stopping fold, as D5.
2. **GBp tuning and refit: matches.** `tune_gbp` with outer = 0: leave-one-fold-out over folds 1 to 4 of the
   (sub)sample, scored on primary-population rows of the held-out fold, mean `fast_metrics` macro F1, earliest entry
   within 0.01; refit on the full (sub)sample (:364-374). Grid, `min_samples_leaf` 20, `l2` 1.0, no early stopping,
   balanced weights, `random_state SEED + r`. Tuning records are checked for the outer fold and fold 0.
3. **Populations: primary matches; secondary truth does not follow protocol 2.3(a)** (finding I1).
4. **Bootstrap and decision: matches.** `block_weights(blocks, 10000, SEED)`, one draw vector shared by both arms and
   all runs, runs averaged per replicate; 97.5 % percentile bounds for the two primary cells, 95 % elsewhere; drop
   rule 5 %; MCSE = SD (ddof 1, as the development code) of each bound over seeds `SEED + 1000 + i`, i = 1..10;
   `decide` and `overall` are the Section 16 rule; protocol 6.1 not-estimable guard applied.
5. **Stop rules.** The frozen bullet says "stop rules of protocol 5.4.7"; "as above" covers cells, intervals, MCSE
   and decision rule only. Section 16's own development stop rules, including |delta| >= 0.25, are therefore not
   required, and adding them now would itself be a change to the frozen configuration (it would need a deviation
   entry). The two that remain meaningful are already enforced elsewhere: tuning records naming fold 0 raise, and
   `assert_disjoint` checks site, block and 2 km cluster. "Highest single run" for the F1 >= 0.95 rule is stricter
   than the protocol's arm metric (mean over runs, protocol 3.3) and identical to the development implementation;
   acceptable, but say so in the meta (M1). The recall rule is inert on fold 0 as implemented (I2).
6. **One-shot and `recover`: safe.** A `fold0_scoring` row is written before `load_fold0` (:641-644); any such row
   blocks every later attempt and makes `recover` refuse; `recover` only releases rows written before fold 0 was
   touched, which protocol 5.3 allows. Refused and rehearsal rows do not block. Residual risks in M2, M3.
7. **Fold-0 isolation: holds.** Fold 0 is read only in `load_fold0`, called once after `freeze_written`; training,
   tuning, subsampling, normalisation and epoch choice use `load_dev` (fold 0 and fold-0-adjacent blocks/clusters
   refused by `assert_dev_table`), `load_phys` (filtered to development ids), and `primary_flags` reindexed to
   development ids. `run` does not call `check`/`fold0_counts`.
8. **Log row: columns and events match protocol 5.3.** The refusal on a protocol-hash mismatch is missing (I3).
9. **Outputs: aggregates only, labels correct.** Results tables carry `quantity_type` "detected; fold-0 test,
   one-shot"; registry size class is labelled observed and used as a stratifier only; per-site predictions go to
   `data/processed/dl/d8r_fold0/`. Minor labelling issues in M4.

## Findings

**I1 (important) Secondary population truth.** `evaluate` scores all fold-0 sites against the stratum class
(`d8r_fold0.py:402`, meta design note "as Section 16"). The frozen bullet sends evaluation to "the fold-0 primary
population of protocol 2.3 (secondary all fold-0 sites)", and protocol 2.3(a) defines that fold-0 secondary:
"co-located sites scored correct if the predicted class is any technology present in the registry at that chip".
Section 16's stratum-class truth was written for the development secondary. Fix: for the `all_fold_sites`
population, per run, set the truth of a `reg_colocated` site to the predicted class when that prediction is pv or
battery, else the stratum class (per-run truth vectors in `fast_metrics` and `arm_boot`); keep the stratum-class
version as an extra row named e.g. `all_fold_sites_stratum_truth` for comparability with D8r development. Secondary,
no decision, so it does not change the primary verdict; do it before the run so it is not chosen afterwards.

**I2 (important) Recall stop rule cannot fire on fold 0.** The rule requires at least 10 sites in the 1 to 5 MW(p)
cell (`d8r_fold0.py:453`); protocol 6.1 records that every four-class size cell on fold 0 is below 10, so this guard
is inert and only the F1 >= 0.95 rule protects the run. Section 16 words it as "a technology with at least 10
sites", protocol 5.4.7 as "on fold 0 with n >= 10". Fix (choose one before the run and write it in the meta design
note and the Section 13 log): (a) keep the cell reading and state that the rule is inert on fold 0; or (b) apply n >=
10 to the technology in the population (pv 20, battery 21 primary) and fire on recall 1.0 in its 1-5 MW cell. (b)
is closer to the Section 16 text but can stop on a cell of two or three sites. Also apply it to the secondary
population, as the F1 rule is (currently primary only, :434-455).

**I3 (important) No protocol-hash refusal.** Protocol 5.3: the scorer "refuses to start ... if the protocol hash
differs from the frozen one". The code records `protocol_sha256` in every row and in the freeze but never compares
it. Fix: pin the expected SHA-256 of `docs/dl_eval_protocol.md` (current file, identical to HEAD, gives
`6cebbcce...` in the dry-run log) as a constant or in a small record written now, refuse in `preflight` if it
differs, and re-check it at `freeze_written` and `completed`.

**M1 (minor) F1 stop uses the run maximum.** Conservative and as in the development code, but the meta note says
"any run macro F1", not the arm mean of protocol 3.3. State in the meta that the maximum is used deliberately.

**M2 (minor) One-shot state lives in one untracked CSV.** Deleting `results/dl/fold0_runs.csv` resets the guard,
and `append_log` rewrites the whole file (:176-181) instead of appending, so a crash during the write can truncate
it. Fix: open in append mode (header only when new); additionally refuse if `REAL_PRIVATE/d8r_fold0_predictions.csv`,
any `REAL_OUT/d8r_fold0_*` file, or any `REAL_CKPT/model_freeze*.json` exists without a matching recovery row.

**M3 (minor) A crash after `fold0_scoring` burns the shot with no result.** Correctly blocked, but predictions are
saved before `evaluate`. Consider a `reevaluate` command that recomputes tables from the frozen predictions only
(no retraining, no reload), allowed only if no table was written and logged as such. Also add the fold-4 stand-in
execution of `load_fold0` (done ad hoc by this review) as a test, e.g. a `fold` argument to `load_fold0`.

**M4 (minor) Output labels.** `d8r_fold0_size_recall.csv` has no `interval` column although its intervals use
B = 2,000 (the development table says so); the summary table's interval text mentions 97.5 % though every summary
interval is 95 %. `code_sha256` covers only `src/bo/dl/*`; add `bo/models/detector.py`, `bo/features/allowlist.py`,
`bo/models/assemble.py`, `bo/models/guards.py`, `bo/timeline/guard.py`. `code_commit` will read `+dirty`
(module untracked); the file hashes in the freeze carry the provenance, which is acceptable given the no-commit rule.

**M5 (minor) MCSE repeats do not apply the 5 % drop rule** (:483-489). Negligible with 27 blocks and about 20 sites
per class, but count the dropped replicates of each repeat in the row.

## Verdict

No blocking finding. No leakage path from fold 0 into training, tuning, normalisation, subsampling or epoch choice was
found; the dry run reproduces exactly; the one-shot and recovery logic matches protocol 5.3. Go for the real run once
I1, I2 and I3 are resolved (I2 may be resolved by a recorded decision alone) and the test suite passes again. The
minor items are recommended, not required.

## Test suite

`uv run pytest -q -x` (full suite) exited with code 0: no failure. The pass count was cut off by the output pipe and
is not quoted here. `tests/test_d8r_fold0.py`: 13 passed.
