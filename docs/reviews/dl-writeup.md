# Review of the deep learning write-up draft (red team, 2026-12-12)

Scope: `docs/paper/dl_writeup_draft.md` (709 lines) against `KICKOFF.md` Sections 3, 7 and 8, `docs/analysis_plan.md`
Sections 13 to 17, the safe-to-publish wording of `docs/reviews/pv-results.md` (lines 178 to 193), `results/dl/*`,
`results/labels/model_author_agreement.csv`, `figures/pv/`. Read only; nothing else was written.

## Number check

Every number that carries an HTML source comment was checked against its file: an automatic pass (each number
present, after rounding, in the cited file) and a contextual pass (right row, column, arm, population, fraction and
interval level) for all results in Sections 1, 2, 3, 5.1 to 5.5 and 6.3 to 6.7. All values match their files, including
the D8 97.5 % cells (`d8_contrasts.csv` `block_boot_*_975`), D8r MCSE 0.0008 to 0.0013, the scan projection (SC
precision recomputed: 0.983 x 0.0011 / (0.983 x 0.0011 + 0.052 x 0.9989) = 0.0205), the timing tails (3 / 1 / 23 / 2 of
29) and every B2 sensitivity row of `pv_lead_diagnostics.csv`. Forbidden numbers 22.07 and 42.48 do not appear. One
mismatch (m2). Several numbers trace only to review or plan documents, not to results files (M4, m3, m6).

## Blocker

### B1 The lead result has no sign-off: review pv-results B1 and B2 are not closed

Evidence: `docs/reviews/pv-results.md` line 197: "No sign-off. Blocking: B1, B2 (publication of the lead result)". No
re-review exists in `docs/reviews/`. Open fix items: B1 (3) the 98.75 % bound of the conditional median is not in
`results/dl/pv_lead_diagnostics.csv` (only `median_trunc_given_le_max_bound_lo/hi` at 95 %); B1 (5) no Section 13 entry
records that the primary L_R cell is reported as a bound (grep of `docs/analysis_plan.md` finds none); B2 asked to count
the no-reference rows in `pv_taskB_lead.csv` (no such column). `pv_taskB_lead.csv` row `sc,0.5,L_R,primary_cohort`
still holds median 22.067 and q75 inf as its point estimate, so the cited source of the primary reading contradicts the
text. The draft wording itself follows the safe text (lines 81 to 83, 568 to 572).
Fix: complete B1 (3) and (5) and the B2 count by code, add the Section 13 entry, and get a re-review of pv-results
before Sections 1 and 6.6 are published. Until then publish the lead paragraphs only as "under review".

## Major

### M1 Summary lead bullet drops the caveats the safe wording requires, and omits that a positive L_R is expected
Lines 81 to 87. The safe L_R text (pv-results line 182 to 187) carries, in the same paragraph, the 29-site agreement with
an automated labeller, "unchecked for the other 121 of 143 sites" and the upward context bias. The summary bullet has
none of these, and line 82 gives "at least 3.6 months" without its interval. Registry operators must register within
one month after commissioning (`docs/research/mastr.md` line 84), and first structures precede commissioning, so a
positive L_R is expected for operational sites, just as the draft says for L_C (line 587). A trader reading "registration
follows the detected month" will take it as an early-warning lead.
Fix: append to the bullet "(95 % block interval 1.8 to 4.9 for the conditional median). D is checked only against an
automated labeller on 29 queue sites and is unchecked for 121 of 143; site context can pull D earlier, which biases both
leads upward. Operators register within one month after commissioning, so both leads are positive by construction for
built parks; neither shows that the detector sees planned projects before they are registered." Add the same last
sentence to Section 6.6.

### M2 Unsupported claim about the useful setting of the detector
Lines 74 to 75, 518 to 520, 655. "Its useful setting is monitoring known candidate sites, such as registry-planned ...
sites, where the prior share of PV is far higher." No result tests this. On the 72 registry-planned sites there is no
truth (line 528 to 535 says so), and the 0.275 flag share says nothing about precision there.
Fix: replace with "Whether it is useful for monitoring a known list of candidate sites, where the prior share of PV is
higher, is untested."

### M3 Summary presents the 1 to 5 MW margin without its selection and composition
Lines 66 to 68 quote 0.965 against 0.496 as the place where the transformer wins. Section 6.4 (lines 474 to 476) and
DV-PV1b state that this stratum was chosen as headline after the audit and that 116 of its 127 positives are
OpenStreetMap-mapped PV1 parks centred in the chip. The summary drops both, which reads as a cherry-picked headline
(pv-results M6).
Fix: add "This stratum was chosen after the audit, and 116 of its 127 parks are OpenStreetMap-mapped parks centred in
the chip."

### M4 Numbers that trace to a review, not to a results file
Lines 613 to 615: "3 of them date from the start of the series and 2 contradict the image label" (reviewer recomputation,
pv-results M3). M3 asked to write this breakdown to `pv_dev_taskB_false_detections.csv` by code; the file has only
`all` and `source` rows for `registry_planned`. CLAUDE.md rule 1 requires a results file.
Fix: add the breakdown by decoded year and label state to `bo.dl.pv_dev` and cite the file, or drop the two numbers.

### M5 Figure 4 and Figure 3 do not match the text
`figures/pv/pv_fig4_lead_over_registry.png`: L_C is drawn only at 2.8 (1.2 to 3.7) with no marker for the 1.5 month
sensitivity that the text calls decisive (lines 588 to 592, 657); the caption says "Timing is validated only for 29
queue items", but the text (line 560) says D is checked against another model, not validated; the L_R arrow ends at 40
months on the axis, which suggests an upper value. Figure 3 shows MdAE and share within 2 months only, which hide the 3
items more than 24 months early (pv-results M2).
Fix: Figure 4: add the L_C sensitivity row (1.5, 1.2 to 3.5, from `pv_lead_diagnostics.csv` `b2_excl_no_ground_pv_reference`),
replace "validated" by "compared with an automated labeller", and end the arrow at the axis edge with "not identified
above 97 months". Figure 3: add the signed error counts from `pv_dev_taskB_timing_tails.csv`.

