"""Operational-capacity scenarios for the next 12 to 24 months (KICKOFF 6.5; analysis plan 7.4, 7.5; A15).

For every site in the construction pipeline (detected start month, capacity, technology) the completion month is
drawn as start + D, with D drawn from the duration draws of the site's technology and size class (plan 7.4
output). The commissioning month is completion + (C - E), drawn from the lag draws (plan 7.4: completion to
commissioning). Operational capacity in month m is the capacity of the sites commissioned on or before m.

Two rules of this module are registered as assumptions SC2 to SC6 in ``docs/assumptions.md`` Part 15:

* A pipeline site is under construction at the anchor month, so its duration draw is conditioned on
  D > anchor - start; an unconditional draw could complete the site in the observed past, which contradicts the
  observation it enters the pipeline with. When a cell holds no draw beyond the elapsed time the fallback rule
  is selectable (SC2): ``next_month`` (the default), completion in the first month after the anchor, the
  earliest completion the observation allows, or ``cell_max``, D = the cell maximum; the plan's analogue is
  that unidentified tail quantities are bounds (plan 7.3). The number of fallback sites is the ``n_fallback``
  column of the scenario table.
* D and C - E are drawn independently. The plan estimates them as separate distributions (7.4) and their
  dependence is not identified from the data.

The horizon is A15's 12 to 24 months, written as one table whose first 12 months per group are the 12-month cut.
The Monte Carlo uses B = `bo.models.design.N_BOOT` replicates (plan Section 10 [D] A84; plan 7.5: Monte Carlo
with 2,000 draws) and the seed `bo.paths.SEED`; the bands are the 5, 50 and 95 percent quantiles (the plan's
posterior interval convention, plan 2.3 [D] A76). Scenario paths are modelled (plan Section 0).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from bo import paths
from bo.models import design
from bo.scenarios._io import SchemaError, index_month, month_index, parse_month, require_columns
from bo.scenarios.durations import load_duration_draws, validate_draw_table

# Schema of the construction pipeline table: one row per site under construction at the anchor month.
PIPELINE_COLUMNS: tuple[str, ...] = ("site_id", "start_month", "capacity_mw", "capacity_mwh", "technology")
# Schema of the completion-to-commissioning lag draw table (C - E, plan 7.4), same shape as the duration draws.
LAG_DRAW_COLUMNS: tuple[str, ...] = ("technology", "size_class", "draw", "lag_months")

HORIZON_MONTHS = 24  # A15: scenario horizon 12 to 24 months; the 12-month cut is the first half of the table
SCENARIO_QUANTILES: tuple[float, ...] = (0.05, 0.50, 0.95)  # plan 2.3 interval convention [D] A76
TOTAL = "total"
# SC2 fallback rules for a cell that holds no draw beyond the elapsed time.
FALLBACK_NEXT_MONTH = "next_month"  # default: completion in the first month after the anchor
FALLBACK_CELL_MAX = "cell_max"  # variant: D = the cell maximum
FALLBACK_RULES: tuple[str, ...] = (FALLBACK_NEXT_MONTH, FALLBACK_CELL_MAX)


def load_lag_draws(source: Path | str | pd.DataFrame, what: str = "lag draws") -> pd.DataFrame:
    """Load and validate the completion-to-commissioning lag draw table, from a path or a DataFrame."""
    if isinstance(source, pd.DataFrame):
        return validate_draw_table(source.copy(), "lag_months", what, columns=LAG_DRAW_COLUMNS)
    p = Path(source)
    if not p.is_file():
        raise SchemaError(f"{what}: file not found: {p}")
    return validate_draw_table(pd.read_parquet(p), "lag_months", what, columns=LAG_DRAW_COLUMNS)


def load_pipeline(source: Path | str | pd.DataFrame, what: str = "pipeline") -> pd.DataFrame:
    """Load and validate the construction pipeline table, from a path or a DataFrame.

    Refuses missing columns, unknown technologies, missing or negative capacities, unparseable start months,
    a missing or duplicated site_id and an empty table. The size class is derived from ``capacity_mw`` (plan
    2.2, A80) when the table carries none. Rows are sorted by ``site_id`` so the draws do not depend on the
    input order.
    """
    if isinstance(source, pd.DataFrame):
        df = source.copy()
    else:
        p = Path(source)
        if not p.is_file():
            raise SchemaError(f"{what}: file not found: {p}")
        df = pd.read_parquet(p)
    require_columns(df, PIPELINE_COLUMNS, what)
    bad_tech = sorted(set(df["technology"].astype(str)) - set(design.TECHNOLOGIES))
    if bad_tech:
        raise SchemaError(f"{what}: unknown technology {bad_tech}; expected {list(design.TECHNOLOGIES)}")
    for col in ("capacity_mw", "capacity_mwh"):
        v = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype="float64")
        if not (np.isfinite(v).all() and (v >= 0).all()):
            raise SchemaError(f"{what}: {col} must be finite and >= 0")
        df[col] = v
    if df["site_id"].isna().any():
        raise SchemaError(f"{what}: site_id must not be missing")
    if len(df) == 0:
        raise SchemaError(f"{what}: the pipeline holds no site")
    dup = df.duplicated(subset=["site_id"], keep=False)
    if dup.any():
        raise SchemaError(f"{what}: {int(dup.sum())} duplicated site_id row(s); the pipeline holds exactly "
                          "one row per site, and a double-appended file would double its capacity")
    out = df.sort_values("site_id").reset_index(drop=True)
    out["start_month"] = [parse_month(m, what) for m in out["start_month"]]
    if "size_class" in out:
        if out["size_class"].isna().any():
            raise SchemaError(f"{what}: size_class must not be missing")
        out["size_class"] = out["size_class"].astype(str)
    else:
        from bo.scenarios.stock import (
            size_class_of,  # local import: stock imports durations, not this module
        )
        out["size_class"] = size_class_of(out["capacity_mw"])
    return out


@dataclass
class CommissioningDraws:
    """Per-site Monte Carlo commissioning months, in units of months after the anchor month."""

    offsets: np.ndarray  # (n_sites, n_replicates) commissioning month index minus the anchor month index
    site_ids: list[str]  # row order of `offsets`: the pipeline sorted by site_id
    n_replicates: int
    n_fallback: int  # sites whose cell held no draw beyond the elapsed time (unidentified tail, SC2)
    cells: list[str] = field(default_factory=list)  # "technology/size_class" cells the draws came from


def commissioning_draws(pipeline: Path | str | pd.DataFrame, duration_draws: Path | str | pd.DataFrame,
                        lag_draws: Path | str | pd.DataFrame, anchor_month,
                        n_replicates: int | None = None, condition_on_incomplete: bool = True,
                        fallback: str = FALLBACK_NEXT_MONTH, seed: int = paths.SEED) -> CommissioningDraws:
    """Draw commissioning offsets (months after the anchor) for every pipeline site, B replicates per site.

    Draws are taken in the sorted site order, duration before lag, so the result depends only on the seed.
    ``fallback`` picks the SC2 rule for a cell with no draw beyond the elapsed time: ``next_month`` (default)
    or ``cell_max``.
    """
    if fallback not in FALLBACK_RULES:
        raise SchemaError(f"pipeline: fallback must be one of {list(FALLBACK_RULES)}, got {fallback!r} (SC2)")
    pipe = load_pipeline(pipeline)
    durations = load_duration_draws(duration_draws)
    lags = load_lag_draws(lag_draws)
    b = int(design.N_BOOT if n_replicates is None else n_replicates)
    if b < 1:
        raise SchemaError(f"pipeline: n_replicates must be >= 1, got {b}")
    anchor = parse_month(anchor_month, "anchor month")
    anchor_idx = month_index(anchor)
    start_idx = np.array([month_index(p) for p in pipe["start_month"]], dtype=np.int64)
    if (start_idx > anchor_idx).any():
        bad = pipe.loc[start_idx > anchor_idx, "site_id"].tolist()[:5]
        raise SchemaError(f"pipeline: site(s) {bad} start after the anchor month {anchor}; the pipeline holds "
                          "sites under construction at the anchor (plan 7.5)")
    elapsed = anchor_idx - start_idx  # months the site has been under construction at the anchor
    d_cells = {k: g["duration_months"].to_numpy(dtype="float64")
               for k, g in durations.groupby(["technology", "size_class"], sort=True)}
    l_cells = {k: g["lag_months"].to_numpy(dtype="float64")
               for k, g in lags.groupby(["technology", "size_class"], sort=True)}
    rng = np.random.default_rng([seed, 7])
    offsets = np.empty((len(pipe), b), dtype=np.int64)
    n_fallback = 0
    used_cells: set[str] = set()
    for i, row in enumerate(pipe.itertuples(index=False)):
        cell = (str(row.technology), str(row.size_class))
        for name, table in (("duration draws", d_cells), ("lag draws", l_cells)):
            if cell not in table:
                raise SchemaError(f"{name}: no draw for technology {cell[0]!r}, size class {cell[1]!r}; "
                                  "plan 7.4 estimates durations by technology and size class")
        used_cells.add(f"{cell[0]}/{cell[1]}")
        d_cell = d_cells[cell]
        eligible = d_cell[d_cell > elapsed[i]] if condition_on_incomplete else d_cell
        if len(eligible) == 0:
            # SC2: no draw of this cell exceeds the elapsed time, so the tail is not identified. The fallback
            # rule is selectable: completion in the first month after the anchor (the earliest completion the
            # observation allows) or the cell maximum.
            if fallback == FALLBACK_CELL_MAX:
                d_draw = np.full(b, int(np.rint(d_cell.max())), dtype=np.int64)
            else:
                d_draw = np.full(b, elapsed[i] + 1, dtype=np.int64)
            n_fallback += 1
        else:
            # Durations and lags are monthly quantities; a non-integer draw is rounded to the nearest month
            # (SC10 in docs/assumptions.md Part 15).
            d_draw = np.rint(rng.choice(eligible, size=b, replace=True)).astype(np.int64)
        l_draw = np.rint(rng.choice(l_cells[cell], size=b, replace=True)).astype(np.int64)
        offsets[i] = -elapsed[i] + d_draw + l_draw
    return CommissioningDraws(offsets=offsets, site_ids=pipe["site_id"].astype(str).tolist(),
                              n_replicates=b, n_fallback=n_fallback, cells=sorted(used_cells))


def operational_capacity_scenarios(pipeline: Path | str | pd.DataFrame,
                                   duration_draws: Path | str | pd.DataFrame,
                                   lag_draws: Path | str | pd.DataFrame, anchor_month=None,
                                   horizon_months: int = HORIZON_MONTHS, n_replicates: int | None = None,
                                   condition_on_incomplete: bool = True, fallback: str = FALLBACK_NEXT_MONTH,
                                   seed: int = paths.SEED) -> pd.DataFrame:
    """Long-format quantile bands of operational capacity by technology and in total.

    Columns: month ("YYYY-MM"), technology (the design names plus ``"total"``), quantile (0.05, 0.50, 0.95),
    capacity_mw, capacity_mwh, quantity_type ("modelled", plan Section 0), n_draws (the B of plan 10) and
    n_fallback (the number of pipeline sites that fell back to the SC2 rule, reported next to the capacity
    bands). The months run from the month after the anchor (default `bo.models.design.D_END`, the last imagery
    month of plan Section 1 [D] A70) for ``horizon_months`` months; a commissioning before the horizon start,
    possible only without conditioning, counts from the first horizon month (SC6).
    """
    pipe = load_pipeline(pipeline)
    anchor = design.D_END if anchor_month is None else anchor_month
    draws = commissioning_draws(pipeline, duration_draws, lag_draws, anchor, n_replicates=n_replicates,
                                condition_on_incomplete=condition_on_incomplete, fallback=fallback, seed=seed)
    b = draws.n_replicates
    horizon = int(horizon_months)
    if horizon < 1:
        raise SchemaError(f"scenarios: horizon_months must be >= 1, got {horizon}")
    anchor_idx = month_index(parse_month(anchor, "anchor month"))
    month_labels = [str(index_month(anchor_idx + h)) for h in range(1, horizon + 1)]
    cap_mw = pipe["capacity_mw"].to_numpy(dtype="float64")
    cap_mwh = pipe["capacity_mwh"].to_numpy(dtype="float64")
    tech = pipe["technology"].astype(str).to_numpy()

    def operational(cap: np.ndarray, mask: np.ndarray) -> np.ndarray:
        """(B, horizon) operational capacity: cumulative commissioned capacity per replicate and month."""
        m = draws.offsets[mask] - 1  # horizon month position, 0-based; below 0 is before the horizon
        inside = m < horizon  # commissioned beyond the horizon never enters the table
        # Before the horizon: operational from its first month (SC6). Beyond it: zero weight, parked at column 0.
        m = np.where((m >= 0) & (m < horizon), m, 0)
        rep = np.broadcast_to(np.arange(b), m.shape)
        idx = (rep * horizon + m).ravel()
        w = np.repeat(cap[mask], b) * inside.ravel()
        add = np.bincount(idx, weights=w, minlength=b * horizon).reshape(b, horizon)
        return np.cumsum(add, axis=1)

    ops: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for t in design.TECHNOLOGIES:
        mask = tech == t
        if not mask.any():
            continue
        ops[t] = (operational(cap_mw, mask), operational(cap_mwh, mask))
    if not ops:
        raise SchemaError("pipeline: no site of a known technology")
    ops[TOTAL] = (sum(v[0] for v in ops.values()), sum(v[1] for v in ops.values()))
    rows = []
    for t, (op_mw, op_mwh) in ops.items():
        for q in SCENARIO_QUANTILES:
            rows.append(pd.DataFrame({"month": month_labels, "technology": t, "quantile": q,
                                      "capacity_mw": np.quantile(op_mw, q, axis=0),
                                      "capacity_mwh": np.quantile(op_mwh, q, axis=0)}))
    out = pd.concat(rows, ignore_index=True)
    out["quantity_type"] = "modelled"
    out["n_draws"] = b
    out["n_fallback"] = draws.n_fallback
    return out
