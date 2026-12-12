# PV track Task A: leakage audit after the Section 17.3 stop rule (red team, 2026-12-12)

Scope: `docs/analysis_plan.md` Section 17 (frozen), `src/bo/dl/pv.py`, `src/bo/data/pv_labels.py`, the parts in
`data/processed/dl/pv_parts/`, `results/dl/pv_meta.json`, `results/dl/pv_source_probe.csv`. Read-only. Fold 0 was never
loaded (every frame was asserted to hold folds 1 to 4 only; queue arrays came through `bo.dl.train.load_dev`). No
registry date was read; the only timing information used is the ai_v3 image-label bracket in
`pv_taskb_targets.parquet` (columns pv_id, event, a, b). Scratch scripts and intermediate tables:
`/private/tmp/claude-501/s/549288598091/scratchpad/audit/a01..a12_*.py` (cited below as `aNN`). All model scores are
detected quantities; composition counts are observed; nothing here is a scenario.

## Verdict

**Genuinely easy population. No leakage found and no fetch artefact found.** The three arms exceed 0.99 run-mean AP on
`primary_confuser_negatives` because that population is 84 % PV1 class A positives (centroid-centred chips of
OSM-mapped parks) at a positive share of 0.59, against confuser negatives that differ from PV sites in land cover
even before any panel is built. Within the queue rows and within queue plus pool, no arm reaches 0.99. One population
design weakness (finding I2) means the "confuser" label overstates how hard the negatives are; it is not leakage, but
it bears on what Task A can claim.

## Findings, ranked

### I1 (important) The stop fires on population composition, not on a leak

Evidence (`a05`, `strata_metrics.csv`; run-mean AP, AUC, recall at FPR 0.05):

| population | n | positives | SC AP | PT AP | GBt AP | SC AUC |
|---|---|---|---|---|---|---|
| primary_confuser_negatives | 621 | 366 | 0.992 | 0.991 | 0.991 | 0.988 |
| PV1 rows only | 385 | 307 | 0.999 | 0.999 | 0.997 | 0.994 |
| queue rows only | 147 | 35 | 0.961 | 0.929 | 0.983 | 0.988 |
| queue plus pool | 236 | 59 | 0.956 | 0.942 | 0.984 | 0.975 |
| pool only | 89 | 24 | 0.954 | 0.968 | 0.988 | 0.957 |

* PV1 class A supplies 307 of 366 positives (`a05`). Their chip centre lies inside the OSM polygon for 0.9775 of
  class A (`results/dl/pv_freeze_checks.csv`); by capacity 116 are 1 to 5 MW, 116 are 5 to 20 MW, 75 are 20 to 100 MW and none is 100 MW or more (`a05` composition).
* AP depends on prevalence: chance AP is 0.59 in the primary population, 0.80 within PV1, 0.24 within queue rows.
  AUC is about 0.99 in every slice for SC; the ranking quality is similar across sources, the AP level is not.
* Cross-source swaps show no source shortcut: PV1 positives against queue confusers, SC AP 0.994; queue positives
  against PV1 confusers, SC AP 0.996 (`a05`).
* By fold, SC AP 0.993 to 1.000 (fold 4: 1.000). By capacity class, SC AUC 0.979 (1 to 5 MW) to 0.996 (>= 100 MW, 7
  positives). The weakest positives are small PV1 parks (`a07`: 8 of the 12 lowest SC scores are PV1 1 to 5 MW).
* Fix: none to the code. The within-source readings, not the pooled AP, describe the detector (see next steps).

### I2 (important) Confuser negatives are separable before any PV exists (site context, not PV)

Evidence (`a10`, `a11`, `a12`): a GB with the first D8r grid entry on 2017-only yearly features, leave-one-fold-out
on the primary population, separates the 29 queue positives whose ai_v3 first-structure month comes after 2017 (so
nothing is built in 2017) from the 255 confuser negatives with AUC 0.944 (50 km block bootstrap 95 % 0.911 to 0.970,
103 blocks, 25 positive blocks). Against random land the same check gives 0.794. All primary rows with 2017-only
features: AUC 0.907 (`a09`).

Reading: confuser negatives (quarries, industrial yards, battery sites, car parks) are built-up or bare surfaces;
PV parks sit on open farmland. Part of the separation is scene type, not panels. This is a design property of the
negative set, not information from the label. It means "recall at FPR 0.05 against confuser negatives" is not the
hard national-scan case the plan describes in 17.3 (farmland, agrivoltaics, greenhouses, fresh earthworks next to
parks). Fix: see next steps 2 and 3.

### I3 (important) The task as defined is visible in single summary statistics

Evidence (`a08`, `single_feature_auc.csv`; `a09`): the last-12-month chip median of Sentinel-1 VV alone has AUC 0.926
on the primary population (positives -13.7 dB, negatives -9.2 dB, mean of medians), 0.971 on queue rows; B11 median
0.842. A five-feature logistic regression (VV, VH, B11, B08, B04 last-12-month medians, leave-one-fold-out) reaches
AP 0.972, AUC 0.961 on the primary population and AUC 0.992 on queue rows, recall at FPR 0.05 0.776 pooled and 0.971
on queue rows. Task A asks for the state at the last month of the input series, so the target is present in the
input by design; for large parks a 320 m chip is mostly panels. This is the "genuinely easy" evidence. Fix: none;
report it.

### M1 (minor) Label selection removes most queue PV, but not the hard cases

