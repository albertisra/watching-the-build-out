# Deep learning track: plan (draft, local only)

Status: draft of 2026-12-10, written before any deep learning model is trained. Started by the author's
decision of 2026-12-10. Local only: nothing is committed or pushed until the author says so.

## 1. Goal

Build a PyTorch model that watches large planned energy projects from Sentinel-1 and Sentinel-2 time series
and reports, per site and month, the construction state (field, cleared, under construction, built). The
research question:

> Does self-supervised pretraining on unlabelled Sentinel time series let a small temporal transformer detect
> and date utility-scale construction with few labels better than the existing gradient-boosted detector on
> physics features?

The answer is reported whichever way it falls.

## 2. Why this direction (observed, registry export of 2026-11-16)

* Planned battery units ("In Planung"): 753 units, 13,082 MW gross; planned ground PV: 664 units, 8,141 MW gross (the pipeline table `results/dl/registry_pipeline_by_size.csv` uses net MW for PV and gross MW for batteries)
  (`docs/data_card_registry.md`, section 3).
* Planned battery sites from 20 MW (82 units, 70 sites) hold 10,048 MW, about 77 % of planned battery MW. The
  share of planned sites whose planned commissioning date is already past is 0.47, 0.28, 0.32 and 0.04 in the
  1-5, 5-20, 20-100 and >=100 MW classes (`results/dl/registry_pipeline_by_size.csv`).
* The Phase 4 human labels show that visual identification on the current panels is hard (2 of 178 author
  rows at confidence 3, `data/labels/labels.csv`); a model that learns from the full monthly stack, not from
  a rendered picture, is the natural next step.

## 3. Data

* **Labelled set:** the 410 queue sites with chip stores in `data/chips/ee_r1/` (64 x 64 px at 10 m, months
  2015-01 to 2026-10, Sentinel-2 B02 B03 B04 B08 B11 B12, Sentinel-1 VV VH, one relative orbit per site).
  Strata: 120 positive battery, 120 positive PV, 60 hard negatives, 60 random negatives, 50 pilot
  (`data/processed/labels/queue_round1_strata.parquet`). Spatial folds 0 to 4 from
  `data/processed/splits/blocks_v1.parquet`.
* **Unlabelled pool (later):** registry sites without chips and OSM look-alike candidates
  (`data/processed/labels/osm_hard_negative_candidates.parquet`), fetched from Planetary Computer (free).
  Limited by disk: 6.5 GB free on 2026-12-10, so the pool needs cropped, float16 stores or an external disk.
* **Targets:** site identity (battery, PV, none) from the registry stratum, never registry dates
  (circularity guard). Monthly state targets come only from imagery: self-supervised pretraining needs none,
  and the existing human and model labels serve as noisy fine-tuning and evaluation targets.
* Missing months (cloud, snow) stay missing and enter the model as a mask; they are never interpolated.

## 4. Model

1. Per-month encoder: a small CNN (or ViT patch embedding) over the 8 channels plus validity masks.
2. Temporal transformer over the month tokens, with a learned month embedding and a missing-month token.
3. Pretraining: masked reconstruction of hidden months and channels (masked autoencoder style).
4. Heads: site class (battery, PV, none) and a per-month state sequence.

Sized for an Apple M1 with 8 GB RAM (PyTorch MPS) or free Colab or Kaggle GPUs.

## 5. Baselines and experiments

* Baselines: the existing gradient-boosted detector (`src/bo/models/`), the HMM timelines
  (`src/bo/timeline/`), the same transformer without pretraining.
* Label efficiency: train on 10, 25, 50 and 100 % of the labelled training sites.
* Ablations: Sentinel-1 only, Sentinel-2 only, both; with and without pretraining.
* Metrics: recall and precision by size class, MW-weighted recall, calibration, months from detected start
  to registry commissioning (measured afterwards only).
* Validation: the existing spatial folds; folds 1 to 4 for development, fold 0 held out and scored once per
  registered model, as in Phase 4. Block bootstrap intervals.

## 6. Constraints

Free services only. No commits or pushes until the author says so. No invented numbers: every number in a
report comes from a results file. Aggregates only in anything public.

## 7. Tasks

