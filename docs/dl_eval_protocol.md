# Deep learning track: evaluation protocol (pre-registration)

Owner: changepoint-statistician. **Draft of 2026-12-10, not frozen.** Companion to `docs/dl_plan.md`.
Method rules are `KICKOFF.md` Sections 3 and 6 and `CLAUDE.md`. This protocol does not change `docs/analysis_plan.md`;
where it reuses a rule from there it names the section.

## 0. Status of this document

**What existed when this draft was written.** The dataset cache of task D4 (`src/bo/dl/data.py`, cache
`data/processed/dl/ee_r1_c32_2017-01_2026-10.npz`), the split table `data/processed/splits/blocks_v1.parquet`, the
queue strata `data/processed/labels/queue_round1_strata.parquet`, and the frozen Phase 4 and Phase 5 outputs of the
physics track. No deep learning model had been trained by the author of this draft. The draft was written without
opening any file under `results/dl/` (other agents produce development results there in parallel) and without
reading any fold-0 result of any track. The only facts taken from fold 0 are composition counts (Section 2.3).

**Disclosure about fold 0.** Fold 0 is not a fresh test set for the project as a whole. Its author labels were used
once, in the registered Phase 4 run (`docs/analysis_plan.md` Section 9), and the Phase 4 fold-0 metrics of the
gradient-boosted detector and the HMM have been reported to the author. Fold 0 is fresh for the deep learning track:
no deep learning model has been scored on it. The protection this protocol can give is procedural: every agent that
builds or tunes a deep learning model works without reading fold-0 results of any track (Section 5.5).

**Number tags.** As in `docs/analysis_plan.md`: **[P]** a pre-set decision threshold, **[D]** a design choice (listed
in Section 10 for registration in `docs/assumptions.md`), **[F]** a fact quoted from a named file. No number in this
protocol is a result.

**Freeze.** When the author approves this draft, its SHA-256 is written to `results/dl/dl_eval_protocol_sha256.txt`
and the status line above changes to "frozen" with the date. From then on, changes go only through the deviations
log (Section 11), each with the date, the section, the change, the reason, and whether any result had been seen.

## 1. Research question and hypotheses

> Does self-supervised pretraining on unlabelled Sentinel time series let a small temporal transformer detect and
> date utility-scale construction with few labels better than the existing gradient-boosted detector on physics
> features? (`docs/dl_plan.md` Section 1)

The answer is reported whichever way it falls.

| ID | Hypothesis | Contrast (fold 0) |
|---|---|---|
| DL1 | Pretraining improves site classification (none, pv, battery) | PT minus SC, both at 100 % of training sites, both sensors |
| DL2 | The pretrained transformer matches or beats the gradient-boosted baseline on the same data | PT minus GB, same sites, targets and folds |
| DL3 | The benefit of pretraining holds with few labels | PT minus SC at 10 % and at 25 % of training sites |
| DL4 | Both sensors together beat either sensor alone | PT(S1+S2) minus PT(S1 only); PT(S1+S2) minus PT(S2 only) |
| DL5 | The monthly state head dates construction start S and completion E at least as well as the frozen Phase 4 HMM | per-target capped error, DL minus HMM, by technology and event |

Arms: **PT** is the temporal transformer with masked pretraining followed by fine-tuning. **SC** is the same
architecture, the same fine-tuning grid and the same budget, initialised at random. **GB** is the gradient-boosted
site classifier of Section 3.4.

## 2. Data

### 2.1 Units, inputs and targets
* **Unit.** A queue site (410 sites [F] `results/timeline/split_v1_summary.csv`), with its chip store in
  `data/chips/ee_r1/`, cached by D4 as 118 months (2017-01 to 2026-10), 8 channels (B02 B03 B04 B08 B11 B12 VV VH),
  32 by 32 px, with per-pixel validity masks [F] `docs/dl_plan.md` task D4.
* **Inputs.** Only the cached imagery tensor, its validity masks and the calendar month of each token. Missing
  months stay missing and enter as a mask and a missing-month token; nothing is interpolated.
