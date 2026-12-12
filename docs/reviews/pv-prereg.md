# Red-team review: PV-track pre-registration (before any PV result)

Reviewer: red-team-reviewer, 2026-12-11. Under review: `docs/analysis_plan.md` Section 17, `docs/assumptions.md`
Part 17c (PVA1 to PVA9), `docs/dl_plan.md` PV rows, `docs/research/pv_labels.md`, `src/bo/dl/pv.py`,
`src/bo/data/pv_labels.py`, `src/bo/dl/pv_ee.py`, `tests/test_pv.py`, `tests/test_pv_labels.py`, `results/dl/pv_*.csv`,
`pv1_label_summary.csv`, `pv1b_label_summary.csv`, against `KICKOFF.md`, `CLAUDE.md`, `docs/dl_eval_protocol.md`.
Reviewer checks were read-only scripts (nothing written to the repository besides this file). Numbers marked
"reviewer check" were computed by me from repository files and are not project results.

## Verdict

**Fix first.** Two blockers (B1 lead step, B2 fold-0 sample) and eight major findings. All are cheap to fix now and
expensive after the freeze hash, because every change then becomes a logged deviation.

## Verified (no finding)

* **Tests.** `uv run pytest tests/test_pv.py tests/test_pv_labels.py -q`: 33 passed, 0 failed.
* **Numbers quoted in 17.** 0.654 / 0.429 / 0.779 (n 52 / 14 / 86) match `pv_prior_d5_by_status.csv`; D5 GB 0.592 and
  GB-mask 0.437 match `shortcut_probe.csv`; +0.061 matches `d8_contrasts.csv` (scratch_minus_gb, 1.0); 35 ai_v3 PV items
  match `d9_feasibility.csv`; 962 listed / 459 positive and 1,228 / 106 seed-assigned (pool 27, pv_ee 79) match
  `pv_population_counts.csv` and `pv_fold_counts.csv`.
* **Fold table** (`data/processed/dl/pv_folds.parquet`, reviewer check): no site in a fold-0 block, none dropped, no
  cross-fold pair within 2 km (minimum cross-fold distance 2,566 m), no duplicated registry reference across sources.
* **Circularity in code.** No date column enters labels or inputs (`assert_no_registry_dates`, pv_labels.py:50-57;
  `MODEL_INPUT_ARRAYS`, `SITE_FRAME_COLUMNS`, pv.py:129-131). The only date read is `read_registry_dates`
  (pv.py:1312-1325), which refuses to run before the detection hash exists and matches. Status and capacity are filters
  only.
* **Prefix probabilities** (pv.py:791-818): month tokens are encoded per month, later months are padded out of attention
  and pooling, normalisation comes from training rows only. No future month reaches a prefix score. Missing months are
  not filled.
* **GB tuning** never sees the outer fold (pv.py:1003-1004); seed offsets 20 to 24 are new.

## Blockers

**B1. The lead step deviates from KICKOFF 6.4 and plan 7.3 without a logged deviation, and is biased by truncation.**
Evidence: 17.4 step 2 (analysis_plan.md:713-722), `lead()` pv.py:1338-1390, `REGISTRY_DATE_ALLOW` pv.py:131.
(a) KICKOFF 6.4 (KICKOFF.md:388) defines lead against the MaStR *registration* date and separately the commissioning
date. Section 17 uses commissioning only, although `reg_registration_date_first` exists in `registry_sites.parquet`.
(b) KICKOFF 6.4 and plan 7.3 (analysis_plan.md:228-241) require survival methods with right censoring and truncation
(NPMLE in `src/bo/timeline/`). Section 17 takes a plain median. The population requires status "In Betrieb" at the
snapshot and C <= 2026-10. Sites with PV visible but not yet commissioned are excluded: registry-planned sites are
excluded in 17.1, and so are conflicts. Those are the cases where imagery leads most. The result is right-truncated
and biased toward short leads in recent cohorts.
(c) Left truncation. With T0 = 2017-12 and cohort C from 2018-01, the largest lead a site can show is C minus T0, and
left-censored sites (the long leads of early cohorts) are dropped.
(d) The reading differs from the H3 bars of A82. A82 requires median >= 1 month with lower bound > 0, and evidence
against if the upper bound is <= 0 or the lower bound of P(L <= 0) is >= 0.5. Section 17 uses "lower bound > 0" and
"upper bound < 0". Because first structures precede commissioning by construction, "median > 0" is close to
guaranteed and carries little information.
*Fix:* compute leads against both registration and commissioning dates (add `reg_registration_date_first` to the
allow-list). Estimate with the truncation-aware NPMLE of `bo.timeline`. Treat sites with a detected D and no
commissioning or registration by the snapshot (registry-planned and conflict sites included) as right-censored at
the snapshot. Restrict the cohort to C >= T0 + 24 months, or model the left truncation. Adopt the A82 H3 bars word
for word. If any of this is declined, write a dated deviation entry in Section 13 before the freeze.

