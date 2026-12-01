"""Market data layer: DST days, the 15-minute switch, schema and range checks, spreads, cross-check.

All inputs are synthetic or tiny literal fixtures shaped like the verified API responses.
"""

import json

import numpy as np
import pandas as pd
import pytest

from bo.data import energy_charts as ec
from bo.data import smard
from bo.data.market_checks import (
    MarketCheckError,
    check_licences,
    check_prices,
    check_production,
    day_length_hours,
    expected_grid,
    production_summary,
)
from bo.data.market_raw import RawCacheError, read_raw, write_raw
from bo.market import capacity_link as cl
from bo.market import controls as ctrl
from bo.market import crosscheck, link, spreads
from bo.market.config import LinkConfig, SpreadParams

T = pd.Timestamp
TZ = "Europe/Berlin"


def auction(first: str, last: str, switch: str = "2025-10-01", f=None) -> pd.DataFrame:
    """Synthetic auction series: hourly before ``switch``, 15-minute from it. Price = f(local)."""
    f = f or (lambda loc: 50.0 + 10 * np.sin(loc.hour / 24 * 2 * np.pi))
    parts = []
    for day in pd.date_range(first, last, freq="D"):
        res = 15 if day >= T(switch) else 60
        parts.append(expected_grid(day, res))
    ts = parts[0].append(parts[1:])
    loc = ts.tz_convert(TZ)
    return pd.DataFrame({"ts_utc": ts, "price": np.asarray(f(loc), dtype=float)})


# ---------- DST ----------

def test_day_lengths_on_dst_days():
    d = pd.DatetimeIndex(["2025-03-30", "2025-03-31", "2025-10-26", "2025-10-27"])
    assert day_length_hours(d).tolist() == [23, 24, 25, 24]


@pytest.mark.parametrize("day,res,n", [("2025-03-30", 60, 23), ("2025-03-30", 15, 92),
                                       ("2025-10-26", 60, 25), ("2025-10-26", 15, 100),
                                       ("2024-06-01", 60, 24)])
def test_expected_grid_counts(day, res, n):
    g = expected_grid(T(day), res)
    assert len(g) == n and g.is_unique and str(g.tz) == "UTC"


def test_fall_back_day_starts_at_local_midnight():
    g = expected_grid(T("2025-10-26"), 15)
    assert g[0] == T("2025-10-25 22:00", tz="UTC")  # 00:00 CEST
    assert g[-1] == T("2025-10-26 22:45", tz="UTC")  # 23:45 CET


# ---------- checks ----------

def test_checks_pass_across_switch_and_dst():
    df = auction("2025-09-28", "2025-10-28")
    days = check_prices(df, "syn", "auction", first_day=T("2025-09-28"), last_day=T("2025-10-28"))
    assert set(days.loc[days["day"] < T("2025-10-01"), "res_min"]) == {60}
    assert set(days.loc[days["day"] >= T("2025-10-01"), "res_min"]) == {15}
    assert int(days.loc[days["day"] == T("2025-10-26"), "n"].iloc[0]) == 100
    df = auction("2025-03-29", "2025-03-31")
    days = check_prices(df, "syn", "auction")
    assert days["n"].tolist() == [24, 23, 24]


def test_check_rejects_duplicates():
    df = auction("2024-01-01", "2024-01-02")
    df = pd.concat([df, df.iloc[[5]]]).sort_values("ts_utc", kind="stable")
    with pytest.raises(MarketCheckError, match="duplicated"):
        check_prices(df, "syn", "auction")


def test_check_rejects_missing_interval_and_absent_day():
    df = auction("2024-01-01", "2024-01-03").drop(index=30)
    with pytest.raises(MarketCheckError, match="grid"):
        check_prices(df, "syn", "auction")
    df = auction("2024-01-01", "2024-01-03")
    df = df[df["ts_utc"].dt.tz_convert(TZ).dt.day != 2]
    with pytest.raises(MarketCheckError, match="absent"):
        check_prices(df, "syn", "auction", first_day=T("2024-01-01"), last_day=T("2024-01-03"))


def test_documented_gap_is_allowed():
    df = auction("2024-01-01", "2024-01-03").drop(index=30)
    check_prices(df, "syn", "auction", gaps={"2024-01-02": "test gap"})


