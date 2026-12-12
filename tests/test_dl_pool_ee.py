"""Offline tests of the Earth Engine pool backend (bo.dl.pool_ee): exclusion rule, shard format, budgets."""

import numpy as np
import pandas as pd

from bo.dl import pool_ee as P
from bo.dl.data import CacheConfig, chip_to_arrays

CFG = CacheConfig(store="t", start="2020-01-01", end="2020-06-01", crop=8)


def _xy(lon, lat):
    x, y = P.to_3035(lon, lat)
    return np.column_stack([x, y])


def test_block_ids_match_split_convention():
    from bo.timeline.splits import block_of

    x, y = P.to_3035([10.0, 7.5], [51.0, 49.0])
    ids = P.block_ids(x, y)
    for i in range(2):
        bx, by = block_of(float(x[i]), float(y[i]))
        assert ids[i] == f"E{bx}N{by}"


def test_exclusion_rule():
    lon0, lat0 = 10.0, 51.0
    f0_blocks = set(P.block_ids(*P.to_3035([lon0], [lat0])))
    f0_xy = _xy([lon0], [lat0])
    q_xy = np.vstack([f0_xy, _xy([13.0], [52.5])])
    # same location, 1 km away (still in the block), 1.5 degrees away, near a non-fold-0 queue site only
    lon = [lon0, lon0 + 0.014, lon0 + 1.5, 13.01, 6.0]
    lat = [lat0, lat0, lat0, 52.5, 49.0]
    r = P.exclusion_reasons(lon, lat, f0_blocks, f0_xy, q_xy)
    assert r.in_fold0_block.tolist() == [True, True, False, False, False]
    assert r.near_fold0_site.tolist() == [True, True, False, False, False]
    assert r.near_queue_site.tolist() == [True, True, False, True, False]
    assert (~r.any(axis=1)).tolist() == [False, False, True, False, True]


def test_footprint_touching_block_edge_is_excluded():
    """A centre just outside a fold-0 block whose 320 m chip reaches into it is excluded."""
    x0, y0 = P.to_3035([10.0], [51.0])
    bx = np.floor(x0[0] / P.BLOCK_M) * P.BLOCK_M  # west edge of the block
    from pyproj import Transformer

    lon, lat = Transformer.from_crs(3035, 4326, always_xy=True).transform(bx - 100.0, y0[0])  # 100 m west of the edge
    f0 = set(P.block_ids(np.array([x0[0]]), np.array([y0[0]])))
    assert not (set(P.block_ids(np.array([bx - 100.0]), np.array([y0[0]]))) & f0)  # centre is outside
    assert P.footprint_blocks(lon, lat) & f0  # footprint is not


def test_interleave_keeps_strata_proportional_in_prefix():
    s = pd.DataFrame({"pool_id": [f"a{i}" for i in range(20)] + [f"b{i}" for i in range(10)],
                      "stratum": ["a"] * 20 + ["b"] * 10})
    head = P.interleave(s).head(15).stratum.value_counts()
    assert head["a"] == 10 and head["b"] == 5


def _synthetic(size=8, T=6):
    rng = np.random.default_rng(0)
    months = np.arange(np.datetime64("2020-01", "M"), np.datetime64("2020-07", "M"))
    s2 = rng.uniform(0, 0.4, (T, 6, size, size)).astype(np.float32)
    s2[1] = np.nan
    vv = rng.uniform(-20, -5, (T, size, size)).astype(np.float32)
    vh = rng.uniform(-25, -10, (T, size, size)).astype(np.float32)
    return months, s2, vv, vh


def test_run_writes_earthengine_shards_in_chip_format_and_resumes(tmp_path):
    months, s2, vv, vh = _synthetic()
    calls = []

    def fake(pid, lon, lat, cfg, budget, log_request):
        calls.append(pid)
        log_request("s2", 2020)
        log_request("s1", 2020)
        return P.composites_to_dataset(months, s2, vv, vh, 8), 44, "ascending", 1234

    sites = pd.DataFrame({"pool_id": [f"s{i}" for i in range(3)], "lon": 10.0, "lat": 50.0,
                          "stratum": "t", "kind": "k"})
    logged = []
    # CFG-shaped run: the module cfg is 32 px, so shard arrays are compared on the 8 px fake via monkeypatched crop
    import bo.dl.pool_ee as m

    m.DEFAULT_CROP = 8
    m.DEFAULT_START, m.DEFAULT_END = "2020-01-01", "2020-06-01"
    try:
        res = P.run_pool_ee(sites, root=tmp_path / "p", fetch=fake, bench=tmp_path / "b.csv",
                            log_request_factory=lambda pid: (lambda k, y: logged.append((pid, k, y))), workers=1)
    finally:
        m.DEFAULT_CROP, m.DEFAULT_START, m.DEFAULT_END = 32, "2017-01-01", "2026-10-01"
    assert res["done"] == 3 and res["failed"] == 0 and len(calls) == 3 and len(logged) == 6
    z = np.load(tmp_path / "p" / "s0.npz")
    x, mask, mo = chip_to_arrays(P.composites_to_dataset(months, s2, vv, vh, 8), CFG)
    assert str(z["source"]) == "earthengine" and int(z["s1_relative_orbit"]) == 44
    assert np.array_equal(z["x"], x) and np.array_equal(z["mask"], mask) and np.array_equal(z["months"], mo)
    assert z["x"].dtype == np.float16 and z["mask"].dtype == np.uint8
    assert not z["mask"][1, 0].any() and not z["x"][1, :6].any()  # missing month stays missing
    bench = pd.read_csv(tmp_path / "b.csv")
    assert (bench.status == "ok").all() and len(bench) == 3
    # resume: nothing is fetched again
    res2 = P.run_pool_ee(sites, root=tmp_path / "p", fetch=fake, bench=tmp_path / "b.csv",
                         log_request_factory=lambda pid: (lambda k, y: None), workers=1)
    assert res2["done"] == 0 and len(calls) == 3


