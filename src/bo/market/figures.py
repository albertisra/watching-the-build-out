"""Phase 6 market figures (KICKOFF 6.6, plan 7.6, H5): spreads against battery capacity.

Run ``uv run python -m bo.market.figures``. Inputs are the committed observed tables of the
market run of 2026-11-30; nothing is downloaded and no model is refitted. Outputs, vector plus
PNG, go to ``figures/market/``, with one figure-data table set in ``results/market/`` so both
figures rebuild from ``results/`` alone:

* ``spreads_vs_capacity.{svg,png}`` with ``figure_data_monthly.csv``: one panel per A16 spread
  metric on the hourly basis, monthly means, against the registry battery stock.
* ``association_log_capacity.{svg,png}`` with ``figure_data_association.csv`` and
  ``figure_data_association_fit.csv``: the monthly spread against log battery capacity with
  the pre-registered OLS partial association and its bootstrap band.

Documented decisions:

* The quarter-hour basis is kept out of the time figure. Spreads from 96 daily values are
  mechanically larger than spreads from 24 (plan 7.6), so an overlay would fake a jump at the
  2025-10-01 switch. The hourly basis is one price per clock hour over the whole sample (the
  arithmetic mean of the four quarter-hour prices from the switch on); the quarter-hour series
  stays in ``spreads_monthly.csv`` and the figure caption says both.
* The association line is the pre-registered model's partial association of log capacity, read
  from ``association_log_capacity.csv``, drawn through the sample point of means, which equals
  the model prediction with every other regressor at its sample mean. The band applies the 95
  percent moving-block bootstrap interval of the slope to that line. The module computes no
  statistic of its own, so it cannot drift from ``association_note.md``.

All plotted values are national monthly aggregates; there is no per-site data and no
coordinates. Spreads, controls and capacity are *observed*; the fit line and its band are the
*descriptive association* of the committed run, not a causal effect, and the figure text says
so. Deterministic: the module draws no random number; the seed ``bo.paths.SEED`` only fixes
the invisible SVG id salt of matplotlib, so repeated runs write byte-identical files.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Patch

from bo import paths
from bo.market.config import (
    EVENING_WINDOW,
    MIDDAY_WINDOW,
    PRICE_LIMITS,
    QH_SWITCH,
    RESULTS_MARKET,
    TOP_N_HOURS,
    LinkConfig,
)
from bo.market.link import (
    CAPACITY_ATTRIBUTION,
    METRICS,
    PRICE_ATTRIBUTION,
    PRODUCTION_ATTRIBUTION,
)
from bo.paths import RESULTS, SEED

FIG_DIR = paths.FIGURES / "market"
SPREADS_CSV = RESULTS_MARKET / "spreads_monthly.csv"
CAPACITY_CSV = RESULTS / "registry" / "capacity_monthly_national.csv"
PANEL_CSV = RESULTS_MARKET / "association_panel_monthly.csv"
COEF_CSV = RESULTS_MARKET / "association_log_capacity.csv"

FIGURE_DATA_MONTHLY = RESULTS_MARKET / "figure_data_monthly.csv"
FIGURE_DATA_ASSOCIATION = RESULTS_MARKET / "figure_data_association.csv"
FIGURE_DATA_ASSOCIATION_FIT = RESULTS_MARKET / "figure_data_association_fit.csv"

# Sample names of association_log_capacity.csv (bo.market.link.SAMPLES). The figure shows the
# full sample; the caption reports the plan's sentence rule for the sample to 2025-09.
FULL_SAMPLE = "full"
SENTENCE_SAMPLE = "to_2025-09"

CRISIS = LinkConfig().crisis  # ("2021-09", "2023-06"), A84: the crisis dummy window
SWITCH_MONTH = f"{QH_SWITCH.year}-{QH_SWITCH.month:02d}"  # "2025-10"
CAPACITY_UNITS = "utility-scale units of 1 MW gross and above"
QUANTITY_OBSERVED = "observed"
QUANTITY_ASSOCIATION = "descriptive association; not causal"
GRID_POINTS = 120  # points on the fit line of figure 2, display grid only

# Okabe-Ito palette, safe for colour-blind readers
C_SPREAD = "#0072B2"  # blue
C_CAPACITY = "#D55E00"  # vermillion
C_FIT = "#333333"


def _log_cap(values):
    """Inverse of the MW top scale: log of MW. matplotlib probes this transform outside the
    positive range while autoscaling, so the divide-by-zero warning is silenced, not hidden."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.log(values)


