# Review of the PV track results (red team, 2026-12-12)

Scope: `docs/analysis_plan.md` Section 17 (frozen) and Section 13 rows DV-PV1, DV-PV1b, DV-PV1c; outputs in
`results/dl/pv_*.csv`, `pv_meta.json`, `docs/research/pv_lead_diagnostics.md`; code `src/bo/dl/pv.py`,
`pv_dev.py`, `pv_lead_diag.py`; log `docs/overnight_log.md`. Read only. No pipeline stage was run, fold 0 was
not loaded. Reviewer recomputations used only the frozen development files
`data/processed/dl/pv_targets.parquet`, `pv_taskb_targets.parquet`, `pv_taskb_detections.parquet` and
`bo.dl.pv.lead_frame` (registry dates through the guarded reader, after the detection freeze); nothing was written
except this file. Numbers marked "(reviewer recomputation)" are not yet in any `results/` file; F5 and F6 ask for
them to be written by code.

Test suite: `make test` rerun: 1017 passed, 3 skipped, 23 deselected, 4 xfailed (180 s). Matches log line 136.

## Summary verdict

No leakage and no circular use of registry dates found. Every reading follows the frozen rules and the
deviations. Two findings block publication of the lead result in its current form (B1, B2). They do not block
the pre-registered word "supported" for L_R, which survives every variant checked. What it can carry is narrow
(see "Safe to publish"). No sign-off until B1 and B2 are fixed.

## Checks that came back clean

* **Fold-0 contact.** `assert_dev_only` on folds, targets, detections, parts and baselines; detections hold folds
  1 to 4 only (1,680 / 1,620 / 1,638 / 1,608 rows). Freeze checks: 0 cross-fold pairs within 2 km, 8 within 5 km,
  73 within 10 km (`results/dl/pv_freeze_checks.csv`).
* **Circularity.** Registry dates are read only by `read_registry_dates` (`src/bo/dl/pv.py` 1866 to 1880), on the
  allow-list of two columns, and only if the detection hash matches `taskb_freeze.json`. `pv_lead_diag` and
  `pv_dev` reach dates only through `pv.lead_frame`. Model inputs are `("x", "mask")`; the baselines have their
  own allow-list (`pv_dev.py` 70). Registry status and identity enter only as population filters and truncation
  flags, as 17.1 and 17.4 allow.
* **Temporal masking.** `prefix_pv_proba` masks months after t through the key padding mask; the month encoder
  is per month; a test checks it against a truncated forward pass (`tests/test_pv.py` 239).
* **Freeze order.** Decode 10:53, DV-PV1b 11:11, lead 11:13, Task B opened 11:13 (log 130 to 134), as DV-PV1b
  (M4) states.
* **Holm.** Raw p of both leads 2/2001 = 0.0010, Holm 0.0040 (four tests, two at p = 1). Recomputed from
  `p_above` and `holm`; `results/dl/pv_primary_readings.csv` matches.
* **Step 1 numbers** (`results/dl/pv_taskB_image.csv`, SC, tau 0.5, struct, all): recomputed from the frozen
  files: 23 of 29 within 2 months (0.793), MdAE 0, signed median 0. Reading "supported", gate met.
* **Log against files.** Log 128 (probe AUC 0.551), 129 (AUC 0.944), 134 (0.79, 0.67 to 0.93; L_C 2.79, 1.23 to
  3.74; L_R 22.07, q75 inf) and 135 (weight 0.42, effective n 5.5, 3.6 with 1.8 to 4.9) all match their files.
  One mismatch: F9.
* **Scope.** No PV result file holds a site id, coordinate or registry number. The smallest cells (L_R detection
  year 2018, n 1; >= 100 MW, n 5) carry no location.
* **Secrets.** No credential pattern in the PV code, tests, log or the diagnostics note.

## Findings

### B1 (blocker for publication) The primary L_R cell reports an unidentified number as its point estimate

Evidence: `results/dl/pv_taskB_lead.csv` row `sc,0.5,L_R,primary_cohort`: median 22.07, q75 inf, `median_hi` and
`median_hi_adj` empty. `results/dl/pv_lead_diagnostics.csv` pooled row: 0.42 of the NPMLE mass lies beyond the
largest truncation bound of 97 months, one row carries weight 0.42, effective n 5.5 of 143, 32.5 % of bootstrap
replicates have an infinite median. Plan 17.4 (`docs/analysis_plan.md` 821) says "tails the data do not identify
are reported as bounds". The primary row does the opposite. The `Npmle.identified` flag reports the tail as
identified (`tail_beyond_max_bound_flagged_identified` True), so no guard caught it.

Why "supported" still stands: for any value of the unidentified tail mass, the unconditional CDF lies at or below
the CDF conditional on L <= 97 months, so the unconditional median is at least the conditional median. The
conditional median is 3.61 months, 95 % block interval 1.84 to 4.90 (pooled row,
`median_trunc_given_le_max_bound`). It is 3.19 (1.53 to 4.55) on the 141 truncated rows only and 3.61 (1.68 to
4.90) without the right-censored row. The naive median of observed leads is 3.13. Every variant clears the bar
"median >= 1 with lower bound above 0". The sign and the bar are robust; the size 22.07 is not an estimate.

