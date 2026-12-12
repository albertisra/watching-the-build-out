# Review: D8r fold-0 one-shot run (results)

Reviewer: red-team-reviewer, 2026-12-12. Scope: attempt `d8r-3bd9da120f`. Outputs `results/dl/d8r_fold0_summary.csv`,
`d8r_fold0_contrasts.csv`, `d8r_fold0_size_recall.csv`, `d8r_fold0_meta.json`, `results/dl/fold0_runs.csv`, run log
`~/Data/Power_Grid/runs/d8r_fold0.log`, checkpoints and `model_freeze.json` in `data/checkpoints/d8r_fold0/`, private
predictions `data/processed/dl/d8r_fold0/d8r_fold0_predictions.csv`, code `src/bo/dl/d8r_fold0.py`.
Specification: `docs/analysis_plan.md` Section 16 (final bullet) and the two Section 13 rows of 2026-12-12 on D8r
(lines 424, 425); `docs/dl_eval_protocol.md` 2.3, 5.3, 5.4.7, 6.1; `docs/reviews/d8r-fold0-code.md`.
`run` and `reeval` were not executed (`reeval` would refuse anyway: the attempt is completed and tables exist; it also
writes to the real log). Instead a scratch script (session scratchpad, `recheck.py`) read the saved predictions and the
fold-0 evaluation truth through `load_eval_labels` (site table only; no imagery, no feature values, no training), and
recomputed every table with (a) sklearn `f1_score` and an independent block bootstrap and (b) the module's pure
`evaluate` function. Nothing in `results/`, `data/` or the run log was written by this review.

## Checks and what was found

1. **Fold 0 loaded once, after the freeze: holds.** Log rows (UTC): `started` 19:44:27, `freeze_written` 21:03:18,
   `fold0_scoring` 21:03:18, `completed` 21:03:26; no other D8r row, no `refused`, `rehearsal` or `recovery` row for
   this attempt. `model_freeze.json` `written_utc` 21:03:17.56; all 20 checkpoints have mtimes 14:57 to 16:03 local
   (UTC-5, so before 21:03 UTC); the predictions file is 21:03:25 UTC, after `fold0_scoring`. `started` plus
   `total_s` 4738.7 (meta) gives 21:03:26, the `completed` time. `load_fold0` is the only fold-0 reader and is called
   once in `_run` (`d8r_fold0.py` ~772), after `_event("freeze_written")`. Freeze SHA-256 recomputed:
   `26d9a171...`, equal to the log and meta. Every checkpoint SHA-256 matches the freeze; the code hashes of all 12
   files in the freeze equal the current files; the protocol hash and the features-table hash are unchanged.
2. **One-shot: respected.** One attempt, one `fold0_scoring`, one `completed`; `meta.reeval` is null.
3. **Configuration as frozen: matches.** Freeze record: training folds 1 to 4, 328 sites (96/120/112), seeds
   20261122 to 20261126 (`SEED + 10..14`), fractions 1.0 (328 sites) and 0.25 (82 sites, 24/30/28). Each run has four
   early-stopping epochs and a refit at the median rounded half up; all ten checked by hand (e.g. [16, 15, 9, 17] ->
   16, [8, 18, 5, 5] -> 7, [5, 9, 16, 14] -> 12), and `refit_n_epochs_run` equals the refit epoch. GBp: inner folds
   [1, 2, 3, 4], 8 grid scores per run, the chosen index is the earliest within 0.01 of the best in all ten runs
   (checked from the recorded inner macro F1). No tuning record names fold 0.
4. **Decision rule and intervals: as Section 16.** B = 10,000, seed 20261112, 27 fold-0 blocks, 0 dropped
   replicates in the main bootstrap and in all 10 MCSE repeats (seeds 20262113 to 20262122). 100 %: delta -0.0379,
   97.5 % [-0.1718, 0.1101], MCSE 0.0017 / 0.0014 -> inconclusive (correct). 25 %: delta -0.1237, 97.5 %
   [-0.2072, -0.0161], MCSE(U) 0.0016, -U = 0.0161 > 2 MCSE = 0.0032 -> "GB better" (correct); the U bound of all ten
   repeats lies in [-0.0164, -0.0115], so the sign is stable to Monte Carlo error. Overall: no pooled verdict
   (correct; the cells differ). DL2 reading: 100 % neither non-inferior (L < -0.05) nor evidence against
   (U > -0.05); 25 % not "evidence against" (U = -0.016 > -0.05) but |delta| >= 0.05.
5. **Stop rules: evaluated as recorded.** 28 checks: 12 active macro F1 >= 0.95 checks (3 populations x 2 arms x 2
   fractions, highest single run; highest observed 0.757, GBp 25 % primary); none fired. 16 recall checks in the
   1 to 5 MW cells recorded as inert with n 6 (pv) and 5 (battery) on the primary population and 9 and 6 on the 82-site
   stratum-truth population, exactly as Section 13 row (b) of 2026-12-12 says; no substitute rule applied. Section 16's
   own |delta| >= 0.25 rule is not applied, which the earlier code review found consistent with the frozen bullet
   ("stop rules of protocol 5.4.7"); |delta| is at most 0.124 in any case.
6. **I1 secondary scoring: as recorded.** `all_fold_sites` uses protocol 2.3(a) (12 co-located sites, a pv or battery
   prediction counts as correct); `all_fold_sites_stratum_truth` is the extra row. Recomputed independently: SC 0.6938,
   GBp 0.7138 at 100 %, SC 0.5831, GBp 0.6773 at 25 %, equal to the summary.