| ID | Task | State |
|---|---|---|
| D1 | This plan | draft |
| D2 | Registry pipeline table by size class, written by code | done 2026-12-10: `src/bo/dl/registry_pipeline.py`, `tests/test_dl_registry_pipeline.py`, `results/dl/registry_pipeline_by_size.csv` |
| D3 | PyTorch in the environment, MPS check | done 2026-12-10: torch 2.15.0, MPS available |
| D4 | Dataset: chip stores to tensors with masks, normalisation from training folds only, tests | done 2026-12-10: `src/bo/dl/data.py`, `tests/test_dl_data.py`; cache `data/processed/dl/ee_r1_c32_2017-01_2026-10.npz` (410 sites, 118 months, 8 channels, 32 x 32 px) |
| D5 | Supervised baseline transformer on site class, folds 1 to 4 | done 2026-12-10: `src/bo/dl/model.py`, `src/bo/dl/train.py`, `tests/test_dl_model.py`; results `results/dl/d5_cv_summary.csv` (transformer vs same-cache gradient boosting, fold 0 unused) |
| D6 | Masked pretraining on the labelled sites (no labels used), then fine-tune | done 2026-12-10 (exploratory, folds 1 to 4, fold 0 unused): `src/bo/dl/pretrain.py`, `src/bo/dl/d6.py`, `tests/test_dl_pretrain.py`; masked month and sensor reconstruction, per split on the training folds' imagery only; 3 seeds per arm, scratch r0 = the D5 run. Pretraining lowered macro F1 with all training labels (-0.031; block interval -0.062 to -0.002 excludes 0, site interval includes 0) and gave a small, not significant gain at 25 %: `results/dl/d6_cv_summary.csv`, `d6_label_efficiency.csv`, frozen-encoder probe `d6_probe.csv`, `d6_meta.json` |
| D6b | Pool pretraining (300 Earth Engine pool sites outside fold-0 blocks and 2 km from fold-0 and queue sites, plus the training folds; validation-fold blocks dropped per split) and three fine-tuning schedules | done 2026-12-10 (exploratory, folds 1 to 4, fold 0 unused): `src/bo/dl/d6b.py`, `tests/test_dl_d6b.py`; 3 seeds. At 25 % labels pool pretraining minus scratch +0.036 macro F1, block bootstrap interval includes 0 (D6 encoder +0.032, also includes 0). At 100 % labels, with the schedule fixed from the 25 % inner folds (encoder learning rate 0.1 x head), pool minus scratch -0.067, interval excludes 0; a check arm with the default schedule gives -0.022, interval includes 0. Frozen probe, point estimates without interval (mean over four splits, `d6b_probe.csv`): pool encoder 0.578, D6 encoder 0.562, random initialisation 0.532 macro F1; the pool encoder is above the D6 encoder in three of four splits. Pretraining still does not beat scratch with all labels: `results/dl/d6b_cv_summary.csv`, `d6b_probe.csv`, `d6b_schedule_choice.csv`, `d6b_meta.json` |
| D7 | Unlabelled pool fetch within the disk budget | done (D7b, Earth Engine backend `src/bo/dl/pool_ee.py`): all 300 listed sites fetched to `data/processed/dl/pool_ee/` (368 MB; 40 EECU-h plus a 10 EECU-h extension); results in `results/dl/d7b_pool_*.csv`; the Planetary Computer pool (`pool.py`) was too expensive (about 3.4 GB per site) |
| D8 | Label efficiency, ablations, comparison with the gradient-boosted detector | done 2026-12-11 (exploratory, folds 1 to 4, fold 0 unused; pre-registered in `docs/analysis_plan.md` Section 14): `src/bo/dl/d8.py`, `tests/test_dl_d8.py`; 3 seeds, fractions 10/25/50/100 %, 156 new parts (`d8_meta.json`) plus reused D6 scratch and D6b default-schedule pool parts. Comparator is the D5 same-cache gradient boosting, not the protocol 3.4 physics-feature GB (assumption DL5). Primary: scratch transformer minus GB +0.061 macro F1 at 100 % and -0.018 at 25 % (inconclusive). The 100 % cell is not confirmatory: both of its sides (D6 scratch parts, D5 GB) existed and had been read before Section 14 was written, and the 97.5 % lower bound (0.001) is within bootstrap Monte Carlo noise of 0 (review `docs/reviews/dl-d8.md`, M1, M2). The default fine-tuning schedule of the pool arm was chosen after outer-fold scores were seen (M3). The +-6 sd clip does not change scratch (DL6). Pool pretraining gives no significant gain at any fraction and is worse at 50 % (-0.057, block interval -0.088 to -0.025). The scratch curve is not monotone (10 % above 25 %). Sentinel-1 alone loses 0.12 macro F1, Sentinel-2 alone does not lose measurably. Tables `results/dl/d8_summary.csv`, `d8_contrasts.csv`, `d8_size_recall.csv`, `d8_confusion.csv`, `d8_metrics.csv`, `d8_meta.json` |
| D8c | Cleanup before the D8 confirmatory rerun (review `docs/reviews/dl-d8.md` M4, M5) | done 2026-12-11 (exploratory, folds 1 to 4, fold 0 never loaded): per-site and coordinate files moved from `results/dl/` to `data/processed/dl/` (`d5_cv_predictions.csv`, `d7_pilot_benchmark.csv`, `d7b_pool_benchmark.csv`; writers updated, D5 summary reproduced byte for byte); shared deny-list and fold-0 guard in `bo.dl.guards`, wired into `load_dev`; leakage tests `tests/test_dl_guards.py`; DLA1 to DLA11 in `docs/assumptions.md` Part 17b. Shortcut probe `src/bo/dl/shortcut.py`, `results/dl/shortcut_probe.csv` (one seed): best cue-only arm (GB on mask, acquisition, location and QC cues) macro F1 0.455 against 0.678 for the D5 scratch transformer, mask-only transformer 0.334; no cue-only arm within the 0.05 flag margin (DLA10). Coverage alone carries some class signal (GB on mask pattern 0.437) |
| D8r | Confirmatory development comparison: scratch transformer versus the protocol 3.4 physics-feature GB (review `docs/reviews/dl-d8.md` M1 to M3, D5-1, D5-2) | done 2026-12-11 (development evidence, folds 1 to 4, fold 0 never loaded; pre-registered in `docs/analysis_plan.md` Section 16 before any fit, freeze hash in `d8r_meta.json`): `src/bo/dl/d8r.py`, `tests/test_dl_d8r.py`; 5 new runs (seed offsets 10 to 14), fractions 100 % and 25 %, 40 transformer and 160 GB parts. GBp: 250 site summaries of the 50 allow-listed `features_ee_r1` features, `default_grid` tuned on inner folds only. Primary population (256 sites, 106 blocks): transformer 0.683 vs GBp 0.656 macro F1 at 100 %, difference +0.027, 97.5 % block interval -0.041 to 0.094; at 25 % 0.522 vs 0.539, -0.017 (-0.069 to 0.033); MCSE of the bounds about 0.001. Decision: inconclusive in both cells (transformer non-inferior at 100 % by the protocol 6.3 reading). Against the D5 same-cache GB the transformer gains +0.082 at 100 % (95 % 0.024 to 0.139, secondary), so most of the D8 gap came from the weaker comparator. Tables `results/dl/d8r_summary.csv`, `d8r_contrasts.csv`, `d8r_size_recall.csv`, `d8r_meta.json` |
| D8r-0 | One-shot fold-0 test of the frozen D8r configuration (author go 2026-12-12) | done 2026-12-12, attempt d8r-3bd9da120f (`results/dl/fold0_runs.csv`), primary 65 sites in 27 blocks: SC minus GBp macro F1 -0.038 at 100 % (97.5 % -0.172 to 0.110), inconclusive, non-inferiority not shown; -0.124 at 25 % (-0.207 to -0.016), GB better (`results/dl/d8r_fold0_contrasts.csv`). Code `src/bo/dl/d8r_fold0.py`; reviews `docs/reviews/d8r-fold0-code.md`, `d8r-fold0-results.md` (valid). Fold 0 for D8r is spent |
| D9 | Monthly state head and the planned-MW-under-construction table | stopped at the feasibility gate 2026-12-11 (exploratory, folds 1 to 4, fold 0 unused; pre-registered in `docs/analysis_plan.md` Section 15): `src/bo/dl/d9.py`, `tests/test_dl_d9.py`. Targets, censored loss, monotone decoding and the multi-task head are implemented and tested; no model was trained. The registered development labeller ai_v3 (pass 1, exclusions applied, co-located included) gives 34 dated starts and 33 dated completions pooled (battery 5 and 4, PV 29 and 29), below the protocol 3.6 minimum of 40 and 40 (DLA11, DL8), so D9 is not estimable on these labels: `results/dl/d9_feasibility.csv`, `d9_feasibility_by_fold.csv`, `d9_meta.json`. The out-of-fold HMM comparator is reproducible from `features_ee_r1` without new imagery or fold 0, and was not run. The planned-MW table was not built (design note below) |
| D10 | Write-up for the application | draft done 2026-12-12: `docs/paper/dl_writeup_draft.md` (D5 to D9, D8r, PV track); reviews `docs/reviews/dl-writeup.md`, `docs/reviews/pv-final.md` (signed off); motivation paragraph left for the author; local only |

