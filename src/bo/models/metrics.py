"""Precision, recall, F1 with block-bootstrap intervals, strata, calibration table, false positives per area.

All outputs are detected quantities (model output scored against author labels). Every table carries n, the interval
method and ``quantity_type``. Sample precision depends on the positive-to-negative ratio of the evaluation set; the
ratio is written next to every precision (plan 7.1).
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from bo import paths

from . import design
from .bootstrap import BootResult


def _counts(df: pd.DataFrame, y: str = "truth", det: str = "detected") -> tuple[int, int, int, int]:
    t = df[y].astype(bool).to_numpy()
    d = df[det].astype(bool).to_numpy()
    if "dop_contradicted" in df:
        # KICKOFF 6.0 (assumption M9): the DOP contradiction overrides the truth of the target, so a contradicted
        # detection is one false positive (never a true positive, and not also a false negative), the same rule as
        # `floor._one`. A contradicted target that was not detected is a true negative.
        t = t & ~df["dop_contradicted"].fillna(False).astype(bool).to_numpy()
    tp, fp, fn = int((d & t).sum()), int((d & ~t).sum()), int((~d & t).sum())
    tn = len(df) - int((d | t).sum())
    return tp, fp, fn, tn


def precision(df: pd.DataFrame) -> float:
    tp, fp, _, _ = _counts(df)
    return tp / (tp + fp) if tp + fp else float("nan")


def recall(df: pd.DataFrame) -> float:
    tp, _, fn, _ = _counts(df)
    return tp / (tp + fn) if tp + fn else float("nan")


def f1(df: pd.DataFrame) -> float:
    tp, fp, fn, _ = _counts(df)
    return 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else float("nan")


METRICS = {"precision": precision, "recall": recall, "f1": f1}


def _count_metric(name: str, tp, fp, fn):
    with np.errstate(invalid="ignore", divide="ignore"):
        if name == "precision":
            return np.where(tp + fp > 0, tp / (tp + fp), np.nan)
        if name == "recall":
            return np.where(tp + fn > 0, tp / (tp + fn), np.nan)
        return np.where(tp + fp + fn > 0, 2 * tp / (2 * tp + fp + fn), np.nan)


def count_bootstrap(df: pd.DataFrame, block_col: str = "block_id", n_boot: int = design.N_BOOT,
                    level: float = 0.95, seed: int = paths.SEED, min_n: int = design.MIN_N_INTERVAL
                    ) -> dict[str, BootResult]:
    """`block_bootstrap` of precision, recall and F1 in one pass over per-block counts. Same draws, same dropping
    of undefined replicates and same percentile interval as `block_bootstrap` (tested equal), much faster."""
    from .bootstrap import BootResult, block_indices, replicate_draws

    tp, fp, fn, _ = _counts(df)
    est = {k: float(_count_metric(k, np.array(tp), np.array(fp), np.array(fn))) for k in METRICS}
    if df[block_col].isna().any():
        raise ValueError("rows without a block")
    groups = block_indices(df[block_col])
    nb = len(groups)
    if len(df) < min_n or nb < 2:
        return {k: BootResult(v, float("nan"), float("nan"), level, len(df), nb, 0, 0) for k, v in est.items()}
    per = np.array([_counts(df.iloc[g]) for g in groups], dtype=float)  # (blocks, 4)
    draws = replicate_draws(nb, n_boot, seed)
    sums = per[draws].sum(axis=1)  # (n_boot, 4)
    a = (1.0 - level) / 2.0
    out = {}
    for k in METRICS:
        v = _count_metric(k, sums[:, 0], sums[:, 1], sums[:, 2])
        v = v[np.isfinite(v)]
        lo, hi = (np.quantile(v, [a, 1.0 - a]) if len(v) else (np.nan, np.nan))
        out[k] = BootResult(est[k], float(lo), float(hi), level, len(df), nb, n_boot, len(v))
    return out


def prf_table(df: pd.DataFrame, by: Sequence[str] = (), n_boot: int = design.N_BOOT, level: float = 0.95,
              seed: int = paths.SEED, block_col: str = "block_id") -> pd.DataFrame:
    """One row per stratum and metric: estimate, block-bootstrap interval, counts. `df` has one row per evaluated
    target (or target-month) with ``truth``, ``detected`` and the block column."""
    d = df[df["truth"].notna()]
    groups = d.groupby(list(by), dropna=False) if by else [((), d)]
    rows = []
    for key, g in groups:
        key = key if isinstance(key, tuple) else (key,)
        tp, fp, fn, tn = _counts(g)
        boots = count_bootstrap(g, block_col, n_boot, level, seed)
        for name in METRICS:
            r = boots[name]
            rows.append({**dict(zip(by, key, strict=True)), "metric": name, "estimate": r.estimate, "lo": r.lo,
                         "hi": r.hi, "level": level, "n": r.n_units, "n_pos": tp + fn, "n_neg": fp + tn,
                         "tp": tp, "fp": fp, "fn": fn, "tn": tn, "n_blocks": r.n_blocks,
                         "n_boot_valid": r.n_boot_valid, "interval": "spatial block bootstrap, percentile",
                         "quantity_type": "detected"})
    return pd.DataFrame(rows)


def size_class(mw: pd.Series) -> pd.Series:
    return pd.cut(mw, bins=[*design.SIZE_CLASS_EDGES[:-1], np.inf], labels=list(design.SIZE_CLASS_LABELS),
                  right=False).astype("object")


def region(bundesland: pd.Series) -> pd.Series:
    return bundesland.map(design.REGION_OF_STATE)


def season(month: pd.Series) -> pd.Series:
    return pd.DatetimeIndex(month).month.map(design.SEASON_OF_MONTH).to_series(index=month.index)


def calibration_table(y: np.ndarray, p: np.ndarray, n_bins: int = 10) -> pd.DataFrame:
    """Reliability table with quantile bins: mean predicted p, observed rate, count per bin."""
    y = np.asarray(y, dtype="float64")
    p = np.asarray(p, dtype="float64")
    ok = np.isfinite(y) & np.isfinite(p)
    y, p = y[ok], p[ok]
    edges = np.unique(np.quantile(p, np.linspace(0, 1, n_bins + 1)))
    b = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, max(len(edges) - 2, 0))
    out = pd.DataFrame({"bin": b, "p": p, "y": y}).groupby("bin").agg(
        p_mean=("p", "mean"), y_rate=("y", "mean"), n=("y", "size")).reset_index()
    out["quantity_type"] = "detected"
    return out


def brier(y: np.ndarray, p: np.ndarray) -> float:
    y = np.asarray(y, dtype="float64")
    p = np.asarray(p, dtype="float64")
    ok = np.isfinite(y) & np.isfinite(p)
    return float(np.mean((p[ok] - y[ok]) ** 2))


def fp_per_1000km2(n_false_positive: int, area_km2: float) -> float:
    """False positives per 1,000 km2 scanned (Phase 5 discovery; plan 7.1)."""
    if area_km2 <= 0:
        raise ValueError("scanned area must be positive")
    return 1000.0 * n_false_positive / area_km2
