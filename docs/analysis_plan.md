# Analysis plan (pre-registration), Phases 3 to 6

Owner: changepoint-statistician. Version 1.0, frozen 2026-11-18.
Hypotheses H1 to H5 are those of `KICKOFF.md` Section 2.3. Method rules are `KICKOFF.md` Section 6 and `CLAUDE.md`.

## 0. Status of this document

**What existed when this plan was written.** No detection output, no timeline output, no lead-time estimate and no author label existed (`data/labels/` was empty and `src/bo/timeline/` did not exist). The plan was written from the data descriptions only: `docs/data_card_registry.md`, `docs/imagery_chip_store.md`, `docs/assumptions.md`, `docs/research/*.md`, the registry summaries in `results/registry/*.csv` and the imagery quality summaries in `results/imagery/*.csv`. None of these contains a model result.

**Number tags.** Every number in this plan is one of **[P]** a pre-set decision threshold, **[D]** a design choice (registered in `docs/assumptions.md` Part 10, IDs A70 to A85), or **[F]** a fact quoted from a named file in this repository. No number in this plan is a result.

**Freeze.** The SHA-256 of this file at freeze is stored in `results/timeline/analysis_plan_v1_sha256.txt`. Later changes are allowed only through the deviations log (Section 13).

**Quantity types.** Registry dates, status and capacity are *observed*. Author labels are *observed* (human interpretation of imagery, used as reference). Change-point, HMM and detector outputs are *detected*. Footprint-derived capacity, recall-corrected totals, durations used in scenarios and scenario paths are *modelled*. Every table in `results/` carries a `quantity_type` column or states the type in its header.

## 1. Time frame and data versions

| Item | Value | Tag |
|---|---|---|
| Registry snapshot (cut-off T_x) | Gesamtdatenexport of 2026-11-16 | [F] `docs/STATUS.md` task 1.0b |
| Last imagery month D_end | 2026-10 (last complete UTC month before T_x) | [D] A70 |
| Temporal hold-out H | 2025-11 to 2026-10, the 12 months ending at D_end | [D] A70, A10 |
| Development period | all months up to 2025-10 | [D] A70 |
| Calendar month | UTC month of acquisition | [F] A27 |
| Registry opening | 2019-01-31 | [F] A18 |

Imagery series start at the first month of each chip store (`time_start`). Each series uses one platform and one Sentinel-1 relative orbit (`docs/imagery_chip_store.md`). If a later export or later imagery is used, these dates move only through a deviation entry.

## 2. Units of analysis, sampling frame and definitions

### 2.1 Sites and targets
* **Registry site.** Units of one technology grouped by the Phase 1 rule (single linkage at 300 m, A3a; location ID within 2,000 m, A3b), from `data/processed/registry/registry_sites.parquet`. In scope are batteries from 1 MW gross (A1, A1a) and ground-mounted PV from 1 MWp net (A2, A2a), all statuses including "In Planung". Pumped hydro and building PV are out of scope.
* **Target.** The unit of evaluation is the pair (site, technology). A chip with a battery and a PV park has two targets, each with its own labels and evaluation.
* **Negatives.** Hard negatives come from OSM confuser classes (A34 and the Phase 3 queue rules). Random negatives are stratified by land cover (task 3.4). A negative is a chip labelled "no BESS and no PV at the centre". Negatives the author labels as containing a site become positives and are reported as contamination.
* **Sampling frame.** For H1 to H3 the frame is the Phase 3 labelling queue (`data/processed/labels/queue_round1.parquet`) plus later rounds. For lead times only, it also includes every in-scope registry site that has a chip store. For H4 and Phase 5, the Track A national and Track B regional scans add discovered sites.

### 2.2 Size variables

| Variable | Definition | Type | Used for |
|---|---|---|---|
| MW | Site sum of unit gross power (battery) or net power (PV) | observed | strata (H1 to H3), H4 |
| MWh | Site sum of usable storage energy (battery) | observed | H4 |
| m² (Track B) | Site outline area on the latest DOP before D_end | detected | strata, A14 calibration |
| m² (Track A) | Pixels in the detected change footprint times 100 m² | detected | A14 calibration |

Size classes [D] A80 are 1 to 5, 5 to 20, 20 to 100, and 100 or more MW(p), the classes of `results/registry/pilot_v1_summary.csv` [F]. Capacity is used only for strata and H4, never as a model input.

### 2.3 Phases and events
There are four phases. **U** is undisturbed. **Cl** is cleared: ground stripped, levelled or graded, with no structures. **UC** is under construction: foundations, piles, frames, pads, containers or modules partly in place. **Co** is structures complete: the layout no longer changes.

**Label terms.** For each target the author records:
* `start_label`, the first month with visible site works (clearing, earthworks or structures);
* `uc_label`, the first month with visible structures;
* `complete_label`, the first month in which the structures look complete.

Each event gets an earliest and latest month bracket [a, b], with a = b when one image pins the month, and a confidence of high, medium or low. "Before series" or "not yet" is recorded when the event lies outside the series. If the app (task 3.3) stores another schema, the mapping is logged in Section 13 before any evaluation.

