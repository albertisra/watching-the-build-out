# Why the pooled L_R median of the PV track is 22 months (exploratory diagnosis)

Status: EXPLORATORY, written 2026-12-12 after `results/dl/pv_taskB_lead.csv` was seen (deviation DV-PV1c,
`docs/analysis_plan.md` Section 13). The pre-registered 17.4 reading is not changed by anything here.
Numbers: `results/dl/pv_lead_diagnostics.csv` (arm SC, tau 0.5, primary cohort; written by
`uv run python -m bo.dl.pv_lead_diag`). Quantity types: D detected (imagery), registry dates observed, NPMLE
outputs modelled from both.

## Which stratum is which

`pv.lead` writes the source in the `level` column; the three `primary_cohort_by_source` rows are, in order,
`pool` (n 20, median 2.79), `pv_ee` (PV1 polygons, n 101, median 3.23) and `queue` (n 22, median 42.48).
They come from `iv.groupby(source)`, which sorts the levels alphabetically.

## Cause

This is not a coding bug in `bo.timeline.npmle` or `pv.lead_intervals`. The NPMLE correctly maximises the
likelihood it is given. The likelihood, however, does not identify the upper tail.

1. Of the 143 primary-cohort L_R rows, 141 are right-truncated: they were drawn from the registry, so their
   lead is at most v = T_x minus D. The largest truncation bound is 97 months. Two queue rows are not truncated:
   one is right-censored (detected, no registration by the snapshot) and one is observed.
2. For a truncated row the likelihood is P(A_i) / P(L <= v_i). Moving mass to leads above 97 months scales the
   numerator and the denominator by the same factor. The 141 truncated rows therefore carry no information
   about P(L > 97). Only the two untruncated rows determine it. One of them points up and one points down, so
   the fit settles near one half: 0.42 of the NPMLE mass sits beyond 97 months
   (`mass_beyond_max_trunc_bound_trunc`, pooled L_R).
3. Effective weights show the same thing. The single right-censored queue row carries a weight of 0.42 against a
   uniform 0.007, and the effective n falls from 143 to 5.5 (`trunc_w_top1`, `trunc_n_eff`). Without the
   truncation bound the same data give median 3.19 and effective n 143.
4. The 42 % tail pushes the median to 22.07 and the upper quartile to infinity. In 32.5 % of block bootstrap
   replicates the median is infinite (`boot_share_median_trunc_inf`). The 97.5 % quantile of draws that contain
   infinity evaluates to NaN, which is why `median_hi` is NaN in `pv_taskB_lead.csv`.
5. `Npmle.identified` marks the tail as identified because the untruncated rows' truncation set covers it
   (`tail_beyond_max_bound_flagged_identified`). The flag is formally correct but hides that two sites carry the
   whole tail.
6. The queue stratum median of 42.48 has the same mechanism plus small-n Lynden-Bell weighting. It contains both
   untruncated rows (weight 0.47 together), and a few long observed leads at sites whose truncation bound is
   close to the lead get large weights. Effective n is 8.1 of 22.

The other candidates do not explain it. Pre-registry handling drops 158 rows before the cohort is formed for
every source alike. The pool and PV1 strata contain no untruncated row and have no tail mass beyond their
bounds. Ordinary truncation weighting is real but small: in the PV1 stratum it moves the median from 1.71 to
3.23 and the mass above 24 months from 0.05 to 0.09.

## What a reader should take as the robust L_R statement

The unconditional L_R distribution beyond about 8 years (97 months) is not identified by these data. The pooled
NPMLE median of 22 months reflects how two queue sites split that unidentified mass. It is not an estimate of
the typical lead.

Restricted to leads at or below the largest truncation bound, the truncation-corrected pooled NPMLE median is
3.6 months, with a 95 % block bootstrap interval of 1.8 to 4.9 (`median_trunc_given_le_max_bound`, pooled L_R).
Using the 141 registry-truncated rows only gives 3.2 months (1.5 to 4.5). Dropping the one right-censored row
gives 3.6 months. Reported as a bound (DV-PV1d, DV-PV1e): the pooled L_R median is at least 3.6 months and the distribution is not identified above 97 months. Read L_R as "registration follows the first detected PV month by a median of about 3 to 4
months among sites registered within eight years". About 9 to 13 % of the truncation-corrected mass lies above
24 months.

L_C is unaffected. The pooled median is 2.79 months (conditional interval 1.16 to 3.74). It has no infinite
replicate and no tail mass beyond its largest bound, because the 22 untruncated queue rows are almost all
observed.

The DV-PV1b caveat still applies. Pre-construction site context can pull D earlier, which biases both leads
upward. Timing is validated only for 29 queue items.

## Post-review sensitivity (review `docs/reviews/pv-results.md` B2, exploratory)

The review traced the right-censored queue row to a gap in reference matching: no ground-PV unit lies within
300 m, so it is not an unregistered park. Without the one row that has no matched ground-PV reference, the
pre-registered estimator gives an L_R median of 3.61 months (95 % block bootstrap 1.68 to 4.90, no infinite
replicate). Without both untruncated rows it gives 3.19 (1.53 to 4.55). The L_C median becomes 1.52 in both refits
(1.16 to 3.48 and 0.77 to 3.13). These are rows `b2_*` of `results/dl/pv_lead_diagnostics.csv`.

## Reporting bound and adjusted bounds (review `docs/reviews/dl-writeup.md` B1, exploratory, post-review)

Whatever the tail mass above 97 months is, the unconditional CDF lies at or below the CDF conditional on
L <= 97 months. The unconditional median is therefore at least the conditional median. Row `reporting_bound_L_R`
states: "median at least 3.61 months; lower 98.75 % bound 1.48 months; not identified above 97 months". The 98.75 %
level is the adjusted level of 17.3 and 17.4.

The 98.75 % block bounds of the conditional median are 1.42 to 4.87 on the truncated rows only and 0.82 to 3.87 for
pooled L_C (`*_lo_adj` and `*_hi_adj` columns).

B2 row counts are in columns `n_dropped_no_ground_pv_reference`, `n_dropped_untruncated` and `drop_reason`:
- Refit (a) drops 1 row of 143 for L_R and 1 of 158 for L_C, for having no matched ground-PV reference.
- Refit (b) drops the untruncated rows: 2 for L_R and 22 for L_C.

## Tail-identification rule (review `docs/reviews/pv-final.md` O1, Section 13 row DV-PV1e)

The column `tail_not_identified` fires in two cases. One is when more than 0.05 of the NPMLE mass lies beyond the
largest truncation bound. The other is when the effective n falls below 0.2 n. On the development rows it fires for
pooled L_R only.
