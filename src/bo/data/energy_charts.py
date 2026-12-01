"""Energy-Charts API v2 loader (Fraunhofer ISE): DE-LU day-ahead prices and public net production.

Schema read from the machine-readable catalogue ``/v2`` and ``/llms-full.txt`` (2026-11-19):
every v2 endpoint returns an envelope with ISO 8601 timestamps carrying the UTC offset of the
stated ``timezone``, marking the START of each interval, ``series`` ids that key ``data[*].values``,
and a ``license`` string. A request that spans the 15-minute switch returns ``resolution: null``,
so the resolution is inferred per local day from timestamp spacing (``market_checks``).

Rate limit: ``/price`` 2 requests per minute (burst 2); other endpoints 2 per minute (burst 4).
Day inputs (``YYYY-MM-DD``) are interpreted in Europe/Berlin, so a year chunk runs from local
midnight to local midnight.

Licences: price data for DE-LU "CC BY 4.0 ... from Bundesnetzagentur | SMARD.de"; production
"CC BY 4.0 ..., attribution: energy-charts.info". Both are stored per response, and a response
whose licence field differs from the registered string stops the fetch (``assert_licence``).

``/v2/public_power`` serves 15-minute public net production for the whole sample (verified on
the chunks of 2018-10, 2025-10 and 2026-11); the series set changes over time (nuclear ends in
2023), so only the required series are checked, never the full list.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from bo.data.market_raw import PoliteSession, fetch_cached, read_meta
from bo.market.config import (
    BZN,
    EC_BASE,
    EC_PRICE_LICENCE,
    EC_PRODUCTION_LICENCE,
    PRODUCTION_INTERVAL_MIN,
    RAW_EC,
)

PRICE_SERIES = "day_ahead_price"


def year_chunks(first: pd.Timestamp, last: pd.Timestamp) -> list[tuple[str, str]]:
    """Calendar-year chunks of local delivery days, clipped to [first, last]."""
    out = []
    for y in range(first.year, last.year + 1):
        a = max(first, pd.Timestamp(f"{y}-01-01"))
        b = min(last, pd.Timestamp(f"{y}-12-31"))
        out.append((a.strftime("%Y-%m-%d"), b.strftime("%Y-%m-%d")))
    return out


def month_chunks(first: pd.Timestamp, last: pd.Timestamp) -> list[tuple[str, str]]:
    out = []
    for m in pd.period_range(first, last, freq="M"):
        a = max(first, m.start_time.normalize())
        b = min(last, m.end_time.normalize())
        out.append((a.strftime("%Y-%m-%d"), b.strftime("%Y-%m-%d")))
    return out


def price_path(start: str, end: str, bzn: str = BZN) -> Path:
    return RAW_EC / "price" / f"price_{bzn}_{start}_{end}.json"


def production_path(start: str, end: str, country: str = "de") -> Path:
    return RAW_EC / "public_power" / f"public_power_{country}_{start}_{end}.json"


def fetch_prices(first: pd.Timestamp, last: pd.Timestamp, session: PoliteSession | None = None,
                 bzn: str = BZN) -> list[Path]:
    session = session or PoliteSession(min_interval_s=35)
    paths = []
    for a, b in year_chunks(first, last):
        p = price_path(a, b, bzn)
        fetch_cached(session, p, f"{EC_BASE}/v2/price", {"bzn": bzn, "start": a, "end": b},
                     licence_key="license")
        assert_licence(p, EC_PRICE_LICENCE)
        paths.append(p)
    return paths


def fetch_production(first: pd.Timestamp, last: pd.Timestamp,
                     session: PoliteSession | None = None, country: str = "de") -> list[Path]:
    """Monthly chunks (about 1.7 MB each at 15-minute resolution). Not run by default."""
    session = session or PoliteSession(min_interval_s=35)
    paths = []
    for a, b in month_chunks(first, last):
        p = production_path(a, b, country)
        fetch_cached(session, p, f"{EC_BASE}/v2/public_power",
                     {"country": country, "start": a, "end": b}, licence_key="license")
        assert_licence(p, EC_PRODUCTION_LICENCE)
        paths.append(p)
    return paths


class EnvelopeError(ValueError):
    pass


def assert_licence(path: Path, expected: str) -> None:
    """Stop if a cached response carries a licence field other than the registered one
    (docs/data_sources.md; MK14). Never use the data and never silently re-register."""
    lic = read_meta(path).get("licence")
    if lic != expected:
        raise EnvelopeError(
            f"{path.name}: licence field {lic!r} differs from the registered {expected!r}; "
            "stop and report (docs/data_sources.md, rule 6)")


def parse_envelope(body: bytes | str | dict, endpoint: str) -> tuple[pd.DataFrame, dict]:
    """Return a wide frame indexed by ``ts_utc`` (interval start, UTC) and the envelope header."""
    d = body if isinstance(body, dict) else json.loads(body)
    for k in ("schema_version", "endpoint", "timezone", "series", "data", "license"):
        if k not in d:
            raise EnvelopeError(f"missing envelope key {k!r}")
    if d["endpoint"] != endpoint:
        raise EnvelopeError(f"endpoint {d['endpoint']!r}, expected {endpoint!r}")
    if not str(d["schema_version"]).startswith("2"):
        raise EnvelopeError(f"unsupported schema_version {d['schema_version']!r}")
    if d.get("deprecated"):
        raise EnvelopeError("endpoint flagged deprecated")
    ids = [s["id"] for s in d["series"]]
    ts = pd.to_datetime([r["timestamp"] for r in d["data"]], utc=True, format="ISO8601")
    vals = pd.DataFrame([r["values"] for r in d["data"]], columns=ids, dtype="float64")
    vals.index = pd.DatetimeIndex(ts, name="ts_utc")
    header = {k: v for k, v in d.items() if k != "data"}
    return vals, header


def parse_price(body: bytes | str | dict) -> pd.DataFrame:
    """Long price frame: ``ts_utc``, ``price`` (EUR/MWh), ``license``."""
    vals, h = parse_envelope(body, "price")
    if h.get("unit") != "EUR / MWh":
        raise EnvelopeError(f"unexpected price unit {h.get('unit')!r}")
    if PRICE_SERIES not in vals.columns:
        raise EnvelopeError("price series missing")
    out = vals[[PRICE_SERIES]].rename(columns={PRICE_SERIES: "price"}).reset_index()
    out["license"] = h["license"]
    return out


def load_prices(paths: list[Path]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Concatenate cached price chunks. Returns (prices, licence log by response)."""
    frames, log = [], []
    for p in paths:
        frames.append(parse_price(p.read_bytes()))
        m = read_meta(p)
        log.append({"source": "energy_charts", "endpoint": "/v2/price", "file": p.name,
                    "retrieved_utc": m["retrieved_utc"], "licence": m.get("licence")})
    df = pd.concat(frames, ignore_index=True).sort_values("ts_utc", kind="stable")
    df["source"] = "energy_charts"
    return df.reset_index(drop=True), pd.DataFrame(log)