* **Site class target (DL1 to DL4).** none, pv or battery, taken from the registry stratum and technology in
  `queue_round1_strata.parquet` (registry identity, observed). Hard and random negatives are none. Positive and
  pilot strata take their technology.
* **Monthly state target (DL5 training).** The four phases U, Cl, UC, Co of `docs/analysis_plan.md` Section 2.3,
  from the registered development-fold model labels (`MODEL_LABELLER` = ai_v3, schema v3 mapping of the deviation
  entry of 2026-11-19 in `docs/analysis_plan.md`). Months inside an unknown event bracket are masked in the loss,
  never imputed. The ai_v3 labels of fold-0 items never enter any fit.
* **Evaluation truth (DL5).** The author labels of fold 0 only, as in Phase 4.

### 2.2 Circularity guard
1. Registry dates, registry status, capacity, size class and unit counts are never model inputs, in pretraining,
   fine-tuning, the GB baseline, normalisation, or model selection.
2. Registry identity enters only as the site class target. Registry status enters only as the population filter of
   Section 2.3, and capacity only as an evaluation stratum and the MW weight of Section 4.2.
3. Code: the training data builders accept only the D4 tensor, its masks and the month index, plus the target
   vector. A test asserts that no column of the target or metadata frame passed to a model matches the deny-list of
   `bo.timeline.assert_no_registry_inputs` (`reg_`, `commission`, `registr`, `status`, `mastr`, `inbetrieb`, `kwh`,
   `power`, `capacity`). The GB baseline additionally passes its feature table through that function.
4. Registry dates may be joined only after the fold-0 run has completed (Section 9), for the descriptive lead-time
   table of Section 9.1.

### 2.3 Populations [D]
* **Primary classification population.** Sites that are not co-located (`reg_colocated` not true) and not "In
  Planung", plus all negatives. Reasons: a site still in planning may show nothing on the ground in the series, so its
  registry class is not a statement about the imagery; a co-located chip holds both technologies, so a single class
  has no unique correct answer. Composition on fold 0, read on 2026-12-10 from the strata and split files (observed
  composition counts, to be written by code to `results/dl/eval_population_counts.csv` before the freeze and quoted
  from there afterwards): 21 battery, 20 pv, 24 none, in 27 blocks.
* **Secondary populations.** (a) All 82 fold-0 sites, co-located sites scored correct if the predicted class is any
  technology present in the registry at that chip. (b) "In Planung" sites: the predicted class distribution only,
  descriptive, no truth.
* **Training population.** All development-fold sites, with their stratum class. Co-located and "In Planung" sites
  stay in training with their stratum class in the primary arm; the sensitivity of Section 7 removes them.
* **DL5 population.** As H2 (`docs/analysis_plan.md` 7.2 and its registered mapping): fold-0 non-co-located targets
  with a labelled event inside the series, excluding items flagged `registry_date_exposed` or `coord_coarse`. The
  comparison is paired on the targets that both the DL head and the HMM hold (deviation entry of 2026-12-10, common
  targets), with the counts held by only one side reported.

### 2.4 Folds and the temporal window
* Development folds 1 to 4, test fold 0, from `blocks_v1.parquet` (50 km blocks, 2 km clusters atomic) [F]
  `docs/analysis_plan.md` 4.1. Fold 0 is scored once per registered model (Section 5.3).
* **Site classification uses all months 2017-01 to 2026-10 of development sites** [D]. The class is a property of
  the whole series, and 90 of the 290 positive and pilot sites fall in the registry period 2025 to 2026
  [F] (`queue_round1_strata.parquet`, `reg_period`), so cutting the last 12 months would mislabel them. This is the
  spatial-only guard (`docs/analysis_plan.md` 4.3, branch 3) and every classification table says so.
* **The DL5 state head uses the same fitting window as the frozen Phase 4 Track A timeline**, as recorded in its
  freeze (`results/timeline/model_freeze.json`), read for the window only, before training.

## 3. Models and training rules

### 3.1 Architecture
Per-month encoder (small CNN over the 8 channels plus masks) and a temporal transformer over month tokens, with a
learned calendar-month embedding and a missing-month token; heads for site class and per-month state
(`docs/dl_plan.md` Section 4). Exact sizes are part of the tuning grid (3.3).

