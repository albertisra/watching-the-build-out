"""Phase 5 scenario figures (plan 7.5, H4): the construction stock bands and the pipeline gap rho.

Run ``uv run python -m bo.scenarios.figures``. Inputs are the committed tables of the plan 7.5
uncertainty layer (``bo.scenarios.run``); no draw is repeated and no statistic is computed. Outputs,
vector plus PNG, go to ``figures/scenarios/``, with one figure-data table per figure in
``results/scenarios/`` so both figures rebuild from ``results/`` alone:

* ``construction_stock_bands.{svg,png}`` with ``figure_data_stock.csv``: the modelled construction
  stock U(t), monthly, battery storage in MW and MWh and ground-mounted PV in MW, the recall-corrected
  primary as a median line with a filled percentile band, the uncorrected variant as a dashed lower
  bound and the rho reference month as a thin line.
* ``pipeline_gap_rho.{svg,png}`` with ``figure_data_rho.csv``: a forest plot of the eight cells of the
  rho table (battery, recall-corrected), one row per commitment set and unit, the draw median with the
  plain and the Bonferroni-adjusted 95 percent intervals and the plan 7.5 guide lines.

Documented decisions:

* The battery stock is not recall-corrected, because the battery detector is not estimable (status of
  ``results/models/phase4_recall_curve.csv``): the recall-corrected variant is the primary and its band
  carries the full recall uncertainty, while the uncorrected variant is a lower bound. The PV stock is
  recall-corrected with the estimated recall curve. The caption states this; the figure draws only the
  two committed scenario tables, and the status itself is never a number in the figure.
* The rho figure draws all eight cells of the table, because every cell is battery and recall-corrected
  (plan 7.5 divides the battery stock; the commitments are storage commitments). The two primary cells
  are the cells of the primary commitment set (plan Section 10: 2 primary cells), read from
  ``is_primary`` at input time and from the registered set name on rebuild. The verdict is never
  recomputed: the caption repeats the decision column, whatever it says.
* The thresholds 0.25 and 0.5 of the guide lines are the plan 7.5 rule constants [P] A83, imported from
  the producer module ``bo.scenarios.uncertainty``; every other number of both captions comes from the
  input frames.
* Layout: the stock panels are floored at zero (capacities are non-negative; the y margin of the market
  module would otherwise invent negative ticks on series that start at zero). The rho figure adds its
  caption axes after ``tight_layout``, spanning the full figure width: the long row labels claim a third
  of the width, and a caption inside the plot column would squeeze the layout to a narrow strip. The
  rule labels flank their guide lines, so they cannot collide between 0.25 and 0.5.

All plotted values are national monthly aggregates; there is no per-site data and no coordinates. The
stock and rho are *modelled*; the commitments divided by are *observed* (the BNetzA storage survey).
The stock figure is a stock estimate, no causal claim. Deterministic: the module draws no random
number; the seed ``bo.paths.SEED`` only fixes the invisible SVG id salt of matplotlib, so repeated
runs write byte-identical files.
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
from matplotlib.lines import Line2D

from bo import paths
from bo.paths import RESULTS, SEED
from bo.scenarios.scenarios import SCENARIO_QUANTILES
from bo.scenarios.stock import VARIANT_LOWER, VARIANT_PRIMARY
from bo.scenarios.uncertainty import (
    COMMITMENT_SET_2024_FIRST,
    COMMITMENT_SET_2024_REVISED,
    COMMITMENT_SET_PRIMARY,
    COMMITMENT_SET_RHO_MONTH,
    COMMITMENT_SET_SECONDARY,
    RHO_AGAINST_ABOVE,
    RHO_SUPPORTED_BELOW,
    RHO_TECHNOLOGY,
)

FIG_DIR = paths.FIGURES / "scenarios"
RESULTS_SCENARIOS = RESULTS / "scenarios"
STOCK_CSV = RESULTS_SCENARIOS / "construction_stock_bands.csv"
RHO_CSV = RESULTS_SCENARIOS / "pipeline_gap_rho.csv"

FIGURE_DATA_STOCK = RESULTS_SCENARIOS / "figure_data_stock.csv"
FIGURE_DATA_RHO = RESULTS_SCENARIOS / "figure_data_rho.csv"

TECHNOLOGIES = ("battery", "pv")  # the two technologies of the plan 7.5 stock table
UNITS = ("mw", "mwh")
UNIT_LABELS = {"mw": "MW", "mwh": "MWh"}
QUANTITY_MODELLED = "modelled"
QUANTITY_COMMITMENTS = "observed"
LABEL_PRIMARY = "recall-corrected"
LABEL_LOWER = "uncorrected lower bound"
# The registered four commitment sets in the plotting order: the primary first, then the secondary,
# then the 2024 comparison (plan 7.5 secondary outcomes, SC12).
COMMITMENT_SET_ORDER = (COMMITMENT_SET_PRIMARY, COMMITMENT_SET_SECONDARY,
                        COMMITMENT_SET_2024_REVISED, COMMITMENT_SET_2024_FIRST)
# Panels of the stock figure: technology, value column, unit, panel label.
STOCK_PANELS: tuple[tuple[str, str, str, str], ...] = (
    ("battery", "capacity_mw", "MW", "battery storage"),
    ("battery", "capacity_mwh", "MWh", "battery storage"),
    ("pv", "capacity_mw", "MW", "ground-mounted PV"),
)
STOCK_COLUMNS = ("month", "technology", "variant", "quantile", "capacity_mw", "capacity_mwh")
RHO_FIGURE_COLUMNS = ("rho_month", "commitment_set", "unit", "rho", "lo_95", "hi_95", "lo_adjusted",
                     "hi_adjusted", "decision", "commitments")
RHO_INPUT_COLUMNS = (*RHO_FIGURE_COLUMNS, "technology", "variant", "is_primary",
                     "commitments_quantity_type", "quantity_type")
# Source wording of the commitments (plan 7.5 [F], docs/research/bnetza_storage_stats.md); the
# commitments_quantity_type column of the rho table is validated to be "observed" before this is used.
COMMITMENTS_WORDING = "binding connection requests of the BNetzA storage survey, observed"
# The recall status behind the battery wording of the caption (battery: uncorrected, detector not
# estimable; pv: reported with an estimated band); quoted, never a number of the figure.
RECALL_STATUS_CSV = "results/models/phase4_recall_curve.csv"

# Okabe-Ito palette, safe for colour-blind readers
C_PRIMARY = "#0072B2"  # blue
C_LOWER = "#D55E00"  # vermillion
C_GUIDE = "#333333"  # grey


def _require(df: pd.DataFrame, cols: tuple[str, ...], what: str) -> None:
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"{what} is missing columns {missing}")


def _wrap(lines: list[str], width: int) -> list[str]:
    out: list[str] = []
    for ln in lines:
        out.extend(textwrap.wrap(ln, width=width) or [""])
    return out


def _months(values: pd.Series) -> pd.PeriodIndex:
    try:
        return pd.PeriodIndex(values.astype(str), freq="M")
    except ValueError as e:
        raise ValueError(f"month must be a calendar month (YYYY-MM): {e}") from e


# ---------------------------------------------------------------- data preparation


def stock_frame(bands: pd.DataFrame) -> pd.DataFrame:
    """Figure 1 table: the exact rows plotted, one per month, technology, variant and quantile.

    Refuses any deviation from the committed schema: both technologies, both variants, the plan 2.3
    quantile triple (A76), a complete (month, technology, variant) grid with each quantile once,
    non-negative capacities and the modelled quantity type.
    """
    _require(bands, (*STOCK_COLUMNS, "quantity_type"), "construction_stock_bands")
    df = bands.copy()
    df["month"] = df["month"].astype(str)
    _months(df["month"])
    techs = set(df["technology"].astype(str))
    if techs != set(TECHNOLOGIES):
        raise ValueError(f"technology must be exactly {list(TECHNOLOGIES)}, found {sorted(techs)}")
    variants = set(df["variant"].astype(str))
    if variants != {VARIANT_PRIMARY, VARIANT_LOWER}:
        raise ValueError(f"variant must be exactly {VARIANT_PRIMARY} and {VARIANT_LOWER}, "
                         f"found {sorted(variants)}")
    quantiles = pd.to_numeric(df["quantile"], errors="coerce").round(6).dropna()
    if set(quantiles) != set(SCENARIO_QUANTILES):
        raise ValueError(f"quantile must be exactly {list(SCENARIO_QUANTILES)}, "
                         f"found {sorted(set(quantiles))}")
    for col in ("capacity_mw", "capacity_mwh"):
        v = pd.to_numeric(df[col], errors="coerce")
        if not np.isfinite(v).all() or (v < 0).any():
            raise ValueError(f"{col} must be finite and not negative in every row")
    if set(df["quantity_type"].astype(str)) != {QUANTITY_MODELLED}:
        raise ValueError(f"quantity_type must be {QUANTITY_MODELLED} in every row of the stock table")
    if df.duplicated(["month", "technology", "variant", "quantile"]).any():
        raise ValueError("each (month, technology, variant, quantile) must appear exactly once")
    grid = df.groupby(["month", "technology", "variant"], sort=False).size()
    if not (grid == len(SCENARIO_QUANTILES)).all():
        raise ValueError(f"the (month, technology, variant) grid is incomplete: every cell needs "
                         f"the {len(SCENARIO_QUANTILES)} quantiles")
    out = df.sort_values(["month", "technology", "variant", "quantile"]).reset_index(drop=True)
    return out[list(STOCK_COLUMNS)]


def rho_frame(rho: pd.DataFrame) -> pd.DataFrame:
    """Figure 2 table: the eight cells of the rho table (battery, recall-corrected), one row per
    commitment set and unit, in the plotting order of the forest plot.

    Refuses any deviation from the committed schema: the battery technology and the recall-corrected
    variant (plan 7.5 divides the battery stock), the four registered commitment sets in both units
    exactly once, the primary flag on exactly the two primary cells, the registered rho month per
    set, rho between 0 and 1, intervals that contain rho, the adjusted interval containing the plain
    one, positive commitments, the observed commitment quantity, the modelled quantity type and
    non-empty decisions.
    """
    _require(rho, RHO_INPUT_COLUMNS, "pipeline_gap_rho")
    df = rho.copy()
    if set(df["technology"].astype(str)) != {RHO_TECHNOLOGY}:
        raise ValueError(f"the rho table must hold only {RHO_TECHNOLOGY} rows: the commitments are "
                         "storage commitments (plan 7.5)")
    if set(df["variant"].astype(str)) != {VARIANT_PRIMARY}:
        raise ValueError(f"the rho table must hold only the {VARIANT_PRIMARY} variant")
    sets = set(df["commitment_set"].astype(str))
    if sets != set(COMMITMENT_SET_ORDER):
        raise ValueError(f"commitment_set must be exactly the four registered sets "
                         f"{list(COMMITMENT_SET_ORDER)}, found {sorted(sets)}")
    units = set(df["unit"].astype(str))
    if units != set(UNITS):
        raise ValueError(f"unit must be exactly {list(UNITS)}, found {sorted(units)}")
    if df.duplicated(["commitment_set", "unit"]).any():
        raise ValueError("pipeline_gap_rho needs exactly one row per commitment set and unit")
    primary_rows = df["commitment_set"].astype(str) == COMMITMENT_SET_PRIMARY
    if not (df["is_primary"].astype(bool) == primary_rows).all():
        raise ValueError("is_primary must mark exactly the two primary cells "
                         f"({COMMITMENT_SET_PRIMARY}, MW and MWh)")
    if not (df["rho_month"].astype(str)
            == df["commitment_set"].astype(str).map(COMMITMENT_SET_RHO_MONTH)).all():
        raise ValueError("rho_month must be the registered month of the commitment set")
    if set(df["commitments_quantity_type"].astype(str)) != {QUANTITY_COMMITMENTS}:
        raise ValueError(f"commitments_quantity_type must be {QUANTITY_COMMITMENTS} in every row")
    if set(df["quantity_type"].astype(str)) != {QUANTITY_MODELLED}:
        raise ValueError(f"quantity_type must be {QUANTITY_MODELLED} in every row of the rho table")
    for col in ("rho", "lo_95", "hi_95", "lo_adjusted", "hi_adjusted", "commitments"):
        v = pd.to_numeric(df[col], errors="coerce")
        if not np.isfinite(v).all():
            raise ValueError(f"{col} must be finite in every row")
        df[col] = v
    if ((df["rho"] < 0) | (df["rho"] > 1)).any():
        raise ValueError("rho must lie between 0 and 1")
    if ((df["lo_95"] > df["rho"]) | (df["hi_95"] < df["rho"])).any():
        raise ValueError("the plain 95 percent interval must contain rho")
    # the adjusted interval contains the plain one; the committed table rounds the equal secondary
    # cells in printing, so a 1e-12 tolerance absorbs the last-ulp difference and nothing wider
    tol = 1e-12
    if ((df["lo_adjusted"] > df["lo_95"] + tol) | (df["hi_adjusted"] < df["hi_95"] - tol)).any():
        raise ValueError("the Bonferroni-adjusted interval must contain the plain interval")
    if (df["commitments"] <= 0).any():
        raise ValueError("commitments must be positive in every row")
    decisions = df["decision"].fillna("").astype(str).str.strip()
    if (decisions == "").any():
        raise ValueError("decision must be a non-empty string in every row")
    set_order = {name: i for i, name in enumerate(COMMITMENT_SET_ORDER)}
    unit_order = {u: i for i, u in enumerate(UNITS)}
    df["_set"] = df["commitment_set"].astype(str).map(set_order)
    df["_unit"] = df["unit"].astype(str).map(unit_order)
    out = df.sort_values(["_set", "_unit"]).reset_index(drop=True)
    return out[list(RHO_FIGURE_COLUMNS)]


# ---------------------------------------------------------------- captions


def stock_caption(frame: pd.DataFrame, rho_month: str) -> list[str]:
    """Footer text of the stock figure. Every number comes from ``frame`` or ``rho_month``."""
    _require(frame, STOCK_COLUMNS, "figure data stock")
    first = str(frame["month"].min())
    last = str(frame["month"].max())
    quantiles = sorted(pd.to_numeric(frame["quantile"]).unique())
    q_lo = round(float(quantiles[0]) * 100)
    q_hi = round(float(quantiles[-1]) * 100)
    return [
        (f"The modelled construction stock U(t), monthly, {first} to {last}: battery storage in MW "
         f"and MWh, ground-mounted PV in MW. The solid line is the median of the {LABEL_PRIMARY} "
         f"variant with the filled {q_lo}th to {q_hi}th percentile band; the dashed line is the "
         f"median of the uncorrected variant, a lower bound."),
        (f"The battery stock is not recall-corrected, because the battery detector is not estimable "
         f"(status in {RECALL_STATUS_CSV}): the {LABEL_PRIMARY} variant is the primary and its band "
         "carries the full recall uncertainty, and the uncorrected variant is a lower bound. The PV "
         "stock is recall-corrected with the estimated recall curve."),
        (f"The thin vertical line marks {rho_month}, the rho month of the primary pipeline gap cells "
         "(H4)."),
        ("A stock estimate of modelled quantities (quantity_type modelled in "
         "construction_stock_bands.csv); no causal claim."),
        ("Inputs: results/scenarios/construction_stock_bands.csv, results/scenarios/"
         "pipeline_gap_rho.csv (the rho month). Figure data: results/scenarios/figure_data_stock.csv."),
    ]


def rho_caption(frame: pd.DataFrame) -> list[str]:
    """Footer text of the rho figure. Every verdict is read from the decision column, never
    recomputed; every number comes from ``frame``."""
    _require(frame, RHO_FIGURE_COLUMNS, "figure data rho")
    sets = frame["commitment_set"].astype(str)
    months_2025 = sorted(frame.loc[sets.str.startswith("2025"), "rho_month"].astype(str).unique())
    months_2024 = sorted(frame.loc[sets.str.startswith("2024"), "rho_month"].astype(str).unique())
    if len(months_2025) != 1 or len(months_2024) != 1:
        raise ValueError("the rho month must be unique per survey year of the commitment sets")
    primary = sets == COMMITMENT_SET_PRIMARY
    decisions_primary = sorted(frame.loc[primary, "decision"].astype(str).unique())
    decisions_secondary = sorted(frame.loc[~primary, "decision"].astype(str).unique())
    primary_label = f"{COMMITMENT_SET_PRIMARY.replace('_', ' ')}, MW and MWh"
    if len(decisions_primary) == 1 and decisions_primary == decisions_secondary:
        verdict = (f"The decision column of the table reads {decisions_primary[0]} for the primary "
                   f"cells ({primary_label}) and for every secondary cell.")
    elif len(decisions_primary) == 1 and len(decisions_secondary) == 1:
        verdict = (f"The decision column reads {decisions_primary[0]} for the primary cells "
                   f"({primary_label}) and {decisions_secondary[0]} for every secondary cell.")
    else:
        verdict = ("The decisions of the table are in results/scenarios/pipeline_gap_rho.csv "
                   "(column decision).")
    commitments = []
    for name in COMMITMENT_SET_ORDER:
        rows = frame[sets == name].set_index("unit")
        mw = float(rows.loc["mw", "commitments"])
        mwh = float(rows.loc["mwh", "commitments"])
        commitments.append(f"{name.replace('_', ' ')} {mw:,.0f} MW and {mwh:,.0f} MWh")
    return [
        ("The pipeline gap ratio rho of battery storage, one row per commitment set and unit: the "
         "modelled construction stock U(t) of the row's rho month divided by the row's commitments; "
         f"the rho month is {months_2025[0]} for the 2025 sets and {months_2024[0]} for the 2024 "
         "sets. rho and its band are modelled (quantity_type modelled)."),
        ("The point is the draw median rho; the dark error bar is the plain 95 percent interval, the "
         "light error bar behind it the Bonferroni-adjusted interval of the table. The commitments "
         "are binding offers, not signed contracts, and the scope mismatches are stated next to "
         "every ratio in the table."),
        (f"Guide lines: the plan 7.5 rule reads supported if the adjusted upper bound is below "
         f"{RHO_SUPPORTED_BELOW:g}, evidence against if the adjusted lower bound is at least "
         f"{RHO_AGAINST_ABOVE:g}."),
        verdict,
        (f"The commitments divided by are {COMMITMENTS_WORDING}: " + "; ".join(commitments) + "."),
        ("Inputs: results/scenarios/pipeline_gap_rho.csv, results/registry/bnetza_commitments.csv "
         "(the commitments). Figure data: results/scenarios/figure_data_rho.csv."),
    ]


# ---------------------------------------------------------------- figures


def _panel_series(frame: pd.DataFrame, technology: str, variant: str, col: str) -> pd.DataFrame:
    """One panel's series: months by the three quantiles of one technology, variant and column."""
    d = frame[(frame["technology"] == technology) & (frame["variant"] == variant)]
    w = d.pivot(index="month", columns="quantile", values=col).sort_index()
    if w.shape[1] != len(SCENARIO_QUANTILES) or w.isna().any().any():
        raise ValueError(f"the stock table has no complete {variant} {technology} {col} series")
    return w


