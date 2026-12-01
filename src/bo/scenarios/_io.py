"""Schema guards and results writers for the Phase 5 scenario modules.

Two rules of the analysis plan drive this file. Section 8: ``results/`` holds aggregates only, by technology,
size, region, state and month, so every writer refuses columns that identify a single site. KICKOFF rule 11:
loaders get schema and range checks, so every loader refuses a wrong schema with a message that names the
offending column or value.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

# Exact column names that identify a single site or its location. A count such as ``n_sites`` is an aggregate
# and passes; the guard matches names, not fragments.
SITE_COLUMNS: tuple[str, ...] = (
    "site_id", "site", "queue_id", "item_id", "location_id", "cluster_id", "block_id",
    "lat", "lon", "latitude", "longitude", "x", "y", "geometry", "centroid", "polygon", "bbox",
)

# Column stamped on every synthetic output, mirroring `bo.models.synthetic.main`
# ("synthetic (software test, not a result)", results/models/synthetic_*.csv).
SYNTHETIC_LABEL = "synthetic (software test, not a result)"


class SchemaError(ValueError):
    """A table does not match the schema its consumer registered, or breaks the aggregates-only rule."""


def require_columns(df: pd.DataFrame, required: tuple[str, ...], what: str) -> None:
    """Refuse a frame that lacks any required column, naming the missing ones."""
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise SchemaError(f"{what}: missing required column(s) {missing}; expected at least {list(required)}")


def refuse_columns(df: pd.DataFrame, refused: tuple[str, ...], what: str) -> None:
    """Refuse a frame that carries any column outside the schema, naming the extra ones."""
    extra = [c for c in df.columns if c not in refused]
    if extra:
        raise SchemaError(f"{what}: unexpected column(s) {extra}; the registered schema is exactly {list(refused)}")


def assert_aggregate(df: pd.DataFrame, what: str = "results table") -> pd.DataFrame:
    """Refuse a frame that could expose a single site (plan Section 8: aggregates only under ``results/``)."""
    hits = sorted(set(map(str, df.columns)) & set(SITE_COLUMNS))
    if hits:
        raise SchemaError(
            f"{what}: per-site column(s) {hits} refused; results/ holds aggregates only (plan Section 8)")
    return df


def write_aggregate(path: Path | str, df: pd.DataFrame, what: str | None = None,
                    data_label: str | None = None) -> Path:
    """Write one results table as CSV after the aggregates-only check.

    ``data_label`` stamps the table, for example ``_io.SYNTHETIC_LABEL`` on the synthetic demo outputs.
    """
    p = Path(path)
    assert_aggregate(df, what or p.name)
    p.parent.mkdir(parents=True, exist_ok=True)
    out = df.copy()
    if data_label is not None:
        out["data"] = data_label
    out.to_csv(p, index=False)
    return p


def parse_month(value, what: str) -> pd.Period:
    """A calendar month from a "YYYY-MM" string, a Timestamp, a datetime or a Period. Refuses anything else."""
    try:
        if isinstance(value, pd.Period):
            return value.asfreq("M")
        return pd.Timestamp(value).to_period("M")
    except (ValueError, TypeError) as e:
        raise SchemaError(f"{what}: month {value!r} is not a calendar month") from e


def month_index(period: pd.Period) -> int:
    """A calendar month as a plain integer (year * 12 + month - 1), the axis for month arithmetic."""
    return int(period.year) * 12 + int(period.month) - 1


def index_month(n: int) -> pd.Period:
    """The calendar month of a `month_index` integer."""
    year, m = divmod(int(n), 12)
    return pd.Period(year=year, month=m + 1, freq="M")