Fix: (1) Never quote 22.07, its interval or q75 as a lead. (2) Report the primary L_R cell as "median at least
3.6 months (lower bound; the distribution above 97 months is not identified)", with the conditional interval.
(3) Add the 98.75 % bound of the conditional median to `pv_lead_diagnostics.csv` so the lower bound is shown at the
Holm level as well (it is shown at 95 % only). (4) Add a test that an NPMLE tail carried by one or two
untruncated rows is flagged (effective n below a fixed share, or mass beyond the largest truncation bound above a
fixed share). (5) Record in Section 13 that the primary L_R row is reported as a bound under 17.4 line 821.

### B2 (blocker for publication) The row that carries the tail is a reference-matching gap, not an unregistered park

Evidence (reviewer recomputation via `pv.lead_frame`): the queue part of the lead population holds 3 rows with
`registry_sampled` False. All 3 are registry battery sites whose registry record has co-located PV (the 17.1
Task A positive rule). The one right-censored row has zero lead references: no registry ground-PV unit within
300 m (also visible before the freeze as `n_lead_refs_empty` 1 in `results/dl/pv_population_strata.csv`). It
enters as "detected, no registration by the snapshot" (`src/bo/dl/pv.py` 1953), untruncated, and gets weight 0.42.
The registry itself says PV belongs to that site, so "not registered by T_x" is unknown, not observed. The
second untruncated row, also a battery site with co-located PV, has an observed L_R of 74.5 months against the
only ground-PV unit within 300 m, which suggests the reference is a newer unit and not the PV first seen.
17.4 meant the untruncated branch for "visible but unregistered" sites; these two rows are matching gaps.

Fix: in a dated exploratory entry, rerun the cell with rows whose registry record has co-located PV but no
ground-PV reference dropped or treated as missing, and report it beside the pre-registered cell (expected close to
`pooled_truncated_rows_only`, 3.19). Count such rows in `pv_taskB_lead.csv`. Do not change the frozen reading.
Before any fold-0 run, decide in Section 13 how co-located PV at battery sites is referenced.

### M1 (major) The timing gate rests on a labeller whose PV months disagree with the author

Evidence: the gate (17.4, `docs/analysis_plan.md` 782 to 790) is met against ai_v3 on 29 queue items. ai_v3
against the author (committed aggregate `results/labels/model_author_agreement.csv`): PV struct median absolute
difference 9 months, share within 1 month 0.2, bracket overlap 0.0 (n 5); PV presence kappa 0.178 (0.054 to 0.331);
class kappa 0.079. The 29 struct brackets are narrow (median width 2 months), so "inside the bracket" is a
demanding test, but against a reference that is itself far from the human dates. The lead cohort is 85 % PV1 and
pool rows (101 + 20 of 143, `pv_taskB_lead.csv` source strata) with no timing check (17.4 says so).

Fix: state that D is checked only for agreement with another Sentinel-based model on 29 queue items, not against
human or ground truth, and that no timing accuracy is claimed for 121 of 143 cohort sites. Make the optional
30-site PV1 author timing sample (17.4, `timing-sample`) a precondition for any external lead claim.

### M2 (major) Step 1 has a heavy early tail that the summary statistics hide; review pv-dv1 M3 (2) not done

Evidence (reviewer recomputation): of the 29 struct items, D falls 70, 43 and 37 months before the first-structure
bracket at 3 items; 4 of 29 (0.14) fall more than 2 months early. `pv_taskB_image.csv` shows only the capped
mean (cap 12) and one straddles_H row at -37. `docs/reviews/pv-dv1.md` M3 asked for "the share with D earlier
than a - 2" on these items; DV-PV1b adopted only the false-detection table. Early D by years is exactly the
context mechanism of audit I2 and inflates leads.

Fix: write the signed error distribution (counts at <= -12, -12 to -3, -2 to 2, >= 3 months) to a results file by
code, and quote "3 of 29 detected 3 or more years before first structures" next to any timing statement.

### M3 (major) The 14 of 72 registry-planned detections are not evidence of early detection

Evidence: `results/dl/pv_dev_taskB_false_detections.csv`: 14 of 72 (0.194, block 0.100 to 0.289) against 8 of 459
Task A negatives (0.017). Breakdown (reviewer recomputation, SC, tau 0.5): 3 left-censored (PV already visible at
the series start, so not the planned project; most likely an existing park in the chip); 2 first decoded in 2023;
9 in 2025 to 2026. Of the 4 queue rows, 2 are battery sites whose ai_v3 label says PV absent (contradicted; the
battery-site flag rate is 0.069 in the same file, so battery construction is a known confuser) and 2 have no
label. The 10 pool rows have no label at all.