**B2. The fold-0 PV1 sample can draw sites from development blocks.** Evidence: 17.5 (analysis_plan.md:736-738) draws
"from `data/processed/dl/pv_held_out_fold0_candidates.parquet`". Reviewer check on that file: 5,822 rows, of which 897
have `in_fold0_block` False. They were held out only because they lie within 2 km of a *development* queue site
(A 154, B 213, C 92, N_lookalike 363, N_random 24). Drawing them into the fold-0 test would score sites within 2 km of
training sites. Separately, "optionally" leaves the decision to include the sample, and its size, open until after
development results are seen.
*Fix:* restrict the draw to `in_fold0_block` True and at least 2 km (5 km preferred, see m1) from every PV-track
development site. Decide now whether the sample is drawn, with fixed numbers per class and capacity class. Write the
draw function and a test before the freeze.

## Major

**M1. The queue positives are selected for being easy.** Evidence: `pv_population_counts.csv` has 35 queue positives
against 88 conflicts (registry PV, no PV in the label). ai_v3 marks PV on 35 development items, ai_v2 on 101
(`d9_feasibility.csv`). Reviewer check: 24 of the 35 queue positives are 20 MW or larger. So the queue positive set is
the set that the registry and a second Sentinel-based model agree on. The only sensitivity ("pure visibility",
analysis_plan.md:624-625) moves conflicts to the negative side and never tests the opposite case.
*Fix:* add a "registry decides" sensitivity (conflicts become positives, no refit). Pre-register a flag: if SC recall
at the primary threshold on the 88 conflicts is more than 0.2 below the recall on queue positives, Task A is marked
"label-selection dependent". Ask the author to audit a seeded sample of 20 conflicts against DOP before the freeze
(labelling task).

**M2. The negatives are mostly easy, and the 5 % FPR is not tied to deployment.** Evidence, reviewer check of Task A
negatives (503): random land 226 (45 %: N_random 100, pool random_land 74, queue random_negative 52), battery sites 58,
pilot 10. Look-alikes are mostly industrial yards (88) and quarries (45). Greenhouses number 12, car parks 15,
warehouse roofs 5, and there are no polytunnels or plastic foil, water bodies or roofs with PV. The threshold comes from
this pooled mix (analysis_plan.md:662-667), so on the confusing negatives it sits well above 5 % FPR. For a national scan,
5 % FPR is not "the low false-positive end": plan 7.1 asks for false positives per 1,000 km² and for precision
reweighted to scan prevalence, and Section 17 has neither.
*Fix:* compute the primary threshold and the "works" reading on non-random negatives (look-alikes, battery, hard,
pilot), and report the pooled version as secondary. Add prevalence-reweighted precision and a false positives per
1,000 km² projection as secondary outputs. Report FPR by look-alike category with n.