7. **Numbers internally consistent: yes.** Independent sklearn recompute of the primary arm means: SC 0.689431 /
   0.553241, GBp 0.727284 / 0.676937 (100 % / 25 %), deltas -0.037853 / -0.123696, per-run deltas identical to
   `macro_f1_diff_per_run`. Re-running `evaluate` on the saved predictions reproduces the contrasts, summary and
   size-recall tables exactly (max absolute difference 0.0 on every numeric column, 64 size rows). An independent
   block bootstrap (own RNG, B = 2,000) gives 97.5 % bounds [-0.170, 0.113] and [-0.205, -0.013], close to the
   reported ones. Populations: primary 65 sites (24 none, 20 pv, 21 battery) in 27 blocks, all role "test", matching
   protocol 2.3.
8. **Quantity labels and aggregates: correct.** Every table carries `quantity_type` "detected; fold-0 test,
   one-shot"; registry size class is labelled observed and used as a stratifier only. No site id or coordinate in
   `results/`; per-site predictions stay in `data/processed/dl/d8r_fold0/`.

## Findings

**I-R1 (important) "Development advantage did not carry to the test set" is not supported.** `docs/STATUS.md:367`.
The D8r development primary cells were inconclusive in both directions (`results/dl/d8r_contrasts.csv`: +0.027
[-0.041, 0.094] at 100 %, -0.017 [-0.069, 0.033] at 25 %). The +0.061 / +0.084 development "advantage" of D8 was
against the same-cache GB (GBs), not GBp. Fix: replace with "The D8r development contrasts were inconclusive in both
cells; on fold 0 the 100 % cell is inconclusive and the 25 % cell favours GBp." Use the same wording in the write-up.

**I-R2 (important) GBp at 100 % is one model, not five.** `d8r_fold0_summary.csv` row gbp 1.0: SD over runs 0.0,
min = max = 0.7273; the five saved GBp 100 % probability arrays are identical (recheck script). With early stopping
off and the full training set, `random_state` has no effect on `HistGradientBoostingClassifier`, so the "mean over 5
runs" of GBp at 100 % has no seed variation (the same holds in development, `results/dl/d8r_summary.csv`). The
bootstrap resamples blocks only and holds runs fixed, so neither cell's interval includes training-seed variance. At
25 % the per-run deltas range from -0.272 to +0.016 (one of five runs favours SC). Not a protocol breach (Section 16
fixed this design), but the write-up must say: "intervals reflect spatial sampling of the 27 test blocks for these
five fixed runs; they do not include retraining variance; GBp at 100 % is deterministic."

**M-R1 (minor) Inert-rule note overstates the protocol 6.1 fact.** `d8r_fold0.py` `INERT_NOTE` and every inert
entry in `d8r_fold0_meta.json` say "every fold-0 size cell is below 10". The 82-site stratum-truth population has
battery 5 to 20 MW cells with n = 10 (`d8r_fold0_size_recall.csv`, rows 37, 45, 53, 61, which carry intervals). The
statement is true for every 1 to 5 MW cell (n 5, 6, 6, 9), which is what matters, so the stop-rule status is right.
Fix: in the write-up say "every 1 to 5 MW cell has fewer than 10 sites (n 5 to 9)"; leave the tables as written.

**M-R2 (minor) `protocol_6_3_reading` "below the 0.05 margin" at 100 % can be misread as "no meaningful
difference".** The 97.5 % interval [-0.172, 0.110] includes differences of 0.05 and more in both directions; the
transformer is not shown non-inferior. Fix: write-up wording "non-inferiority not shown; a difference of 0.05 or more
either way is not ruled out".

**M-R3 (minor) The protocol is a draft.** `docs/dl_eval_protocol.md` Section 0 still reads "Draft of 2026-12-10, not
frozen"; the hash was pinned in code (`PROTOCOL_SHA_PINNED`), as disclosed in the meta and Section 13 row (c). This
run is the D8r Section 16 test, not a DL1 to DL5 confirmatory test of the protocol. Fix: say so in the write-up, and
keep the existing disclosure that fold 0 was used once before by the Phase 4 physics track (protocol Section 0).

**M-R4 (minor) Size-class recall is points from 2 to 10 sites.** Values such as SC recall 1.0 for pv 20 to 100 MW
(n 8, 82-site population) or GBp 1.0 for pv 1 to 5 MW (n 6, primary) must not be quoted as findings. Fix: report
only with n and without ranking.

No leakage path was found; nothing looks too good to be true (best arm-mean primary macro F1 0.727, below the
0.95 stop level and in line with the development level of the arms).

## Test suite

`uv run pytest -q` (full suite), run by this reviewer on 2026-12-12: exit code 0 (no failure or error; the progress lines show 3 skipped and 4 expected failures, `s` and `x`; the pass-count summary line was not printed in the captured output and is not quoted).

## Verdict

**Valid. Sign-off; no blocking finding.** The run is the frozen Section 16 configuration, fold 0 was read once after
the model freeze, the decision rule, intervals, MCSE and stop rules are applied as registered, and every reported
number reproduces from the saved predictions. I-R1 and I-R2 must be fixed in `docs/STATUS.md` and the write-up before
the result is published.

**Safe wording.** "On the 65-site fold-0 primary population (27 blocks of 50 km; detected, one-shot test of the
configuration frozen in Section 16), the scratch transformer minus the physics-feature gradient boosting gave macro F1
-0.038 at 100 % labels (97.5 % block-bootstrap interval -0.172 to 0.110, inconclusive; non-inferiority not shown) and
-0.124 at 25 % labels (-0.207 to -0.016), which meets the pre-registered rule for 'gradient boosting better' in that
cell. There is no pooled verdict. The intervals cover spatial sampling of the test blocks for five fixed training
runs, not retraining variance; with 65 sites, differences of 0.05 either way at 100 % are not excluded."
