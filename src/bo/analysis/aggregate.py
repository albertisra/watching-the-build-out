"""Aggregations for the analysis app. Pure functions on DataFrames, unit-tested.

Every function returns aggregate quantities with their unit in the column name. The app
labels each chart observed (registry, market), imagery-derived (Sentinel features) or
counts (label store). Nothing here fits a model, picks a threshold or touches fold-0
results; fold 0 stays the locked test fold.
"""

from __future__ import annotations

import pandas as pd

TECH_NAME = {"battery": "battery storage", "ground_pv": "ground-mounted PV"}
MW = 1e3  # registry capacities are kW and kWh


def _filter_tech(df: pd.DataFrame, technology: str | None) -> pd.DataFrame:
    if technology not in ("battery", "ground_pv", None, "all"):
        raise ValueError(f"unknown technology {technology!r}")
    if technology in (None, "all"):
        return df
    return df[df["technology"] == technology]


def capacity_by_state(sites: pd.DataFrame, technology: str,
                       status: str = "In Betrieb") -> pd.DataFrame:
    """Operating gross capacity and stored energy by federal state (observed)."""
    sel = _filter_tech(sites, technology)
    sel = sel[sel["reg_status"] == status]
    out = (
        sel.groupby("bundesland", dropna=False)
        .agg(gross_mw=("gross_kw", lambda s: s.sum() / MW),
             power_mw=("power_kw", lambda s: s.sum() / MW),
             usable_mwh=("usable_kwh", lambda s: s.sum() / MW),
             n_sites=("site_id", "size"))
        .reset_index()
        .sort_values("gross_mw", ascending=False)
    )
    return out


def events_by_month(sites: pd.DataFrame, technology: str, event: str,
                    status: str | None = None) -> pd.DataFrame:
    """Site counts per calendar month of a registry date column (observed).

    ``event`` is "commissioning" (reg_commissioning_date_first) or "registration"
    (reg_registration_date_first). Months with no event are absent, not zero-filled;
    the app shows the axis gap as such.
    """
    column = {"commissioning": "reg_commissioning_date_first",
              "registration": "reg_registration_date_first"}[event]
    sel = _filter_tech(sites, technology)
    if status is not None:
        sel = sel[sel["reg_status"] == status]
    dates = sel[column].dropna()
    if len(dates) == 0:
        return pd.DataFrame({"month": pd.Series(dtype="period[M]"), "n_sites": pd.Series(dtype="int64")})
    per = dates.dt.to_period("M").value_counts().sort_index()
    out = pd.DataFrame({"month": per.index.to_timestamp(), "n_sites": per.values})
    out["n_sites"] = out["n_sites"].astype("int64")
    return out


def size_distribution(sites: pd.DataFrame, technology: str, n_bins: int = 24) -> pd.DataFrame:
    """Site size histogram in MW (battery: power_kw) or MWp (PV: gross_kw), observed."""
    sel = _filter_tech(sites, technology)
    col = "power_kw" if technology == "battery" else "gross_kw"
    sizes = sel[col].dropna() / MW
    if len(sizes) == 0:
        return pd.DataFrame({"bin_left_mw": pd.Series(dtype="float64"), "n_sites": pd.Series(dtype="int64")})
    counts = pd.cut(sizes, bins=n_bins)
    out = counts.value_counts().sort_index().reset_index()
    out.columns = ["bin", "n_sites"]
    out["bin_left_mw"] = [interval.left for interval in out["bin"]]
    out["bin_right_mw"] = [interval.right for interval in out["bin"]]
    return out[["bin_left_mw", "bin_right_mw", "n_sites"]]


def capacity_stock(sites: pd.DataFrame, technology: str) -> pd.DataFrame:
    """End-of-month operating stock in MW and MWh from first commissioning dates (observed).

    A site counts in the stock from its first commissioning month on. Sites without a
    commissioning date (planned units carry none) never enter the stock; the registry
    comparison in `results/registry/` handles them with its own reconstruction.
    """
    sel = _filter_tech(sites, technology)
    sel = sel[sel["reg_status"] == "In Betrieb"]
    dated = sel.dropna(subset=["reg_commissioning_date_first"])
    empty = pd.DataFrame({
        "month": pd.Series(dtype="datetime64[ns]"),
        "gross_mw": pd.Series(dtype="float64"),
        "usable_mwh": pd.Series(dtype="float64"),
        "n_sites": pd.Series(dtype="int64"),
    })
    if len(dated) == 0:
        return empty
    start = dated["reg_commissioning_date_first"].dt.to_period("M")
    months = pd.period_range(start.min(), start.max(), freq="M")
    add_gross = (dated["gross_kw"] / MW).groupby(start).sum().reindex(months, fill_value=0.0)
    add_usable = (dated["usable_kwh"] / MW).groupby(start).sum().reindex(months, fill_value=0.0)
    add_n = dated["site_id"].groupby(start).size().reindex(months, fill_value=0)
    out = pd.DataFrame({
        "month": months.to_timestamp(),
        "gross_mw": add_gross.cumsum().to_numpy(),
        "usable_mwh": add_usable.cumsum().to_numpy(),
        "n_sites": add_n.cumsum().to_numpy().astype("int64"),
    })
    return out


def feature_series(features: pd.DataFrame, site_id: str, columns: list[str]) -> pd.DataFrame:
    """One site's monthly feature series (imagery-derived). NaN months stay NaN; the app
    shows them as gaps and never interpolates."""
    missing = [c for c in columns if c not in features.columns]
    if missing:
        raise ValueError(f"unknown feature column(s) {missing}")
    sel = features[features["site_id"] == site_id]
    if len(sel) == 0:
        raise ValueError(f"site {site_id!r} has no feature rows")
    return sel.sort_values("month")[["month", *columns]]


def feature_climatology(features: pd.DataFrame, column: str,
                         by: pd.Series | None = None) -> pd.DataFrame:
    """Median of a feature per calendar month across sites (imagery-derived).

    ``by`` is an optional group aligned with features["site_id"] (for example the queue
    stratum); when given, one row per month and group. The median is robust to the
    cloud-gap NaNs and to outliers; NaN months of a site simply drop out.
    """
    if column not in features.columns:
        raise ValueError(f"unknown feature column {column!r}")
    df = features[["site_id", "month", column]].copy()
    if by is not None:
        if len(by) != len(df):
            raise ValueError("by must align with features")
        df["group"] = by.values
        out = (df.groupby([df["month"].dt.month, "group"])[column]
                 .median().reset_index())
        out.columns = ["calendar_month", "group", "median"]
        return out
    out = df.groupby(df["month"].dt.month)[column].median().reset_index()
    out.columns = ["calendar_month", "median"]
    return out


def spread_series(spreads: pd.DataFrame, metric: str) -> pd.DataFrame:
    """A daily spread metric over time with the completeness flag (observed)."""
    if metric not in spreads.columns:
        raise ValueError(f"unknown spread metric {metric!r}")
    out = spreads[["day", metric, "complete", "post_switch"]].sort_values("day")
    return out


def price_daily(prices: pd.DataFrame) -> pd.DataFrame:
    """Daily mean, minimum and maximum of the price series in EUR/MWh (observed)."""
    df = prices.copy()
    df["day"] = df["ts_utc"].dt.tz_localize(None).dt.date
    out = df.groupby("day")["price"].agg(["mean", "min", "max"]).reset_index()
    out.columns = ["day", "mean_eur_mwh", "min_eur_mwh", "max_eur_mwh"]
    out["day"] = pd.to_datetime(out["day"])
    return out.sort_values("day")
