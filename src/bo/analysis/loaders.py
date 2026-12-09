"""Schema-checked loaders for the analysis app.

Every loader names its file, checks the columns it uses and the ranges the producing stage
guarantees, and returns the table with its quantity label (plan Section 0: observed for registry
and market data; the Sentinel feature table is also observed, an imagery-derived measurement and
not a model output; a model output would be "detected", a scenario "modelled"). A missing or
malformed table raises :class:`TableError` with the file name and the reason, so the app can say
which stage has to run first instead of showing a blank chart.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from bo import paths

QUANTITY_LABELS = ("observed", "detected", "modelled", "planning")

REGISTRY_SITES = paths.PROCESSED / "registry" / "registry_sites.parquet"
FEATURES_EE_R1 = paths.PROCESSED / "features" / "features_ee_r1.parquet"
QUEUE_ROUND1 = paths.PROCESSED / "labels" / "queue_round1.parquet"
SPREADS_HOURLY = paths.PROCESSED / "market" / "daily_spreads_hourly.parquet"
SPREADS_QH = paths.PROCESSED / "market" / "daily_spreads_qh.parquet"
EC_PRICE_QH = paths.PROCESSED / "market" / "ec_price_quarterhour.parquet"
EC_PRICE_HOURLY = paths.PROCESSED / "market" / "ec_price_hourly_basis.parquet"

TECHNOLOGIES = ("battery", "ground_pv")
TECH_NAME = {"battery": "battery storage", "ground_pv": "ground-mounted PV"}

# Normalised differences (ndvi, ndbi, mndwi) are within [-1, 1] by construction (bo.features.indices
# norm_diff over non-negative reflectances, guarded denominator). NDPI and the plastic index are
# unbounded ratios by definition (their denominators cross zero, see the docstrings in
# src/bo/features/indices.py), so they get the finiteness check only, like the band means.
# The S1 columns are dB inside the A42 validity window, enforced upstream.
_S2_NORMDIFF_RANGE = ("s2_ndvi", "s2_ndbi", "s2_mndwi")
_S1_DB_RANGE = (-49.0, 10.0)  # A42 validity window for VV/VH in dB


class TableError(FileNotFoundError):
    """A table the app needs is missing or does not match the schema of its producing stage."""


def _read_parquet(path: Path, required: tuple[str, ...]) -> pd.DataFrame:
    if not path.is_file():
        raise TableError(f"{path} does not exist; run the stage that writes it")
    df = pd.read_parquet(path)
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise TableError(f"{path} lacks the column(s) {missing}; rebuild it with its stage")
    return df


def _check_range(df: pd.DataFrame, column: str, lo: float, hi: float, path: Path,
                 nullable: bool = True) -> None:
    s = df[column].astype("float")
    if not nullable and s.isna().any():
        raise TableError(f"{path}: {column} must not be empty")
    bad = s.dropna()[(s < lo) | (s > hi)]
    if len(bad):
        raise TableError(f"{path}: {column} has {len(bad)} value(s) outside [{lo}, {hi}]")


def load_registry_sites(path: Path = REGISTRY_SITES) -> pd.DataFrame:
    """Site table of the registry pipeline (observed). One row per site, capacity in kW and kWh."""
    df = _read_parquet(
        path,
        ("site_id", "technology", "gross_kw", "power_kw", "usable_kwh", "reg_status",
         "bundesland", "reg_registration_date_first", "reg_commissioning_date_first"),
    )
    if df["site_id"].duplicated().any():
        raise TableError(f"{path}: site_id is not unique")
    unknown = set(df["technology"].unique()) - set(TECHNOLOGIES)
    if unknown:
        raise TableError(f"{path}: unknown technology value(s) {sorted(unknown)}")
    for col in ("gross_kw", "power_kw"):
        _check_range(df, col, 0.0, 1e9, path, nullable=False)
    # usable_kwh is empty for sites without storage (ground-mounted PV), so NaN is allowed here
    _check_range(df, "usable_kwh", 0.0, 1e9, path, nullable=True)
    return df


def load_features(path: Path = FEATURES_EE_R1) -> pd.DataFrame:
    """Monthly site features from the Earth Engine queue store (observed, imagery-derived).

    Missing months are NaN with counts, never interpolated; the app shows them as gaps.
    """
    df = _read_parquet(
        path,
        ("site_id", "month", "s2_valid_c", "s2_ndvi_c", "s2_ndpi_c", "s2_b11_c",
         "s1_valid_c", "s1_vv_c", "s1_vh_c"),
    )
    if not pd.api.types.is_datetime64_any_dtype(df["month"]):
        raise TableError(f"{path}: month is not a datetime column")
    if df[["site_id", "month"]].duplicated().any():
        raise TableError(f"{path}: site_id and month are not unique together")
    value_cols = [c for c in df.columns
                  if c not in ("site_id", "month") and pd.api.types.is_numeric_dtype(df[c])]
    for col in value_cols:
        s = df[col].astype("float")
        n_inf = int((s == float("inf")).sum() + (s == float("-inf")).sum())
        if n_inf:
            raise TableError(f"{path}: {col} holds {n_inf} non-finite value(s)")
    for col in _S2_NORMDIFF_RANGE:
        if f"{col}_c" in df.columns:
            _check_range(df, f"{col}_c", -1.0, 1.0, path)
    for col in ("s1_vv_c", "s1_vh_c"):
        _check_range(df, col, _S1_DB_RANGE[0], _S1_DB_RANGE[1], path)
    return df


def load_queue(path: Path = QUEUE_ROUND1) -> pd.DataFrame:
    """The round 1 labelling queue (design table: strata and federal state, no capacity)."""
    df = _read_parquet(path, ("queue_id", "stratum", "bundesland"))
    if df["queue_id"].duplicated().any():
        raise TableError(f"{path}: queue_id is not unique")
    return df


def load_blocks() -> pd.DataFrame:
    """The spatial fold assignment (design table). Read through bo.timeline.splits so a new
    split file made by `make` phases is picked up without a code change."""
    from bo.timeline.splits import SPLIT_FILE  # imported here: splits imports pandas config

    df = _read_parquet(SPLIT_FILE, ("queue_id", "block_id", "fold", "role"))
    folds = set(df["fold"].astype(int).unique())
    if not folds <= set(range(5)):
        raise TableError(f"{SPLIT_FILE}: unexpected fold value(s) {sorted(folds)}")
    return df


def load_market_spreads(path: Path = SPREADS_HOURLY) -> pd.DataFrame:
    """Daily price-spread metrics (observed market data). `post_switch` marks the 2022-05-11
    cap change (plan 7.6, Section 13 row of 2026-11-19)."""
    df = _read_parquet(
        path, ("day", "n", "complete", "max_min", "top_bottom", "evening_midday", "post_switch")
    )
    if not pd.api.types.is_datetime64_any_dtype(df["day"]):
        raise TableError(f"{path}: day is not a datetime column")
    for col in ("max_min", "top_bottom", "evening_midday"):
        _check_range(df, col, -1000.0, 3000.0, path)
    return df


def load_market_prices(path: Path = EC_PRICE_QH) -> pd.DataFrame:
    """Quarter-hourly day-ahead prices in EUR/MWh (observed market data, Energy-Charts)."""
    df = _read_parquet(path, ("ts_utc", "price"))
    if not pd.api.types.is_datetime64_any_dtype(df["ts_utc"]):
        raise TableError(f"{path}: ts_utc is not a datetime column")
    _check_range(df, "price", -1000.0, 3000.0, path)
    return df


def load_label_counts(path: Path | None = None) -> pd.DataFrame:
    """Coverage counts per labeller and pass from the label store (counts only, never answers).

    The label store is append-only and keyed by queue_id. Voided rows are dropped exactly as
    `bo.labelling.labels.effective_rows` and `effective_dop_rows` define it; blind repeats stay
    counted as rows. The result aggregates to counts per labeller_id and record_type, like
    `make label-progress`, and never returns a label answer or a note.
    """
    from bo.labelling.labels import effective_dop_rows, effective_rows, read_all_rows

    all_rows = read_all_rows(directory=path)
    rows = pd.concat(
        [effective_rows(all_rows), effective_dop_rows(all_rows)], ignore_index=True
    )
    grouped = (
        rows.groupby(["labeller_id", "record_type"], dropna=False)
        .agg(
            n_rows=("queue_id", "size"),
            n_items=("queue_id", "nunique"),
            n_relabel_rows=("is_relabel", lambda s: s.astype(bool).sum()),
        )
        .reset_index()
    )
    return grouped
