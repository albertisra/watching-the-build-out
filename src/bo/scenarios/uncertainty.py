"""Plan 7.5 uncertainty layer: Monte Carlo bands of the construction stock and the pipeline-gap ratio (SC8).

One replicate (B = `bo.models.design.N_BOOT` = 2,000 by default, plan Section 10 [D] A84 and plan 7.5; seed
`bo.paths.SEED`) draws, independently of every other replicate:

* the **construction indicator** of every (site, month) as a Bernoulli draw from the marginal posterior
  P(z_t in {Cl, UC}) of the SC9 posterior table. Months are drawn independently because the table stores
  posterior marginals only; the joint path correlation of the HMM posterior is not carried (limitation, SC8).
* the **capacity of every unmatched discovered site** from the A14 posterior predictive of
  `bo.scenarios.calibration`: one coefficient draw per replicate per (technology, track) fit, shared by all
  sites of the fit, plus an independent residual per site (SC5). Matched sites keep their observed registry
  capacity. The site's MWh is rescaled by the drawn-to-point MW ratio: the registered real-input interface
  carries one calibration table (capacity in MW), so the MWh conversion's own fit uncertainty is not carried
  separately (limitation, SC8).
* the **recall curve** once per (technology, replicate), piecewise-uniformly between the lo, point and hi
  curves of the reported 95 % band (`bo.models.recall_curve` writes lo and hi; NaN when the fit had no valid
  bootstrap replicate). The median draw is the point curve and no draw leaves the band; the tails beyond the
  band are not represented, because the curve file stores no replicates. A technology without a usable band
  falls back to the fixed point curve and is flagged in the ``recall_uncertainty`` column.
* the **spatial blocks**: the 50 km blocks of the sites (the SC9 ``block_id`` column, plan 4.1 A71) are
  resampled with replacement (plan Section 10), so a block drawn twice enters twice and the interval
  carries the site-level dependence.

`stock_band_table` writes U(t) by technology and month with 5/50/95 % bands (the plan 2.3 [D] A76
convention), for the recall-corrected primary and the uncorrected lower bound (SC4), quantity_type
"modelled"; `stock_band_state_table` adds the per-state grouping (plan 7.5 secondary outcome "U(t) by
state"; the SC9 ``state`` column), and the national table is the sum over the states.
`pipeline_gap_rho` writes rho = U(2025-12) / the 2025 BNetzA commitments (plan 7.5) in MW and
MWh, against the two 2025 sets and the two 2024 sets of the secondary 2024 comparison (SC12): the two
primary cells (MW, MWh) carry the Bonferroni level of plan
Section 10 (2 primary cells, 97.5 %) with plain 95 % columns alongside, the secondary cells plain 95 % and
the explicit exploratory flag; the point estimate is the draw median; the decision rule is plan 7.5's: supported
("much smaller") if the adjusted upper bound is below 0.25 [P] A83, evidence against if the adjusted lower
bound is >= 0.5, otherwise inconclusive; it belongs to rho alone, never to the secondary outcomes. rho
divides the battery stock, because the commitments are storage
commitments (plan 7.5, H4). `pipeline_secondary_outcomes` writes the remaining plan 7.5 secondary outcomes
on the same draws, plain 95 % and exploratory: the 2025 flow (the battery capacity of the sites whose
first drawn construction month falls in calendar 2025, divided by the 2025 commitments, against both 2025
sets) and the gap G = commitments - U(2025-12) (both 2025 sets). `planned_registry_capacity_table` writes
the registry "In Planung" stock at the cut-off (observed) next to them. The commitments are read from
``results/registry/bnetza_commitments.csv`` and the planned registry table from
``results/registry/registry_pipeline_planned_by_state.csv``; the numbers are never hardcoded here.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from bo import paths
from bo.models import design
from bo.scenarios import calibration as calibration_mod
from bo.scenarios import stock as stock_mod
from bo.scenarios._io import SchemaError, parse_month, refuse_columns, require_columns
from bo.scenarios.scenarios import SCENARIO_QUANTILES

# Plan 7.5: the primary outcome is rho = U(2025-12) / the 2025 commitments.
RHO_MONTH = "2025-12"
RHO_TECHNOLOGY = "battery"  # plan 7.5 H4: the commitments are storage commitments
# Plan 7.5 secondary outcome "2024 against the latest revision of the 2024 survey": the rho month of the
# 2024 commitment sets (SC12).
RHO_MONTH_2024 = "2024-12"
# Plan 7.5 secondary outcome "flows: 2025 starts against 2025 commitments": the calendar year of the flow.
FLOW_YEAR = 2025
# Plan Section 10: H4 has 2 primary cells, so the Bonferroni level is 97.5 %; secondary cells carry plain
# 95 % intervals and the exploratory flag. Plain 95 % columns are written alongside the adjusted ones.
H4_PRIMARY_CELLS = 2
PRIMARY_LEVEL = design.bonferroni_level(H4_PRIMARY_CELLS)
SECONDARY_LEVEL = 0.95
# Plan 7.5 decision rule [P] (A83): supported ("much smaller") if the adjusted upper bound of rho is below
# 0.25; evidence against if the adjusted lower bound is >= 0.5; otherwise inconclusive.
RHO_SUPPORTED_BELOW = 0.25
RHO_AGAINST_ABOVE = 0.5
DECISION_SUPPORTED = "supported (much smaller)"
DECISION_AGAINST = "evidence against"
DECISION_INCONCLUSIVE = "inconclusive"

# The commitment reference table. The four numbers live only in this CSV, never in code; the source column
# names the research file that verified them (plan 7.5 [F]).
COMMITMENTS_COLUMNS: tuple[str, ...] = (
    "commitment_set", "capacity_mw", "capacity_mwh", "reference", "source", "quantity_type")
COMMITMENTS_SOURCE = "docs/research/bnetza_storage_stats.md"
COMMITMENT_SET_PRIMARY = "2025_including_older_requests"  # plan 7.5 primary: the 2025 commitments
COMMITMENT_SET_SECONDARY = "2025_requests_only"  # plan 7.5 secondary: 2025 requests only
# Plan 7.5 secondary outcome "2024 against the latest revision of the 2024 survey" (SC12): the latest
# revision of the 2024 survey exists only as the year-on-year percentages of the 2025 survey, so the revised
# 2024 totals are implied by them (the derivation sits in the CSV reference column); the first release of
# fact 7 is the labelled alternative.
COMMITMENT_SET_2024_REVISED = "2024_implied_revision"
COMMITMENT_SET_2024_FIRST = "2024_first_release"
# Every commitment set with the U(t) month it is divided by (plan 7.5): the 2025 sets the plan's rho month,
# the 2024 sets the month of the 2024 comparison.
COMMITMENT_SET_RHO_MONTH: dict[str, str] = {
    COMMITMENT_SET_PRIMARY: RHO_MONTH,
    COMMITMENT_SET_SECONDARY: RHO_MONTH,
    COMMITMENT_SET_2024_REVISED: RHO_MONTH_2024,
    COMMITMENT_SET_2024_FIRST: RHO_MONTH_2024,
}
# The two sets the flow and the gap G divide by / subtract from (plan 7.5: "the 2025 commitments", the same
# two sets as rho).
COMMITMENT_SETS_2025: tuple[str, ...] = (COMMITMENT_SET_PRIMARY, COMMITMENT_SET_SECONDARY)

# The registry "In Planung" pipeline table (plan 7.5 secondary outcome "registry In Planung capacity",
# observed): a snapshot of the planned units per technology and federal state at the registry cut-off, no
# month dimension, written by the Phase 1 registry report (bo.data.registry_report, A70 T_x).
PLANNED_REGISTRY_COLUMNS: tuple[str, ...] = (
    "technology", "bundesland", "units", "gross_mw", "net_mw", "usable_mwh")
PLANNED_REGISTRY_TECHNOLOGIES: tuple[str, ...] = ("battery", "ground_pv")
PLANNED_REGISTRY_CSV = paths.RESULTS / "registry" / "registry_pipeline_planned_by_state.csv"
PLANNED_REGISTRY_NOTE = ("registry units with status In Planung at the registry cut-off (A70 T_x); "
                         "national sum over the federal states of "
                         "results/registry/registry_pipeline_planned_by_state.csv; no month dimension")

# Areas of the unmatched discovered sites whose capacity the A14 fit draws (plan 7.5: the footprint
# conversion for unmatched discovered sites). The commissioning year is filled by the producer per SC11.
AREA_COLUMNS: tuple[str, ...] = ("site_id", "area_m2", "commissioning_year", "technology", "track")

# How the recall uncertainty was treated, per technology, in the output tables.
RECALL_BAND_DRAWN = "drawn_from_band"
RECALL_FIXED = "fixed_curve"
RECALL_NONE = "no_curve"

INTERVAL = ("monte carlo: state-posterior draws, A14 posterior predictive, recall band draw, "
            "50 km block resampling; percentile")
# Plan 7.5: the scope mismatches are stated next to every ratio.
RHO_NOTE = ("commitments are binding offers, not signed contracts; they can sit at several sites per "
            "project, cover medium voltage and above and do not separate co-located storage; the stock "
            "covers utility-scale sites from 1 MW gross (plan 7.5)")
# The flow definition, appended to the scope note on the flow rows (plan 7.5 "flows: 2025 starts").
FLOW_NOTE = (f"the flow divides the capacity of the {RHO_TECHNOLOGY} sites whose first drawn construction "
             f"month inside the posterior window falls in calendar {FLOW_YEAR}; a site with no drawn start "
             "in the window counts as none, and a start before the window is censored")
OUTCOME_FLOW = "flow_2025_starts"
OUTCOME_GAP = "gap_g"

# Cap of the per-month indicator working set (elements), so a real-sized posterior table stays in memory.
# The draws depend only on the seed, not on the chunk size.
_CHUNK_ELEMENTS = 4_000_000


def load_commitments(source: Path | str | pd.DataFrame, what: str = "BNetzA commitments") -> pd.DataFrame:
    """Load and validate the commitment reference table (plan 7.5), from a path or a DataFrame.

    Refuses a wrong schema, a duplicated or unknown commitment set, a missing plan 7.5 set, non-positive
    values, an empty source or reference, and a quantity_type other than "observed" (the commitments are
    official statistics, plan Section 0). The table holds exactly the four plan 7.5 sets: the two 2025 sets
    of the primary outcome and the secondary "against 33.9 GW / 98.8 GWh" comparison, and the two 2024 sets
    of the secondary 2024 comparison (SC12; the reference column of the implied-revision row states its
    derivation).
    """
    if isinstance(source, pd.DataFrame):
        df = source.copy()
    else:
        p = Path(source)
        if not p.is_file():
            raise SchemaError(f"{what}: file not found: {p}")
        df = pd.read_csv(p)
    require_columns(df, COMMITMENTS_COLUMNS, what)
    refuse_columns(df, COMMITMENTS_COLUMNS, what)
    for col in ("capacity_mw", "capacity_mwh"):
        v = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype="float64")
        if not (np.isfinite(v).all() and (v > 0).all()):
            raise SchemaError(f"{what}: {col} must be finite and > 0 (a commitment total)")
        df[col] = v
    for col in ("reference", "source"):
        if df[col].isna().any() or (df[col].astype(str).str.len() == 0).any():
            raise SchemaError(f"{what}: {col} must not be empty; the commitments cite their source")
    if (df["quantity_type"].astype(str) != "observed").any():
        raise SchemaError(f"{what}: quantity_type must be 'observed' on every row (plan Section 0: the "
                          "commitments are official statistics, not a model output)")
    dup = df.duplicated(subset=["commitment_set"], keep=False)
    if dup.any():
        raise SchemaError(f"{what}: {int(dup.sum())} duplicated commitment_set row(s); each set appears "
                          "exactly once")
    expected = set(COMMITMENT_SET_RHO_MONTH)
    missing = sorted(expected - set(df["commitment_set"].astype(str)))
    if missing:
        raise SchemaError(f"{what}: missing commitment set(s) {missing}; plan 7.5 divides by the 2025 "
                          "commitments (including older requests), by the 2025-requests-only total and, "
                          "in the secondary 2024 comparison, by both 2024 sets (SC12)")
    extra = sorted(set(df["commitment_set"].astype(str)) - expected)
    if extra:
        raise SchemaError(f"{what}: unknown commitment_set {extra}; the reference holds exactly the four "
                          "plan 7.5 sets (two of 2025, two of the 2024 comparison), and a new total needs "
                          "a conscious edit plus a register entry")
    return df.sort_values("commitment_set").reset_index(drop=True)


def load_planned_registry_capacity(source: Path | str | pd.DataFrame,
                                   what: str = "registry planned pipeline") -> pd.DataFrame:
    """Load and validate the registry "In Planung" pipeline table (plan 7.5 secondary outcome, observed),
    from a path or a DataFrame.

    One row per (technology, bundesland), exactly the registered columns (extras are refused): the Phase 1
    registry report writes it as a snapshot of the planned units at the registry cut-off, with no month
    dimension. Refuses an unknown technology or federal state, a missing bundesland, a non-integer or
    negative unit count, negative or non-finite capacities, a duplicated (technology, bundesland) row and an
    empty table. ``usable_mwh`` may be missing (the ground_pv rows of the committed table carry none).
    """
    if isinstance(source, pd.DataFrame):
        df = source.copy()
    else:
        p = Path(source)
        if not p.is_file():
            raise SchemaError(f"{what}: file not found: {p}")
        df = pd.read_csv(p)
    require_columns(df, PLANNED_REGISTRY_COLUMNS, what)
    refuse_columns(df, PLANNED_REGISTRY_COLUMNS, what)
    if df.empty:
        raise SchemaError(f"{what}: the table holds no row; the registry pipeline always holds planned units "
                          "(an empty snapshot means a broken producer, not zero capacity)")
    bad_tech = sorted(set(df["technology"].astype(str)) - set(PLANNED_REGISTRY_TECHNOLOGIES))
    if bad_tech:
        raise SchemaError(f"{what}: unknown technology {bad_tech}; the registry report writes "
                          f"{list(PLANNED_REGISTRY_TECHNOLOGIES)} (bo.data.registry_report)")
    if df["bundesland"].isna().any() or (df["bundesland"].astype(str).str.len() == 0).any():
        raise SchemaError(f"{what}: bundesland must not be missing; the table is keyed by federal state")
    bad_state = sorted(set(df["bundesland"].astype(str)) - set(design.REGION_OF_STATE))
    if bad_state:
        raise SchemaError(f"{what}: unknown federal state {bad_state}; expected the 16 states of "
                          "design.REGION_OF_STATE (A80)")
    units = pd.to_numeric(df["units"], errors="coerce")
    if units.isna().any() or (units < 0).any() or (units != units.round()).any():
        raise SchemaError(f"{what}: units must be a non-negative integer count")
    for col in ("gross_mw", "net_mw"):
        v = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype="float64")
        if not (np.isfinite(v).all() and (v >= 0).all()):
            raise SchemaError(f"{what}: {col} must be finite and >= 0")
        df[col] = v
    mwh = pd.to_numeric(df["usable_mwh"], errors="coerce")
    present = mwh.notna()
    if not (np.isfinite(mwh[present].to_numpy(dtype="float64")).all()
            and (mwh[present].to_numpy(dtype="float64") >= 0).all()):
        raise SchemaError(f"{what}: usable_mwh must be finite and >= 0 where present; it may be missing "
                          "(the ground_pv rows carry none)")
    dup = df.duplicated(subset=["technology", "bundesland"], keep=False)
    if dup.any():
        raise SchemaError(f"{what}: {int(dup.sum())} duplicated (technology, bundesland) row(s); a "
                          "double-appended file would double the planned stock")
    out = df.copy()
    out["units"] = units.astype("int64")
    out["usable_mwh"] = mwh
    return out.sort_values(["technology", "bundesland"]).reset_index(drop=True)


def planned_registry_capacity_table(planned: pd.DataFrame, source: str,
                                    quantity_type: str = "observed") -> pd.DataFrame:
    """The national sum per technology of the registry "In Planung" pipeline (plan 7.5 secondary outcome,
    observed): one row per technology with the units and capacities summed over the federal states.

    ``usable_mwh`` is summed only over the states that carry it; a technology without any usable_mwh value
    (ground_pv in the committed table) leaves the cell empty rather than zero, because storage energy is
    not defined for it, not zero. ``source`` names the input table in the output (rule 1).
    """
    df = load_planned_registry_capacity(planned)
    rows = []
    for tech in PLANNED_REGISTRY_TECHNOLOGIES:
        sub = df[df["technology"] == tech]
        if sub.empty:
            continue
        mwh = sub["usable_mwh"].dropna()
        rows.append({"technology": tech, "units": int(sub["units"].sum()),
                     "gross_mw": float(sub["gross_mw"].sum()),
                     "net_mw": float(sub["net_mw"].sum()),
                     "usable_mwh": float(mwh.sum()) if len(mwh) else None,
                     "n_states": int(sub["bundesland"].nunique()),
                     "quantity_type": quantity_type, "note": PLANNED_REGISTRY_NOTE, "source": source})
    return pd.DataFrame(rows)


def load_unmatched_areas(source: Path | str | pd.DataFrame,
                         what: str = "unmatched discovered-site areas") -> pd.DataFrame:
    """Load and validate the area table of the unmatched discovered sites, from a path or a DataFrame.

    One row per site, exactly the registered columns (extras are refused): a duplicated or missing
    site_id, a non-positive area, a commissioning year outside [1990, 2099] (A20, A21) or an unknown
    technology or track is refused by name. An empty table is valid: it says there is no unmatched site.
    """
    if isinstance(source, pd.DataFrame):
        df = source.copy()
    else:
        p = Path(source)
        if not p.is_file():
            raise SchemaError(f"{what}: file not found: {p}")
        df = pd.read_parquet(p)
    require_columns(df, AREA_COLUMNS, what)
    refuse_columns(df, AREA_COLUMNS, what)
    if df["site_id"].isna().any():
        raise SchemaError(f"{what}: site_id must not be missing")
    df["site_id"] = df["site_id"].astype(str)
    if len(df):
        bad_tech = sorted(set(df["technology"].astype(str)) - set(design.TECHNOLOGIES))
        if bad_tech:
            raise SchemaError(f"{what}: unknown technology {bad_tech}; expected {list(design.TECHNOLOGIES)}")
        bad_track = sorted(set(df["track"].astype(str)) - set(calibration_mod.TRACKS))
        if bad_track:
            raise SchemaError(f"{what}: unknown track {bad_track}; expected {list(calibration_mod.TRACKS)} "
                              "(KICKOFF 6.0)")
        area = pd.to_numeric(df["area_m2"], errors="coerce").to_numpy(dtype="float64")
        if not (np.isfinite(area).all() and (area > 0).all()):
            raise SchemaError(f"{what}: area_m2 must be finite and > 0 (the A14 fit is on the log scale)")
        year = pd.to_numeric(df["commissioning_year"], errors="coerce").to_numpy(dtype="float64")
        if not (np.isfinite(year).all() and (year >= calibration_mod.MIN_YEAR).all()
                and (year <= calibration_mod.MAX_YEAR).all()):
            raise SchemaError(f"{what}: commissioning_year must lie in "
                              f"[{calibration_mod.MIN_YEAR}, {calibration_mod.MAX_YEAR}] (A20, A21)")
    dup = df.duplicated(subset=["site_id"], keep=False)
    if dup.any():
        raise SchemaError(f"{what}: {int(dup.sum())} duplicated site_id row(s); each unmatched site enters "
                          "exactly once, and a double-appended file would double its drawn capacity")
    return df.sort_values("site_id").reset_index(drop=True)


@dataclass
class _CurveBand:
    """Interpolants of one technology's recall curve on the log10 size grid (ascending)."""

    xp: np.ndarray  # log10 size grid points
    point: np.ndarray  # the fitted recall at the grid points
    lo: np.ndarray | None  # band lower curve; None when the technology draws the fixed point curve
    hi: np.ndarray | None


