Every number carries its source file in an HTML comment. Except for Section 5.2c, all model results below are
development evidence on folds 1 to 4. Section 5.2c reports the one scoring of the frozen D8r comparison on the held-out
fold 0, run once on 2026-12-12<!-- results/dl/fold0_runs.csv -->; it is the only test result in this draft. The PV
track has not been scored on fold 0. The track has two
parts: site classification of battery, PV and negative sites (Sections 2 to 5, including the confirmatory development
rerun D8r), and a PV track that detects visible ground-mounted PV and dates the month it first appears (Section 6).

Quantity labels used throughout: **observed** (registry data, OpenStreetMap mapping, imagery statistics), **detected**
(model output from imagery, including the reading of image panels by the model labeller), **modelled** (scenario or
recall-corrected totals, false positives per area and precision reweighted to a scan prevalence; only the last two
appear here, in Section 6.4). A lead combines a detected month with an observed registry date.

## Self-supervised pretraining and a small temporal transformer for finding construction sites in Sentinel time series

<!-- Motivation paragraph: the author's own words. Not written here (KICKOFF Section 8). It may connect this
     track to his earlier satellite and OSINT work on tracking tankers and to why he wanted to test a learned
     model against the physics features of the main project. -->

[AUTHOR: motivation paragraph]

## 1. Question and summary

The main project detects utility-scale battery storage and ground-mounted solar parks in Germany with a
gradient-boosted detector on hand-built physics features and dates their construction with a hidden Markov model.
This track asks a narrower machine learning question, fixed before any model was trained:

> Does self-supervised pretraining on unlabelled Sentinel time series let a small temporal transformer detect and
> date utility-scale construction with few labels better than the existing gradient-boosted detector?
<!-- docs/dl_plan.md Section 1; docs/dl_eval_protocol.md Section 1 -->

A second question was pre-registered on 2026-12-11, before any model for it was fitted: can the same transformer
tell built ground-mounted PV from land without it, date the first month in which PV is visible, and measure how far
that month runs ahead of the registry?<!-- docs/analysis_plan.md Section 17 -->

The registry shows why dating matters. On the export of 16 November 2026, 753 battery units with
13,082.3 MW gross were registered as planned<!-- docs/data_card_registry.md, Section 3 --> (observed). The 26 planned
battery sites of 100 MW or more hold 8,546.96 MW<!-- results/dl/registry_pipeline_by_size.csv -->, a share of 0.6533
of planned battery MW<!-- results/dl/registry_pipeline_by_size.csv --> (observed). Among planned battery sites of
1 to 5 MW, a share of 0.4721<!-- results/dl/registry_pipeline_by_size.csv --> already carry a planned commissioning
date in the past (observed). The registry records intent; it does not say which of these sites are being built.

What the development folds and the one fold-0 test show, with every result detected:

**Site classification (battery, PV, none)**

* Masked pretraining did not improve site classification. With all training labels it was worse than training
  from scratch or indistinguishable from it, depending on the fine-tuning schedule. With 25 % of the labels the
  point estimates were positive and every interval included zero.
* Against the tuned physics-feature gradient boosting of the main project, the confirmatory development rerun D8r
  with five new seeds was inconclusive at both label fractions. With all labels the transformer scored
  +0.027<!-- results/dl/d8r_contrasts.csv --> macro F1 above it (97.5 % block interval -0.041 to
  0.094<!-- results/dl/d8r_contrasts.csv -->). That meets the protocol's non-inferiority reading and shows no
  advantage. The advantage seen in D8 against an untuned comparator on the same image cache does not carry over.
* On the held-out fold 0, scored once with the frozen D8r configuration, the transformer did not show the
  non-inferiority it showed on the development folds. On 65 sites in 27 blocks<!-- results/dl/d8r_fold0_contrasts.csv --> it scored
  -0.038<!-- results/dl/d8r_fold0_contrasts.csv --> macro F1 against GBp with all labels (97.5 % block interval
  -0.172 to 0.110<!-- results/dl/d8r_fold0_contrasts.csv -->, inconclusive) and
  -0.124<!-- results/dl/d8r_fold0_contrasts.csv --> with 25 % of the labels (-0.207 to
  -0.016<!-- results/dl/d8r_fold0_contrasts.csv -->, "GB better"). With few labels the physics-feature gradient
  boosting is the better classifier on this test. With all labels the test cannot separate the two, and the
  transformer's non-inferiority is not shown.
* Dropping Sentinel-2 cost 0.120 macro F1<!-- results/dl/d8_contrasts.csv -->; dropping Sentinel-1 cost no
  measurable amount.
* A probe for fetch artefacts found that coverage patterns carry some class signal, but no cue-only model came
  within the pre-set margin of the transformer.
* A monthly construction-state head could not be estimated: the development labels hold too few dated events.

**PV track (exploratory unless marked as a pre-registered reading)**

* Site detection of PV stopped on a pre-registered rule: three arms reached average precision of 0.99 or more,
  which the plan treats as a possible leak<!-- results/dl/pv_meta.json -->. A leakage audit found no leakage. The
  population is easy, and site context separates PV parks from the look-alike negatives before any panel is built.
  In the queue and pool rows a logistic regression on five last-12-month band medians nearly matches the
  transformer. Among parks of 1 to 5 MW it does not: the transformer recalled
  0.965<!-- results/dl/pv_dev_taskA_by_group.csv --> of them, the regression
  0.496<!-- results/dl/pv_dev_taskA_by_group.csv -->. This stratum was chosen as the headline after the leakage
  audit, and 116 of its 127<!-- results/dl/pv_dev_taskA_by_group.csv --> parks are OpenStreetMap-mapped PV1 parks
  centred in the chip.
* When the 88 queue sites where the registry has PV and the model labeller sees none count as negatives (the
  pure-visibility sensitivity), transformer recall at a 5 % false-positive rate falls to
  0.525<!-- results/dl/pv_dev_label_selection.csv -->.
* Projected to a national scan, the modelled precision of every arm at the scan prevalence is about 0.02 to
  0.03<!-- results/dl/pv_dev_taskA_extra.csv -->, so most flags would be false. The Task A detector alone cannot
  serve as a national scanner. Whether it is useful for monitoring a known list of candidate sites, such as
  registry-planned sites, where the prior share of PV is higher, is untested.
* The detected first PV month fell within 2 months of the model labeller's first-structure bracket at 23 of
  29<!-- results/dl/pv_dev_taskB_timing_tails.csv --> queue sites, and more than 24 months early at
  3<!-- results/dl/pv_dev_taskB_timing_tails.csv -->. This is agreement with another Sentinel-based model. On 5
  fold-0 sites that labeller's first-structure months differ from the author's by a median of 9
  months<!-- results/labels/model_author_agreement.csv -->.
* Pre-registered reading: registration follows the detected month (L_R supported, Holm-adjusted p
  0.004<!-- results/dl/pv_primary_readings.csv -->). The median lead is at least 3.6
  months<!-- results/dl/pv_lead_diagnostics.csv --> (lower 98.75 % bound 1.5<!-- results/dl/pv_lead_diagnostics.csv -->);
  above 97 months<!-- results/dl/pv_lead_diagnostics.csv --> the distribution is not identified. Commissioning follows
  the detected month by a pre-registered median of 2.8 months<!-- results/dl/pv_taskB_lead.csv --> (95 % block
  interval 1.2 to 3.7<!-- results/dl/pv_taskB_lead.csv -->); without one site whose registry reference is a matching
  gap, the median is 1.5 months<!-- results/dl/pv_lead_diagnostics.csv -->. The detected month is checked only
  against an automated labeller on 29<!-- results/dl/pv_taskB_image.csv --> queue sites and is unchecked for 121 of 143<!-- results/dl/pv_taskB_lead.csv -->
  sites in the L_R cohort. Site context can pull it earlier, which biases both leads upward. Operators must register a
  unit within one month after commissioning<!-- docs/research/mastr.md, Known data-quality issues -->, and first
  structures precede commissioning, so positive leads are expected for built parks. Neither shows that
  the detector sees planned projects before they are registered.
* 14 of 72<!-- results/dl/pv_dev_taskB_false_detections.csv --> registry-planned sites have a decoded PV month. None
  is confirmed, and this is not evidence that the model sees planned parks being built.

## 2. Data

**Labelled sites.** The queue holds 410 sites<!-- results/timeline/split_v1_summary.csv --> in spatial folds built
from 50 km blocks, with sites within 2 km of each other kept in one fold<!-- results/timeline/split_v1_summary.csv -->.
Folds 1 to 4 hold 328 development sites<!-- results/dl/d5_cv_summary.csv --> in 109 blocks<!-- results/dl/d6_cv_summary.csv -->,
with 28 battery sites and 29 to 31 PV sites and 24 negatives per fold<!-- results/timeline/split_v1_summary.csv -->.
The negatives include hard look-alikes (greenhouses, industrial yards, car parks, quarries, warehouse roofs) and
random land; 44 hard negatives and 52 random negatives fall in the development folds<!-- results/dl/d5_cv_by_stratum.csv -->.
The site class target (none, PV, battery) is the registry identity of the site (observed). Registry dates, status
and capacity never enter a model.

**Imagery.** Each site is a stack of 118 months<!-- results/dl/d5_meta.json --> from 2017-01 to 2026-10, with the
Sentinel-2 bands B02, B03, B04, B08, B11, B12 and the Sentinel-1 bands VV and VH on one fixed relative orbit per
site, cut to 32 by 32 pixels at 10 m, with a validity mask for every pixel and month<!-- docs/dl_eval_protocol.md Section 2.1 -->.
Cloudy, snowy or missing months stay missing and enter the model as masked tokens. Nothing is interpolated.