def metric_titles() -> dict[str, str]:
    """Panel titles of the time figure, with the A16 parameters from ``bo.market.config``."""
    n = TOP_N_HOURS
    e0, e1 = EVENING_WINDOW
    m0, m1 = MIDDAY_WINDOW
    return {
        "max_min_mean": "max minus min price within the day",
        "top_bottom_mean": f"mean of the top {n:g} hours minus mean of the bottom {n:g} hours",
        "evening_midday_mean": (
            f"evening max ({e0} to {e1} h) minus midday min ({m0} to {m1} h), local time"
        ),
    }


METRIC_TITLES_SHORT = {
    "max_min_mean": "max minus min",
    "top_bottom_mean": f"top {TOP_N_HOURS:g} minus bottom {TOP_N_HOURS:g}",
    "evening_midday_mean": "evening minus midday",
}


def _require(df: pd.DataFrame, cols: tuple[str, ...], what: str) -> None:
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"{what} is missing columns {missing}")


def _wrap(lines: list[str], width: int) -> list[str]:
    out: list[str] = []
    for ln in lines:
        out.extend(textwrap.wrap(ln, width=width) or [""])
    return out


# ---------------------------------------------------------------- data preparation


def select_basis_complete(spreads: pd.DataFrame, basis: str = "hourly") -> pd.DataFrame:
    """Complete months of one spread basis, sorted by month. Partial months are excluded
    (plan 7.6): a month the price series covers only in part is no monthly mean."""
    _require(spreads, ("month", "basis"), "spreads_monthly")
    df = spreads[spreads["basis"] == basis]
    if "is_partial_month" in df.columns:
        df = df[~df["is_partial_month"].astype(bool)]
    return df.sort_values("month").reset_index(drop=True)


def battery_capacity(capacity: pd.DataFrame, col: str = "gross_mw") -> pd.DataFrame:
    """Registry battery stock at month end (observed), complete months only."""
    _require(capacity, ("month", "technology", col), "capacity_monthly_national")
    df = capacity[capacity["technology"] == "battery"]
    if "is_partial_month" in df.columns:
        df = df[~df["is_partial_month"].astype(bool)]
    return (df[["month", col]].sort_values("month").rename(columns={col: "battery_gross_mw"})
            .reset_index(drop=True))


def post_switch(months: pd.Series) -> pd.Series:
    """True for months at or after the product switch. First delivery day with 15-minute
    products is 2025-10-01, so the switch month is 2025-10."""
    return pd.Series(months.astype(str) >= SWITCH_MONTH, index=months.index)


def monthly_frame(spreads: pd.DataFrame, capacity: pd.DataFrame) -> pd.DataFrame:
    """Figure 1 table: the three hourly-basis spread metrics and the battery stock, complete
    months only (observed)."""
    s = select_basis_complete(spreads)
    _require(s, METRICS, "spreads_monthly")
    c = battery_capacity(capacity)
    df = s[["month", *METRICS]].merge(c, on="month", how="inner")
    if df[list(METRICS)].isna().any().any():
        raise ValueError("a spread metric is missing in a complete month")
    if not (df["battery_gross_mw"] > 0).all():
        raise ValueError("battery capacity must be positive in every month")
    df.insert(1, "basis", "hourly")
    df["post_switch"] = post_switch(df["month"])
    df["quantity_type"] = QUANTITY_OBSERVED
    return df


