"""SMARD (Bundesnetzagentur) chart_data loader for the DE-LU day-ahead price, filter 4169.

Layout (verified live 2026-11-19, ``docs/research/market_data.md`` fact 22):
``{base}/4169/DE-LU/index_{res}.json`` lists weekly file keys (Unix ms, Monday 00:00 local);
``{base}/4169/DE-LU/4169_DE-LU_{res}_{key}.json`` holds ``series`` = [[ms_utc, EUR/MWh], ...].
Timestamps are interval starts in UTC. Two resolutions are used: ``hour`` (whole period) and
``quarterhour`` (from the 15-minute switch only: before 2025-10-01 the quarter-hour file repeats
the hourly price four times, checked on the week of 2018-10-01, so it is not a 15-minute product).

The responses carry no licence field. Terms (smard.de/home/datennutzung, read 2026-11-19): market
data under CC BY 4.0, credit "Bundesnetzagentur | SMARD.de"; the licensing of wholesale prices is
under review in the HEDWIG proceedings. We use SMARD prices only as a cross-check.

The index files change daily, so they are cached under the retrieval date.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from bo.data.market_raw import PoliteSession, fetch_cached, read_meta
from bo.market.config import BZN, RAW_SMARD, SMARD_BASE, SMARD_FILTER_PRICE, TZ_LOCAL

RESOLUTIONS = ("hour", "quarterhour")
SMARD_LICENCE_NOTE = ("no licence field in response; smard.de/home/datennutzung (read 2026-11-19): "
                      "CC BY 4.0, Bundesnetzagentur | SMARD.de; wholesale price licensing under "
                      "review (HEDWIG)")


def _dir(res: str) -> Path:
    return RAW_SMARD / f"{SMARD_FILTER_PRICE}_{BZN}" / res


def fetch_index(res: str, session: PoliteSession, retrieved: str) -> list[int]:
    p = _dir(res) / f"index_{res}_{retrieved}.json"
    url = f"{SMARD_BASE}/{SMARD_FILTER_PRICE}/{BZN}/index_{res}.json"
    return list(json.loads(fetch_cached(session, p, url))["timestamps"])


def week_keys(keys: list[int], first_day: pd.Timestamp, last_day: pd.Timestamp) -> list[int]:
    """Weekly keys whose week overlaps [first_day, last_day] and ends on or before last_day.

    A week starts at its key and ends 7 local days later. Weeks extending past ``last_day`` are
    incomplete at retrieval and skipped, so the cache stays immutable.
    """
    out = []
    end_excl = (last_day + pd.Timedelta(days=1)).tz_localize(TZ_LOCAL)
    first = first_day.tz_localize(TZ_LOCAL)
    for k in keys:
        ws = pd.Timestamp(k, unit="ms", tz="UTC").tz_convert(TZ_LOCAL)
        we = (ws.tz_localize(None) + pd.Timedelta(days=7)).tz_localize(TZ_LOCAL)
        if we > first and we <= end_excl:
            out.append(k)
    return out


def week_path(res: str, key: int) -> Path:
    return _dir(res) / f"{SMARD_FILTER_PRICE}_{BZN}_{res}_{key}.json"


def fetch_weeks(res: str, keys: list[int], session: PoliteSession) -> list[Path]:
    paths = []
    for k in keys:
        p = week_path(res, k)
        url = f"{SMARD_BASE}/{SMARD_FILTER_PRICE}/{BZN}/{SMARD_FILTER_PRICE}_{BZN}_{res}_{k}.json"
        fetch_cached(session, p, url)
        paths.append(p)
    return paths


class SmardSchemaError(ValueError):
    pass


def parse_week(body: bytes | str | dict) -> pd.DataFrame:
    d = body if isinstance(body, dict) else json.loads(body)
    if "series" not in d or "meta_data" not in d:
        raise SmardSchemaError("missing 'series' or 'meta_data'")
    s = d["series"]
    if any(len(r) != 2 for r in s):
        raise SmardSchemaError("series rows must be [ms, value]")
    ts = pd.to_datetime([r[0] for r in s], unit="ms", utc=True)
    price = pd.Series([r[1] for r in s], dtype="float64")
    return pd.DataFrame({"ts_utc": ts, "price": price.values})


def load_weeks(paths: list[Path], first_day: pd.Timestamp, last_day: pd.Timestamp,
               res: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Concatenate weekly files, clip to local delivery days [first_day, last_day].

    Trailing nulls (SMARD pads a week with null before publication) are dropped only when they
    fall outside the clip window; nulls inside it stay NaN and fail the completeness check.
    """
    frames, log = [], []
    for p in paths:
        frames.append(parse_week(p.read_bytes()))
        m = read_meta(p)
        log.append({"source": "smard", "endpoint": f"chart_data/{SMARD_FILTER_PRICE}/{res}",
                    "file": p.name, "retrieved_utc": m["retrieved_utc"],
                    "licence": SMARD_LICENCE_NOTE})
    df = pd.concat(frames, ignore_index=True)
    day = df["ts_utc"].dt.tz_convert(TZ_LOCAL).dt.tz_localize(None).dt.normalize()
    df = df[(day >= first_day) & (day <= last_day)]
    df = df.drop_duplicates().sort_values("ts_utc").reset_index(drop=True)
    df["source"] = f"smard_{res}"
    return df, pd.DataFrame(log)
