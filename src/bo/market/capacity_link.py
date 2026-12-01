"""Descriptive monthly association between spreads and registry battery capacity (plan 7.6, H5).

Prepared as code only. ``make market`` does not run it on real data: the pre-registered model
needs solar share, wind share and load as controls, and those series are not downloaded yet.

Model: monthly mean spread = a + b * log(capacity) + month-of-year + controls + break dummies
(from 2025-10-01; 2021-09 to 2023-06, A84) + e, by OLS. Interval for b: moving-block bootstrap
over blocks of ``block_len`` consecutive months, seed ``bo.paths.SEED``.

Capacity is *observed* (registry, ``results/registry/capacity_monthly_national.csv``, battery,
end-of-month stock, utility-scale units only). Spreads are *observed* (market data). The
coefficient b is a descriptive partial association, not a causal effect. Confounders that remain
even with controls: gas and carbon prices (no licence-clean free series, R9), the 2022 crisis
beyond a dummy, the price cap change of 2022-05-11, cross-border flows and neighbouring markets,
pumped hydro and other flexibility (including home and commercial batteries below 1 MW that the
registry series excludes), demand response, negative-price rules, the 2018 zone split, the
2025-10-01 product switch, and the shared time trend of solar, batteries and spreads.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from bo.market.config import LinkConfig
from bo.paths import SEED

LABEL = "descriptive association (observed vs observed); not a causal effect"
QUANTITY_TYPE = "descriptive association; not causal"


def sentence_rule(coef: float, ci95_hi: float) -> bool:
    """Plan 7.6 [P]: the text may say capacity growth "coincides" with spread compression only if
    the adjusted association is negative with a 95 percent interval excluding zero in the sample
    up to 2025-09. Applied to that sample's coefficient and interval only."""
    return bool(coef < 0 and ci95_hi < 0)


def monthly_panel(spreads_monthly: pd.DataFrame, capacity: pd.DataFrame, metric: str,
                  controls: pd.DataFrame | None = None, cfg: LinkConfig | None = None,
                  allow_missing_controls: bool = False) -> tuple[pd.DataFrame, list[str]]:
    """Join monthly spreads (hourly basis) with battery capacity and controls.

    Returns the panel and the list of omitted controls. Months with zero capacity and partial
    months (capacity or spreads) are dropped.
    """
    cfg = cfg or LinkConfig()
    s = spreads_monthly[spreads_monthly["basis"] == "hourly"]
    if "is_partial_month" in s:  # a month with fewer covered days than calendar days (review m10)
        s = s[~s["is_partial_month"].astype(bool)]
    s = s[["month", metric]]
    c = capacity[capacity["technology"] == "battery"]
    if "is_partial_month" in c:
        c = c[~c["is_partial_month"].astype(bool)]
    c = c[["month", cfg.capacity_col]].rename(columns={cfg.capacity_col: "capacity"})
    p = s.merge(c, on="month", how="inner")
    p = p[(p["capacity"] > 0) & (p["month"] <= cfg.end_month)].copy()
    omitted = list(cfg.controls)
    if controls is not None:
        have = [k for k in cfg.controls if k in controls.columns]
        p = p.merge(controls[["month", *have]], on="month", how="left")
        omitted = [k for k in cfg.controls if k not in have]
    if omitted and not allow_missing_controls:
        raise ValueError(f"pre-registered controls missing: {omitted} (plan 7.6)")
    p["log_capacity"] = np.log(p["capacity"])
    mo = pd.PeriodIndex(p["month"], freq="M")
    for k in range(2, 13):
        p[f"moy_{k:02d}"] = (mo.month == k).astype(float)
    p["d_post_switch"] = (p["month"] >= "2025-10").astype(float)
    p["d_crisis"] = ((p["month"] >= cfg.crisis[0]) & (p["month"] <= cfg.crisis[1])).astype(float)
    p = p.sort_values("month").reset_index(drop=True)
    return p, omitted


CONTROL_COLUMNS = ("solar_share", "wind_share", "load_twh")


def design(p: pd.DataFrame, metric: str) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Design matrix. A pre-registered control with a missing month raises (review m10): dropping the control
    silently would bypass the "pre-registered controls missing" error of `monthly_panel`. Columns without
    variation in the sample (a break dummy outside the sample) are left out and named in ``regressors``."""
    ctrl = [c for c in CONTROL_COLUMNS if c in p.columns]
    gaps = {c: int(p[c].isna().sum()) for c in ctrl if p[c].isna().any()}
    if gaps:
        raise ValueError(f"pre-registered controls have missing months {gaps} (plan 7.6); fill the source, "
                         "do not drop the control")
    cols = ["log_capacity", *[c for c in p.columns if c.startswith("moy_")], *ctrl, "d_post_switch", "d_crisis"]
    if p[["log_capacity", metric]].isna().any().any():
        raise ValueError("missing spread or capacity months in the panel")
    cols = [c for c in cols if p[c].std() > 0]
    X = np.column_stack([np.ones(len(p)), p[cols].to_numpy(float)])
    return X, p[metric].to_numpy(float), ["const", *cols]


def ols(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return beta


def moving_block_indices(n: int, block_len: int, rng: np.random.Generator) -> np.ndarray:
    starts = rng.integers(0, n - block_len + 1, size=int(np.ceil(n / block_len)))
    idx = np.concatenate([np.arange(s, s + block_len) for s in starts])
    return idx[:n]


def association(p: pd.DataFrame, metric: str, cfg: LinkConfig | None = None,
                seed: int = SEED) -> dict:
    cfg = cfg or LinkConfig()
    X, y, names = design(p, metric)
    j = names.index("log_capacity")
    b = ols(X, y)[j]
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(cfg.n_boot):
        i = moving_block_indices(len(y), cfg.block_len, rng)
        Xi = X[i]
        if np.linalg.matrix_rank(Xi) < X.shape[1]:
            continue  # a resample without variation in some dummy; skipped and counted
        boots.append(ols(Xi, y[i])[j])
    boots = np.asarray(boots)
    lo, hi = np.quantile(boots, [0.025, 0.975]) if len(boots) else (np.nan, np.nan)
    return {"metric": metric, "coef_log_capacity": float(b), "ci95_lo": float(lo),
            "ci95_hi": float(hi), "n_months": len(y), "first_month": p["month"].iloc[0],
            "last_month": p["month"].iloc[-1], "n_boot_used": len(boots),
            "block_len": cfg.block_len, "regressors": ";".join(names[1:]), "label": LABEL,
            "quantity_type": QUANTITY_TYPE}