**Unlabelled pool.** For pretraining, 300 further sites were fetched through Earth Engine: 76 registry battery
sites, 74 registry PV sites, 75 OpenStreetMap look-alikes and 75 random land points<!-- results/dl/d7b_pool_summary.csv -->.
Pool sites were dropped if they lay in a fold-0 block or within 2 km of any fold-0 or queue site; the guard passed
in every split<!-- results/dl/d6b_pool_check.csv -->. Per split, pool sites in blocks of the validation fold were
dropped as well, leaving 225, 236, 239 and 226 pool sites<!-- results/dl/d6b_pool_check.csv -->. The mean share of
months with valid Sentinel-2 data was between 0.914 and 0.9238 across pool strata<!-- results/dl/d7b_pool_summary.csv -->
(observed).

**Fold 0.** Fold 0 holds 82 sites in 27 blocks<!-- results/timeline/split_v1_summary.csv -->, labelled by the
author. It was held out from all deep learning development. The frozen D8r comparison was scored on it once
(Section 5.2c); the PV track has not been scored on it. The fold is not fresh for the project
as a whole: the physics track was scored on it once, in its registered run, and those results are known to the
author<!-- docs/dl_eval_protocol.md Section 0 -->. Agents that built or tuned deep learning models worked without
reading fold-0 results of any track. That rule is procedural; code cannot enforce it.

**Model labeller.** On folds 1 to 4 the image labels come from ai_v3, not from people. ai_v3 is a general-purpose
language model (GLM 5.3 Flash) that read the same blind Sentinel panels as the labelling app, without registry
fields<!-- docs/analysis_plan.md Section 13, rows of 2026-12-03, 2026-12-04 and 2026-12-09 -->. It replaced an earlier
labeller unconditionally, before its agreement with the author was known. On fold 0, where the author labelled the
same items, its class labels agree with the author's at kappa 0.079<!-- results/labels/model_author_agreement.csv -->
(95 % block interval -0.008 to 0.162<!-- results/labels/model_author_agreement.csv -->). It sets the Task A filter of
the PV track, the Task B timing reference and the D9 targets.

The PV track adds its own sites from OpenStreetMap and the registry; they are described in Section 6.2.

## 3. Model

The model has three parts<!-- docs/dl_plan.md Section 4; results/dl/d5_meta.json -->.

1. A small convolutional encoder turns each month's 32 by 32 pixel stack, with its validity masks, into one token
   (channel widths 24, 32, 48, 64<!-- results/dl/d5_meta.json -->).
2. A temporal transformer with 2 layers, 4 heads and width 64<!-- results/dl/d5_meta.json --> reads the month
   tokens, with a learned calendar-month embedding. Fully missing months are padded out of attention rather than encoded.
3. A linear head predicts the site class. A per-month state head was designed and implemented (Section 5.5) but
   never trained.

The classifier has 135,147 parameters<!-- results/dl/d5_meta.json -->. Training used a batch size of 16, learning
rate 0.001, weight decay 0.05, at most 40 epochs and random month dropout of 0.15<!-- results/dl/d5_meta.json -->. The
number of epochs was chosen on an inner fold drawn from the training folds; the outer validation fold was only
scored. Runs ran on an Apple M1 laptop through PyTorch MPS, with peak resident memory of 3,765.75 MB in the largest
run<!-- results/dl/d8_meta.json -->.

**Pretraining** hides 40 % of the month tokens and drops a whole sensor with probability 0.15, and the model
reconstructs the hidden values<!-- results/dl/d6_meta.json -->. No label of any kind enters. Two variants were run.
D6 pretrains for 30 epochs on the imagery of the training folds of each split<!-- results/dl/d6_meta.json -->. D6b
pretrains for 20 epochs on the training folds plus the unlabelled pool, with normalised inputs clipped at 6 standard
deviations<!-- results/dl/d6b_meta.json -->. The clip guards against Sentinel-1 VH outliers in the Earth Engine copy
of the data (Section 7).

## 4. Evaluation design

* **Spatial cross-validation.** Four folds over the development data: each fold is held out once and the model is
  trained on the other three. Every result is pooled over the four held-out folds, so each development site is
  scored once per seed by a model that never saw it or its 50 km block.
* **Seeds.** Three fine-tuning seeds per arm in D6, D6b and D8<!-- results/dl/d8_meta.json -->, five new ones in
  D8r<!-- results/dl/d8r_meta.json -->; the arm metric averages them. The protocol asks for
  five<!-- docs/dl_eval_protocol.md Section 3.3 -->. D5 and the shortcut probe used one seed.
* **Label fractions.** 10, 25, 50 and 100 % of the training sites of each split, subsampled by class and nested
  within a draw. The protocol asks for subsampling by 2 km cluster; this deviation is recorded<!-- results/dl/d8_meta.json -->.
* **Intervals.** Percentile intervals from a bootstrap over the 109 development blocks of 50 km, B = 2,000,
  with both arms of a contrast resampled on the same draws and the seeds averaged inside each
  replicate<!-- results/dl/d8_contrasts.csv -->. The two primary D8 cells also carry Bonferroni 97.5 % intervals.
  Site bootstrap intervals are reported alongside in the tables. D8r uses B = 10,000<!-- results/dl/d8r_meta.json -->.
* **Meaningful difference.** 0.05 in macro F1, fixed in the protocol before any result<!-- docs/dl_eval_protocol.md Section 6.2 -->.
* **Guards.** In every development run fold 0 is dropped by the loader before any array reaches a model; only the
  separate fold-0 module of Section 5.2c loads it, once. A shared deny-list refuses
  registry columns in every frame passed to a model. Normalisation statistics come from training rows only. Tests
  cover each guard<!-- docs/reviews/dl-d8.md, Response -->.
* **Shortcut probe.** Positives and negatives were fetched by different routes and may differ in coverage. A probe
  trains models on cues that carry no ground content (validity masks, acquisition metadata, location, quality flags)
  and flags every result if a cue-only model comes within 0.05 macro F1 of the transformer<!-- docs/assumptions.md Part 17b, DLA10 -->.
* **Status of the protocol.** The evaluation protocol is a draft and not frozen. Its design choices were registered
  in the assumptions file after the D5 to D8 development numbers had been seen, so the registration is late, not
  blind<!-- docs/assumptions.md Part 17b -->. The D8 plan was written before any D8 part was trained, but the D5,
  D6 and D6b development results were known at that time<!-- docs/analysis_plan.md Section 13, row of 2026-12-11 -->.
  D8r and the PV track were each written into the analysis plan before
  their first model was trained<!-- docs/analysis_plan.md Sections 16 and 17 -->.

## 5. Results (development folds 1 to 4, detected, exploratory)

All numbers in this section are macro F1 over the three classes on 328 development sites, pooled out of fold, with
95 % block bootstrap intervals unless stated otherwise. The exception is Section 5.2c, the one-shot test on fold 0.

### 5.1 Pretraining does not help at this data scale

**Pretraining on the labelled sites (D6).** With all training labels, the pretrained transformer reached
0.622<!-- results/dl/d6_label_efficiency.csv --> against 0.654<!-- results/dl/d6_label_efficiency.csv --> from
scratch. The difference of -0.031<!-- results/dl/d6_label_efficiency.csv --> has a block interval of -0.062 to
-0.002<!-- results/dl/d6_label_efficiency.csv --> and a site interval of -0.063 to 0.001<!-- results/dl/d6_label_efficiency.csv -->.
With 25 % of the labels the difference was +0.028<!-- results/dl/d6_label_efficiency.csv -->, block interval
-0.014 to 0.068<!-- results/dl/d6_label_efficiency.csv -->.

**Pretraining on the pool (D6b).** Adding 300 unlabelled sites gave +0.036<!-- results/dl/d6b_cv_summary.csv --> over
scratch at 25 % labels, block interval -0.003 to 0.075<!-- results/dl/d6b_cv_summary.csv -->. At 100 % labels the
fine-tuning schedule was fixed in advance from the 25 % inner folds (encoder learning rate at 0.1 of the head
rate)<!-- results/dl/d6b_schedule_choice.csv -->, and the pool model fell below scratch by
-0.067<!-- results/dl/d6b_cv_summary.csv -->, block interval -0.110 to -0.026<!-- results/dl/d6b_cv_summary.csv -->.
A check arm with the default schedule gave -0.022<!-- results/dl/d6b_cv_summary.csv -->, block interval -0.051 to
0.003<!-- results/dl/d6b_cv_summary.csv -->. That check arm was added after the fixed-schedule runs had scored below
scratch, so it is not a selected configuration<!-- results/dl/d6b_meta.json -->.

**Frozen encoders.** A linear probe on frozen encoders gave mean macro F1 of 0.578 for the pool encoder, 0.562 for
the D6 encoder and 0.532 for a randomly initialised encoder<!-- results/dl/d6b_probe.csv -->. These are point estimates
over four splits without an interval. The pool encoder was above the D6 encoder in three of four splits, and in one
split the random encoder scored highest<!-- results/dl/d6b_probe.csv -->. The probe gives weak, unquantified evidence
that pretraining encoded some class information. It did not change the fine-tuned classifier.

**Label efficiency (D8).** With the default schedule at every fraction, pool pretraining minus scratch was:

| Labels | Pool minus scratch | 95 % block interval |
|---|---|---|
| 10 % | -0.021 <!-- results/dl/d8_contrasts.csv --> | -0.052 to 0.013 <!-- results/dl/d8_contrasts.csv --> |
| 25 % | +0.037 <!-- results/dl/d8_contrasts.csv --> | -0.004 to 0.078 <!-- results/dl/d8_contrasts.csv --> |
| 50 % | -0.057 <!-- results/dl/d8_contrasts.csv --> | -0.088 to -0.025 <!-- results/dl/d8_contrasts.csv --> |
| 100 % | -0.022 <!-- results/dl/d8_contrasts.csv --> | -0.051 to 0.003 <!-- results/dl/d8_contrasts.csv --> |