def _curve_bands(curve: pd.DataFrame, technologies: tuple[str, ...]) -> dict[str, _CurveBand]:
    """Per-technology curve interpolants and their 95 % band (`bo.models.recall_curve` writes lo and hi).

    A band that is absent or NaN for a technology falls back to the fixed point curve (flagged by the
    caller); band values outside (0, 1] or with lo > hi are refused, like the recall column itself.
    """
    require_columns(curve, stock_mod.RECALL_CURVE_COLUMNS, "recall curve")
    if ("lo" in curve.columns) != ("hi" in curve.columns):
        raise SchemaError("recall curve: the band needs both lo and hi")
    has_band = "lo" in curve.columns and "hi" in curve.columns
    per_tech = "technology" in curve.columns
    out: dict[str, _CurveBand] = {}
    for tech in technologies:
        sub = curve[curve["technology"].astype(str) == tech] if per_tech else curve
        if sub.empty:
            raise SchemaError(f"recall curve: no curve for technology {tech!r} (plan 7.5 corrects every "
                              "technology in the stock)")
        sub = sub.sort_values("size")
        xp = np.log10(sub["size"].to_numpy(dtype="float64"))
        point = sub["recall"].to_numpy(dtype="float64")
        lo = hi = None
        if has_band:
            lov = sub["lo"].to_numpy(dtype="float64")
            hiv = sub["hi"].to_numpy(dtype="float64")
            if np.isfinite(lov).all() and np.isfinite(hiv).all():
                if not ((lov > 0).all() and (hiv <= 1).all() and (lov <= hiv).all()):
                    raise SchemaError(f"recall curve: the band of technology {tech!r} must satisfy "
                                      "0 < lo <= hi <= 1 (SC4 refuses a recall outside (0, 1])")
                lo, hi = lov, hiv
        out[tech] = _CurveBand(xp=xp, point=point, lo=lo, hi=hi)
    return out