def test_budget_reserve_blocks_site_that_does_not_fit():
    b = P.Budget(0.0, 0.0, 2.5 * P.SITE_COST_S, 10 * P.SITE_COST_S)
    assert b.reserve(P.SITE_COST_S) and b.reserve(P.SITE_COST_S) and not b.reserve(P.SITE_COST_S)
    b2 = P.Budget(0.0, 9.5 * P.SITE_COST_S, 10 * P.SITE_COST_S, 10 * P.SITE_COST_S)  # month cap binds
    assert not b2.reserve(P.SITE_COST_S)
    b3 = P.Budget(0.0, 0.0, 10 * P.SITE_COST_S, 10 * P.SITE_COST_S, net_cap=100)
    b3.add_net(100)
    assert not b3.reserve(1.0)


def test_failures_stop_the_run(tmp_path):
    def boom(*a):
        raise RuntimeError("quota")

    sites = pd.DataFrame({"pool_id": [f"s{i}" for i in range(8)], "lon": 10.0, "lat": 50.0, "stratum": "t",
                          "kind": "k"})
    res = P.run_pool_ee(sites, root=tmp_path / "p", fetch=boom, bench=tmp_path / "b.csv",
                        log_request_factory=lambda pid: (lambda k, y: None), workers=1, max_consecutive_fail=3)
    assert res["stopped"] == "consecutive_failures" and res["failed"] == 3
    assert not list((tmp_path / "p").glob("*.npz"))


def test_cost_constants_match_estimate_csv():
    e = pd.read_csv(P.paths.RESULTS / "imagery" / "ee_cost_estimate.csv")
    assert abs(e.measured_eecu_s_per_site_year_s2.iloc[0] * 3 - P.EECU_PER_REQUEST["s2"]) < 0.05
    assert abs(e.measured_eecu_s_per_site_year_s1.iloc[0] * 3 - P.EECU_PER_REQUEST["s1"]) < 0.05


def test_min_free_disk_stops_run(tmp_path):
    sites = pd.DataFrame({"pool_id": ["a", "b"], "lon": 10.0, "lat": 50.0, "stratum": "t", "kind": "k"})
    calls = []
    res = P.run_pool_ee(sites, root=tmp_path / "p", fetch=lambda *a: calls.append(1), bench=tmp_path / "b.csv",
                        log_request_factory=lambda pid: (lambda k, y: None), workers=1, min_free_bytes=10**15)
    assert res["stopped"] == "free_disk" and not calls


def test_task_use_by_stage(tmp_path):
    log = tmp_path / "q.csv"
    now = pd.Timestamp.now("UTC").strftime("%Y-%m-%dT00:00:00Z")
    pd.DataFrame({"timestamp_utc": [now, now, now], "stage": ["x", "y", "y"], "platform": ["earthengine"] * 3,
                  "eecu_seconds": [1.0, 2.0, 4.0]}).to_csv(log, index=False)
    assert P.task_and_month_use(log, stage="y") == (6.0, 7.0)


def test_pv_order_is_balanced_and_ids_safe():
    from bo.dl import pv_ee

    n = 120
    fl = pd.DataFrame({"site_id": [f"way/{i}" for i in range(n)],
                       "label_class": ["A"] * 80 + ["N_random"] * 40,
                       "lon": 10.0, "lat": 50.0, "cap_class": ["1-5 MW"] * 40 + ["5-20 MW"] * 40 + [None] * 40,
                       "fold": [1.0, 2.0] * 60})
    o = pv_ee.ordered_sites(fl)
    assert len(o) == n and o.pool_id.is_unique and not o.pool_id.str.contains("/").any()
    head = o.head(30)
    assert (head.label_class == "A").sum() in range(18, 23)  # 2/3 of the list, proportional prefix
    assert set(head.fold) == {1.0, 2.0}
    assert o.equals(pv_ee.ordered_sites(fl))  # seeded
