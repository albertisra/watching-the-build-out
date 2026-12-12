# Red-team review: DL track, task D5 (supervised site-class baselines)

Reviewer: red-team-reviewer, 2026-12-10. Inputs: `src/bo/dl/{data,model,train}.py`, `tests/test_dl_{data,model}.py`,
`results/dl/d5_*`, `data/processed/dl/ee_r1_c32_2017-01_2026-10.json`, against `KICKOFF.md`, `CLAUDE.md`,
`docs/dl_plan.md`, `docs/dl_eval_protocol.md` (draft). No model retrained. Reviewer checks were read-only scripts in
the session scratchpad; they are not in the repository, so their numbers below are reviewer checks, not project results.

## What was verified (no finding)

* **Tests:** `uv run pytest tests/test_dl_data.py tests/test_dl_model.py -q`: 11 passed.
* **Fold 0 unreachable:** `load_dev` (train.py:83-99) drops fold 0 before subsetting `x`/`mask`; `cv_splits`
  (train.py:102-111) refuses fold 0 / role "test"; `summarise` asserts it (train.py:406). `d5_cv_predictions.csv`:
  656 rows, folds {1,2,3,4}, 0 fold-0 sites, fold column equals `blocks_v1.parquet`, no duplicate (site, model).
* **Spatial split:** in `blocks_v1.parquet` no `block_id` and no `cluster_id` sits in more than one fold; no
  `site_id` is duplicated across queue rows. 109 development blocks, 1 to 10 sites each.
* **Normalisation and epoch choice:** `channel_stats` on `train_idx` only (train.py:183); epochs chosen on an inner
  training fold (train.py:233-244), the outer fold is only scored (train.py:248-249).
* **Circularity:** only `x`, `mask` and `target` reach the models; `site_table` columns `reg_*`, `stratum`,
  `block_id` never enter `MonthStackDataset` or `gb_features`. Target = `technology` mapping (data.py:87-88);
  pilot strata take their technology, negatives map to none (checked by crosstab).
* **No interpolation:** missing pixels are 0 with mask 0 (data.py:68-73); fully missing months are key-padded and
  never encoded (model.py:97-104); GB keeps NaN (train.py:263-305).
* **Metrics recomputed** from `d5_cv_predictions.csv` match `d5_cv_summary.csv` / `d5_cv_metrics.csv` exactly:
  transformer pooled macro F1 0.6782, accuracy 0.6799; GB 0.5922, 0.5976; per-fold macro F1 identical; paired
  difference 0.0860; block-bootstrap paired interval reproduced (0.0310, 0.1390) by `paired_diff_ci`, and an
  independent re-implementation with another seed gave (0.034, 0.138). Pairing uses the same group draws for both
  arms (train.py:351-352). Correct.
* **Scope:** no coordinates in any `results/dl/d5_*` file.
* **Mask shortcut, first probe (reviewer check):** a HistGradientBoosting model on mask-only features (yearly
  Sentinel-2 and Sentinel-1 valid fractions, partial-cloud month shares, centre-minus-chip validity) under the same
  four folds reached pooled macro F1 0.35 (chance about 0.33). Coverage alone does not explain the 0.68.

## Findings (priority order)

### D5-1 (important) GB baseline is not the comparator the protocol registers; the 0.086 gain must not be read as DL2 evidence
Evidence: train.py:9-10, 259-314 (GB on yearly medians of raw chip medians/sd, fixed hyperparameters, no tuning,
300 iterations) vs `docs/dl_eval_protocol.md` 3.4 (Phase 4 allow-listed physics features, five summaries,
`default_grid` of `bo.models.detector`, tuned by the 3.3 criterion, 5 runs). The transformer gets an inner-fold epoch
selection (train.py:244); GB gets nothing equivalent (no `max_iter` selection). The difference `transformer_minus_gb`
macro F1 0.086 [block 0.031, 0.139] (`d5_cv_summary.csv` row 6) is therefore transformer vs an untuned same-cache
summary model. Fix: label the GB arm in all outputs and in `docs/dl_plan.md` D5 as "same-cache untuned GB, not the
DL2 comparator"; before any DL2 statement, add the 3.4 GB (physics features, tuned on the inner fold like the
transformer's epochs).

### D5-2 (important) Single seed, single run; intervals ignore training variance
Evidence: one run per fold (`d5_meta.json` folds.*.train_config.seed = 20261112); MPS training is not bit
deterministic; inner best epochs vary 6 to 23 (`d5_meta.json` fold3 best_epoch 6, fold1 23). The bootstrap
(train.py:331-353) resamples evaluation sites/blocks with fixed predictions, so the interval covers test-sample
variance only. Protocol 3.3 requires 5 runs with `SEED + r`. Fix: rerun with 5 seeds, report the mean over runs
and the seed spread, and recompute paired intervals per run (protocol 6.1).

