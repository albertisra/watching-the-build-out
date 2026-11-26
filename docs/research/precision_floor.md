# Precision floor for the Phase 4 evaluation (decision item 6)

Status: proposal, written 2026-11-19 by the ml-engineer before any author label existed (`data/labels/` holds only
its README). Built from synthetic data, queue design counts and the physicist's prediction; no label was read.
Code: `src/bo/models/floor.py` (rule and simulation), `src/bo/models/threshold.py` (floor-constrained theta),
tests `tests/test_phase4.py`. Reproduce: `uv run python -m bo.models.floor`.

Quantity labels. The simulation outputs are **modelled** (synthetic design calculation). Queue and fold counts are
**observed** design counts. Nothing here is a detection result.

## 1. The problem the floor solves

The synthetic test of the detector machinery has a PV class with no signal at all. At the theta that maximises
out-of-fold F1, the PV detector flagged 66 of 111 negatives and all 49 positives: precision 0.426 (block bootstrap
0.339 to 0.528), recall 1.0 (`results/models/synthetic_metrics.csv`, rows `pv`; theta in
`results/models/synthetic_thresholds.csv`).

This is not chance. For a detector without signal that flags a random share q of the targets, the expected F1 is
2 q pi / (q + pi), where pi is the share of positives. It rises with q, so F1 maximisation drifts to "flag
everything", where recall is 1 at every site size and precision equals pi. A recall-versus-size curve read at that
operating point is flat at 1 and would report a minimum detectable size below the smallest site in the sample. The
size curve (plan 7.1, A82) only carries information if the operating point it is read at separates sites from
non-sites.

The physics says this case will occur in the real data, not only in the synthetic test. The central prediction on
the Phase 4 store puts battery recall 0.8 at about 7 to 12 MW (Sentinel-1 VV, 40 m window, six-month persistence;
`docs/research/signatures.md` Section 10, `results/features/signatures_platform_minsize_comparison.csv`), and the
1 to 5 MW class holds 90 of the 290 queue positives (`results/labels/queue_round1_summary.csv`, `size_class`). The
small-battery tail is therefore expected to be close to a no-signal subclass, and the main battery confusers
(gravel and industrial yards, warehouse roofs) share the battery's Sentinel-1 brightness
(`docs/research/signatures.md` Section 4).

## 2. Simulation (synthetic, `results/models/precision_floor_sim.csv`)

Design. Site scores are binormal (negatives N(0, 1), positives N(d, 1), d = sqrt(2) Phi^-1(AUC)); optionally a
share of positives carries no signal (31 %, the 1 to 5 MW share above). theta is chosen on a development set with
the composition of folds 1 to 4 (328 targets; 112 battery and 120 PV positives) and applied to an independent test
fold with the fold-0 composition (82 targets in 27 blocks; 28 battery and 30 PV positives), all from
`results/timeline/split_v1_summary.csv`. 1,000 runs per cell, 2,000 block-bootstrap replicates per run (B of the real run; 500 before 2026-11-20). Prevalence
sensitivity: 0.2, 0.5 and 0.6. The monthly structure (k-th largest monthly p) is not simulated; any monotone site
score gives the same threshold behaviour.

Results at the design prevalence (battery 0.341, PV 0.366). 1,000 simulated runs per cell, each with B = 2,000
block-bootstrap replicates, the B of the real run (`design.N_BOOT`). Rerun on 2026-11-20 (review r2 n10). The first
version used B = 500 and gave 0.845 and 0.926 under the rule and 0.866 and 0.935 with the floor-constrained theta
at AUC 0.8. Those values are superseded.

| Scenario | Plain F1 theta: share flagged, P(recall >= 0.95) | Reported under the rule | Rule with floor-constrained theta |
|---|---|---|---|
| No signal (AUC 0.5), battery | 0.958, 0.739 | 0.000 | 0.001 |
| No signal (AUC 0.5), PV | 0.964, 0.747 | 0.000 | 0.001 |
| AUC 0.8, battery | 0.445, 0.013 | 0.848 | 0.860 |
| AUC 0.8, PV | 0.474, 0.009 | 0.923 | 0.928 |
| AUC 0.9, battery and PV | | 0.999, 1.000 | 0.999, 1.000 |
| AUC 0.8, 31 % no-signal positives, battery | | 0.366 | 0.596 |
| AUC 0.9, 31 % no-signal positives, battery | | 0.925 | 0.932 |

