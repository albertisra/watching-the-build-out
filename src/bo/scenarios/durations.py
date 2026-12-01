"""Completion probabilities and the stall share from construction-duration draws (analysis plan 7.4).

The construction duration D = E - S (detected completion minus detected start, both month indices) is estimated
elsewhere: plan 7.4 prescribes an NPMLE with log-normal and gamma fits on D >= 1, by technology and size class,
on interval-censored and right-censored data. This module does not re-estimate it; it consumes the bootstrap
draw file that the plan names as its output, ``results/timeline/duration_draws.parquet``, whose planned schema is
one row per draw with at least ``technology``, ``size_class``, ``draw`` and ``duration_months`` (assumption SC1
in ``docs/assumptions.md`` Part 15).

Plan 7.4 asks for P(D <= k) at k = 12, 18, 24 and 36 months [D]; the share still incomplete after 36 months is
the stall estimate. Durations are detected quantities and become modelled once they enter a scenario (plan
Section 0, A15).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from bo.models import design
from bo.scenarios._io import (  # Plan 7.4 [D]: completion probability P(D <= k) at these k; the stall share is the share incomplete after 36.
    SchemaError,
    require_columns,
)

K_MONTHS: tuple[int, ...] = (12, 18, 24, 36)
STALL_K = 36

# Planned schema of results/timeline/duration_draws.parquet (plan 7.4 output). ``draw`` is the draw index within
# a (technology, size_class) cell.
DURATION_DRAW_COLUMNS: tuple[str, ...] = ("technology", "size_class", "draw", "duration_months")


def validate_draw_table(df: pd.DataFrame, value_col: str, what: str,
                        columns: tuple[str, ...] = DURATION_DRAW_COLUMNS) -> pd.DataFrame:
    """Validate a bootstrap draw table with one row per draw (shared by the duration and the lag loaders).

    Refuses a wrong schema or bad values with a message naming the problem: missing columns, an unknown
    technology (the design names, `bo.models.design.TECHNOLOGIES`), a missing size class or draw index, values
    that are not finite and non-negative, and a duplicated (technology, size_class, draw) row.
    """
    require_columns(df, columns, what)
    bad_tech = sorted(set(df["technology"].astype(str)) - set(design.TECHNOLOGIES))
    if bad_tech:
        raise SchemaError(
            f"{what}: unknown technology {bad_tech}; expected {list(design.TECHNOLOGIES)} (plan 2.1)")
    if df["size_class"].isna().any():
        raise SchemaError(f"{what}: size_class must not be missing (plan 7.4 fits by technology and size class)")
    v = pd.to_numeric(df[value_col], errors="coerce").to_numpy(dtype="float64")
    if not (np.isfinite(v).all() and (v >= 0).all()):
        raise SchemaError(f"{what}: {value_col} must be finite and >= 0; {int((~(np.isfinite(v) & (v >= 0))).sum())}"
                          " bad row(s)")
    draw = pd.to_numeric(df["draw"], errors="coerce")
    if draw.isna().any():
        raise SchemaError(f"{what}: draw must be an integer draw index")
    out = df.copy()
    out[value_col] = v
    out["draw"] = draw.astype(int)
    dup = out.duplicated(subset=["technology", "size_class", "draw"], keep=False)
    if dup.any():
        raise SchemaError(f"{what}: {int(dup.sum())} duplicated (technology, size_class, draw) row(s); each "
                          "draw appears exactly once per cell, and a double-appended file would silently "
                          "shift P(D <= k)")
    return out.sort_values(["technology", "size_class", "draw"]).reset_index(drop=True)


def load_duration_draws(source: Path | str | pd.DataFrame, what: str = "duration draws") -> pd.DataFrame:
    """Load and validate the duration draw table (plan 7.4 output), from a path or a DataFrame."""
    if isinstance(source, pd.DataFrame):
        return validate_draw_table(source.copy(), "duration_months", what)
    p = Path(source)
    if not p.is_file():
        raise SchemaError(f"{what}: file not found: {p}")
    return validate_draw_table(pd.read_parquet(p), "duration_months", what)


def completion_probabilities(source: Path | str | pd.DataFrame, ks: tuple[int, ...] = K_MONTHS
                             ) -> pd.DataFrame:
    """P(D <= k) per technology and size class as the draws encode it. Long format, one row per cell and k."""
    draws = load_duration_draws(source)
    rows = []
    for (tech, size_class), g in draws.groupby(["technology", "size_class"], sort=True):
        d = g["duration_months"].to_numpy(dtype="float64")
        for k in ks:
            rows.append({"technology": tech, "size_class": size_class, "k_months": int(k),
                         "p_complete": float(np.mean(d <= k)), "n_draws": len(d)})
    if not rows:
        raise SchemaError("duration draws: the table holds no (technology, size_class) cell")
    return pd.DataFrame(rows)


def completion_table(source: Path | str | pd.DataFrame, ks: tuple[int, ...] = K_MONTHS,
                     quantity_type: str = "detected") -> pd.DataFrame:
    """One row per (technology, size_class): P(D <= k) for each k and the stall share after 36 months.

    Durations are detected (plan Section 0), so the default ``quantity_type`` states that; a scenario output that
    consumes this table relabels its own rows as modelled.
    """
    long = completion_probabilities(source, ks)
    wide = long.pivot(index=["technology", "size_class", "n_draws"], columns="k_months",
                      values="p_complete")
    wide.columns = [f"p_complete_{c}" for c in wide.columns]
    wide = wide.reset_index()
    wide.columns.name = None
    stall_col = f"p_complete_{STALL_K}"
    if stall_col in wide:
        wide["stall_share"] = 1.0 - wide[stall_col]
    wide["quantity_type"] = quantity_type
    return wide