Evidence (`a07`; `pv_targets.parquet` label rules): queue has 35 label-and-registry positives and 88 conflicts
(registry PV, ai_v3 no PV) excluded. SC scores 0.784 of the conflicts above 0.5 (median 0.996), GBt 0.739.
Registry-planned queue sites: 0.114 above 0.5. The excluded conflicts look like PV to the models, so the exclusion
is unlikely to inflate Task A; it does leave the queue reading on 35 positives in a handful of blocks. Fix: report
the registry-decides and registry-plus-OSM sensitivities next to the primary one, as 17.1 already plans.

### M2 (minor) Cloud-mask asymmetry by negative type

Evidence (`a08`, `a09`): S2 partial-month share (months with some but not all pixels valid) is 0.301 for look-alike,
0.276 battery, 0.303 pilot, 0.204 random land and 0.200 for PV1 positives; full-clear S2 months 85.4 (PV1
positives) against 71.4 (PV1 negatives). Consistent with SCL 4/5/6 masking bright surfaces (quarries, yards) as cloud
or snow in part of the chip. The mask-only probe is far from the detector (GB-mask AP 0.748 against a chance of 0.59,
recall at FPR 0.05 0.148; GB-cues 0.764, 0.156), so it does not explain the result, but the transformer sees the
spatial mask and could use it. Fix: report the partial-mask share by category; check the SCL classes over the
look-alike categories before a fold-0 run.

### M3 (minor) Stop-rule implementation matches 17.3; two integrity items are checked upstream only

`summarise` (`src/bo/dl/pv.py` lines 1600 to 1612) applies AP >= 0.99 to the primary population, within queue plus
pool, and to queue rows of the primary population, which is the wording of 17.3. The recall-1.0 rule (1 to 5 MW,
>= 10 positives, detector arms), the |SC minus GBt| >= 0.25 rule, the cue-probe margin and the source-probe stop are
implemented as written. "A row outside its validation fold" is enforced only in `write_part` (line 1238) and "a GB
tuning record names the outer fold" only in `tune_gb` (line 1361); `summarise` does not re-check either. I re-checked
both from the files: 0 rows with fold different from the split in any arm, 0 duplicates within a run, every run
scores all 1,091 manifest sites once, 0 tuning records whose outer fold differs from the part (`a02`). Fix: re-check
both in `load_parts` (needs a deviation, as `pv.py` is frozen). Also note the AP threshold is prevalence dependent
(see I1); 17.3 does not say so.

## Leakage checks that came back clean

* Spatial (`a03`, `a04`): 0 site pairs closer than 1 m; 4 pairs closer than 320 m (overlapping chips), all within one
  fold and all unlabelled pool rows; 0 cross-fold pairs within 2 km; 6 within 5 km among manifest sites (8 listed,
  `pv_freeze_checks.csv`). Dropping the 9 primary sites with a cross-fold neighbour within 5 km leaves SC AP 0.992.
  Median distance to the nearest site in another fold: 20 to 24 km by source and class. No `registry_ref` is shared
  by two sites.
* Fitting (`a02`, `a12`): `n_train` and `n_scored` of every SC split equal the Task A rows outside and all rows inside
  the validation fold; the inner early-stopping fold is a training fold; normalisation comes from training rows;
  PT encoders were pretrained on the three other folds only (811 to 823 sites).
* Source (`a09`): a pixel-statistics source probe (the 220 D5 yearly summary features, not only the cues) on Task A
  negatives gives AUC 0.533 (block 95 % 0.472 to 0.591); within random land 0.476, within look-alikes 0.520. The
  recorded cue probe is 0.551 (`results/dl/pv_source_probe.csv`). The queue (D4 `ee_r1`) and PV1/pool (`pool_ee`)
  fetches are not distinguishable on negatives.
* Label leakage: model inputs are `x` (B02, B03, B04, B08, B11, B12, VV, VH) and the two-channel S2/S1 validity mask
  (`MODEL_INPUT_ARRAYS`, `check_shard`). No OSM polygon raster or footprint enters. The polygon defines only the chip
  centre. No NaN in `x`; values are zero only where the mask is zero (checked by `check_shard` at load).
* Tests: `uv run pytest tests/test_pv.py tests/test_pv_labels.py`: 55 passed. Full suite `uv run pytest -q -x`: exit code 0 (no failure; the pass count was not captured, only deprecation warnings in the tail).

## Recommended next steps (each needs a dated deviation in Section 13 and the author's decision)

1. Do not relabel the stop as passed. Record that the AP rule fired on the PV1-dominated pooled population, with this
   audit as evidence of no leakage, and ask the author whether to release the tables with the stop recorded and the
   within-source readings (queue plus pool; PV1 alone) as the binding ones.
2. Add a hard negative set that matches PV site context: open farmland within 1 to 3 km of mapped parks (outside
   every polygon by the PV1 negative rule), greenhouses and polytunnels, fresh earthworks; draw it by code with seed
   `SEED`, fold-assigned by `assign_folds`, fetched within the free quota. Score the frozen models on it as an
   exploratory population; it cannot change 17.3 for the development folds.
3. Make the fold-0 PV1 sample (17.5) report AP with its chance level and a pre-build check like I2, and replace the
   prevalence-dependent AP stop with a rule stated on AUC or on AP lift for the fold-0 run, written before fold 0.
4. Frame Task A as "detecting the end state of mapped parks is easy from Sentinel" and move the weight of the PV
   track to small parks (1 to 5 MW, the weakest class) and to Task B timing, where the easiness does not carry over.
5. Check the SCL classes over look-alike categories (M2) and add the `load_parts` integrity re-checks (M3).