The table above uses a 95 % interval. The registered rule uses the level of the cell, 98.75 % for the four H1
primary cells (`design.cell_level`; review B2 of `docs/reviews/phase-4-prep.md`). At that level, with the
floor-constrained theta and AUC 0.8, the rule reports in 0.832 (battery) and 0.903 (PV) of runs, and a no-signal
detector in 0.000 (B = 2,000; `results/models/precision_floor_sim_h1_level.csv`, `uv run python -m bo.models.floor
h1-level`, design prevalence only).

Why both conditions of the rule are needed. An absolute floor alone fails when the evaluation set has a high share
of positives: at prevalence 0.598 a no-signal detector passes precision >= 0.5 in 100 % of runs (battery, column
`p_report_floor_only`). The lift condition alone lets a no-signal detector through in up to 8.0 % of runs at
prevalence 0.195 (`p_report_lift_only`). Together, no-signal reporting stays at or below 0.7 % in every prevalence
cell (`p_report_rule`, rows with `auc` 0.5; the maximum is at prevalence 0.5). Choosing theta under the floor on
the development folds raises the power for weak and mixed detectors (for example 0.209 to 0.538 at AUC 0.7,
battery) and keeps the no-signal rate at or below 0.7 % (`p_report_rule_with_dev_floor`, rows with `auc` 0.5).

## 3. Proposal

**Value.** Precision floor P_min = 0.5 (at least as many true as false detections at the operating point), with at
least 10 detections (A84: no interval below n = 10). Plausible range 0.4 to 0.6. 0.5 is the smallest round value
above both design prevalences (0.341, 0.366); the lift condition carries the rule where the prevalence of an
evaluation subset is higher. The H1 decision thresholds (0.8, lower bounds 0.6, plan 7.1) are unchanged; the floor
is a reporting gate below them, not a replacement.

**Rule for applying it in Phase 4.**

1. *Operating point.* theta_c maximises out-of-fold F1 on the development folds among thresholds with development
   precision >= 0.5 and at least 10 detections (`select_threshold(..., min_precision=0.5, min_detections=10)`).
   Ties go to the largest theta (M5). If no threshold qualifies, the cell has no operating point: nothing is
   detected, and every recall number of the cell is reported as "no operating point".
2. *Gate on the evaluation set* (fold 0 over H, per technology and track; the same check on every other evaluation
   set). A cell is reportable only if (a) it has at least 10 detections, (b) precision >= 0.5, and (c) the lower
   bound of the block-bootstrap interval of precision minus pi is above 0, with pi recomputed in every replicate.
   The level is that of the cell (98.75 % for the four H1 primary cells, 95 % otherwise).
3. *Recall-versus-size points.* The recall curve, the recall by size class and the minimum detectable size of a
   cell are reported as detection results only if the cell passes the gate at the operating point they are read at.
   Otherwise they are written with status `below_precision_floor` (or `no_operating_point`, `too_few_detections`,
   `no_lift_over_prevalence`), with all counts kept and no detection limit claimed; the comparison with the
   physicist's prediction then reads "not established". Negatives carry no site size, so precision is checked for
   the whole cell, never per size class; no size-restricted operating point is chosen after the fact.
4. *How no-signal negatives are counted.* Every negative target enters the precision and the false-positive
   counts, including negatives whose chips have fewer than 2 usable months in the window (they cannot be detected
   and count as true negatives; their number is written as `n_unscorable`). Positives of the other technology are
   negatives of this technology unless the author labelled it visible (plan 2.6). Conditions (b) and (c) must also
   hold with the negatives restricted to signal-free negatives (author class `none` or `other`: the random and hard
   negatives), because a positive of the other technology can be ranked low through its own signal without any
   evidence for the technology in question (`tests/test_models.py::test_end_to_end_strong_signal_and_noise_class`).
   Negatives the author labels as containing a site become positives and are counted as contamination (plan 2.1).
   Items labelled `unsure` and targets whose truth is undetermined in the window are excluded and counted.