def test_check_rejects_wrong_resolution_regime():
    # 15-minute day before the switch
    df = auction("2025-09-29", "2025-09-30", switch="2025-09-30")
    with pytest.raises(MarketCheckError, match="resolution"):
        check_prices(df, "syn", "auction")
    # hourly day after the switch
    df = auction("2025-10-01", "2025-10-02", switch="2026-01-01")
    with pytest.raises(MarketCheckError, match="resolution"):
        check_prices(df, "syn", "auction")
    # hourly product must be hourly throughout
    with pytest.raises(MarketCheckError):
        check_prices(auction("2025-10-01", "2025-10-01"), "syn", "hourly")


def test_check_price_bounds_by_date():
    df = auction("2022-05-09", "2022-05-12")
    loc = df["ts_utc"].dt.tz_convert(TZ)
    ok = df.copy()
    ok.loc[(loc.dt.day == 11) & (loc.dt.hour == 19), "price"] = 3500.0  # cap 4000 from 05-11
    ok.loc[(loc.dt.day == 9) & (loc.dt.hour == 3), "price"] = -500.0  # floor is inclusive
    check_prices(ok, "syn", "auction")
    bad = df.copy()
    bad.loc[(loc.dt.day == 10) & (loc.dt.hour == 19), "price"] = 3500.0  # cap 3000 on 05-10
    with pytest.raises(MarketCheckError, match="clearing limits"):
        check_prices(bad, "syn", "auction")
    bad = df.copy()
    bad.loc[3, "price"] = -500.01
    with pytest.raises(MarketCheckError, match="clearing limits"):
        check_prices(bad, "syn", "auction")
    bad = df.copy()
    bad.loc[3, "price"] = np.nan
    with pytest.raises(MarketCheckError, match="NaN"):
        check_prices(bad, "syn", "auction")


def test_check_schema():
    df = auction("2024-01-01", "2024-01-01")
    naive = df.assign(ts_utc=df["ts_utc"].dt.tz_localize(None))
    with pytest.raises(MarketCheckError, match="UTC"):
        check_prices(naive, "syn", "auction")
    with pytest.raises(MarketCheckError, match="float"):
        check_prices(df.assign(price=df["price"].astype(str)), "syn", "auction")
    with pytest.raises(MarketCheckError, match="missing column"):
        check_prices(df.drop(columns="price"), "syn", "auction")


# ---------- hourly basis and spreads ----------

def test_hourly_from_quarterhours_mean_and_incomplete_hour():
    qh = auction("2025-10-26", "2025-10-26", f=lambda loc: np.arange(len(loc), dtype=float))
    h = spreads.hourly_from_quarterhours(qh)
    assert len(h) == 25
    assert h["price"].iloc[0] == pytest.approx(1.5)  # mean of 0, 1, 2, 3
    h2 = spreads.hourly_from_quarterhours(qh.drop(index=5))
    assert np.isnan(h2["price"].iloc[1]) and h2["price"].notna().sum() == 24


def test_hourly_basis_marks_source_and_is_continuous():
    df = auction("2025-09-29", "2025-10-02")
    h = spreads.hourly_basis(df)
    check_prices(h, "syn", "hourly", first_day=T("2025-09-29"), last_day=T("2025-10-02"))
    assert (h["hourly_source"] == "hourly_auction").sum() == 48
    assert (h["hourly_source"] == "mean_of_quarterhours").sum() == 48


def _one_day(day: str, res: int, hourly_prices: dict[int, float], default: float = 50.0):
    g = expected_grid(T(day), res)
    loc = g.tz_convert(TZ)
    p = [hourly_prices.get(h, default) for h in loc.hour]
    return pd.DataFrame({"ts_utc": g, "price": np.asarray(p, float)})


