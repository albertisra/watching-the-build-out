"""Monthly production controls for the descriptive capacity link (plan 7.6, H5): observed.

From the checked Energy-Charts public net production frame (MW, 15-minute, UTC interval
starts), ``bo.data.energy_charts.daily_energy`` integrates each series to MWh per local
delivery day; this module aggregates to calendar months and builds the pre-registered
controls of ``bo.market.capacity_link.CONTROL_COLUMNS``:

* ``solar_share``  = monthly solar energy / monthly load energy (MK12);
* ``wind_share``   = monthly (wind_onshore + wind_offshore) energy / monthly load energy;
* ``load_twh``     = monthly load energy in TWh.

Shares are taken of load, one of the two bases the provider itself publishes
(``renewable_share_of_load``); the alternative base, total public net generation, needs a
classification of every series into production and non-production, and the series set
changes over time (nuclear ends in 2023), so it is a sensitivity, not the primary (MK12).

A month the daily series covers only in part (the first or the current month) is flagged
``is_partial_month`` and dropped by ``capacity_link.monthly_panel`` (MK11). Every quantity
here is *observed* (market data).
"""

from __future__ import annotations

import pandas as pd

from bo.data.energy_charts import PRODUCTION_KEEP
from bo.data.market_checks import MarketCheckError

WIND_COLS = ("wind_onshore", "wind_offshore")


def monthly_controls(daily: pd.DataFrame, first_day: pd.Timestamp,
                     last_day: pd.Timestamp) -> pd.DataFrame:
    """Aggregate daily energy (MWh, local delivery days) to monthly controls and check them.

    ``daily`` is the output of ``bo.data.energy_charts.daily_energy``: one row per local day
    with ``<series>_mwh`` per required series. Raises ``MarketCheckError`` on a missing month,
    NaN energy, a non-positive load or a share outside [0, 1].
    """
    want = [f"{c}_mwh" for c in PRODUCTION_KEEP]
    missing = [c for c in ("day", *want) if c not in daily.columns]
    if missing:
        raise MarketCheckError(f"monthly controls: missing column(s) {missing}")
    d = daily[["day", *want]].copy()
    d["month"] = d["day"].dt.to_period("M")
    months = pd.period_range(first_day, last_day, freq="M")
    n_days = d.groupby("month")["day"].nunique()
    absent = [str(m) for m in months if m not in n_days.index]
    if absent:
        raise MarketCheckError(f"monthly controls: {len(absent)} month(s) absent, "
                               f"first {absent[:5]}")

    out = d.groupby("month")[want].sum(min_count=1)
    out["wind_mwh"] = out[[f"{c}_mwh" for c in WIND_COLS]].sum(axis=1)
    out = out.drop(columns=[f"{c}_mwh" for c in WIND_COLS])

    errs: list[str] = []
    if out.isna().any().any():
        errs.append("NaN monthly energy")
    if (out["load_mwh"] <= 0).any():
        errs.append("non-positive monthly load")
    out["solar_share"] = out["solar_mwh"] / out["load_mwh"]
    out["wind_share"] = out["wind_mwh"] / out["load_mwh"]
    for s in ("solar_share", "wind_share"):
        bad = (out[s] < 0) | (out[s] > 1) | out[s].isna()
        if bad.any():
            errs.append(f"{s} outside [0, 1] in months "
                        f"{out.index[bad].astype(str).tolist()[:5]}")
    if errs:
        raise MarketCheckError("monthly controls: " + "; ".join(errs))

    for c in ("solar", "wind", "load", "residual_load"):
        out[f"{c}_twh"] = out.pop(f"{c}_mwh") / 1e6
    # partial month (MK11): fewer days in the series than calendar days, e.g. the current month
    out["n_days_in_series"] = n_days.reindex(out.index).fillna(0).astype(int)
    out["n_calendar_days"] = [m.days_in_month for m in out.index]
    out["is_partial_month"] = out["n_days_in_series"] < out["n_calendar_days"]
    out.index.name = "month"
    out = out.reset_index()
    out["month"] = out["month"].astype(str)
    out["quantity"] = "observed"
    return out
