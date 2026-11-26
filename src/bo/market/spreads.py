"""Daily day-ahead price spread metrics on local Europe/Berlin delivery days (observed, derived).

Two bases (analysis plan 7.6, A16):

* ``hourly``: one price per clock hour for the whole sample. Before 2025-10-01 this is the hourly
  auction price; from 2025-10-01 it is the arithmetic mean of the four quarter-hour prices of the
  hour (R8, MK5). The basis is constant across the switch in construction, not in meaning: after the
  switch no hourly auction exists. ``post_switch`` marks the structural break.
* ``quarterhour``: the 15-minute auction price, from 2025-10-01 only.

Metrics per day (prices in EUR/MWh, negative hours in hours):

* ``max_min``: maximum minus minimum interval price;
* ``top_bottom``: mean of the top N hours minus mean of the bottom N hours, N = ``top_n_hours``;
  on the quarter-hour basis that is the top and bottom 4 N intervals (MK2);
* ``evening_midday``: maximum interval price whose local start lies in the evening window minus
  the minimum interval price in the midday window (MK3);
* ``neg_hours``: hours with a price below the threshold (count times interval length, MK8);
* ``mean``: the time-weighted daily mean price (context).

Days on a 23-hour or 25-hour DST day are handled by working on local wall-clock hours: on the
25-hour day the hour 02:00 occurs twice and both count; on the 23-hour day it does not exist.
A day is ``complete`` when it has exactly the expected number of intervals with no NaN.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from bo.data.market_checks import day_length_hours, local_day
from bo.market.config import MAIN_PARAMS, QH_SWITCH, TZ_LOCAL, SpreadParams

METRICS = ("max_min", "top_bottom", "evening_midday", "neg_hours", "mean")


def hourly_from_quarterhours(qh: pd.DataFrame) -> pd.DataFrame:
    """Hourly mean of the four quarter-hours of each hour. Hours with fewer than four non-NaN
    quarter-hours become NaN (never filled). Hours are UTC hours; the DE offsets are whole hours,
    so UTC hours coincide with local clock hours, also on DST days."""
    q = qh[["ts_utc", "price"]].copy()
    q["hour"] = q["ts_utc"].dt.floor("h")
    g = q.groupby("hour")["price"]
    out = pd.DataFrame({"price": g.mean(), "n": g.count()})
    out.loc[out["n"] != 4, "price"] = np.nan
    return out.drop(columns="n").rename_axis("ts_utc").reset_index()


def hourly_basis(auction: pd.DataFrame, switch: pd.Timestamp = QH_SWITCH) -> pd.DataFrame:
    """Hourly basis for the whole sample from the mixed-resolution auction series."""
    day = local_day(auction["ts_utc"])
    pre = auction.loc[day < switch, ["ts_utc", "price"]].copy()
    pre["hourly_source"] = "hourly_auction"
    post = hourly_from_quarterhours(auction.loc[day >= switch])
    post["hourly_source"] = "mean_of_quarterhours"
    return pd.concat([pre, post], ignore_index=True).sort_values("ts_utc").reset_index(drop=True)


def _top_bottom(v: np.ndarray, k: int) -> float:
    if len(v) < 2 * k:
        return np.nan
    s = np.sort(v)
    return float(s[-k:].mean() - s[:k].mean())


def daily_metrics(df: pd.DataFrame, interval_min: int,
                  params: SpreadParams = MAIN_PARAMS) -> pd.DataFrame:
    """Daily metrics on one basis. ``df`` has ``ts_utc`` and ``price`` at a single resolution."""
    d = df[["ts_utc", "price"]].sort_values("ts_utc").copy()
    loc = d["ts_utc"].dt.tz_convert(TZ_LOCAL)
    d["day"] = local_day(d["ts_utc"])
    d["hour"] = loc.dt.hour
    per_h = 60 // interval_min
    k = round(params.top_n_hours * per_h)
    e0, e1 = params.evening
    m0, m1 = params.midday
    thr = params.neg_threshold
    rows = []
    for day, g in d.groupby("day", sort=True):
        v = g["price"].to_numpy()
        h = g["hour"].to_numpy()
        ok = ~np.isnan(v)
        n_exp = int(day_length_hours(pd.DatetimeIndex([day]))[0] * per_h)
        complete = bool(len(v) == n_exp and ok.all())
        if not complete:
            rows.append({"day": day, "n": len(v), "n_expected": n_exp, "complete": False})
            continue
        ev = v[(h >= e0) & (h < e1)]
        md = v[(h >= m0) & (h < m1)]
        neg = (v <= thr) if params.neg_inclusive else (v < thr)
        rows.append({
            "day": day, "n": len(v), "n_expected": n_exp, "complete": True,
            "max_min": float(v.max() - v.min()),
            "top_bottom": _top_bottom(v, k),
            "evening_midday": float(ev.max() - md.min()) if len(ev) and len(md) else np.nan,
            "neg_hours": float(neg.sum()) / per_h,
            "mean": float(v.mean()),
        })
    out = pd.DataFrame(rows)
    for m in METRICS:
        if m not in out.columns:
            out[m] = np.nan
    out["day_hours"] = day_length_hours(out["day"])
    out["interval_min"] = interval_min
    out["post_switch"] = out["day"] >= QH_SWITCH
    out["params"] = params.label
    return out


def monthly_summary(daily: pd.DataFrame, basis: str) -> pd.DataFrame:
    """Monthly mean and median of complete days; negative hours summed. Observed (derived). A month whose series
    covers fewer days than the calendar month (the first or the current month) is flagged ``is_partial_month``
    and kept; `capacity_link.monthly_panel` drops it."""
    c = daily[daily["complete"]].copy()
    c["month"] = c["day"].dt.to_period("M").astype(str)
    g = c.groupby("month")
    out = pd.DataFrame({"n_days": g.size()})
    out["n_incomplete_days"] = (daily.assign(month=daily["day"].dt.to_period("M").astype(str))
                                .groupby("month")["complete"].apply(lambda s: int((~s).sum()))
                                .reindex(out.index).fillna(0).astype(int))
    for m in ("max_min", "top_bottom", "evening_midday", "mean"):
        out[f"{m}_mean"] = g[m].mean()
        out[f"{m}_median"] = g[m].median()
    out["neg_hours_sum"] = g["neg_hours"].sum()
    out["post_switch"] = g["post_switch"].first()
    # partial month (review m10): fewer days in the series than calendar days, e.g. the current month
    covered = daily.assign(month=daily["day"].dt.to_period("M").astype(str)).groupby("month")["day"].nunique()
    out["n_days_in_series"] = covered.reindex(out.index).fillna(0).astype(int)
    out["n_calendar_days"] = [pd.Period(m, "M").days_in_month for m in out.index]
    out["is_partial_month"] = out["n_days_in_series"] < out["n_calendar_days"]
    out.insert(0, "basis", basis)
    out["quantity"] = "observed"
    return out.reset_index()


def sensitivity_table(hourly: pd.DataFrame, quarterhour: pd.DataFrame,
                      variants: tuple[SpreadParams, ...]) -> pd.DataFrame:
    """Mean of each daily metric by period, basis and parameter variant (MK2, MK3, MK8)."""
    rows = []
    for p in (MAIN_PARAMS, *variants):
        for basis, df, res in (("hourly", hourly, 60), ("quarterhour", quarterhour, 15)):
            dm = daily_metrics(df, res, p)
            dm = dm[dm["complete"]]
            for post, g in dm.groupby("post_switch"):
                row = {"params": p.label, "basis": basis,
                       "period": "from_2025-10-01" if post else "to_2025-09-30",
                       "n_days": len(g)}
                for m in METRICS:
                    row[f"{m}_mean"] = g[m].mean()
                row["quantity"] = "observed"
                rows.append(row)
    return pd.DataFrame(rows)
