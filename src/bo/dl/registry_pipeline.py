"""Registry pipeline tables for the deep learning track (docs/dl_plan.md, task D2).

All quantities are observed (MaStR export). Unit of analysis is the "status site": the units of one registry
site (`site_id`) that share one status. A site with an operating part and a planned extension therefore appears
once under In Betrieb and once under In Planung, each with the power of its own part. Size class uses the status
site power in MW (battery gross, ground PV net, as in the data card): 1-5, 5-20, 20-100, >=100.

Coordinates are written only to the candidate parquet under data/processed/dl; the CSV tables under results/dl
hold aggregates only. Registry dates are used here for the pipeline description and the back-test base, never as
detector input (circularity guard).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from bo import paths

STATUSES = ("In Planung", "In Betrieb")
SIZE_LABELS = ("1-5", "5-20", "20-100", ">=100")
SIZE_EDGES = (1.0, 5.0, 20.0, 100.0)
BACKTEST_YEARS = range(2017, 2027)
CANDIDATE_MIN_YEAR = 2018
EXPORT_DATE = pd.Timestamp("2026-11-16")

REGISTRY_DIR = paths.PROCESSED / "registry"
QUEUE_PATH = paths.PROCESSED / "labels" / "queue_round1_strata.parquet"
OUT_RESULTS = paths.RESULTS / "dl"
OUT_DATA = paths.PROCESSED / "dl"


def size_class(mw: pd.Series) -> pd.Series:
    """Size class label from MW; below 1 MW gives NaN."""
    bins = [*SIZE_EDGES, np.inf]
    return pd.cut(mw, bins=bins, labels=list(SIZE_LABELS), right=False).astype("object")


def build_status_sites(units: pd.DataFrame) -> pd.DataFrame:
    """Group units to (site_id, status) rows with power, coordinates and dates."""
    u = units[units["reg_status"].isin(STATUSES)].copy()
    u["mw"] = u["power_kw"] / 1000.0
    u["ok"] = u["coord_state"].eq("ok") & u["lat"].notna() & u["lon"].notna()
    u["w"] = np.where(u["ok"], u["mw"].clip(lower=1e-9), 0.0)
    u["lat_w"] = u["lat"].fillna(0) * u["w"]
    u["lon_w"] = u["lon"].fillna(0) * u["w"]
    u["unc_ok"] = u["coord_unc_m"].where(u["ok"])
    comm_ok = ~(
        u["reg_flag_commissioning_placeholder"]
        | u["reg_flag_commissioning_before_1990"]
        | u["reg_flag_commissioning_future"]
    )
    u["comm_clean"] = u["reg_commissioning_date"].where(comm_ok)
    u["planned_past"] = u["reg_flag_planned_date_in_past"].astype(bool)
    g = u.groupby(["site_id", "reg_status"], sort=False)
    out = g.agg(
        technology=("technology", "first"),
        n_units=("mw", "size"),
        mw=("mw", "sum"),
        bundesland=("bundesland", "first"),
        n_ok=("ok", "sum"),
        w=("w", "sum"),
        lat_w=("lat_w", "sum"),
        lon_w=("lon_w", "sum"),
        coord_unc_m=("unc_ok", "max"),
        planned_date=("reg_planned_commissioning_date", "max"),
        planned_past=("planned_past", "any"),
        commissioning_date=("comm_clean", "min"),
    ).reset_index()
    has = out["n_ok"] > 0
    out["lat"] = np.where(has, out["lat_w"] / out["w"].where(has, 1), np.nan)
    out["lon"] = np.where(has, out["lon_w"] / out["w"].where(has, 1), np.nan)
    out["coord_ok"] = has
    out["size_class"] = size_class(out["mw"])
    return out.drop(columns=["n_ok", "w", "lat_w", "lon_w"])


def pipeline_by_size(ss: pd.DataFrame) -> pd.DataFrame:
    """Aggregate table: technology x status x size class."""
    ss = ss[ss["size_class"].notna()].copy()
    ss["planned_year"] = ss["planned_date"].dt.year
    years = sorted(
        ss.loc[ss["reg_status"] == "In Planung", "planned_year"].dropna().astype(int).unique()
    )
    rows = []
    for (tech, status), grp in ss.groupby(["technology", "reg_status"]):
        status_mw = grp["mw"].sum()
        for cls in SIZE_LABELS:
            d = grp[grp["size_class"] == cls]
            n = len(d)
            row = {
                "technology": tech,
                "status": status,
                "size_class": cls,
                "units": int(d["n_units"].sum()),
                "sites": n,
                "mw": float(d["mw"].sum()),
                "share_of_mw_in_technology_status": float(d["mw"].sum() / status_mw)
                if status_mw
                else np.nan,
                "share_sites_with_usable_coords": float(d["coord_ok"].mean()) if n else np.nan,
                "median_coord_unc_m": float(d["coord_unc_m"].median()) if n else np.nan,
                "share_with_planned_date": float(d["planned_date"].notna().mean()) if n else np.nan,
                "share_planned_date_in_past": float(d["planned_past"].mean()) if n else np.nan,
            }
            for y in years:
                row[f"planned_year_{y}_sites"] = (
                    int((d["planned_year"] == y).sum()) if status == "In Planung" else np.nan
                )
            row["planned_year_none_sites"] = (
                int(d["planned_date"].isna().sum()) if status == "In Planung" else np.nan
            )
            row["quantity_type"] = "observed"
            rows.append(row)
    return pd.DataFrame(rows)


def backtest_base(ss: pd.DataFrame) -> pd.DataFrame:
    """Operating sites by technology, size class and commissioning year (placeholders and future dates dropped)."""
    d = ss[(ss["reg_status"] == "In Betrieb") & ss["size_class"].notna()].copy()
    d["year"] = d["commissioning_date"].dt.year
    d = d[d["year"].isin(list(BACKTEST_YEARS)) & (d["commissioning_date"] <= EXPORT_DATE)]
    t = (
        d.groupby(["technology", "size_class", "year"])
        .agg(sites=("mw", "size"), mw=("mw", "sum"))
        .reset_index()
    )
    full = pd.MultiIndex.from_product(
        [sorted(ss["technology"].unique()), SIZE_LABELS, list(BACKTEST_YEARS)],
        names=["technology", "size_class", "year"],
    )
    t = t.set_index(["technology", "size_class", "year"]).reindex(full, fill_value=0).reset_index()
    t["year"] = t["year"].astype(int)
    t["sites"] = t["sites"].astype(int)
    t["quantity_type"] = "observed"
    return t


def candidates(ss: pd.DataFrame, queue_ids: set[str]) -> pd.DataFrame:
    """Planned status sites plus operating status sites commissioned from CANDIDATE_MIN_YEAR."""
    d = ss[ss["size_class"].notna()].copy()
    plan = d["reg_status"] == "In Planung"
    oper = (
        (d["reg_status"] == "In Betrieb")
        & (d["commissioning_date"].dt.year >= CANDIDATE_MIN_YEAR)
        & (d["commissioning_date"] <= EXPORT_DATE)
    )
    d = d[plan | oper].copy()
    ref = d["planned_date"].where(d["reg_status"] == "In Planung", d["commissioning_date"])
    d["registry_month"] = ref.dt.to_period("M").astype("string")
    d["registry_month_kind"] = np.where(d["reg_status"] == "In Planung", "planned", "actual")
    d["in_queue"] = d["site_id"].isin(queue_ids)
    d["quantity_type"] = "observed"
    d = d.rename(columns={"reg_status": "status"})
    cols = [
        "site_id", "technology", "status", "mw", "size_class", "n_units", "bundesland",
        "lat", "lon", "coord_ok", "coord_unc_m", "registry_month", "registry_month_kind",
        "planned_past", "in_queue", "quantity_type",
    ]  # fmt: skip
    return d[cols].reset_index(drop=True)


def candidates_summary(c: pd.DataFrame) -> pd.DataFrame:
    """Counts and MW by technology, status, size class and queue membership (no coordinates)."""
    s = (
        c.groupby(["technology", "status", "size_class", "in_queue"])
        .agg(sites=("mw", "size"), mw=("mw", "sum"), sites_with_coords=("coord_ok", "sum"))
        .reset_index()
    )
    s["quantity_type"] = "observed"
    return s


def main() -> None:
    units = pd.read_parquet(REGISTRY_DIR / "registry_units.parquet")
    ss = build_status_sites(units)
    queue_ids = set(pd.read_parquet(QUEUE_PATH, columns=["site_id"])["site_id"])
    OUT_RESULTS.mkdir(parents=True, exist_ok=True)
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    pipeline_by_size(ss).to_csv(
        OUT_RESULTS / "registry_pipeline_by_size.csv", index=False, float_format="%.4f"
    )
    backtest_base(ss).to_csv(
        OUT_RESULTS / "registry_backtest_base.csv", index=False, float_format="%.4f"
    )
    c = candidates(ss, queue_ids)
    c.to_parquet(OUT_DATA / "candidates_v1.parquet", index=False)
    candidates_summary(c).to_csv(
        OUT_RESULTS / "candidates_v1_summary.csv", index=False, float_format="%.4f"
    )
    print(f"status sites {len(ss)}, candidates {len(c)}")


if __name__ == "__main__":
    main()
