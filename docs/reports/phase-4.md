# Phase 4 report: detection and timelines (MVP cut)

Written 2026-12-10, in the CLAUDE.md phase report format. Every number names its results file. Detected and
modelled quantities are labelled as such; the evaluation truth on fold 0 is the author's labels (observed).
The red-team review of 2026-12-10 (`docs/reviews/phase-4.md`) gave a conditional sign-off; its findings are
cited below where they concern a number, and the majors are listed in section 4.

## 1. What was done

The model labeller ai_v3 (glm-5.3-flash-nvfp4, recorded in plan Section 13 before its first label) labelled
all 410 queue items blind, pass 1 (Sentinel only) and pass 2 (orthophoto), through the validating writer with
0 refused entries after one correction run. The registered model-author agreement was measured on fold 0, and
the development-only sensitivities were rebuilt on the new labels. The whole Phase 4 code path was rehearsed
three times on development folds (fold 0 untouched) until it completed, with every fix pre-registered in
Section 13 or logged as a pure repair. The single registered run then scored fold 0 exactly once against the
author's labels, with all in-run sensitivities, the freeze written before scoring, and the append-only run log
holding exactly one `real` sequence (`results/timeline/fold0_runs.csv`).

## 2. Key results

Detection (detected quantities; truth: the author's pass-2 labels on fold 0):

* **Battery detection is not estimable in both tracks.** The Platt calibration by spatial block cannot be
  fitted on the ai_v3 development labels (one class in an inner calibration split); recorded with the raw
  reason per track (`results/models/phase4_detector_not_estimable.csv`). The pre-registered consequence: the
  battery H1 cells follow the not-estimable branches of the decision table.
* **PV, Track A (Sentinel only):** largest-class recall **0.45 [0.25, 0.83]**, precision **1.00**, precision
  floor pass (`results/models/phase4_metrics_strata.csv`, `phase4_precision_floor.csv`). Recall by size class:
  0.00 in 1 to 5 MW, 0.50 in 5 to 20 and 20 to 100 MWp, 0.33 at 100 MWp and above
  (`phase4_metrics_strata.csv`).
* **PV, Track B (with orthophotos):** largest-class recall **0.64 [0.33, 1.00]**, precision **1.00**, floor
  pass (same files). Recall 0.88 in 1 to 5 MW (`phase4_metrics_strata.csv`).
* **Neither track meets the H1 rule for PV** (recall estimates below 0.8); the decision table reads "neither
  track meets the H1 rule" for both technologies (`results/models/phase4_decision_table.csv`).
* **Track B detects significantly more PV than Track A:** paired recall difference B minus A **+0.32
  [+0.17, +0.48]** on 73 common open-DOP targets, pass-2 truth (`results/models/phase4_paired_track_difference.csv`).
* **No false positives on any hard-negative confuser class** (car parks, greenhouses, industrial yards,
  quarries, warehouse roofs; 0 of 60 items flagged, Track A and B; `results/models/phase4_hard_negatives.csv`).
* **Minimum detectable size (detected):** Track B reaches recall 0.8 at about **29,900 m2** (DOP outline
  basis, inside the observed size range); Track A's estimate lies far outside the observed range and is not
  claimed (`results/models/phase4_recall_curve_summary.csv`, mds_in_observed_range column).
* **Headline recall is highly sensitive to the training-label source:** the registered ai_v2 sensitivity
  refit moves fold-0 PV recall from 0.33 to 0.72 (`results/models/phase4_sensitivity_h1.csv`, sensitivity
  `train_ai_v2`; review finding N5). The registered choice of ai_v3 as the training labeller was fixed in
  advance and is not revisited.

Timelines (detected quantities; every H2 cell carries the "limited by label noise" flag, see section 3; all four
timeline components were fitted **spatial only**, plan 4.3 branch 3, because the ai_v3 development labels do
not meet the 40 dated battery starts of the temporal training base — `results/models/phase4_timeline_config.csv`,
guard column):

* **Battery start (S):** Track A median absolute error **8 months** (n = 11), Track B **98 months**
  (`results/models/phase4_timeline_errors_summary.csv`, set fold0_open_dop). The paired capped-error
  difference B minus A is **+4.8 [+2.2, +8.0]**: Track A is the better timing track for batteries
  (`results/models/phase4_timeline_paired.csv`, comparison track_B_minus_A_hmm).
* **PV start (S):** Track A median absolute error **7 months** (n = 33), Track B 22 months; paired difference
  +1.24 [-0.17, +2.89], not significant (same files). Completion (E) differences are not significant for
  either technology.
* **Timing decision of the KICKOFF 6.0 table:** Track A for battery; "no difference shown: Track A (no DOP
  needed)" for PV (`results/models/phase4_decision_table.csv`).

Labels (observed):