### 3.2 Pretraining
* Masked reconstruction of hidden months and channels; no label of any kind.
* **Pool.** Development-fold sites plus the unlabelled pool of task D7, after the exclusion of Section 5.4. Fold-0
  sites are never in the pool. Pretraining is repeated for each sensor set of DL4 on that sensor set's channels.

### 3.3 Selection on development folds only [D]
* **Grid.** A fine-tuning grid of at most 8 configurations and a pretraining grid of at most 4, both written to
  `src/bo/dl/` before the first selection run and ordered from simple to complex. PT and SC use the same
  fine-tuning grid and the same epoch budget.
* **Criterion.** Leave-one-development-fold-out macro F1 on the primary population of the held-out development
  fold, averaged over the four folds. Ties within 0.01 [D] go to the simpler configuration.
* **Early stopping** inside each development fit uses an inner split by block of the training folds, never the
  held-out fold. The final refit on folds 1 to 4 trains for the median of the four inner best epochs.
* **Runs.** Each arm at each label fraction and sensor set is trained as 5 runs, r = 0 to 4, with seed
  `bo.paths.SEED + r` and, below 100 %, subsample draw r [D]. The arm metric is the mean over the 5 runs of the run
  metric (the expected performance of the training procedure). The seed ensemble (mean probabilities) is a
  sensitivity.
* **Decision rule of the classifier.** Argmax of the class probabilities. No threshold is tuned.
* **Calibration step.** One temperature per run, fitted on that run's development out-of-fold predictions, then
  frozen. Uncalibrated probabilities are a sensitivity.

### 3.4 Gradient-boosted baseline (GB)
* Model class and grid: `HistGradientBoostingClassifier` and `default_grid` of `bo.models.detector` [F], fitted as
  one three-class model on site-level summaries, tuned by the criterion of 3.3.
* Inputs: the Phase 4 allow-listed physics features (`src/bo/features/`) of each development site over 2017-01 to
  2026-10, summarised per feature by the median, 10th and 90th percentile over valid months, the median of the last
  12 months, and the maximum year-on-year change [D]. Missing values stay NaN (native handling).
* Same sites, same targets, same folds, same 5 runs and subsample draws as PT and SC.
* The frozen Phase 4 monthly detector is not the DL2 comparator: it predicts a different target (monthly presence
  per technology on model labels). It is reported alongside as context only, where it is estimable.

### 3.5 Label efficiency subsamples (DL3)
Training sites are subsampled at the 2 km cluster level, stratified by class, nested (10 % within 25 % within 50 %
within 100 %), separately for each draw r, from the development folds only. Pretraining always uses the full pool,
because it uses no labels. Every fraction is selected by the rule of 3.3 on its own subsample. Fractions: 10, 25,
50, 100 % for PT, SC and GB.

### 3.6 State head (DL5)
* One head shared by both technologies, trained on development targets with dated events. Training-base minimum:
  40 dated starts and 40 dated completions pooled over technologies [P] (the plan 4.3 count, pooled because the head
  is shared). Below that, DL5 is recorded as not estimable.
* **Event extraction.** The most probable left-to-right path (U, Cl, UC, Co, no step backwards) under the per-month
  log probabilities, found by dynamic programming. S is the first month of Cl or later; E is the first month of Co.
  "No start detected" and "started before the series" follow `docs/analysis_plan.md` 2.3, with "probability" read
  as the decoded path.
* **Comparator.** The frozen Phase 4 Track A primary HMM, its fold-0 event estimates as written by the registered
  single run. It is not refitted.

## 4. Outcomes

### 4.1 Primary outcomes (fold 0)
| Hypothesis | Cells | Statistic |
|---|---|---|
| DL1 | 1 | Delta macro F1 (PT minus SC), 100 %, both sensors |
| DL2 | 1 | Delta macro F1 (PT minus GB), 100 % |
| DL3 | 2 | Delta macro F1 (PT minus SC) at 10 % and at 25 % |
| DL4 | 2 | Delta macro F1 (both minus S1 only; both minus S2 only), PT, 100 % |
| DL5 | 4 | Paired mean of capped absolute error, DL minus HMM, for battery S, battery E, pv S, pv E |