def association_scatter(panel: pd.DataFrame) -> pd.DataFrame:
    """Figure 2 points (observed): every full-sample month, one row per metric, the monthly
    mean spread against log battery capacity, with the post-switch flag of the panel."""
    _require(panel, ("sample", "month", "capacity", "log_capacity", "d_post_switch", *METRICS),
             "association panel")
    p = panel[panel["sample"] == FULL_SAMPLE].sort_values("month")
    if p.empty:
        raise ValueError(f"the association panel has no {FULL_SAMPLE} sample months")
    parts = [pd.DataFrame({"month": p["month"].to_numpy(), "metric": metric,
                           "spread_eur_mwh": p[metric].to_numpy(),
                           "capacity_mw": p["capacity"].to_numpy(),
                           "log_capacity": p["log_capacity"].to_numpy(),
                           "post_switch": p["d_post_switch"].astype(bool).to_numpy()})
             for metric in METRICS]
    out = pd.concat(parts, ignore_index=True)
    if out[["spread_eur_mwh", "capacity_mw", "log_capacity"]].isna().any().any():
        raise ValueError("the association panel has missing spread or capacity months")
    if not np.allclose(out["log_capacity"], np.log(out["capacity_mw"])):
        raise ValueError("log_capacity is not the natural log of capacity in the panel")
    out["quantity_type"] = QUANTITY_OBSERVED
    return out


def association_fit(panel: pd.DataFrame, coef: pd.DataFrame,
                    n_grid: int = GRID_POINTS) -> pd.DataFrame:
    """Figure 2 line and band (descriptive association, not causal).

    The line is ybar + b * (x - xbar): the pre-registered model's partial association of log
    capacity through the point of means, which equals the model prediction with every other
    regressor at its sample mean. The band applies the 95 percent moving-block bootstrap
    interval of the slope to that line; near the point of means the two edge lines cross, so
    the band is the pointwise minimum and maximum of the two edges. b and its interval are
    read from ``association_log_capacity.csv`` (sample full); nothing is refitted.
    """
    _require(panel, ("sample", "log_capacity", *METRICS), "association panel")
    _require(coef, ("metric", "sample", "coef_log_capacity", "ci95_lo", "ci95_hi", "n_months",
                    "block_len", "seed"), "association coefficients")
    p = panel[panel["sample"] == FULL_SAMPLE]
    if p.empty:
        raise ValueError(f"the association panel has no {FULL_SAMPLE} sample months")
    x_bar = float(p["log_capacity"].mean())
    rows = []
    for metric in METRICS:
        sel = coef[(coef["sample"] == FULL_SAMPLE) & (coef["metric"] == metric)]
        if len(sel) != 1:
            raise ValueError(f"association_log_capacity.csv needs exactly one {FULL_SAMPLE} "
                             f"sample row for {metric}, found {len(sel)}")
        r = sel.iloc[0]
        y_bar = float(p[metric].mean())
        x = np.linspace(float(p["log_capacity"].min()), float(p["log_capacity"].max()), n_grid)
        dx = x - x_bar
        lo = y_bar + float(r.ci95_lo) * dx
        hi = y_bar + float(r.ci95_hi) * dx
        rows.append(pd.DataFrame({
            "metric": metric, "sample": FULL_SAMPLE, "log_capacity": x,
            "fit_eur_mwh": y_bar + float(r.coef_log_capacity) * dx,
            "band_lo_eur_mwh": np.minimum(lo, hi), "band_hi_eur_mwh": np.maximum(lo, hi),
            "coef_log_capacity": float(r.coef_log_capacity),
            "ci95_lo": float(r.ci95_lo), "ci95_hi": float(r.ci95_hi),
            "block_len": int(r.block_len), "seed": int(r.seed)}))
    out = pd.concat(rows, ignore_index=True)
    out["quantity_type"] = QUANTITY_ASSOCIATION
    return out