* **Model-author agreement on fold 0:** class kappa **0.079 [-0.008, 0.162]**, share identical 0.220
  (`results/labels/model_author_agreement.csv`; also written by the run as
  `results/models/phase4_label_agreement_model_author.csv`). The ai_v3 labeller is weak against the author's
  answers; per the pre-registration this does not revisit its role as the training labeller, and it lowers
  what the development-trained components can learn.
* **Author self-consistency** (23 blind pairs) sits below the 0.7 start-agreement threshold, so both
  technologies carry the registered "limited by label noise" flag on every H2 cell
  (`results/labels/relabel_agreement.csv`, `results/models/phase4_timeline_errors_summary.csv`).
* **DOP coverage, fold 0 PV, open-DOP set:** 73 targets, 61 with a DOP flight, 50 with a known flight date
  (`results/models/phase4_dop_coverage.csv`).

Run integrity:

* The stop rule did not fire; two perfect scores on small sets are reported as small-sample (PV recall 1.0
  on n = 7, Track B with DOP flight; battery start error 0 on n = 1, Track A)
  (`results/models/phase4_meta.json`, `stop_rule_small_n`).
* The split file used by the run is byte-identical to the one the split summary documents (file SHA-256
  faaec0ba..., `results/timeline/split_v1_summary.csv`); the run's fold audit prints a different quantity, a
  content hash of three columns in run order, which is not comparable to the summary's hashes (review
  finding N6; `results/models/phase4_fold_audit.csv`).

## 3. Decisions made and assumptions added

* ai_v3 = glm-5.3-flash-nvfp4 recorded before the first label; the visionless GLM 5.3 attempt kept invalid
  (plan Section 13, 2026-12-09; `docs/STATUS.md` R.14, R.27).
* Detector components that cannot be fitted on one-class development splits are recorded as not estimable and
  the run continues (plan Section 13, 2026-12-09; extends entry (f) of the ai_v3 entry to the primary choice
  and the calibration split). Applied to battery in both tracks.
* Paired timeline comparisons run on the common targets and count the one-sided ones (plan Section 13,
  2026-12-10), after the rehearsal had raised the pair guard on a legitimate series-bounds drop.
* The agreement table recomputed on the store with the ai_v3 rows (gate requirement; author metrics
  unchanged).
* All entries hashed in `results/timeline/analysis_plan_deviation_hashes.csv`.

## 4. Open problems (the review's majors first)

1. **N1: H3 (lead time) is not estimated yet.** The run covers plan step 5; step 6 (registry join and lead
   time) is the next one-shot fold-0 evaluation and needs the author's go. The registry join requires the
   frozen model file (present: `results/timeline/model_freeze.json`) and the timeline decodes.
2. **N2: the H2 primary cells carry no block-bootstrap intervals in the outputs**, so the pre-registered H2
   decision rule is not auditable from the tables alone. The intervals exist internally (the paired
   comparisons bootstrap them) but are not written per cell; a follow-up table or a documented decision is
   needed.
3. **N3: the timeline comparison lacks the pass-1-truth variant** (the registered robustness check against
   the shared DOP); it is wired for H1 but not for the timeline pairing.
4. **N4: the spatial-only guard of the battery timelines** is documented in
   `results/models/phase4_timeline_config.csv` but not repeated on the affected H2 cells.
5. **N5: training-label sensitivity (recall 0.33 to 0.72)** must be stated plainly in the write-up; the
   headline numbers rest on a weak labeller, by the author's own pre-registered design (fold-0 truth stays
   human).
6. **N6: split audit hash** is a third, undocumented hash definition; resolved above (file identity holds),
   documentation fix pending.
7. Minor findings N7 to N11 (decision-table battery wording, runtime rows quantity label, the 23-pair relabel
   table below the registered 30-pair minimum flag) and notes N12 to N15 are in `docs/reviews/phase-4.md`.

**Needs the author:** approval of this report; the go for plan step 6 (H3); the choice whether the H2
intervals (N2) and the pass-1 timeline variant (N3) are completed before or after step 6; the standing
decisions of `docs/morning_inputs.md` (screen rule, Saarland and Hamburg DOP, S2 pilot chips).

## 5. Plan for the next phase

* **Phase 4 completion (step 6, one-shot):** build and test the H3 driver (registry join after the freeze,
  lead intervals, the bivariate NPMLE of (L_R, L_C) with the registered truncation rules), pre-register any
  handling it needs, then run it once. Effort: about one working session; no imagery quota.
* **Phase 5 (after the author approves the report):** stage 1 of the national SCL pre-screen (18.59 GB
  projected, inside the byte cap) once the screen rule is decided; the scenario machinery needs the SC9
  tables (block identifiers, the areas table) from the timeline producer, which step 6 can write alongside
  H3.
* **Phase 7 preparation (parallel, no fold-0 use):** the paper skeleton and the one-page summary exist; the
  registered figures wait for the approved results. Price-derived figures stay unpublished until the SMARD
  licence review closes; the HEDWIG determination of 2026-11-27 is on the author's desk
  (`docs/research/market_data_smard_recheck_2026-12.md`).