Read against the 0.05 margin, a meaningful gain is ruled out at 10, 50 and 100 % and not ruled out at 25 %. The
pool arm clips its inputs and the scratch arm does not. Rerunning scratch with the same clip changed its macro F1 by
-0.000<!-- results/dl/d8_contrasts.csv --> at 25 % (block interval -0.014 to 0.015<!-- results/dl/d8_contrasts.csv -->)
and +0.003<!-- results/dl/d8_contrasts.csv --> at 100 % (block interval -0.019 to 0.025<!-- results/dl/d8_contrasts.csv -->),
so the clip does not explain the comparison.

Several choices favoured the pretrained arms. The default schedule of the pool arm was chosen after outer-fold
scores were seen<!-- docs/reviews/dl-d8.md, M3 -->. In D6b the pretrained arms could choose among three schedules
while scratch had one<!-- results/dl/d6b_meta.json -->. The pretraining corpora included the unlabelled imagery of
the inner early-stopping fold<!-- results/dl/d6_meta.json -->. Each of these choices biases toward pretraining, so
the negative result is not an artefact of them. Pretraining was run once per split, so its own seed variance is not
sampled<!-- results/dl/d8_meta.json -->.

The scratch learning curve is not monotone: 0.501<!-- results/dl/d8_summary.csv --> at 10 % and
0.493<!-- results/dl/d8_summary.csv --> at 25 %, with seed standard deviations of 0.045 and
0.023<!-- results/dl/d8_summary.csv -->. Any single fraction is therefore a noisy reading; the four fractions taken
together carry the evidence.

### 5.2 Transformer versus gradient boosting on the same image cache (D8, exploratory)

The comparator in D5 and D8 is a gradient-boosted classifier on the same image cache: yearly medians of the monthly
chip median and standard deviation of the eight bands and three indices, with fixed hyperparameters and no
tuning<!-- results/dl/d5_meta.json -->. It is not the tuned physics-feature detector that the protocol registers as
the comparator<!-- docs/assumptions.md Part 17, DL5 -->, and D8 does not answer that question. D8r does
(Section 5.2b).

| Labels | Scratch transformer | Gradient boosting | Difference | 97.5 % block interval |
|---|---|---|---|---|
| 25 % | 0.493 <!-- results/dl/d8_summary.csv --> | 0.511 <!-- results/dl/d8_summary.csv --> | -0.018 <!-- results/dl/d8_contrasts.csv --> | -0.073 to 0.035 <!-- results/dl/d8_contrasts.csv --> |
| 100 % | 0.654 <!-- results/dl/d8_summary.csv --> | 0.592 <!-- results/dl/d8_summary.csv --> | +0.061 <!-- results/dl/d8_contrasts.csv --> | 0.001 to 0.122 <!-- results/dl/d8_contrasts.csv --> |

At 10 % and 50 % the differences were +0.066<!-- results/dl/d8_contrasts.csv --> (95 % block interval 0.023 to
0.107<!-- results/dl/d8_contrasts.csv -->) and +0.013<!-- results/dl/d8_contrasts.csv --> (-0.021 to
0.048<!-- results/dl/d8_contrasts.csv -->), both secondary.

With all labels the transformer is not worse than this comparator, since the lower bound lies well above -0.05.
Whether it is better is not shown. The independent review gives three reasons to treat the 100 % cell as exploratory:

* **M1.** Both sides of the 100 % cell were computed and read before the D8 analysis plan was written. The scratch
  side reuses the D6 runs and the gradient-boosted side is deterministic and equal to D5, so only the interval was
  new. At 25 % only the gradient-boosted side was new<!-- docs/reviews/dl-d8.md, M1 -->.
* **M2.** The lower 97.5 % bound of 0.001 is within bootstrap Monte Carlo error of zero. Reruns with nine
  other bootstrap seeds give lower bounds of 0.0010 to 0.0066<!-- results/dl/d8_review_mc_bounds.csv -->, and an
  independent resampling implementation gives 0.0028<!-- results/dl/d8_review_mc_bounds.csv -->. One of the three seeds shows a
  difference of only 0.014<!-- results/dl/d8_contrasts.csv -->, against 0.086 and 0.084 for the
  others<!-- results/dl/d8_contrasts.csv -->. The transformer's epochs are chosen on an inner fold; the
  gradient-boosted model gets no equivalent tuning.
* **M3.** The pretrained arm's schedule was chosen after outer-fold results, so comparisons of that arm with
  gradient boosting are optimistic<!-- docs/reviews/dl-d8.md, M3 -->. They are not reported here.

On the protocol's primary population, which leaves out co-located and planned sites (256
sites<!-- results/dl/shortcut_probe.csv -->), the single-seed D5 transformer reached 0.703<!-- results/dl/shortcut_probe.csv -->
and the same-cache gradient-boosted model 0.602<!-- results/dl/shortcut_probe.csv -->. This population carries the same
caveats.

By registry size class (observed, used only to stratify the evaluation), the scratch transformer at 100 % labels
recalled 0.567<!-- results/dl/d8_size_recall.csv --> of battery sites of 1 to 5 MW, against 0.425<!-- results/dl/d8_size_recall.csv --> for gradient boosting.
The transformer's site bootstrap interval of 0.45 to 0.683<!-- results/dl/d8_size_recall.csv --> resamples sites,
not blocks, so it ignores spatial dependence and is too narrow; the file holds no block interval for this cell.
The class of 100 MW or more holds 9 development battery sites<!-- results/dl/d8_size_recall.csv --> and gets point
estimates only.

### 5.2b Confirmatory development comparison with the physics-feature comparator (D8r)

D8r answers the review of D8. Its arms, seeds, populations, interval and decision rule were written into the
analysis plan before any D8r model was trained, and every D8r command checked the hash of that
section<!-- results/dl/d8r_meta.json -->. Five training seeds were used that no earlier run had
used<!-- results/dl/d8r_meta.json -->. The comparator (GBp) is the one the protocol registers: a three-class
gradient-boosted classifier on site summaries of the 50 allow-listed physics features of the main project (median,
10th and 90th percentile, median of the last 12 months and largest year-on-year change), 250
inputs<!-- results/dl/d8r_meta.json -->. It was tuned over an 8-entry grid<!-- results/dl/d8r_meta.json --> inside
each training split by leaving out one training fold at a time; the outer fold never entered
tuning<!-- docs/analysis_plan.md Section 16 -->. "Confirmatory" means that nothing was chosen after a D8r number
existed. It is still development evidence on folds 1 to 4; the fold-0 test is in Section 5.2c.

The primary population is the protocol population without co-located and planned sites: 256 development sites in
106 blocks<!-- results/dl/d8r_contrasts.csv -->. Macro F1, mean over 5 runs, paired 50 km block bootstrap with
B = 10,000<!-- results/dl/d8r_contrasts.csv -->:

| Labels | Transformer | GBp | Difference | 97.5 % block interval | Decision |
|---|---|---|---|---|---|
| 100 % | 0.683 <!-- results/dl/d8r_summary.csv --> | 0.656 <!-- results/dl/d8r_summary.csv --> | +0.027 <!-- results/dl/d8r_contrasts.csv --> | -0.041 to 0.094 <!-- results/dl/d8r_contrasts.csv --> | inconclusive <!-- results/dl/d8r_meta.json --> |
| 25 % | 0.522 <!-- results/dl/d8r_summary.csv --> | 0.539 <!-- results/dl/d8r_summary.csv --> | -0.017 <!-- results/dl/d8r_contrasts.csv --> | -0.069 to 0.033 <!-- results/dl/d8r_contrasts.csv --> | inconclusive <!-- results/dl/d8r_meta.json --> |

The Monte Carlo standard errors of the four bounds lie between 0.0008 and 0.0013<!-- results/dl/d8r_contrasts.csv -->,
so the decisions do not depend on the bootstrap seed. Neither cell meets the rule for "transformer better" or "GB
better", so there is no pooled verdict<!-- results/dl/d8r_meta.json -->. At 100 % the lower bound lies above -0.05,
which the protocol reads as non-inferior. At 25 % the lower bound lies below -0.05, so non-inferiority is not shown
there. The five run-level differences at 100 % ranged from 0.0004 to 0.0585<!-- results/dl/d8r_contrasts.csv -->. No
stop rule fired<!-- docs/analysis_plan.md, D8r outcome note after Section 17; results/dl/d8r_meta.json holds no stop-rule record -->.

Secondary contrasts at 100 % (95 % intervals, no decision attached):

* Transformer minus the same-cache gradient boosting of D5 and D8: +0.082<!-- results/dl/d8r_contrasts.csv -->
  (0.024 to 0.139<!-- results/dl/d8r_contrasts.csv -->).
* Physics-feature minus same-cache gradient boosting: +0.054<!-- results/dl/d8r_contrasts.csv --> (-0.010 to
  0.116<!-- results/dl/d8r_contrasts.csv -->).
* Transformer minus GBp on all 328 development sites: +0.046<!-- results/dl/d8r_contrasts.csv --> (-0.008 to
  0.098<!-- results/dl/d8r_contrasts.csv -->).

The transformer's margin over the untuned same-cache model largely disappears once gradient boosting gets the physics
features and tuning. By registry size class at 100 % labels, the transformer recalled
0.650<!-- results/dl/d8r_size_recall.csv --> of battery sites of 1 to 5 MW (95 % block interval 0.521 to
0.759<!-- results/dl/d8r_size_recall.csv -->, 28 sites<!-- results/dl/d8r_size_recall.csv -->) and GBp
0.679<!-- results/dl/d8r_size_recall.csv --> (0.519 to 0.833<!-- results/dl/d8r_size_recall.csv -->). The small-site
advantage of Section 5.2 does not appear against GBp.