def draw_stock_bands(frame: pd.DataFrame, rho_month: str,
                     out_dir: Path = FIG_DIR) -> list[Path]:
    """Figure 1: three stock panels (battery MW, battery MWh, PV MW) plus a caption panel, with a
    thin reference line at the rho month in every panel, labelled once. Writes
    ``construction_stock_bands.{svg,png}`` and returns the paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    _require(frame, STOCK_COLUMNS, "figure data stock")
    quantiles = sorted(pd.to_numeric(frame["quantile"]).unique())
    rho_ts = pd.Period(rho_month, "M").to_timestamp()
    first, last = str(frame["month"].min()), str(frame["month"].max())

    fig = plt.figure(figsize=(6.7, 8.0))
    gs = fig.add_gridspec(4, 1, height_ratios=[3.0, 3.0, 3.0, 2.3])
    axes = [fig.add_subplot(gs[i]) for i in range(3)]
    for i, (technology, col, unit, label) in enumerate(STOCK_PANELS):
        ax = axes[i]
        primary = _panel_series(frame, technology, VARIANT_PRIMARY, col)
        lower = _panel_series(frame, technology, VARIANT_LOWER, col)
        months = pd.PeriodIndex(primary.index.astype(str), freq="M").to_timestamp()
        ref = ax.axvline(rho_ts, color=C_GUIDE, lw=0.8, ls=(0, (1, 2)), zorder=0.9)
        band = ax.fill_between(months, primary[quantiles[0]].to_numpy(),
                               primary[quantiles[2]].to_numpy(),
                               color=C_PRIMARY, alpha=0.20, lw=0, zorder=1.1)
        line, = ax.plot(months, primary[quantiles[1]].to_numpy(), color=C_PRIMARY, lw=1.0,
                        zorder=1.6)
        lower_line, = ax.plot(months, lower[quantiles[1]].to_numpy(), color=C_LOWER, lw=1.0,
                              ls=(0, (4, 3)), zorder=1.6)
        ax.margins(y=0.12)
        ax.set_ylim(bottom=0.0)  # capacities are non-negative; no negative tick can appear
        ax.set_title(f"{label}, {unit}", fontsize=7.2, loc="left")
        ax.set_ylabel(unit, fontsize=7)
        ax.tick_params(labelsize=6.3)
        ax.grid(axis="y", color="0.86", lw=0.4)
        ax.xaxis.set_major_locator(mdates.YearLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        ax.xaxis.set_minor_locator(mdates.MonthLocator((4, 7, 10)))
        if i == 0:  # one legend for the whole figure; the rho line is labelled here and nowhere else
            band_label = (f"{round(float(quantiles[0]) * 100)}th to "
                          f"{round(float(quantiles[-1]) * 100)}th percentile band")
            ax.legend([line, band, lower_line, ref],
                      [f"{LABEL_PRIMARY} median", band_label,
                       f"{LABEL_LOWER} (median)", f"rho month {rho_month}"],
                      loc="upper left", fontsize=5.4, framealpha=0.9, handlelength=1.6,
                      borderaxespad=0.4)

    cap = fig.add_subplot(gs[3])
    cap.axis("off")
    cap.text(0.005, 0.99, "\n".join(_wrap(stock_caption(frame, rho_month), 143)), va="top",
             fontsize=5.6, color="0.12")
    fig.suptitle("\n".join([(f"Modelled construction stock U(t) in Germany, {first} to {last}"),
                            "(modelled; a stock estimate; no causal claim)"]),
                 fontsize=8.6, y=0.995)
    fig.tight_layout(rect=(0, 0.004, 1, 0.955))

    written = []
    # A fixed SVG hash salt makes the vector output byte-identical across runs; the salt is
    # the only invisible random element matplotlib puts into an SVG id (repo rule 10).
    with matplotlib.rc_context({"svg.hashsalt": f"bo-{SEED}"}):
        for ext in ("svg", "png"):
            p = out_dir / f"construction_stock_bands.{ext}"
            fig.savefig(p, dpi=130, metadata={"Date": None})  # no timestamp: reproducible
            written.append(p)
    plt.close(fig)
    return written


def draw_pipeline_gap_rho(frame: pd.DataFrame, out_dir: Path = FIG_DIR) -> list[Path]:
    """Figure 2: forest plot of the eight rho cells with the plan 7.5 guide lines, plus a legend row
    and a caption panel. Writes ``pipeline_gap_rho.{svg,png}`` and returns the paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    _require(frame, RHO_FIGURE_COLUMNS, "figure data rho")

    fig = plt.figure(figsize=(6.7, 6.3))
    # the caption axes is added after tight_layout, at the full figure width: its text is wider
    # than the forest plot column (the long row labels claim a third of the figure), and a caption
    # axes inside the column would squeeze tight_layout to a narrow plot
    gs = fig.add_gridspec(2, 1, height_ratios=[4.6, 1.0])
    ax = fig.add_subplot(gs[0])
    n = len(frame)
    y = np.arange(n)[::-1]
    for yi, row in zip(y, frame.itertuples()):
        r = float(row.rho)
        # the adjusted interval behind, visually lighter; the plain 95 percent interval on top
        ax.errorbar(r, yi, xerr=[[r - float(row.lo_adjusted)], [float(row.hi_adjusted) - r]],
                    fmt="none", ecolor="0.55", elinewidth=2.0, capsize=2.6, alpha=0.55, zorder=1.2)
        ax.errorbar(r, yi, xerr=[[r - float(row.lo_95)], [float(row.hi_95) - r]],
                    fmt="none", ecolor=C_PRIMARY, elinewidth=1.1, capsize=2.4, zorder=1.8)
        ax.plot(r, yi, "o", ms=3.4, mfc=C_PRIMARY, mec="none", zorder=2.2)
    # the plan 7.5 rule as guide lines with their edge labels inside the top of the axes; the
    # labels flank their lines, so they cannot collide between 0.25 and 0.5
    rule_labels = ((RHO_SUPPORTED_BELOW, "right", -4.0,
                    (f"plan 7.5: supported if the adjusted\nupper bound is below "
                     f"{RHO_SUPPORTED_BELOW:g}")),
                   (RHO_AGAINST_ABOVE, "left", 4.0,
                    (f"evidence against if the adjusted\nlower bound is at least "
                     f"{RHO_AGAINST_ABOVE:g}")))
    for x, ha, dx, edge_label in rule_labels:
        ax.axvline(x, color=C_GUIDE, lw=0.8, ls=(0, (4, 3)), zorder=0.9)
        ax.annotate(edge_label, xy=(x, n - 0.75), xytext=(dx, 0), textcoords="offset points",
                    ha=ha, va="bottom", fontsize=5.2, color="0.2", linespacing=1.25, zorder=2.6)
    # a light separator between the survey years of the commitment sets
    months = frame["rho_month"].astype(str).to_numpy()
    for i in (i for i in range(1, n) if months[i] != months[i - 1]):
        ax.axhline((y[i - 1] + y[i]) / 2, color="0.87", lw=0.5, zorder=0.8)
    labels = [f"{name.replace('_', ' ')}, {UNIT_LABELS[unit]}"
              for name, unit in zip(frame["commitment_set"].astype(str), frame["unit"].astype(str))]
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=6.2)
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(-0.6, n + 0.15)
    ax.set_xticks((0.0, RHO_SUPPORTED_BELOW, RHO_AGAINST_ABOVE, 0.75, 1.0))
    ax.set_xlabel("rho (modelled)", fontsize=6.8)
    ax.tick_params(labelsize=6.0)
    ax.grid(axis="x", color="0.92", lw=0.4, zorder=0.7)

    handles = [Line2D([], [], marker="o", ls="none", ms=3.4, mfc=C_PRIMARY, mec="none"),
               Line2D([], [], color=C_PRIMARY, lw=1.1),
               Line2D([], [], color="0.55", lw=2.0, alpha=0.55)]
    leg = fig.add_subplot(gs[1])
    leg.axis("off")
    leg.legend(handles, ["draw median rho", "plain 95 % interval (lo_95, hi_95)",
                         "Bonferroni-adjusted interval (lo_adjusted, hi_adjusted)"],
               loc="center", ncol=1, frameon=False, fontsize=5.5, handlelength=1.5,
               columnspacing=1.1, handletextpad=0.5)

    suptitle_lines = [
        "Pipeline gap rho: the modelled construction stock against the BNetzA storage commitments",
        "(rho and its band are modelled; the verdict is the decision column of the table)"]
    fig.suptitle("\n".join(suptitle_lines), fontsize=8.4, y=0.99)
    fig.tight_layout(rect=(0, 0.30, 1, 0.968))

    cap = fig.add_axes([0.005, 0.005, 0.99, 0.28])
    cap.axis("off")
    cap.text(0.005, 0.99, "\n".join(_wrap(rho_caption(frame), 140)), va="top", fontsize=5.5,
             color="0.12")

    written = []
    # same fixed SVG salt as figure 1 (repo rule 10)
    with matplotlib.rc_context({"svg.hashsalt": f"bo-{SEED}"}):
        for ext in ("svg", "png"):
            p = out_dir / f"pipeline_gap_rho.{ext}"
            fig.savefig(p, dpi=130, metadata={"Date": None})  # no timestamp: reproducible
            written.append(p)
    plt.close(fig)
    return written