def _banded_recall(u: np.ndarray, lo: np.ndarray, point: np.ndarray, hi: np.ndarray) -> np.ndarray:
    """The recall draw for band position ``u`` in [0, 1): half the mass on [lo, point], half on [point, hi],
    so the median draw is the point curve and no draw leaves the reported band. A point outside its band is
    clipped into it."""
    pt = np.clip(point, lo, hi)
    return np.where(u <= 0.5, lo + 2.0 * u * (pt - lo), pt + (2.0 * u - 1.0) * (hi - pt))


@dataclass
class StockMC:
    """Monte Carlo draws of U(t): variant -> technology -> (MW (B, T), MWh (B, T)), months ascending.

    ``state_pairs`` and ``state_bands`` carry the plan 7.5 secondary outcome "U(t) by state": the sorted
    (technology, state) pairs of the posterior table (the SC9 ``state`` column) and, per variant and pair,
    the 5/50/95 % quantiles the draw loop computed on the way, as (MW (T, Q), MWh (T, Q)) arrays. The
    quantiles are computed per month inside the loop instead of storing per-state draws, so the memory
    stays that of the national draws; per replicate the national U(t) is exactly the sum over the states,
    because every site-month row belongs to exactly one state.

    ``flow_2025`` carries the plan 7.5 secondary outcome "flows: 2025 starts": per variant the
    (MW (B,), MWh (B,)) sums of the battery capacity of the sites whose first drawn construction month
    falls in calendar 2025 (a site with no drawn start in the window counts as none).
    """

    months: list[pd.Period]
    technologies: tuple[str, ...]
    n_draws: int
    n_blocks: int
    recall_uncertainty: dict[str, str]  # technology -> RECALL_* flag
    draws: dict[str, dict[str, tuple[np.ndarray, np.ndarray]]]
    state_pairs: tuple[tuple[str, str], ...]
    state_bands: dict[str, dict[tuple[str, str], tuple[np.ndarray, np.ndarray]]]
    flow_2025: dict[str, tuple[np.ndarray, np.ndarray]]