### 5.2c Held-out test (fold 0, one shot)

Both arms were retrained on all 328 development sites<!-- results/dl/d8r_fold0_meta.json --> with the configuration
frozen at the end of Section 16 of the analysis plan, five runs each at 100 % and 25 % of the labels, and fold 0 was
loaded once, after the trained models had been frozen by hash<!-- results/dl/fold0_runs.csv -->. The two primary
cells were then compared with the decision rule of Section 5.2b, on a paired 50 km block bootstrap over the fold-0
blocks with B = 10,000 and 97.5 % intervals<!-- results/dl/d8r_fold0_meta.json -->.

The truth is the stratum class, the registry identity of the site (observed), not the author's image labels. The
primary population is protocol 2.3 without co-located and planned sites: 65 sites<!-- results/dl/d8r_fold0_summary.csv -->
in 27 blocks<!-- results/dl/d8r_fold0_summary.csv -->, of which 24 are negatives, 20 PV and 21
battery<!-- results/dl/d8r_fold0_summary.csv -->. Macro F1, mean over 5 runs, with 95 % block intervals for each arm:

| Labels | Transformer | GBp |
|---|---|---|
| 100 % | 0.689 (0.603 to 0.770) <!-- results/dl/d8r_fold0_summary.csv --> | 0.727 (0.609 to 0.822) <!-- results/dl/d8r_fold0_summary.csv --> |
| 25 % | 0.553 (0.491 to 0.610) <!-- results/dl/d8r_fold0_summary.csv --> | 0.677 (0.591 to 0.733) <!-- results/dl/d8r_fold0_summary.csv --> |

The primary contrasts, transformer minus GBp:

| Labels | Difference | 97.5 % block interval | Decision | Protocol 6.3 reading |
|---|---|---|---|---|
| 100 % | -0.038 <!-- results/dl/d8r_fold0_contrasts.csv --> | -0.172 to 0.110 <!-- results/dl/d8r_fold0_contrasts.csv --> | inconclusive <!-- results/dl/d8r_fold0_contrasts.csv --> | below the 0.05 margin <!-- results/dl/d8r_fold0_contrasts.csv --> |
| 25 % | -0.124 <!-- results/dl/d8r_fold0_contrasts.csv --> | -0.207 to -0.016 <!-- results/dl/d8r_fold0_contrasts.csv --> | GB better <!-- results/dl/d8r_fold0_contrasts.csv --> | meaningful size <!-- results/dl/d8r_fold0_contrasts.csv --> |

The last column quotes the results file. Section 16 reads a cell as non-inferior only if its lower bound lies above
-0.05<!-- docs/analysis_plan.md Section 16, decision rule per primary cell -->; "below the 0.05 margin" at 100 % means
that the lower bound lies below -0.05, so non-inferiority is not shown.
The two cells disagree, so there is no pooled verdict<!-- results/dl/d8r_fold0_meta.json -->. The Monte Carlo
standard errors of the four bounds lie between 0.0013 and 0.0017<!-- results/dl/d8r_fold0_contrasts.csv -->, and
across ten bootstrap seeds the upper 25 % bound stayed between -0.0164 and
-0.0115<!-- results/dl/d8r_fold0_contrasts.csv -->, so the "GB better" decision does not depend on the bootstrap seed.

On the development folds the comparison was inconclusive, with a point estimate of
+0.027<!-- results/dl/d8r_contrasts.csv --> above GBp with all labels; on fold 0 it is
-0.038<!-- results/dl/d8r_fold0_contrasts.csv -->, and the lower bound of -0.172 lies below -0.05, so the
non-inferiority reading of Section 5.2b is not reproduced. The interval is wide enough to include a gain of 0.110 for
the transformer as well, so the 100 % cell does not show GBp to be better. With 25 % of the labels the gradient
boosting is better, by more than the 0.05 margin in the point estimate; the upper bound of -0.016 does not exclude a
difference smaller than the margin. GBp at 100 % is one deterministic model (five identical runs), so the
intervals cover block sampling of the test sites, not retraining variance. Run by run, the 25 % difference was below zero in four of five
runs<!-- results/dl/d8r_fold0_contrasts.csv -->.

By class at 25 %, the transformer's deficit lies in the negative and battery classes, with F1 of 0.427 and 0.470
against 0.644 and 0.680 for GBp<!-- results/dl/d8r_fold0_summary.csv -->; on PV it scored 0.762 against
0.707<!-- results/dl/d8r_fold0_summary.csv -->. GBp gave the same macro F1 in all five runs at
100 %<!-- results/dl/d8r_fold0_summary.csv -->, so the run spread in that cell comes from the transformer seeds.
Recall by registry size class rests on 2 to 8 sites per cell<!-- results/dl/d8r_fold0_size_recall.csv --> and is
reported as points only in the file.

**Secondary rows** (95 % intervals, no decision attached), on all 82 fold-0 sites, 12 of them
co-located<!-- results/dl/d8r_fold0_summary.csv -->:

* Protocol 2.3(a) scoring, where a co-located site counts as correct if the prediction is any technology present at
  the chip: -0.020<!-- results/dl/d8r_fold0_contrasts.csv --> at 100 % (-0.133 to
  0.106<!-- results/dl/d8r_fold0_contrasts.csv -->) and -0.094<!-- results/dl/d8r_fold0_contrasts.csv --> at 25 %
  (-0.164 to -0.008<!-- results/dl/d8r_fold0_contrasts.csv -->).
* Stratum-class scoring, the development convention of Section 16:
  -0.036<!-- results/dl/d8r_fold0_contrasts.csv --> at 100 % (-0.140 to
  0.077<!-- results/dl/d8r_fold0_contrasts.csv -->) and -0.118<!-- results/dl/d8r_fold0_contrasts.csv --> at 25 %
  (-0.180 to -0.042<!-- results/dl/d8r_fold0_contrasts.csv -->).

Both rules for scoring the secondary population were fixed before fold 0 was
loaded<!-- docs/analysis_plan.md Section 13, row of 2026-12-12 before the D8r fold-0 run -->. They point the same way
as the primary cells.

**Stop rules.** None of the 28 checks fired<!-- results/dl/d8r_fold0_meta.json -->. The highest single-run macro F1
was 0.757<!-- results/dl/d8r_fold0_summary.csv -->, far below the 0.95 stop. The Section 16 development rule on an
absolute difference of 0.25 or more was not part of the fold-0 rules, which name protocol 5.4.7
only<!-- docs/analysis_plan.md Section 16, frozen configuration for a single later fold-0 run -->; the largest primary
difference was 0.124 in absolute value<!-- results/dl/d8r_fold0_contrasts.csv -->. The rule on recall 1.0 applies
only to cells of the 1 to 5 MW class, and it needs at least 10 sites in the cell. Every 1 to 5 MW cell has fewer than
10 sites (n 5 to 9<!-- results/dl/d8r_fold0_size_recall.csv -->), so all 16 recall checks were
inert<!-- results/dl/d8r_fold0_meta.json -->. That the rule would be inert was recorded before the run, and no
substitute rule was added<!-- docs/analysis_plan.md Section 13, row of 2026-12-12 before the D8r fold-0 run -->. One of these inert cells
would have met the condition: GBp at 100 % recalled 1.0 of the 6 PV sites of 1 to 5 MW in the primary
population<!-- results/dl/d8r_fold0_size_recall.csv -->.

### 5.3 Sensor ablation

Each sensor was removed by setting its validity mask to zero in training and validation, so that months holding
only that sensor became missing months; the architecture stayed the same<!-- docs/assumptions.md Part 17, DL4 -->.
At 100 % labels:

| Inputs | Macro F1 | Minus both sensors | 95 % block interval |
|---|---|---|---|
| Both sensors | 0.654 <!-- results/dl/d8_summary.csv --> | | |
| Sentinel-1 only | 0.534 <!-- results/dl/d8_summary.csv --> | -0.120 <!-- results/dl/d8_contrasts.csv --> | -0.163 to -0.077 <!-- results/dl/d8_contrasts.csv --> |
| Sentinel-2 only | 0.646 <!-- results/dl/d8_summary.csv --> | -0.008 <!-- results/dl/d8_contrasts.csv --> | -0.040 to 0.025 <!-- results/dl/d8_contrasts.csv --> |

The interval for Sentinel-2 only lies inside the 0.05 margin on both sides, so on these sites the radar adds no
measurable class information to the optical series. The Sentinel-1-only score may itself be inflated by coverage:
every battery site has all 118 Sentinel-1 months, while some negatives miss
months<!-- results/dl/d8_review_s1_coverage.csv -->. It is best read as an upper bound on what the radar content alone supports.

### 5.4 Shortcut probe

The reference is the single-seed D5 scratch transformer at 0.678<!-- results/dl/shortcut_probe.csv --> on all
development sites. Models that see no ground content scored:

| Cue-only arm | Macro F1 |
|---|---|
| Gradient boosting on mask patterns | 0.437 <!-- results/dl/shortcut_probe.csv --> |
| Gradient boosting on acquisition metadata | 0.358 <!-- results/dl/shortcut_probe.csv --> |
| Gradient boosting on quality flags | 0.366 <!-- results/dl/shortcut_probe.csv --> |
| Gradient boosting on location | 0.352 <!-- results/dl/shortcut_probe.csv --> |
| Gradient boosting on all cues | 0.455 <!-- results/dl/shortcut_probe.csv --> |
| Transformer on masks only (pixel values set to 0) | 0.334 <!-- results/dl/shortcut_probe.csv --> |