### M6 The model labeller ai_v3 is never described
Lines 364 to 365, 392, 556 to 560. ai_v3 sets the Task A queue filter, the Task B reference and the D9 targets, but the
draft never says what it is. Section 13 (2026-12-09) records that ai_v3 is a general language model (GLM 5.3 Flash)
reading the labelling panels. A remote-sensing reader will otherwise assume a trained image classifier or human
interpreters. The fold-0 agreement with the author (class kappa 0.079, PV presence kappa 0.178,
`results/labels/model_author_agreement.csv`) belongs with this description.
Fix: one sentence in Section 2: "ai_v3 is a general-purpose language model that read the same Sentinel panels as the
labelling app (`docs/analysis_plan.md` Section 13, 2026-12-09); on fold 0 its class labels agree with the author's at
kappa 0.079 (95 % block interval -0.008 to 0.162)."

### M7 Deviation disclosure is incomplete
Section 6.3 and line 668 to 670 disclose DV-PV1, DV-PV1b, DV-PV1c and the interim look (Section 13 line 420) correctly.
Not disclosed or not logged: (a) the pre-registered Task A metrics computed after review M4 (`pv_dev_taskA_extra.csv`,
`pv_dev_label_selection.csv`) and the timing tails (`pv_dev_taskB_timing_tails.csv`) have no Section 13 entry although
the draft labels them "computed late after review"; (b) the L_R bound reporting (B1 (5)); (c) the D8 entry of Section 13
records that D5, D6 and D6b results were known when Section 14 was written; the draft says this for the 100 % cell (M1,
line 249) but Section 4 should state it for the whole D8 design.
Fix: add one Section 13 row covering (a) and (b); add (c) to the "Status of the protocol" bullet (line 168).

## Minor

* m1 Lines 199 to 200: "Pretraining therefore learned something about the imagery" rests on point estimates over four
  splits without interval, with the random encoder highest in one split (`d6b_probe.csv`). Write "The probe gives weak,
  unquantified evidence that pretraining encoded some class information."
* m2 Lines 351 to 352: "at or below chance in three of four folds". `results/dl/shortcut_probe.csv` row
  `all_development,tf_mask_only` has `macro_f1_fold_max` 0.3169, below one third, so all four folds are below chance.
  Cite the file and write "below chance in every fold".
* m3 Lines 431 to 433: AUC 0.944 is cited to `pv_primary_readings.csv`, where it occurs only in free text, and has no
  interval. Cite `docs/reviews/pv-leakage-audit.md` line 48 with 0.911 to 0.970, or write it to a results file.
* m4 Line 661: unresolved "[GAP: ...]" marker. Write the VH discrepancy (DL1) to a results file by code or delete the
  sentence fragment.
* m5 Lines 1 and 3: working header and "Local only, not for commit" note must go before publication.
* m6 Lines 252 to 254: reviewer bootstrap bounds (0.0009 to 0.0053, -0.0034) come from a review file. Either keep them
  explicitly as reviewer checks (as now) or drop the numbers and keep "within Monte Carlo error of zero".
* m7 Line 66 "yearly medians" against line 408 "five last-12-month band medians". Use the second wording in both.
* m8 Pre-registered cohort exclusions are not stated: L_R drops 158 pre-registry sites and L_C drops 141 left-censored
  detections (`pv_taskB_lead.csv` `dropped_pre_registry`, `dropped_left_censored_detection`). Add one sentence to 6.6.
* m9 Line 508: the prevalence is a land-area share used as a per-chip prevalence. Say so; it is an approximation as
  well as a lower bound.
* m10 Lines 266 to 268: the D8 size-class interval is a site bootstrap, which ignores spatial dependence (CLAUDE.md
  intervals rule). Label it as such or replace it by the block interval.

## Checks that came back clean

* Quantity labels: observed, detected and modelled are used correctly throughout (lines 9 to 12, 37 to 41, 505 to 508,
  522, 566). No detected or modelled quantity is called observed.
* No 22.07, no 42.48, no Task A "works" claim (the summary file's `reading_exploratory` "works" is not quoted), no
  early-detection claim for planned sites (lines 88 to 89, 611 to 615).
* L_C is reported with its sensitivity (lines 589 to 592, 657) and L_R as a bound (lines 568 to 572).
* KICKOFF Section 8: no em or en dashes, no hyphen used as a dash, no filler words found by search, no colon that only
  restates, no argument for the author's qualifications; the motivation paragraph is a placeholder (line 20).
* Scope: no site id, coordinate, operator name, security detail, criticality ranking or grid topology. Figures are
  aggregates only (`figures/pv/README.md`).
* Circularity: the draft states that registry dates, status and capacity never enter a model and that registry dates
  are read only after the detection freeze, consistent with pv-results "Checks that came back clean".

## Test suite

`uv run pytest` rerun by the reviewer (full suite, no timeout): exit code 0; 1,045 passed, 3 skipped, 4 xfailed, 0 failed (counted from the progress output; the quiet setting prints no summary line). A first run under a 590 s timeout was cut off at about 96 % with no failure.

## Verdict

No sign-off. Blocking: B1 (lead result not signed off in pv-results; open fix items). Majors M1 to M7 must be fixed
before the draft is shown for publication. The classification part (Sections 2 to 5) is accurate against its files and
could be signed off after M6, M7 (c) and the minors.