def monte_carlo_stock(posteriors: Path | str | pd.DataFrame, recall_curve: Path | str | pd.DataFrame | None,
                      calibration_table: Path | str | pd.DataFrame | None = None,
                      unmatched_areas: Path | str | pd.DataFrame | None = None,
                      n_draws: int | None = None, seed: int = paths.SEED) -> StockMC:
    """Draw the plan 7.5 Monte Carlo replicates of U(t) (see the module docstring for the draw structure).

    Requires the ``block_id`` column of the posterior table (the 50 km block per site, SC9); refuses it
    missing by name. With ``recall_curve`` the recall-corrected primary variant is drawn as well as the
    uncorrected lower bound; without it only the lower bound exists. On the way the loop also records the
    per-state 5/50/95 % bands (plan 7.5 secondary outcome "U(t) by state") and the per-replicate 2025
    start flows (the secondary "flows" outcome): the first drawn construction month of a site inside the
    window, a site with no drawn start counting as none.
    """
    post = stock_mod.load_posteriors(posteriors)
    require_columns(post, ("block_id",), "state posteriors for the Monte Carlo (SC8)")
    if post.empty:
        raise SchemaError("state posteriors: the table holds no (site, month) row")
    post["site_id"] = post["site_id"].astype(str)
    b = design.N_BOOT if n_draws is None else int(n_draws)
    if b < 1:
        raise SchemaError(f"Monte Carlo: n_draws must be >= 1, got {b}")
    techs = tuple(t for t in design.TECHNOLOGIES if (post["technology"] == t).any())
    if not techs:
        raise SchemaError("state posteriors: no site of a known technology")

    primary = recall_curve is not None
    bands = _curve_bands(stock_mod.load_recall_curve(recall_curve), techs) if primary else {}
    recall_flag = {t: (RECALL_BAND_DRAWN if bands[t].lo is not None else RECALL_FIXED) for t in techs} \
        if primary else {t: RECALL_NONE for t in techs}

    # Blocks: the 50 km blocks are resampled with replacement (plan Section 10); a site enters a replicate
    # as many times as its block was drawn, so the site-level dependence is carried.
    site_block = post.groupby("site_id")["block_id"].first()
    blocks = sorted(site_block.astype(str).unique())
    n_blocks = len(blocks)
    block_code = {blk: i for i, blk in enumerate(blocks)}
    rng_blocks = np.random.default_rng([seed, 23])
    idx = rng_blocks.integers(0, n_blocks, size=(b, n_blocks))
    counts = np.bincount((idx + np.arange(b)[:, None] * n_blocks).ravel(),
                         minlength=b * n_blocks).reshape(b, n_blocks)

    # Capacity of the unmatched discovered sites: A14 posterior predictive draws (SC5), draw index aligned
    # with the replicate. Matched sites keep their observed registry capacity.
    areas = load_unmatched_areas(unmatched_areas) if unmatched_areas is not None else pd.DataFrame(
        columns=list(AREA_COLUMNS))
    cap_draws: dict[str, np.ndarray] = {}
    if len(areas):
        if calibration_table is None:
            raise SchemaError("unmatched discovered-site areas: the A14 calibration table is required to "
                              "draw their capacity (plan 7.5, SC8)")
        unknown = sorted(set(areas["site_id"]) - set(post["site_id"]))
        if unknown:
            raise SchemaError(f"unmatched discovered-site areas: site(s) {unknown[:5]} are not in the "
                              "posterior table; an area row turns a posterior site into an unmatched one")
        site_mw = post.groupby("site_id")["capacity_mw"].first()
        bad = sorted(s for s in areas["site_id"] if not site_mw.get(s, 0.0) > 0)
        if bad:
            raise SchemaError(f"unmatched discovered-site areas: site(s) {bad[:5]} carry capacity_mw <= 0 in "
                              "the posterior table; the MWh rescale divides by it (SC8)")
        fits = calibration_mod.fit_calibration(calibration_table)
        rng_cal = np.random.default_rng([seed, 21])
        for (tech, track), g in areas.groupby(["technology", "track"], sort=True):
            if (tech, track) not in fits:
                raise SchemaError(f"unmatched discovered-site areas: no A14 fit for ({tech!r}, {track!r}); "
                                  "the calibration table does not cover the group (SC5)")
            d = fits[(tech, track)].capacity_draws(g, b, rng_cal)
            wide = d.pivot(index="draw", columns="site_id", values="capacity")
            for sid in wide.columns:
                cap_draws[str(sid)] = wide[sid].to_numpy(dtype="float64")

    # Band position per (technology, replicate), drawn in the fixed design order so the stream never depends
    # on which technology carries a band.
    rng_recall = np.random.default_rng([seed, 22])
    u_band = {t: rng_recall.random(b) for t in design.TECHNOLOGIES}

    grouped = dict(list(post.groupby("month", sort=True)))
    months = list(grouped)
    variants = ((stock_mod.VARIANT_PRIMARY,) if primary else ()) + (stock_mod.VARIANT_LOWER,)
    draws = {v: {t: (np.zeros((b, len(months))), np.zeros((b, len(months)))) for t in techs}
              for v in variants}

    # Plan 7.5 secondary outcome "U(t) by state": every site-month row belongs to exactly one state (SC9),
    # so per replicate the national U(t) is the sum over the (technology, state) pairs. The quantiles are
    # computed per month inside the loop and stored as (T, Q) arrays, not as per-state draws, so the
    # memory stays that of the national draws.
    state_pairs = tuple(sorted(set(zip(post["technology"].astype(str), post["state"].astype(str)))))
    state_bands = {v: {pair: (np.zeros((len(months), len(SCENARIO_QUANTILES))),
                        np.zeros((len(months), len(SCENARIO_QUANTILES)))) for pair in state_pairs}
                   for v in variants}
    # Plan 7.5 secondary outcome "flows: 2025 starts": the capacity of the sites whose first drawn
    # construction month (the Bernoulli indicator draws below) falls in calendar 2025. ``started`` tracks,
    # per replicate and site, whether a construction month was already drawn; the months iterate ascending,
    # so a site counts once, at its first drawn month.
    flow_2025 = {v: (np.zeros(b), np.zeros(b)) for v in variants}
    site_ids_all = sorted(post["site_id"].astype(str).unique())
    site_code = {s: i for i, s in enumerate(site_ids_all)}
    started = np.zeros((b, len(site_ids_all)), dtype=bool)

    rng_ind = np.random.default_rng([seed, 24])
    site_block_code = site_block.astype(str).map(block_code)
    for ti, month in enumerate(months):
        g = grouped[month]
        n_rows = len(g)
        p = g["p_construction"].to_numpy(dtype="float64")
        codes = g["site_id"].map(site_block_code).to_numpy(dtype=np.int64)
        mw_point = g["capacity_mw"].to_numpy(dtype="float64")
        mwh_point = g["capacity_mwh"].to_numpy(dtype="float64")
        tech_arr = g["technology"].astype(str).to_numpy()
        state_arr = g["state"].astype(str).to_numpy()
        sids = g["site_id"].to_numpy(dtype=object)
        unmatched = [j for j in range(n_rows) if sids[j] in cap_draws]
        cols_of = {t: np.flatnonzero(tech_arr == t) for t in techs}
        cols_state = {(t, s): np.flatnonzero((tech_arr == t) & (state_arr == s))
                      for t in techs for s in set(state_arr)}
        in_flow_year = month.year == FLOW_YEAR
        state_tmp = {(v, pair): [np.zeros(b), np.zeros(b)] for v in variants for pair in state_pairs}
        site_pos = g["site_id"].map(site_code).to_numpy(dtype=np.int64)
        chunk = max(1, _CHUNK_ELEMENTS // max(n_rows, 1))
        for c0 in range(0, b, chunk):
            c1 = min(b, c0 + chunk)
            ind = rng_ind.random((c1 - c0, n_rows)) < p[None, :]
            mult = counts[c0:c1][:, codes]
            mw = np.tile(mw_point, (c1 - c0, 1))
            mwh = np.tile(mwh_point, (c1 - c0, 1))
            for j in unmatched:
                # Unmatched site: the A14 draw replaces MW; MWh keeps the point estimate's
                # energy-to-power ratio (SC8).
                mw[:, j] = cap_draws[sids[j]][c0:c1]
                mwh[:, j] = mwh_point[j] * (mw[:, j] / mw_point[j])
            if primary:
                rec = np.empty((c1 - c0, n_rows))
                for t in techs:
                    cols = cols_of[t]
                    if not len(cols):
                        continue
                    band = bands[t]
                    x = np.log10(mw[:, cols])
                    pt = np.interp(x.ravel(), band.xp, band.point).reshape(x.shape)
                    if band.lo is None:
                        rec[:, cols] = pt
                    else:
                        lo = np.interp(x.ravel(), band.xp, band.lo).reshape(x.shape)
                        hi = np.interp(x.ravel(), band.xp, band.hi).reshape(x.shape)
                        rec[:, cols] = _banded_recall(u_band[t][c0:c1, None], lo, pt, hi)
            if in_flow_year:
                # Flow of this chunk: a site enters once, at its first drawn construction month, weighted
                # by its block multiplier like the stock (plan Section 10); only the battery sites enter,
                # because the commitments are storage commitments (plan 7.5).
                newly = ind & ~started[c0:c1][:, site_pos]
                bcols = cols_of.get(RHO_TECHNOLOGY, np.array([], dtype=np.int64))
                if len(bcols):
                    w_fl = newly[:, bcols] * mult[:, bcols]
                    flow_2025[stock_mod.VARIANT_LOWER][0][c0:c1] = np.einsum(
                        "ij,ij->i", w_fl, mw[:, bcols])
                    flow_2025[stock_mod.VARIANT_LOWER][1][c0:c1] = np.einsum(
                        "ij,ij->i", w_fl, mwh[:, bcols])
                    if primary:
                        inv_fl = 1.0 / rec[:, bcols]
                        flow_2025[stock_mod.VARIANT_PRIMARY][0][c0:c1] = np.einsum(
                            "ij,ij,ij->i", w_fl, mw[:, bcols], inv_fl)
                        flow_2025[stock_mod.VARIANT_PRIMARY][1][c0:c1] = np.einsum(
                            "ij,ij,ij->i", w_fl, mwh[:, bcols], inv_fl)
            for t in techs:
                cols = cols_of[t]
                if not len(cols):
                    continue
                w = ind[:, cols] * mult[:, cols]
                lo_arr, hi_arr = draws[stock_mod.VARIANT_LOWER][t]
                lo_arr[c0:c1, ti] = np.einsum("ij,ij->i", w, mw[:, cols])
                hi_arr[c0:c1, ti] = np.einsum("ij,ij->i", w, mwh[:, cols])
                if primary:
                    pm, pmh = draws[stock_mod.VARIANT_PRIMARY][t]
                    inv = 1.0 / rec[:, cols]
                    pm[c0:c1, ti] = np.einsum("ij,ij,ij->i", w, mw[:, cols], inv)
                    pmh[c0:c1, ti] = np.einsum("ij,ij,ij->i", w, mwh[:, cols], inv)
                for s, cols_ts in ((s, c) for (tt, s), c in cols_state.items() if tt == t):
                    if not len(cols_ts):
                        continue
                    w_ts = ind[:, cols_ts] * mult[:, cols_ts]
                    st = state_tmp[(stock_mod.VARIANT_LOWER, (t, s))]
                    st[0][c0:c1] = np.einsum("ij,ij->i", w_ts, mw[:, cols_ts])
                    st[1][c0:c1] = np.einsum("ij,ij->i", w_ts, mwh[:, cols_ts])
                    if primary:
                        stp = state_tmp[(stock_mod.VARIANT_PRIMARY, (t, s))]
                        inv_ts = 1.0 / rec[:, cols_ts]
                        stp[0][c0:c1] = np.einsum("ij,ij,ij->i", w_ts, mw[:, cols_ts], inv_ts)
                        stp[1][c0:c1] = np.einsum("ij,ij,ij->i", w_ts, mwh[:, cols_ts], inv_ts)
            started[c0:c1][:, site_pos] = started[c0:c1][:, site_pos] | ind
        for v in variants:
            for pair in state_pairs:
                mw_q, mwh_q = state_bands[v][pair]
                st = state_tmp[(v, pair)]
                mw_q[ti] = np.quantile(st[0], SCENARIO_QUANTILES)
                mwh_q[ti] = np.quantile(st[1], SCENARIO_QUANTILES)
    return StockMC(months=months, technologies=techs, n_draws=b, n_blocks=n_blocks,
                   recall_uncertainty=recall_flag, draws=draws, state_pairs=state_pairs,
                   state_bands=state_bands, flow_2025=flow_2025)


def stock_band_table(mc: StockMC, quantity_type: str = "modelled") -> pd.DataFrame:
    """U(t) by technology and month with 5/50/95 % bands, long format, aggregates only (plan Section 8).

    One row per (month, technology, variant, quantile); the variants are the recall-corrected primary and
    the uncorrected lower bound (SC4); every row states n_draws, n_blocks, the recall treatment, the
    interval method and the quantity type.
    """
    rows = []
    for ti, month in enumerate(mc.months):
        for tech in mc.technologies:
            for variant, by_tech in mc.draws.items():
                mw, mwh = by_tech[tech]
                for q in SCENARIO_QUANTILES:
                    rows.append({"month": str(month), "technology": tech, "variant": variant, "quantile": q,
                                 "capacity_mw": float(np.quantile(mw[:, ti], q)),
                                 "capacity_mwh": float(np.quantile(mwh[:, ti], q)),
                                 "quantity_type": quantity_type, "n_draws": mc.n_draws,
                                 "n_blocks": mc.n_blocks,
                                 "recall_uncertainty": mc.recall_uncertainty[tech], "interval": INTERVAL})
    return pd.DataFrame(rows)


def stock_band_state_table(mc: StockMC, quantity_type: str = "modelled") -> pd.DataFrame:
    """U(t) by state, technology and month with 5/50/95 % bands (plan 7.5 secondary outcome "U(t) by
    state"; the SC9 ``state`` column, "unknown" for a missing state), long format, aggregates only.

    One row per (month, technology, state, variant, quantile) for every (technology, state) pair the
    posterior table holds; a pair absent in a month carries zeros, like the national table. Per replicate
    the national U(t) is exactly the sum over the states, because every site-month row belongs to exactly
    one state, so `stock_band_table` is the sum of this table over ``state``. Every row is a secondary
    result of plan 7.5 and carries the explicit exploratory flag (plan Section 10).
    """
    rows = []
    for ti, month in enumerate(mc.months):
        for tech, state in mc.state_pairs:
            for variant in mc.draws:
                mw_q, mwh_q = mc.state_bands[variant][(tech, state)]
                for qi, q in enumerate(SCENARIO_QUANTILES):
                    rows.append({"month": str(month), "technology": tech, "state": state,
                                 "variant": variant, "quantile": q,
                                 "capacity_mw": float(mw_q[ti, qi]),
                                 "capacity_mwh": float(mwh_q[ti, qi]),
                                 "quantity_type": quantity_type, "n_draws": mc.n_draws,
                                 "n_blocks": mc.n_blocks, "exploratory": True,
                                 "recall_uncertainty": mc.recall_uncertainty[tech], "interval": INTERVAL})
    return pd.DataFrame(rows)


def pipeline_gap_rho(mc: StockMC, commitments: Path | str | pd.DataFrame,
                     quantity_type: str = "modelled") -> pd.DataFrame:
    """rho = U(t) / the BNetzA commitments (plan 7.5), one row per (commitment set, unit).

    The sets and their U(t) months are the registered four of ``COMMITMENT_SET_RHO_MONTH``: the primary
    outcome rho = U(2025-12) / the 2025 commitments including answers to older requests, the secondary
    2025-requests-only set at the same month (plan 7.5 secondary outcome "the same against 33.9 GW and
    98.8 GWh"), and the two 2024 sets of the secondary 2024 comparison (SC12) at 2024-12: the implied
    revision of the 2025 survey's year-on-year percentages primary, the first release the labelled
    alternative. The two primary cells (MW, MWh) carry the Bonferroni level of plan Section 10
    (2 primary cells, 97.5 %) in ``lo_adjusted``/``hi_adjusted`` and plain 95 % columns alongside; every
    secondary cell carries its unadjusted 95 % level and the explicit exploratory flag (plan Section 10).
    The decision column reads plan 7.5: supported ("much smaller") if the adjusted upper bound is below
    0.25 (A83), evidence against if the adjusted lower bound is >= 0.5, otherwise inconclusive; the rule
    belongs to rho, so it is computed on every row of this table and on no other output.
    """
    comm = load_commitments(commitments)
    if stock_mod.VARIANT_PRIMARY not in mc.draws:
        raise SchemaError("rho: plan 7.5 divides the recall-corrected primary stock; rebuild the Monte "
                          "Carlo with the Track A recall curve (SC4)")
    if RHO_TECHNOLOGY not in mc.draws[stock_mod.VARIANT_PRIMARY]:
        raise SchemaError(f"rho: the posterior table holds no {RHO_TECHNOLOGY} site; the commitments are "
                          "storage commitments, so H4 divides the battery stock (plan 7.5)")
    rows = []
    for set_name, rho_month in COMMITMENT_SET_RHO_MONTH.items():
        crow = comm[comm["commitment_set"] == set_name].iloc[0]
        month = parse_month(rho_month, "rho month")
        if month not in mc.months:
            raise SchemaError(f"rho: the month of commitment set {set_name!r}, {month}, is not a month "
                              f"of the posterior table ({mc.months[0]} to {mc.months[-1]}); the 2025 "
                              f"sets divide U({RHO_MONTH}) and the 2024 sets U({RHO_MONTH_2024}) "
                              "(plan 7.5, SC12)")
        ti = mc.months.index(month)
        u_mw = mc.draws[stock_mod.VARIANT_PRIMARY][RHO_TECHNOLOGY][0][:, ti]
        u_mwh = mc.draws[stock_mod.VARIANT_PRIMARY][RHO_TECHNOLOGY][1][:, ti]
        is_primary = set_name == COMMITMENT_SET_PRIMARY
        level = PRIMARY_LEVEL if is_primary else SECONDARY_LEVEL
        a_level = (1.0 - level) / 2.0
        for unit, u, denom in (("mw", u_mw, crow["capacity_mw"]), ("mwh", u_mwh, crow["capacity_mwh"])):
            r = u / denom
            lo_95, hi_95 = np.quantile(r, [0.025, 0.975])
            lo, hi = np.quantile(r, [a_level, 1.0 - a_level])
            if hi < RHO_SUPPORTED_BELOW:
                decision = DECISION_SUPPORTED
            elif lo >= RHO_AGAINST_ABOVE:
                decision = DECISION_AGAINST
            else:
                decision = DECISION_INCONCLUSIVE
            rows.append({"rho_month": str(month), "technology": RHO_TECHNOLOGY,
                         "variant": stock_mod.VARIANT_PRIMARY, "commitment_set": set_name, "unit": unit,
                         "is_primary": is_primary, "level": level, "exploratory": not is_primary,
                         "rho": float(np.median(r)),
                         "lo_95": float(lo_95), "hi_95": float(hi_95), "lo_adjusted": float(lo),
                         "hi_adjusted": float(hi), "decision": decision, "commitments": float(denom),
                         "commitments_quantity_type": "observed", "n_draws": mc.n_draws,
                         "n_blocks": mc.n_blocks,
                         "recall_uncertainty": mc.recall_uncertainty[RHO_TECHNOLOGY],
                         "interval": INTERVAL, "quantity_type": quantity_type, "note": RHO_NOTE,
                         "commitments_source": str(crow["source"])})
    return pd.DataFrame(rows)


def pipeline_secondary_outcomes(mc: StockMC, commitments: Path | str | pd.DataFrame,
                                quantity_type: str = "modelled") -> pd.DataFrame:
    """The plan 7.5 secondary outcomes that are not rho cells, one row per (outcome, commitment set, unit).

    Two outcomes, both against the two 2025 commitment sets on the battery stock (the commitments are
    storage commitments, plan 7.5): the flow (outcome ``flow_2025_starts``), the capacity of the sites
    whose first drawn construction month inside the posterior window falls in calendar 2025 divided by the
    commitments, computed from the same Bernoulli indicator draws as the stock; and the gap
    (outcome ``gap_g``), commitments minus the same recall-corrected U(2025-12) draws rho divides, so
    G = commitments x (1 - rho) row by row. Every row is secondary: plain 95 % percentile intervals and
    the explicit exploratory flag (plan Section 10), no decision column, because the plan's decision rule
    belongs to rho alone. The point estimate is the draw median, as in the rho table.
    """
    comm = load_commitments(commitments)
    if stock_mod.VARIANT_PRIMARY not in mc.draws:
        raise SchemaError("secondary outcomes: plan 7.5 states them on the recall-corrected stock; "
                          "rebuild the Monte Carlo with the Track A recall curve (SC4)")
    if RHO_TECHNOLOGY not in mc.draws[stock_mod.VARIANT_PRIMARY]:
        raise SchemaError(f"secondary outcomes: the posterior table holds no {RHO_TECHNOLOGY} site; the "
                          "commitments are storage commitments (plan 7.5)")
    if not any(m.year == FLOW_YEAR for m in mc.months):
        raise SchemaError(f"secondary outcomes: the posterior table holds no month of calendar "
                          f"{FLOW_YEAR}, so no drawn construction start can fall in the flow year "
                          "(plan 7.5 flows); a flow of structural zeros would not be a result")
    month = parse_month(RHO_MONTH, "gap month")
    if month not in mc.months:
        raise SchemaError(f"secondary outcomes: the gap month {month} is not a month of the posterior "
                          f"table ({mc.months[0]} to {mc.months[-1]}); G = commitments - U({RHO_MONTH}) "
                          "on the same draws as rho (plan 7.5)")
    ti = mc.months.index(month)
    u_mw = mc.draws[stock_mod.VARIANT_PRIMARY][RHO_TECHNOLOGY][0][:, ti]
    u_mwh = mc.draws[stock_mod.VARIANT_PRIMARY][RHO_TECHNOLOGY][1][:, ti]
    flow_mw, flow_mwh = mc.flow_2025[stock_mod.VARIANT_PRIMARY]
    rows = []
    for set_name in COMMITMENT_SETS_2025:
        crow = comm[comm["commitment_set"] == set_name].iloc[0]
        outcomes = (
            (OUTCOME_GAP, str(month),
             (crow["capacity_mw"] - u_mw, crow["capacity_mwh"] - u_mwh), RHO_NOTE),
            (OUTCOME_FLOW, f"calendar {FLOW_YEAR}",
             (flow_mw / crow["capacity_mw"], flow_mwh / crow["capacity_mwh"]),
             RHO_NOTE + "; " + FLOW_NOTE),
        )
        for outcome, period, draws, note in outcomes:
            for unit, d in zip(("mw", "mwh"), draws):
                lo, hi = np.quantile(d, [(1.0 - SECONDARY_LEVEL) / 2.0,
                                         1.0 - (1.0 - SECONDARY_LEVEL) / 2.0])
                rows.append({"outcome": outcome, "period": period, "technology": RHO_TECHNOLOGY,
                             "variant": stock_mod.VARIANT_PRIMARY, "commitment_set": set_name,
                             "unit": unit, "is_primary": False, "level": SECONDARY_LEVEL,
                             "exploratory": True, "value": float(np.median(d)),
                             "lo_95": float(lo), "hi_95": float(hi),
                             "commitments": float(crow["capacity_mwh"] if unit == "mwh"
                                                  else crow["capacity_mw"]),
                             "commitments_quantity_type": "observed", "n_draws": mc.n_draws,
                             "n_blocks": mc.n_blocks,
                             "recall_uncertainty": mc.recall_uncertainty[RHO_TECHNOLOGY],
                             "interval": INTERVAL, "quantity_type": quantity_type, "note": note,
                             "commitments_source": str(crow["source"])})
    return pd.DataFrame(rows)