def test_daily_metrics_known_values():
    prices = {12: -20.0, 13: -10.0, 11: 0.0, 19: 200.0, 18: 150.0, 3: 300.0}
    df = _one_day("2024-06-03", 60, prices)
    m = spreads.daily_metrics(df, 60).iloc[0]
    assert m["complete"] and m["n"] == 24
    assert m["max_min"] == 320.0
    # top four: 300, 200, 150, 50; bottom four: -20, -10, 0, 50
    assert m["top_bottom"] == pytest.approx((700 / 4) - (20 / 4))
    # evening 17-20 max 200 (hour 3 is outside), midday 10-15 min -20
    assert m["evening_midday"] == 220.0
    assert m["neg_hours"] == 2.0
    m0 = spreads.daily_metrics(df, 60, SpreadParams(neg_inclusive=True)).iloc[0]
    assert m0["neg_hours"] == 3.0


def test_quarterhour_metrics_scale_n_and_hours():
    prices = {12: -20.0, 13: -10.0, 19: 200.0}
    h = spreads.daily_metrics(_one_day("2024-06-03", 60, prices), 60).iloc[0]
    q = spreads.daily_metrics(_one_day("2024-06-03", 15, prices), 15).iloc[0]
    for k in ("max_min", "top_bottom", "evening_midday", "neg_hours", "mean"):
        assert q[k] == pytest.approx(h[k])
    assert q["n"] == 96


def test_daily_metrics_dst_days():
    fall = spreads.daily_metrics(_one_day("2025-10-26", 15, {2: -5.0}), 15).iloc[0]
    assert fall["complete"] and fall["n_expected"] == 100 and fall["day_hours"] == 25
    assert fall["neg_hours"] == 2.0  # local 02:00 occurs twice
    spring = spreads.daily_metrics(_one_day("2025-03-30", 60, {2: -5.0, 12: -1.0}), 60).iloc[0]
    assert spring["complete"] and spring["n_expected"] == 23
    assert spring["neg_hours"] == 1.0  # local 02:00 does not exist


def test_incomplete_day_has_no_metrics():
    df = _one_day("2024-06-03", 60, {}).drop(index=4)
    m = spreads.daily_metrics(df, 60).iloc[0]
    assert not m["complete"] and np.isnan(m["max_min"])
    s = spreads.monthly_summary(spreads.daily_metrics(df, 60), "hourly")
    assert s.empty or s["n_days"].sum() == 0


def test_monthly_summary_counts():
    df = auction("2024-01-01", "2024-02-29")
    s = spreads.monthly_summary(spreads.daily_metrics(df, 60), "hourly")
    assert s["n_days"].tolist() == [31, 29] and set(s["quantity"]) == {"observed"}
    assert not s["is_partial_month"].any()


def test_monthly_summary_flags_partial_month():
    """Review m10: a month the series covers only in part (the current month) is flagged."""
    df = auction("2024-01-01", "2024-02-15")
    s = spreads.monthly_summary(spreads.daily_metrics(df, 60), "hourly").set_index("month")
    assert not s.loc["2024-01", "is_partial_month"] and s.loc["2024-02", "is_partial_month"]
    assert s.loc["2024-02", "n_days_in_series"] == 15 and s.loc["2024-02", "n_calendar_days"] == 29


# ---------- loaders ----------

def _ec_envelope(endpoint="price", unit="EUR / MWh", resolution=None, deprecated=False):
    data = [{"timestamp": t, "values": {"day_ahead_price": v}} for t, v in [
        ("2025-10-26T02:45:00+02:00", 1.0), ("2025-10-26T02:00:00+01:00", 2.0),
        ("2025-10-26T02:15:00+01:00", -3.5)]]
    return {"schema_version": "2.0", "endpoint": endpoint, "timezone": TZ,
            "resolution": resolution, "unit": unit,
            "series": [{"id": "day_ahead_price", "name": "Day-ahead spot market price"}],
            "data": data, "license": "CC BY 4.0 (creativecommons.org/licenses/by/4.0) from "
            "Bundesnetzagentur | SMARD.de", "deprecated": deprecated}


def test_ec_parse_price_converts_offsets_to_utc():
    df = ec.parse_price(json.dumps(_ec_envelope()).encode())
    assert df["ts_utc"].tolist() == [T("2025-10-26 00:45", tz="UTC"),
                                     T("2025-10-26 01:00", tz="UTC"),
                                     T("2025-10-26 01:15", tz="UTC")]
    assert df["price"].tolist() == [1.0, 2.0, -3.5]
    assert df["license"].iloc[0].endswith("SMARD.de")