PRODUCTION_KEEP = ("solar", "wind_onshore", "wind_offshore", "load", "residual_load")


def parse_production(body: bytes | str | dict) -> pd.DataFrame:
    vals, h = parse_envelope(body, "public_power")
    if h.get("unit") != "MW":
        raise EnvelopeError(f"unexpected production unit {h.get('unit')!r}")
    if h.get("interval_minutes") not in (None, PRODUCTION_INTERVAL_MIN):
        raise EnvelopeError(f"unexpected interval_minutes {h.get('interval_minutes')!r}")
    missing = [c for c in PRODUCTION_KEEP if c not in vals.columns]
    if missing:
        raise EnvelopeError(f"production series missing: {missing}")
    out = vals[list(PRODUCTION_KEEP)].reset_index()
    out["license"] = h["license"]
    return out


def load_production(paths: list[Path]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Concatenate cached production chunks. Returns (production, licence log by response)."""
    frames, log = [], []
    for p in paths:
        frames.append(parse_production(p.read_bytes()))
        m = read_meta(p)
        log.append({"source": "energy_charts", "endpoint": "/v2/public_power", "file": p.name,
                    "retrieved_utc": m["retrieved_utc"], "licence": m.get("licence")})
    df = pd.concat(frames, ignore_index=True).sort_values("ts_utc", kind="stable")
    return df.reset_index(drop=True), pd.DataFrame(log)


def daily_energy(prod: pd.DataFrame, tz: str = "Europe/Berlin") -> pd.DataFrame:
    """Daily energy in MWh per series on local delivery days: sum of MW times interval hours.

    The interval of each row is the spacing to the next timestamp (the last row of the frame
    reuses the previous spacing), so mixed 15-minute and hourly records integrate correctly.
    """
    p = prod.sort_values("ts_utc").reset_index(drop=True)
    dt_h = p["ts_utc"].diff().shift(-1).dt.total_seconds() / 3600
    dt_h.iloc[-1] = dt_h.iloc[-2] if len(p) > 1 else float("nan")
    day = p["ts_utc"].dt.tz_convert(tz).dt.tz_localize(None).dt.normalize()
    cols = [c for c in PRODUCTION_KEEP if c in p.columns]
    e = p[cols].mul(dt_h, axis=0)
    e["day"] = day.values
    out = e.groupby("day")[cols].sum(min_count=1)
    out.columns = [f"{c}_mwh" for c in cols]
    return out.reset_index()