Fix: report as "14 of 72 planned sites have a decoded PV month; none is verified; 3 date from the series start
and 2 contradict the image label". As a labelling task, the author checks the 9 decoded in 2025 to 2026 against
Sentinel-2 and, where licensed, DOP, before any statement that the detector sees planned parks being built.
Write the breakdown by decoded year and label state to the false-detection file by code.

### M4 (major) Pre-registered Task A checks missing from the exploratory tables

Evidence: `src/bo/dl/pv_dev.py` 57 evaluates five populations only. Not computed: the label-selection rule [P]
(SC recall on the 88 registry-PV conflicts against queue positives, plan 752 to 754), the registry-plus-OSM,
registry-decides and pure-visibility populations (649 to 655), the excluded-group shares (656), the FP per
1,000 km2 and prevalence-reweighted precision, Brier and ECE (716 to 724). `reg_osm_target` is built
(`pv_dev.py` 182) but never used. DV-PV1 (b) promised "the 17.3 metrics". The label-selection check is the only
Task A check independent of ai_v3, which agrees poorly with the author (M1).

Fix: add these populations and statistics to `pv_dev`, exploratory, before any Task A text is written.

### M5 (major) Undisclosed interim look at Task A

Evidence: log 124: at 01:24 on 2026-12-12 pooled recall at 5 % FPR and AUC were computed from 9 finished SC parts
against GBt and GB-cues. Not in Section 13, not in DV-PV1. It changed nothing frozen, but the 1 to 5 MW headline
stratum (DV-PV1b, chosen after the audit) and the DV-PV1 decisions were made after it.

Fix: add a dated Section 13 note recording the look, what was computed and that no rule changed.

### M6 (major) Task A must not be presented as a deep-learning win

Evidence: `results/dl/pv_dev_taskA_summary.csv`: within queue plus pool, SC recall at FPR 0.05 0.962, GBt 0.983,
five-feature logistic regression `lr5` 0.932 (AUC 0.982); within queue, `lr5` 0.971. The stop rule fired (AP >=
0.99, `pv_meta.json`). The 1 to 5 MW headline (0.965, `pv_dev_taskA_by_group.csv`) is 116 PV1 of 127 positives.

Fix: present Task A as "an easy, OSM-selected population where simple baselines nearly match the transformer";
every Task A number exploratory, with the stop flag.

### m1 (minor) Early-series detection lag

`pv_taskB_lead.csv` L_C by detection year 2018: median -21.1 months, P(L <= 0) 0.82, n 11: parks commissioned
before the series were decoded in 2018, not left-censored. Report it as a series-start limitation of D.

### m2 (minor) Queue lead stratum

Queue L_R NPMLE median 42.48 (`pv_lead_diagnostics.csv`, effective n 8.1 of 22; naive 4.43). Do not quote 42.48.

### m3 (minor) No tests for `timing_gate` and `evaluate_image_labels`

`tests/test_pv*.py` cover decoding, readings, Holm and leads but not the gate or the bracket evaluation. Add one
test each.

### m4 (minor) Baseline seed offset

`BASELINE_SEED_R = 0` (`pv_dev.py` 72) is in `PRIOR_SEED_OFFSETS`. Harmless for deterministic logistic regression;
state it or use a new offset.

## Number in the log that does not match a file (F9)

Log 114: "PV1 with data: A 307 of 400 (folds 1-4: 63, 65, 70, 80)". The folds sum to 278.
`results/dl/pv_manifest_completeness.csv` gives 72, 74, 81, 80 (sum 307). Correct the log.

## Safe to publish, and in what wording

All development folds 1 to 4, spatial guard only, fold 0 not scored.

* L_R (pre-registered, Holm-adjusted): "Under the pre-registered rule, registration follows the first PV month
  detected in Sentinel imagery: the reading is supported (Holm-adjusted p 0.004). The median lead is not
  identified above 97 months; restricted to leads up to 97 months it is 3.6 months (95 % block interval 1.8 to
  4.9, exploratory). The detected month agrees with an automated image labeller on 29 sites and is unchecked for
  the other 121 of 143 sites; site context before construction can pull the detected month earlier, which biases
  the lead upward." Cite `pv_primary_readings.csv`, `pv_lead_diagnostics.csv`.
* L_C: "Commissioning follows the detected month by a median of 2.8 months (95 % 1.2 to 3.7); first structures
  precede commissioning by construction, so this is expected." Cite `pv_taskB_lead.csv`.
* Step 1: "On 29 queue sites the detected month falls within 2 months of the automated labeller's first-structure
  bracket for 23; 3 are 3 or more years early."
* Not publishable: 22.07 months, the queue 42.48 months, any statement that planned parks are detected early,
  any Task A "works" claim, any timing accuracy for PV1 or pool sites.

## Verdict

No sign-off. Blocking: B1, B2 (publication of the lead result). Majors M1 to M6 must be resolved or stated
before the write-up. No leakage, no circularity and no fold-0 contact found.