**M3. Source confounding: the shortcut probe is too narrow.** Evidence: 400 of the 459 positives come from pv_ee, where
the positive share is 0.67; the queue share is 0.18. PV1 chips are centred on the polygon centroid (pv_labels.py:161),
queue chips on registry or queue coordinates, and the two were fetched at different times. Only GB-mask is run
(analysis_plan.md:658, 683-684), but the D5 probe family also had location, acquisition and QC cues
(`shortcut_probe.csv`: gb_all_cues 0.455). By-source metrics are reported (pv.py:1094-1098), but no rule attaches to
them.
*Fix:* run gb_all_cues (mask, acquisition, QC, location) as the probe, and flag at the 0.05 margin. Add a source-ID
probe on negatives only, and flag if its block-CV AUC is >= 0.7. Pre-register the "works" reading within pv_ee alone
and within queue plus pool. If the two disagree, the pooled reading is flagged.

**M4. The freeze does not cover labels, manifest or code.** Evidence: `freeze()` hashes only the Section 17 text and
the fold table (pv.py:211-235). `task_a_labels` recomputes the targets at every stage (pv.py:544-564, called at 658,
1080 and 1346) from live files: ai_v3 labels, `registry_sites.parquet`, the OSM parquet and pool sites. The manifest
and `pv.py` are not hashed. If any upstream file is refreshed (for example a new MaStR snapshot,
`docs/research/mastr_snapshots.md`), the targets change silently between the fit and the summary.
*Fix:* write the Task A and Task B target tables once at freeze time. Hash them, `pv.py`, the upstream parquet files
and, once written, the manifest. Make `check_freeze` verify all of them.

**M5. The "works" bar is attributed to H1 but is weaker, and multiplicity is unaddressed.** Evidence:
analysis_plan.md:672-675 says "the bars are the H1 bars of plan 7.1". H1 (analysis_plan.md:196-205, A82) requires
recall and precision, with Bonferroni-adjusted bounds, in the largest size class. Section 17 uses recall at FPR only,
unadjusted, pooled over sizes. It has [P] readings for 3 arms, for each capacity class, for the contrast, for H2 and
for the lead, all at unadjusted 95 %, while plan Section 10 adjusts primary decisions.
*Fix:* rename it "PV-track bar (adapted from H1)" and list the differences. Name one confirmatory reading (SC, primary
metric on non-random negatives per M2) and mark the GBt and PT "works" readings and the capacity-class readings as
exploratory. Alternatively, apply Bonferroni across the [P] cells.

**M6. No minimum for a partial fetch.** Evidence: `pv2_fetch_summary.csv` shows 44 of 600 fetched and 556 "left for
January". 17.1 writes the manifest "after the PV2 fetch has ended or stopped" (analysis_plan.md:622-623) with no floor,
while the composition in 17.1 (962 / 459) assumes the full list.
*Fix:* pre-register that the manifest is written only when at least 90 % of every label class by fold cell has been
fetched, or after the fetch has completed. Store completeness by class, capacity and fold in the manifest and report it.

**M7. The temporal hold-out is not addressed.** Evidence: KICKOFF.md:380 and plan 4.2 require a 12-month temporal
hold-out. All Section 17 fits use months up to 2026-10, and the series-end target is in H. DLA2 (dl_eval_protocol.md:325)
declares the weaker guard, but Section 17 does not cite it, and plan 4.3 item 4 (events before and inside H always
reported) is missing.
*Fix:* cite DLA2 and mark every PV table "spatial guard only". Report Task B errors and leads split by event before and
inside H (2025-11 to 2026-10).

**M8. Lead timing is unvalidated for most of the lead population.** Evidence: the timing check (step 1) covers 29
queue items against ai_v3 model labels (pv_population_counts.csv). The lead population is dominated by PV1 class A,
whose timing is never checked (pv_labels.md:27-28 says class A "must not be used for timing"). False-early detections
by a static detector applied to prefixes inflate the lead directly.
*Fix:* make the lead reading conditional on step 1 not being "evidence against" and its signed median among detections
lying within +-2 months. Report the lead by source with PV1 marked "timing not validated". Optionally, ask the author
for a pass-1 timing label on a seeded sample of 30 PV1 positives.