### D5-3 (important) Shortcut probe of protocol 5.4.6 not run; one coverage asymmetry exists
Evidence: no mask-only transformer in train.py. Reviewer check on the cache: every battery site (positive and
pilot) has all 118 Sentinel-1 months, while some negatives miss Sentinel-1 months (random negatives min 19, hard
negatives min 74 of 118); Sentinel-2 partial-cloud months average 23.3 for pv vs 31.7 battery and 30.8 none. The
mask-only GB probe above was near chance, but the transformer sees pixel-level masks (model.py:28, train.py:134),
which GB summaries cannot fully represent (bright battery roofs flagged as cloud would be both a real signal and a
masking artefact). Fix: implement the 5.4.6 probe (values zeroed, masks kept) in `src/bo/dl/`, report its
development macro F1 next to 0.678, and a values-only arm with masks set to 1.

### D5-4 (important) Leakage tests required by protocol 5.1 and 5.4.2 are missing
Evidence: tests cover `cv_splits` on a synthetic table (test_dl_model.py:67-90) but not `load_dev` dropping fold 0
from the real arrays, nor the "perturb held-out tensors, stats unchanged" test for `channel_stats`
(test_dl_data.py:52 only checks masked pixels). No test for `bootstrap_ci`/`paired_diff_ci` (grouping and pairing).
Fix: add the three tests.

### D5-5 (important) Results tables lack quantity type, population and interval method; per-site rows in results/
Evidence: `d5_cv_summary.csv`, `d5_cv_metrics.csv`, `d5_cv_by_stratum.csv`, `d5_cv_confusion.csv` have no
`quantity_type` column (protocol 8 requires it; it is only in `d5_meta.json`). `d5_cv_predictions.csv` holds 656
per-site rows keyed by `queue_id` under `results/`, which protocol 8 forbids ("no per-site rows under results/");
the repository is public. Fix: add `quantity_type` ("detected"), `population`, `interval_method` columns; move the
per-site predictions to `data/processed/dl/`.

### D5-6 (minor) Population and guard differ from the protocol
Evidence: D5 scores all 328 development sites including 51 co-located and the "In Planung" sites; protocol 2.3
names a primary population without them. Reviewer recompute on that population (256 sites): transformer macro F1
0.703, GB 0.602. Train.py:54 uses its own deny-list rather than `bo.timeline.assert_no_registry_inputs` (protocol
2.2.3; missing `registr`, `mastr`, `power`, `kwh`, `inbetrieb`), and train.py:94 calls the guard on the constant
`ALLOWED_INPUT_ARRAYS`, which is tautological. Fix: report both populations; call the shared guard on the actual
frames passed.

### D5-7 (minor) Temporal hold-out not applied
Evidence: classification uses all months to 2026-10 (protocol 2.4, DLA2); `KICKOFF.md`/`CLAUDE.md` leakage guard asks
for a 12-month temporal hold-out. The deviation is declared in the draft protocol, but DLA2 is not yet in
`docs/assumptions.md` (grep finds no DLA entry). Fix: register DLA1 to DLA11 before quoting any D5 number.

### D5-8 (minor) `docs/dl_plan.md` numbers not tied to the now existing file
Evidence: dl_plan.md:22-25 quotes "about 77 %", "80 units", "37 %" as not yet written by code;
`results/dl/registry_pipeline_by_size.csv` now exists. From it: battery In Planung >= 20 MW = 1501.4 + 8546.96 MW of
13082.3 MW = 76.8 % (matches), but units 48 + 34 = 82 (plan says 80), and the site-weighted share with a past
planned date is 265/700 = 37.9 %. Fix: cite the file and use its values. Overclaiming: D5 row (dl_plan.md:78)
states no number; fine. D5 is development evidence only and must be presented as such.

### D5-9 (minor) Architecture provenance
Evidence: `ModelConfig` defaults (model.py:24-35) and `TrainConfig` (train.py:57-67) were fixed before the
grid of protocol 3.3 exists; nothing shows whether they were chosen after viewing outer-fold scores. Fix: record
in the deviations log that D5 used one fixed configuration, chosen without outer-fold results, or nest the choice.

## Verdict

**Conditional sign-off** as development evidence. No blocking leakage or circularity found; metrics reproduce
exactly. Before any D5 number is quoted outside the working notes: D5-1 (relabel GB), D5-2 (5 seeds), D5-3
(shortcut probe), D5-5 (labels; move per-site rows), D5-7 (register assumptions).
