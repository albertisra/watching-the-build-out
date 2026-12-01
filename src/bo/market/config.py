"""Market data constants. Every value here is registered in ``docs/assumptions.md`` Part 13.

All quantities derived from these sources are *observed* (market data), except the outputs of
``bo.market.capacity_link``, which are descriptive statistics and not causal estimates.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from bo.paths import PROCESSED, RAW, RESULTS

TZ_LOCAL = "Europe/Berlin"  # the trading day of the DE-LU day-ahead auction (MK1)
BZN = "DE-LU"

RAW_MARKET = RAW / "market"
RAW_EC = RAW_MARKET / "energy_charts"
RAW_SMARD = RAW_MARKET / "smard"
PROCESSED_MARKET = PROCESSED / "market"
RESULTS_MARKET = RESULTS / "market"

EC_BASE = "https://api.energy-charts.info"
SMARD_BASE = "https://www.smard.de/app/chart_data"
SMARD_FILTER_PRICE = 4169  # DE-LU day-ahead price, verified empirically (docs/research/market_data.md)
USER_AGENT = "bo-research-client/0.1"

# Licence fields registered in docs/data_sources.md before use (rule 6). A response whose
# licence field differs from the registered string stops the run (MK14); it is never used silently.
EC_PRICE_LICENCE = ("CC BY 4.0 (creativecommons.org/licenses/by/4.0) from "
                    "Bundesnetzagentur | SMARD.de")
EC_PRODUCTION_LICENCE = ("CC BY 4.0 (creativecommons.org/licenses/by/4.0), attribution: "
                         "energy-charts.info")

# /v2/public_power serves 15-minute public net production for the whole sample; verified on the
# chunks of 2018-10, 2025-10 and 2026-11-01 to 11-15 (interval_minutes 15, one regime, no switch).
PRODUCTION_INTERVAL_MIN = 15
# Plausibility cap per production series and load, MW (MK13): a coarse unit-error guard, about
# 2.5 times the largest interval value seen in those chunks (75.7 GW load), far above any
# simultaneous national aggregate. A value above it stops the loader.
PRODUCTION_CAP_MW = 200_000.0

# First delivery day of the DE-LU bidding zone (docs/research/market_data.md, fact 31).
DE_LU_START = pd.Timestamp("2018-10-01")
# First delivery day with 15-minute day-ahead products (V8, docs/research/market_data.md fact 27).
QH_SWITCH = pd.Timestamp("2025-10-01")
# Last delivery day used (MK6): end of the last complete SMARD week at retrieval (2026-11-19).
END_DAY = pd.Timestamp("2026-11-15")

# Harmonised SDAC clearing price limits by first delivery day (MK4,
# docs/research/market_data.md fact 32). Floor -500 throughout; cap 3000 then 4000 from 2022-05-11.
PRICE_LIMITS: tuple[tuple[pd.Timestamp, float, float], ...] = (
    (pd.Timestamp("2018-10-01"), -500.0, 3000.0),
    (pd.Timestamp("2022-05-11"), -500.0, 4000.0),
)

# Prices are published with two decimals; agreement within half a cent is rounding (MK7).
ROUND_TOL = 0.005 + 1e-9

# Documented gaps: local delivery days allowed to be incomplete, with reason. Empty: none found.
DOCUMENTED_GAPS: dict[str, str] = {}

# Spread metric parameters (A16, MK2, MK3, MK8).
TOP_N_HOURS = 4
EVENING_WINDOW = (17, 21)  # local clock hours [start, end) of the evening peak window
MIDDAY_WINDOW = (10, 16)  # local clock hours [start, end) of the midday trough window
NEG_THRESHOLD = 0.0  # price strictly below this counts as a negative-price interval


@dataclass(frozen=True)
class SpreadParams:
    top_n_hours: float = TOP_N_HOURS
    evening: tuple[int, int] = EVENING_WINDOW
    midday: tuple[int, int] = MIDDAY_WINDOW
    neg_threshold: float = NEG_THRESHOLD
    neg_inclusive: bool = False  # True counts price <= threshold (sensitivity of MK8)
    label: str = "main"


MAIN_PARAMS = SpreadParams()
SENSITIVITY_PARAMS: tuple[SpreadParams, ...] = (
    SpreadParams(top_n_hours=2, label="top_n_2"),
    SpreadParams(top_n_hours=3, label="top_n_3"),
    SpreadParams(top_n_hours=6, label="top_n_6"),
    SpreadParams(evening=(16, 20), midday=(9, 15), label="windows_minus_1h"),
    SpreadParams(evening=(18, 22), midday=(11, 17), label="windows_plus_1h"),
    SpreadParams(neg_inclusive=True, label="neg_le_zero"),
)


@dataclass(frozen=True)
class LinkConfig:
    """Descriptive monthly association (analysis plan 7.6). Not causal."""

    block_len: int = 12  # moving-block bootstrap block, months
    n_boot: int = 2000
    end_month: str = "2025-09"  # plan 7.6: the coincidence statement uses data up to 2025-09
    crisis: tuple[str, str] = ("2021-09", "2023-06")  # A84
    capacity_col: str = "gross_mw"  # MK9
    controls: tuple[str, ...] = field(default=("solar_share", "wind_share", "load_twh"))


def price_limits(day: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Floor and cap that apply on each local delivery day (naive dates)."""
    lo = pd.Series(float("nan"), index=day.index)
    hi = pd.Series(float("nan"), index=day.index)
    for start, f, c in PRICE_LIMITS:
        m = day >= start
        lo[m], hi[m] = f, c
    return lo, hi