The best cue-only arm lies 0.223<!-- results/dl/shortcut_probe.csv --> below the reference, paired block interval
-0.291 to -0.155<!-- results/dl/shortcut_probe.csv -->, so no arm comes within the 0.05 flag margin. The
transformer's result is therefore not explained by coverage alone. Coverage does carry some class signal, since the mask
pattern model scores above the roughly 0.33 expected by chance<!-- docs/reviews/dl-d8.md, Response -->. The mask-only transformer is a weak
probe, below chance in every fold (highest fold macro F1 0.317<!-- results/dl/shortcut_probe.csv -->), so the gradient-boosted
mask arm is the binding bound. The probe used one seed and was run against the scratch transformer, since no
pretrained configuration has been selected<!-- docs/assumptions.md Part 17b, DLA10 -->.

### 5.5 Monthly state head: not estimable at the pre-set label gate (D9)

The second goal was a per-month state head (undisturbed, cleared, under construction, complete) trained on monthly
targets from imagery labels, never from registry dates. Its targets, a censored loss for months inside uncertain
event brackets, monotone decoding and the multi-task head are implemented and tested. The protocol set a minimum
training base of 40 dated starts and 40 dated completions before any model may be
fitted<!-- docs/assumptions.md Part 17b, DLA11 -->.

The registered development labels come from a model labeller (ai_v3) that read the same Sentinel panels as the
app<!-- results/dl/d9_meta.json -->; no human labels exist on the development folds<!-- results/dl/d9_meta.json -->.
They give 34 dated starts and 33 dated completions pooled<!-- results/dl/d9_meta.json -->, of which battery
contributes 5 starts and 4 completions<!-- results/dl/d9_feasibility.csv --> and PV 29 and
29<!-- results/dl/d9_feasibility.csv --> (detected label counts). The gate is not met, so no state head was trained
and no comparison with the hidden Markov model was run. One development fold holds no dated battery target at
all<!-- results/dl/d9_feasibility_by_fold.csv -->.

The retired labeller ai_v2 holds more dated events<!-- results/dl/d9_feasibility.csv -->, but using it would need a
logged deviation, because the switch to ai_v3 was registered as unconditional. The planned table of registry MW at
sites detected as under construction, by federal state and month, depends on this head and was not built.

## 6. PV track: visible ground-mounted PV and the month it first appears

### 6.1 Question

In the classification track the target is the registry class, so a planned site counts as positive although nothing
may be built there. The PV track sets the target to what the imagery shows. It asks three questions, fixed on
2026-12-11 before any PV-track model was trained or scored<!-- docs/analysis_plan.md Section 17 -->:

1. **Task A.** Is ground-mounted PV built and visible at the end of the series (2026-10)?
2. **Task B, step 1.** In which month does PV first become visible?
3. **Task B, step 2.** By how many months does that month precede registration (L_R) and commissioning (L_C) in the
   registry?

### 6.2 Design

* **Sites and labels.** Task A draws on three sources<!-- docs/analysis_plan.md Section 17.1 -->. Development
  queue sites count where the ai_v3 label and the registry agree; registry-planned sites and sites where the two
  disagree are excluded. Pool sites and a new Earth Engine list (PV1) add operational registry ground PV sites that
  lie inside or within 200 m of an OpenStreetMap solar polygon, and negatives at least 1 km from every polygon and
  registry site. The primary population holds 621 sites in 128 blocks with 366
  positives<!-- results/dl/pv_meta.json -->: 307 from PV1, 35 from the queue and 24 from the
  pool<!-- results/dl/pv_dev_taskA_by_group.csv --> (observed composition). Its negatives are the confusers:
  look-alikes, battery sites without PV and pilot sites. Random land does not set the threshold.
* **Guards.** Folds 1 to 4 of the existing 50 km blocks; fold 0 is never loaded. Registry identity, status and
  capacity enter only as filters and evaluation strata (observed). Registry dates are read only by the lead step,
  after the detected months had been frozen by hash<!-- docs/analysis_plan.md Section 17.4 -->. There is no
  temporal hold-out, because the Task A target is the state at 2026-10; the guard is spatial
  only<!-- results/dl/pv_meta.json -->.
* **Arms.** SC: the scratch transformer with two classes, 5 runs. PT: the same transformer fine-tuned from a
  pretrained encoder, 3 runs. GBt: tuned gradient boosting on the same-cache yearly summaries, 5 runs; physics
  features do not exist for pool and PV1 sites. GB-mask and GB-cues: probes on validity masks, acquisition metadata
  and location. After the leakage audit two simple baselines were added: the last-12-month median of Sentinel-1 VV
  alone, and a logistic regression on five last-12-month band medians<!-- docs/analysis_plan.md Section 13, DV-PV1b -->.
* **Metric.** Recall at a false-positive rate of 0.05 against the confuser negatives, on pooled out-of-fold
  scores<!-- docs/analysis_plan.md Section 17.3 -->.
* **Task B.** For each month t the out-of-fold transformer scores the series truncated at t. A monotone two-state
  decoder at threshold 0.5 gives D, the first month on the PV state. Step 1 compares D with the ai_v3 bracket of
  first visible structures on 29 queue items in 25 blocks<!-- results/dl/pv_taskB_image.csv -->. Step 2 estimates
  L_R and L_C with a truncation-aware nonparametric maximum likelihood estimator, with right censoring at the
  registry snapshot (2026-11) and right truncation for sites drawn from the registry. The primary cohort holds sites
  with D at or before 2024-11<!-- docs/analysis_plan.md Section 17.4 -->.
* **Readings.** Four confirmatory readings form one Holm family at 0.05: SC "works" on Task A, SC minus GBt, L_R and
  L_C. Everything else is exploratory. Stop rules send the run to a leakage audit, among them an average precision
  of 0.99 or more for any arm<!-- docs/analysis_plan.md Section 17.3 -->.

### 6.3 What happened

1. **The Task A stop rule fired.** SC, PT and GBt reached a run-mean average precision of 0.99 or more on the
   primary population<!-- results/dl/pv_meta.json -->.
2. **The leakage audit found no leakage and no fetch artefact**<!-- docs/reviews/pv-leakage-audit.md -->. A source
   probe on negatives reached ROC AUC 0.551<!-- results/dl/pv_source_probe.csv --> (95 % block interval 0.493 to
   0.604<!-- results/dl/pv_source_probe.csv -->), below its flag of 0.70. The population is easy: 307 of
   366<!-- results/dl/pv_dev_taskA_by_group.csv --> positives are chips centred on OpenStreetMap-mapped parks. Within
   the queue and pool rows no arm reaches 0.99; SC average precision there is
   0.956<!-- results/dl/pv_dev_taskA_summary.csv -->. The audit also found that site context separates PV sites from
   confusers before any panel exists: gradient boosting on 2017 imagery alone reaches ROC AUC
   0.944<!-- results/dl/pv_site_context_auc.csv --> (95 % block interval 0.911 to
   0.970<!-- results/dl/pv_site_context_auc.csv -->) on queue PV sites whose first
   structures came later. PV parks
   sit on open farmland; quarries, yards and battery sites do not.
3. **DV-PV1.** Task A became exploratory. Both Task A readings are recorded as "not read (stop rule fired)" with
   p = 1<!-- results/dl/pv_primary_readings.csv -->, and the Holm family of four is kept, which is at least as strict
   as the pre-registered adjustment. The 1 to 5 MW stratum was chosen as the Task A headline after the audit.
4. **DV-PV1b,** after review of DV-PV1, withdrew a proposed change to the fold-0 stop rule, so the fold-0 rules of the
   plan stand word for word. It added a post-hoc false-detection check and a site-context caveat to every lead
   reading. It also records that decoding ran 32 seconds after DV-PV1 and before its
   review<!-- docs/analysis_plan.md Section 13, DV-PV1b -->; no Task B output was opened before DV-PV1b.
5. **DV-PV1c** added an exploratory diagnosis of the L_R median after the lead table had been
   seen<!-- docs/analysis_plan.md Section 13, DV-PV1c -->.
6. **Interim look.** During the overnight run, pooled recall and AUC were computed in a scratch script from 9 of 20
   SC parts<!-- docs/analysis_plan.md Section 13 -->. Nothing was written to the results, no rule changed, and Task B
   was not looked at. The look preceded the stop and DV-PV1 and was disclosed after review.
7. **DV-PV1d.** The stop ended the summary before several pre-registered Task A items were produced: the
   label-selection flag, the registry-plus-OpenStreetMap, registry-decides and pure-visibility populations, the
   random-land false-positive rate and its projections, calibration and the excluded-group shares. They were computed
   later with the definitions unchanged, after the Task A, Task B and lead results had been seen. The same entry fixes
   how L_R is reported (Section 6.6) and marks the timing tails and the planned-site breakdown as
   exploratory<!-- docs/analysis_plan.md Section 13, DV-PV1d -->.

### 6.4 Task A results (exploratory; the stop rule fired)

Primary population, 621 sites<!-- results/dl/pv_dev_taskA_summary.csv -->, 95 % block intervals:

| Arm | Recall at FPR 0.05 | ROC AUC | Recall, 1 to 5 MW (127 parks) |
|---|---|---|---|
| SC transformer | 0.983 (0.967 to 0.993) <!-- results/dl/pv_dev_taskA_summary.csv --> | 0.988 <!-- results/dl/pv_dev_taskA_summary.csv --> | 0.965 (0.937 to 0.987) <!-- results/dl/pv_dev_taskA_by_group.csv --> |
| PT transformer | 0.979 (0.968 to 0.992) <!-- results/dl/pv_dev_taskA_summary.csv --> | 0.989 <!-- results/dl/pv_dev_taskA_summary.csv --> | 0.966 (0.935 to 0.991) <!-- results/dl/pv_dev_taskA_by_group.csv --> |
| GBt gradient boosting | 0.918 (0.872 to 0.969) <!-- results/dl/pv_dev_taskA_summary.csv --> | 0.986 <!-- results/dl/pv_dev_taskA_summary.csv --> | 0.780 (0.706 to 0.859) <!-- results/dl/pv_dev_taskA_by_group.csv --> |
| Five-feature logistic regression | 0.776 (0.717 to 0.868) <!-- results/dl/pv_dev_taskA_summary.csv --> | 0.960 <!-- results/dl/pv_dev_taskA_summary.csv --> | 0.496 (0.411 to 0.587) <!-- results/dl/pv_dev_taskA_by_group.csv --> |
| Sentinel-1 VV median alone | 0.686 (0.445 to 0.813) <!-- results/dl/pv_dev_taskA_summary.csv --> | 0.926 <!-- results/dl/pv_dev_taskA_summary.csv --> | 0.449 (0.361 to 0.545) <!-- results/dl/pv_dev_taskA_by_group.csv --> |
| GB-cues probe | 0.156 (0.089 to 0.267) <!-- results/dl/pv_dev_taskA_summary.csv --> | 0.719 <!-- results/dl/pv_dev_taskA_summary.csv --> | 0.063 (0.023 to 0.112) <!-- results/dl/pv_dev_taskA_by_group.csv --> |

The pooled numbers are dominated by PV1. Read by source, the simple baselines come close:

* Queue rows only (147 sites, 35 positives<!-- results/dl/pv_dev_taskA_summary.csv -->): SC
  0.983<!-- results/dl/pv_dev_taskA_summary.csv -->, GBt 0.971<!-- results/dl/pv_dev_taskA_summary.csv -->,
  logistic regression 0.971<!-- results/dl/pv_dev_taskA_summary.csv -->.
* Queue plus pool (236 sites, 59 positives<!-- results/dl/pv_dev_taskA_summary.csv -->): SC
  0.963<!-- results/dl/pv_dev_taskA_summary.csv -->, GBt 0.983<!-- results/dl/pv_dev_taskA_summary.csv -->,
  logistic regression 0.932<!-- results/dl/pv_dev_taskA_summary.csv -->. SC minus GBt is
  -0.020<!-- results/dl/pv_dev_taskA_contrasts.csv --> (-0.069 to 0.079<!-- results/dl/pv_dev_taskA_contrasts.csv -->),
  SC minus the regression +0.031<!-- results/dl/pv_dev_taskA_contrasts.csv --> (-0.013 to
  0.142<!-- results/dl/pv_dev_taskA_contrasts.csv -->).
* PV1 rows only: SC minus the regression +0.263<!-- results/dl/pv_dev_taskA_contrasts.csv --> (0.108 to
  0.410<!-- results/dl/pv_dev_taskA_contrasts.csv -->).

The transformer's clear margin is among parks of 1 to 5 MW, the stratum chosen as headline after the audit. Of those 127 positives, 116 come from
PV1<!-- results/dl/pv_dev_taskA_by_group.csv --> and 3 from the queue<!-- results/dl/pv_dev_taskA_by_group.csv -->,
so the small-park result describes OpenStreetMap-mapped parks centred in the chip. Pooled, SC minus GBt is
+0.064<!-- results/dl/pv_dev_taskA_contrasts.csv --> (0.015 to 0.110<!-- results/dl/pv_dev_taskA_contrasts.csv -->);
this was the pre-registered contrast, but after the stop it is not read as one.

At the SC threshold, the share of negatives flagged as PV was 0.121<!-- results/dl/pv_dev_taskA_by_group.csv --> for
battery sites (0.060 to 0.194<!-- results/dl/pv_dev_taskA_by_group.csv -->),
0.025<!-- results/dl/pv_dev_taskA_by_group.csv --> for look-alikes and 0.052<!-- results/dl/pv_dev_taskA_by_group.csv -->
for random land. Battery construction is the most frequent confuser.

**Other truths (pre-registered, computed late under DV-PV1d<!-- docs/analysis_plan.md Section 13, DV-PV1d -->).** Recall of SC at FPR 0.05:

* Registry plus OpenStreetMap, which needs no ai_v3 label (645 sites, 390 positives<!-- results/dl/pv_dev_label_selection.csv -->):
  0.972<!-- results/dl/pv_dev_label_selection.csv --> (0.955 to 0.986<!-- results/dl/pv_dev_label_selection.csv -->).
* Registry decides conflicts (913 sites, 454 positives<!-- results/dl/pv_dev_label_selection.csv -->):
  0.948<!-- results/dl/pv_dev_label_selection.csv --> (0.929 to 0.967<!-- results/dl/pv_dev_label_selection.csv -->).
* Pure visibility, where ai_v3 decides conflicts (913 sites, 366 positives<!-- results/dl/pv_dev_label_selection.csv -->):
  0.525<!-- results/dl/pv_dev_label_selection.csv --> (0.393 to 0.700<!-- results/dl/pv_dev_label_selection.csv -->),
  below the PV-track bar. GBt reaches 0.467<!-- results/dl/pv_dev_label_selection.csv --> and the logistic regression
  0.473<!-- results/dl/pv_dev_label_selection.csv -->.

Under pure visibility the 88 queue sites where the registry has PV and ai_v3 sees none count as negatives. SC scores
0.805<!-- results/dl/pv_dev_label_selection.csv --> of them above its threshold (95 % block interval 0.729 to
0.878<!-- results/dl/pv_dev_label_selection.csv -->), against 0.989<!-- results/dl/pv_dev_label_selection.csv --> of
the 35 queue positives. Under this truth most of them become false positives. Whether the transformer or the
labeller is right on these sites cannot be decided without human labels. The gap of
0.184<!-- results/dl/pv_dev_label_selection.csv --> lies below the pre-registered flag of 0.20, so Task A is not
marked label-selection dependent; its interval of 0.111 to 0.269<!-- results/dl/pv_dev_label_selection.csv -->
reaches past the flag.

**What a national scan would see (pre-registered, computed late under DV-PV1d<!-- docs/analysis_plan.md Section 13, DV-PV1d -->).**
The false-positive rate on random land at each arm's primary threshold is detected. The projection to false positives
per 1,000 km2 (one 32 px chip per scan cell) and the precision at the scan prevalence are modelled. The prevalence is
the share of German land area covered by OpenStreetMap ground PV polygons,
0.0011<!-- results/dl/pv_dev_taskA_extra.csv -->. It is used as the share of scan chips that hold PV, which is an
approximation, and it is a lower bound because OpenStreetMap does not map every park.

| Arm | Random-land FPR | False positives per 1,000 km2 (modelled) | Precision at scan prevalence (modelled) |
|---|---|---|---|
| SC transformer | 0.052 (0.034 to 0.072) <!-- results/dl/pv_dev_taskA_extra.csv --> | 507 (329 to 702) <!-- results/dl/pv_dev_taskA_extra.csv --> | 0.020 (0.015 to 0.031) <!-- results/dl/pv_dev_taskA_extra.csv --> |
| PT transformer | 0.057 (0.032 to 0.086) <!-- results/dl/pv_dev_taskA_extra.csv --> | 558 (316 to 842) <!-- results/dl/pv_dev_taskA_extra.csv --> | 0.019 (0.012 to 0.032) <!-- results/dl/pv_dev_taskA_extra.csv --> |
| GBt gradient boosting | 0.059 (0.029 to 0.094) <!-- results/dl/pv_dev_taskA_extra.csv --> | 574 (280 to 919) <!-- results/dl/pv_dev_taskA_extra.csv --> | 0.017 (0.011 to 0.036) <!-- results/dl/pv_dev_taskA_extra.csv --> |
| Five-feature logistic regression | 0.029 (0.010 to 0.054) <!-- results/dl/pv_dev_taskA_extra.csv --> | 287 (95 to 523) <!-- results/dl/pv_dev_taskA_extra.csv --> | 0.028 (0.016 to 0.082) <!-- results/dl/pv_dev_taskA_extra.csv --> |

At the scan prevalence the modelled precision of every arm is about 0.02 to 0.03, so most flags on open land would be
false. The Task A detector alone cannot serve as a national scanner. Whether it is useful for monitoring a known list
of candidate sites, such as registry-planned sites, where the prior share of PV is higher, is untested.

**Calibration** on the primary population (detected): SC Brier score 0.027<!-- results/dl/pv_dev_taskA_extra.csv -->
(0.018 to 0.037<!-- results/dl/pv_dev_taskA_extra.csv -->) and expected calibration error over 10 bins
0.022<!-- results/dl/pv_dev_taskA_extra.csv --> (0.015 to 0.034<!-- results/dl/pv_dev_taskA_extra.csv -->); GBt
0.050<!-- results/dl/pv_dev_taskA_extra.csv --> and 0.036<!-- results/dl/pv_dev_taskA_extra.csv -->; the logistic
regression 0.084<!-- results/dl/pv_dev_taskA_extra.csv --> and 0.046<!-- results/dl/pv_dev_taskA_extra.csv -->.

**Excluded groups (descriptive, no truth for these sites).** Share scored above the SC primary threshold:
registry-PV sites without PV in the ai_v3 label 0.805<!-- results/dl/pv_dev_taskA_extra.csv --> (88
sites<!-- results/dl/pv_dev_taskA_extra.csv -->); registry-planned sites 0.275<!-- results/dl/pv_dev_taskA_extra.csv -->
(72 sites<!-- results/dl/pv_dev_taskA_extra.csv -->, 0.184 to 0.370<!-- results/dl/pv_dev_taskA_extra.csv -->); pool
battery sites without PV evidence 0.432<!-- results/dl/pv_dev_taskA_extra.csv --> (76
sites<!-- results/dl/pv_dev_taskA_extra.csv -->); pool PV sites not matched to an OpenStreetMap polygon
0.800<!-- results/dl/pv_dev_taskA_extra.csv --> (13 sites<!-- results/dl/pv_dev_taskA_extra.csv -->). These shares
say how the detector scores the sites, not whether PV is there.

