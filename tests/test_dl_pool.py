"""Offline tests of the unlabelled pool shards (bo.dl.pool)."""

import numpy as np
import pandas as pd

from bo.dl import pool
from bo.dl.data import CHANNELS, CacheConfig, chip_to_arrays

CFG = CacheConfig(store="t", start="2020-01-01", end="2020-06-01", crop=8)


def synthetic(size=8, T=6, seed=0):
    rng = np.random.default_rng(seed)
    months = np.arange(np.datetime64("2020-01", "M"), np.datetime64("2020-07", "M"))
    s2 = rng.uniform(0.0, 0.4, (T, 6, size, size)).astype(np.float32)
    vv = rng.uniform(-20, -5, (T, size, size)).astype(np.float32)
    vh = rng.uniform(-25, -10, (T, size, size)).astype(np.float32)
    s2[1] = np.nan  # missing month
    vv[2, 3, 3] = np.nan  # one missing S1 pixel
    s2[4, :, 0, 0] = np.nan
    return months, s2, vv, vh


def test_shard_format_equals_chip_to_arrays(tmp_path):
    months, s2, vv, vh = synthetic()
    ds = pool.composites_to_dataset(months, s2, vv, vh, 8)
    arrays = pool.shard_arrays(ds, CFG)
    x, m, mo = chip_to_arrays(ds, CFG)
    assert np.array_equal(arrays["x"], x) and np.array_equal(arrays["mask"], m)
    assert arrays["x"].dtype == np.float16 and arrays["mask"].dtype == np.uint8
    assert arrays["x"].shape == (6, len(CHANNELS), 8, 8) and arrays["mask"].shape == (6, 2, 8, 8)
    p = tmp_path / "a.npz"
    size = pool.write_shard(p, arrays, "a", "registry", 44, "ascending")
    assert size == p.stat().st_size
    z = np.load(p)
    assert set(pool.SHARD_KEYS) <= set(z.files)
    assert np.array_equal(z["x"], x) and np.array_equal(z["months"], mo)
    assert str(z["source"]) == "planetary_computer" and int(z["s1_relative_orbit"]) == 44
    # missing months stay missing: zeros and mask 0, no interpolation
    assert not z["mask"][1, 0].any() and not z["x"][1, :6].any()
    assert z["mask"][2, 1, 3, 3] == 0 and z["x"][2, 6, 3, 3] == 0
    assert not z["mask"][4, 0, 0, 0] and z["mask"][4, 0, 1, 1]


def test_missing_s1_gives_zero_mask():
    months, s2, _, _ = synthetic()
    arrays = pool.shard_arrays(pool.composites_to_dataset(months, s2, None, None, 8), CFG)
    assert arrays["mask"][:, 1].sum() == 0 and arrays["mask"][0, 0].all()


def test_budget_stop_and_resume(tmp_path):
    months, s2, vv, vh = synthetic()
    calls = []

    def fake(lon, lat, cfg):
        calls.append((lon, lat))
        return pool.composites_to_dataset(months, s2, vv, vh, 8), 44, "ascending"

    sites = pd.DataFrame({"pool_id": [f"s{i}" for i in range(6)], "lon": 10.0, "lat": 50.0, "kind": "t"})
    one = tmp_path / "probe.npz"
    size = pool.write_shard(one, pool.shard_arrays(pool.composites_to_dataset(months, s2, vv, vh, 8), CFG),
                            "p", "t", 44, "ascending")
    one.unlink()
    root = tmp_path / "pool"
    res = pool.run_pool(sites, int(2.5 * size), root=root, cfg=CFG, fetch=fake)
    assert res["stopped_by_budget"] and res["done"] == 3 and len(calls) == 3  # overshoot of one shard at most
    assert res["shard_bytes"] <= 2.5 * size + size
    # resume: existing shards skipped; with a larger budget the rest is fetched
    res2 = pool.run_pool(sites, 100 * size, root=root, cfg=CFG, fetch=fake)
    assert res2["skipped"] == 3 and res2["done"] == 3 and not res2["stopped_by_budget"] and len(calls) == 6
    stacked = pool.load_shards(root)
    assert stacked["x"].shape == (6, 6, 8, 8, 8) and stacked["mask"].shape == (6, 6, 2, 8, 8)


def test_failure_is_logged_and_retried(tmp_path):
    def boom(lon, lat, cfg):
        raise RuntimeError("network")

    sites = pd.DataFrame({"pool_id": ["a"], "lon": 10.0, "lat": 50.0})
    res = pool.run_pool(sites, 10**9, root=tmp_path, cfg=CFG, fetch=boom)
    assert res["failed"] == 1 and not (tmp_path / "a.npz").exists()
    log = pd.read_csv(tmp_path / "fetch_log.csv")
    assert log.status.iloc[0] == "failed"


def test_net_budget_stop(tmp_path):
    months, s2, vv, vh = synthetic()
    net = {"n": 0}

    def fake(lon, lat, cfg):
        net["n"] += 1000
        return pool.composites_to_dataset(months, s2, vv, vh, 8), 44, "ascending"

    sites = pd.DataFrame({"pool_id": [f"s{i}" for i in range(5)], "lon": 10.0, "lat": 50.0})
    res = pool.run_pool(sites, 10**12, root=tmp_path, cfg=CFG, fetch=fake, net_counter=lambda: net["n"],
                        net_byte_budget=2500)
    assert res["stopped_by_budget"] and res["done"] == 3
