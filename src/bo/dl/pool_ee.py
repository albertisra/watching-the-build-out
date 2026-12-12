"""Earth Engine backend of the unlabelled pretraining pool (docs/dl_plan.md, task D7b).

Same shard format as `bo.dl.pool` (`chip_to_arrays`: x float16 (T, 8, 32, 32), mask uint8 (T, 2, 32, 32), months
2017-01 to 2026-10) but the values come from Earth Engine through the code paths of `bo.imagery.eechips`
(`COPERNICUS/S2_SR_HARMONIZED`, SCL 4/5/6, Sentinel-1 sigma0 GRD on one fixed relative orbit and direction chosen as in
assumption A41). Shards carry `source = earthengine`, so they are consistent with the labelled `ee_r1` cache and do not
mix with Planetary Computer shards. A 32 pixel grid equals the centre crop of the 64 pixel chip (both snap to 10 m).

Pool list: `data/processed/dl/pool_ee_sites.parquet` (coordinates stay under data/processed). Exclusion rule
(`docs/dl_eval_protocol.md` 5.4, item 3): a location is dropped if its chip footprint intersects a fold-0 50 km block
(EPSG:3035 cell, as in `bo.timeline.splits`), lies within 2 km of a fold-0 queue site, or within 2 km of any queue site.

Budget: every request appends an ESTIMATE row (batch mean x 3 interactive safety factor) to `quota_log.csv` before the
next one starts; a site is only started if its full estimated cost fits the task cap (40 EECU-h) and the month cap.
Attribution: Contains modified Copernicus Sentinel data 2015-2026. Values are observed (measurements).
"""

from __future__ import annotations

import csv
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from bo import paths

from .data import DEFAULT_CROP, DEFAULT_END, DEFAULT_START, CacheConfig
from .pool import ATTRIBUTION, composites_to_dataset, shard_arrays, shard_path, write_shard  # noqa: F401

POOL_DIR = paths.PROCESSED / "dl" / "pool_ee"
SITES = paths.PROCESSED / "dl" / "pool_ee_sites.parquet"
SOURCE = "earthengine"
STAGE = "dl_pool_ee_req"
EECU_PER_REQUEST = {"s2": 16.285 * 3, "s1": 3.0 * 3}  # batch mean x3 (results/imagery/ee_cost_estimate.csv), EECU-s
YEARS = list(range(2017, 2027))
TASK_CAP_H = 40.0
MONTH_CAP_H = 120.0
DISK_CAP_BYTES = 400_000_000
NET_CAP_BYTES = 8_000_000_000
EXCLUDE_M = 2000.0
BLOCK_M = 50_000.0
SITE_COST_S = len(YEARS) * (EECU_PER_REQUEST["s2"] + EECU_PER_REQUEST["s1"])
BENCH = paths.PROCESSED / "dl" / "d7b_pool_benchmark.csv"  # per-site rows with ids: private store (review D8 M4)
BENCH_FIELDS = ["pool_id", "stratum", "status", "seconds", "bytes_received", "shard_bytes", "est_eecu_s",
                "s2_clear_months", "s1_months", "s1_relative_orbit", "s1_direction", "error"]


# ----------------------------------------------------------------------------- selection (pure, offline)
def to_3035(lon, lat) -> tuple[np.ndarray, np.ndarray]:
    from pyproj import Transformer

    x, y = Transformer.from_crs(4326, 3035, always_xy=True).transform(np.asarray(lon, float), np.asarray(lat, float))
    return np.asarray(x), np.asarray(y)


def block_ids(x: np.ndarray, y: np.ndarray, size: float = BLOCK_M) -> np.ndarray:
    """Block id strings 'E<ix>N<iy>' as in `bo.timeline.splits` (50 km EPSG:3035 cells)."""
    return np.array([f"E{int(np.floor(a / size))}N{int(np.floor(b / size))}" for a, b in zip(x, y, strict=True)])


def footprint_blocks(lon: float, lat: float, crop: int = DEFAULT_CROP, res: float = 10.0) -> set[str]:
    """Blocks touched by the chip footprint (the four corners and the centre are projected to EPSG:3035)."""
    from bo.imagery.geo import chip_grid, transformer

    g = chip_grid(lon, lat, crop, res)
    l, b, r, t = g.bounds
    xs, ys = transformer(g.epsg, 3035).transform([l, r, l, r, (l + r) / 2], [b, b, t, t, (b + t) / 2])
    return set(block_ids(np.asarray(xs), np.asarray(ys)))