@pytest.mark.parametrize("kw,msg", [({"unit": "EUR/kWh"}, "unit"), ({"endpoint": "x"}, "endpoint"),
                                    ({"deprecated": True}, "deprecated")])
def test_ec_parse_rejects_bad_envelopes(kw, msg):
    with pytest.raises(ec.EnvelopeError, match=msg):
        ec.parse_price(_ec_envelope(**kw))


def test_ec_parse_rejects_missing_licence():
    e = _ec_envelope()
    del e["license"]
    with pytest.raises(ec.EnvelopeError, match="license"):
        ec.parse_price(e)


def test_ec_chunks():
    ch = ec.year_chunks(T("2018-10-01"), T("2020-03-15"))
    assert ch == [("2018-10-01", "2018-12-31"), ("2019-01-01", "2019-12-31"),
                  ("2020-01-01", "2020-03-15")]
    assert ec.month_chunks(T("2024-01-15"), T("2024-02-10")) == [("2024-01-15", "2024-01-31"),
                                                                ("2024-02-01", "2024-02-10")]


def test_production_parse_and_daily_energy():
    cols = list(ec.PRODUCTION_KEEP)
    g = expected_grid(T("2025-03-30"), 15)  # 23-hour day
    data = [{"timestamp": t.tz_convert(TZ).isoformat(), "values": {c: 1000.0 for c in cols}}
            for t in g]
    env = {"schema_version": "2.0", "endpoint": "public_power", "timezone": TZ, "unit": "MW",
           "interval_minutes": 15, "series": [{"id": c} for c in cols], "data": data,
           "license": "CC BY 4.0 (creativecommons.org/licenses/by/4.0), attribution: "
           "energy-charts.info", "deprecated": False}
    p = ec.parse_production(env)
    e = ec.daily_energy(p)
    assert len(e) == 1 and e["solar_mwh"].iloc[0] == pytest.approx(23_000.0)


def _pp_envelope(ts, values: dict[str, float] | None = None,
                licence: str | None = ec.EC_PRODUCTION_LICENCE):
    cols = list(ec.PRODUCTION_KEEP)
    v = {c: 1000.0 for c in cols}
    v.update(values or {})
    return {"schema_version": "2.0", "endpoint": "public_power", "timezone": TZ, "unit": "MW",
            "interval_minutes": 15, "series": [{"id": c} for c in cols],
            "data": [{"timestamp": t.tz_convert(TZ).isoformat(), "values": {c: float(v[c])
                                                                           for c in cols}}
                     for t in ts],
            "license": licence, "deprecated": False}


def test_production_parse_rejects_interval_and_missing_series():
    g = expected_grid(T("2024-06-01"), 15)
    with pytest.raises(ec.EnvelopeError, match="interval_minutes"):
        ec.parse_production({**_pp_envelope(g), "interval_minutes": 60})
    env = _pp_envelope(g)
    env["series"] = [s for s in env["series"] if s["id"] != "load"]
    with pytest.raises(ec.EnvelopeError, match="missing"):
        ec.parse_production(env)


def test_assert_licence_stops_on_mismatch(tmp_path):
    good = tmp_path / "good.json"
    write_raw(good, b"{}", {"url": "u", "licence": ec.EC_PRODUCTION_LICENCE})
    ec.assert_licence(good, ec.EC_PRODUCTION_LICENCE)
    bad = tmp_path / "bad.json"
    write_raw(bad, b"{}", {"url": "u", "licence": "proprietary, no redistribution"})
    with pytest.raises(ec.EnvelopeError, match="differs from the registered"):
        ec.assert_licence(bad, ec.EC_PRODUCTION_LICENCE)
    none = tmp_path / "none.json"
    write_raw(none, b"{}", {"url": "u"})
    with pytest.raises(ec.EnvelopeError, match="differs"):
        ec.assert_licence(none, ec.EC_PRODUCTION_LICENCE)


