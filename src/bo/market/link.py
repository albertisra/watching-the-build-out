"""``python -m bo.market.link``: the pre-registered descriptive capacity association (plan 7.6, H5).

Reads three observed tables and fits the pre-registered model of
``bo.market.capacity_link`` on all three spread metrics (A16) of the hourly basis:

* ``results/market/spreads_monthly.csv``      monthly spreads (observed, market data)
* ``results/market/controls_monthly.csv``     solar share, wind share, load (observed; needs
                                              ``python -m bo.market.cli --with-production``)
* ``results/registry/capacity_monthly_national.csv``  registry battery capacity (observed)

Two samples: every complete month the inputs share, and the sample ending 2025-09 to which
the plan's sentence rule applies. Intervals: moving-block bootstrap over 12-month blocks,
B = 2,000, seed ``bo.paths.SEED``. Outputs:

* ``results/market/association_panel_monthly.csv``  the monthly panel (observed inputs)
* ``results/market/association_log_capacity.csv``    the log-capacity coefficient per metric
  and sample (descriptive association; not causal)
* ``results/market/association_note.md``            the compact note

Nothing here is causal. Gas and carbon prices are named confounders without a licence-clean
free series (R9); they are not fetched and not controlled for.
"""

from __future__ import annotations

import pandas as pd

from bo.market import capacity_link as cl
from bo.market.config import RESULTS_MARKET
from bo.paths import RESULTS, SEED

METRICS = ("max_min_mean", "top_bottom_mean", "evening_midday_mean")
CARRIER_METRIC = "top_bottom_mean"  # builds the panel; the others join on the same months
SAMPLES = (("full", "9999-12"), ("to_2025-09", "2025-09"))
PANEL_CSV = RESULTS_MARKET / "association_panel_monthly.csv"
COEF_CSV = RESULTS_MARKET / "association_log_capacity.csv"
NOTE_MD = RESULTS_MARKET / "association_note.md"

PRICE_ATTRIBUTION = ("Price data: Bundesnetzagentur | SMARD.de (CC BY 4.0), via "
                     "Energy-Charts.info (Fraunhofer ISE)")
PRODUCTION_ATTRIBUTION = "Production and load data: Energy-Charts.info (Fraunhofer ISE), CC BY 4.0"
CAPACITY_ATTRIBUTION = ("Capacity: © Bundesnetzagentur, Marktstammdatenregister, dl-de/by-2.0, "
                        "data modified (filtered, aggregated, grouped into sites)")

CONFOUNDERS = ("gas and carbon prices (no licence-clean free series, R9; not fetched)",
               "the 2022 crisis beyond a dummy",
               "the price cap change of delivery day 2022-05-11 (trading day 2022-05-10)",
               "neighbouring markets and cross-border flows",
               ("pumped hydro and other flexibility, including batteries below 1 MW that the "
                "registry series excludes"),
               "demand response",
               "negative-price rules (unverified)",
               "the 2018-10-01 zone split",
               "the 2025-10-01 switch to 15-minute products",
               "the shared time trend of solar build-out, batteries and spreads")


def _read(path, what: str) -> pd.DataFrame:
    if not path.exists():
        raise SystemExit(f"{what} not found: {path}. Run `python -m bo.market.cli "
                         "--with-production` first.")
    return pd.read_csv(path)


def build_sample(spreads_hourly: pd.DataFrame, capacity: pd.DataFrame,
                 controls: pd.DataFrame, sample: str,
                 end_month: str) -> tuple[pd.DataFrame, list[str]]:
    """Panel for one sample: the carrier metric builds it, the others join on the same months."""
    cfg = cl.LinkConfig(end_month=end_month)
    p, omitted = cl.monthly_panel(spreads_hourly, capacity, CARRIER_METRIC, controls, cfg)
    others = [m for m in METRICS if m != CARRIER_METRIC]
    p = p.merge(spreads_hourly[["month", *others]], on="month", how="left")
    if p[list(METRICS)].isna().any().any():
        raise SystemExit("a spread metric is missing in a panel month")
    p.insert(0, "sample", sample)
    return p, omitted


def run() -> pd.DataFrame:
    spreads = _read(RESULTS_MARKET / "spreads_monthly.csv", "monthly spreads")
    hourly = spreads[spreads["basis"] == "hourly"].copy()
    controls = _read(RESULTS_MARKET / "controls_monthly.csv", "monthly production controls")
    capacity = _read(RESULTS / "registry/capacity_monthly_national.csv",
                     "registry capacity series")

    panels, rows = [], []
    for sample, end_month in SAMPLES:
        p, omitted = build_sample(hourly, capacity, controls, sample, end_month)
        panels.append(p)
        for metric in METRICS:
            r = cl.association(p, metric, cl.LinkConfig(end_month=end_month), seed=SEED)
            r["sample"] = sample
            r["seed"] = SEED
            r["controls_omitted"] = ";".join(omitted)
            r["sentence_rule_met"] = (bool(cl.sentence_rule(r["coef_log_capacity"], r["ci95_hi"]))
                                      if sample == "to_2025-09" else None)
            rows.append(r)

    panel = pd.concat(panels, ignore_index=True)
    panel["quantity_type"] = "observed"
    panel.to_csv(PANEL_CSV, index=False, float_format="%.6f")

    cols = ["metric", "sample", "first_month", "last_month", "n_months", "coef_log_capacity",
            "ci95_lo", "ci95_hi", "n_boot_used", "block_len", "seed", "sentence_rule_met",
            "controls_omitted", "regressors", "quantity_type", "label"]
    coef = pd.DataFrame(rows)[cols]
    coef.to_csv(COEF_CSV, index=False, float_format="%.6f")
    write_note(coef)
    return coef