# ---------------------------------------------------------------- captions


def spreads_caption(frame: pd.DataFrame) -> list[str]:
    """Footer text of the time figure. Every number comes from ``frame`` or a config constant."""
    first = str(frame["month"].iloc[0])
    last = str(frame["month"].iloc[-1])
    cap_first = float(frame["battery_gross_mw"].iloc[0])
    cap_last = float(frame["battery_gross_mw"].iloc[-1])
    cap_old, cap_new = PRICE_LIMITS[0][2], PRICE_LIMITS[1][2]
    cap_day = f"{PRICE_LIMITS[1][0]:%Y-%m-%d}"
    return [
        ("Monthly means of the three spread metrics (A16) on the hourly basis, EUR/MWh, on the "
         "left axes. The right axis of the top panel carries the registry battery stock at "
         f"month end, gross MW, {CAPACITY_UNITS} "
         f"({cap_first:,.0f} MW in {first} to {cap_last:,.0f} MW in {last})."),
        (f"Partial months are excluded (plan 7.6), so the sample runs {first} to {last}. From "
         f"{QH_SWITCH:%Y-%m-%d} the hourly basis is the arithmetic mean of the four quarter-hour "
         "prices of each hour, because no hourly auction price exists after the switch."),
        ("The quarter-hour basis is not plotted: its spreads are mechanically larger because "
         "they use 96 daily values instead of 24 (plan 7.6); the series sits in "
         "spreads_monthly.csv."),
        (f"Shaded: the crisis dummy window of the association model, {CRISIS[0]} to {CRISIS[1]} "
         f"(A84). The price cap change of delivery day {cap_day} "
         f"(cap {cap_old:,.0f} to {cap_new:,.0f} EUR/MWh) lies inside it. Dashed line: the switch "
         f"of {QH_SWITCH:%Y-%m-%d} to 15-minute day-ahead products."),
        ("A descriptive figure of observed data (quantity_type observed in "
         "figure_data_monthly.csv); no causal claim. Inputs: "
         "results/market/spreads_monthly.csv, "
         "results/registry/capacity_monthly_national.csv."),
        PRICE_ATTRIBUTION + ".",
        CAPACITY_ATTRIBUTION + ".",
    ]


def association_caption(coef: pd.DataFrame) -> list[str]:
    """Footer text of the association figure. The verdict repeats the committed one of
    ``association_note.md``, read from the coefficient table, never recomputed."""
    _require(coef, ("sample", "ci95_lo", "ci95_hi", "n_months", "block_len", "seed",
                    "sentence_rule_met"), "association coefficients")
    r = coef[coef["sample"] == FULL_SAMPLE].iloc[0]
    spans = bool(((coef["ci95_lo"] < 0) & (coef["ci95_hi"] > 0)).all())
    rule = coef.loc[coef["sample"] == SENTENCE_SAMPLE, "sentence_rule_met"]
    rule_met = bool(rule.fillna(False).astype(bool).any()) if len(rule) else False
    if spans:
        middle = (f"the 95 percent interval spans zero for every metric in both samples "
                  f"({COEF_CSV.name})")
    else:
        middle = f"the intervals are in {COEF_CSV.name}"
    middle += (", and the plan's sentence rule is not met for any metric, so the text states "
               "that no association beyond the shared trend was found" if not rule_met else
               ", and the plan's sentence rule is met for at least one metric")
    titles = "; ".join(metric_titles().values())
    return [
        ("Each point is one month: the monthly mean spread against the natural logarithm of "
         "registry battery capacity (gross MW at month end, "
         f"{CAPACITY_UNITS}). Panels: {titles}. Months from {SWITCH_MONTH}, after the switch to "
         "15-minute products, are open circles; the top scale of each panel shows the same "
         "capacity in MW."),
        (f"The line is the pre-registered OLS partial association of log capacity on the "
         f"{FULL_SAMPLE} sample ({int(r.n_months)} months), drawn through the sample point of "
         "means, which equals the model prediction with every other regressor at its sample "
         "mean (controls: month-of-year dummies, solar share, wind share, load, a dummy from "
         f"{SWITCH_MONTH}, a dummy for {CRISIS[0]} to {CRISIS[1]}). The band applies the 95 "
         "percent moving-block bootstrap interval of the slope to that line (blocks of "
         f"{int(r.block_len)} months, seed {int(r.seed)})."),
        (f"This is a descriptive association, not a causal effect: {middle}."),
        ("Gas and carbon prices are not controlled for, because no licence-clean free series "
         "exists (R9); the full confounder list is in association_note.md."),
        ("Inputs: results/market/association_panel_monthly.csv, "
         "results/market/association_log_capacity.csv. Figure data: figure_data_association.csv "
         "(observed), figure_data_association_fit.csv (descriptive association; not causal)."),
        PRICE_ATTRIBUTION + ".",
        PRODUCTION_ATTRIBUTION + ".",
        CAPACITY_ATTRIBUTION + ".",
    ]