def test_load_production_builds_licence_log(tmp_path):
    g = expected_grid(T("2024-01-01"), 15)
    p = tmp_path / "public_power_de_2024-01-01_2024-01-31.json"
    write_raw(p, json.dumps(_pp_envelope(g)).encode(),
              {"url": "u", "retrieved_utc": "2026-11-30T00:00:00+00:00",
               "licence": ec.EC_PRODUCTION_LICENCE})
    df, log = ec.load_production([p])
    assert len(df) == len(g) and set(log["endpoint"]) == {"/v2/public_power"}
    assert log["licence"].tolist() == [ec.EC_PRODUCTION_LICENCE]
    assert log["source"].tolist() == ["energy_charts"]


def test_smard_parse_and_week_selection():
    w = smard.parse_week({"meta_data": {"version": 1}, "series": [[1761519600000, 5.0],
                                                                  [1761523200000, None]]})
    assert w["ts_utc"].iloc[0] == T("2025-10-26 23:00", tz="UTC") and np.isnan(w["price"].iloc[1])
    with pytest.raises(smard.SmardSchemaError):
        smard.parse_week({"series": []})
    # weeks keyed Monday 00:00 local: 2025-10-20 (CEST, 22:00 UTC) and 2025-10-27 (CET, 23:00 UTC)
    keys = [1760911200000, 1761519600000]
    assert smard.week_keys(keys, T("2025-10-01"), T("2025-11-02")) == keys
    assert smard.week_keys(keys, T("2025-10-01"), T("2025-10-30")) == [1760911200000]
    assert smard.week_keys(keys, T("2025-10-27"), T("2025-11-02")) == [1761519600000]


def test_raw_cache_is_write_once_and_tamper_evident(tmp_path):
    p = tmp_path / "x.json"
    write_raw(p, b'{"a": 1}', {"url": "u"})
    assert read_raw(p) == b'{"a": 1}'
    with pytest.raises(FileExistsError):
        write_raw(p, b'{"a": 2}', {"url": "u"})
    p.write_bytes(b'{"a": 3}')
    with pytest.raises(RawCacheError, match="changed"):
        read_raw(p)


# ---------- cross-check ----------

def test_crosscheck_tolerance():
    a = auction("2024-01-01", "2024-01-01")
    b = a.copy()
    b.loc[0, "price"] += 0.005  # rounding
    b.loc[1, "price"] += 0.02  # mismatch
    b = b.drop(index=2)
    s, m = crosscheck.compare(a, b, "t", "a", "b")
    assert s["n_matched"] == 23 and s["n_only_a"] == 1 and s["n_above_tolerance"] == 1
    assert m["ts_utc"].tolist() == [a["ts_utc"].iloc[1]]


# ---------- production checks and monthly controls (observed, market data) ----------

def prod_frame(first: str, last: str, **vals) -> pd.DataFrame:
    """Synthetic public_power frame: 15-minute throughout, one value per series."""
    base = {"solar": 1000.0, "wind_onshore": 2000.0, "wind_offshore": 500.0,
            "load": 40_000.0, "residual_load": 15_000.0}
    base.update(vals)
    parts = [expected_grid(day, 15) for day in pd.date_range(first, last, freq="D")]
    ts = parts[0].append(parts[1:])
    return pd.DataFrame({"ts_utc": ts,
                         **{k: np.full(len(ts), v, dtype=float) for k, v in base.items()}})


def test_check_production_passes_across_dst():
    days = check_production(prod_frame("2018-10-26", "2018-10-28"), "syn",
                            first_day=T("2018-10-26"), last_day=T("2018-10-28"))
    assert days["n"].tolist() == [96, 96, 100]  # 2018-10-28 is a 25-hour day
    assert set(days["res_min"]) == {15}