Macro F1 is the unweighted mean of the per-class F1 of none, pv and battery on the primary population.

**Capped error (DL5).** e is the bracket error of `docs/analysis_plan.md` 7.2 (0 inside the labelled bracket
[a, b], else the signed distance to the nearer end); |e| is capped at 12 months and a miss counts as 12, as in the
plan 4.4 objective [D]. Per target, the DL error is the mean over the 5 runs.

### 4.2 Secondary outcomes
* Per-class recall and precision; recall by size class (1 to 5, 5 to 20, 20 to 100, 100 or more MW(p), plan 2.2)
  and by the coarse split below 20 and 20 or more MW(p) [D]. Precision of class c in size class k is computed on the
  class-c sites of class k together with all non-c sites, and is printed next to its positive share.
* MW-weighted recall per technology: the registry MW (observed) of correctly classified sites over the MW of all
  sites of that class.
* Calibration: top-label ECE with 10 equal-width bins, classwise ECE, Brier score, and a reliability table with 5
  equal-mass bins. Descriptive only, no decision.
* DL5: MdAE (misses as plus infinity) and the share within 2 months per method; signed bias; shares within 0, 1 and
  3 months; the same outcomes on S' against `uc_label`.
* GB and SC at every fraction (learning curves), and SC at each sensor set.
* The smallest fraction at which PT reaches the mean SC macro F1 at 100 % (descriptive).
* Development evidence: leave-one-fold-out results on folds 1 to 4 under nested selection (outer fold held out of the
  selection), same statistics, labelled "development, nested", 95 % intervals, no decision.
* All arms on the secondary populations of 2.3.

## 5. Model selection, freeze, run log and leakage

### 5.1 Development only
Every choice (grid entry, epochs, temperature, subsample, pool composition, event extraction, any bug fix that
changes outputs) is made on folds 1 to 4. Fold-0 tensors are dropped by the loader before any statistic is computed
in development code, and a test asserts it.

### 5.2 Freeze
One freeze covers every registered model of Section 4 at once: PT, SC and GB at 10, 25, 50 and 100 %; PT and SC
with S1 only and with S2 only at 100 %; the state head; 5 runs each. It is written to `results/dl/model_freeze.json`
with the configuration of each model, the checkpoint SHA-256 values (checkpoints under `data/checkpoints/`), the
hashes of the normalisation statistics, of the pretraining pool manifest (the manifest itself stays under
`data/processed/`), of the training label store, of the code commit, and of this protocol. No model is added after
the freeze. Scoring all models in one run means no model is chosen after another model's fold-0 score is known.

### 5.3 One fold-0 run and the run log
* The fold-0 scorer refuses to start without the freeze, if the protocol hash differs from the frozen one, or if
  `results/dl/fold0_runs.csv` already holds a `completed` row.
* `results/dl/fold0_runs.csv` is append-only, analogous to `results/timeline/fold0_runs.csv`: one row per event with
  timestamp (UTC), attempt id, event (`started`, `freeze_written`, `fold0_scoring`, `completed`, `stopped`,
  `refused`, `failed`, `rehearsal`, `recovery`), protocol hash, freeze hash, label store hash, code commit, and a
  note. Refused attempts are logged.
* **Rehearsal.** Before the real run, the whole path runs with development fold 4 standing in for fold 0 (models
  refitted on folds 1 to 3), writing only `rehearsal` rows to the log.
* **Recovery.** After a failure the freeze is renamed, never deleted, and a `recovery` row gives the reason. If fold
  0 had been scored, the next run is a second fold-0 evaluation, logged in Section 11 and reported as such, with
  both results kept.

### 5.4 Leakage checks (each a unit test or a run guard)
1. No site and no 2 km cluster in two folds (`assert_site_in_one_fold` logic of `bo.models.guards`).
2. Normalisation statistics (`channel_stats`) computed from the training indices of each fit only; in the final
   refit from folds 1 to 4 (plus the pool for pretraining). A test perturbs held-out tensors and asserts the stats
   do not change.