# ---------------------------------------------------------------- figures


def draw_spreads_vs_capacity(frame: pd.DataFrame, out_dir: Path = FIG_DIR) -> list[Path]:
    """Figure 1: one panel per spread metric over time, battery capacity on a secondary axis
    of the top panel. Writes ``spreads_vs_capacity.{svg,png}`` and returns the paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    months = pd.PeriodIndex(frame["month"], freq="M").to_timestamp()
    switch = pd.Timestamp(QH_SWITCH.date())
    crisis = (pd.Period(CRISIS[0], "M").to_timestamp(),
              pd.Period(CRISIS[1], "M").to_timestamp(how="end"))
    first = str(frame["month"].iloc[0])
    last = str(frame["month"].iloc[-1])
    titles = metric_titles()

    fig = plt.figure(figsize=(6.7, 7.9))
    gs = fig.add_gridspec(4, 1, height_ratios=[3.0, 3.0, 3.0, 2.3])
    axes = [fig.add_subplot(gs[i]) for i in range(3)]
    for i, (ax, metric) in enumerate(zip(axes, METRICS)):
        ax.axvspan(*crisis, color="0.55", alpha=0.16, lw=0, zorder=0.5)
        spread_line, = ax.plot(months, frame[metric], color=C_SPREAD, lw=1.0)
        switch_line = ax.axvline(switch, color="0.35", lw=0.8, ls=(0, (4, 3)), zorder=0.9)
        ax.margins(y=0.12)
        ax.set_ylabel("EUR/MWh", fontsize=7)
        ax.set_title(f"{titles[metric]} (hourly basis, monthly mean)", fontsize=7.2, loc="left")
        ax.tick_params(labelsize=6.3)
        ax.grid(axis="y", color="0.86", lw=0.4)
        if i == 0:
            cap_ax = ax.twinx()
            cap_line, = cap_ax.plot(months, frame["battery_gross_mw"], color=C_CAPACITY, lw=1.3)
            cap_ax.set_ylim(0, float(frame["battery_gross_mw"].max()) * 1.14)
            cap_ax.set_ylabel("battery capacity (gross MW, month end)", fontsize=6.8,
                              color=C_CAPACITY)
            cap_ax.tick_params(labelsize=6.3, colors=C_CAPACITY)
            cap_ax.annotate(f"{frame['battery_gross_mw'].iloc[0]:,.0f} MW",
                            xy=(months[0], frame["battery_gross_mw"].iloc[0]),
                            xytext=(3, 5), textcoords="offset points", fontsize=5.5,
                            color=C_CAPACITY)
            cap_ax.annotate(f"{frame['battery_gross_mw'].iloc[-1]:,.0f} MW",
                            xy=(months[-1], frame["battery_gross_mw"].iloc[-1]),
                            xytext=(-1, 5), textcoords="offset points", ha="right", fontsize=5.5,
                            color=C_CAPACITY)
            handles = [spread_line, cap_line,
                       Patch(facecolor="0.7", alpha=0.5,
                             label=f"crisis dummy window {CRISIS[0]} to {CRISIS[1]}"),
                       switch_line]
            ax.legend(handles, ["spread metric (left axis)", "battery capacity (right axis)",
                                 handles[2].get_label(),
                                 f"switch to 15-minute products {QH_SWITCH:%Y-%m-%d}"],
                      loc="upper left", fontsize=5.4, framealpha=0.9,
                      handlelength=1.6, borderaxespad=0.4)
    axes[-1].xaxis.set_major_locator(mdates.YearLocator())
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    axes[-1].xaxis.set_minor_locator(mdates.MonthLocator((4, 7, 10)))

    cap = fig.add_subplot(gs[3])
    cap.axis("off")
    cap.text(0.005, 0.99, "\n".join(_wrap(spreads_caption(frame), 143)), va="top", fontsize=5.6,
             color="0.12")
    fig.suptitle("\n".join([(f"Day-ahead price spreads and battery capacity in Germany, "
                             f"{first} to {last}"),
                            "(descriptive, observed data; no causal claim)"]),
                 fontsize=8.6, y=0.995)
    fig.tight_layout(rect=(0, 0.004, 1, 0.955))

    written = []
    # A fixed SVG hash salt makes the vector output byte-identical across runs; the salt is
    # the only invisible random element matplotlib puts into an SVG id (repo rule 10).
    with matplotlib.rc_context({"svg.hashsalt": f"bo-{SEED}"}):
        for ext in ("svg", "png"):
            p = out_dir / f"spreads_vs_capacity.{ext}"
            fig.savefig(p, dpi=130, metadata={"Date": None})  # no timestamp: reproducible
            written.append(p)
    plt.close(fig)
    return written


def draw_association(scatter: pd.DataFrame, fit: pd.DataFrame, coef: pd.DataFrame,
                     out_dir: Path = FIG_DIR) -> list[Path]:
    """Figure 2: monthly spread against log battery capacity, one panel per metric, with the
    partial-association line and band. Writes ``association_log_capacity.{svg,png}``."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    all_months = sorted(str(m) for m in scatter["month"].unique())
    first, last = all_months[0], all_months[-1]
    pre_last = max((m for m in all_months if m < SWITCH_MONTH), default=first)
    post_first = min((m for m in all_months if m >= SWITCH_MONTH), default=last)

    fig = plt.figure(figsize=(6.9, 5.7))
    gs = fig.add_gridspec(3, 3, height_ratios=[3.6, 0.5, 1.45])
    axes = [fig.add_subplot(gs[0, i]) for i in range(3)]
    handles = []
    for ax, metric in zip(axes, METRICS):
        d = scatter[scatter["metric"] == metric]
        f = fit[fit["metric"] == metric]
        if f.empty:
            raise ValueError(f"the fit table has no rows for {metric}")
        r = f.iloc[0]
        pre = d[~d["post_switch"].astype(bool)]
        post = d[d["post_switch"].astype(bool)]
        pts_pre, = ax.plot(pre["log_capacity"], pre["spread_eur_mwh"], "o", ms=2.3, mew=0.4,
                           color=C_SPREAD)
        pts_post, = ax.plot(post["log_capacity"], post["spread_eur_mwh"], "o", ms=2.5,
                            mfc="none", mew=0.7, color=C_CAPACITY)
        fit_line, = ax.plot(f["log_capacity"], f["fit_eur_mwh"], color=C_FIT, lw=1.2)
        band = ax.fill_between(f["log_capacity"], f["band_lo_eur_mwh"], f["band_hi_eur_mwh"],
                               color="0.6", alpha=0.38, lw=0)
        ax.margins(x=0.045, y=0.12)
        ax.set_title(METRIC_TITLES_SHORT[metric], fontsize=7, loc="left", pad=13)
        ax.set_xlabel("log battery capacity (MW, gross)", fontsize=6.2)
        ax.set_ylabel("EUR/MWh", fontsize=6.8)
        ax.tick_params(labelsize=6.0)
        ax.grid(axis="y", color="0.87", lw=0.4)
        ax.text(0.04, 0.96,
                f"b = {r.coef_log_capacity:.2f} EUR/MWh per log MW\n"
                f"95 % interval [{r.ci95_lo:.2f}, {r.ci95_hi:.2f}]",
                transform=ax.transAxes, va="top", fontsize=5.8, color="0.15")
        sec = ax.secondary_xaxis("top", functions=(np.exp, _log_cap))
        sec.set_xticks((500.0, 1000.0, 2000.0, 4000.0))
        sec.tick_params(labelsize=5.4, length=2.5)
        handles = [pts_pre, pts_post, fit_line, band]

    leg = fig.add_subplot(gs[1, :])
    leg.axis("off")
    leg.legend(handles, [f"months {first} to {pre_last}",
                         f"months from {post_first} (after the switch)",
                         "OLS partial association of log capacity",
                         "95 % bootstrap interval of the slope"],
               loc="center", ncol=4, frameon=False, fontsize=5.5, handlelength=1.5,
               columnspacing=1.1, handletextpad=0.5)

    cap = fig.add_subplot(gs[2, :])
    cap.axis("off")
    cap.text(0.005, 0.99, "\n".join(_wrap(association_caption(coef), 150)), va="top",
             fontsize=5.5, color="0.12")
    fig.suptitle(f"Monthly spread against log battery capacity, {first} to {last} "
                 "(descriptive association, not a causal effect)", fontsize=8.4, y=0.99)
    fig.tight_layout(rect=(0, 0.004, 1, 0.968))

    written = []
    # same fixed SVG salt as figure 1 (repo rule 10)
    with matplotlib.rc_context({"svg.hashsalt": f"bo-{SEED}"}):
        for ext in ("svg", "png"):
            p = out_dir / f"association_log_capacity.{ext}"
            fig.savefig(p, dpi=130, metadata={"Date": None})  # no timestamp: reproducible
            written.append(p)
    plt.close(fig)
    return written