@pytest.mark.parametrize("mutate,msg", [
    (lambda d: d.assign(solar=lambda x: x["solar"].where(x.index != 5)), "NaN"),
    (lambda d: d.assign(solar=lambda x: x["solar"] - 2000.0), "negative"),
    (lambda d: d.assign(load=lambda x: x["load"] * 0.0), "strictly positive"),
    (lambda d: d.assign(load=lambda x: x["load"] * 1000.0), "plausibility cap"),
    (lambda d: pd.concat([d, d.iloc[[5]]]).sort_values("ts_utc", kind="stable"), "duplicated"),
    (lambda d: d.drop(index=10), "grid"),
    (lambda d: d[d["ts_utc"].dt.tz_convert(TZ).dt.day != 2], "absent"),
    (lambda d: d.assign(ts_utc=d["ts_utc"].dt.tz_localize(None)), "UTC"),
    (lambda d: d.drop(columns="residual_load"), "missing column"),
    (lambda d: d.drop(columns="load"), "missing column"),
])
def test_check_production_rejects(mutate, msg):
    df = prod_frame("2024-01-01", "2024-01-03")
    with pytest.raises(MarketCheckError, match=msg):
        check_production(mutate(df), "syn", first_day=T("2024-01-01"),
                         last_day=T("2024-01-03"))


def test_check_production_rejects_hourly_resolution():
    df = prod_frame("2024-01-01", "2024-01-01").iloc[::4].reset_index(drop=True)
    with pytest.raises(MarketCheckError, match="resolution"):
        check_production(df, "syn", first_day=T("2024-01-01"), last_day=T("2024-01-01"))


def test_production_summary_rows():
    days = check_production(prod_frame("2024-01-01", "2024-01-02"), "syn",
                            first_day=T("2024-01-01"), last_day=T("2024-01-02"))
    s = pd.DataFrame(production_summary(days, prod_frame("2024-01-01", "2024-01-02"), "syn"))
    assert set(s["quantity"]) == {"observed"} and len(s) == len(ec.PRODUCTION_KEEP)
    assert s.set_index("series").loc["syn:load", "value_max"] == pytest.approx(40_000.0)


def test_check_licences_matches_registered_strings():
    log = pd.DataFrame([{"source": "energy_charts", "endpoint": "/v2/public_power",
                         "file": "a.json", "licence": ec.EC_PRODUCTION_LICENCE}])
    exp = {("energy_charts", "/v2/public_power"): ec.EC_PRODUCTION_LICENCE}
    check_licences(log, exp)  # registered: passes
    with pytest.raises(MarketCheckError, match="differs from the registered"):
        check_licences(log.assign(licence="other terms"), exp)
    with pytest.raises(MarketCheckError, match="unregistered endpoint"):
        check_licences(log, {})
    with pytest.raises(MarketCheckError, match="empty"):
        check_licences(pd.DataFrame(columns=["source", "endpoint", "file", "licence"]), {})


def test_monthly_controls_known_values():
    de = ec.daily_energy(prod_frame("2024-01-01", "2024-01-31"))
    m = ctrl.monthly_controls(de, T("2024-01-01"), T("2024-01-31")).iloc[0]
    assert m["solar_share"] == pytest.approx(1000 / 40_000)
    assert m["wind_share"] == pytest.approx(2500 / 40_000)
    assert m["load_twh"] == pytest.approx(40_000 * 24 * 31 / 1e6)
    assert not m["is_partial_month"] and m["quantity"] == "observed"


def test_monthly_controls_flags_partial_month():
    de = ec.daily_energy(prod_frame("2024-01-01", "2024-02-15"))
    m = ctrl.monthly_controls(de, T("2024-01-01"), T("2024-02-15")).set_index("month")
    assert not m.loc["2024-01", "is_partial_month"]
    assert m.loc["2024-02", "is_partial_month"]
    assert m.loc["2024-02", "n_days_in_series"] == 15
    assert m.loc["2024-02", "n_calendar_days"] == 29


def test_monthly_controls_missing_month_raises():
    de = ec.daily_energy(prod_frame("2024-01-01", "2024-01-31"))
    with pytest.raises(MarketCheckError, match="absent"):
        ctrl.monthly_controls(de, T("2024-01-01"), T("2024-02-29"))


def test_monthly_controls_share_out_of_range_raises():
    de = ec.daily_energy(prod_frame("2024-01-01", "2024-01-31", solar=50_000.0))
    with pytest.raises(MarketCheckError, match="outside"):
        ctrl.monthly_controls(de, T("2024-01-01"), T("2024-01-31"))
    de = ec.daily_energy(prod_frame("2024-01-01", "2024-01-31", load=0.0, solar=0.0,
                                    wind_onshore=0.0, wind_offshore=0.0, residual_load=0.0))
    with pytest.raises(MarketCheckError, match="non-positive monthly load"):
        ctrl.monthly_controls(de, T("2024-01-01"), T("2024-01-31"))