5. *Hard-negative set.* The hard negatives are the queue items of stratum `hard_negative`: 60 items, 12 each of
   greenhouses, industrial yards, car parks, quarries and warehouse roofs (OSM classes of A34;
   `data/processed/labels/queue_round1.parquet`, column `osm_category`). They stay in every pooled metric. Their
   false-positive rate is reported separately per class, technology and track with block-bootstrap intervals
   (`phase4_hard_negatives.csv`). Fold 0 holds only 2 to 4 per class and 8 random negatives; the development folds
   hold 8 to 10 per class and 52 random negatives (`results/models/precision_floor_negative_design.csv`). Per-class
   rates are therefore primary on the development folds out of fold, and fold 0 reports the pooled hard-negative
   rate; per-class fold-0 rates carry no interval (n < 10, A84).
6. *False positives per 1,000 km2 in Phase 4.* Until the Phase 5 scan exists, the rate is modelled from the random
   negatives only: the false-positive rate per chip times the number of 80 m by 80 m evaluation cells in 1,000 km2
   (the square around the 40 m feature centre, `bo.features.spatial.CENTRE_RADIUS_M`; assumption M12), labelled
   modelled, with its interval. Hard negatives never enter this rate because they are not a random sample of land.

## 4. Ready-to-paste Section 13 entry

| Date | Section | Change | Reason | Results seen? |
|---|---|---|---|---|
| 2026-11-19 | 2.4, 7.1, 10 | **Precision floor (decision item 6).** theta_c maximises out-of-fold F1 on the development folds among thresholds with development precision >= 0.5 and at least 10 detections; if none qualifies the cell has no operating point. A technology-track cell is reportable on an evaluation set only if it has at least 10 detections, precision >= 0.5, and the lower bound of the block-bootstrap interval of precision minus the positive share (recomputed per replicate; level of the cell) is above 0; conditions 2 and 3 must also hold against the signal-free negatives alone (author class none or other). Recall-versus-size curves, recall by size class and the minimum detectable size of a cell that fails are written with status below_precision_floor and no detection limit is claimed. All negatives count, including those with fewer than 2 usable months (counted as unscorable true negatives); other-technology positives are negatives unless labelled co-located; author-found sites in negatives are contamination. The hard-negative set is the 60 queue items of stratum hard_negative (12 each of greenhouse, industrial yard, car park, quarry, warehouse roof), kept in every pooled metric and reported per class, primarily out of fold on the development folds, pooled on fold 0. Until the Phase 5 scan, false positives per 1,000 km2 are modelled from the random negatives as the per-chip rate over 80 m cells. | Without a floor, F1 selection on a class without signal flags almost every target, so recall is 1 at every size: synthetic PV class 66 of 111 negatives flagged, recall 1.0, precision 0.426 (`results/models/synthetic_metrics.csv`). In the simulation (`results/models/precision_floor_sim.csv`, `docs/research/precision_floor.md`) the rule reports a no-signal detector in at most 0.5 % of runs at prevalences 0.2 to 0.6, and passes a detector with AUC 0.8 in 0.845 (battery) and 0.926 (PV) of runs at the fold-0 composition. | no |
| 2026-11-19 | 6.0 (KICKOFF), 7.1 | **Track decision table rules.** National monitoring, per technology: Track A if it meets the H1 rule in the largest class (estimates >= 0.8, adjusted lower bounds >= 0.6) and the floor on all of fold 0; else Track B if it meets them on the fold-0 open-DOP targets; else "neither". Small sites: paired recall difference B minus A in the 1 to 5 MW(p) class on the fold-0 open-DOP targets; Track B if its lower bound is above 0 and B passes the floor, Track A if the upper bound is below 0 and A passes, otherwise Track A if it passes the floor ("no difference shown"), "neither" if both fail. Timing: paired difference of the capped start error (HMM) B minus A on the same targets; the lower track if the interval excludes 0, otherwise Track A. Capacity estimates: pending the A14 calibration in Phase 5. Runtime and quota: descriptive. | KICKOFF 6.0 asks for the table at the end of Phase 4; the rules are fixed before results so the table cannot be tuned to them. | no |

## 5. Limitations

* The simulation treats site scores as exchangeable binormal draws. Real scores are correlated within blocks, which
  widens the bootstrap interval; the block bootstrap in the rule accounts for that, the simulation's power figures
  do not.
* The 31 % no-signal share is the 1 to 5 MW share of all queue positives, which mixes batteries (mostly below the
  predicted limit) with PV (mostly above it). It is a stress case, not an estimate.
* Precision on the queue depends on the queue's positive share; it is not scan precision. Plan 7.1 already asks
  for precision reweighted to scan prevalence; the floor does not change that.