3. **Pretraining pool exclusion.** A pool location is dropped if its chip footprint intersects any fold-0 50 km
   block, or if it lies within 2 km (the cluster link distance) of any fold-0 queue site [D]. The guard counts the
   dropped locations and refuses to pretrain if any pool location fails the check.
4. No fold-0 label (author or ai_v3) in any training or selection input.
5. Circularity guard of 2.2.
6. **Shortcut probe** [D]. A transformer of the selected configuration trained on the validity masks alone (values
   set to 0) on the development folds. Its nested development macro F1 is reported; if it lies within 0.05 of the PT
   development macro F1, every DL1 to DL4 result is flagged "possibly a fetch artefact" (chips of positives and
   negatives were fetched by different routes and may differ in coverage).
7. **Too good to be true** [P]. The run stops for a leakage audit before any report if, on fold 0 with n >= 10, any
   arm reaches macro F1 >= 0.95, recall 1.0 in the 1 to 5 MW(p) class, or a DL5 start MdAE of 0 with at least 90 %
   exact (the plan 3.5 rule with its 2026-12-04 minimum count).

### 5.5 Blindness
Agents that build, tune or freeze deep learning models do not read fold-0 outputs of any track
(`results/timeline/`, `results/models/` fold-0 tables, Phase 4 report numbers) or the author's fold-0 labels. This
cannot be enforced by code; it is stated in their briefs and in the write-up.

## 6. Decision rules

### 6.1 Intervals
* **Spatial block bootstrap** over the 27 fold-0 blocks [F] (`split_v1_summary.csv`), B = 2,000, percentile
  intervals, seed `bo.paths.SEED`, as `docs/analysis_plan.md` 10. Paired contrasts use the same block draws for both
  arms; each replicate recomputes the statistic of every run and averages over runs.
* A replicate in which a class has no true site leaves macro F1 undefined; such replicates are dropped and counted,
  and if more than 5 % [D] are dropped the cell has no interval.
* **Multiplicity: Bonferroni within each hypothesis** (as `docs/analysis_plan.md` 10): DL1 and DL2 one cell each at
  95 %; DL3 and DL4 two cells each at 97.5 %; DL5 four cells at 98.75 %. Secondary results carry unadjusted 95 %
  intervals and are labelled exploratory.
* **Not estimable** [D]. A cell with fewer than 10 sites (or common targets for DL5), fewer than 5 blocks, or a
  model recorded as not estimable gets the point estimate with its n, no interval and no decision. On fold 0 every
  four-class size cell is below 10 (Section 2.3), so by-size results there are points only; the coarse split and the
  development nested results carry the intervals.

### 6.2 Meaningful differences [D]
* Classification: 0.05 in macro F1 (and in any recall or precision contrast).
* Dating: 1 month in mean capped absolute error.

### 6.3 Rules per hypothesis [P]
With L and U the adjusted bounds of the contrast and delta its point estimate:

| Hypothesis | Supported | Evidence against | Otherwise |
|---|---|---|---|
| DL1, DL3 (per cell) | delta >= 0.05 and L > 0 | U < 0.05 (a meaningful gain is ruled out) | inconclusive |
| DL2 | L > -0.05 (non-inferior); "beats" only if also L > 0 | U < -0.05 | inconclusive |
| DL4 (per cell) | L > 0 (both sensors better) | U < 0 (the single sensor is better) | "no meaningful loss from dropping the sensor" if L > -0.05 and U < 0.05; else inconclusive |
| DL5 (per cell) | DL better if U < 0 and delta <= -1; DL non-inferior if U < 1 | DL worse if L > 0 and delta >= 1 | inconclusive |

DL3 is called supported overall only if both cells are supported, and contradicted if either cell shows evidence
against. DL5 is reported per cell, without a pooled verdict. The DL5 absolute outcomes are also read against the H2
thresholds of `docs/analysis_plan.md` 7.2 (MdAE <= 2, share within 2 months >= 0.6), descriptively.

**Expected precision.** With about 65 fold-0 sites, an interval of half width 0.05 in macro F1 is unlikely. An
"inconclusive" result for DL1 to DL4 is therefore a likely outcome and is reported as such, together with the
development nested evidence, which is never promoted to a decision.