# ---------- capacity link (code only, synthetic) ----------

def _panel_inputs(beta=-10.0, n=72, seed=0):
    rng = np.random.default_rng(seed)
    months = pd.period_range("2019-01", periods=n, freq="M").astype(str)
    cap = np.exp(np.linspace(np.log(50), np.log(3000), n))
    moy = pd.PeriodIndex(months, freq="M").month
    y = 80 + beta * np.log(cap) + 5 * np.sin(moy / 12 * 2 * np.pi) + rng.normal(0, 1, n)
    sp = pd.DataFrame({"basis": "hourly", "month": months, "top_bottom_mean": y})
    capdf = pd.DataFrame({"month": months, "technology": "battery", "gross_mw": cap,
                          "is_partial_month": False})
    ctrl = pd.DataFrame({"month": months, "solar_share": rng.normal(0, 1, n),
                         "wind_share": rng.normal(0, 1, n), "load_twh": rng.normal(0, 1, n)})
    return sp, capdf, ctrl


def test_capacity_link_requires_controls():
    sp, capdf, _ = _panel_inputs()
    with pytest.raises(ValueError, match="controls missing"):
        cl.monthly_panel(sp, capdf, "top_bottom_mean")


def test_capacity_link_refuses_control_gaps_and_partial_months():
    """Review m10: a control with a missing month raises instead of being dropped; partial months leave."""
    sp, capdf, ctrl = _panel_inputs()
    cfg = LinkConfig(n_boot=20, end_month="2099-12")
    gap = ctrl.copy()
    gap.loc[3, "wind_share"] = np.nan
    p, _ = cl.monthly_panel(sp, capdf, "top_bottom_mean", gap, cfg)
    with pytest.raises(ValueError, match="missing months"):
        cl.association(p, "top_bottom_mean", cfg)
    part = sp.assign(is_partial_month=False)
    part.loc[part.index[-1], "is_partial_month"] = True
    p2, _ = cl.monthly_panel(part, capdf, "top_bottom_mean", ctrl, cfg)
    p3, _ = cl.monthly_panel(sp, capdf, "top_bottom_mean", ctrl, cfg)
    assert len(p2) == len(p3) - 1


def test_capacity_link_recovers_synthetic_slope():
    sp, capdf, ctrl_df = _panel_inputs()
    cfg = LinkConfig(n_boot=200, end_month="2099-12")
    p, omitted = cl.monthly_panel(sp, capdf, "top_bottom_mean", ctrl_df, cfg)
    assert omitted == []
    r = cl.association(p, "top_bottom_mean", cfg)
    assert r["coef_log_capacity"] == pytest.approx(-10.0, abs=1.0)
    assert r["ci95_lo"] < r["coef_log_capacity"] < r["ci95_hi"]
    assert "not a causal" in r["label"]
    assert r["quantity_type"] == "descriptive association; not causal"


def test_sentence_rule_follows_plan_7_6():
    """Negative with a 95 percent interval excluding zero, and nothing else, allows the sentence."""
    assert cl.sentence_rule(-3.0, -0.2)
    assert not cl.sentence_rule(-3.0, 0.2)  # interval includes zero
    assert not cl.sentence_rule(-3.0, 0.0)  # interval touches zero
    assert not cl.sentence_rule(3.0, 5.0)  # positive association


