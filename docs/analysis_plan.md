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