def write_figure_data(monthly: pd.DataFrame, scatter: pd.DataFrame, fit: pd.DataFrame,
                      out_dir: Path = RESULTS_MARKET) -> list[Path]:
    """Write the three figure-data tables, so both figures rebuild from ``results/`` alone."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, df in ((FIGURE_DATA_MONTHLY.name, monthly),
                     (FIGURE_DATA_ASSOCIATION.name, scatter),
                     (FIGURE_DATA_ASSOCIATION_FIT.name, fit)):
        p = out_dir / name
        df.to_csv(p, index=False, float_format="%.6f")
        written.append(p)
    return written


# ---------------------------------------------------------------- main


def _read(path: Path, what: str) -> pd.DataFrame:
    if not path.exists():
        raise SystemExit(f"{what} not found: {path}. Run `python -m bo.market.cli "
                         "--with-production` and `python -m bo.market.link` first.")
    return pd.read_csv(path)


def main() -> None:
    spreads = _read(SPREADS_CSV, "monthly spreads")
    capacity = _read(CAPACITY_CSV, "registry capacity series")
    panel = _read(PANEL_CSV, "association panel")
    coef = _read(COEF_CSV, "association coefficients")

    monthly = monthly_frame(spreads, capacity)
    scatter = association_scatter(panel)
    fit = association_fit(panel, coef)

    for p in write_figure_data(monthly, scatter, fit):
        print(f"wrote {p.relative_to(paths.REPO_ROOT)}")
    for p in draw_spreads_vs_capacity(monthly) + draw_association(scatter, fit, coef):
        print(f"wrote {p.relative_to(paths.REPO_ROOT)}")


if __name__ == "__main__":
    main()