def _fmt(r: pd.Series) -> str:
    return (f"{r['first_month']} to {r['last_month']}, n = {r['n_months']} months, "
            f"{r['n_boot_used']} of 2,000 bootstrap resamples used "
            f"({COEF_CSV.name}; a resample without variation in a regressor is skipped and "
            "counted)")


def write_note(coef: pd.DataFrame) -> None:
    """Compact markdown note. Every number names its file; no causal language anywhere."""
    full = coef[coef["sample"] == "full"].iloc[0]
    sent = coef[coef["sample"] == "to_2025-09"].reset_index(drop=True)
    controls_used = ("month-of-year dummies, solar share, wind share, load in TWh, a dummy from "
                     "2025-10 and a dummy for 2021-09 to 2023-06. A regressor without variation "
                     "in a sample, the post-switch dummy up to 2025-09, drops out; the exact "
                     f"list per fit is in the regressors column of {COEF_CSV.name}")
    lines = [
        "# Descriptive association of battery capacity with day-ahead spreads (H5, plan 7.6)",
        "",
        "This is a descriptive association, not a causal effect. The monthly mean of each daily",
        "spread metric (A16) on the hourly basis is regressed by ordinary least squares on the",
        "logarithm of registry battery capacity (observed, gross MW, end-of-month stock), with",
        f"the pre-registered controls: {controls_used}. The controls omitted are gas and carbon",
        "prices: no licence-clean free daily series exists for either (R9), so they are named",
        "confounders, not controls, and were not fetched. Confounders that remain even with the",
        "controls: " + "; ".join(CONFOUNDERS) + ".",
        "",
        "Intervals are a moving-block bootstrap over 12-month blocks with B = 2,000 and seed",
        f"{SEED} ({COEF_CSV.name}, columns block_len, seed, n_boot_used).",
        "",
        "## Coefficients on log capacity",
        "",
        "EUR/MWh per log MW of battery capacity, 95 percent interval in brackets. All values",
        (f"are in `{COEF_CSV.name}`; the panel behind them is `{PANEL_CSV.name}` "
         "(quantity_type observed for the inputs)."),
        "",
        "| metric | sample | coefficient | 95 % interval |",
        "|---|---|---|---|",
    ]
    for r in coef.itertuples():
        lines.append(f"| {r.metric} | {r.sample} | {r.coef_log_capacity:.2f} "
                     f"| [{r.ci95_lo:.2f}, {r.ci95_hi:.2f}] |")
    lines += [
        "",
        "## Samples and sentence rule",
        "",
        f"Full sample: {_fmt(full)}. Sentence-rule sample: {_fmt(sent.iloc[0])}. Months whose",
        "price series or capacity series covers only part of the month are flagged and left out",
        "(MK11).",
        "",
        "The plan's sentence rule applies to the sample up to 2025-09 only: the text may say",
        "capacity growth coincides with spread compression only if the adjusted association is",
        "negative with a 95 percent interval excluding zero in that sample. Verdict per metric:",
        "",
    ]
    for r in sent.itertuples():
        head = (f"* `{r.metric}`: b = {r.coef_log_capacity:.2f}, 95 % interval "
                f"[{r.ci95_lo:.2f}, {r.ci95_hi:.2f}] ({COEF_CSV.name})")
        if r.sentence_rule_met:
            lines.append(f"{head}. The rule is met, so the text may say that capacity growth "
                         "coincides with spread compression in this sample.")
        else:
            lines.append(f"{head}. The rule is not met, so for this metric the text must say "
                         "that no association beyond the shared trend was found.")
    lines += [
        "",
        "## Attribution",
        "",
        PRICE_ATTRIBUTION + ".",
        PRODUCTION_ATTRIBUTION + ".",
        CAPACITY_ATTRIBUTION + ".",
        "",
        ("Inputs: `spreads_monthly.csv`, `controls_monthly.csv` and "
         "`../registry/capacity_monthly_national.csv`, all observed. Outputs: "
         f"`{COEF_CSV.name}`, `{PANEL_CSV.name}`, this note. Each table states its quantity "
         "type in its quantity_type column; the coefficients are a descriptive association "
         "and not causal."),
    ]
    NOTE_MD.write_text("\n".join(lines) + "\n")


def main() -> None:
    coef = run()
    print(coef.to_string(index=False))


if __name__ == "__main__":
    main()
