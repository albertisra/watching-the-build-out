# Timeline fixes for review phase-4-prep (M1, M2, m2, m3, m4), 2026-11-19

Owner: changepoint-statistician. Every number is **synthetic** (simulation diagnostic). No label, chip or registry file was read. `docs/analysis_plan.md` is not edited here. The two rows at the end are ready to paste into its Section 13 table.

Code: `src/bo/timeline/review_checks.py` (`uv run python -m bo.timeline.review_checks`), `src/bo/timeline/simulate.py` (`uv run python -m bo.timeline.simulate`), `bo.timeline.npmle.fit_bivariate`. Assumptions: A88 (updated), A91 (new) in `docs/assumptions.md`.

## M1. P1 tolerance

The 0.10 margin cannot be derived from a principle that is independent of the observed gaps. Any margin chosen now would also come after the gaps were seen. The entry below therefore states the margin as post hoc and adds a stricter companion criterion. That criterion was written in code before the fresh series were generated. The fresh results were seen before this entry was written.

Paired comparison on the same test series (`results/timeline/review_p1_paired.csv`). The gap is the Bayes posterior-median share minus the HMM share, joint S and E within 1 month, SNR 2. The paired SE is sqrt((p10 + p01 − d²)/n).

| Replication | Gaps | HMM | Bayes median | Gap (SE) | One-sided 95 % upper bound |
|---|---|---|---|---|---|
| registered, n = 200 | none | 0.790 | 0.885 | 0.095 (0.024) | 0.135 |
| registered, n = 200 | random30 | 0.695 | 0.745 | 0.050 (0.029) | 0.098 |
| registered, n = 200 | winter3 | 0.635 | 0.710 | 0.075 (0.028) | 0.121 |
| fresh, n = 2,000 | none | 0.817 | 0.8485 | 0.0315 (0.0065) | 0.042 |
| fresh, n = 2,000 | random30 | 0.665 | 0.735 | 0.070 (0.0086) | 0.084 |
| fresh, n = 2,000 | winter3 | 0.641 | 0.7235 | 0.0825 (0.0090) | 0.097 |

Each reading gives a different verdict:

* **Original 6.4 criterion** (0.90): fails in all three scenarios (0.790, 0.695, 0.635; `simulation_checks.csv`).
* **Registered P1 (a)** (point gap at most 0.10 on the registered seed): passes. The margins to spare are 0.005, 0.050 and 0.025.
* **Companion P1 (c)** (one-sided 95 % upper bound at most 0.10 on 2,000 fresh series): passes. The bound under winter gaps is 0.097, so only 0.003 is left.
* **Zero margin** (is the HMM worse than the Bayes rule at all?): yes, in every fresh scenario. The lower 95 % bounds of the gap are 0.019, 0.053 and 0.065. The HMM is not Bayes-efficient for this generator. That fits the geometric dwell explanation (diagnosis Section 1, P2).
* The registered no-gap gap of 0.095 was an upper draw. The fresh gap is 0.0315.

P1 (b), HMM share at SNR 3 without gaps: 0.950 registered (Clopper-Pearson lower bound 0.910) and 0.961 fresh (lower bound 0.952). Both pass the 0.90 bar.

## M2. L_C under registry selection

Generator A91 is the joint (L_R, L_C) extension of `registry_mix`. Registry-sampled sites enter only if L_R ≤ v = T_x − S. 30 % of sites are imagery-discovered. Each lead is right-censored at v. 20 seeds, n = 2,000. Source: `results/timeline/review_lc_selection_summary.csv`, with per-seed rows in `review_lc_selection.csv`. The grid for L_C is t = −2 to 14, the true 5 % to 95 % quantiles.

| rho | Estimator | Worst bias of F_C (bias/SE) | Grid points failing P4 (a) | Bias of F_C(0) (true 0.115) |
|---|---|---|---|---|
| 0 | P7 (c), univariate, no truncation | 0.0034 (1.18) | 0 of 17 | −0.0006 |
| 0 | joint, truncation on L_R | 0.0038 (1.29) | 0 | 0.0003 |
| 0.5 | P7 (c) | 0.0258 (10.7) | 14 | 0.0133 |
| 0.5 | joint | −0.0034 (−1.13) | 0 | −0.0001 |
| 0.9 | P7 (c) | 0.0412 (17.0) | 17 | 0.0208 |
| 0.9 | joint | −0.0046 (−1.81) | 0 | −0.0012 |

* The P7 (c) rule is unbiased only if L_R and L_C are uncorrelated.
* When they are correlated, the rule overstates F_C: leads come out too short and P(L_C ≤ 0) too high.
* In the real data L_R and L_C should be strongly correlated, because R − C is short for most operating units. The correlation is not measured, so this is an expectation, not a finding.
* **The rule is corrected** (entry 2 below).
* The L_R margins are unbiased under both fits (0 failing points; at the worst-bias grid point |bias/SE| is at most 2.14).

## m2. Registered criteria in tests and in the CSV

`simulation_checks.csv` now has rows for P1 (a), P1 (b), P4 (a) and P4 (b). Every new row passes:

* **P4 (a):** 0 failing grid points for interval, right_censored, right_truncated and registry_mix (20 seeds, n = 2,000).
* **P4 (b):** ratios 0.471, 0.504, 0.478 and 0.453 (n = 2,000 to 8,000).

New tests in `tests/test_timeline_models.py`:

* `test_p1a_registered_hmm_within_margin_of_bayes` pins the gaps 0.095, 0.050 and 0.075.
* `test_p1b_registered_snr3_no_gaps`.
* `test_p4a_no_bias_beyond_3se`.
* `test_p4b_sup_error_shrinks_with_n`. For speed it uses n = 500 to 2,000. The CSV carries the 2,000 to 8,000 rows.
* Three `fit_bivariate` tests and `test_lc_selection_naive_is_biased_and_joint_is_not`.

The strict-xfail test of the original 0.90 rule stays. It is relabelled as the original reading.

## Section 13 rows (paste after the last row)

Entry 1 amends the P1 part of the row "2026-11-19 | 6.3, 6.4, 7.2, 7.3, 11 | Timeline simulation deviations". Entry 2 replaces clause (c) of the row "2026-11-19 | 6.4, 7.3 | NPMLE support fix and combined check (P7)" and extends its clause (d).

| Date | Section | Change | Reason | Results seen? |
|---|---|---|---|---|
| 2026-11-19 | 6.4 | **P1 disclosure and companion criterion (amends P1 of the timeline simulation deviations entry).** The original 6.4 criterion failed at SNR 2 in every gap scenario (0.790, 0.695, 0.635, `results/timeline/simulation_checks.csv`). The P1 (a) margin of 0.10 was chosen after the gaps to the Bayes posterior median had been seen: 0.095, 0.050 and 0.075 on the registered 200 series. It covers the no-gap gap with 0.005 to spare and is a post hoc choice, not derived from a principle. Companion criterion **P1 (c)**: on 2,000 fresh test series per gap scenario (streams [SEED, 21, g, 20] and [SEED, 22, g, 20], HMM trained on 200 series), the one-sided 95 % upper bound of the paired gap must be at most 0.10. Companion to P1 (b): the Clopper-Pearson 95 % lower bound on 2,000 fresh series at SNR 3 must be at least 0.90. Both readings are reported, along with the zero-margin reading (is the HMM worse than the Bayes rule at all). The 6.4 outcome is reported as "original criterion failed; information-limited per the Bayes comparison", never as "passed". Current values (`results/timeline/review_p1_paired.csv`): P1 (a) passes; P1 (c) passes with upper bounds 0.042, 0.084 and 0.097; the zero-margin reading shows the HMM worse in every scenario (lower bounds 0.019, 0.053, 0.065); P1 (b) 0.950 and companion lower bound 0.952. The author is asked to confirm P1 and P4 explicitly in the Phase 4 report | review phase-4-prep M1: the margin read as fitted to the result | no for labels and real data (`data/labels/` holds no label file); synthetic diagnostics seen, including the gaps that set the margin; the companion rule and its streams were written in code before the fresh run, and the fresh results were seen before this entry |
| 2026-11-19 | 7.3, 7.4 | **L_C under registry selection (replaces P7 (c) of the NPMLE support fix entry; extends P7 (d)).** Registry-sampled sites are selected on R <= T_x, which truncates L_R at T_x − S and acts on L_C through the joint law of (L_R, L_C). In the joint `registry_mix` generator (A91; 20 seeds, n = 2,000, `results/timeline/review_lc_selection_summary.csv`) the former rule (univariate NPMLE of L_C without truncation) is unbiased at rho 0 and biased at rho 0.5 and 0.9: F_C is too high by up to 0.026 (10.7 MC SE) and 0.041 (17.0 SE), 14 and 17 of 17 grid points fail P4 (a), and P(L_C <= 0) is overstated by 0.013 and 0.021 against a true 0.115. **New rule:** L_C (H3 primary cells, the SD mixture and C − E in 7.4) is the L_C margin of the bivariate NPMLE of (L_R, L_C) (`bo.timeline.npmle.fit_bivariate`). Registry-sampled sites carry the truncation L_R <= T_x − S on the L_R axis; discovered sites carry none. L_C is right-censored at T_x − S for sites not commissioned by T_x. Pre-registry sites (backfilled R, excluded from L_R) enter with the L_R interval (−inf, T_x − S], equal to their truncation set. In the simulation the new rule has 0 failing grid points at every rho (|bias/SE| at the worst-bias grid point at most 1.81). L_R stays on the univariate truncation-aware NPMLE. The former univariate L_C fit is reported as a sensitivity labelled "ignores registry selection". If the product grid is too large on real data, R enters the joint fit coarsened to its calendar month, which keeps every interval valid. The P7 (d) rerun before H3 also covers the joint generator, with the cohort's bound distribution and discovered share (bounds and counts only) | review phase-4-prep M2: P7 (c) dropped the selection on L_C without evidence; the simulation shows bias whenever L_R and L_C are correlated, as they should be when R − C is short | no for labels and real data (`data/labels/` holds no label file); synthetic simulation diagnostics seen |