### 6.5 Task B, step 1: the detected first PV month against image labels

SC, threshold 0.5, first visible structures, 29 queue items in 25 blocks<!-- results/dl/pv_taskB_image.csv -->:

| Statistic | Value | 95 % block interval |
|---|---|---|
| Median absolute error, months | 0 <!-- results/dl/pv_taskB_image.csv --> | 0 to 1 <!-- results/dl/pv_taskB_image.csv --> |
| Share within 2 months | 0.793 <!-- results/dl/pv_taskB_image.csv --> | 0.667 to 0.926 <!-- results/dl/pv_taskB_image.csv --> |
| Mean absolute error, capped at 12 months | 2.0 <!-- results/dl/pv_taskB_image.csv --> | 0.85 to 3.28 <!-- results/dl/pv_taskB_image.csv --> |
| Not detected | 0 <!-- results/dl/pv_taskB_image.csv --> | |

The exploratory H2 reading is "supported"<!-- results/dl/pv_taskB_image.csv -->, and the timing gate that allows the
lead to be read was met<!-- results/dl/pv_taskB_lead.csv -->. The summary hides a heavy early tail. Of the 29 items,
23 fall within 2 months<!-- results/dl/pv_dev_taskB_timing_tails.csv -->, 1 falls 3 to 11 months
early<!-- results/dl/pv_dev_taskB_timing_tails.csv -->, 2 fall 3 or more months
late<!-- results/dl/pv_dev_taskB_timing_tails.csv --> and 3 fall more than 24 months
early<!-- results/dl/pv_dev_taskB_timing_tails.csv -->. Against the completion bracket the median absolute error is
2.0 months<!-- results/dl/pv_taskB_image.csv --> and the share within 2 months 0.621<!-- results/dl/pv_taskB_image.csv -->.

The reference is itself a model. On fold 0, where the author labelled the same panels, ai_v3's first-structure months
for PV differ from the author's by a median of 9 months, with 0.2 within one month and no overlapping bracket, on 5
sites<!-- results/labels/model_author_agreement.csv -->. Agreement on PV presence has kappa
0.178<!-- results/labels/model_author_agreement.csv --> (0.054 to 0.331<!-- results/labels/model_author_agreement.csv -->).
Step 1 therefore checks D against another Sentinel-based model, not against people or the ground.

### 6.6 Task B, step 2: lead over the registry

Primary cohort, SC, threshold 0.5. L_R covers 143 sites in 80 blocks<!-- results/dl/pv_taskB_lead.csv -->: 101 from
PV1, 20 from the pool and 22 from the queue<!-- results/dl/pv_taskB_lead.csv -->. L_C covers 158 sites in 83
blocks<!-- results/dl/pv_taskB_lead.csv -->. D is detected and the registry dates are observed. As pre-registered,
L_R leaves out 158 sites<!-- results/dl/pv_taskB_lead.csv --> commissioned before the registry began, and the L_C
cohort leaves out 141 sites<!-- results/dl/pv_taskB_lead.csv --> whose PV was already visible at the start of the
series. The pre-registry sites stay in the L_C cohort, and the early-visible sites enter a sensitivity cell.

**L_R (pre-registered reading).** Under the pre-registered rule, registration follows the first PV month detected in
Sentinel imagery: the reading is supported (Holm-adjusted p 0.004<!-- results/dl/pv_primary_readings.csv -->). The
median lead is at least 3.6 months<!-- results/dl/pv_lead_diagnostics.csv --> (lower 98.75 % bound
1.5<!-- results/dl/pv_lead_diagnostics.csv -->) and is not identified above 97
months<!-- results/dl/pv_lead_diagnostics.csv -->. The 3.6 months are the median among leads up to 97 months, with a
95 % block interval of 1.8 to 4.9<!-- results/dl/pv_lead_diagnostics.csv -->; the unconditional median is at least
that large. The frozen file `results/dl/pv_taskB_lead.csv` keeps the pre-registered estimator's own median unchanged.
It is not reported, because 0.42<!-- results/dl/pv_lead_diagnostics.csv --> of the fitted mass lies above 97 months,
where the data carry no information, and the plan requires such tails to be reported as
bounds<!-- docs/analysis_plan.md Section 13, DV-PV1d -->.

The tail is not identified because 141 of the 143 rows are truncated by the registry snapshot, and truncated rows
carry no information about leads beyond their bound<!-- docs/research/pv_lead_diagnostics.md -->. Two untruncated
queue rows decide that mass. One of them carries a weight of 0.42<!-- results/dl/pv_lead_diagnostics.csv --> and
cuts the effective sample to 5.5<!-- results/dl/pv_lead_diagnostics.csv -->. The review traced that row to a gap in
reference matching: the registry gives the battery site co-located PV, but no ground PV unit lies within 300 m, so
it is not an unregistered park<!-- docs/reviews/pv-results.md, B2 -->. Without that row the median is 3.6
months<!-- results/dl/pv_lead_diagnostics.csv --> (1.7 to 4.9<!-- results/dl/pv_lead_diagnostics.csv -->); without
both untruncated rows 3.2 months<!-- results/dl/pv_lead_diagnostics.csv --> (1.5 to
4.5<!-- results/dl/pv_lead_diagnostics.csv -->). Both are exploratory.

**L_C (pre-registered reading).** Commissioning follows the detected month by a median of 2.8
months<!-- results/dl/pv_taskB_lead.csv --> (95 % block interval 1.2 to 3.7<!-- results/dl/pv_taskB_lead.csv -->;
supported, Holm-adjusted p 0.004<!-- results/dl/pv_primary_readings.csv -->). First structures precede
commissioning, so a positive L_C is expected for built parks. The share of sites commissioned in or before the
detected month is 0.40<!-- results/dl/pv_taskB_lead.csv --> (0.33 to 0.49<!-- results/dl/pv_taskB_lead.csv -->). The
median is sensitive to one site: without the row that has no matched ground PV reference it is 1.5
months<!-- results/dl/pv_lead_diagnostics.csv --> (1.2 to 3.5<!-- results/dl/pv_lead_diagnostics.csv -->), and
without all 22 untruncated rows also 1.5 months<!-- results/dl/pv_lead_diagnostics.csv --> (0.8 to
3.1<!-- results/dl/pv_lead_diagnostics.csv -->). Both are post-review sensitivities.

Operators must register a unit within one month after commissioning<!-- docs/research/mastr.md, Known data-quality issues -->,
and first structures precede commissioning. Positive leads are therefore expected for built parks.
Neither shows that the detector sees planned projects before they are registered.

Three caveats apply to both leads.

* D is checked only against ai_v3 on 29 queue items. No timing accuracy is claimed for the 121 PV1 and pool sites
  of the L_R cohort<!-- results/dl/pv_taskB_lead.csv -->.
* Site context before construction separates PV sites from confusers and can pull D earlier, which biases both
  leads upward<!-- docs/reviews/pv-leakage-audit.md, I2 -->. The three items in Section 6.5 that fall more than 24
  months early show that this happens.
* Parks commissioned before the series began can be decoded in its first year. Among the 11 sites first detected in
  2018, the L_C median is -21.1 months<!-- results/dl/pv_taskB_lead.csv -->, a detection lag at the start of the
  series and not a property of the registry.

### 6.7 False detections and planned sites (post hoc check)

From the frozen detections, 8 of 459<!-- results/dl/pv_dev_taskB_false_detections.csv --> Task A negatives have a
decoded PV month (0.017, 95 % block interval 0.007 to 0.030<!-- results/dl/pv_dev_taskB_false_detections.csv -->).
Battery sites account for 4 of them, out of 58<!-- results/dl/pv_dev_taskB_false_detections.csv -->.

Among registry-planned PV sites, 14 of 72<!-- results/dl/pv_dev_taskB_false_detections.csv --> have a decoded PV
month (0.194, 0.100 to 0.289<!-- results/dl/pv_dev_taskB_false_detections.csv -->). Of the 14, 3 are already PV at
the start of the series<!-- results/dl/pv_dev_taskB_false_detections.csv --> and so are not the planned project, 2
are first decoded before 2025<!-- results/dl/pv_dev_taskB_false_detections.csv --> and 9 in 2025 to
2026<!-- results/dl/pv_dev_taskB_false_detections.csv -->. The ai_v3 label says PV is absent at
2<!-- results/dl/pv_dev_taskB_false_detections.csv --> of them; the other 12 have no image
label<!-- results/dl/pv_dev_taskB_false_detections.csv -->. None is confirmed by any label. These detections are not
reported as early detection of planned parks.

### 6.8 Figures

All in `figures/pv/`, built from the files named in `figures/manifest.csv`, aggregates only. Captions follow
`figures/pv/README.md`:

* `pv_fig1_taskA_recall_by_capacity`: Task A recall at the primary threshold by capacity class.
* `pv_fig2_taskA_summary_by_population`: Task A ROC AUC and average precision lift per arm and population.
* `pv_fig3_taskB_timing_error`: Task B step 1 timing errors against the image labels.
* `pv_fig4_lead_over_registry`: lead over the registry, with L_R shown as a lower bound.
* `pv_fig5_false_detections`: share of negatives and of registry-planned sites with a decoded PV month.

## 7. Limitations

