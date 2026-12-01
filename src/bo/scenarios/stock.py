"""Construction stock U(t) (analysis plan 7.5, H4).

U(t) = sum over sites of P(z_t in {Cl, UC}) x capacity, monthly, in MW and MWh (plan 7.5). The input is the
per-site monthly posterior table of the timeline models; the output aggregates it by technology, size class,
state and month and never exposes a site (plan Section 8). Capacity is observed (registry) for matched sites and
modelled (the A14 footprint conversion of `bo.scenarios.calibration`) for unmatched discovered sites, so the
weighted sum is modelled in both cases (plan Section 0).

The primary U(t) is recall-corrected with the Track A recall curve (plan 7.5): each site's weight is
p_construction divided by its fitted recall. Without a curve the uncorrected sum is returned and flagged as a
lower bound (plan 7.5; sensitivity S20 keeps exactly that variant).

The plan 7.5 uncertainty layer lives in `bo.scenarios.uncertainty` (SC8 in ``docs/assumptions.md`` Part
15): a Monte Carlo with 2,000 draws over the state posteriors, the A14 calibration, the recall curve and
the block bootstrap, and the primary outcome rho = U(2025-12) / commitments. ``construction_stock`` below
is the deterministic point estimate (posterior means, one fixed recall curve, fixed capacities, no
interval) and shares its loaders with that layer.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from bo.models import design
from bo.scenarios._io import SchemaError, parse_month, require_columns
from bo.scenarios.durations import load_duration_draws  # noqa: F401  (re-exported for convenience)

# Schema of the per-site monthly posterior table (plan 2.3: p_construction is P(z_t in {Cl, UC})).
POSTERIOR_COLUMNS: tuple[str, ...] = (
    "site_id", "month", "p_construction", "capacity_mw", "capacity_mwh", "technology", "state")
RECALL_CURVE_COLUMNS: tuple[str, ...] = ("size", "recall")
# Columns that identify one curve in the Phase 4 curve table: `bo.models.phase4._recall_curves` writes one
# row per size-grid point for the size columns mw, mwh and m2, every evaluation set and both tracks, adding
# set, track, technology and status to the `bo.models.recall_curve` output columns.
PHASE4_CURVE_COLUMNS: tuple[str, ...] = ("size", "recall", "size_col", "set", "track", "technology")

VARIANT_PRIMARY = "recall_corrected"
VARIANT_LOWER = "uncorrected_lower_bound"


def size_class_of(capacity_mw: pd.Series) -> pd.Series:
    """Size class label of a capacity in MW(p). Classes are left-closed (plan 2.2, A80): [1, 5), [5, 20),
    [20, 100), [100, inf). Capacities below 1 MW(p) are out of scope (A1, A2) and are refused."""
    caps = pd.to_numeric(capacity_mw, errors="coerce")
    out = pd.cut(caps, bins=list(design.SIZE_CLASS_EDGES), right=False, labels=list(design.SIZE_CLASS_LABELS))
    if out.isna().any():
        raise SchemaError(
            "capacity_mw below 1 MW(p) or not numeric is out of scope (A1, A2); "
            f"{int(out.isna().sum())} row(s) refused")
    return out.astype(str)


def load_posteriors(source: Path | str | pd.DataFrame, what: str = "state posteriors") -> pd.DataFrame:
    """Load and validate the per-site monthly posterior table, from a path or a DataFrame.

    Refuses missing columns, unknown technologies, probabilities outside [0, 1] and missing or negative
    capacities. A missing federal state is kept as ``"unknown"`` so that the national total stays complete.
    """
    if isinstance(source, pd.DataFrame):
        df = source.copy()
    else:
        p = Path(source)
        if not p.is_file():
            raise SchemaError(f"{what}: file not found: {p}")
        df = pd.read_parquet(p)
    require_columns(df, POSTERIOR_COLUMNS, what)
    bad_tech = sorted(set(df["technology"].astype(str)) - set(design.TECHNOLOGIES))
    if bad_tech:
        raise SchemaError(f"{what}: unknown technology {bad_tech}; expected {list(design.TECHNOLOGIES)}")
    prob = pd.to_numeric(df["p_construction"], errors="coerce").to_numpy(dtype="float64")
    if not (np.isfinite(prob).all() and (prob >= 0).all() and (prob <= 1).all()):
        raise SchemaError(f"{what}: p_construction must lie in [0, 1] (it is a posterior probability)")
    for col in ("capacity_mw", "capacity_mwh"):
        v = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype="float64")
        if not (np.isfinite(v).all() and (v >= 0).all()):
            raise SchemaError(f"{what}: {col} must be finite and >= 0; model missing months explicitly, "
                              "never as a silent value")
    out = df.copy()
    out["p_construction"] = prob
    out["capacity_mw"] = pd.to_numeric(out["capacity_mw"], errors="coerce")
    out["capacity_mwh"] = pd.to_numeric(out["capacity_mwh"], errors="coerce")
    out["month"] = [parse_month(m, what) for m in out["month"]]
    dup = out.duplicated(subset=["site_id", "month"], keep=False)
    if dup.any():
        raise SchemaError(f"{what}: {int(dup.sum())} duplicated (site_id, month) row(s); the posterior table "
                          "holds exactly one row per site and month")
    if "block_id" in out:
        # Optional column (SC9): the site's 50 km block, required by the plan 7.5 uncertainty layer (SC8).
        n_missing = int(out["block_id"].isna().sum())
        if n_missing:
            raise SchemaError(f"{what}: block_id must not be missing on {n_missing} row(s); the Monte Carlo "
                              "resamples the 50 km blocks and never invents one (SC8)")
        out["block_id"] = out["block_id"].astype(str)
        n_per_site = out.groupby("site_id")["block_id"].nunique()
        if (n_per_site > 1).any():
            raise SchemaError(f"{what}: {int((n_per_site > 1).sum())} site(s) carry more than one block_id; "
                              "a site sits in exactly one 50 km block (plan 4.1 A71)")
    out["state"] = out["state"].astype("object").where(out["state"].notna(), "unknown")
    out = out.sort_values(["site_id", "month"]).reset_index(drop=True)
    if "size_class" not in out:
        out["size_class"] = size_class_of(out["capacity_mw"])
    else:
        missing = out["size_class"].isna()
        if missing.any():
            raise SchemaError(f"{what}: size_class must not be missing on {int(missing.sum())} row(s)")
        out["size_class"] = out["size_class"].astype(str)
    return out


def load_recall_curve(source: Path | str | pd.DataFrame, what: str = "recall curve") -> pd.DataFrame:
    """Load and validate a Track A recall curve table in the `bo.models.recall_curve` output format
    (columns ``size``, ``recall``, optionally ``technology`` and ``size_col``).

    The stock corrects by MW (plan 7.1: the primary recall curve is against log10 MW), so a ``size_col`` other
    than ``"mw"`` is refused. Recall must lie in (0, 1]: a zero recall has no correction. The size grid is
    returned sorted ascending within each technology, because ``recall_at`` interpolates with ``np.interp``,
    which requires increasing xp (review `docs/reviews/phase-5-prep.md` finding 13); an unsorted file is
    sorted, never refused.
    """
    if isinstance(source, pd.DataFrame):
        df = source.copy()
    else:
        p = Path(source)
        if not p.is_file():
            raise SchemaError(f"{what}: file not found: {p}")
        df = pd.read_csv(p)
    require_columns(df, RECALL_CURVE_COLUMNS, what)
    if "size_col" in df:
        bad = sorted(set(df["size_col"].astype(str)) - {"mw"})
        if bad:
            raise SchemaError(f"{what}: size_col {bad} refused; the stock corrects by MW (plan 7.1)")
    size = pd.to_numeric(df["size"], errors="coerce").to_numpy(dtype="float64")
    recall = pd.to_numeric(df["recall"], errors="coerce").to_numpy(dtype="float64")
    if not (np.isfinite(size).all() and (size > 0).all()):
        raise SchemaError(f"{what}: size must be finite and positive")
    if not (np.isfinite(recall).all() and (recall > 0).all() and (recall <= 1).all()):
        raise SchemaError(f"{what}: recall must lie in (0, 1]")
    out = df.copy()
    out["size"] = size
    out["recall"] = recall
    keys = ["technology", "size"] if "technology" in out.columns else ["size"]
    return out.sort_values(keys, kind="stable").reset_index(drop=True)


def select_primary_recall_curve(source: Path | str | pd.DataFrame,
                                what: str = "phase4 recall curve table") -> pd.DataFrame:
    """Select the single recall curve the plan prescribes from a Phase 4 curve table.

    The Phase 4 producer writes curves for the size columns mw, mwh and m2, every evaluation set and both
    tracks into one file (`bo.models.phase4._recall_curves`), so the file cannot feed the stock directly. This
    adapter keeps exactly the Track A curve of the primary H1 evaluation set against MW, the curve plan 7.5
    names ("The primary U(t) is recall-corrected with the Track A recall curve"; the Track A primary set is
    ``bo.models.design.H1_PRIMARY_SET["A"]``, plan 7.1), and refuses anything ambiguous: a table without the
    Phase 4 columns, no matching row, or more than one row per (technology, size) point. The selection is
    returned sorted ascending by size within each technology, like `load_recall_curve`, because ``recall_at``
    interpolates with ``np.interp``, which requires increasing xp (review `docs/reviews/phase-5-prep.md`
    finding 13). The ``lo`` and ``hi`` band columns of `bo.models.recall_curve` pass through when the producer
    wrote them, because the plan 7.5 uncertainty layer draws the recall from that band (SC8). The selection
    rule is SC7 in ``docs/assumptions.md`` Part 15.
    """
    if isinstance(source, pd.DataFrame):
        df = source.copy()
    else:
        p = Path(source)
        if not p.is_file():
            raise SchemaError(f"{what}: file not found: {p}")
        df = pd.read_csv(p)
    require_columns(df, PHASE4_CURVE_COLUMNS, what)
    set_name = design.H1_PRIMARY_SET["A"]
    sel = df[(df["set"].astype(str) == set_name) & (df["track"].astype(str) == "A")
             & (df["size_col"].astype(str) == "mw")]
    if sel.empty:
        raise SchemaError(f"{what}: no Track A row of set {set_name!r} with size_col 'mw'; the stock is "
                          "corrected with exactly that curve (plan 7.5, SC7)")
    dup = sel.duplicated(subset=["technology", "size"], keep=False)
    if dup.any():
        raise SchemaError(f"{what}: {int(dup.sum())} duplicated (technology, size) row(s) in the selected "
                          "curve; the selection must name exactly one curve point per size (plan 7.5, SC7)")
    cols = ["technology", "size", "recall"] + [c for c in ("lo", "hi") if c in sel.columns]
    return sel[cols].sort_values(["technology", "size"], kind="stable").reset_index(drop=True)


def recall_at(curve: pd.DataFrame, sizes: np.ndarray, technologies: np.ndarray) -> np.ndarray:
    """Fitted recall at ``sizes`` (MW): linear interpolation on the log10 size grid, clipped at the curve's end
    points, so no site is extrapolated beyond the fitted size range (SC4 in ``docs/assumptions.md`` Part 15).

    With a ``technology`` column the curve is per technology and a technology without a curve is refused.
    ``np.interp`` needs increasing xp, so each technology's slice is sorted ascending by size first; the
    loaders (`load_recall_curve`, `select_primary_recall_curve`) already return sorted grids (review
    `docs/reviews/phase-5-prep.md` finding 13).
    """
    sizes = np.asarray(sizes, dtype="float64")
    out = np.full(sizes.shape, np.nan)
    if "technology" in curve.columns:
        for tech in pd.unique(technologies):
            sub = curve[curve["technology"].astype(str) == tech]
            if sub.empty:
                raise SchemaError(f"recall curve: no curve for technology {tech!r} (plan 7.5 needs the Track A "
                                  "recall curve of every technology in the stock)")
            sub = sub.sort_values("size", kind="stable")
            m = technologies == tech
            out[m] = np.interp(np.log10(sizes[m]), np.log10(sub["size"].to_numpy()), sub["recall"].to_numpy())
    else:
        curve = curve.sort_values("size", kind="stable")
        out = np.interp(np.log10(sizes), np.log10(curve["size"].to_numpy()), curve["recall"].to_numpy())
    return out


def construction_stock(posteriors: Path | str | pd.DataFrame,
                       recall_curve: Path | str | pd.DataFrame | None = None,
                       quantity_type: str = "modelled") -> pd.DataFrame:
    """U(t) by month, technology, size class and state (aggregates only; never a per-site row).

    With ``recall_curve`` the weight of a site-month is p_construction / recall(size) and the variant column
    reads ``recall_corrected`` (the plan 7.5 primary). Without it the weight is p_construction alone, the variant
    is ``uncorrected_lower_bound`` and the sum is a lower bound on U(t) (plan 7.5).
    """
    post = load_posteriors(posteriors)
    corrected = recall_curve is not None
    w = post["p_construction"].to_numpy(dtype="float64").copy()
    if corrected:
        curve = load_recall_curve(recall_curve)
        r = recall_at(curve, post["capacity_mw"].to_numpy(dtype="float64"),
                      post["technology"].to_numpy(dtype=object))
        if not (np.isfinite(r).all() and (r > 0).all()):
            raise SchemaError("recall curve: a site size falls outside the curve and could not be corrected")
        w = w / r
    work = post.assign(w=w)
    work["w_mw"] = work["w"] * work["capacity_mw"]
    work["w_mwh"] = work["w"] * work["capacity_mwh"]
    agg = (work.groupby(["month", "technology", "size_class", "state"], sort=True, observed=True)
           .agg(capacity_mw=("w_mw", "sum"), capacity_mwh=("w_mwh", "sum"),
                sites_expected=("w", "sum"), n_sites=("w", "size"))
           .reset_index())
    agg["month"] = agg["month"].astype(str)
    agg["recall_corrected"] = corrected
    agg["variant"] = VARIANT_PRIMARY if corrected else VARIANT_LOWER
    agg["quantity_type"] = quantity_type
    return agg[["month", "technology", "size_class", "state", "capacity_mw", "capacity_mwh",
                "sites_expected", "n_sites", "recall_corrected", "variant", "quantity_type"]]
