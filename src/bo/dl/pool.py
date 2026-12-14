"""Unlabelled pretraining pool (docs/dl_plan.md, task D7): locations straight into compact per-site shards.

Each shard `data/processed/dl/pool/<pool_id>.npz` has the same arrays as the labelled cache of `bo.dl.data`:
x float16 (T, 8, crop, crop) in `CHANNELS` order, mask uint8 (T, 2, crop, crop), months U7. Missing months are
0 with mask 0 and are never interpolated. The Sentinel-2 and Sentinel-1 composites come from the existing
Planetary Computer code (`bo.imagery.s2pipe.build_s2`, `s1pipe.build_s1`: SCL 4/5/6 rule, baseline offset,
one relative orbit and direction per site chosen by `select_orbit`). The arrays are produced by calling
`bo.dl.data.chip_to_arrays` on an in-memory dataset, so crop, months and mask semantics cannot drift.

Platform: Planetary Computer only (Sentinel-1 RTC gamma0 terrain). The labelled cache is Earth Engine
(sigma0), which sits about 0.6 to 1.0 dB lower (docs/imagery_chip_store.md); do not pool the two without a
platform flag. Every shard stores `source = planetary_computer`.
Attribution: Contains modified Copernicus Sentinel data 2015-2026. Values are observed (measurements).
"""

from __future__ import annotations

import csv
import time
import traceback
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

from bo import paths

from .data import DEFAULT_CROP, DEFAULT_END, DEFAULT_START, S2_BANDS, CacheConfig, chip_to_arrays

POOL_DIR = paths.PROCESSED / "dl" / "pool"
SOURCE = "planetary_computer"
ATTRIBUTION = "Contains modified Copernicus Sentinel data 2015-2026"
SHARD_KEYS = ("x", "mask", "months", "site_id", "source", "s1_relative_orbit", "s1_direction",
              "s2_clear_months", "s1_months", "kind")


class BudgetReached(RuntimeError):
    """Raised (and caught by `run_pool`) when the byte budget would be exceeded."""


def shard_path(pool_id: str, root: Path | None = None) -> Path:
    return (root or POOL_DIR) / f"{pool_id}.npz"


def dir_bytes(root: Path) -> int:
    return sum(p.stat().st_size for p in root.glob("*.npz")) if root.exists() else 0


def composites_to_dataset(months: np.ndarray, s2_refl: np.ndarray | None, vv: np.ndarray | None,
                          vh: np.ndarray | None, size: int) -> xr.Dataset:
    """In-memory dataset in the layout `chip_to_arrays` reads. Absent sensors become all NaN."""
    T = len(months)
    nan = np.full((T, size, size), np.nan, np.float32)
    s2 = s2_refl if s2_refl is not None else np.full((T, len(S2_BANDS), size, size), np.nan, np.float32)
    return xr.Dataset(
        {"s2_refl": (("month", "band", "y", "x"), s2),
         "s1_vv_db": (("month", "y", "x"), vv if vv is not None else nan),
         "s1_vh_db": (("month", "y", "x"), vh if vh is not None else nan)},
        coords={"month": months.astype("datetime64[ns]"), "band": list(S2_BANDS)},
    )


def shard_arrays(ds: xr.Dataset, cfg: CacheConfig) -> dict:
    x, mask, months = chip_to_arrays(ds, cfg)
    return {"x": x, "mask": mask, "months": months}