def exclusion_reasons(lon, lat, fold0_blocks: set[str], fold0_xy: np.ndarray, queue_xy: np.ndarray,
                      dist_m: float = EXCLUDE_M) -> pd.DataFrame:
    """Per location: bool columns in_fold0_block, near_fold0_site, near_queue_site (xy in EPSG:3035 metres)."""
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    x, y = to_3035(lon, lat)
    xy = np.column_stack([x, y])
    blk = np.array([bool(footprint_blocks(a, b) & fold0_blocks) for a, b in zip(lon, lat, strict=True)])
    d0 = cKDTree(fold0_xy).query(xy)[0] < dist_m
    dq = cKDTree(queue_xy).query(xy)[0] < dist_m
    return pd.DataFrame({"in_fold0_block": blk, "near_fold0_site": d0, "near_queue_site": dq})


def load_exclusion() -> tuple[set[str], np.ndarray, np.ndarray]:
    blocks = pd.read_parquet(paths.PROCESSED / "splits" / "blocks_v1.parquet")
    q = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1.parquet")
    q = q.merge(blocks[["queue_id", "fold", "block_id"]], on="queue_id", validate="1:1")
    qx, qy = to_3035(q.lon, q.lat)
    f0 = (q.fold == 0).to_numpy()
    fold0_blocks = set(blocks.loc[blocks.fold == 0, "block_id"].astype(str))
    return fold0_blocks, np.column_stack([qx[f0], qy[f0]]), np.column_stack([qx, qy])


def interleave(sites: pd.DataFrame) -> pd.DataFrame:
    """Order sites so that any prefix has the strata in proportion to their total (stops stay balanced)."""
    rank = sites.groupby("stratum").cumcount() + 1
    frac = rank / sites.groupby("stratum")["stratum"].transform("size")
    return sites.assign(_f=frac).sort_values(["_f", "stratum"], kind="stable").drop(columns="_f").reset_index(drop=True)