## Minor

* **m1. Cross-fold spacing.** Reviewer check: 8 cross-fold pairs within 5 km, 73 within 10 km; minimum 2,566 m. That is
  acceptable for 320 m chips. Run the 5 km recheck requested in `docs/reviews/dl-d8.md` m7 and report it.
* **m2. Intervals that ignore spatial dependence.** Capacity-class and category intervals use a site bootstrap
  (analysis_plan.md:671, pv.py:1122). Use the 50 km block bootstrap.
* **m3. Rooftop and carport PV in the negatives.** The negative screen uses registry ground PV and battery sites and
  OSM ground solar only, so PV on warehouse roofs and car parks can sit among the "no PV" negatives. Define them as
  negatives or exclude them, and check the 20 warehouse-roof and car-park negatives.
* **m4. The stop rule covers queue rows only** (AP >= 0.99, analysis_plan.md:686). Add the same rule for the
  non-random-negative population of M2, which is where an implausibly perfect result would indicate leakage.
* **m5. Chip centring.** A PV1 chip is centred on the polygon centroid, which can fall outside an L-shaped or
  multi-part park. Report the share of PV1 chips whose centre pixel lies inside the polygon.
* **m6. Missing tests.** There are no tests for the target-table freeze (M4), the fold-0 draw (B2), the
  censored or truncated lead (B1) or the manifest floor (M6). Add them with the fixes.

## Required before freeze

B1, B2. Strongly recommended: M1 to M8 (each would otherwise become a post-hoc deviation).

## Response (ml-engineer, 2026-12-11, before the freeze; no PV model trained or scored)

Section 17 was revised in place; the change list is its new subsection 17.6. Assumptions PVA5, PVA6 and PVA9 were
revised and PVA10 to PVA16 added (`docs/assumptions.md` Part 17c). Code `src/bo/dl/pv.py`, tests `tests/test_pv.py`
(`uv run pytest tests/test_pv.py tests/test_pv_labels.py tests/test_dl_*.py` and ruff pass). New composition file
`results/dl/pv_population_strata.csv` (no imagery, no model, no registry date). No freeze record exists yet.

* **B1, fixed.** Both leads, NPMLE of `bo.timeline.npmle` with right censoring at T_x = 2026-11, right truncation for
  registry-drawn sites, cohort defined by D (D <= T_x - 24, A79), left-censored detections and misses as censored
  sensitivities, pre-registry sites out of L_R (A18), A82 bars word for word. Two departures, stated in 17.4: queue
  L_C is not truncated (univariate approximation of the bivariate h3 treatment), and D is a point decode, not drawn
  per replicate. Observed: no development queue item has PV built in the label while the registry is planned or has
  no PV (`pv_population_strata.csv`), so censoring matters little here and truncation carries the correction.
* **B2, fixed.** Fold-0 sample fixed now as a secondary fold-0 population, `draw_fold0_sample` with test.
* **M1, fixed** except the author audit of 20 conflicts against DOP, which is a labelling task for the author.
  The registry-plus-OSM population contains 40 registry-PV conflicts with an OSM polygon (`pv_population_strata.csv`).
* **M2, fixed.** Confuser negatives include battery-only and pilot sites as well as OSM look-alikes; the
  look-alike-only version is reported.
* **M3, fixed** with one gap: QC flags do not exist for the Earth Engine shards, so GB-cues uses mask, acquisition and
  location only.
* **M4 to M7, fixed.** M7: the hold-out is not met and this is stated (DLA2), not repaired.
* **M8, partly.** Gate added and the limit stated. No PV1 timing labels exist; the 30-site author sample is optional.
* **m1 to m6, fixed in code;** m3 author check of 20 roof and car-park negatives is a labelling task.
* Seen while fixing (outside this review): `bo.timeline.h3._decision` reads P(L < 0), plan 7.3 and A82 say P(L <= 0).
  The PV track uses P(L <= 0).
