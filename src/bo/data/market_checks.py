"""Schema and range checks for day-ahead price series (rule 11: loaders get schema and range checks).

A price frame has ``ts_utc`` (tz-aware UTC, interval start) and ``price`` (float, EUR/MWh).
Checks, all on local Europe/Berlin delivery days:

* schema: columns, dtypes, UTC timezone;
* no duplicated timestamps, sorted;
* one resolution per day, inferred from spacing, either 60 or 15 minutes; the expected regime is
  hourly before ``QH_SWITCH`` and 15-minute from it (or hourly throughout for an hourly product);
* the exact expected grid of interval starts per day: 23, 24 or 25 hours times intervals per hour
  (DST days have 23 or 25 hours); no missing or extra timestamps unless the day is a documented gap;
* no NaN prices outside documented gaps;
* prices within the harmonised clearing limits that applied on the delivery day.

``check_prices`` raises ``MarketCheckError`` listing every failure, else returns a per-day table.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from bo.market.config import DOCUMENTED_GAPS, QH_SWITCH, TZ_LOCAL, price_limits


class MarketCheckError(ValueError):
    pass


def local_day(ts_utc: pd.Series) -> pd.Series:
    return ts_utc.dt.tz_convert(TZ_LOCAL).dt.tz_localize(None).dt.normalize()


def day_length_hours(days: pd.DatetimeIndex | pd.Series) -> np.ndarray:
    """Length in hours of each local day (23, 24 or 25)."""
    d = pd.DatetimeIndex(days)
    a = d.tz_localize(TZ_LOCAL)
    b = (d + pd.Timedelta(days=1)).tz_localize(TZ_LOCAL)
    return ((b - a).total_seconds() / 3600).to_numpy()


def expected_grid(day: pd.Timestamp, minutes: int) -> pd.DatetimeIndex:
    a = day.tz_localize(TZ_LOCAL)
    b = (day + pd.Timedelta(days=1)).tz_localize(TZ_LOCAL)
    return pd.date_range(a, b, freq=f"{minutes}min", inclusive="left").tz_convert("UTC")


def infer_day_resolution(df: pd.DataFrame) -> pd.DataFrame:
    """Per local day: n intervals, set of spacings (minutes) and the inferred resolution."""
    d = df.sort_values("ts_utc")
    day = local_day(d["ts_utc"])
    step = d["ts_utc"].diff().dt.total_seconds().div(60)
    same = day.eq(day.shift())
    rows = []
    for k, g in step[same].groupby(day[same]):
        u = sorted(set(np.round(g.dropna()).astype(int)))
        rows.append((k, u))
    spac = dict(rows)
    out = day.value_counts().sort_index().rename("n").to_frame()
    out.index.name = "day"
    out["spacings"] = [spac.get(k, []) for k in out.index]
    out["res_min"] = [s[0] if len(s) == 1 else -1 for s in out["spacings"]]
    return out.reset_index()


def check_prices(df: pd.DataFrame, name: str, product: str = "auction",
                 gaps: dict[str, str] | None = None,
                 first_day: pd.Timestamp | None = None,
                 last_day: pd.Timestamp | None = None) -> pd.DataFrame:
    """Validate a price frame. ``product``: 'auction' (hourly then 15-minute at the switch),
    'hourly' (60 minutes throughout) or 'quarterhour' (15 minutes throughout)."""
    gaps = DOCUMENTED_GAPS if gaps is None else gaps
    errs: list[str] = []
    for c in ("ts_utc", "price"):
        if c not in df.columns:
            raise MarketCheckError(f"{name}: missing column {c!r}")
    ts = df["ts_utc"]
    if not isinstance(ts.dtype, pd.DatetimeTZDtype) or str(ts.dt.tz) != "UTC":
        raise MarketCheckError(f"{name}: ts_utc must be tz-aware UTC, got {ts.dtype}")
    if not pd.api.types.is_float_dtype(df["price"]):
        raise MarketCheckError(f"{name}: price must be float, got {df['price'].dtype}")
    n_dup = int(ts.duplicated().sum())
    if n_dup:
        errs.append(f"{n_dup} duplicated timestamps")
    if not ts.is_monotonic_increasing:
        errs.append("timestamps not sorted")
    d = df.drop_duplicates("ts_utc").sort_values("ts_utc")

    days = infer_day_resolution(d)
    if product == "auction":
        days["res_expected"] = np.where(days["day"] >= QH_SWITCH, 15, 60)
    else:
        days["res_expected"] = 60 if product == "hourly" else 15
    days["hours"] = day_length_hours(days["day"])
    days["n_expected"] = (days["hours"] * 60 / days["res_expected"]).astype(int)
    days["gap_documented"] = days["day"].dt.strftime("%Y-%m-%d").isin(list(gaps))

    if first_day is not None and last_day is not None:
        want = pd.date_range(first_day, last_day, freq="D")
        absent = want.difference(pd.DatetimeIndex(days["day"]))
        absent = [x for x in absent.strftime("%Y-%m-%d") if x not in gaps]
        if absent:
            errs.append(f"{len(absent)} days absent, first {absent[:5]}")

    # Exact grid per day: catches missing, extra and misaligned stamps, including DST hours.
    have = d.groupby(local_day(d["ts_utc"]))["ts_utc"].apply(lambda s: set(s))
    bad_grid = []
    for r in days.itertuples():
        if r.gap_documented:
            continue
        exp = set(expected_grid(r.day, int(r.res_expected)))
        if have[r.day] != exp:
            bad_grid.append(r.day.strftime("%Y-%m-%d"))
    days["grid_ok"] = ~days["day"].dt.strftime("%Y-%m-%d").isin(bad_grid)
    bad_res = days[(days["res_min"] != days["res_expected"]) & ~days["gap_documented"]]
    if len(bad_res):
        errs.append(f"{len(bad_res)} days with unexpected resolution, first "
                    f"{bad_res['day'].dt.strftime('%Y-%m-%d').tolist()[:5]}")
    if bad_grid:
        errs.append(f"{len(bad_grid)} days off the expected interval grid, first {bad_grid[:5]}")

    dday = local_day(d["ts_utc"])
    in_gap = dday.dt.strftime("%Y-%m-%d").isin(list(gaps))
    n_nan = int((d["price"].isna() & ~in_gap).sum())
    if n_nan:
        errs.append(f"{n_nan} NaN prices outside documented gaps")
    lo, hi = price_limits(dday)
    out_of = d["price"].notna() & ((d["price"] < lo) | (d["price"] > hi) | lo.isna())
    if out_of.any():
        errs.append(f"{int(out_of.sum())} prices outside the clearing limits, first "
                    f"{d.loc[out_of, 'ts_utc'].head(3).tolist()}")
    if errs:
        raise MarketCheckError(f"{name}: " + "; ".join(errs))
    return days


def check_summary(days: pd.DataFrame, df: pd.DataFrame, name: str) -> dict:
    """One row describing a checked series (for ``results/market/price_checks.csv``)."""
    return {
        "series": name,
        "first_day": days["day"].min().strftime("%Y-%m-%d"),
        "last_day": days["day"].max().strftime("%Y-%m-%d"),
        "n_days": len(days),
        "n_intervals": len(df),
        "n_days_60min": int((days["res_min"] == 60).sum()),
        "n_days_15min": int((days["res_min"] == 15).sum()),
        "n_days_23h": int((days["hours"] == 23).sum()),
        "n_days_25h": int((days["hours"] == 25).sum()),
        "n_documented_gap_days": int(days["gap_documented"].sum()),
        "n_nan": int(df["price"].isna().sum()),
        "price_min": float(df["price"].min()),
        "price_max": float(df["price"].max()),
        "quantity": "observed",
    }