### D9 design note: planned MW under construction (not built)

If a state head becomes estimable, the table would be built from aggregates only: for each federal state and month,
the sum of registry MW (observed) of planned sites whose detected state that month is Cl or UC, divided by the
development recall of the state head for that size class and technology (modelled), with block bootstrap intervals.
Only the federal state, the month and the totals are written; site identifiers, coordinates and per-site states stay
under `data/processed/` and never reach `results/`. Registry fields enter only after detection, as weights and strata,
never as model inputs.

### PV track (visible ground-mounted PV; pre-registered in `docs/analysis_plan.md` Section 17)

Registry-stratum targets count sites with nothing built as positives, so the PV track fixes the target to what is
visible: built ground-mounted PV versus no PV at series end (Task A), then the month PV first appears and its lead over
the registry commissioning month (Task B). Development folds 1 to 4 only; fold 0 only on a separate author go.

| ID | Task | State |
|---|---|---|
| PV1 | Visibility labels from OSM solar polygons plus the registry, negatives, fetch list | done 2026-12-11: `src/bo/data/pv_labels.py`, `docs/research/pv_labels.md`, `results/dl/pv1_label_summary.csv` (400 class A, 100 look-alike, 100 random in the fetch list) |
| PV2 | Earth Engine chips for the fetch list (`data/processed/dl/pv_ee/`) | done 2026-12-11: 404 plus a 59-site top-up; December EE total 123.1 EECU-h (author limit 125); 137 listed sites and the 74-site large-park list wait for the 2027-01-01 reset (`results/dl/pv2_fetch_summary.csv`, `results/imagery/quota_log.csv`) |
| PV3 | Pre-registration, data assembly, fold assignment, training, decoding and lead code | done 2026-12-11 (no model trained): `docs/analysis_plan.md` Section 17, `src/bo/dl/pv.py`, `tests/test_pv.py`; fold table written before any result (`results/dl/pv_fold_counts.csv`, 1,228 sites, 106 assigned by seed), composition `results/dl/pv_population_counts.csv` (Task A 962 listed sites, 459 PV); frozen by the Section 17 hash before the first PV model was trained |
| PV4 | Task A arms (SC, GBt, PT, GB-mask probe), Task B decoding and image-label evaluation, then the lead step | done 2026-12-12 (development folds 1 to 4, fold 0 never loaded): Task A stop rule fired (AP >= 0.99, `results/dl/pv_meta.json`); leakage audit `docs/reviews/pv-leakage-audit.md` (no leakage, easy population); deviations DV-PV1, DV-PV1b, DV-PV1c and the interim-look disclosure in `docs/analysis_plan.md` Section 13; Task A exploratory tables `results/dl/pv_dev_taskA_*.csv` (`src/bo/dl/pv_dev.py`); Task B `results/dl/pv_taskB_image.csv`, `pv_taskB_lead.csv`, readings `pv_primary_readings.csv`; lead diagnostics `results/dl/pv_lead_diagnostics.csv`, `docs/research/pv_lead_diagnostics.md`; figures `figures/pv/`; results review `docs/reviews/pv-results.md`, fixes (DV-PV1d, DV-PV1e), re-review `docs/reviews/pv-final.md`: signed off 2026-12-12 |