def write_shard(path: Path, arrays: dict, site_id: str, kind: str, s1_orbit: int, s1_dir: str,
                source: str = SOURCE) -> int:
    """Write one shard atomically; returns its size in bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.stem + ".tmp.npz")
    mask = arrays["mask"]
    np.savez_compressed(
        tmp, x=arrays["x"], mask=mask, months=arrays["months"], site_id=np.array(site_id),
        source=np.array(source), s1_relative_orbit=np.array(int(s1_orbit)), s1_direction=np.array(s1_dir),
        s2_clear_months=np.array(int(mask[:, 0].any(axis=(1, 2)).sum())),
        s1_months=np.array(int(mask[:, 1].any(axis=(1, 2)).sum())), kind=np.array(kind),
    )
    tmp.replace(path)
    return path.stat().st_size


def fetch_site(lon: float, lat: float, cfg: CacheConfig, workers: int | None = None):
    """Planetary Computer fetch of one location. Returns (dataset, s1_orbit, s1_direction)."""
    from bo.imagery.composite import month_index
    from bo.imagery.config import ChipConfig
    from bo.imagery.geo import chip_grid
    from bo.imagery.s1pipe import build_s1
    from bo.imagery.s2pipe import build_s2

    icfg = ChipConfig(size=cfg.crop)
    grid = chip_grid(lon, lat, cfg.crop, icfg.res)
    months = month_index(cfg.start, cfg.end)
    s2 = build_s2(grid, lon, lat, cfg.start, cfg.end, icfg, workers=workers, months=months)
    s1 = build_s1(grid, cfg.start, cfg.end, icfg, workers=workers, months=months)
    ds = composites_to_dataset(months, s2["refl"], s1["vv_db"] if s1 else None,
                               s1["vh_db"] if s1 else None, cfg.crop)
    return ds, (s1["relative_orbit"] if s1 else -1), (s1["direction"] if s1 else "none")


LOG_FIELDS = ["pool_id", "kind", "lon", "lat", "status", "bytes", "seconds", "net_bytes", "s2_clear_months",
              "s1_months", "s1_relative_orbit", "s1_direction", "error"]


def run_pool(sites: pd.DataFrame, byte_budget: int, root: Path | None = None, cfg: CacheConfig | None = None,
             fetch: Callable | None = None, log_csv: Path | None = None,
             net_counter: Callable[[], int] | None = None, workers: int | None = None,
             net_byte_budget: int | None = None) -> dict:
    """Fetch ``sites`` (columns pool_id, lon, lat, optional kind) into shards, resumable.

    Existing shards are skipped. The total size of all shards in ``root`` (old and new) is checked before every
    site; when it has reached ``byte_budget`` the run stops and returns ``stopped_by_budget = True``. A single
    site can overshoot the budget by at most one shard. ``net_byte_budget`` stops the run in the same way when the
    bytes received from the network in this call (``net_counter``) have reached it. Failed sites are logged and retried on the next run.
    """
    root = root or POOL_DIR
    cfg = cfg or CacheConfig(store="pc_pool", crop=DEFAULT_CROP, start=DEFAULT_START, end=DEFAULT_END)
    fetch = fetch or (lambda lon, lat, c: fetch_site(lon, lat, c, workers))
    net_counter = net_counter or (lambda: 0)
    log_csv = log_csv or (root / "fetch_log.csv")
    root.mkdir(parents=True, exist_ok=True)
    out = {"done": 0, "skipped": 0, "failed": 0, "stopped_by_budget": False}
    net_start = net_counter()
    new = not log_csv.exists()
    with open(log_csv, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        if new:
            w.writeheader()
        for r in sites.itertuples():
            p = shard_path(str(r.pool_id), root)
            if p.exists():
                out["skipped"] += 1
                continue
            if dir_bytes(root) >= byte_budget or (
                    net_byte_budget is not None and net_counter() - net_start >= net_byte_budget):
                out["stopped_by_budget"] = True
                break
            kind = str(getattr(r, "kind", ""))
            t0, n0 = time.time(), net_counter()
            row = {"pool_id": r.pool_id, "kind": kind, "lon": r.lon, "lat": r.lat}
            try:
                ds, orb, direc = fetch(r.lon, r.lat, cfg)
                arrays = shard_arrays(ds, cfg)
                size = write_shard(p, arrays, str(r.pool_id), kind, orb, direc)
                m = arrays["mask"]
                row.update(status="ok", bytes=size, s2_clear_months=int(m[:, 0].any(axis=(1, 2)).sum()),
                           s1_months=int(m[:, 1].any(axis=(1, 2)).sum()), s1_relative_orbit=orb,
                           s1_direction=direc, error="")
                out["done"] += 1
            except Exception as e:  # noqa: BLE001 - one failing site must not stop the batch
                traceback.print_exc()
                row.update(status="failed", bytes=0, error=repr(e)[:200])
                out["failed"] += 1
            row.update(seconds=round(time.time() - t0, 1), net_bytes=net_counter() - n0)
            w.writerow(row)
            f.flush()
    out["shard_bytes"] = dir_bytes(root)
    return out


def load_shards(root: Path | None = None) -> dict:
    """Stack all shards (same months required) into the layout of the labelled cache."""
    files = sorted((root or POOL_DIR).glob("*.npz"))
    xs, ms, ids, months = [], [], [], None
    for p in files:
        z = np.load(p)
        if months is None:
            months = z["months"]
        elif not np.array_equal(months, z["months"]):
            raise ValueError(f"{p.name}: month axis differs")
        xs.append(z["x"])
        ms.append(z["mask"])
        ids.append(str(z["site_id"]))
    return {"x": np.stack(xs), "mask": np.stack(ms), "site_id": np.array(ids), "months": months}


def random_points(n: int, seed: int, exclude_lonlat: np.ndarray, min_dist_m: float = 2000.0) -> pd.DataFrame:
    """Random points inside Germany at least ``min_dist_m`` from every excluded point (registry sites).

    Land cover is not checked: these are random land points, not guaranteed rural.
    """
    import geopandas as gpd
    from shapely.geometry import Point

    from bo.imagery import negatives as ng

    states = ng.german_states()
    tree = ng.exclusion_tree(exclude_lonlat)
    land = states.geometry.union_all()
    rng = np.random.default_rng(seed)
    minx, miny, maxx, maxy = land.bounds
    rows = []
    while len(rows) < n:
        x, y = rng.uniform(minx, maxx), rng.uniform(miny, maxy)
        if not land.contains(Point(x, y)):
            continue
        xy = np.array(gpd.GeoSeries([Point(x, y)], crs=4326).to_crs(ng.METRIC).iloc[0].coords[0])
        if ng.far_enough(xy[None], tree, min_dist_m)[0]:
            rows.append({"lon": x, "lat": y, "kind": "random_land"})
    return pd.DataFrame(rows)


def candidate_table(n_registry: int, n_osm: int, n_random: int, seed: int = paths.SEED) -> pd.DataFrame:
    """Pool candidates: registry sites without a chip store, OSM look-alikes, random land points.

    Uses `candidates_v1.parquet` when present, else `registry_sites.parquet`. Registry attributes other than
    id, technology and position are not carried. Only utility-scale registry rows are listed (no private persons).
    """
    rng = np.random.default_rng(seed)
    cand = paths.PROCESSED / "dl" / "candidates_v1.parquet"
    reg = pd.read_parquet(cand if cand.exists() else paths.PROCESSED / "registry" / "registry_sites.parquet")
    have = {p.stem for p in (paths.CHIPS / "ee_r1").glob("*.zarr")}
    id_col = "site_id" if "site_id" in reg else reg.columns[0]
    reg = reg[~reg[id_col].isin(have)].dropna(subset=["lat", "lon"])
    reg = reg.iloc[rng.permutation(len(reg))[:n_registry]]
    r = pd.DataFrame({"pool_id": "reg_" + reg[id_col].astype(str), "lon": reg.lon, "lat": reg.lat,
                      "kind": "registry"})
    osm = pd.read_parquet(paths.PROCESSED / "labels" / "osm_hard_negative_candidates.parquet")
    osm = osm.iloc[rng.permutation(len(osm))[:n_osm]]
    o = pd.DataFrame({"pool_id": "osm_" + osm.osm_id.str.replace("/", "_"), "lon": osm.lon, "lat": osm.lat,
                      "kind": "osm_" + osm.osm_category})
    pts = pd.read_parquet(paths.PROCESSED / "registry" / "registry_sites.parquet", columns=["lon", "lat"])
    rp = random_points(n_random, seed, pts.dropna().to_numpy()) if n_random else pd.DataFrame()
    if len(rp):
        rp.insert(0, "pool_id", [f"rnd_{i:05d}" for i in range(len(rp))])
    return pd.concat([r, o, rp], ignore_index=True)


def site_note(pool_id: str) -> str:
    """Quota log note for one pool site: its id, never its coordinates (review dl-pv-closure M-1)."""
    return f"pool_id={pool_id}"


def logged_fetch(sites: pd.DataFrame, stage_cls, fetch_fn: Callable | None = None) -> Callable:
    """``fetch(lon, lat, cfg)`` that logs one quota row per site, noted by pool id only."""
    ids = {(float(r.lon), float(r.lat)): str(r.pool_id) for r in sites.itertuples()}
    fetch_fn = fetch_fn or fetch_site

    def fetch(lon, lat, cfg):
        with stage_cls("dl_pool_site", SOURCE, note=site_note(ids.get((float(lon), float(lat)), "unknown"))):
            return fetch_fn(lon, lat, cfg)

    return fetch


def main(argv: list[str] | None = None) -> None:
    import argparse

    from bo.imagery.netcount import ensure_proxy
    from bo.imagery.quota import Stage

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n-registry", type=int, default=0)
    ap.add_argument("--n-osm", type=int, default=0)
    ap.add_argument("--n-random", type=int, default=0)
    ap.add_argument("--byte-budget-mb", type=float, required=True, help="hard stop on total shard bytes")
    ap.add_argument("--net-budget-gb", type=float, default=None, help="hard stop on network bytes of this call")
    ap.add_argument("--root", type=Path, default=POOL_DIR)
    args = ap.parse_args(argv)
    sites = candidate_table(args.n_registry, args.n_osm, args.n_random)
    proxy = ensure_proxy()
    with Stage("dl_pool", SOURCE, note=f"{len(sites)} sites 32px {DEFAULT_START}..{DEFAULT_END}"):
        fetch = logged_fetch(sites, Stage)

        net = None if args.net_budget_gb is None else int(args.net_budget_gb * 1e9)
        res = run_pool(sites, int(args.byte_budget_mb * 1e6), root=args.root, fetch=fetch,
                       net_counter=lambda: proxy.bytes_down, net_byte_budget=net)
    print(res)


if __name__ == "__main__":
    main()