def _link_inputs(n=27, first="2024-01", beta=-8.0, seed=1):
    """Synthetic monthly tables shaped like the real ones: spreads, controls, capacity."""
    rng = np.random.default_rng(seed)
    months = pd.period_range(first, periods=n, freq="M").astype(str)
    cap = np.exp(np.linspace(np.log(300), np.log(5000), n))
    moy = pd.PeriodIndex(months, freq="M").month
    base = 90 + beta * np.log(cap) + 8 * np.sin(moy / 12 * 2 * np.pi) + rng.normal(0, 0.5, n)
    sp = pd.DataFrame({"month": np.concatenate([months, months]),
                       "basis": ["hourly"] * n + ["quarterhour"] * n,
                       **{m: np.concatenate([base, base]) + rng.normal(0, 1.0, 2 * n)
                          for m in link.METRICS}})
    sp["is_partial_month"] = False
    sp.loc[n - 1, "is_partial_month"] = True  # the last hourly month, like the current month
    sp["quantity"] = "observed"
    ctrl_df = pd.DataFrame({"month": months, "solar_share": rng.uniform(0.05, 0.15, n),
                            "wind_share": rng.uniform(0.15, 0.45, n),
                            "load_twh": rng.uniform(38, 52, n), "quantity": "observed"})
    capdf = pd.DataFrame({"month": np.concatenate([months, months]),
                          "technology": ["battery"] * n + ["ground_pv"] * n,
                          "gross_mw": np.concatenate([cap, cap * 10]),
                          "is_partial_month": False})
    capdf.loc[n - 1, "is_partial_month"] = True  # the last battery month
    return sp, capdf, ctrl_df


def test_link_runner_end_to_end(tmp_path, monkeypatch):
    """The runner joins the three tables, fits both samples and writes panel, coefficients, note."""
    sp, capdf, ctrl_df = _link_inputs()
    monkeypatch.setattr(link, "RESULTS_MARKET", tmp_path)
    monkeypatch.setattr(link, "RESULTS", tmp_path)
    monkeypatch.setattr(link, "PANEL_CSV", tmp_path / "association_panel_monthly.csv")
    monkeypatch.setattr(link, "COEF_CSV", tmp_path / "association_log_capacity.csv")
    monkeypatch.setattr(link, "NOTE_MD", tmp_path / "association_note.md")
    (tmp_path / "registry").mkdir()
    sp.to_csv(tmp_path / "spreads_monthly.csv", index=False)
    ctrl_df.to_csv(tmp_path / "controls_monthly.csv", index=False)
    capdf.to_csv(tmp_path / "registry/capacity_monthly_national.csv", index=False)

    coef = link.run()
    assert len(coef) == 6 and set(coef["sample"]) == {"full", "to_2025-09"}
    assert set(coef["metric"]) == set(link.METRICS)
    assert set(coef["quantity_type"]) == {cl.QUANTITY_TYPE}
    full = coef[coef["sample"] == "full"].iloc[0]
    sent = coef[coef["sample"] == "to_2025-09"]
    assert full["last_month"] == "2026-02"  # 2026-03 is a flagged partial month
    assert set(sent["last_month"]) == {"2025-09"}  # the plan's sentence-rule sample
    assert pd.isna(coef[coef["sample"] == "full"]["sentence_rule_met"]).all()
    # the recorded verdict is exactly the plan's rule applied to the recorded numbers
    for r in sent.itertuples():
        assert r.sentence_rule_met == cl.sentence_rule(r.coef_log_capacity, r.ci95_hi)
    panel = pd.read_csv(tmp_path / "association_panel_monthly.csv")
    assert set(panel["quantity_type"]) == {"observed"}
    note = (tmp_path / "association_note.md").read_text()
    assert "not a causal effect" in note and "coincides with spread compression" in note
    assert "gas and carbon" in note and "R9" in note
    assert str(link.SEED) in note and "association_log_capacity.csv" in note
    for line in note.splitlines():  # writing rules: no dash punctuation
        assert " -- " not in line and " — " not in line and " – " not in line
    # the note's verdict matches the coefficient table it cites
    row = coef[(coef["sample"] == "to_2025-09")
               & (coef["metric"] == "top_bottom_mean")].iloc[0]
    if row["sentence_rule_met"]:
        assert "The rule is met" in note
    else:
        assert "no association beyond the shared trend was found" in note


def test_link_runner_refuses_without_controls(tmp_path, monkeypatch):
    sp, capdf, _ = _link_inputs()
    monkeypatch.setattr(link, "RESULTS_MARKET", tmp_path)
    monkeypatch.setattr(link, "RESULTS", tmp_path)
    (tmp_path / "registry").mkdir()
    sp.to_csv(tmp_path / "spreads_monthly.csv", index=False)
    capdf.to_csv(tmp_path / "registry/capacity_monthly_national.csv", index=False)
    with pytest.raises(SystemExit, match="with-production"):
        link.run()
