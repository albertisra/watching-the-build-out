# Descriptive association of battery capacity with day-ahead spreads (H5, plan 7.6)

This is a descriptive association, not a causal effect. The monthly mean of each daily
spread metric (A16) on the hourly basis is regressed by ordinary least squares on the
logarithm of registry battery capacity (observed, gross MW, end-of-month stock), with
the pre-registered controls: month-of-year dummies, solar share, wind share, load in TWh, a dummy from 2025-10 and a dummy for 2021-09 to 2023-06. A regressor without variation in a sample, the post-switch dummy up to 2025-09, drops out; the exact list per fit is in the regressors column of association_log_capacity.csv. The controls omitted are gas and carbon
prices: no licence-clean free daily series exists for either (R9), so they are named
confounders, not controls, and were not fetched. Confounders that remain even with the
controls: gas and carbon prices (no licence-clean free series, R9; not fetched); the 2022 crisis beyond a dummy; the price cap change of delivery day 2022-05-11 (trading day 2022-05-10); neighbouring markets and cross-border flows; pumped hydro and other flexibility, including batteries below 1 MW that the registry series excludes; demand response; negative-price rules (unverified); the 2018-10-01 zone split; the 2025-10-01 switch to 15-minute products; the shared time trend of solar build-out, batteries and spreads.

Intervals are a moving-block bootstrap over 12-month blocks with B = 2,000 and seed
20261112 (association_log_capacity.csv, columns block_len, seed, n_boot_used).

## Coefficients on log capacity

EUR/MWh per log MW of battery capacity, 95 percent interval in brackets. All values
are in `association_log_capacity.csv`; the panel behind them is `association_panel_monthly.csv` (quantity_type observed for the inputs).

| metric | sample | coefficient | 95 % interval |
|---|---|---|---|
| max_min_mean | full | 39.50 | [-28.94, 56.68] |
| top_bottom_mean | full | 30.17 | [-26.67, 45.47] |
| evening_midday_mean | full | 30.34 | [-31.27, 46.48] |
| max_min_mean | to_2025-09 | 37.85 | [-50.28, 62.58] |
| top_bottom_mean | to_2025-09 | 30.19 | [-44.51, 50.82] |
| evening_midday_mean | to_2025-09 | 24.84 | [-57.65, 49.86] |

## Samples and sentence rule

Full sample: 2018-10 to 2026-10, n = 97 months, 1460 of 2,000 bootstrap resamples used (association_log_capacity.csv; a resample without variation in a regressor is skipped and counted). Sentence-rule sample: 2018-10 to 2025-09, n = 84 months, 1968 of 2,000 bootstrap resamples used (association_log_capacity.csv; a resample without variation in a regressor is skipped and counted). Months whose
price series or capacity series covers only part of the month are flagged and left out
(MK11).

The plan's sentence rule applies to the sample up to 2025-09 only: the text may say
capacity growth coincides with spread compression only if the adjusted association is
negative with a 95 percent interval excluding zero in that sample. Verdict per metric:

* `max_min_mean`: b = 37.85, 95 % interval [-50.28, 62.58] (association_log_capacity.csv). The rule is not met, so for this metric the text must say that no association beyond the shared trend was found.
* `top_bottom_mean`: b = 30.19, 95 % interval [-44.51, 50.82] (association_log_capacity.csv). The rule is not met, so for this metric the text must say that no association beyond the shared trend was found.
* `evening_midday_mean`: b = 24.84, 95 % interval [-57.65, 49.86] (association_log_capacity.csv). The rule is not met, so for this metric the text must say that no association beyond the shared trend was found.

## Attribution

Price data: Bundesnetzagentur | SMARD.de (CC BY 4.0), via Energy-Charts.info (Fraunhofer ISE).
Production and load data: Energy-Charts.info (Fraunhofer ISE), CC BY 4.0.
Capacity: © Bundesnetzagentur, Marktstammdatenregister, dl-de/by-2.0, data modified (filtered, aggregated, grouped into sites).

Inputs: `spreads_monthly.csv`, `controls_monthly.csv` and `../registry/capacity_monthly_national.csv`, all observed. Outputs: `association_log_capacity.csv`, `association_panel_monthly.csv`, this note. Each table states its quantity type in its quantity_type column; the coefficients are a descriptive association and not causal.
