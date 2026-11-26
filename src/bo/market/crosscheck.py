"""Agreement between two price series on matching UTC interval starts (observed vs observed).

A mismatch is an absolute difference above ``ROUND_TOL`` (half a cent: both sources publish two
decimals, and a computed hourly mean of quarter-hours is unrounded). Every mismatch is listed.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from bo.market.config import ROUND_TOL


def compare(a: pd.DataFrame, b: pd.DataFrame, name: str, a_name: str, b_name: str,
            tol: float = ROUND_TOL) -> tuple[dict, pd.DataFrame]:
    m = a[["ts_utc", "price"]].merge(b[["ts_utc", "price"]], on="ts_utc", how="outer",
                                     suffixes=("_a", "_b"), indicator=True)
    both = m[(m["_merge"] == "both")]
    both = both[both["price_a"].notna() & both["price_b"].notna()]
    diff = (both["price_a"] - both["price_b"]).abs()
    mism = both.loc[diff > tol, ["ts_utc", "price_a", "price_b"]].copy()
    mism["abs_diff"] = diff[diff > tol]
    mism.insert(0, "comparison", name)
    summary = {
        "comparison": name, "a": a_name, "b": b_name,
        "first_ts_utc": both["ts_utc"].min(), "last_ts_utc": both["ts_utc"].max(),
        "n_a": int(a["price"].notna().sum()), "n_b": int(b["price"].notna().sum()),
        "n_matched": len(both),
        "n_only_a": int((m["_merge"] == "left_only").sum()),
        "n_only_b": int((m["_merge"] == "right_only").sum()),
        "tolerance_eur_mwh": round(tol, 6),
        "n_above_tolerance": len(mism),
        "max_abs_diff": float(diff.max()) if len(diff) else np.nan,
        "mean_abs_diff": float(diff.mean()) if len(diff) else np.nan,
        "quantity": "observed",
    }
    return summary, mism