**Imagery terms (detected).** The HMM states are z_t in {0 U, 1 Cl, 2 UC, 3 Co}, and forward-backward on the whole series gives posterior marginals. Because transitions are left to right, these give CDFs:
* P(S <= t) = P(z_t >= 1 | x_1:T) for **construction start S**;
* P(S' <= t) = P(z_t >= 2 | x) for **start of structures S'**;
* P(E <= t) = P(z_t = 3 | x) for **completion E**.

The point estimate is the posterior median month; the interval is the 5 % to 95 % posterior quantiles [D] A76.
* "No start detected" if P(z_Dend >= 1) < 0.5 [D].
* "Started before the series" (left-censored) if P(z_first >= 1) >= 0.5 [D].
* BOCPD uses the same rules after segment labelling (6.2).

**The primary start is S; S' is the A13 variant** [D] A77.

**Alert month A (online).** A is the first t with filtered P(z_t >= 1 | x_1:t) >= 0.5 [D]. It is used only for the operational lead.

### 2.4 Site detected (H1)
The Phase 4 detector gives a monthly probability p_c,t for technology c.
* A target is **detected** if p_c,t >= theta_c in at least 2 months [D] A81 of H with usable imagery.
* theta_c maximises out-of-fold F1 on development folds only [D] A81.
* A **positive** is a target whose label shows c under construction or complete in at least one month of H. A **negative** shows no c in H.
* A Track A detection that the DOP contradicts counts as an error (KICKOFF 6.0).

### 2.5 Lead times
All leads are in months and are defined as registry date minus detected start (KICKOFF 6.4).
* **L_R = R − S**, where R is the site's registration date.
* **L_C = C − S**, where C is the site's commissioning date.
* Site dates are the earliest unit dates of the site [D] A78.
* Secondary: **L_V = max(R, C) − S**. This is a lower bound of the date on which the capacity becomes visible as operating, because the registry has no status history (data card Section 11 [F]).
* Secondary: the operational leads **L_R^A = R − A** and **L_C^A = C − A**.
* Planned commissioning dates are never event dates [D].

Discretisation: S is a month index s, and R or C is a day expressed as fractional months r. The true lead therefore lies in (r − s − 1, r − s], and this interval enters the likelihood. In the descriptive shares, "zero" means the same calendar month and "negative" means R falls in an earlier month than S.

### 2.6 Co-location
Of 1,199 battery sites with coordinates, 605 lie within 300 m of a ground-mounted PV site [F] (`results/registry/registry_sites_summary.csv`; bands in `results/registry/registry_colocation_breakdown.csv`).
* **Labelling.** Each technology is its own target with its own dates. The author flags co-location when the other technology is visible in the central area. This label flag is the primary stratum; the registry flag (A3c) is secondary.
* **Timeline.** One series cannot represent two construction episodes. On co-located targets, the HMM start is compared with (a) the target's own label dates and (b) the earliest labelled start in the chip. **Primary H2 and H3 use non-co-located targets only**, and co-located targets are reported separately.
* **Detection.** Co-located targets are separate pairs in H1. A PV detection on a battery-only target is a false positive only if no PV is labelled in the central area.

## 3. Circularity and leakage guard
1. **Inputs.** Inputs come only from an explicit allow-list of imagery features in `src/bo/features/`. The only registry fields used are the coordinate, which sets the chip centre, and the target technology, which selects the emission set. Neither carries timing, status or size.
2. **Deny-list.** `bo.data.registry.registry_columns()` drops `reg_*`, `site_reg_*`, capacity, capacity-derived flags and unit counts. `bo.timeline.assert_no_registry_inputs(df)` raises an error if a column:
   * is on that list;
   * is not on the allow-list; or
   * matches `reg_`, `commission`, `registr`, `status`, `mastr`, `inbetrieb`, `kwh`, `power` or `capacity`.

   The chip attribute `other_registered_sites_in_chip` is never an input. Both checks have unit tests.
3. **Freeze before join.** Registry dates are joined only in `bo.timeline.leadtime`. That code, and any run on the test fold, refuses to run without `results/timeline/model_freeze.json`, which holds the configuration hash, features, hyperparameters and date. The freeze is written once tuning ends.
4. **Blind labels.** The app hides registry fields. The strata live in `queue_round1_strata.parquet`, which the app never reads (`src/bo/data/queue.py` [F]). Positives are mixed with negatives, and the author does not see folds. Remaining limitation: the author may know public sites from the press.
5. **Stop rule.** The run stops for a leakage audit if the test fold shows a start MdAE of 0 with at least 90 % exact, or recall of 1.0 in the 1 to 5 MW class [P].

## 4. Train, validation and test design

### 4.1 Spatial blocks and folds
* **Blocks** [D] A71 are 50 km cells in EPSG:3035, aligned to the CRS origin.
* **Clusters.** All queue sites, of either technology, are linked by single linkage at 2 km [D] A71. Each cluster is atomic and goes to the block of its medoid, so co-located targets never split across folds.
* **Folds.** Blocks go into 5 folds [D] with `bo.paths.SEED`. Folds are balanced greedily on queue counts of battery positives, PV positives, negatives and open-DOP-state sites (`docs/research/dop_sources.md`). Balancing never uses dates or labels.
* **Fold 0 is the locked test fold**; folds 1 to 4 are the development folds.
* The assignment is written once, before labelling ends, to `data/processed/splits/blocks_v1.parquet`. Its hash and counts go to `results/timeline/split_v1_summary.csv`. Sites added later inherit the fold of their block.
* **Same test sites.** The Track B test set is fold 0 in open-DOP states, and the track comparison is paired on exactly these targets. Track A is also reported on all of fold 0.

### 4.2 Temporal hold-out
* Every fitted quantity uses development-fold sites and months up to 2025-10 only: detector weights, HMM parameters, BOCPD hyperparameters and thresholds.
* Test-fold sites are never used in fitting, in any month.
* Test evaluation covers all months of fold 0. Results are reported pooled (primary) and split into events before and inside H (secondary).

### 4.3 The pilot fact
30 of the 50 pilot v1 sites were commissioned in 2025 or 2026 [F] (`docs/assumptions.md`, note after A54), so much construction falls inside H. The rules:
1. **Minimum training base** [P] A85: at least 40 labelled starts and 40 labelled completions per technology in development folds, with the event month up to 2025-10.
2. If this is not met after round 1, sites commissioned 2018 to 2024 are added to the queue. This is a sampling decision only: the year is never a model input and is never shown to the author.
3. If it is still not met, timeline parameters are fitted on all months of development-fold sites (spatial hold-out only). The detector keeps the temporal hold-out, and the test fold stays untouched. Every affected table is marked as using the weaker guard.
4. The split into events before H and inside H is always reported.

### 4.4 Tuning
Tuning uses inner cross-validation over the four development folds, months up to 2025-10, and development-fold labels only. The objective is J = mean of [min(|e_S|,12) + min(|e_E|,12)], where e is the bracket error of 7.2 and a miss counts as 12 [D] A75. Ties go to the simpler setting. At most 6 features are used [D] A73, chosen by forward selection on J among allow-listed features that `docs/research/signatures.md` marks as relevant. After tuning, the model is refit on folds 1 to 4 and frozen.

Lead-time analyses need a start for every registry site with a chip. Development-fold sites therefore get out-of-fold detections, and fold 0 gets the frozen model.

## 5. Labels and label quality
* **Round 1** has at least 300 sites, stratified by technology, size and region (A12).
* **Blind relabel.** 10 % of round 1 is relabelled blind [F] (`app/config/labelling.toml`, A56). Sites are drawn with the seed, never appear among the first 10 items of a session, and are shown without the first label.
* **Agreement.** Intervals come from a site bootstrap, or a block bootstrap when at least 10 blocks are present. Output goes to `results/labels/relabel_agreement.csv`. The metrics are:
  * Cohen's kappa for presence per technology;
  * per event, the share identical, the share within 1 month and the median absolute difference;
  * linearly weighted kappa on the monthly phase.
* **Noise floor.** If agreement within 1 month on `start_label` is below 0.7 [P], H2 decisions are marked "limited by label noise" and written relative to the floor.
* **Confidence.** Primary analyses use all labels. Sensitivities drop low-confidence labels and use the bracket midpoint.
* **External check.** Projects with published dates in `docs/research/construction_durations.md` that fall in the sample are compared descriptively. These are the only references independent of the imagery the models use.
* Labels made on Sentinel panels measure agreement with a human reading of the same data. The paper says so.

## 6. Timeline models

### 6.1 Inputs
Each target has a monthly vector x_t of up to 6 allow-listed features, standardised with development-fold statistics up to 2025-10.
* Sentinel-2 features are missing in months flagged `s2_flag_bright` [D] A74 (A40), and in months with no clear observation.
* Nothing is interpolated.
* Emissions are technology-specific: registry technology for registry sites, detector class for discovered sites. Pooled emissions are a sensitivity.

### 6.2 BOCPD (Adams and MacKay 2007; `docs/research/bocpd.md`)
* **Observation model.** Independent Normal-Inverse-Gamma per feature, with Student-t predictives multiplied over observed features. mu0 = 0, kappa0 = 1, alpha0 = 2; beta0 is tuned in {0.5, 1, 2} [D] A75.
* **Hazard.** Constant 1/lambda per calendar month, with lambda in {12, 24, 48, 96} [D].
* **Missing months.** The predictive factor is 1 for every run length. The hazard step still applies, and sufficient statistics are not updated. A partly missing vector uses its observed features only.
* **Recursion.** Exact, with no pruning.
* **Change points.** They are local maxima of c_t = P(r_t+k = k | x_1:t+k) with c_t >= tau. The lag k is in {1, 2, 3} and tau in {0.3, 0.5, 0.7} [D].
* **Phase labelling.** Segments get monotone U, Cl, UC, Co labels by dynamic programming on the summed log likelihood under the frozen HMM emissions. S, S' and E are the first months of the first segment carrying the respective label.
* **Role.** BOCPD is the secondary method. Its online filter also gives an alert month.

### 6.3 Four-state HMM
* **Transitions: strict left to right** [D] A72 (A11).
  * a_00 = 1 − h_0 and a_01 = h_0.
  * a_11 = 1 − h_1 and a_12 = h_1.
  * a_22 = 1 − h_2 and a_23 = h_2.
  * a_33 = 1, so Co is absorbing.

  All other entries are structural zeros that no estimation step changes. U therefore cannot reach Co without at least one month in each of Cl and UC. Unit tests assert that the zero pattern survives fitting and that a path jumping from U to Co has zero probability.
* **Priors on exit probabilities** [D] A72. h_0 ~ Beta(1,59), h_1 ~ Beta(1,2) and h_2 ~ Beta(1,5), giving mean dwells of 60, 3 and 6 months. The UC dwell is deliberately shorter than the 6 to 20 month (BESS) and 9 to 15 month (PV) start-to-commissioning spans [F] (`docs/research/construction_durations.md`), because those spans include Cl and the time after structures. The initial distribution is Dirichlet(1,1,1,1).
* **Emissions** [D] A73. Diagonal Gaussian per state, with mu ~ N(0, 2^2) and sigma^2 ~ InvGamma(3, 2) on the standardised scale.
* **Estimation.** Primary: supervised MAP from labelled development-fold phase sequences up to 2025-10. Secondary: MAP-EM with the fixed zero pattern, adding unlabelled development sites.
* **Missing months.** The emission factor is 1. A partly missing vector uses the exact marginal of its observed features. Missingness rate by labelled phase and calendar month is written to `results/timeline/missingness_by_phase.csv` as an ignorability check.
* **Decoding.** Forward-backward marginals are primary; Viterbi is a sensitivity.
* **Variants.** Three states without Cl; a skip from U to UC; Erlang UC (3 sub-states); Student-t emissions with 4 degrees of freedom.
* **Track B fusion.** A month with a DOP flight gets an extra categorical emission: the phase read by the Track B classifier, with its confusion matrix estimated on development folds.

### 6.4 Software tests before real data
* **Recovery.** Synthetic multivariate series with known phases are generated with no gaps, with 30 % random gaps and with 3-month winter gaps. Start and completion must fall within 1 month in at least 90 % of 200 series at signal-to-noise 2 [P].
* **Run-length probabilities** sum to 1.
* **Constant series.** The run length grows by one per calendar month, including missing months.
* **Missing month.** It leaves the evidence unchanged.
* **HMM zero pattern** survives estimation.
* **NPMLE.** It recovers a known distribution under interval censoring, right censoring and right truncation.

## 7. Hypotheses, outcomes, decision rules
**General rules.** Intervals are spatial block bootstrap unless stated. Primary decisions use Bonferroni-adjusted intervals (Section 10). Strata with n < 10 get no interval [D] A84. Results that meet neither rule are reported as "inconclusive".

### 7.1 H1 Detectability
* **Population.** Fold 0 targets labelled for H. Track B uses the open-DOP subset.
* **Primary outcomes** (technology × track, 4 cells):
  * recall and precision in the largest class, which is 100 MW or more for BESS and 20 MWp or more for PV [D];
  * the recall curve against log10 MW from a logistic fit;
  * the **minimum detectable size**, where fitted recall reaches 0.8 [P] A82.
* **Secondary outcomes:**
  * recall and precision by size class;
  * by season (DJF, MAM, JJA, SON; monthly classification);
  * by region [D] A80: north (SH HH NI HB MV), east (BB BE SN ST TH), south (BY BW), west (NW HE RP SL);
  * by co-location;
  * paired Track B minus Track A recall per class;
  * false positives per 1,000 km² from the Phase 5 scan;
  * precision reweighted to scan prevalence. Sample precision depends on the queue's positive-to-negative ratio, which is stated next to every precision.
* **Supported** if recall and precision in the largest class are both at least 0.8, with adjusted lower bounds of at least 0.6 [P].
* **Evidence against** if either adjusted upper bound is below 0.8 [P].
* The minimum detectable size is compared with the physicist's prediction (R2).

### 7.2 H2 Phases and dates
* **Population.** Fold 0 non-co-located targets with a labelled event inside the series.
* **Bracket error.** e = 0 if the detected month lies in [a, b]; otherwise e is the signed distance to the nearer end. A miss is outside every tolerance and counts as +infinity for medians.
* **Primary outcomes** (HMM; technology × track × {S, E}, 8 cells): MdAE, and the share within 2 months.
* **Secondary outcomes:**
  * signed bias, and the shares within 0, 1 and 3 months;
  * error histograms (`results/timeline/date_errors_*.csv`) by technology, size, track, season, region, co-location, and event before or inside H;
  * coverage of the 90 % credible interval;
  * BOCPD on the same metrics, and the paired HMM minus BOCPD difference;
  * a naive year-on-year NDVI threshold baseline tuned on development folds;
  * S' against `uc_label`.
* **Distinguishable Cl phase** (secondary): among targets with a labelled Cl of at least 2 months, the share with P(Cl) > 0.5 in at least one labelled Cl month.
* **Supported** if MdAE <= 2 months and the share within 2 months is >= 0.6, with adjusted lower bound >= 0.5 [P].
* **Evidence against** if the adjusted upper bound of the share within 2 months is below 0.5, or the adjusted lower bound of MdAE exceeds 3 [P].
* **Cl phase.** Evidence against a distinguishable Cl if the upper bound of the Cl share is below 0.5 [P]. In that case the three-state model becomes the reported model through a deviation entry, and the four-state results are kept alongside.

### 7.3 H3 Lead time
**Population.** In-scope, non-co-located registry sites with a chip and a start that is not left-censored. Co-located sites are reported separately. Exclusions are counted: no start, start before the series, no coordinates. **Primary cohort**: S up to 2024-11 (T_x minus 24 months) [D] A79. Secondary: all starts, with truncation adjustment.

**Censoring and special cases:**
* **Right censoring.** L_C is right-censored at T_x − S for sites still "In Planung". Phase 5 discovered sites without a registry match by T_x are right-censored for both leads. A match is any unit of the same technology within 300 m, any status [D].
* **Right truncation.** Registry-sampled sites satisfy R <= T_x. The estimator conditions on this, using Turnbull's NPMLE with the Frydman correction (`docs/research/bocpd.md` row 24). The primary cohort keeps the truncation bound at 24 months or more.
* **Monthly interval censoring.** As in 2.5.
* **Detection uncertainty.** Each bootstrap replicate draws every S from its posterior.
* **Negative leads** (registration before construction) are kept, and all estimators work on the real line. 54.1 % of battery units and 8.6 % of PV units are "In Planung" [F] (data card Section 3), so the sign is a primary outcome.
* **Late registrations.** 11.3 % of battery units and 4.6 % of PV units were registered more than 31 days after commissioning [F] (`results/registry/registry_quality_flags.csv`, data card Section 5). They are kept in the primary analysis and reported as a stratum. Sensitivities exclude them and use thresholds of 14 and 62 days (A19).
* **Pre-registry sites.** Sites with C before 2019-01-31 (A18; 3.9 % of battery and 41.2 % of PV units [F]) carry backfilled registration dates. They are excluded from L_R and kept for L_C.
* **Multi-unit and staged sites** use the earliest dates (A78); the largest unit's dates are a sensitivity.

**Primary outcomes** (technology × {L_R, L_C}, 4 cells): the median; P(L<0), P(L=0) and P(L>0) on the month scale; the SD and the IQR.

**Estimators.**
* Primary: a self-consistency NPMLE for interval-censored, right-censored and right-truncated data, implemented in `src/bo/timeline/` and validated by simulation. Tail quantiles that the data do not identify are reported as bounds.
* The SD comes from a two-component normal mixture, fitted by the truncation-conditional, interval-censored likelihood.
* Secondary:
  * a normal location-scale regression on technology, size class and start year;
  * L_V;
  * the operational leads L_R^A and L_C^A;
  * the observed registry lag R − C as a reference.

**Supported** if the median is >= 1 month with an adjusted lower bound above 0 [P]. **Evidence against** if the adjusted upper bound of the median is <= 0, or the adjusted lower bound of P(L<=0) is >= 0.5 [P]. Otherwise the result is inconclusive. A negative L_C is reported as detection lag.

### 7.4 Scenario inputs
* **Construction duration** D = E − S (detected). It is interval-censored and right-censored at D_end for sites still in UC. It is estimated by NPMLE with log-normal and gamma fits on D >= 1, by technology and size class.
* **Completion probability** P(D <= k) for k = 12, 18, 24 and 36 [D]. The share still incomplete after 36 months is the stall estimate.
* **Completion to commissioning** C − E, with the same rules as L_C.
* **Outputs.** Bootstrap draws in `results/timeline/duration_draws.parquet` and a summary in `results/timeline/duration_summary.csv`. Durations are detected, and become modelled once used in scenarios (A15).

### 7.5 H4 Pipeline gap (batteries)
* **Construction stock** U(t) = sum over sites of P(z_t in {Cl, UC}) × capacity, monthly, in MW and MWh.
  * Capacity is the registry value for matched sites (observed) and the A14 footprint conversion for unmatched discovered sites (modelled).
  * The primary U(t) is recall-corrected with the Track A recall curve. The uncorrected sum is a lower bound.
* **Commitments** [F] (`docs/research/bnetza_storage_stats.md`):
  * 2025: 54.2 GW and 142.4 GWh, including answers to older requests;
  * 33.9 GW and 98.8 GWh for 2025 requests only.

  These are binding offers, not signed contracts. They can sit at several sites per project, cover medium voltage and above, and do not separate co-located storage. Our scope is 1 MW gross and above. These mismatches are stated next to every ratio.
* **Primary outcome.** rho = U(2025-12) divided by the 2025 commitments, in MW and MWh (2 cells).
* **Secondary outcomes:**
  * the same against 33.9 GW and 98.8 GWh;
  * flows: 2025 starts against 2025 commitments;
  * 2024 against the latest revision of the 2024 survey;
  * the gap G = commitments − U, with its interval;
  * registry "In Planung" capacity (observed);
  * U(t) by state.
* **Uncertainty.** Monte Carlo with 2,000 draws [D] over state posteriors, the A14 calibration, the recall curve and the block bootstrap.
* **Supported** ("much smaller") if the adjusted upper bound of rho is below 0.25 [P] A83. **Evidence against** if the adjusted lower bound is >= 0.5. Otherwise inconclusive.

### 7.6 H5 Market link (descriptive)
* **Spreads.** The three A16 metrics are computed daily from 2018-10-01 (DE-LU) on the hourly mean of quarter-hours. A separate 15-minute series runs from 2025-10-01. The **2025-10-01 switch is a structural break**: spreads computed on 96 values are mechanically larger [F] (`docs/research/market_data.md`).
* **Capacity.** Registry operational BESS capacity (observed), with the detected completion series as a comparison.
* **Association.** Monthly spread is regressed on log capacity with:
  * month-of-year;
  * solar and wind shares;
  * load;
  * dummies for the period from 2025-10-01 and for 2021-09 to 2023-06 [D] A84.

  Intervals come from a moving-block bootstrap over 12-month blocks.
* **Confounders named in the paper:**
  * solar build-out;
  * wind;
  * load;
  * gas and carbon prices, which have no free licence-clean daily series (R9);
  * the 2022 crisis;
  * the price cap change of 2022-05-10;
  * neighbouring markets and cross-border flows;
  * pumped hydro and other flexibility;
  * negative-price rules (unverified);
  * the 2018-10-01 zone split;
  * the 2025-10-01 switch;
  * the shared time trend.
* There is no test and no causal claim. The text may say capacity growth "coincides" with spread compression only if the adjusted association is negative with a 95 % interval excluding zero in the sample up to 2025-09 [P]. Otherwise it says that no association beyond the shared trend was found.
* Scenario spreads are illustrations, not forecasts.

## 8. Reporting rules
* Results are aggregates only, by technology, size, region, state and month. Per-site tables stay under `data/`, and `results/` contains no coordinates.
* Single sites appear only as public illustrations.
* All numbers come from rerunnable scripts with `bo.paths.SEED`. Each table states n, the interval method and the quantity type.

## 9. Order of work
1. Software and simulation tests.
2. Fold assignment.
3. Tuning on development folds.
4. Freeze.
5. One run on fold 0 for H1 and H2.
6. Registry join and H3.
7. Phase 5: H4 and the scenario inputs.
8. Phase 6: H5.

Steps 5 and 6 run once. A rerun after a bug fix is logged in Section 13, and both results are kept.

## 10. Intervals and multiple comparisons
* **Spatial block bootstrap.** The 50 km blocks of the evaluation set are resampled with replacement, B = 2,000 [D] A84, with percentile intervals and the seed. In H3 and H4, each replicate also draws dates and states from their posteriors. Relabel agreement uses a site bootstrap below 10 blocks.
* **Bayesian intervals** are used for single-site dates (90 % credible) and for the A14 calibration.
* **Bonferroni within each hypothesis** [D]:

  | Hypothesis | Primary cells | Interval level |
  |---|---|---|
  | H1 | 4 | 98.75 % |
  | H2 | 8 | 99.375 % |
  | H3 | 4 | 98.75 % |
  | H4 | 2 | 97.5 % |

  Secondary and stratified results carry unadjusted 95 % intervals and are labelled exploratory. H5 makes no decision.
* **Seeds.** Headline results are rerun with three further seeds (A17), and the spread across seeds is reported.

## 11. Planned sensitivity analyses

| # | Change | Assumption | Affects |
|---|---|---|---|
| S1 | Blocks 25 km, 100 km, by state | A9, A71 | H1 to H3 |
| S2 | Hold-out 6 and 24 months | A10, A70 | H1, H2 |
| S3 | Three-state HMM; U to UC skip; Erlang UC; Student-t; Viterbi | A11, A72, A73, A76 | H2, H3 |
| S4 | Drop low-confidence labels; bracket midpoint | A12 | H1, H2 |
| S5 | Start = entry to UC (S') | A13, A77 | H2, H3 |
| S6 | Clear rule: SCL blacklist; CLD 10, 30, 50 | A5, A29, A33 | H1, H2 |
| S7 | Keep `s2_flag_bright` months | A40, A74 | H2 |
| S8 | Two-month composites | A6 | H2 |
| S9 | Site grouping 100 m and 1,000 m | A3a | H1, H3 |
| S10 | Co-location distance 100 m and 1,000 m | A3c | H2, H3 |
| S11 | Size thresholds 5 and 10 MW(p) | A1, A2 | H1, H3 |
| S12 | Late-registration threshold 14 and 62 days; exclude late registrations | A19 | H3 |
| S13 | Largest unit's dates | A78 | H3 |
| S14 | Cohort cut-off 12 and 36 months | A79 | H3 |
| S15 | Pooled emissions | A73 | H2 |
| S16 | BOCPD hazard fixed at grid middle | A75 | H2 |
| S17 | Harmonic seasonality | A8 | H2 |
| S18 | Two orbits as separate series | A7, A26 | H2 |
| S19 | Footprint conversion without year | A14 | H4 |
| S20 | No recall correction | A82 | H4 |
| S21 | Three further seeds | A17 | all |
| S22 | Detection rule 1 and 3 months | A81 | H1 |

A conclusion is called robust only if its decision (supported, inconclusive or against) is unchanged in every applicable sensitivity run (KICKOFF 6.8).

## 12. Known limitations fixed in advance
* Labels and detections read the same imagery. Only DOP snapshots and the published project dates are independent.
* The registry has no status history, so L_V is a lower bound.
* The registry frame misses sites that are built but never registered. Only the Phase 5 discovery sample can estimate how many, and only within the scanned area.
* Commitments and the construction stock differ in scope and in kind: an offer versus physical activity.
* Fold 0 holds about a fifth of the labelled sites, so wide intervals are expected and are reported as they are.

## 13. Deviations log
Each entry records the date, the section, the change, the reason, and whether any result had been seen.

| Date | Section | Change | Reason | Results seen? |
|---|---|---|---|---|
| 2026-11-18 | all | Version 1.0 frozen | initial pre-registration (task 3.1) | no |
| 2026-11-18 | 0 | File saved to disk by the orchestrator from the statistician's hand-back text, unchanged, because subagents cannot create this file; no result existed at that time | tooling restriction | no |
| 2026-11-19 | 2.1, 5 | Queue item L1-0012 (registry coordinate rounded to 1 decimal, about 6.4 km uncertainty) is replaced by L1-0411, a seeded draw (seed 20261112) from the same stratum cell, open-DOP states only, at least 2,000 m from every queue site (`results/labels/queue_round1_replacements.csv`). L1-0138 (2 decimals, about 650 m) stays in the queue and carries the `coord_coarse` flag; its handling is set in the label-mapping entry below. L1-0411 inherits the fold of its block (4.1) | the chip centre of L1-0012 cannot be tied to the site; author decision of 2026-11-19 (`docs/decisions_pending.md`, item 1) | no (`data/labels/` holds no label file) |
| 2026-11-19 | 4.1, 6.3, 7.1 | Mecklenburg-Vorpommern DOP chips stay on disk but are not used: not shown in the labelling app, not used in Track B (features, fusion emission, footprints, identity checks), and nothing derived from them is written to `results/` or `figures/`. MV is therefore not an open-DOP state; the Track B test set and the paired track comparison exclude MV targets. The guards `bo.imagery.dop.restricted_states` and `drop_restricted` stay in force. A later permission from the state would enter through a new entry | the state's DOP terms restrict external use; the author does not request permission for now; author decision of 2026-11-19 (`docs/decisions_pending.md`, item 2) | no (`data/labels/` holds no label file) |
| 2026-11-19 | 2.3, 2.4, 2.6, 5, 7.1, 7.2, 7.3 | **Label schema v3 mapping.** The app stores schema v3 (`data/labels/README.md`): per technology, clearing (`clear`), structures (`struct`) and completion (`complete`) events, each with an optional earliest/latest bracket and its own confidence, plus `before_series`, `after_series` and `not_visible`. Targets are per technology; co-located items have no shared dates. Plan terms map as `start_label` = first visible site works (the `clear` event, or the next visible event when clearing is `not_visible`), `uc_label` = `struct`, `complete_label` = `complete`. (a) **Detector target (2.4, H1):** monthly y = 1 from the **struct** onset (UC and Co months positive), primary; the **clear** onset (Cl months also positive) is a pre-registered sensitivity analysis; completion is a separate target. (b) **Brackets are unknown:** months inside an event's earliest/latest bracket are masked (interval-censored, NaN in the monthly target) and never imputed; the H2 bracket error (7.2) uses the same [earliest, latest] bracket as [a, b]; the bracket midpoint remains the plan 5 sensitivity. (c) **Label pass:** Track A targets come only from pass 1 (Sentinel only). Track B targets come from pass 2; items without a pass-2 row (use-restricted state, no chip, pass 2 not done) fall back to pass 1 and are flagged (`label_pass_used` = `pre_dop`), and the Track B results report how many targets fell back. (d) Items flagged `registry_date_exposed` (15 items, `results/labels/registry_date_exposed_queue_ids.csv`) or `coord_coarse` are **excluded from every date and lead-time metric** (H2, H3, 7.4 durations) and counted as exclusions; they are kept for presence and detection metrics (H1). Implemented by `bo.models.targets` with `onset="struct"`, `brackets="unknown"`, `track="B", label_pass="post_dop", missing_post_dop="use_pre_dop"` | the app schema differs from the 2.3 terms, which requires this entry before any evaluation; struct onset is the literal reading of 2.4; masking avoids inventing a month the labeller did not fix; exposed dates would make H2 and H3 circular; a coarse coordinate makes the chip centre and hence the dated object uncertain. Orchestrator decision of 2026-11-19 under the author's delegation (`docs/decisions_pending.md`, item 3) | no (`data/labels/` holds no label file) |
| 2026-11-19 | 4.1, 7.1, 7.2 | **Common evaluation truth.** Pass 2 (after the DOP chip was shown) is the primary evaluation truth for both tracks in the paired Track A versus Track B comparison and in every fold 0 metric; pass 1 is the sensitivity analysis. A Track A detection that the DOP contradicts counts as an error (KICKOFF 6.0). Track A training targets still come only from pass 1 (entry above). Where pass 2 is missing, the pass 1 answer is used and flagged as in that entry | KICKOFF 6.0 counts DOP-contradicted Track A detections as errors, which needs the DOP-informed answer as truth for both tracks. Orchestrator decision of 2026-11-19 under the author's delegation (`docs/decisions_pending.md`, item 4) | no (`data/labels/` holds no label file) |
| 2026-11-19 | 6.3, 6.4, 7.2, 7.3, 11 | **Timeline simulation deviations** (`results/timeline/simulation_diagnosis.md` Section 5). **P1:** the 6.4 recovery criterion becomes (a) in every gap scenario the HMM share with S and E both within 1 month is at least the Bayes-optimal posterior-median share of the same generator minus 0.10, and (b) at least 90 % at SNR 3 without gaps; the failure of the original 0.90 at SNR 2 is reported as an information limit. **P3:** BOCPD is excluded from the phase-recovery criterion and keeps its secondary roles (start S, online alert month), its S recovery reported descriptively; the data-scaled prior is not adopted. **P4:** the NPMLE check becomes (a) no bias beyond max(3 MC SE, 0.005) at every grid point over 20 seeds and (b) mean sup error at 4n at most 0.6 times that at n; SQUAREM acceleration with the fixed-point stopping rule is allowed. **P5:** every observed lead interval is clipped at its censoring or truncation bound (`bo.timeline.leadtime.lead_interval(upper_bound=)`); the shared uncertain start month of lead and bound is to be simulated before H3. **P6:** supervised MAP uses the skip and undetermined-month rules; before tuning the share of development targets that skip Cl is reported, and if it is 20 % or more of starts in a technology the U to UC skip variant (S3) is primary for that technology. **P2** is not adopted as a change: the Erlang UC variant is run as a sensitivity simulation before tuning, and becomes primary only through a separate entry. The combined-censoring NPMLE bias must be resolved before H3 | the fixed 0.90 threshold lies above what any decoder reaches with gaps at SNR 2, BOCPD detection is information-limited, and the 0.05 NPMLE tolerance was an arbitrary choice. P1, P3 and P4 change success criteria after synthetic diagnostics were seen. Orchestrator decision of 2026-11-19 under the author's delegation (`docs/decisions_pending.md`, item 5) | no for labels and real data (`data/labels/` holds no label file); synthetic simulation diagnostics had been seen |
| 2026-11-19 | 7.1 | **Detector precision floor: placeholder.** The ml-engineer proposes a precision floor for the detector from synthetic data only and pre-registers it in a further entry of this log before any label is used. This entry fixes no value | the synthetic no-signal class flagged 66 of 111 negatives (`docs/decisions_pending.md`, item 6); orchestrator decision of 2026-11-19 under the author's delegation | no (`data/labels/` holds no label file) |
| 2026-11-19 | 2.4, 7.1, 10 | **Precision floor (decision item 6), replaces the placeholder above.** theta_c maximises out-of-fold F1 on the development folds among thresholds with development precision >= 0.5 and at least 10 detections; if none qualifies the cell has no operating point. A technology-track cell is reportable on an evaluation set only if it has at least 10 detections, precision >= 0.5, and the lower bound of the block-bootstrap interval of precision minus the positive share (recomputed per replicate; level of the cell) is above 0; conditions 2 and 3 must also hold against the signal-free negatives alone (author class none or other). Recall-versus-size curves, recall by size class and the minimum detectable size of a cell that fails are written with status below_precision_floor and no detection limit is claimed. All negatives count, including those with fewer than 2 usable months (counted as unscorable true negatives); other-technology positives are negatives unless labelled co-located; author-found sites in negatives are contamination. The hard-negative set is the 60 queue items of stratum hard_negative (12 each of greenhouse, industrial yard, car park, quarry, warehouse roof), kept in every pooled metric and reported per class, primarily out of fold on the development folds, pooled on fold 0. Until the Phase 5 scan, false positives per 1,000 km2 are modelled from the random negatives as the per-chip rate over 80 m cells. | Without a floor, F1 selection on a class without signal flags almost every target, so recall is 1 at every size: synthetic PV class 66 of 111 negatives flagged, recall 1.0, precision 0.426 (`results/models/synthetic_metrics.csv`). In the simulation (`results/models/precision_floor_sim.csv`, `docs/research/precision_floor.md`) the rule reports a no-signal detector in at most 0.5 % of runs at prevalences 0.2 to 0.6, and passes a detector with AUC 0.8 in 0.845 (battery) and 0.926 (PV) of runs at the fold-0 composition. | no (`data/labels/` holds no label file) |
| 2026-11-19 | 6.0 (KICKOFF), 7.1 | **Track decision table rules.** National monitoring, per technology: Track A if it meets the H1 rule in the largest class (estimates >= 0.8, adjusted lower bounds >= 0.6) and the floor on all of fold 0; else Track B if it meets them on the fold-0 open-DOP targets; else "neither". Small sites: paired recall difference B minus A in the 1 to 5 MW(p) class on the fold-0 open-DOP targets; Track B if its lower bound is above 0 and B passes the floor, Track A if the upper bound is below 0 and A passes, otherwise Track A if it passes the floor ("no difference shown"), "neither" if both fail. Timing: paired difference of the capped start error (HMM) B minus A on the same targets; the lower track if the interval excludes 0, otherwise Track A. Capacity estimates: pending the A14 calibration in Phase 5. Runtime and quota: descriptive. | KICKOFF 6.0 asks for the table at the end of Phase 4; the rules are fixed before results so the table cannot be tuned to them. | no (`data/labels/` holds no label file) |
| 2026-11-19 | 6.4, 7.3 | **NPMLE support fix and combined check (P7).** (a) The NPMLE uses the truncation-aware support (`bo.timeline.npmle`); this is a bug fix toward the plan's own estimand, not a change of method: the old support, built from the censoring intervals only, fell short of a brute-force oracle log-likelihood by up to 1.93 (`results/timeline/diag_npmle_support_oracle.csv`). (b) The 6.4 combined check is the plan-matched `registry_mix` scenario under the P4 rules; the old combined design is kept as a reported stress test with an expected failure. (c) In H3 a truncation bound applies only to the lead the selection acts on (L_R, R <= T_x); L_C is never truncated at T_x - S, and censored observations are untruncated by construction; if an analysis holds observations that are both censored and truncated, F is reported only up to the largest censoring left end and tail quantities above it as bounds. (d) Before H3, `registry_mix` is rerun with the cohort's real bound distribution and discovered share (bounds and counts only, no site dates as model input) | the old combined design matches no planned estimand and its upper tail is not identified at the simulated n (`results/timeline/simulation_diagnosis.md` Section 6, `diag_npmle_support_summary.csv`). Orchestrator decision of 2026-11-19 under the author's delegation | no (`data/labels/` holds no label file); synthetic simulation diagnostics had been seen |
| 2026-11-19 | 6.4 | **P1 disclosure and companion criterion (amends P1 of the timeline simulation deviations entry).** The original 6.4 criterion failed at SNR 2 in every gap scenario (0.790, 0.695, 0.635, `results/timeline/simulation_checks.csv`). The P1 (a) margin of 0.10 was chosen after the gaps to the Bayes posterior median had been seen: 0.095, 0.050 and 0.075 on the registered 200 series. It covers the no-gap gap with 0.005 to spare and is a post hoc choice, not derived from a principle. Companion criterion **P1 (c)**: on 2,000 fresh test series per gap scenario (streams [SEED, 21, g, 20] and [SEED, 22, g, 20], HMM trained on 200 series), the one-sided 95 % upper bound of the paired gap must be at most 0.10. Companion to P1 (b): the Clopper-Pearson 95 % lower bound on 2,000 fresh series at SNR 3 must be at least 0.90. Both readings are reported, along with the zero-margin reading (is the HMM worse than the Bayes rule at all). The 6.4 outcome is reported as "original criterion failed; information-limited per the Bayes comparison", never as "passed". Current values (`results/timeline/review_p1_paired.csv`): P1 (a) passes; P1 (c) passes with upper bounds 0.042, 0.084 and 0.097; the zero-margin reading shows the HMM worse in every scenario (lower bounds 0.019, 0.053, 0.065); P1 (b) 0.950 and companion lower bound 0.952. The author is asked to confirm P1 and P4 explicitly in the Phase 4 report | review phase-4-prep M1: the margin read as fitted to the result | no for labels and real data (`data/labels/` holds no label file); synthetic diagnostics seen, including the gaps that set the margin; the companion rule and its streams were written in code before the fresh run, and the fresh results were seen before this entry |
| 2026-11-19 | 7.3, 7.4 | **L_C under registry selection (replaces P7 (c) of the NPMLE support fix entry; extends P7 (d)).** Registry-sampled sites are selected on R <= T_x, which truncates L_R at T_x − S and acts on L_C through the joint law of (L_R, L_C). In the joint `registry_mix` generator (A91; 20 seeds, n = 2,000, `results/timeline/review_lc_selection_summary.csv`) the former rule (univariate NPMLE of L_C without truncation) is unbiased at rho 0 and biased at rho 0.5 and 0.9: F_C is too high by up to 0.026 (10.7 MC SE) and 0.041 (17.0 SE), 14 and 17 of 17 grid points fail P4 (a), and P(L_C <= 0) is overstated by 0.013 and 0.021 against a true 0.115. **New rule:** L_C (H3 primary cells, the SD mixture and C − E in 7.4) is the L_C margin of the bivariate NPMLE of (L_R, L_C) (`bo.timeline.npmle.fit_bivariate`). Registry-sampled sites carry the truncation L_R <= T_x − S on the L_R axis; discovered sites carry none. L_C is right-censored at T_x − S for sites not commissioned by T_x. Pre-registry sites (backfilled R, excluded from L_R) enter with the L_R interval (−inf, T_x − S], equal to their truncation set. In the simulation the new rule has 0 failing grid points at every rho (|bias/SE| at the worst-bias grid point at most 1.81). L_R stays on the univariate truncation-aware NPMLE. The former univariate L_C fit is reported as a sensitivity labelled "ignores registry selection". If the product grid is too large on real data, R enters the joint fit coarsened to its calendar month, which keeps every interval valid. The P7 (d) rerun before H3 also covers the joint generator, with the cohort's bound distribution and discovered share (bounds and counts only) | review phase-4-prep M2: P7 (c) dropped the selection on L_C without evidence; the simulation shows bias whenever L_R and L_C are correlated, as they should be when R − C is short | no for labels and real data (`data/labels/` holds no label file); synthetic simulation diagnostics seen |
| 2026-11-19 | 3.5, 5, 9, 11 | **Fold-0 sensitivity scope.** Every pre-registered sensitivity that needs fold-0 results is computed inside the single fold-0 run from components frozen before fold 0 (`bo.models.sensitivities.REGISTER`, written to `phase4_sensitivity_register.csv`): refits change one factor and keep the frozen hyperparameters and window variant, theta is reselected on development out-of-fold scores (clear onset of entry 2026-11-19 (a), F5, M6 isotonic, M7/M13 other variant, M11 area-only classifier, M10 plain F1 theta, S22 with k = 1 and 3); the others score the frozen models (pass-1 truth, M9, M10 floors 0.4 and 0.6, M12 cells 40 and 160 m, M15, S4 low confidence = 1 and bracket midpoint for H1 and H2, S5 S', S11 at 5 and 10 MW(p), M4 S2-only usable months, M16 without the DOP emission, S21 seeds SEED + 1 to SEED + 3 through the bootstrap because the fits are deterministic). A sensitivity of an H1 primary cell keeps the cell's interval level. S1, S2 (with M3), S6, S7, S8, S18, F1, F2, F4, S9 and S10 need another fold file, feature table or site table; they are run on the development folds out of fold only and never touch fold 0. S3, S15, S16 and S17 must be wired before the run, which refuses while any is pending. The plan 3.5 stop rule applies to every fold-0 summary set, track and method; split and subset variants need n >= 10. The run needs `results/labels/relabel_agreement.csv` computed on the current pass-1 label store (plan 5) and marks H2 rows "limited by label noise" below 0.7 | plan 9 runs fold 0 once, so a sensitivity computed later would be a second fold-0 run; review M5, M6, M7 (`docs/reviews/phase-4-prep.md`) | no (`data/labels/` holds no label file) |
| 2026-11-19 | 7.1, 10, KICKOFF 6.0 | **Precision-floor level and DOP contradiction counting.** (a) The lift test of the precision floor and the largest-class intervals use the level of the cell, 98.75 % for the four H1 primary cells (Track A on all of fold 0, Track B on the fold-0 open-DOP targets) and 95 % otherwise, from one function (`design.cell_level`). The 2026-11-19 floor entry quoted 0.845 and 0.926 from the plain-theta column; the registered rule (floor-constrained theta) passes a detector with AUC 0.8 in 0.866 (battery) and 0.935 (PV) of runs at 95 % (`results/models/precision_floor_sim.csv`, `p_report_rule_with_dev_floor`) and in 0.846 and 0.894 at 98.75 %, with no-signal reporting at most 0.002 (`results/models/precision_floor_sim_h1_level.csv`). (b) The primary source of a DOP contradiction of a Track A detection (KICKOFF 6.0, assumption M9) is the author's pass-2 answer: `dop_identity` = contradicts and pass-2 truth 0 for the technology over H; the Track B classifier at 0.3, 0.5 and 0.7 is the sensitivity. A contradiction overrides the truth of the target, so a contradicted detection counts as one false positive, never as a true positive and not also as a false negative. Reported on pass-2 and pass-1 truth | the code ran the floor at 95 % for every cell; the earlier contradiction used a detected quantity as truth and counted one error twice (review B2, M8, m1) | no (`data/labels/` holds no label file); synthetic floor simulation at 98.75 % seen |
| 2026-11-19 | 4.1, 7.1, 12, KICKOFF 6.0 | **Track B evidence that shares the DOP with the truth.** The primary evaluation truth (pass 2) was made after the author saw the DOP chip that the Track B classifier reads, and the classifier is trained on pass-2 targets, so the paired comparison is not independent of the Track B input and can favour Track B. The paired Track B minus Track A difference and every decision-table rule are therefore also reported on the pass-1 truth, next to the primary; a decision is called robust to this only if both truths give it. Secondary pre-registered comparison: the fold-0 open-DOP targets with at least one usable dated DOP flight up to 2026-10 (`fold0_open_dop__with_dop_flight`), with the number of targets with and without a flight per evaluation set and per state (`phase4_dop_coverage.csv`); M15 restricts it further to published flight dates | open-DOP states without a dated flight (Baden-Württemberg, Brandenburg, Schleswig-Holstein, Berlin, Bremen in `dop_chips_queue_round1_view.parquet`) give Track B an empty slot and dilute the comparison (review M3, M4) | no (`data/labels/` holds no label file) |
| 2026-11-19 | KICKOFF 6.0, 7.1 | **Decision-table branches outside the registered rule.** Small sites: if the paired interval shows no difference, Track A fails the floor and Track B passes it, the table reads "Track B (Track A below floor)"; if the paired interval cannot be estimated (n < 10 or fewer than 2 blocks), it reads "inconclusive (paired interval not estimable)". National monitoring: a largest-class interval that cannot be estimated gives "inconclusive (no interval)", never "not supported"; an existing adjusted upper bound below 0.8 gives "evidence against" (plan 7.1). Timing: no estimable interval gives "inconclusive" | the registered rule did not cover these cases (review m5) | no (`data/labels/` holds no label file) |
| 2026-11-19 | 7.6 | **Price cap date.** The cap change of 7.6 is dated by delivery day 2022-05-11 (trading day 2022-05-10), as in MK4 and `bo.market`; months the price series covers only in part (first and current month) are flagged and left out of the association, and a pre-registered control with a missing month stops the fit | the plan named the trading day and the code the delivery day; both agree with `docs/research/market_data.md` fact 32 (review m10) | no (no association has been fitted; the controls are not downloaded) |
| 2026-11-20 | 6.2, 6.3, 6.1, 11 | **Timeline sensitivity variants S3, S15, S16, S17.** Each is a one-factor refit of the frozen primary timeline (frozen features, development sites and months, supervised MAP), computed inside the single fold-0 run (`bo.timeline.variants`). S3: (i) three states U, D, Co with D = Cl and UC merged, exit prior Beta(1, 8), S = entry to D, S' not reported, Track B DOP probability of D = 1/3 Cl + 2/3 UC; (ii) U to UC skip with share q at its Beta(1, 1) posterior mean; (iii) Erlang UC with three tied sub-states, exit priors Beta(1, 1) each (mean total 6 months, minimum 3), labelled UC shorter than 3 months bridged as in `hmm.split_labels`; (iv) Student-t emissions with 4 df, A73 priors, ECM; (v) Viterbi decoding of the primary model. S15: emissions fitted on the development sites of both technologies with the own technology's features and a pooled standardiser, transitions and initial distribution from the own technology. S16: BOCPD lambda fixed at the geometric grid midpoint 24 sqrt(2) = 33.94 months, beta0, lag and tau retuned on the development folds by J over their 27-point grid. S17: year-over-year features replaced by their levels and every feature deseasonalised by a first-order annual harmonic fitted per technology on labelled-U development months up to the fitting end. S3 reports the HMM, S16 BOCPD, S15 and S17 both | plan Section 11 names these sensitivities without fixing their rules; the grid {12, 24, 48, 96} has no middle value and is symmetric in log lambda | no for labels and real data (`data/labels/` holds no label file); synthetic software check seen (`results/timeline/sensitivity_variants_synthetic.csv`) |
| 2026-11-20 | 4.1, 4.2, 11 | **Development-only sensitivity protocol.** S1 (blocks 25 km, 100 km, by state), S2 with M3 (hold-out 6 and 24 months), S6, S7, S8, S18, F1, F2, F4, S9 and S10 run in `bo.models.devsens` on development folds 1 to 4 only. Every fold-0 site of `blocks_v1` is removed from every input before targets are built. S1 re-blocks the development sites with the primary 2 km clusters kept atomic and balances them over four folds by the primary rule. Each variant changes one factor. It keeps the development-choice hyperparameters, window variant and timeline configuration (M23). theta of each development fold is selected under the precision floor on the other folds' out-of-fold scores. S2 fits up to DEV_END minus h and scores the h months ending DEV_END against the same protocol at 12 months (M26). S9 and S10 re-score the reference models with registry sites rebuilt at 100 m and 1,000 m (M25). Intervals and paired variant-minus-reference deltas use the block bootstrap over the primary 50 km blocks at 95 %. A variant whose input table does not exist is reported as `input_missing` | plan 9 runs fold 0 once, so these sensitivities cannot use it (entry "Fold-0 sensitivity scope") | no (`data/labels/` holds no label file) |
| 2026-11-20 | 5 | **Blind-relabel agreement: minimum and open definitions.** (a) The agreement is computed only with at least 30 blind pairs (10 % of the 300 round 1 sites, plan 5); below that `make relabel-agreement` refuses and writes nothing. The plan 10 rule of no interval below n = 10 stays separate and applies per row. (b) Two equal special values (`before_series`, `after_series`, `not_visible`) count as identical and as within 1 month. (c) A dated month against a special value counts as a disagreement; the median absolute difference and the bracket overlap use dated pairs only, and a bracket is [earliest, latest], a point if none was set. (d) Presence kappa leaves out pairs where either answer is `unsure`; the six-way class kappa keeps them. (e) The linearly weighted phase kappa runs over the months spanned by the labelled months of the pair, padded by one month on each side, and skips months undetermined in either answer. `start_label` is the clear month, or the next visible event when clearing is `not_visible` (entry of 2026-11-19) | the plan gives no minimum number of pairs and does not say how special values, unsure answers and the phase window enter the agreement | no (`data/labels/` holds no label file) |
| 2026-11-20 | 4.1, 12, KICKOFF 6.0 | **Correction: DOP dates of Berlin and Bremen.** The row of 2026-11-19 "Track B evidence that shares the DOP with the truth" lists Berlin and Bremen among open-DOP states without a dated flight. That is wrong. Their 11 queue chips (Berlin 6, Bremen 5) carry a year edition (2024 and 2023; `dop_chips_queue_round1_view.parquet`, `date_type` = year_edition). Corrected rule: a year-only edition gives no flight month. `dopclf.flight_month` reads only the flight date and the production date. These chips therefore never enter the Track B slot or the DOP emission, and their targets count as without a usable dated flight in `phase4_dop_coverage.csv` and `fold0_open_dop__with_dop_flight`. Of the states the earlier row named, Baden-Württemberg, Brandenburg and Schleswig-Holstein have no date at all; Berlin and Bremen have a year edition only. The exclusion is the registered rule. No month rule for year editions is run | the earlier row misstated the coverage (review r2 n4) | no (`data/labels/` holds no label file) |
| 2026-11-20 | 7.1, 10 | **Correction: precision-floor simulation at B = 2,000.** The rows of 2026-11-19 "Precision floor" and "Precision-floor level and DOP contradiction counting" quote a simulation with B = 500. Rerun with the B of the real run (2,000), at AUC 0.8 and the design prevalence: the registered rule (floor-constrained theta) reports in 0.860 (battery) and 0.928 (PV) of runs at 95 % and in 0.832 and 0.903 at 98.75 %; the plain-theta rule in 0.848 and 0.923 at 95 %; a no-signal detector in at most 0.001 at the design prevalence and at most 0.007 in any prevalence cell (`results/models/precision_floor_sim.csv`, `results/models/precision_floor_sim_h1_level.csv`). The rule is unchanged | the probabilities depend on bootstrap tail quantiles (review r2 n10) | synthetic simulation only, seen before logging |
| 2026-11-20 | 5, 9 | **Relabel minimum, single-run log, rehearsal and recovery.** (a) The Phase 4 gate refuses a relabel agreement table built with fewer than 30 blind pairs or with a lower minimum (`relabel_agreement.MIN_BLIND_PAIRS`). (b) Fold 0 is scored on the real labels only in the registered run. Any label store that shares a label id with `data/labels` counts as the real store. (c) Every attempt is appended to `results/timeline/fold0_runs.csv`: started, freeze written, fold-0 scoring, then completed, stopped, refused or failed. (d) Before the real run, the whole code path is rehearsed on the real labels without fold 0, with development fold 4 standing in, under `data/processed/models/rehearsal/`. (e) Recovery after a failed attempt: the freeze is renamed, never deleted, and a recovery row with the reason is logged. If fold 0 had been scored, the next run is a second fold-0 evaluation and is reported as such in a new Section 13 row. (f) The M9 contradiction sensitivity is judged on the pass-1 truth against the pass-1 primary. On the pass-2 truth the author-sourced variant is identical to the primary by construction. (g) A KICKOFF 6.0 decision counts as robust to the shared DOP only where `robust_to_shared_dop` is true | review r2 n1, n2, n5, n11 | no (`data/labels/` holds no label file) |
| 2026-11-20 | 5, 9 | **Run log scope and recovery after a hard kill.** Amends (c) to (e) of the row "Relabel minimum, single-run log, rehearsal and recovery". (c) The run log records every attempt on the real labels: the real store, any store sharing a label id or a label answer with it, and the rehearsal. That includes attempts refused before they start (guard, settings, location, existing freeze, gate). Dry runs on other labels are not logged there. (d) A rehearsal appends `rehearsal` rows to `results/timeline/fold0_runs.csv`. These rows are its only write under `results/`. (e) Recovery also covers an attempt without a terminal event (hard kill after the freeze), but only with the explicit `--unterminated` flag, after the operator has made sure no run is alive. The freeze is renamed, never deleted. The logged row names the attempt as unterminated, and the fold-0 disclosure rule is unchanged. The rows in `results/timeline/fold0_runs_test_artefacts_2026-11-20.csv` were written by the test suite before any label existed (7 attempts, all `refused`, empty-store labels hash). They are not attempts of the registered run | review r3 n12, n14, n16, n17 | no (`data/labels/` holds no label file) |
| 2026-11-20 | 2.1, 4.1, 5, 9, KICKOFF 7 (Phase 3) | **Model-assisted labels for the development folds; author labels for fold 0.** The author decided on 2026-11-20 not to label all 300 or more queue items. (a) **Fold 0 (82 queue items, `blocks_v1`)** is labelled by the author in the app, pass 1 and pass 2, as before. Every fold-0 metric, the paired track comparison, H1 to H3 and the KICKOFF 6.0 table use author labels only. (b) **Development folds 1 to 4 (328 items)** are labelled by a model labeller (`labeller_id` = `ai_v1`, `label_source` = `model`). It is a separate agent that sees only the same blind chip panels the app shows, pass 1 Sentinel only and pass 2 with the DOP. It never sees registry fields, the signature document, `results/` or the author's labels. These labels are training and tuning targets only. They are never evaluation truth, and every result built on them says so. (c) **Agreement:** the model labeller also labels the 82 fold-0 items, blind to the author's answers, after the author has finished them or independently of them. Agreement between model and author on fold 0 is reported per technology and event (the `relabel_agreement` metrics). The model's fold-0 labels never enter any fit or any threshold. (d) **Self-consistency:** the author's blind relabel share rises to 0.25 of fold-0 items. The Phase 3 consistency gate becomes: at least 30 model-versus-author pairs on fold 0, and the author's self-relabel agreement reported with its n (no minimum, wide intervals stated). (e) **Sensitivity:** H1 and H2 are also reported with the training labels restricted to items whose model confidence is high. (f) KICKOFF Phase 3 asks for 300 author-labelled sites. This entry is a deviation from that, at the author's decision. The write-up states it in the limitations | author's time; fold-0 truth stays human, so every evaluation keeps its meaning; training-label noise lowers performance but cannot inflate the evaluation, and its size is measured on fold 0 | no (`data/labels/` holds no label file) |
| 2026-11-23 | 5, 9 | **Model labeller ai_v2 replaces ai_v1 (amends the entry "Model-assisted labels for the development folds; author labels for fold 0").** The model labeller `ai_v1` (pilot of 5 items, 10 rows) is retired, because its cost per item exhausted the weekly usage limit after about 14 items. Its rows stay in the store as model rows and are never selected (`bo.models.label_sources.RETIRED_MODEL_LABELLERS`). All development-fold training labels and all model fold-0 labels for the agreement come from `ai_v2`: the same blindness rules and answer schema, a smaller model (Claude Sonnet), and per item only three pass-1 images (`s2_true.png`, `s2_true_zoom.png`, `s1_vv.png`) plus the pass-2 `dop.png`. `ai_v2` relabels the 5 pilot items. The measured model-versus-author agreement on fold 0 applies to `ai_v2` only | usage cost; nothing was evaluated, and the author decided on 2026-11-23 | no (`data/labels/` holds 10 `ai_v1` pilot rows and no author label) |
| 2026-11-24 | 4.1, 5, 6.3, KICKOFF 6.0 | **Blank DOP chips count as no DOP.** A DOP chip is usable only if `bo.labelling.chipview.dop_usable` is true. That is the one definition shared by the app, the panel exporter and Phase 4. An item whose chip is not usable is treated as an item without a DOP. (a) The Phase 4 gate requires pass 2 only where the chip is usable. (b) Pass-2 rows of any labeller for such an item are ignored when labels are read; the store is append-only and keeps them. Track B targets and the evaluation truth fall back to pass 1, flagged `pre_dop`, and the item carries no DOP identity answer. (c) The chip enters neither the Track B DOP slot nor the DOP emission. (d) `phase4_trackb_label_pass.csv` counts, for fold 0 and the development folds, the items using pass 2, the pass-1 fallbacks and the ignored pass-2 rows. At the time of writing the labelling side reports 5 unusable chips of 391 (L1-0193, L1-0195, L1-0401, L1-0406, L1-0143) | a blank chip shows nothing, so a pass-2 answer given on it carries no DOP information and must not count as DOP-informed truth | no (no fold-0 metric computed) |
| 2026-11-30 | 0, 8 | **Planning quantity type for cost projections.** The scan planner (`src/bo/imagery/scan_plan.py`) labels its tile and cost projection table `quantity_type = "planning"` (`results/imagery/scan_national_plan.csv`, written only with `--write`). Section 0's taxonomy (observed, detected, modelled) covers analysis quantities; cost and design projections are not analysis quantities and are labelled "planning": measured anchors parsed from a committed file (named in the table's source column) scaled linearly to a planning grid, never evaluated against a decision threshold, and never a detection or capacity estimate. Earlier cost tables in `results/imagery/` (for example `chip_cost_projection.csv`, `sentinelhub_cost_estimate.csv`) carry no quantity type and keep their headers; the planner extends the labelling convention. The cell choices (10, 20, 50 km, default 20 km), the caps and the cost-model provenance are registered as SP1 to SP3 in `docs/assumptions.md` Part 16 | the planner is the first stage that writes a `quantity_type` column on a non-analysis table, and Section 0 was written before it existed | no for labels and real data; the planner's planning projections (the 2026-11-30 national demo) had been seen before this entry, no analysis result had |
| 2026-11-30 | 8 | **Scan tile centres in results/.** `results/imagery/scan_national_plan.csv` carries `centroid_x_m` and `centroid_y_m`: centres of the transparent square candidate grid that KICKOFF 6.3 Task B itself asks to define, in EPSG:3035. They are never centroids of anything inside a tile and never site or registry coordinates, and nothing in the table is derived from Mecklenburg-Vorpommern orthophotos. Section 8's "results/ contains no coordinates" is read as site and registry coordinates; grid cell centres are the definition of the candidate areas and carry no site identity | plan Section 8 was written before a scan planner existed; without this entry a later audit must re-derive the distinction (review phase-5-prep m8) | no for labels and real data; no scan has run and no plan table was written at the time of this entry |
| 2026-12-03 | 2.1, 4.1, 5, 9 | **One author under two labeller ids; restricted states never need pass 2.** (a) The author labelled the first two fold-0 items (L1-0004, L1-0015) under the id `AI` on 2026-12-02, including pass 2, and all 82 fold-0 items under the id `author` on 2026-12-03. Both ids are the author (author statement of 2026-12-03). `data/labels/labeller_aliases.csv` maps `AI` to `author`; `bo.labelling.labels.read_all_rows` applies it, and the label file keeps the ids as written. Only author ids may be aliased. (b) For the two items with a first-pass row under both ids, the earlier row (2026-12-02) stays the label and its pass 2 the pass-2 answer; the later row is read as a blind relabel with `relabel_after_dop_seen = true`, because the author had seen the DOP chip of both items the day before. These two pairs are therefore not Sentinel-only repeats and enter the self-consistency analysis only in the DOP-exposed stratum. (c) No blind relabel was scheduled in the 2026-12-03 session, because the app draws relabels from items already labelled under the current id when the session starts, and the `author` id had none. The relabel session follows with `relabel_fraction = 0.25` as registered. (d) Amends the entry of 2026-11-24: `bo.labelling.chipview.dop_usable` is also false for a use-restricted state (Mecklenburg-Vorpommern), which the app already excluded through `dop_status`. The Phase 4 gate and the progress counter required pass 2 for 27 restricted items (4 in fold 0) that the app never offered; with the amendment the gate requires pass 2 for 71 fold-0 items, all present. No model or author pass-2 row exists on a restricted item, so no analysis input changes | the gate refused with two author ids; the counter and the gate disagreed with the app on restricted states | labels seen: only counts and the ids, timestamps and relabel flags of the two duplicated items; no answer was read |
| 2026-12-03 | 2.1, 4.1, 5, 9, 11 | **Model labeller ai_v3 (stronger model) replaces ai_v2; pre-registered before any ai_v3 label exists (amends the entries of 2026-11-20 and 2026-11-23).** (a) **Why.** The Phase 4 rehearsal on development folds (fold 0 untouched, `results/timeline/fold0_runs.csv` holds rehearsal rows only) showed that the ai_v2 development labels hold 17 battery items of 328 and 14 dated battery construction starts, below the 40 that the timeline training base requires, and no high-confidence battery label in Track A. The pre-registered model-versus-author agreement on fold 0 (`results/labels/model_author_agreement.csv`) showed class agreement 0.49 (kappa 0.33). Results seen: that agreement table, the class counts of both labellers on fold 0, and the development label counts; no detector, timeline or lead-time result on any fold. (b) **What.** A new model labeller `ai_v3` labels all 410 queue items, pass 1 and pass 2, under the ai_v2 protocol unchanged except for the model: the same blind panels, the same three pass-1 images (`s2_true.png`, `s2_true_zoom.png`, `s1_vv.png`) and the pass-2 `dop.png`, the same briefs with the id changed, the same batches (`v2_batch_00` to `v2_batch_20`), pass 1 and pass 2 in separate runs, written through `bo.labelling.model_labels`. Model: the strongest available Claude model (Opus class) in place of Sonnet. (c) **Unconditional replacement.** `ai_v3` becomes `MODEL_LABELLER` for the development training labels and for the fold-0 agreement whatever its agreement with the author turns out to be; the choice is not revisited after the agreement is seen, so fold 0 never selects training labels. `ai_v2` is retired to `RETIRED_MODEL_LABELLERS`, and Phase 4 reports one sensitivity with ai_v2 training labels. (d) **Cost stop.** A pilot batch (`v2_batch_00`, pass 1) measures usage first; if the full run would exceed the author's free usage, it stops and the author decides. If ai_v3 cannot be completed, Phase 4 runs on ai_v2 as registered before this entry and this entry is reported as abandoned. (e) The timeline training-base minimum of 40 dated starts is unchanged; if ai_v3 labels also fall short, battery timelines are reported as not estimable. (f) Rehearsal fixes of 2026-12-03, no analysis change: items without any target row (a model label `unsure`) are dropped before the fold check in `phase4._join`; a sensitivity refit whose development training rows hold one class is recorded in `phase4_sensitivity_not_estimable.csv` and never filled in | the ai_v2 training labels cannot support the battery analyses; the author chose on 2026-12-03 to relabel with a stronger model labeller | see (a) |
| 2026-12-03 | 4.3, 11 | **How (c) and (e) of the ai_v3 entry are applied, written before any ai_v3 label or fold-0 result.** (e) follows plan 4.3: when the training base of 40 dated starts and completions is not met, the timeline is first fitted spatial-only (branch 3), as before. Only if even that gives no finite tuning objective is the timeline of that track and technology recorded as not estimable (`phase4_timeline_not_estimable.csv`); nothing is filled in, and the run continues for the others. (c) The sensitivity `train_ai_v2` refits each detector with the primary configuration on the ai_v2 development labels (restricted to the primary population, same folds), selects its threshold on development folds only, is frozen with the other components and is scored once on fold 0 against the author truth. It is skipped while `MODEL_LABELLER` equals ai_v2, and it is recorded as not estimable where the ai_v2 rows are incomplete. The orthophoto usability verdict of every queue item is stored in `data/processed/labels/dop_usable_queue_round1.csv`, computed from the chips on the author's machine, so that a machine without the chips gives the same answers | the runbook moves the ai_v3 labelling and the single run to a collaborator's machine | no |
| 2026-12-04 | 5, 9 | **Model of the labeller ai_v3 (amends (b) of the ai_v3 entry of 2026-12-03).** ai_v3 is run with GLM 5.3 (B300) (provider unibwm_ai_forge, model id glm-5.3-nvfp4), for all 410 items, pass 1 and pass 2, on the collaborator's machine: one inherited model for every batch agent and both passes. Models of the Opus class named in (b) are not available on that machine; the runbook of 2026-12-03 permits any capable model, provided it is recorded before the first label, and this row is that record. Everything else in (b) is unchanged. Written before any ai_v3 label exists | the labelling runs on the collaborator's machine | no |
| 2026-12-04 | 3.5 | **Minimum count for the plan 3.5 stop rule (amends the entry of 2026-11-19, "Fold-0 sensitivity scope").** The stop rule (start MdAE 0 with at least 90 % exact; recall 1.0 in the 1 to 5 MW class) now fires only on a fold-0 set, track and method with n >= 10 targets, pooled sets included. A perfect score on fewer than 10 targets is reported in `phase4_meta.json` as `stop_rule_small_n`, flagged as small-sample in the report, and does not stop the run. Decided by the author before any ai_v3 label or fold-0 result; the dry rehearsals on the stand-in development fold fired the rule on about 2 dated battery starts and on 6 PV sites | a perfect score on 2 to 6 targets is likely by chance and carries no evidence of leakage; with about 2 dated battery starts per fold the rule as written would stop the single run on noise | no |
| 2026-12-09 | 5, 9 | **Model of the labeller ai_v3 (amends (b) of the ai_v3 entry of 2026-12-03; supersedes the model row of 2026-12-04).** ai_v3 is run with GLM 5.3 Flash (B300) (provider unibwm_ai_forge, model id glm-5.3-flash-nvfp4), for all 410 items, pass 1 and pass 2, on the collaborator's machine: one model for every batch agent and both passes, under the ai_v2 protocol unchanged otherwise (the same blind panels, the same three pass-1 images `s2_true.png`, `s2_true_zoom.png`, `s1_vv.png` and the pass-2 `dop.png`, the same briefs and batches, written through `bo.labelling.model_labels`). The GLM 5.3 row of 2026-12-04 produced no valid label on that machine, because that model harness passes no images (STATUS row R.14); its answers stay invalid and are never ingested. Before this row, the vision capability of glm-5.3-flash-nvfp4 was verified on one panel by a structural test whose answers (12 tile columns and 12 rows, the fully empty Sentinel-2 years 2015 and 2016, four exact no-data months of 2021-12, 2023-10, 2024-02 and 2025-01, the magenta crosshair of the zoom sheet) match the feature table of the same store; no queue item was labelled by that test and no answer of it entered any file. Everything else in (b) is unchanged. Written before any valid ai_v3 label exists | the recorded model of 2026-12-04 cannot see images on the collaborator's machine and the machine owner named this vision-capable model of the same provider on 2026-12-09 | no |
| 2026-12-09 | 2.4, 7.1, 9, 11 | **Detector components that cannot be fitted on the development labels are recorded as not estimable (extends (f) of the ai_v3 entry of 2026-12-03 to the primary choice and the calibration split).** A detector component (the primary choice of `develop_track`, a sensitivity refit, or a development-sensitivity arm) whose fit raises the one-class condition at any level (the technology's training rows, an inner tuning split, or an inner calibration split of the Platt calibration by spatial block) is recorded with its reason (`phase4_detector_not_estimable.csv` for the primary choice, `phase4_sensitivity_not_estimable.csv` for refits, `devsens_not_estimable.csv` in the development sensitivities) and never filled in; the run continues with the other technologies, the affected H1, H2 and H3 cells of that technology are reported as not estimable, and the paired track comparison and the KICKOFF 6.0 decision table follow their registered not-estimable branches (entry of 2026-11-19, "Decision-table branches outside the registered rule"). Written after the ai_v3 labels existed and the first `make dev-sensitivities` attempt on them crashed on exactly this condition, before any detector, timeline or fold-0 result on the ai_v3 labels was produced or inspected | ai_v3 holds few battery positives on the development folds (class agreement 0.079, STATUS row R.30); the registered run must record a component the data cannot support, not die on it | no (the crash message of the failed attempt is the only thing seen; the attempt wrote no output file) |
| 2026-12-10 | 7.2, 10 | **Paired timeline comparisons run on the common targets and count the one-sided ones (amends the review m6 guard of the L.9 fix).** The paired capped-error differences (BOCPD minus HMM per track, and Track B minus Track A on the open-DOP targets) are computed on the targets both sides hold; targets that only one side holds are counted in `n_only_first` and `n_only_second` and appear in no pair, exactly like the detector's paired comparison (`paired_delta`). The leakage guard of 2026-12-03 (L.9) applies to the decoded population (every site of the fold table is decoded in both tracks); a target dropped from one side's error table by plan 7.2's registered series-bounds rule (the bracket lies outside that side's series, which can differ with the features and the Track B DOP slot) is a data outcome, not a construction error, and is counted. Written after the rehearsal raised the guard on exactly this condition (3 targets) and before the rerun; the crashed attempt wrote no output | the ai_v3 brackets put more events outside one track's series than the other's; the guard as written stops the registered run on a data outcome | no (the guard message of the failed attempt is the only thing seen) |
| 2026-12-10 | 2.5, 7.3, 7.4, 9, 10, 11 | **How plan step 6 (registry join and H3) is executed, written before it runs (the author delegated the go for step 6 on 2026-12-10).** (a) **Primary start.** H3's primary detected start is the Track A (Sentinel-only) HMM posterior median S of the frozen primary timeline, refitted on the development folds exactly as the single run fitted it (the freeze is the authority; the refit is deterministic). The plan names no track for H3; Track A is the national track, needs no orthophoto so the whole frame qualifies, and the run's KICKOFF 6.0 timing row reads Track A for both technologies (battery significantly better, PV no difference shown). Track B enters as a sensitivity cell. (b) **Frame.** The plan 7.3 frame (the queue's registry sites plus every in-scope site with a chip store) is, on this machine, the queue items of the strata positive_battery, positive_pv and pilot (the queue covers every in-scope registry site that has a chip store here); negatives carry no registry dates. Exclusions per plan 7.3 and the registered label mapping: co-located targets (reported separately), registry_date_exposed and coord_coarse (excluded from every date metric, counted), no detected start, start before the series, no registry dates. (c) **Start uncertainty.** The bootstrap draws every S from its smoothed event CDF P(S <= t) (the same object the median estimate uses), one month per site per replicate; the block bootstrap resamples the queue's 50 km blocks with replacement, B = 2,000, seed `bo.paths.SEED`. (d) **Month-scale shares.** With the plan 2.5 discretisation, "zero" (same calendar month) is the lead interval [0, 1) months: P(L<0) = F(0-), P(L=0) = F(1-) - F(0-), P(L>0) = 1 - F(1-), each from the NPMLE CDF midpoint. (e) **T_x** is 2026-11 (the export month), so the primary cohort keeps v = T_x - S at 24 months or more and L_C of sites still "In Planung" is right-censored at v. (f) **Intervals.** The four primary cells (technology x {L_R, L_C}) carry the plan 10 Bonferroni level 98.75 % alongside plain 95 %; the decision rule uses the adjusted bounds. (g) The step also writes the plan 7.4 duration outputs (D = E - S, interval and right censored, NPMLE with log-normal and gamma fits on D >= 1 by technology and size class, P(D <= k) at 12, 18, 24, 36, stall share, C - E) and the SC9 tables `site_state_posteriors.parquet` (p_construction = P(z in {Cl, UC}), capacity and state from the registry, block_id from the split table) and `pipeline_sites.parquet` (start_month = the Track A posterior median S) from the Track A frozen timeline; `discovered_unmatched_areas.parquet` is written empty (no scan has run). Results seen before this entry: none of step 6; the step 5 outputs and their review were seen and are cited above | plan 2.5 defines the leads but names no track for step 6; the owner of the machine delegated the go for step 6 on 2026-12-10 and the single run's timing row is the registered basis for Track A | no (step 6 has not run) |
| 2026-12-10 | 7.4, 7.5, 9, 10, 11 | **How the scenario stage runs on the step 6 outputs (honest late registration: the repairs below were made one by one while the stage refused the step 6 outputs, and the tables of the first complete run were read before this entry was written; no report, figure or website text has used them yet).** (a) **Duration and C minus E lag inputs carry no co-located exclusion.** Plan 7.4 and 7.5 name none (only H2 and H3 carry it); the step 6 run had applied it to the duration cells and recorded them as not estimable (STATUS R.36). Without it the eight duration cells hold 91 battery and 76 PV pipeline sites (their sum is the 167 pipeline sites). (b) **The cell minimum for the plan 7.4 duration and lag draws is 3 sites** (the H3 lead cells keep the registered minimum of 5): the scenario stage needs a draw for every technology and size class cell the pipeline holds, and PV >=100 holds 4 sites; the summary table reports n per cell so the thin cell stays visible. (c) **C minus E lag draws are clipped at 0 inside the producer** (the draw schema requires non-negative months; a negative C minus E interval is a data outcome of the bounds, and 171 of the first 400 draws were affected; the unclipped step 6 outputs stay untouched). (d) **Lag cells with fewer than 3 interval observations draw from the technology pooled C minus E sample** (58 battery, 66 PV sites); every filled cell is named in the producer log, so the pooled fill is visible, not silent. (e) **Battery recall curve.** The battery detector is not estimable (the registered run records it), so the battery stock is not recall-corrected: the stage's battery curve is the placeholder recall 1.0 with interval [0.001, 1] (the schema refuses lo = 0), status "uncorrected (detector not estimable)", so the battery band carries the full recall uncertainty and its median no correction. (f) **PV sites carry usable_kwh 0 in the state posteriors** (PV has no storage energy; 0, never NaN). The A14 calibration table (46 pilot v0 sites, 18 battery and 28 PV, commissioning years 2018 to 2026 from the pilot's commissioned timestamps) is the registered calibration input | the scenario stage had never run on real inputs; its schema guards refused seven defects of the step 6 outputs one by one and completed only after the last repair, each repair a separate commit (77a6f81, d0fe9a3, 39e9400, b3d4ea9, 62a1df2, 627de36, b036330, ded2f2b) | yes, stated plainly: the step 6 outputs (R.36) and the first complete scenario tables (results/scenarios/, read after the seventh repair) were seen before this entry was written; the entry follows in the same session, before any report, figure or website text uses them |
| 2026-12-11 | 14 (new) | D8 section appended: deep learning comparison table on development folds 1 to 4 | task D8 of `docs/dl_plan.md`; written before any D8 part was trained or scored | no D8 result; the D5, D6 and D6b development results (`results/dl/d5_*`, `d6_*`, `d6b_*`) were known when this entry was written |
| 2026-12-12 | 17.3, 17.5 (PV track) | **DV-PV1: the Task A stop rule fired; how the PV track continues (author go 2026-12-12).** (a) **Stop recorded.** `summarise` stopped on the 17.3 rule: SC, PT and GBt reach run-mean AP >= 0.99 on the primary population (`results/dl/pv_meta.json`). The leakage audit (`docs/reviews/pv-leakage-audit.md`) found no leakage and no fetch artefact; the population is easy (PV1 class A positives) and site context separates confusers before any PV is built. No confirmatory Task A reading is made: `taskA_sc_works` and `taskA_sc_minus_gbt` are recorded as "not read (stop rule fired)" with p = 1. (b) **Task A tables, exploratory.** `bo.dl.pv_dev` (new module; `bo.dl.pv` and every frozen file unchanged) writes the 17.3 metrics from the existing parts, labelled exploratory because pooled results were seen, by source (queue, pool, PV1), pooled, by capacity class and by negative category, with AUC and AP lift over the positive share added. The 1 to 5 MW class is the headline Task A stratum. The stop flags are kept in every table. (c) **Task B unchanged.** decode, lead and the H3 lead readings run exactly as 17.4; no Task B or lead result has been seen. Holm keeps the family of four (17.3) with both Task A p set to 1, so the lead readings are adjusted as pre-registered (conservative). `bo.dl.pv_dev readings` writes `pv_primary_readings.csv` with the 17.3 functions `holm` and `reading_lead`. (d) **Fold 0 (17.5), changed before any fold-0 data exists.** The AP stop is evaluated within queue rows and within queue plus pool only; on the pooled population it is replaced by AUC >= 0.995 or AP lift >= 0.99 of the distance to 1 (AP - share >= 0.99 (1 - share)); all other 17.5 rules stand; the fold-0 run still needs a separate author go. (e) **Planned, not run now.** Context-matched negatives: farmland within 1 to 5 km of existing parks, drawn from development blocks only, fetched after the Earth Engine reset on 2027-01-01 inside the free quota; they need their own entry before any model sees them. | Stop fired at the summary step; leakage audit before this entry | Task A pooled run means and the audit tables seen; Task B and lead not seen |
| 2026-12-12 | 17.3, 17.4, 17.5 (PV track) | **DV-PV1b: amends DV-PV1 after its review (`docs/reviews/pv-dv1.md`), written before any Task B or lead result was opened.** (M1, M2) **Part (d) of DV-PV1 is withdrawn.** The fold-0 rules of 17.5 stand word for word, including the AP >= 0.99 stop on each 17.5 population (primary fold-0 queue; secondary fold-0 PV1 sample). If a stop fires on fold 0, a leakage audit is mandatory before any fold-0 number is reported, and the fold-0 Task A result is reported as exploratory; fold-0 Task B is not affected. (M3) **Added post-hoc checks for Task B, exploratory, labelled as added after the audit.** (i) False detections: share of development Task A negatives (by category) and of registry-planned sites with a decoded PV month, from the frozen detections (`data/processed/dl/pv_taskb_detections.parquet`), SC, tau 0.5. (ii) Every lead reading is printed with the caveat that pre-construction site context separates PV sites from confusers (audit I2, AUC 0.944) and can pull D earlier, which biases L_R and L_C upward. Neither check changes the 17.4 reading rules. (M4) **Timing, stated plainly.** `decode` ran at 10:53 on 2026-12-12, 32 s after DV-PV1 and before its review; `lead` followed. Both are fully specified by 17.4 and frozen by hash; no Task B output was opened before this entry. (minor) Holm in DV-PV1 (c) is "at least as conservative as pre-registered" (lead p multiplied by up to 4 and 3). The 1 to 5 MW headline stratum was chosen after the audit and is exploratory. The audit's simple baselines (last-12-month Sentinel-1 VV median alone; five-feature logistic regression) are added to the exploratory Task A tables. Part (e) negatives additionally: exclude any site with mapped or registry PV within 300 m, keep 5 km from every fold-0 candidate, score out of fold only. | Review of DV-PV1 | Task A pooled run means and audit tables seen; Task B and lead not opened |
| 2026-12-12 | 17.4 (PV track, lead step) | **DV-PV1c: exploratory diagnosis of the primary L_R median, added after `results/dl/pv_taskB_lead.csv` was seen.** New module `bo.dl.pv_lead_diag` (`bo.dl.pv` and every frozen file unchanged; starts with `check_freeze(require_manifest=True)`; registry dates only through `pv.lead_frame` and `pv.read_registry_dates`; development folds only) writes `results/dl/pv_lead_diagnostics.csv`: per source and pooled, the NPMLE median with and without the truncation bound, naive medians, NPMLE mass above 24 months and beyond the largest truncation bound, aggregated effective row weights, and a block bootstrap of the median conditional on the lead lying at or below the largest truncation bound. Note in `docs/research/pv_lead_diagnostics.md`. The pre-registered L_R and L_C readings are not changed; every number of the new file is exploratory. Post-review addition (review `docs/reviews/pv-results.md` B2): rows `b2_*` refit L_R and L_C without rows that have no matched ground-PV reference and without untruncated rows, with block bootstrap intervals; exploratory. Post-review addition (review `docs/reviews/dl-writeup.md` B1): 98.75 % bounds, B2 drop counts and the row `reporting_bound_L_R` (L_R reported as a lower bound on the median, not identified above the largest truncation bound); exploratory. | Pooled L_R median 22.07 with an infinite upper quartile against source strata of 2.79 and 3.23 | Lead output seen |
| 2026-12-12 | 17.3 (PV track) | **Disclosure: interim look at Task A during the run (review pv-results M5).** At 01:24 on 2026-12-12, on the author's request in chat, pooled recall at FPR 0.05 and AUC were computed in a scratch script from the 9 SC parts then finished and from the GBt and GB-cues parts of the same splits (`docs/overnight_log.md`). Nothing was written to results/, no stage, threshold or rule was changed, and the run continued unaltered. The look preceded the stop rule and DV-PV1; Task B and the lead were not looked at. | Disclosure | Task A interim pooled means seen (9 of 20 SC parts) |
| 2026-12-12 | 17.3, 17.4 (PV track) | **DV-PV1d: late computation of pre-registered items and how L_R is reported (reviews pv-results B1, M4 and dl-writeup M7).** (a) **Pre-registered items computed late.** The label-selection flag, the registry-plus-OSM population, the registry-decides and pure-visibility sensitivities (`results/dl/pv_dev_label_selection.csv`), random-land FPR, FP per 1,000 km2, precision at scan prevalence, Brier and ECE and the excluded-group shares (`results/dl/pv_dev_taskA_extra.csv`) were specified in 17.1 and 17.3 but not produced by `summarise`, because the stop rule ended it before its tables. They were computed by `bo.dl.pv_dev` after the Task A, Task B and lead results had been seen, with the 17.3 definitions unchanged; every row is tagged "computed late". (b) **L_R reported as a bound.** 17.4 requires tails the data do not identify to be reported as bounds. The pre-registered NPMLE median in `results/dl/pv_taskB_lead.csv` (primary cohort, SC, tau 0.5) has no finite upper bound and 0.42 of its mass above 97 months, the largest truncation bound (`results/dl/pv_lead_diagnostics.csv`). It stays in that file unchanged as the frozen output, and every text and figure reports L_R as "median at least" the conditional median among leads up to 97 months, with its bounds from `pv_lead_diagnostics.csv`, and the statement that L_R is not identified above 97 months. The 17.4 reading ("supported", Holm) is unchanged, because the unconditional median is at least the conditional one. (c) **Post-review timing and planned-site breakdowns** (`results/dl/pv_dev_taskB_timing_tails.csv`, `pv_dev_taskB_false_detections.csv`) are exploratory. | Reviews pv-results and dl-writeup | All PV results seen |
| 2026-12-12 | 17.4 (PV track, lead step) | **DV-PV1e: tail-identification rule for lead NPMLE fits (review `docs/reviews/pv-final.md` O1).** Written before any fold-0 lead run and after the development leads were seen. `bo.dl.pv_lead_diag.tail_not_identified` marks a fit whose median must not be read as an estimate. It fires when the truncation-corrected NPMLE puts more than 0.05 of its mass beyond the largest finite truncation bound, or when the effective n (`site_weights`) falls below 0.2 n. Why 0.05: below it, the unidentified tail can move the median by at most the gap between the 0.50 and 0.526 quantiles of the identified part (0.5 / 0.95). Why 0.2 n: a fit carried by fewer than one fifth of its rows rests on a handful of sites; for scale, in a cohort of about 150 that is about 30 rows. A fit that fires is reported as a bound (median at least the median conditional on the lead lying at or below the largest bound), not as a point. The rule is exploratory on the development folds and fixed as stated for the fold-0 lead run. Applied to `results/dl/pv_lead_diagnostics.csv`, it fires for pooled L_R (mass 0.42, effective n 5.5 of 143) and for no L_C row. It does not fire for the queue L_R stratum (effective n 8.1 of 22, 0.37 n), whose median is unstable for small-n reasons; the thresholds were not changed to catch it. | Review pv-final O1 | Development leads and diagnostics seen; no fold-0 data |
| 2026-12-12 | 17.4 (PV track), lead references | **DV-PV1f: registry reference for PV at battery sites (review pv-final O2; author decision 2026-12-12, before any fold-0 run).** A queue or pool site whose PV is co-located with a battery is matched to the nearest registry ground-mounted PV unit within 300 m (the plan 7.3 radius, any status); commissioning dates only from references not "In Planung" (as 17.4). If no such unit exists, the site has no lead reference: it is excluded from L_R and L_C and reported as a count (`n_dropped_no_ground_pv_reference`, `results/dl/pv_lead_diagnostics.csv`). Applies to the fold-0 lead step and to any later rerun; the development lead outputs stay as written. | Review pv-final O2 | All development PV results seen; no fold-0 data |
| 2026-12-12 | 16 (D8r) | **Author go for the single D8r fold-0 run (protocol 5.3).** On 2026-12-12 the author gave the explicit go for the one-shot fold-0 run of the configuration frozen at the end of Section 16, unchanged. Implementation in a new module (`bo.dl.d8r_fold0`), tested on development data and synthetic data only and reviewed against Section 16 before fold 0 is loaded; one run, logged in `results/dl/fold0_runs.csv`. The PV-track fold-0 run (17.5) is not part of this go; it waits for the 2027-01-01 Earth Engine reset and the author's fold-0 labels. | Author go | D8r development results seen; no fold-0 result of any deep learning model |
| 2026-12-12 | 16 (D8r fold-0 run) | **Before the D8r fold-0 run: how two protocol rules are applied (code review `docs/reviews/d8r-fold0-code.md` I1, I2), written before fold 0 is loaded.** (a) Secondary population (all fold-0 sites): scored by protocol 2.3(a), a co-located site counts as correct if the prediction is any technology present at that chip; the stratum-class scoring is reported as an extra row labelled "stratum class (Section 16 development convention)". (b) The protocol 5.4.7 stop rule "recall 1.0 in the 1 to 5 MW class with at least 10 sites" cannot fire on fold 0, because every fold-0 size cell has fewer than 10 sites (protocol 6.1); it is recorded as inert, and no substitute rule is added, because the frozen Section 16 bullet names protocol 5.4.7 only. The 1 to 5 MW cell is reported with its n. (c) The protocol hash is pinned and checked at start (protocol 5.3). | Code review before the run | No fold-0 result of any deep learning model |
| 2026-12-12 | 16 (D8r fold-0 run) | **Correction to the row "Before the D8r fold-0 run", written after the run (review `docs/reviews/d8r-fold0-results.md`).** Part (b) says every fold-0 size cell has fewer than 10 sites. One cell (battery, 5 to 20 MW) has exactly 10; the code applied the rule to it as an active check, and it did not fire. The 16 inert checks are the cells with 5 to 9 sites. No result changes. | Results review | Fold-0 D8r result seen |
| 2026-12-13 | 16 (D8r fold-0 run) | **Second correction to the row "Before the D8r fold-0 run" (review `docs/reviews/dl-pv-closure.md` M-2), replacing the correction of 2026-12-12.** That correction says the code applied the recall rule to the battery 5 to 20 MW cell (n = 10) as an active check. It did not: the recall rule applies only to 1 to 5 MW cells (`src/bo/dl/d8r_fold0.py`); every 1 to 5 MW cell has 5 to 9 sites, so all 16 recall checks were inert. The 5 to 20 MW cell with n = 10 is not a stop-rule cell. The 12 macro F1 checks were active and none fired. No result changes. | Closure review | Fold-0 D8r result seen |
| 2026-12-13 | 16 (D8r), note placement | **Pointer (review pv-dv1 m6, closure review m6).** The D8r development outcome note sits after the end line of Section 17 because Section 16 cannot be edited without breaking its freeze hash. It reports the Section 16 run and is not part of the PV pre-registration. | Closure review | as before |
| 2026-12-13 | 17.5 (PV fold-0 run) | **Before the PV fold-0 run: how 17.5 is applied (runner `src/bo/dl/pv_fold0.py`, tested on a development fold standing in for fold 0; written before any fold-0 PV data exists and before the author's go).** (1) Every stop rule is evaluated per 17.5 population (primary fold-0 queue; secondary fold-0 PV1 sample), as DV-PV1b states for the AP rule. (2) The GB-mask and GB-cues probes are trained on folds 1 to 4 so the cue stop rule of 17.3 can be checked on fold 0. (3) The source probe is trained on development negatives and scored on fold-0 negatives. (4) "PT: epochs as SC" is read as PT running its own four early-stopping fits and refitting at the median best epoch, rounded half up, the same procedure as SC. (5) The timing stop (MdAE 0 with at least 90 % exact) is applied to Task B step 1. (6) If a stop fires, every fold-0 table (Task A, Task B and the lead) is withheld until the mandatory leakage audit (DV-PV1b) and published afterwards with `pv_fold0 release`; Task B and the lead step still run, with Task A p = 1 in Holm. Requirements (`results/dl/pv_fold0_requirements.csv`): all 82 fold-0 queue sites carry an author pass-1 label and cached imagery; the secondary sample needs 172 sites fetched, estimated 27.6 EECU-h, so the run waits for the 2027-01-01 Earth Engine reset. The author may change any of (1) to (6) before the go. | Runner build | No fold-0 PV data; development results seen |
| 2026-12-13 | 17.4, 17.5 (PV fold-0 run) | **Amendment to the readings row above after code review `docs/reviews/pv-fold0-code.md` (F-B2, F-M1 to F-M4), written before any fold-0 PV data exists.** (7) **Fold-0 lead cohort (F-B2).** The confirmatory fold-0 L_R and L_C readings use both 17.5 populations pooled, as the development lead pooled its sources. Before the fit, sites that share a registry reference or lie within 300 m of each other form one lead row; the queue row is kept because its timing is validated by the author's labels; the number of collapsed rows is reported. The primary (queue) population and the PV1 sample are also reported as separate exploratory strata. (8) **Tail rule governs the reading (F-M2).** If DV-PV1e fires for a confirmatory cell, "supported" requires the bound median (median given the lead at or below the largest truncation bound) >= 1 month and its Holm-adjusted lower bound > 0; "evidence against" stays on the identified quantities; otherwise the reading is "inconclusive (tail not identified)". (9) **Macro F1 stop (F-M3).** The protocol 5.4.7 rule (n >= 10, any arm, macro F1 >= 0.95) is checked on every Task A set of each population (at least the pooled-negative and the confuser-negative sets) and on the highest single run; the AP rule uses the 17.3 confuser set of each population. The timing stop is checked for SC and PT. (10) **Completion after a crash (F-M1).** Fold-0 inputs and the evaluation table are written to the private store right after loading; finishing the tables from those frozen artefacts without new scoring is not a second evaluation. (11) **Disclosure (F-M4).** Readings (1) to (11) were written after the D8r fold-0 one-shot on the same 82 queue sites and by a writer who had seen its tables (`results/dl/d8r_fold0_*.csv`); DV-PV1e and DV-PV1f were written before that run. The protocol 5.3 rule "refuse if fold0_runs.csv holds a completed row" is read per track (attempt prefix d8r- or pv-): the D8r run does not block the PV run, and each track has one shot. Fold-0 PV numbers in the write-up carry this disclosure. | Code review | No fold-0 PV data; D8r fold-0 tables seen |
| 2026-12-13 | 17.4 (PV fold-0 run) | **Second amendment after the re-review (`docs/reviews/pv-fold0-code.md`, R2-M1, R2-M2), written before any fold-0 PV data exists.** (12) **Lead sensitivity (R2-M1).** Every confirmatory fold-0 L_R and L_C reading is reported next to two exploratory rows: the same cohort without rows whose reference comes from the DV-PV1f nearest-unit rule, and the largest change of the median from dropping any single row (influence check); the count of untruncated rows is reported. The confirmatory rule is unchanged. (13) **Preflight of the sample shards (R2-M2).** Before the fold-0 scoring row is written, the runner checks the layout and Sentinel-1 orbit fields of every fold-0 sample shard from its headers only, without reading pixel values. | Re-review | No fold-0 PV data; D8r fold-0 tables seen |
| 2026-12-15 | 17.4, 17.5 (PV fold-0 run) | **Third amendment: effect of a Task B timing stop (re-review R2-m4), written before any fold-0 PV data exists.** (14) If the timing stop of reading (9) fires (MdAE 0 with at least 90 % exact, SC or PT), the fold-0 detected PV months are suspect, so both lead readings (L_R, L_C) become exploratory: they are reported as "not read (timing stop fired)" with p = 1 in the Holm family, next to their values, after the mandatory leakage audit. Task A readings are not affected by a timing stop. Every fold-0 table stays withheld until the audit, as reading (6) says. | Re-review | No fold-0 PV data; D8r fold-0 tables seen |
| 2026-12-15 | 17.3 (PV track, development) | **Context-matched farmland negatives, the planned item (e) of DV-PV1 (author decision 2026-12-15), written before any of these sites is drawn or fetched.** Purpose: test whether development Task A recall rests on panels or on site context (audit I2: 2017 imagery alone gives AUC 0.944, `results/dl/pv_site_context_auc.csv`). Draw: 200 points on cropland (ESA WorldCover 2021 v200 class 40, already registered in `docs/data_sources.md`) at 1 to 5 km from an OSM ground-PV polygon of the frozen PV-track file, in development blocks (folds 1 to 4) only; excluded: any mapped or registry PV within 300 m, any fold-0 candidate or fold-0 queue site within 5 km, any queue, pool or PV-track site within 2 km; seed `bo.paths.SEED`; allocation to folds proportional to the development PV positives. Fetch: after the 2027-01-01 reset, same Earth Engine recipe as PV2, estimated 32.14 EECU-h (200 x 0.1607 per site), task cap 33 EECU-h (the 32 first written here was a rounding of the same estimate, corrected the same day before any draw). Use: scored out of fold only by the existing frozen development parts (each point by the models of the split whose test fold holds it; no retraining); recall at FPR 0.05 with these points as the negatives, per arm (SC, PT, GBt, lr5, vv_median), 50 km block bootstrap; exploratory, not in the Holm family. Reading: if SC recall falls to the level of lr5 against these negatives, the Task A result carries nothing beyond the land-cover contrast. Not part of the PV fold-0 run: the frozen 17.5 training set and both fold-0 populations are unchanged, so this row is not pinned. | Author decision | Development Task A results and the audit seen; no fold-0 PV data |
| 2026-12-15 | 17.3 (PV track, development) | **Amendment to the farmland-negatives row: how the points are scored, written before any of them is fetched.** The development parts store scores, not fitted models, so "no retraining" cannot be met. Scoring is by re-fit of each split model with its recorded configuration: (a) GBt, lr5 and vv_median are re-fitted deterministically from the recorded grid entry, seed and training rows; a re-fit counts as the frozen model only if it reproduces every stored part score of its split (exact to 1e-9), otherwise that arm is reported as not scored. (b) SC (runs 20 to 24 of each split) and PT (runs 20 to 22, from the saved development encoders) are re-fitted per split and seed with the frozen configuration; because local GPU training is not bit-reproducible these are new models, so the reading compares their own out-of-fold scores of the development positives with their scores of the farmland points, and the correlation with the stored parts is reported as a check. Everything else in the row stands. | Engineer finding | as before |

## 14. D8: label efficiency, clip control, sensor ablation and gradient boosting (exploratory, development folds)

Status: exploratory development evidence for the deep learning track. Not a registered test of `docs/dl_eval_protocol.md`
(not frozen); fold 0 is never loaded (`bo.dl.train.load_dev`). Code `src/bo/dl/d8.py`, tables `results/dl/d8_*.csv`.

* **Design.** 4-fold spatial CV over folds 1 to 4 (validation fold k, training the other three), 328 sites in 109 blocks of
  50 km. Seeds r = 0, 1, 2 (fine-tuning seed `SEED + r`). Label fractions 10, 25, 50, 100 % of each split's training
  sites, subsampled by `bo.dl.d6.subsample` (stratified by class, at least 2 per class, nested within a draw r).
* **Arms.** SC: scratch transformer, D5 configuration, no clip. PT: transformer with the D6b pool encoder of the split,
  default (D5) fine-tuning schedule, inputs clipped to +-6 sd. SCc: SC with the same +-6 sd clip. SC-S2 and SC-S1:
  SC at 100 % with the other sensor's validity mask set to 0 (its months count as missing). GB: the D5 same-cache
  `HistGradientBoostingClassifier` (fixed hyperparameters, yearly summaries of 8 channels and 3 indices) on the same
  subsamples. Existing parts with an identical configuration are reused, not rerun.
* **Primary contrast.** Macro F1 of SC minus GB at 100 % and at 25 % labels, paired over the same sites, 95 % percentile
  intervals from a 50 km block bootstrap (B = 2,000, each replicate averaging the three seeds), Bonferroni over the two
  cells (97.5 % intervals reported next to the 95 % ones). Reading (rule of protocol 6.3 for DL2): transformer better
  if L > 0; non-inferior if L > -0.05; worse if U < -0.05; otherwise inconclusive.
* **Secondary (95 %, unadjusted, exploratory).** PT minus GB at 100 and 25 %; PT minus SC and GB minus SC at every
  fraction; SCc minus SC at 25 and 100 % (the clip changes the scratch numbers if the block interval excludes 0 or the
  point estimate reaches 0.05 in absolute value); PT minus SCc at 25 and 100 % (pretraining without the clip
  confound); SC minus SC-S2 and SC minus SC-S1 at 100 %. Per-class F1, the none to battery count, site and block
  intervals for every difference against SC.
* **Size classes.** Recall of battery and PV sites by registry size class (1-5, 5-20, 20-100, >= 100 MW, observed
  registry attribute used only as an evaluation stratifier, never as an input), site bootstrap intervals, cells with
  fewer than 10 sites as points only.
* **Stop rule.** Any arm with pooled macro F1 >= 0.95 stops the report for a leakage audit.

## 15. D9: monthly construction-state head (exploratory, development folds)

Status: written on 2026-12-11 before any D9 model was trained or scored. Exploratory development evidence for the
deep learning track, not a registered test of `docs/dl_eval_protocol.md` (not frozen). Fold 0 is never loaded: its
label rows are dropped right after the label store is read and every frame is checked (`bo.dl.d9.assert_dev_only`).
Code `src/bo/dl/d9.py`, tables `results/dl/d9_*.csv`. Seen before writing: the counts of development-fold labelled
items and dated events per labeller (no model output of any kind).

* **Targets.** Monthly states U, Cl, UC, Co (Section 2.3) per technology from imagery labels only: the registered
  development labeller `ai_v3` (`bo.models.label_sources.MODEL_LABELLER`), pass 1 (Sentinel only, as the inputs),
  mapped by `bo.models.targets.level_onsets` with brackets ``"unknown"`` (Section 13, schema v3 mapping). Each month
  gets an admissible state interval [lo, hi]: lo = hi outside every bracket; inside an event's [earliest, latest]
  bracket the month is interval-censored (lo < hi) and the loss is minus the log of the summed probability of the
  admissible states; a month with no valid pixel gives no loss and no target. Nothing is imputed. Registry dates,
  status and capacity never enter (the target frame passes an allow-list and `bo.timeline.guard.forbidden_columns`).
  Excluded from every D9 target: items flagged `registry_date_exposed` (row flag or
  `results/labels/registry_date_exposed_queue_ids.csv`) and `coord_coarse`. Voided rows never enter (pass 1 cannot be
  voided; pass 2 is not used). Other labellers: `ai_v2` (retired) and `ai_v1` are counted for information only and
  never used; no author label exists on the development folds. There is one labeller per target, so there are no
  disagreements to resolve; merging labellers would need a new entry here.
* **Feasibility gate [P].** Protocol 3.6 (assumption DLA11): at least 40 dated starts and 40 dated completions pooled
  over technologies among development targets (event bracket inside 2017-01 to 2026-10, exclusions applied,
  co-located targets counted because each technology has its own dates). Below that, D9 is recorded as not
  estimable, the counts are written to `results/dl/d9_feasibility.csv`, and no model is trained.
* **Model (if the gate is met).** Multi-task D5 SiteTransformer: shared month encoder and transformer, the site-class
  head unchanged, plus a per-month linear state head on the month tokens of each technology (8 logits: 4 states x 2
  technologies); loss = site-class cross entropy + censored state loss; D5 training configuration, inner-fold early
  stopping, 4-fold spatial CV over folds 1 to 4, seeds `SEED + r`, r = 0, 1, 2.
* **Decoding.** Monotone (no state may go backwards) most probable path by dynamic programming over the valid
  months only; missing months stay masked (state -1) and are never filled. S is the first valid month with state >= 1,
  E the first valid month with state 3; "before series" and "not detected" as in Section 2.3.
* **Metrics.** On labelled months (lo = hi, valid): per-month state accuracy and macro F1 over the four states. On
  non-co-located eligible targets with the event inside the series: absolute bracket error of S and E in months
  (0 inside [earliest, latest], else the distance to the nearer end; a miss counts 12 in the capped mean, plan 4.4),
  MdAE, share within 2 months.
* **Comparison.** The Phase 4 HMM (Section 6.3) refitted out of fold on the same development folds with the Phase 4
  Track A reference configuration (`bo.models.devsens.timeline_arm` path, features `features_ee_r1`, no new imagery),
  paired on the targets both hold. If that is not reproducible, a threshold baseline on the year-on-year NDVI change,
  tuned on the training folds, replaces it.
* **Intervals.** 95 % percentile intervals from a site bootstrap and a 50 km block bootstrap (B = 2,000, seed
  `bo.paths.SEED`), paired for DL minus HMM on the same draws, each replicate averaging the seeds. Cells with fewer
  than 10 targets or 5 blocks get points only.
* **Labels of every number.** Detected, development evidence against model labels (not evaluation truth).
* **Outcome of the gate (added 2026-12-11 after the count).** Not met: ai_v3 gives 34 dated starts and 33 dated
  completions pooled (`results/dl/d9_feasibility.csv`, `results/dl/d9_meta.json`). D9 is recorded as not estimable on
  the registered labels; no state head was trained and no HMM comparison was run. Using ai_v2 (retired; its counts are
  in the same table) or new development labels would need a new entry here before any fit.

## 16. D8r: confirmatory comparison of the scratch transformer with the physics-feature gradient boosting (development folds)

Status: written on 2026-12-11 before any D8r model was trained or scored, in answer to review `docs/reviews/dl-d8.md`
(M1, M2, M3, D5-1, D5-2). Development evidence on folds 1 to 4; fold 0 is never loaded (`bo.dl.train.load_dev`,
`bo.dl.guards`). "Confirmatory" means: the arms, seeds, grid, populations, interval and decision rule below are fixed
before any D8r number exists, and nothing is chosen after an outer score is seen. It is not the registered fold-0 test
of `docs/dl_eval_protocol.md`. Code `src/bo/dl/d8r.py`, tables `results/dl/d8r_*.csv`, `d8r_meta.json`.

* **Already known before this section (stated so the reader can discount it).** D8 exploratory, 328 sites, 3 seeds:
  scratch transformer minus the D5 same-cache GB +0.061 macro F1 at 100 % and -0.018 at 25 %
  (`results/dl/d8_contrasts.csv`); the reviewer's recompute on the protocol 2.3 population gave +0.084 at 100 % and
  -0.031 at 25 % (`docs/reviews/dl-d8.md`, M2). D5 scratch transformer 0.678 (0.703 on the primary population) and D5
  GB 0.592 (0.602) (`results/dl/shortcut_probe.csv`). So the approximate level of the transformer procedure and of the
  same-cache GB is known. New in D8r: (a) the protocol 3.4 physics-feature GB at site level has never been fitted on
  these targets, so its side of the primary contrast is unknown; (b) five training seeds and five subsample draws never
  used before; (c) B = 10,000 with a Monte Carlo error rule. The Phase 4 monthly detector predicts another target and is
  not the comparator. The writer of this section has not read any fold-0 result of any track.
* **Populations.** Primary: protocol 2.3 (not `reg_colocated`, not "In Planung", plus all negatives); 256 development
  sites in 106 blocks of 50 km (96 none, 88 pv, 72 battery). Secondary: all 328 development sites in 109 blocks, truth
  the stratum class (as D8). Training always uses all development sites of the training folds (protocol 2.3 training
  population); registry status and co-location are evaluation filters only.
* **Design.** 4-fold spatial CV over folds 1 to 4 (validation fold k, training the other three), as D5 to D8.
* **Seeds.** r = 10, 11, 12, 13, 14: training seed `bo.paths.SEED + r` (20261122 to 20261126) and subsample draw r.
  Used before: `SEED + 0` to `SEED + 2` (D5, D6, D6b, D8, D9 plan, draws 0 to 2), `SEED` (pretraining, shortcut probe),
  `SEED + 1` to `SEED + 3` (Phase 4 bootstrap sensitivity). The sets are disjoint; a test asserts it.
* **Label fractions.** 100 % and 25 % of the training sites of each split, `bo.dl.d6.subsample` (stratified by class,
  at least 2 per class; protocol 3.5 asks for 2 km clusters, kept as in D8). Both arms get the identical subsample.
* **Arm SC (transformer).** `SiteTransformer` with the D5 `ModelConfig` and `TrainConfig` defaults, random
  initialisation, no pretraining, no clip, default optimiser schedule, `bo.dl.train.run_transformer_fold` (inner early
  stopping on one training fold in the fixed rotation, refit on the three training folds for the best epoch).
  Nothing about it is chosen in D8r.
* **Arm GBp (protocol 3.4 comparator).** One three-class `HistGradientBoostingClassifier` on site summaries of the
  Phase 4 allow-listed physics features (`bo.features.allowlist.FEATURE_COLUMNS`, 50 columns, table
  `data/processed/features/features_ee_r1.parquet`, months 2017-01 to 2026-10). Per feature, over months where the
  value is finite: median, 10th and 90th percentile, median of the last 12 months (2025-11 to 2026-10), and the
  year-on-year change (value minus the value 12 months earlier, both finite) with the largest absolute value, sign
  kept. 250 inputs, NaN kept (native handling), nothing imputed. Fixed settings: `min_samples_leaf` 20,
  `l2_regularization` 1.0, `early_stopping` off (the `DetectorConfig` defaults of `bo.models.detector`),
  `class_weight` "balanced" (the transformer uses a class-weighted loss), `random_state` `SEED + r`. Grid:
  `bo.models.detector.default_grid`, 8 entries in its order (max_leaf_nodes 7, 15 x max_iter 100, 300 x
  learning_rate 0.05, 0.1). Tuning inside each outer split only: leave-one-training-fold-out over its three training
  folds (fitted on the (sub)sampled training sites of two folds, scored on the (sub)sampled primary-population sites
  of the third); criterion mean macro F1 (`bo.dl.d6.fast_metrics`) over the three inner folds; the earliest grid entry
  within 0.01 of the best is chosen (protocol 3.3); refit on the three training folds. The outer fold never enters
  tuning (a test asserts it). If a class is absent from a training set its probability is 0.
* **Secondary comparators (95 %, exploratory, no decision).** GBs: the D5 same-cache GB (`make_gb`, `gb_features`)
  with `random_state` `SEED + r`. GBp_noexp: GBp without `EXPERIMENTAL` columns. GBp_unw: GBp without class weights.
  Contrasts SC minus each, GBp minus GBs, at both fractions and in both populations.
* **Primary metric and cells.** Macro F1 over none, pv, battery on the primary population. Arm metric: mean over the 5
  runs of the run macro F1 (protocol 3.3). Two primary cells: SC minus GBp at 100 % and at 25 %.
* **Intervals.** Paired 50 km block bootstrap over the 106 primary blocks (109 for the secondary population): one
  vector of block draws per replicate applied to both arms and all runs, each replicate averaging the runs.
  B = 10,000, seed `bo.paths.SEED`. Percentile intervals: 97.5 % for the two primary cells (Bonferroni over two),
  95 % reported next to them and for every secondary result. A replicate in which a class has no true site is dropped
  and counted; more than 5 % dropped means no interval (DLA9). Monte Carlo error of each primary bound: the bootstrap
  is repeated 10 times with seeds `SEED + 1000 + i`, i = 1 to 10, and MCSE is the standard deviation of the bound over
  the 10 repeats.
* **Decision rule per primary cell [P]** (L, U the 97.5 % bounds at seed `SEED`, delta the point estimate):
  "transformer better" if L > 0 and L > 2 MCSE(L); "GB better" if U < 0 and -U > 2 MCSE(U); otherwise
  "inconclusive". Reported next to it, the protocol 6.3 DL2 reading: non-inferior if L > -0.05, evidence against the
  transformer if U < -0.05, and "meaningful" if |delta| >= 0.05 (DLA6). Overall: "transformer better" only if both
  cells say so, "GB better" only if both do; otherwise the two cells are reported separately and there is no pooled
  verdict. The result is written whichever way it falls.
* **Stop rules [P].** No summary table is written and the run is reported for a leakage audit if: any arm reaches a run
  mean macro F1 >= 0.95 on either population; any arm has recall 1.0 (mean over runs) in the 1 to 5 MW(p) class of a
  technology with at least 10 sites; |delta| >= 0.25 in a primary cell; any fold-0 row, test-role row or site in two
  folds appears in a part or a table; or a GBp tuning record names the outer fold.
* **Other outputs.** Per-class F1, recall by registry size class (evaluation stratifier, points only below 10 sites),
  the chosen GBp grid entry per split and run, runtimes. Aggregates only in `results/`; per-site parts in
  `data/processed/dl/d8r_parts/`. Every number: detected, development evidence, folds 1 to 4.
* **Frozen configuration for a single later fold-0 run (only on the author's explicit go; not run in D8r).**
  Training sites: all 328 development sites (folds 1 to 4). Runs r = 10 to 14, seeds `SEED + r`. Fractions 100 % and
  25 % (`subsample` over all development rows with draw r and split key 5). SC: D5 configuration; for each run, four
  early-stopping fits (train on three development folds, stop on the fourth, each fold once), then a refit on all four
  folds for the median of the four best epochs, rounded half up; normalisation from the training sites. GBp: the grid,
  settings and features above, tuned by leave-one-development-fold-out over folds 1 to 4 with the same criterion and
  tie rule, refit on folds 1 to 4. Evaluation on the fold-0 primary population of protocol 2.3 (secondary all fold-0
  sites), paired block bootstrap over fold-0 blocks, B = 10,000, seed `SEED`, the same two cells, 97.5 % intervals,
  MCSE repeats and decision rule as above, stop rules of protocol 5.4.7, one run logged in `results/dl/fold0_runs.csv`
  (protocol 5.3).

End of the D8r pre-registration. Text below this line was added after the D8r run.

## 17. PV track: visible ground-mounted PV and the month it first appears (development folds)

Status: written on 2026-12-11, before any PV-track model was trained or scored and before any PV2 shard value was
opened (the PV2 fetch was still running; only file existence was checked). Revised on 2026-12-11 after the pre-freeze
review `docs/reviews/pv-prereg.md`, still before any PV-track model was trained or scored (revision note at the end of
this section). Development evidence on folds 1 to 4; fold 0 is never loaded. Code `src/bo/dl/pv.py`, tests
`tests/test_pv.py`. `python -m bo.dl.pv freeze` writes the Task A and Task B target tables once
(`data/processed/dl/pv_targets.parquet`, `pv_taskb_targets.parquet`) and records the SHA-256 of this section (from its
heading to the end marker) and the content hashes of the fold table, both target tables, `src/bo/dl/pv.py`,
`src/bo/data/pv_labels.py` and the upstream inputs (`registry_sites.parquet`, the OSM solar polygons, the PV1 fetch
list, the pool site list, the fold-0 candidate list and `blocks_v1`). `python -m bo.dl.pv manifest` is written once,
after the PV2 fetch, only if the floor of 17.1 is met; its hash is recorded against the freeze record. Every fitting,
scoring, probe, summary, decoding and lead stage refuses to start if Section 17, any frozen file or the manifest
changed, or if the manifest is missing or below the floor (`check_freeze`). All later stages read the frozen target
tables, never the live label inputs. Changes after the freeze go into Section 13 as dated deviations.

* **Why a new target.** With registry-stratum targets, sites where nothing is built count as positives. Seen before
  this section (prior knowledge, not PV results): D5 share correct by queue stratum and registry status
  (`results/dl/pv_prior_d5_by_status.csv`, computed from the private D5 predictions): transformer 0.654 on random
  negatives (n 52), 0.429 on "In Planung" PV sites (n 14), 0.779 on operational PV sites (n 86); D5 transformer PV
  recall 0.725 and precision 0.829 at argmax, pooled macro F1 0.678, D5 same-cache GB 0.592 (`results/dl/d5_cv_metrics.csv`);
  D8 scratch minus GB +0.061 macro F1 at 100 % labels (`results/dl/d8_contrasts.csv`); the GB on mask-pattern cues
  reached 0.437 macro F1 (`results/dl/shortcut_probe.csv`). ai_v3 marks PV as present on 35 development items
  (`results/dl/d9_feasibility.csv`). Seen while writing this section (composition only, no model output):
  `results/dl/pv_population_counts.csv`, `results/dl/pv_fold_counts.csv`, `results/dl/pv2_fetch_summary.csv` and,
  for the revision, `results/dl/pv_population_strata.csv`. The PV track fixes the target to what is visible in
  imagery. The writer of this section has not read any fold-0 result of any track.

### 17.1 Task A (site level): built ground-mounted PV versus no PV at series end

* **Target.** 1 if ground-mounted PV is built and visible at the end of the series (2026-10), 0 if no ground-mounted
  PV is there. Registry dates never enter labelling, inputs, thresholds, folds or model selection (circularity guard;
  `REGISTRY_DATE_ALLOW` is read only by the lead step of 17.4). Registry identity, status and capacity are used only
  as consistency filters and evaluation strata, never as inputs (allow-lists `MODEL_INPUT_ARRAYS`,
  `SITE_FRAME_COLUMNS`, `CUE_COLUMNS` for the probes only; deny-list `bo.dl.guards.assert_no_registry_columns`).
  PV on roofs or car-park canopies is not ground-mounted: such sites stay negatives and are reported in their own
  look-alike categories (warehouse roof, car park), never moved (review m3).
* **Labels by source** (`queue_visibility_labels`, `pool_visibility_labels`, `pv1_labels`):
  1. *Queue sites, development folds.* The registered development labeller ai_v3, pass 1 (Sentinel only), one row per
     item. "Built" means PV is an active technology of the label (class PV or battery+PV, or co-located PV) and the PV
     state in 2026-10 is at least UC for certain (`state_bounds` lower bound >= 2; structures visible). Positive: label
     built and the registry has PV at the site (technology ground PV, or a battery site co-located with PV). Negative:
     no PV in the label and no PV in the registry at the site (random and hard negatives, battery-only sites, pilot
     sites). Excluded from Task A training and evaluation: every registry "In Planung" site (also when PV is visible),
     "unsure" labels, items without a label, PV present but not built for certain at series end, and conflicts (label
     PV with no registry PV; registry PV with no PV in the label). The label's own answer is kept for every queue item
     (`label_state`). The flags `registry_date_exposed` and `coord_coarse` do not exclude from Task A.
  2. *Pool sites (D7b).* Positive: operational registry ground PV site with coordinate uncertainty <= 50 m inside or
     within 200 m of an OSM solar polygon (the PV1 class A rule). Negative: random and look-alike locations at least
     1 km from every OSM solar polygon (centroid and every 5th vertex) and every registry site (the PV1 negative rule).
     Other pool sites (battery, planned PV, unmatched PV, negatives near PV) are unlabelled and enter pretraining only.
  3. *PV1 fetch list* (`data/processed/dl/pv_fetch_list.parquet`, shards `data/processed/dl/pv_ee/`): class A positive,
     N_lookalike and N_random negative. The v2 supplement list (`pv_fetch_list_large.parquet`) enters only through a
     deviation entry before any PV result.
* **Negative groups (evaluation strata, `neg_group`).** Random land (queue random negatives, pool random land, PV1
  N_random); look-alike (queue hard negatives, pool OSM look-alikes, PV1 N_lookalike); battery site (queue battery
  sites without PV); pilot (queue pilot sites without PV). The **confuser negatives** are all negatives except random
  land. Composition (observed, `results/dl/pv_population_strata.csv`): look-alike 209 (queue 44, pool 65, PV1 100),
  battery 58, pilot 10, random land 226 (queue 52, pool 74, PV1 100).
* **Composition (observed, written by code before any fit)** `results/dl/pv_population_counts.csv`: queue 35 positive,
  164 negative, 88 conflicts with registry PV but no PV in the label, 35 registry-planned, 6 without label; pool 24
  positive, 139 negative; PV1 400 positive, 200 negative. Task A: 962 listed sites, 459 positive. In the development
  folds no queue item has PV built in the label while the registry is planned or has no PV
  (`results/dl/pv_population_strata.csv`).
* **Manifest floor [P] (review M6).** The manifest is written only if, with a valid layout: every PV1 label class
  (A, N_lookalike, N_random) has at least 75 % of its listed sites; at least 300 PV1 class A sites in total and at least
  60 in every development fold; at least 150 look-alike negatives over all sources. Otherwise no manifest is written
  and no fit can start (`manifest_floor`, `check_freeze`). Completeness by source, label rule, negative group, capacity
  class and fold is stored in the manifest and in `results/dl/pv_manifest_completeness.csv`. Training and evaluation
  use only manifest sites.
* **Populations besides the primary one (evaluation only, no refit).**
  * *Registry plus OSM* (review M1): positives are all operational registry ground PV sites with coordinate
    uncertainty <= 50 m within 200 m of an OSM solar polygon, whatever ai_v3 says (queue 59 sites: 18 label positives,
    40 conflicts, 1 without label; pool 24; PV1 400; `results/dl/pv_population_strata.csv`); negatives are the
    confuser negatives. This population does not require agreement between ai_v3 and the registry.
  * *Registry decides*: conflicts take the registry's answer (the 88 registry-PV conflicts become positives).
  * *Pure visibility*: conflicts take the label's answer; registry-planned sites stay excluded in both.
* **Descriptive (no truth).** For each excluded group (registry-planned, conflicts, not built at series end) the share of
  sites scored above each run's primary threshold.
* **Chip centring (review m5).** The share of PV1 class A chips whose centre lies inside their OSM polygon is written
  at the freeze (`results/dl/pv_freeze_checks.csv`), with the cross-fold pair counts within 2, 5 and 10 km (review m1)
  and the scan prevalence of 17.3.

### 17.2 Splits, runs and arms

* **Folds.** The existing 50 km blocks; folds 1 to 4 for development (4-fold spatial CV: validation fold k, training
  the other three); fold 0 is never loaded. Queue sites keep their `blocks_v1` fold. Pool and PV1 sites take the fold
  of their 50 km block if it holds a queue site. Blocks without a fold are joined into components by site pairs closer
  than 2 km and the components are assigned in a random order (seed `bo.paths.SEED`) to the fold with the fewest sites
  so far, ties to the lower fold (`assign_folds`). A non-queue site within 2 km of a site in another fold is dropped.
  Written on 2026-12-11 before any result: `data/processed/dl/pv_folds.parquet` (private), counts
  `results/dl/pv_fold_counts.csv` (1,228 listed sites, 106 assigned by seed, none dropped). Pool and PV1 lists pass
  the fold-0 exclusion guard (`bo.dl.d6b.pool_guard`).
* **Temporal hold-out (review M7).** Plan 4.2 asks for fits on months up to 2025-10 only. The PV track does not meet
  it: the Task A target is the state at 2026-10 and the PV1 and pool targets come from OSM as mapped in 2026-11, so no
  target exists at 2025-10 for most sites. It runs under the weaker guard DLA2 (spatial only), as D5 to D9; every PV
  table carries "spatial guard only (DLA2)" in its quantity type. Task A results are not claimed to transfer to sites
  built inside H. Task B reports step 1 errors split by event before H, inside H (2025-11 to 2026-10) and straddling H
  (plan 4.3 item 4), and the lead split by detected month before and inside H. The primary lead cohort (17.4) ends
  at 2024-11, before H, but the model that dates it was trained on months that include H at other sites.
* **Runs.** Seed offsets r = 20 to 24 (training seed `SEED + r`) for SC, GBt, GB-mask and GB-cues; r = 20 to 22 for
  PT. These offsets were never used before (a test asserts it). All training sites of each split are used (no label
  fractions). Arm metric = mean over runs of the run metric on the pooled out-of-fold predictions.
* **Arm SC (transformer, primary).** `SiteTransformer`, D5 configuration with two classes, random initialisation, D5
  training configuration; early stopping on one training fold (fixed rotation), refit on the three training folds for
  the best epoch. Normalisation from the fit's own training rows. Nothing about it is chosen in the PV track.
* **Arm GBt (comparator).** `HistGradientBoostingClassifier` on the D5 same-cache yearly summaries
  (`bo.dl.train.gb_features`; physics features do not exist for pool and PV1 sites), the 8-entry `default_grid`
  of `bo.models.detector` with the D8r fixed settings (`bo.dl.d8r.make_gbp`, class weights balanced), tuned inside each
  outer split by leave-one-training-fold-out; criterion mean recall at FPR 0.05 on the held-out training fold; the
  earliest grid entry within 0.01 of the best. The outer fold never enters tuning (a guard raises).
* **Arm PT (secondary).** The same transformer fine-tuned with the default (D5) schedule from an encoder pretrained per
  split by masked reconstruction (`bo.dl.d6b.POOL_PRETRAIN`, 20 epochs, inputs clipped to +-6 sd) on every PV-track
  site with data outside validation fold k (queue, pool and PV1 imagery; no label used); normalisation from that
  corpus. The D6b encoders are not reused because their corpora contain blocks that this fold table assigns to
  validation folds. Disclosure: the default schedule was adopted in D6b after outer-fold scores were seen (review
  `docs/reviews/dl-d8.md` M3); it is fixed here.
* **64 px variant.** Not run: pool and PV1 shards hold 32 px chips only (`src/bo/dl/pv_ee.py`). It enters only if
  64 px chips exist for every Task A site, through a deviation entry before its first fit.
* **Shortcut probes (review M3).** GB-mask: the GBt procedure on validity-mask features only
  (`bo.dl.shortcut.mask_features`). GB-cues: the GBt procedure on mask features plus acquisition metadata (Sentinel-1
  relative orbit and pass direction) plus chip location (EPSG:3035 centre) (`source_cues`); quality-control flags are
  not available for the Earth Engine shards.
* **Source probe (review M3).** Can these cues tell a PV1 Earth Engine site from a queue or pool site? Gradient boosting
  with the first entry of the D8r grid (no tuning), leave-one-development-fold-out, target "row comes from the PV1
  fetch", on Task A negatives only (no PV anywhere, so ground content cannot carry the source); ROC AUC with a 50 km
  block bootstrap (B = 2,000, seed `SEED`). The same probe on all Task A rows is descriptive
  (`run_source_probe`, `results/dl/pv_source_probe.csv`). It runs before the summary.

### 17.3 Task A metrics and decision rules

* **Primary metric.** PV recall at a false-positive rate of 0.05 on the **confuser negatives** (review M2), on the
  pooled out-of-fold predictions of each run (threshold = the (k+1)-th highest confuser-negative score,
  k = floor(0.05 x negatives); recall = share of positives strictly above; `recall_at_fpr`). Random land never sets
  the threshold. Reason, fixed without new results: random land is easy and would lower the threshold; at a national
  scan the hard part of the ranking is where confusers score high. The primary population has 459 positives and 277
  confuser negatives as listed (about 13 confusers above the threshold), before the manifest.
* **Secondary.** On the primary population: average precision, ROC AUC, macro F1 and PV recall, precision, F1 and
  false-positive rate at the fixed threshold 0.5, Brier score, ECE (10 bins). The same metrics on the pooled
  negatives (the version of the first draft) and on look-alike negatives only. At each run's primary threshold:
  recall by registry capacity class and by positive source (queue, pool, PV1; review M1), false-positive rate by
  negative group and by category, the false-positive rate on random land, its projection to false positives per
  1,000 km2 (FPR x 1,000 / 0.1024 km2, one 32 px chip at 10 m per scan cell; modelled), and precision reweighted to the
  scan prevalence pi (pi = OSM ground-PV polygon area over German land area, written at the freeze; modelled; a lower
  bound of the share of scan cells that touch PV): precision = pi R / (pi R + (1 - pi) FPR_random). Intervals: 50 km
  block bootstrap (B = 2,000, seed `SEED`) where n >= 10 and blocks >= 5 (review m2), points otherwise (DLA9).
* **PV-track bar (adapted from H1; review M5).** "Works" if the point estimate is >= 0.80 and the lower bound
  >= 0.60; "does not reach the PV-track bar" if the upper bound is below 0.80; otherwise inconclusive. Differences from
  H1 (plan 7.1, A82): H1 is read on fold 0, on recall and precision together, in the largest size class only, with
  Bonferroni-adjusted bounds; this bar is read on development folds, on recall at FPR 0.05 against confuser negatives,
  pooled over sizes, and it does not use precision because sample precision depends on the sample's positive share.
* **Multiplicity [P] (review M5).** Four confirmatory readings form one family: (1) SC "works" on the primary metric;
  (2) the primary contrast SC minus GBt; (3) the lead L_R and (4) the lead L_C of 17.4. Each gets a bootstrap p-value
  on the two-sided scale: (1) of "recall <= 0.60"; (2) two-sided of "difference = 0", with 2 MCSE added from the 10
  repeats; (3) and (4) of "median lead <= 0". Holm's step-down procedure at family-wise 0.05 adjusts them
  (`holm`, `python -m bo.dl.pv readings`, `results/dl/pv_primary_readings.csv`). A positive claim ("works",
  "transformer better" or "GB better", "supported") needs its Holm-adjusted p <= 0.05 and the point bar of its rule;
  "evidence against" and "does not reach the bar" use Bonferroni bounds at 98.75 % (1 - 0.05/4). Every other
  reading (GBt, PT, GB-cues, capacity classes, sources, populations, sensitivities, Task B step 1) is exploratory and
  uses unadjusted 95 % bounds.
* **Primary contrast [P].** SC minus GBt in the primary metric, paired 50 km block bootstrap (one vector of block draws
  per replicate for both arms and all runs, each replicate averaging the runs), B = 10,000, seed `SEED`; Monte Carlo
  error of the bounds and of the p-value: 10 repeats with seeds `SEED + 1000 + i`. A difference of 0.05 is called
  meaningful (DLA6). A replicate without a positive or a negative is dropped and counted; more than 5 % dropped means
  no interval.
* **Secondary contrasts (95 %, B = 2,000, exploratory).** PT minus SC and PT minus GBt in recall at FPR 0.05, average
  precision and macro F1; SC minus GB-mask and SC minus GB-cues.
* **Source and selection rules [P] (review M1, M3).**
  * Within-source readings (exploratory, 95 %): the bar is read within PV1 alone and within queue plus pool, each with
    its own confuser negatives. If one "works" and the other "does not reach the bar", the pooled reading is flagged
    "source dependent".
  * Source probe on negatives: AUC >= 0.70 flags the pooled reading and makes the within-source readings the ones to
    report; AUC >= 0.90 is a stop rule (below).
  * Label selection: if SC recall at the primary threshold on the 88 registry-PV conflicts is more than 0.20 below its
    recall on queue positives, Task A is marked "label-selection dependent". The registry-plus-OSM population bounds
    the same effect without ai_v3.
* **Stop rules [P].** No table is written and the run is reported for a leakage audit if: any arm reaches a run-mean
  average precision >= 0.99 on the queue rows, on the primary population or within queue plus pool (review m4); any
  detector arm has recall 1.0 in the 1 to 5 MW class with at least 10 positives; |SC minus GBt| >= 0.25 in the primary
  metric; GB-mask or GB-cues comes within 0.05 of SC in the primary metric (DLA10 margin; "possibly a fetch artefact");
  the source probe on negatives reaches AUC >= 0.90; a part holds a fold-0 row, a test-role row, a row outside its
  validation fold or a site scored twice in one run; a GB tuning record names the outer fold.

### 17.4 Task B (temporal, the headline): month of first visible PV and its lead over the registry

* **Per-month probability.** For every development site with data, from the out-of-fold transformer of its split:
  P(PV) of the prefix that ends at month t (later months masked as missing, nothing filled; `prefix_pv_proba`), for
  every month t from T0 = 2017-12 to 2026-10 that has a valid pixel. Seed ensemble: mean over the runs.
* **Decoding.** Two states (no PV, PV), monotone (never back to no PV), most probable path over the months with a
  probability (`decode_first_pv`, dynamic programming of `bo.dl.d9.monotone_decode`); emissions log P and log(1 - P),
  shifted so the states tie at tau = 0.5 (primary). D = first month on the PV state; "left_censored" if the first
  decoded month is already PV; "not_detected" if never. Primary arm SC; PT and tau 0.3 and 0.7 are sensitivities.
* **Step 1, image labels (no registry field).** Population: development queue items with an ai_v3 pass-1 label, PV
  present, not co-located (label), not flagged `registry_date_exposed` or `coord_coarse`, event bracket [a, b] with
  a > 2017-12 and b <= 2026-10 (frozen in `pv_taskb_targets.parquet`). Reference event: "struct" (first visible
  structures, primary) and "complete" (secondary). Composition: 29 struct and 29 complete targets in 25 blocks
  (`results/dl/pv_population_counts.csv`). Error e = 0 inside [a, b], else the signed distance to the nearer end; not
  detected = miss (+infinity in medians, 12 in the capped mean); left-censored uses its month. Metrics: MdAE, share
  within 2 months, capped mean absolute error (cap 12), signed median among detections, number of misses; 95 % block
  bootstrap (B = 2,000); pooled and split by event before, inside and straddling H (review M7). Reading for the pooled
  cell (SC, tau 0.5, struct), H2 bars of plan 7.2 (exploratory): supported if MdAE <= 2 and share within 2 >= 0.6
  with lower bound >= 0.5; evidence against if the upper bound of the share is below 0.5 or the lower bound of MdAE
  above 3; otherwise inconclusive. These labels are model labels: development evidence, not evaluation truth.
* **Timing validation and its limit (review M8).** Step 1 is the only timing check: 29 queue items against ai_v3
  model labels. PV1 and pool sites have no timing label of any kind (`docs/research/pv_labels.md`: class A must not be
  used for timing), and the registry dates cannot serve because they are the quantity under study. No timing accuracy
  is claimed for PV1 or pool sites; lead rows by source mark them "timing not validated". Gate [P]: the lead is read
  (17.4 step 2) only if the step 1 reading is not "evidence against" and the signed median error among detections
  lies within +-2 months (`timing_gate`); otherwise the lead rows are written with "not read (timing gate failed)".
  Optional author task: pass-1 timing labels for a seeded sample of 30 PV1 class A sites (`python -m bo.dl.pv
  timing-sample`, round robin over folds 1 to 4). If they exist before the lead step, they are scored with the step 1
  metrics as an exploratory check through a deviation entry that adds the code; the rule above does not change.
* **Freeze before dates.** `python -m bo.dl.pv decode` writes the detections of all arms and tau values to
  `data/processed/dl/pv_taskb_detections.parquet` and their SHA-256 to `pv_parts/taskb_freeze.json`. Only then may
  `python -m bo.dl.pv lead` read registry dates, through `read_registry_dates`, which accepts only
  `reg_registration_date_first` and `reg_commissioning_date_first` (plus the status) and refuses to run without a
  matching detection hash.
* **Step 2, lead over the registry [P] (review B1; KICKOFF 6.4, plan 7.3).** Two leads per site: L_R = registration
  date minus D and L_C = commissioning date minus D, on the month scale of plan 2.5 (the lead lies in
  (x - D - 1, x - D] for a registry day x as a fractional month).
  * *Population.* Development sites with PV visible at series end, whatever the registry says (`lead_population`):
    Task A positives, plus queue items whose label shows built PV and that are registry-planned or have no registry
    PV (none in the current development labels, `results/dl/pv_population_strata.csv`). Registry references, frozen
    at the freeze: PV1 polygons, every operational registry PV site matched within 200 m; pool sites, their registry
    site; queue items, their own registry ground PV site plus every registry ground PV site of any status within
    300 m (plan 7.3 match rule). Dates are the earliest over the references (A78); commissioning only from references
    not "In Planung".
  * *Right censoring at the snapshot.* T_x = 2026-11 (registry export of 2026-11-16). A site with a detected D and no
    registration (or no commissioning) by the snapshot enters as right-censored at v = T_x - D, not dropped.
  * *Right truncation.* Sites drawn from the registry are in the sample only because their date is at most T_x: L_R
    is truncated at v for queue ground PV sites, pool and PV1 sites; L_C at v for pool and PV1 sites (drawn as
    operational). Queue sites were drawn on registration, so their L_C is not truncated (a univariate approximation of
    the bivariate treatment of `bo.timeline.h3`).
  * *Left truncation at the series start.* D exists only after T0. The lead is measured from D and the analysis
    conditions on D, so the cohort is defined by D, not by the registry date: **primary cohort** D <= T_x - 24 months
    (2024-11, A79), secondary all detections. Sites with PV already visible at T0 (left-censored D) are not dropped
    silently: they are counted and enter the sensitivity "with_left_censored" as right-censored leads (lead at least
    x - D_first - 1, or T_x - D_first without a date). Not detected sites are counted and enter the sensitivity
    "with_misses" as left-censored leads (lead at most x - 2026-10 - 1).
  * *Pre-registry sites* (commissioned before 2019-01-31, A18) are excluded from L_R and kept for L_C.
  * *Estimator.* The truncation-aware self-consistency NPMLE of `bo.timeline.npmle` (`lead_intervals`, `fit_lead`).
    Outcomes per lead: median, P(L < 0), P(L <= 0) and P(L > 0) on the month scale (as `bo.timeline.h3`), quartiles;
    tails the data do not identify are reported as bounds. 50 km block bootstrap, B = 2,000, seed `SEED`, refitting
    the NPMLE per replicate; 95 % and 98.75 % bounds; failed fits counted, more than 5 % means no interval.
  * *Reading [P], the H3 bars of plan 7.3 and A82 word for word* (cells L_R and L_C of SC, tau 0.5, primary cohort):
    supported if the median is >= 1 month with an adjusted lower bound above 0 (Holm-adjusted p of "median <= 0" at
    most 0.05, 17.3); evidence against if the adjusted upper bound of the median is <= 0 or the adjusted lower bound
    of P(L <= 0) is >= 0.5 (98.75 % bounds); otherwise inconclusive; read only if the timing gate holds. A negative
    L_C is reported as detection lag. Because first structures precede commissioning by construction, a positive L_C
    is expected and carries less information than L_R.
  * *Strata (exploratory, points with n):* by source (PV1 and pool marked "timing not validated"), capacity class,
    detection year, detection before or inside H. Quantity labels: D detected, registry dates observed.
* **Known limitation.** The transformer is trained on whole series and applied to prefixes; prefixes before
  construction resemble negatives, but no prefix was seen in training. PV1 positives are parks mapped in OSM by
  2026-11, which favours older and larger parks; the lead population inherits this. Most of the lead population is
  PV1, whose timing is not validated (above).

### 17.5 Fold-0 one-shot scoring rule (frozen configuration; only on a separate explicit go of the author)

* Training sites: all Task A sites of folds 1 to 4 with data in the manifest. SC: runs r = 20 to 24; for each run, four
  early-stopping fits (train on three development folds, stop on the fourth, each fold once), then a refit on all four
  folds for the median of the four best epochs, rounded half up. GBt: tuned by leave-one-development-fold-out over
  folds 1 to 4 with the criterion and tie rule of 17.2, refit on folds 1 to 4. PT: encoder pretrained on all
  PV-track imagery of folds 1 to 4, runs r = 20 to 22, epochs as SC. Thresholds: none are carried over; the primary
  metric is computed on fold 0.
* Fold-0 Task A populations, both fixed now:
  * *Primary:* fold-0 queue sites labelled by the author (pass 1, Sentinel only) under the rules of 17.1 with author
    labels in place of ai_v3.
  * *Secondary (review B2), part of the same one-shot run:* a fold-0 PV1 sample drawn by `draw_fold0_sample`
    (`python -m bo.dl.pv fold0-sample --author-go`, seed `SEED`) from
    `data/processed/dl/pv_held_out_fold0_candidates.parquet`. Only rows whose 50 km block, recomputed from the
    coordinates, is a fold-0 block of `blocks_v1` and whose `in_fold0_block` flag is true; at least 5 km from every
    listed PV-track development site. Fixed numbers: class A 40 per capacity class (1 to 5, 5 to 20, 20 to 100,
    >= 100 MW; all available where fewer), N_lookalike 50, N_random 25. Its primary metric uses the drawn N_lookalike
    as confuser negatives, as in 17.3. It is fetched only under the same go and counted against the Earth Engine
    quota (at most 174 sites; the PV2 fetch used 7.07 EECU-h for 44 sites, `results/dl/pv2_fetch_summary.csv`).
  * Task B on fold 0 against the author's pass-1 PV events, then the lead step of 17.4.
* Same metrics, readings, Holm family and stop rules (fold-0 blocks in the bootstrap; protocol 5.4.7 stop rules added);
  one run, logged in `results/dl/fold0_runs.csv` (protocol 5.3).

### 17.6 Revision after pre-freeze review (2026-12-11)

Made before any PV-track model was trained or scored, in answer to `docs/reviews/pv-prereg.md`:

| Finding | Change |
|---|---|
| B1 | 17.4 step 2: both leads (registration and commissioning); NPMLE with right censoring at the snapshot, right truncation for registry-drawn sites and a cohort defined by D (left truncation at T0); visible but unregistered sites censored, not dropped; H3 bars of A82 word for word; `REGISTRY_DATE_ALLOW` holds both dates |
| B2 | 17.5: fold-0 PV1 sample fixed now as a secondary fold-0 population; fold-0 blocks recomputed from `blocks_v1`; 5 km from development sites; numbers per class and capacity class; `draw_fold0_sample` with a test |
| M1 | 17.1 and 17.3: registry-plus-OSM population without ai_v3; registry-decides sensitivity; recall by positive source; label-selection flag (gap 0.20) |
| M2 | 17.3: primary threshold and metric on confuser negatives; pooled version secondary; random-land FPR, FP per 1,000 km2 and prevalence-reweighted precision (modelled) |
| M3 | 17.2 and 17.3: GB-cues probe (mask, acquisition, location); source probe on negatives with flag 0.70 and stop 0.90; within-source readings; cue probe within 0.05 of SC is a stop rule |
| M4 | Status paragraph: target tables written once at the freeze; content hashes of Section 17, fold table, target tables, `pv.py`, `pv_labels.py`, upstream inputs and the manifest; every stage refuses on change |
| M5 | 17.3: "PV-track bar (adapted from H1)" with its differences; Holm over four confirmatory readings; everything else exploratory |
| M6 | 17.1: manifest floor (75 % of each PV1 class, 300 PV1 positives and 60 per fold, 150 look-alikes) |
| M7 | 17.2: temporal hold-out not met, DLA2 cited, every table marked; step 1 and lead split by H |
| M8 | 17.4: timing gate; no timing claim beyond the 29 items; optional author sample of 30 PV1 sites |
| m1, m5 | Freeze checks file: cross-fold pairs within 2, 5, 10 km; PV1 chip-centre-inside-polygon share |
| m2 | Group intervals by 50 km block bootstrap |
| m3 | Roof and car-park PV stay negatives, reported by category |
| m4 | AP >= 0.99 stop also on the primary population and within queue plus pool |
| m6 | Tests for the freeze hashes, manifest floor, fold-0 draw and censored and truncated leads (`tests/test_pv.py`) |

End of the PV pre-registration. Text below this line was added after the PV runs started.

* **Outcome (added 2026-12-11 after the D8r run; detected, development evidence, folds 1 to 4).** Freeze record
  `data/processed/dl/d8r_parts/plan_freeze.json` (Section 16 SHA-256 checked by every D8r command; no part older than
  the section). Primary population, 5 runs, paired 50 km block bootstrap B = 10,000: SC minus GBp +0.027 macro F1 at
  100 % (97.5 % interval -0.041 to 0.094, MCSE of the bounds 0.001) and -0.017 at 25 % (-0.069 to 0.033, MCSE 0.001).
  Decision: inconclusive in both cells, no pooled verdict; at 100 % the transformer is non-inferior by the protocol 6.3
  reading (L > -0.05). No stop rule fired. Tables `results/dl/d8r_contrasts.csv`, `d8r_summary.csv`,
  `d8r_size_recall.csv`, `d8r_meta.json`. No deviation from Section 16.

* **DV-PV1 (added 2026-12-12).** The Task A stop rule fired; see the Section 13 entry of 2026-12-12. Task A is exploratory
  from here; Task B and the lead step run as written above.
* **DV-PV1b (added 2026-12-12).** Amends DV-PV1 after review: part (d) withdrawn (17.5 unchanged), post-hoc Task B
  false-detection check and caveat added; see Section 13.