def write_figure_data(stock: pd.DataFrame, rho: pd.DataFrame,
                      out_dir: Path = RESULTS_SCENARIOS) -> list[Path]:
    """Write the two figure-data tables, so both figures rebuild from ``results/`` alone."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, df in ((FIGURE_DATA_STOCK.name, stock), (FIGURE_DATA_RHO.name, rho)):
        p = out_dir / name
        df.to_csv(p, index=False, float_format="%.6f")
        written.append(p)
    return written


# ---------------------------------------------------------------- main


def _read(path: Path, what: str) -> pd.DataFrame:
    if not path.exists():
        raise SystemExit(f"{what} not found: {path}. Run `python -m bo.scenarios.run` "
                         "(make scenarios) first.")
    return pd.read_csv(path)


def main() -> None:
    bands = _read(STOCK_CSV, "construction stock bands")
    rho = _read(RHO_CSV, "pipeline gap rho table")

    stock = stock_frame(bands)
    rho_cells = rho_frame(rho)
    rho_month = str(rho_cells.loc[rho_cells["commitment_set"] == COMMITMENT_SET_PRIMARY,
                                  "rho_month"].iloc[0])

    for p in write_figure_data(stock, rho_cells):
        print(f"wrote {p.relative_to(paths.REPO_ROOT)}")
    for p in draw_stock_bands(stock, rho_month) + draw_pipeline_gap_rho(rho_cells):
        print(f"wrote {p.relative_to(paths.REPO_ROOT)}")


if __name__ == "__main__":
    main()