def select_pool(n_registry: int = 150, n_osm: int = 75, n_random: int = 75, seed: int = paths.SEED,
                heavy_share: float = 0.65) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(pool table with pool_id, lon, lat, stratum, kind; exclusion count table). Registry strata are
    technology x status cells of equal size, ``heavy_share`` of each cell from sites of 5 MW and above."""
    from .pool import random_points

    rng = np.random.default_rng(seed)
    f0_blocks, f0_xy, q_xy = load_exclusion()
    counts = []

    def screen(df: pd.DataFrame, name: str) -> pd.DataFrame:
        r = exclusion_reasons(df.lon, df.lat, f0_blocks, f0_xy, q_xy)
        keep = ~r.any(axis=1).to_numpy()
        counts.append({"stratum": name, "n_available": len(df), "dropped_fold0_block": int(r.in_fold0_block.sum()),
                       "dropped_within_2km_fold0_site": int(r.near_fold0_site.sum()),
                       "dropped_within_2km_queue_site": int(r.near_queue_site.sum()),
                       "dropped_any": int((~keep).sum()), "n_remaining": int(keep.sum())})
        return df[keep]

    cand = pd.read_parquet(paths.PROCESSED / "dl" / "candidates_v1.parquet")
    cand = cand[(~cand.in_queue) & cand.coord_ok & cand.lat.notna() & cand.lon.notna()]
    reg = []
    cells = [(t, s) for t in ("battery", "ground_pv") for s in ("In Betrieb", "In Planung")]
    per_cell = [n_registry // 4 + (1 if i < n_registry % 4 else 0) for i in range(4)]
    for (tech, status), n in zip(cells, per_cell, strict=True):
        c = screen(cand[(cand.technology == tech) & (cand.status == status)], f"registry_{tech}_{status}")
        c = c.iloc[rng.permutation(len(c))]
        n_heavy = round(n * heavy_share)
        heavy, light = c[c.mw >= 5], c[c.mw < 5]
        take = pd.concat([heavy.iloc[:n_heavy], light.iloc[: n - min(n_heavy, len(heavy))]])
        if len(take) < n:  # a short cell is filled from whatever is left, never with excluded rows
            take = pd.concat([take, c.drop(take.index)]).iloc[:n]
        counts[-1]["n_selected"] = len(take)
        reg.append(pd.DataFrame({"pool_id": "reg_" + take.site_id.astype(str), "lon": take.lon, "lat": take.lat,
                                 "stratum": f"registry_{tech}",
                                 "kind": [f"{tech}|{status}|{sc}" for sc in take.size_class.astype(str)]}))
    osm = pd.read_parquet(paths.PROCESSED / "labels" / "osm_hard_negative_candidates.parquet")
    osm = screen(osm, "osm_look_alike")
    osm = osm.iloc[rng.permutation(len(osm))[:n_osm]]
    counts[-1]["n_selected"] = len(osm)
    o = pd.DataFrame({"pool_id": "osm_" + osm.osm_id.str.replace("/", "_"), "lon": osm.lon, "lat": osm.lat,
                      "stratum": "osm_look_alike", "kind": "osm_" + osm.osm_category})
    pts = pd.read_parquet(paths.PROCESSED / "registry" / "registry_sites.parquet", columns=["lon", "lat"]).dropna()
    rp = random_points(n_random * 3, seed, pts.to_numpy())
    rp = screen(rp, "random_land").iloc[:n_random]
    counts[-1]["n_selected"] = len(rp)
    rp = pd.DataFrame({"pool_id": [f"rnd_{i:05d}" for i in range(len(rp))], "lon": rp.lon.to_numpy(),
                       "lat": rp.lat.to_numpy(), "stratum": "random_land", "kind": "random_land"})
    sites = pd.concat([*reg, o, rp], ignore_index=True)
    if sites.pool_id.duplicated().any():
        sites = sites.drop_duplicates("pool_id")
    return interleave(sites), pd.DataFrame(counts)


# ----------------------------------------------------------------------------- fetching
class Budget:
    """Thread-safe EECU and byte budget; a site is reserved in full before it starts."""

    def __init__(self, used_task_s: float, used_month_s: float, task_cap_s: float, month_cap_s: float,
                 net_cap: int = NET_CAP_BYTES):
        self.lock = threading.Lock()
        self.task, self.month = used_task_s, used_month_s
        self.task_cap, self.month_cap, self.net_cap, self.net = task_cap_s, month_cap_s, net_cap, 0

    def reserve(self, cost_s: float) -> bool:
        with self.lock:
            if (self.task + cost_s > self.task_cap or self.month + cost_s > self.month_cap
                    or self.net >= self.net_cap):
                return False
            self.task += cost_s
            self.month += cost_s
            return True

    def add_net(self, n: int) -> None:
        with self.lock:
            self.net += n


def task_and_month_use(log: Path | None = None, stage: str = STAGE) -> tuple[float, float]:
    """(EECU-s logged by this task's stage, EECU-s of all Earth Engine rows this calendar month)."""
    from bo.imagery.quota import QUOTA_LOG

    q = pd.read_csv(log or QUOTA_LOG)
    q = q[q.platform == "earthengine"]
    e = pd.to_numeric(q.eecu_seconds, errors="coerce").fillna(0)
    month = pd.Timestamp.now("UTC").strftime("%Y-%m")
    return float(e[q.stage == stage].sum()), float(e[q.timestamp_utc.str.startswith(month)].sum())


def fetch_site_ee(pool_id: str, lon: float, lat: float, cfg: CacheConfig, budget: Budget | None = None,
                  log_request=None):
    """Earth Engine fetch of one location -> (dataset, orbit, direction, bytes_received)."""
    from bo.imagery import eechips as E
    from bo.imagery.composite import month_index
    from bo.imagery.geo import chip_grid

    grid = chip_grid(lon, lat, cfg.crop, 10.0)
    geom = E.chip_geometry(grid)
    months = month_index(cfg.start, cfg.end)
    idx = {m: i for i, m in enumerate(months)}
    T, H, W = len(months), cfg.crop, cfg.crop
    refl = np.full((T, 6, H, W), np.nan, np.float32)
    vv = np.full((T, H, W), np.nan, np.float32)
    vh = np.full((T, H, W), np.nan, np.float32)
    nbytes = 0

    def get(img, kind, y):
        nonlocal nbytes
        a = E.fetch_array(img, grid)
        nbytes += a.nbytes
        if budget:
            budget.add_net(a.nbytes)
        if log_request:
            log_request(kind, y)
        return a

    for y in YEARS:
        r = E.split_s2(get(E.s2_year_image(geom, y), "s2", y))
        for mo in range(12):
            m = np.datetime64(f"{y}-{mo + 1:02d}", "M")
            if m in idx:
                refl[idx[m]] = r["refl"][mo]
    ch = E.choose_orbit(geom, "2015-01-01", "2027-01-01")  # whole period, ties to the lower orbit (A41)
    orbit = (ch.relative_orbit, ch.direction) if ch else None
    if orbit:
        for y in YEARS:
            r = E.split_s1(get(E.s1_year_image(geom, y, orbit[0], orbit[1]), "s1", y))
            for mo in range(12):
                m = np.datetime64(f"{y}-{mo + 1:02d}", "M")
                if m in idx:
                    vv[idx[m]], vh[idx[m]] = r["db"][mo, 0], r["db"][mo, 1]
    ds = composites_to_dataset(months, refl, vv if orbit else None, vh if orbit else None, cfg.crop)
    return ds, (orbit[0] if orbit else -1), (orbit[1] if orbit else "none"), nbytes


def run_pool_ee(sites: pd.DataFrame, root: Path | None = None, workers: int = 4, limit: int | None = None,
                task_cap_h: float = TASK_CAP_H, month_cap_h: float = MONTH_CAP_H, disk_cap: int = DISK_CAP_BYTES,
                fetch=None, log_request_factory=None, bench: Path | None = None, max_consecutive_fail: int = 4,
                stage: str = STAGE, min_free_bytes: int = 0) -> dict:
    """Fetch sites into shards, resumable (existing shards skipped). Stops cleanly at any budget or on repeated failures."""
    from bo.imagery import eechips as E
    from bo.imagery.quota import append_ee_row

    root, bench = root or POOL_DIR, bench or BENCH
    cfg = CacheConfig(store="ee_pool", start=DEFAULT_START, end=DEFAULT_END, crop=DEFAULT_CROP)
    fetch = fetch or fetch_site_ee
    if log_request_factory is None:
        def log_request_factory(pid):
            return lambda kind, y: append_ee_row(stage, EECU_PER_REQUEST[kind], f"ESTIMATE batch x3, {pid} {kind} {y}")
    used_task, used_month = task_and_month_use(stage=stage) if fetch is fetch_site_ee else (0.0, 0.0)
    budget = Budget(used_task, used_month, task_cap_h * 3600, month_cap_h * 3600)
    root.mkdir(parents=True, exist_ok=True)
    bench.parent.mkdir(parents=True, exist_ok=True)
    todo = [r for r in sites.itertuples() if not shard_path(str(r.pool_id), root).exists()]
    if limit:
        todo = todo[:limit]
    out = {"done": 0, "failed": 0, "skipped": len(sites) - len(todo) if not limit else 0, "stopped": ""}
    stop = threading.Event()
    state = {"fail_run": 0}
    lock = threading.Lock()
    new = not bench.exists()
    f = open(bench, "a", newline="")  # noqa: SIM115
    w = csv.DictWriter(f, fieldnames=BENCH_FIELDS)
    if new:
        w.writeheader()

    def disk() -> int:
        return sum(p.stat().st_size for p in root.glob("*.npz"))

    def one(r):
        if stop.is_set():
            return
        if disk() >= disk_cap:
            out["stopped"] = "disk"
            stop.set()
            return
        if min_free_bytes and shutil.disk_usage(root).free < min_free_bytes:
            out["stopped"] = out["stopped"] or "free_disk"
            stop.set()
            return
        if not budget.reserve(SITE_COST_S):
            out["stopped"] = out["stopped"] or "eecu_or_net_budget"
            stop.set()
            return
        pid = str(r.pool_id)
        t0 = time.time()
        row = {"pool_id": pid, "stratum": getattr(r, "stratum", ""), "est_eecu_s": 0.0}
        n_req = {"s2": 0, "s1": 0}
        base = log_request_factory(pid)

        def log_request(kind, y):
            n_req[kind] += 1
            base(kind, y)

        try:
            ds, orb, direc, nb = fetch(pid, r.lon, r.lat, cfg, budget, log_request)
            arrays = shard_arrays(ds, cfg)
            size = write_shard(shard_path(pid, root), arrays, pid, str(getattr(r, "kind", "")), orb, direc,
                               source=SOURCE)
            m = arrays["mask"]
            row.update(status="ok", bytes_received=nb, shard_bytes=size,
                       s2_clear_months=int(m[:, 0].any(axis=(1, 2)).sum()), s1_months=int(m[:, 1].any(axis=(1, 2)).sum()),
                       s1_relative_orbit=orb, s1_direction=direc, error="")
            with lock:
                state["fail_run"] = 0
                out["done"] += 1
        except Exception as e:  # noqa: BLE001 - one failing site must not stop the batch
            row.update(status="failed", bytes_received=0, shard_bytes=0, error=E.scrub(repr(e))[:200])
            with lock:
                out["failed"] += 1
                state["fail_run"] += 1
                if state["fail_run"] >= max_consecutive_fail:
                    out["stopped"] = "consecutive_failures"
                    stop.set()
        row["est_eecu_s"] = round(n_req["s2"] * EECU_PER_REQUEST["s2"] + n_req["s1"] * EECU_PER_REQUEST["s1"], 1)
        row["seconds"] = round(time.time() - t0, 1)
        with lock:
            w.writerow(row)
            f.flush()

    try:
        with ThreadPoolExecutor(workers) as ex:
            list(ex.map(one, todo))
    finally:
        f.close()
    out["shard_bytes"] = sum(p.stat().st_size for p in root.glob("*.npz"))
    out["bytes_received_budget_used"] = budget.net
    return out


def summarise(sites: pd.DataFrame, root: Path | None = None) -> pd.DataFrame:
    """Sites fetched by stratum with valid-month shares (aggregates only)."""
    root = root or POOL_DIR
    rows = []
    for s, g in sites.groupby("stratum"):
        have = [p for p in (shard_path(str(i), root) for i in g.pool_id) if p.exists()]
        s2, s1, T, n1 = [], [], 0, 0
        for p in have:
            z = np.load(p)
            m = z["mask"]
            T = m.shape[0]
            s2.append(m[:, 0].any(axis=(1, 2)).mean())
            if int(z["s1_relative_orbit"]) >= 0:
                s1.append(m[:, 1].any(axis=(1, 2)).mean())
                n1 += 1
        rows.append({"stratum": s, "n_listed": len(g), "n_fetched": len(have), "months_per_site": T,
                     "valid_month_share_s2_mean": round(float(np.mean(s2)), 4) if s2 else np.nan,
                     "n_with_s1_orbit": n1,
                     "valid_month_share_s1_mean": round(float(np.mean(s1)), 4) if s1 else np.nan,
                     "source": SOURCE, "quantity_type": "observed"})
    return pd.DataFrame(rows)


def main(argv: list[str] | None = None) -> None:
    import argparse

    from bo.imagery import eechips as E

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--select", action="store_true", help="write the pool list and the exclusion counts")
    ap.add_argument("--limit", type=int, default=None, help="fetch at most this many new sites")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--extra-cap-h", type=float, default=None,
                    help="task cap for this run = EECU-h already logged for the stage + this value")
    args = ap.parse_args(argv)
    if args.select:
        sites, counts = select_pool()
        SITES.parent.mkdir(parents=True, exist_ok=True)
        sites.to_parquet(SITES)
        out = paths.RESULTS / "dl" / "d7b_pool_selection.csv"
        counts.to_csv(out, index=False)
        print(len(sites), sites.stratum.value_counts().to_dict())
        return
    sites = pd.read_parquet(SITES)
    if args.summary:
        s = summarise(sites)
        s.to_csv(paths.RESULTS / "dl" / "d7b_pool_summary.csv", index=False)
        print(s)
        return
    E.init()
    kw = {}
    if args.extra_cap_h is not None:
        kw["task_cap_h"] = task_and_month_use()[0] / 3600 + args.extra_cap_h
    print(run_pool_ee(sites, workers=args.workers, limit=args.limit, **kw))


if __name__ == "__main__":
    main()