* **Development evidence, with one exception.** Every model result in this draft except those of Section 5.2c comes
  from folds 1 to 4. The fold-0 test covers only the D8r site classification, with registry identity as truth and 65
  sites in its primary population<!-- results/dl/d8r_fold0_summary.csv -->, too few to separate the arms with all
  labels. No PV-track number has been tested on fold 0, and none has been tested against image labels from people.
* **Provenance of the fold-0 run.** The evaluation protocol is still a draft. Its hash was pinned for the run on
  2026-12-12 because no frozen protocol record exists, and the run used a working tree with uncommitted changes; the
  hash of each code module is recorded instead<!-- results/dl/d8r_fold0_meta.json -->. This run is the Section 16
  D8r test, not a DL1 to DL5 confirmatory test of the draft protocol.
* **Seeds.** D6, D6b and D8 use three seeds, D5 and the shortcut probe one. D8r and the PV arms SC and GBt use five,
  PT three.
* **Small data.** 328 development sites<!-- results/dl/d5_cv_summary.csv --> with about 28 battery sites per
  fold<!-- results/timeline/split_v1_summary.csv -->, for a model of 135,147 parameters<!-- results/dl/d5_meta.json -->.
  The pretraining result describes this scale and may not hold with more labelled or unlabelled data.
* **Targets.** Site class targets are registry identity. The development population includes co-located and planned
  sites, where the registry class may not match what the chip shows. Monthly state targets would come from a model
  labeller, not from people; its errors would cap any state head trained on them.
* **Comparator.** In D5 and D8 the gradient-boosted model is untuned and built on the same image cache. D8r uses the
  tuned physics-feature comparator at site level, which is a different target from the monthly detector of the main
  project. The PV track's GBt uses the same-cache features, because physics features do not exist for pool and PV1
  sites.
* **PV timing rests on 29 model-labelled items.** The ai_v3 first-structure months differ from the author's by a
  median of 9 months on 5 fold-0 sites<!-- results/labels/model_author_agreement.csv -->. PV1 and pool sites, 121 of
  the 143 L_R cohort sites<!-- results/dl/pv_taskB_lead.csv -->, have no timing check.
* **Site context.** PV parks and the confuser negatives differ in land cover before construction. This makes Task A
  easier than a national scan, where the hard cases are farmland, greenhouses and fresh earthworks next to parks,
  and it can move D earlier.
* **Easy Task A population.** It is dominated by OpenStreetMap-mapped parks centred in the chip. In the queue and
  pool rows simple baselines nearly match the transformer; the margin remains among parks of 1 to 5 MW, almost all
  from PV1. Under the pure-visibility truth SC recall is 0.525<!-- results/dl/pv_dev_label_selection.csv -->.
* **No national scan.** At the scan prevalence the modelled precision of every arm is about 0.02 to
  0.03<!-- results/dl/pv_dev_taskA_extra.csv -->, so most flags on open land would be false. The prevalence used is
  a lower bound, and the random-land false-positive rate rests on 204 sites<!-- results/dl/pv_dev_taskA_extra.csv -->.
  The detector cannot find parks across the country on its own. Whether it can monitor a known list of candidate
  sites is untested.
* **Lead estimates.** The L_R distribution above 97 months is not identified, so the median is reported as a lower
  bound. Positive leads are expected for built parks; planned units can be registered before commissioning, so L_R
  can be negative for them. The registry reference for PV at battery sites was fixed after the development leads
  were seen: the nearest registry ground-mounted PV unit within 300 m, otherwise the site is excluded and
  counted<!-- docs/analysis_plan.md Section 13, DV-PV1f -->. Under that rule the one unmatched site leaves the cohort,
  which moves the L_C median on the development folds from 2.8<!-- results/dl/pv_taskB_lead.csv --> to 1.5
  months<!-- results/dl/pv_lead_diagnostics.csv -->. The development lead outputs stay as written.
* **Sentinel-1 VH.** The Earth Engine copy of Sentinel-1 VH used for the pool differs from the cached copy of the
  queue sites at the one site where both exist. The pool arm clips inputs at 6 standard deviations for that reason.
  The size of the discrepancy has not been written to a results file and is not quoted here. An ablation without Sentinel-1 in the reconstruction loss was not run<!-- results/dl/d6b_meta.json -->.
* **No temporal hold-out.** Site classification and PV Task A use all months to 2026-10, because the target is a
  property of the whole series or of its last month. The guard is spatial only, which is weaker than the main
  project's<!-- docs/assumptions.md Part 17b, DLA2 -->.
* **Single fixed configuration.** D5 to D8 used one architecture and training configuration. No selection grid
  exists yet<!-- docs/assumptions.md Part 17b, DLA3 -->.
* **Choices made after results were seen.** The 1 to 5 MW headline stratum, the two simple baselines, the
  false-detection check and the lead diagnosis were added after pooled PV results were seen, and an interim look at
  Task A preceded the stop. Several pre-registered Task A items were computed only after all PV results had been seen,
  and L_R is reported as a bound by a later entry (DV-PV1d). Each is logged in Section 13 of the analysis
  plan<!-- docs/analysis_plan.md Section 13 -->. The D8 plan was written with the D5, D6 and D6b results known.
* **Pool proximity.** One pool site lies 2.17 km from a fold-0 site<!-- results/dl/d8_review_pool_distance.csv -->, just outside the
  2 km exclusion. It matters only for pretrained arms on fold 0 and needs a footprint check before any such scoring.

## 8. What would change the conclusions

* **Fold 0 for the PV track.** A single scoring of the frozen PV configuration (plan Section 17.5) on fold 0, only on
  the author's go, is the only test of the PV development readings. It waits for the Earth Engine reset on
  2027-01-01 and the author's fold-0 labels<!-- docs/analysis_plan.md Section 13, row of 2026-12-12 on the author go for D8r -->.
* **A new held-out set for site classification.** Fold 0 is now spent for D8r. With all labels it could not tell the
  transformer from GBp. Only a further held-out set, fixed before any model sees it and larger than 65 sites, could
  show whether the transformer matches GBp there. The "GB better" reading at 25 % would change if such a set showed
  the transformer at or above GBp with few labels.
* **Author timing labels on PV1 sites.** The plan provides for pass-1 timing labels by the author on a seeded
  sample of 30 PV1 parks<!-- docs/analysis_plan.md Section 17.4 -->. If D falls far from the author's dates there,
  the leads lose their basis. No external lead claim should precede this check.
* **Context-matched negatives.** Farmland within 1 to 5 km of existing parks, drawn from development blocks and
  fetched after the Earth Engine quota resets on 2027-01-01<!-- docs/analysis_plan.md Section 13, DV-PV1 -->. If
  transformer recall at FPR 0.05 against these negatives drops to the level of the simple baselines, Task A shows
  nothing beyond the land-cover contrast.
* **Planned sites with a decoded PV month.** An author check of these sites against Sentinel-2 and, where licensed,
  orthophotos would show whether any planned park is seen under construction. Until then none is.
* **Registry reference for co-located PV.** The matching rule for PV at battery sites (DV-PV1f) applies to the PV
  fold-0 lead step<!-- docs/analysis_plan.md Section 13, DV-PV1f -->. A fold-0 site without a ground-mounted PV unit
  within 300 m leaves the lead cohorts and is counted. On the development folds the same rule separates the
  pre-registered L_C median of 2.8 months<!-- results/dl/pv_taskB_lead.csv --> from the 1.5
  months<!-- results/dl/pv_lead_diagnostics.csv --> of the sensitivity, so the fold-0 L_C median can depend on how many
  such sites fold 0 holds.
* **More pool data.** The pretraining pool was 300 sites<!-- results/dl/d7b_pool_summary.csv -->, bounded by disk
  and free compute. A much larger pool is the main untested condition for pretraining. The 25 % cell is the only one
  where the development data leave room for a meaningful gain.
* **More dated labels.** Six more dated starts and seven more dated completions<!-- results/dl/d9_meta.json --> would
  meet the pooled gate for the state head. Battery would still rest on very few events. Human labels on the
  development folds would also remove the model-labeller caveat.

## Sources

Results tables: `results/dl/d5_*`, `d6_*`, `d6b_*`, `d7b_*`, `d8_*`, `d8r_*` (including `d8r_fold0_*`), `fold0_runs.csv`, `d9_*`, `shortcut_probe.csv`,
`registry_pipeline_by_size.csv`, `pv_meta.json`, `pv_source_probe.csv`, `pv_dev_taskA_summary.csv`,
`pv_dev_taskA_by_group.csv`, `pv_dev_taskA_contrasts.csv`, `pv_dev_label_selection.csv`, `pv_taskB_image.csv`,
`pv_dev_taskB_timing_tails.csv`, `pv_taskB_lead.csv`, `pv_primary_readings.csv`, `pv_lead_diagnostics.csv`,
`pv_dev_taskB_false_detections.csv`; `results/timeline/split_v1_summary.csv`;
`results/labels/model_author_agreement.csv`. Plans and registers: `docs/dl_plan.md`, `docs/dl_eval_protocol.md`,
`docs/analysis_plan.md` Sections 13 to 17, `docs/assumptions.md` Parts 17 and 17b. Reviews: `docs/reviews/dl-d5.md`,
`docs/reviews/dl-d8.md`, `docs/reviews/pv-leakage-audit.md`, `docs/reviews/pv-dv1.md`, `docs/reviews/pv-results.md`, `docs/reviews/pv-final.md`, `docs/reviews/dl-writeup.md`,
`docs/reviews/d8r-fold0-code.md`, `docs/reviews/d8r-fold0-results.md`, `docs/reviews/dl-pv-closure.md`.
Notes: `docs/research/pv_lead_diagnostics.md`. Registry: `docs/data_card_registry.md`. Figures: `figures/pv/`.