## 7. Sensitivities (computed inside the single fold-0 run from frozen components)
1. Seed ensemble instead of the mean over runs.
2. Uncalibrated probabilities (calibration outcomes only).
3. Training without co-located and "In Planung" sites (refit on development folds, frozen with the rest).
4. Evaluation truth corrected by the author's pass-1 and pass-2 presence answers on fold 0 (negatives the author
   found to hold a site become positives).
5. DL5 on pass-1 truth (pass 2 primary, as Phase 4 "common evaluation truth"); low-confidence labels dropped;
   bracket midpoint.
6. DL5 event extraction from the per-month marginals (posterior median of the cumulative state probability) instead
   of the decoded path.

A conclusion is called robust only if its decision is the same in every applicable sensitivity
(`docs/analysis_plan.md` 11).

## 8. Reporting rules
* Quantity types: registry class, status and MW are **observed**; author labels are **observed** (human reading of
  imagery); outputs of PT, SC, GB, the state head and the HMM are **detected**; the planned-MW-under-construction
  table of task D9 and any recall-corrected total are **modelled**. Every table under `results/dl/` carries a
  `quantity_type` column and states n, the interval method and level, and the population.
* Every registered cell is reported, including "inconclusive", "evidence against" and "not estimable". Negative
  results for DL1 to DL5 are written into the summary with the same prominence as positive ones.
* Development numbers are never presented as test numbers.
* Aggregates only; no coordinates and no per-site rows under `results/`. Single sites only as public illustrations.
* Every number in the write-up cites its results file.

## 9. Order of work
1. Author approves this draft; hash written (Section 0).
2. Leakage tests, population counts table, pool exclusion.
3. Development selection, nested development evidence, shortcut probe.
4. Rehearsal on development fold 4.
5. Freeze of all registered models.
6. One fold-0 run: DL1 to DL5 and the sensitivities of Section 7.
7. Only then: the registry join for the descriptive lead-time table of 9.1 below.

### 9.1 Months from detected start to registry dates (descriptive, no decision)
If produced, it uses the estimators of `docs/analysis_plan.md` 7.3 on the state head's S, is labelled exploratory,
and is compared with the Phase 5 H3 cells descriptively only.

## 10. Assumptions to register in `docs/assumptions.md` (new part, before the freeze)
| ID | Value | Plausible range | Sensitivity |
|---|---|---|---|
| DLA1 | Primary population excludes co-located and "In Planung" sites | include either | Section 2.3 (a), 7.3 |
| DLA2 | Classification fitted on all months 2017-01 to 2026-10 (spatial guard only) | temporal hold-out of 12 months | none; declared weaker guard |
| DLA3 | Grids of at most 8 fine-tuning and 4 pretraining configurations; ties within 0.01 to simpler | larger grids | development nested evidence |
| DLA4 | 5 runs per arm, arm metric = mean over runs | 3 to 10 runs; ensemble | Section 7.1 |
| DLA5 | GB inputs: five per-feature summaries | other summaries | none planned |
| DLA6 | Meaningful differences 0.05 macro F1 and 1 month | 0.03 to 0.10; 0.5 to 2 months | report intervals in full |
| DLA7 | Capped error cap 12 months, miss = 12 | 6 to 24 | MdAE with misses as infinity |
| DLA8 | Pool exclusion: fold-0 blocks plus 2 km of fold-0 sites | 0 to 10 km buffer | count of dropped locations |
| DLA9 | Not estimable below 10 sites or 5 blocks; drop rule 5 % of replicates | 5 to 20 sites | n printed with every point |
| DLA10 | Shortcut flag at 0.05 of PT development macro F1 | 0.02 to 0.10 | probe reported in full |
| DLA11 | State head training-base minimum 40 starts and 40 completions pooled | plan 4.3 per technology | DL5 not estimable flag |

## 11. Deviations log
| Date | Section | Change | Reason | Results seen? |
|---|---|---|---|---|
| 2026-12-10 | all | Draft written | task D1 follow-up: pre-registration of the deep learning track | no deep learning result; Phase 4 fold-0 results of the physics track exist and are known to the author (Section 0) |
