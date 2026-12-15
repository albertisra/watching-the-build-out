"""Context-matched farmland negatives for the PV track (docs/analysis_plan.md Section 13, row of 2026-12-15, the
planned item (e) of DV-PV1, with the DV-PV1b additions). Exploratory; not part of the PV fold-0 run.

Purpose: test whether development Task A recall rests on panels or on site context (audit I2). The negatives are
cropland points near existing parks, so a model that separates PV from confusers by land-cover context alone should
lose recall against them.

Draw (`draw`, no imagery, no Earth Engine)
------------------------------------------
200 points, allocated to development folds 1 to 4 in proportion to the development PV positives of the frozen
target table (largest remainder). Per fold, candidate points are drawn uniformly over the 50 km blocks of that fold
in `blocks_v1` (seed `bo.paths.SEED`) and screened in this order (each step counted per fold):

1. inside Germany (Natural Earth state polygons, as `bo.data.queue`);
2. 1 to 5 km from the nearest OSM ground-PV polygon of the frozen PV-track file (`pv_labels.SOLAR_FARMS`, distance to
   the polygon, not its centroid);
3. no mapped PV within 300 m (polygons of the frozen file and of the v2 extract, which adds relations);
4. no registry ground-PV unit within 300 m (any status; position columns only, no registry date is read);
5. at least 5 km from every fold-0 candidate (rows of `pv_labels.HELD_OUT` and its v2 counterpart that lie in a
   fold-0 block or near a fold-0 site) and from every fold-0 queue site;
6. at least 2 km from every queue site, pool site and PV-track site (frozen fold table and both PV fetch lists);
7. the 32 px chip footprint touches no fold-0 block (the pool rule that the PV2 fetch recipe enforces);
8. ESA WorldCover 2021 v200 class 40 (cropland) at the point, read through the free Planetary Computer STAC
   (`bo.data.queue.worldcover_sample`). Candidates are checked in their random order in batches until the fold
   quota is met, so only the checked rows are counted for this step.

Outputs: coordinates only in the private store (`NEGATIVES`, `FETCH_LIST`, the latter in the schema of
`data/processed/dl/pv_fetch_list.parquet` so the PV2 recipe (`bo.dl.pv_ee.ordered_sites`, `pool_ee.run_pool_ee`) can
fetch it after the 2027-01-01 Earth Engine reset into `SHARD_DIR`); counts only in `COUNTS`.

Scoring (`score`, Section 13 amendment of 2026-12-15 "how the points are scored")
------------------------------------------------------------------------------
The development parts (`data/processed/dl/pv_parts/<arm>_r<seed>_split<k>.csv`) store out-of-fold scores, not fitted
models (`bo.dl.pv.fit_transformer` deletes the model, `run_gb` and `pv_dev.baseline_oof` keep predictions only), so
each split model is re-fitted with its recorded configuration:

(a) GBt (runs 20 to 24), lr5 and vv_median (run 0) are re-fitted deterministically from the recorded grid entry
    (part JSON), seed and training rows (`bo.dl.pv.splits_rows`). A re-fit counts as the frozen model only if it
    reproduces every stored score of its split to 1e-9 (`refit_check_gb`, `refit_check_baselines`); an arm with any
    split that fails is reported as not scored. `refit-check` runs this on the development data alone and writes
    `REFIT_CHECK` (per arm, seed and split: scores compared, max abs difference, reproduced).
(b) SC (runs 20 to 24) and PT (runs 20 to 22, from the saved development encoders `pv.load_pt`) are re-fitted per
    split and seed with the frozen configuration (`refit_tf`, which calls `pv.fit_transformer` unchanged). Local GPU
    training is not bit-reproducible, so these are new models: the reading uses their own out-of-fold scores of the
    development positives and of the farmland points, and `tf_correlation` reports Pearson and Spearman
    correlation with the stored parts as a check (`TF_CHECK`). `refit-tf --quick` (one seed, one split, one epoch,
    development data only, private output) is a smoke test, not a result. Wall time of the full refit, from the
    PV run logs (`runtime_s` in the part JSONs): 20 SC parts 2.27 h and 12 PT parts 1.12 h on the local MPS
    device, so about 3.4 h plus loading and the extra scoring of about 50 farmland points per split.

`score` (only once shards exist in `SHARD_DIR`) loads the development arrays and the farmland shards, runs (a) and
(b) with the farmland points appended as unlabelled rows of their fold (never trained on: `splits_rows` takes
labelled rows only), and writes `recall_table` (recall at FPR 0.05 with the farmland points as the only negatives
and the development Task A positives, run mean over seeds, 50 km block bootstrap) to `RECALL`. Exploratory, not
in the Holm family. Farmland scores (ids, private) go to `SCORES`.

CLI:
    uv run python -m bo.dl.pv_farmland draw
    uv run python -m bo.dl.pv_farmland refit-check       # (a) on development data, no shards needed
    uv run python -m bo.dl.pv_farmland refit-tf --quick  # (b) smoke test only
    uv run python -m bo.dl.pv_farmland score             # (a) + (b) + recall_table, once shards exist
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from bo import paths

DL = paths.PROCESSED / "dl"
NEGATIVES = DL / "pv_farmland_negatives.parquet"  # coordinates: private store
FETCH_LIST = DL / "pv_farmland_fetch_list.parquet"  # coordinates, pv_fetch_list schema: private store
SHARD_DIR = DL / "pv_ee_farmland"  # January fetch target of bo.dl.pv_fold0_fetch (apart from the frozen pv_ee/)
COUNTS = paths.RESULTS / "dl" / "pv_farmland_draw_counts.csv"
RECALL = paths.RESULTS / "dl" / "pv_farmland_recall.csv"
REFIT_CHECK = paths.RESULTS / "dl" / "pv_farmland_refit_check.csv"
TF_CHECK = paths.RESULTS / "dl" / "pv_farmland_tf_refit_check.csv"
SCORES = DL / "pv_farmland_scores.parquet"  # per-site scores with ids: private store
TF_QUICK = DL / "pv_farmland_tf_quick.parquet"  # smoke-test output: private store
REPRO_TOL = 1e-9
GB_ARM = "gbt"

N_TOTAL = 200
DEV_FOLDS = (1, 2, 3, 4)
RING_MIN_M, RING_MAX_M = 1000.0, 5000.0
MAPPED_PV_M = 300.0
FOLD0_M = 5000.0
SITE_M = 2000.0
CROPLAND = 40  # ESA WorldCover v200 class code
BLOCK_M = 50_000.0
CHIP_PX, CHIP_RES_M = 32, 10.0
N_GEN_PER_FOLD = 4000
CROPLAND_BATCH_FACTOR = 4
LABEL_CLASS = "N_farmland"
EECU_H_PER_SITE = 0.1607  # docs/analysis_plan.md Section 13, row of 2026-12-15 (200 x 0.1607 <= 32 EECU-h)
SCORE_ARMS = ("sc", "pt", "gbt", "lr5", "vv_median")
FETCH_COLUMNS = ["site_id", "label_class", "lon", "lat", "bundesland", "cap_class", "area_ha", "osm_category",
                 "block_id", "fold"]
COUNT_COLUMNS = ["fold", "step_order", "step", "n", "note"]
STEPS = ("generated", "in_germany", "ring_1_to_5km_osm_pv", "no_mapped_pv_300m", "no_registry_pv_300m",
         "far_from_fold0_5km", "far_from_sites_2km", "footprint_no_fold0_block", "cropland_checked",
         "cropland", "drawn")


# ------------------------------------------------------------------------------------------- pure helpers
def fold_allocation(pos_per_fold: dict[int, int], n: int = N_TOTAL) -> dict[int, int]:
    """Largest-remainder allocation of `n` proportional to the positives per fold (ties to the lower fold)."""
    folds = sorted(pos_per_fold)
    if any(f not in DEV_FOLDS for f in folds):
        raise ValueError(f"allocation over non-development folds: {folds}")
    tot = sum(pos_per_fold.values())
    raw = {f: n * pos_per_fold[f] / tot for f in folds}
    out = {f: int(np.floor(raw[f])) for f in folds}
    for f in sorted(folds, key=lambda f: (-(raw[f] - out[f]), f))[: n - sum(out.values())]:
        out[f] += 1
    return out


def block_bounds(block_id: str, size: float = BLOCK_M) -> tuple[float, float, float, float]:
    """EPSG:3035 bounds of a block id 'E<ix>N<iy>' (`bo.dl.pool_ee.block_ids`)."""
    e, n = block_id[1:].split("N")
    ix, iy = int(e), int(n)
    return ix * size, iy * size, (ix + 1) * size, (iy + 1) * size


def sample_in_blocks(blocks: list[str], n: int, rng: np.random.Generator) -> np.ndarray:
    """`n` points uniform over the union of equal-area blocks (EPSG:3035 metres)."""
    blocks = sorted(blocks)
    pick = rng.integers(len(blocks), size=n)
    u = rng.uniform(size=(n, 2))
    b = np.array([block_bounds(blocks[i]) for i in pick])
    return np.column_stack([b[:, 0] + u[:, 0] * (b[:, 2] - b[:, 0]), b[:, 1] + u[:, 1] * (b[:, 3] - b[:, 1])])


def dist_to_geoms(xy: np.ndarray, geoms, max_m: float) -> np.ndarray:
    """Distance (m) from each point to the nearest geometry; inf beyond `max_m`. Inside a polygon counts as 0."""
    import shapely

    out = np.full(len(xy), np.inf)
    if len(xy) == 0 or len(geoms) == 0:
        return out
    tree = shapely.STRtree(np.asarray(geoms))
    pts = shapely.points(xy)
    (ip, _), d = tree.query_nearest(pts, max_distance=max_m, return_distance=True, all_matches=False)
    out[ip] = d
    return out


def far_from(xy: np.ndarray, others: np.ndarray, min_m: float) -> np.ndarray:
    others = np.asarray(others, float).reshape(-1, 2)
    if len(others) == 0:
        return np.ones(len(xy), bool)
    return cKDTree(others).query(xy)[0] >= min_m


def footprint_blocks_3035(x: float, y: float, px: int = CHIP_PX, res: float = CHIP_RES_M) -> set[str]:
    """Blocks touched by a square chip footprint centred on an EPSG:3035 point (corners and centre)."""
    h = px * res / 2
    xs, ys = np.array([x - h, x + h, x - h, x + h, x]), np.array([y - h, y - h, y + h, y + h, y])
    return {f"E{int(np.floor(a / BLOCK_M))}N{int(np.floor(b / BLOCK_M))}" for a, b in zip(xs, ys, strict=True)}


@dataclass
class Context:
    """Everything the screen needs, in EPSG:3035 metres. Built from project files by `load_context` or by hand
    (tests)."""

    block_fold: dict[str, int]  # blocks_v1 block id -> fold
    land: object  # shapely geometry of Germany
    osm_ring: list  # polygons of the frozen PV-track OSM file
    mapped_pv: list  # every mapped PV polygon (frozen file plus v2)
    registry_pv_xy: np.ndarray
    fold0_xy: np.ndarray  # fold-0 candidates and fold-0 queue sites
    site_xy: np.ndarray  # queue, pool and PV-track sites
    footprint: Callable[[float, float], set[str]] = footprint_blocks_3035  # (x, y) in EPSG:3035 -> block ids

    @property
    def fold0_blocks(self) -> set[str]:
        return {b for b, f in self.block_fold.items() if f == 0}


def screen(xy: np.ndarray, ctx: Context) -> pd.DataFrame:
    """Per candidate: the geometric screens 1 to 7 as cumulative boolean columns (named as in STEPS) and the
    distance to the nearest ring polygon. Later screens are evaluated only where every earlier one holds."""
    import shapely

    n = len(xy)
    out = pd.DataFrame({"generated": np.ones(n, bool)})
    keep = shapely.contains_xy(ctx.land, xy[:, 0], xy[:, 1])
    out["in_germany"] = keep
    d = np.full(n, np.inf)
    d[keep] = dist_to_geoms(xy[keep], ctx.osm_ring, RING_MAX_M)
    keep = keep & (d >= RING_MIN_M) & (d <= RING_MAX_M)
    out["ring_1_to_5km_osm_pv"] = keep
    out["dist_osm_pv_m"] = d
    idx = np.flatnonzero(keep)
    keep[idx] = dist_to_geoms(xy[idx], ctx.mapped_pv, MAPPED_PV_M) > MAPPED_PV_M
    out["no_mapped_pv_300m"] = keep.copy()
    idx = np.flatnonzero(keep)
    keep[idx] = far_from(xy[idx], ctx.registry_pv_xy, MAPPED_PV_M)
    out["no_registry_pv_300m"] = keep.copy()
    idx = np.flatnonzero(keep)
    keep[idx] = far_from(xy[idx], ctx.fold0_xy, FOLD0_M)
    out["far_from_fold0_5km"] = keep.copy()
    idx = np.flatnonzero(keep)
    keep[idx] = far_from(xy[idx], ctx.site_xy, SITE_M)
    out["far_from_sites_2km"] = keep.copy()
    f0 = ctx.fold0_blocks
    idx = np.flatnonzero(keep)
    keep[idx] = [not (ctx.footprint(float(xy[i, 0]), float(xy[i, 1])) & f0) for i in idx]
    out["footprint_no_fold0_block"] = keep.copy()
    return out


def draw_points(ctx: Context, alloc: dict[int, int], landcover: Callable[[np.ndarray], np.ndarray],
                seed: int = paths.SEED, n_gen: int = N_GEN_PER_FOLD) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(drawn points with x, y, fold, block_id, dist_osm_pv_m, worldcover, draw_rank; counts per fold and step).

    `landcover(xy)` returns WorldCover codes for EPSG:3035 points. Folds are drawn in ascending order from one
    generator, so the result depends only on the inputs and `seed`."""
    from bo.dl.pool_ee import block_ids

    rng = np.random.default_rng(seed)
    picked, counts = [], []
    for f in sorted(alloc):
        if f not in DEV_FOLDS:
            raise ValueError(f"fold {f} is not a development fold")
        blocks = sorted(b for b, k in ctx.block_fold.items() if k == f)
        xy = sample_in_blocks(blocks, n_gen, rng)
        bid = block_ids(xy[:, 0], xy[:, 1])
        if not all(ctx.block_fold.get(b) == f for b in bid):
            raise AssertionError("a generated point lies outside the blocks of its fold")
        s = screen(xy, ctx)
        surv = np.flatnonzero(s["footprint_no_fold0_block"].to_numpy())
        want, checked, crop = alloc[f], 0, []
        step = max(CROPLAND_BATCH_FACTOR * want, 1)
        while len(crop) < want and checked < len(surv):
            batch = surv[checked:checked + step]
            codes = np.asarray(landcover(xy[batch]), int)
            crop += [(int(i), int(c)) for i, c in zip(batch, codes, strict=True) if c == CROPLAND]
            checked += len(batch)
        n_crop = len(crop)
        crop = crop[:want]
        for o, name in enumerate(STEPS[:8]):
            counts.append({"fold": f, "step_order": o, "step": name, "n": int(s[name].sum()), "note": ""})
        counts += [{"fold": f, "step_order": 8, "step": "cropland_checked", "n": checked,
                    "note": "screened candidates sent to WorldCover, in random order, batch until quota met"},
                   {"fold": f, "step_order": 9, "step": "cropland", "n": n_crop,
                    "note": "WorldCover 2021 v200 class 40 among the checked"},
                   {"fold": f, "step_order": 10, "step": "drawn", "n": len(crop), "note": f"quota {want}"}]
        if len(crop) < want:
            raise RuntimeError(f"fold {f}: only {len(crop)} cropland points for a quota of {want}; raise n_gen")
        ii = np.array([i for i, _ in crop], int)
        picked.append(pd.DataFrame({"fold": f, "x": xy[ii, 0], "y": xy[ii, 1], "block_id": bid[ii],
                                    "dist_osm_pv_m": s["dist_osm_pv_m"].to_numpy()[ii],
                                    "worldcover": [c for _, c in crop], "draw_rank": np.arange(len(ii))}))
    pts = pd.concat(picked, ignore_index=True)
    pts["site_id"] = [f"farmland_f{f}_{r:03d}" for f, r in zip(pts.fold, pts.draw_rank, strict=True)]
    assert_dev_points(pts, ctx)
    return pts, pd.DataFrame(counts, columns=COUNT_COLUMNS)


def assert_dev_points(pts: pd.DataFrame, ctx: Context) -> None:
    """Every point in a development block of its fold, footprint clear of fold-0 blocks, every exclusion holds."""
    xy = pts[["x", "y"]].to_numpy(float)
    if not pts.fold.isin(DEV_FOLDS).all():
        raise AssertionError("a farmland point carries a non-development fold")
    if not all(ctx.block_fold.get(b) == f for b, f in zip(pts.block_id, pts.fold, strict=True)):
        raise AssertionError("a farmland point lies outside the blocks of its fold")
    if any(ctx.footprint(float(a), float(b)) & ctx.fold0_blocks for a, b in xy):
        raise AssertionError("a farmland chip footprint touches a fold-0 block")
    if not (far_from(xy, ctx.fold0_xy, FOLD0_M).all() and far_from(xy, ctx.site_xy, SITE_M).all()
            and far_from(xy, ctx.registry_pv_xy, MAPPED_PV_M).all()):
        raise AssertionError("a farmland point violates a distance exclusion")


def fetch_list(pts: pd.DataFrame) -> pd.DataFrame:
    """The drawn points in the schema and dtypes of `data/processed/dl/pv_fetch_list.parquet`."""
    out = pd.DataFrame({"site_id": pts.site_id.astype(str), "label_class": LABEL_CLASS,
                        "lon": pts.lon.astype(float), "lat": pts.lat.astype(float),
                        "bundesland": pts.bundesland.astype(str), "cap_class": None, "area_ha": np.nan,
                        "osm_category": None, "block_id": pts.block_id.astype(str),
                        "fold": pts.fold.astype(float)})
    out = out[FETCH_COLUMNS].copy()
    for c in ("cap_class", "osm_category"):
        out[c] = out[c].astype("str")  # missing, in the str dtype of the reference list
    return out


def allocation_rows(pos: dict[int, int], alloc: dict[int, int]) -> list[dict]:
    rows = []
    for f in sorted(alloc):
        rows += [{"fold": f, "step_order": -2, "step": "dev_pv_positives", "n": int(pos[f]),
                  "note": "frozen target table, target 1 (observed labels; allocation basis)"},
                 {"fold": f, "step_order": -1, "step": "quota", "n": int(alloc[f]), "note": "largest remainder"}]
    return rows


def total_rows(counts: pd.DataFrame) -> pd.DataFrame:
    t = counts.groupby(["step_order", "step"], as_index=False)["n"].sum().assign(fold="all", note="sum of folds")
    n = int(t.loc[t.step == "drawn", "n"].sum())
    t = pd.concat([t, pd.DataFrame([{"fold": "all", "step_order": 11, "step": "est_eecu_h_x1000",
                                     "n": round(n * EECU_H_PER_SITE * 1000),
                                     "note": "planned January fetch, EECU-h x 1000 (n x 0.1607, plan row 2026-12-15)"}])])
    return t[COUNT_COLUMNS]


# ------------------------------------------------------------------------------------------- project inputs
def _xy(lon, lat) -> np.ndarray:
    from bo.data.pv_labels import xy_3035

    return xy_3035(np.asarray(lon, float), np.asarray(lat, float))


def dev_positives_per_fold() -> dict[int, int]:
    """Development PV positives per fold from the frozen target table (folds 1 to 4 only; no registry date)."""
    from bo.dl import pv

    t = pd.read_parquet(pv.TARGETS_FILE, columns=["pv_id", "fold", "target"])
    pv.assert_dev_only(t)
    t = t[t.target.eq(1)]
    return {int(f): int((t.fold == f).sum()) for f in DEV_FOLDS}


def load_context() -> Context:
    import geopandas as gpd

    from bo.data import pv_labels
    from bo.data.queue import german_states
    from bo.dl import pv
    from bo.dl.pool_ee import footprint_blocks, load_exclusion

    blocks = pd.read_parquet(paths.PROCESSED / "splits" / "blocks_v1.parquet", columns=["block_id", "fold"])
    block_fold = {str(b): int(f) for b, f in blocks.drop_duplicates("block_id").itertuples(index=False)}
    land = german_states().to_crs(pv_labels.METRIC).geometry.union_all()
    ring = list(gpd.read_parquet(pv_labels.SOLAR_FARMS).to_crs(pv_labels.METRIC).geometry)
    mapped = ring + list(gpd.read_parquet(pv_labels.SOLAR_FARMS_V2).to_crs(pv_labels.METRIC).geometry)
    pv_labels.assert_no_registry_dates(["technology", "lat", "lon"])
    reg = pd.read_parquet(paths.PROCESSED / "registry" / "registry_sites.parquet", columns=["technology", "lat", "lon"])
    reg = reg[(reg.technology == "ground_pv") & reg.lat.notna() & reg.lon.notna()]
    f0 = []
    for p in (pv_labels.HELD_OUT, pv_labels.HELD_OUT_V2):  # coordinates and exclusion flags only
        h = pd.read_parquet(p, columns=["lon", "lat", "in_fold0_block", "near_fold0_site"])
        h = h[h.in_fold0_block.astype(bool) | h.near_fold0_site.astype(bool)]
        f0.append(_xy(h.lon, h.lat))
    _, f0_queue_xy, queue_xy = load_exclusion()
    pool = pd.read_parquet(paths.PROCESSED / "dl" / "pool_ee_sites.parquet", columns=["lon", "lat"])
    track = pd.read_parquet(pv.FOLDS_FILE, columns=["x", "y"]).to_numpy(float)
    fl = pd.concat([pd.read_parquet(p, columns=["lon", "lat"])
                    for p in (pv_labels.FETCH_LIST, pv_labels.FETCH_LARGE)], ignore_index=True)
    sites = np.vstack([queue_xy, _xy(pool.lon, pool.lat), track, _xy(fl.lon, fl.lat)])

    from pyproj import Transformer

    inv = Transformer.from_crs(pv_labels.METRIC, 4326, always_xy=True)

    def footprint(x: float, y: float) -> set[str]:  # the pool rule's own footprint on the local UTM chip grid
        lon, lat = inv.transform(x, y)
        return footprint_blocks(lon, lat)

    return Context(block_fold=block_fold, land=land, osm_ring=ring, mapped_pv=mapped,
                   registry_pv_xy=_xy(reg.lon, reg.lat), fold0_xy=np.vstack(f0 + [f0_queue_xy]), site_xy=sites,
                   footprint=footprint)


def worldcover_xy(xy: np.ndarray) -> np.ndarray:
    from pyproj import Transformer

    from bo.data.queue import worldcover_sample

    lon, lat = Transformer.from_crs(3035, 4326, always_xy=True).transform(xy[:, 0], xy[:, 1])
    return worldcover_sample(np.asarray(lat), np.asarray(lon))


def assert_no_coordinates(df: pd.DataFrame) -> None:
    bad = [c for c in df.columns if str(c).lower() in {"lon", "lat", "x", "y", "geometry", "longitude", "latitude"}]
    if bad:
        raise AssertionError(f"coordinate columns in a results table: {bad}")


def run_draw(seed: int = paths.SEED) -> pd.DataFrame:
    from pyproj import Transformer

    from bo.data.pv_labels import states_for
    from bo.dl.d6b import pool_guard

    pos = dev_positives_per_fold()
    alloc = fold_allocation(pos)
    ctx = load_context()
    pts, counts = draw_points(ctx, alloc, worldcover_xy, seed=seed)
    lon, lat = Transformer.from_crs(3035, 4326, always_xy=True).transform(pts.x.to_numpy(), pts.y.to_numpy())
    pts["lon"], pts["lat"] = np.asarray(lon), np.asarray(lat)
    pts["bundesland"] = states_for(pts.lon, pts.lat).to_numpy()
    fl = fetch_list(pts)
    pool_guard(fl.assign(pool_id=fl.site_id))  # the PV2 recipe's own guard must pass
    NEGATIVES.parent.mkdir(parents=True, exist_ok=True)
    pts.to_parquet(NEGATIVES, index=False)
    fl.to_parquet(FETCH_LIST, index=False)
    out = pd.concat([pd.DataFrame(allocation_rows(pos, alloc)), counts, total_rows(counts)], ignore_index=True)
    out = out[COUNT_COLUMNS]
    assert_no_coordinates(out)
    COUNTS.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(COUNTS, index=False)
    return out


# ------------------------------------------------------------------------------------------- scoring
def recall_table(y: np.ndarray, runs_by_arm: dict[str, list[np.ndarray]], blocks: np.ndarray,
                 n_boot: int = 2000, seed: int = paths.SEED) -> pd.DataFrame:
    """Recall at FPR 0.05 per arm with the farmland points as the only negatives (y 0) and the development Task A
    positives (y 1), run mean over seeds, percentile interval from a 50 km block bootstrap (`bo.dl.pv` functions).
    Exploratory; not in the Holm family."""
    from bo.dl import pv

    def stat(yy, ss):
        return pv.recall_at_fpr(yy, ss)[0]

    y = np.asarray(y).astype(int)
    rows = []
    for arm, runs in runs_by_arm.items():
        runs = [np.asarray(r, float) for r in runs]
        if any(np.isnan(r).any() for r in runs):
            raise ValueError(f"{arm}: a site without a score")
        iv = pv.paired_interval(stat, y, runs, [], blocks, n_boot, seed)
        rows.append({"arm": arm, "statistic": "recall_at_fpr05_vs_farmland", "value": pv.run_mean(stat, y, runs),
                     "lo95": iv["lo"], "hi95": iv["hi"], "n_boot": n_boot, "n_dropped": iv["n_dropped"],
                     "n_pos": int(y.sum()), "n_neg": int((y == 0).sum()),
                     "n_blocks": int(np.unique(np.asarray(blocks).astype(str)).size), "n_runs": len(runs),
                     "label": "detected; exploratory (Section 13 row 2026-12-15), not in the Holm family"})
    out = pd.DataFrame(rows)
    assert_no_coordinates(out)
    return out




# ------------------------------------------------------------------------------------------- (a) deterministic re-fit
def compare_scores(ids, p, is_extra, stored: pd.DataFrame) -> dict:
    """Re-fit scores of the development rows (farmland rows dropped) against the stored scores of one part."""
    keep = ~np.asarray(is_extra, bool)
    got = pd.Series(np.asarray(p, float)[keep], index=pd.Index(np.asarray(ids)[keep]).astype(str))
    st = stored.assign(pv_id=stored.pv_id.astype(str)).set_index("pv_id")["p_pv"].astype(float)
    common = got.index.intersection(st.index)
    d = np.abs(got.loc[common].to_numpy() - st.loc[common].to_numpy())
    mx = float(np.max(d)) if len(d) else float("nan")
    ok = (len(common) == len(st) == len(got) and len(d) > 0 and bool(np.isfinite(d).all()) and mx <= REPRO_TOL)
    return {"n_stored": len(st), "n_refit": len(got), "n_compared": len(common), "max_abs_diff": mx,
            "reproduced": "yes" if ok else "no"}


def _rows(ids, folds, is_extra, sc, arm, r, p) -> pd.DataFrame:
    return pd.DataFrame({"pv_id": np.asarray(ids)[sc].astype(str), "fold": np.asarray(folds)[sc].astype(int),
                         "is_farmland": np.asarray(is_extra, bool)[sc], "arm": arm, "seed_r": int(r),
                         "p_pv": np.asarray(p, float)})


def refit_check_gb(feats: pd.DataFrame, y, folds, ids, is_extra, parts_dir=None, arm: str = GB_ARM,
                   seeds=None, splits=DEV_FOLDS) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(a) for GBt: per seed and split, fit `make_gbp(grid()[chosen_grid_index], SEED + r)` on the labelled rows of
    the other folds and score every row of fold k (farmland rows included, never trained on). Returns the check
    table and the scores."""
    import json

    from bo.dl import pv
    from bo.dl.d8r import grid, make_gbp

    parts_dir = pv.PARTS if parts_dir is None else parts_dir
    seeds = pv.SEEDS_R if seeds is None else seeds
    pv.assert_splits_dev(splits)
    pv.assert_model_inputs(feats.columns)
    y, folds = np.asarray(y), np.asarray(folds)
    checks, scores = [], []
    for r in seeds:
        for k in splits:
            name = pv.part_name(arm, r, k)
            info = json.loads((parts_dir / f"{name}.json").read_text())
            gi = int(info["chosen_grid_index"])
            if info.get("chosen_params", grid()[gi]) != grid()[gi]:
                raise ValueError(f"{name}: recorded parameters differ from grid entry {gi}")
            tr, sc = pv.splits_rows(y, folds, k)
            clf = make_gbp(grid()[gi], paths.SEED + r).fit(feats.iloc[tr], y[tr])
            p = pv.pv_col(clf, feats.iloc[sc])
            stored = pd.read_csv(parts_dir / f"{name}.csv", dtype={"pv_id": str})
            checks.append({"arm": arm, "seed_r": r, "split": k, "grid_index": gi,
                           **compare_scores(np.asarray(ids)[sc], p, np.asarray(is_extra)[sc], stored)})
            scores.append(_rows(ids, folds, is_extra, sc, arm, r, p))
    return pd.DataFrame(checks), pd.concat(scores, ignore_index=True)


def refit_check_baselines(bfeats: pd.DataFrame, y, folds, ids, is_extra, stored: pd.DataFrame,
                          splits=DEV_FOLDS) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(a) for lr5 and vv_median: `pv_dev.baseline_model` per split on the recorded feature columns (run 0)."""
    from bo.dl import pv, pv_dev

    pv.assert_splits_dev(splits)
    y, folds = np.asarray(y), np.asarray(folds)
    checks, scores = [], []
    for arm, cols in pv_dev.BASELINE_FEATURES.items():
        pv_dev.assert_baseline_inputs(cols)
        st_arm = stored[stored.arm == arm]
        for k in splits:
            tr, sc = pv.splits_rows(y, folds, k)
            m = pv_dev.baseline_model().fit(bfeats.iloc[tr][list(cols)], y[tr])
            p = m.predict_proba(bfeats.iloc[sc][list(cols)])[:, 1]
            checks.append({"arm": arm, "seed_r": pv_dev.BASELINE_SEED_R, "split": k, "grid_index": -1,
                           **compare_scores(np.asarray(ids)[sc], p, np.asarray(is_extra)[sc],
                                            st_arm[st_arm.fold == k])})
            scores.append(_rows(ids, folds, is_extra, sc, arm, pv_dev.BASELINE_SEED_R, p))
    return pd.DataFrame(checks), pd.concat(scores, ignore_index=True)


def reproduced_arms(check: pd.DataFrame) -> set[str]:
    """Arms whose every split and seed reproduced the stored scores."""
    return {a for a, g in check.groupby("arm") if (g.reproduced == "yes").all()}


def run_refit_check() -> pd.DataFrame:
    """(a) on the development data alone (no farmland rows): writes REFIT_CHECK."""
    from bo.dl import pv, pv_dev
    from bo.dl.train import gb_features

    x, mask, table, months, y, folds = pv._setup()  # check_freeze, fold 0 never loaded
    ids, extra = table.pv_id.astype(str).to_numpy(), np.zeros(len(table), bool)
    gfe = gb_features(x, mask, months)
    bfe = pv_dev.baseline_feature_table(x, mask)
    del x, mask
    c1, _ = refit_check_gb(gfe, y, folds, ids, extra)
    c2, _ = refit_check_baselines(bfe, y, folds, ids, extra, pd.read_parquet(pv_dev.BASELINE_FILE))
    out = pd.concat([c1, c2], ignore_index=True)
    out["tolerance"] = REPRO_TOL
    assert_no_coordinates(out)
    REFIT_CHECK.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(REFIT_CHECK, index=False)
    return out


# ------------------------------------------------------------------------------------------- (b) SC and PT re-fit
def refit_tf(x, mask, y, folds, ids, is_extra, arm: str, months, device, seeds=None, splits=DEV_FOLDS,
             quick: bool = False, pt_loader=None) -> pd.DataFrame:
    """(b) re-fit SC or PT per seed and split with the frozen configuration (`pv.fit_transformer` unchanged; PT from
    the saved development encoder of split k, clip `pv.CLIP_PT`). Scores every row of fold k, farmland rows
    included (unlabelled, never trained on). `quick`: one epoch, for smoke tests only."""
    from dataclasses import replace

    from bo.dl import pv
    from bo.dl.train import TrainConfig

    if arm not in pv.TF_ARMS:
        raise ValueError(f"unknown transformer arm {arm}")
    seeds = (pv.SEEDS_R if arm == "sc" else pv.SEEDS_PT) if seeds is None else seeds
    pv.assert_splits_dev(splits)
    y, folds = np.asarray(y), np.asarray(folds)
    mcfg = pv.model_config(months)
    out = []
    for r in seeds:
        for k in splits:
            tr, sc = pv.splits_rows(y, folds, k)
            init_state, stats, clip = None, None, None
            if arm == "pt":
                init_state, stats = (pt_loader or pv.load_pt)(k)
                clip = pv.CLIP_PT
            tcfg = TrainConfig(seed=paths.SEED + r)
            if quick:
                tcfg = replace(tcfg, max_epochs=1, min_epochs=1, patience=1)
            p, _, _ = pv.fit_transformer(x, mask, y, folds, k, tr, sc, mcfg, tcfg, device, init_state, stats, clip)
            out.append(_rows(ids, folds, is_extra, sc, arm, r, p))
    return pd.concat(out, ignore_index=True)


def tf_correlation(scores: pd.DataFrame, parts_dir=None) -> pd.DataFrame:
    """Check of (b): per arm, seed and split, Pearson and Spearman correlation of the re-fit development scores with
    the stored part, and the largest absolute difference."""
    from scipy.stats import pearsonr, spearmanr

    from bo.dl import pv

    parts_dir = pv.PARTS if parts_dir is None else parts_dir
    rows = []
    dev = scores[~scores.is_farmland]
    for (arm, r, k), g in dev.groupby(["arm", "seed_r", "fold"]):
        p = parts_dir / f"{pv.part_name(arm, int(r), int(k))}.csv"
        st = pd.read_csv(p, dtype={"pv_id": str})[["pv_id", "p_pv"]] if p.exists() else pd.DataFrame(
            {"pv_id": pd.Series(dtype=str), "p_pv": pd.Series(dtype=float)})
        m = g.merge(st, on="pv_id", suffixes=("", "_stored"))
        ok = len(m) >= 3 and m.p_pv.nunique() > 1 and m.p_pv_stored.nunique() > 1
        rows.append({"arm": arm, "seed_r": int(r), "split": int(k), "n_refit": len(g), "n_stored": len(st),
                     "n_compared": len(m),
                     "pearson": float(pearsonr(m.p_pv, m.p_pv_stored)[0]) if ok else float("nan"),
                     "spearman": float(spearmanr(m.p_pv, m.p_pv_stored)[0]) if ok else float("nan"),
                     "max_abs_diff": float((m.p_pv - m.p_pv_stored).abs().max()) if len(m) else float("nan")})
    out = pd.DataFrame(rows)
    assert_no_coordinates(out)
    return out


def run_refit_tf_quick() -> pd.DataFrame:
    """Smoke test of (b) on the development data: first seed of each arm, split 1, one epoch. Private output only;
    not a result."""
    from bo.dl import pv
    from bo.dl.train import pick_device

    x, mask, table, months, y, folds = pv._setup()
    ids, extra = table.pv_id.astype(str).to_numpy(), np.zeros(len(table), bool)
    dev = pick_device()
    s = pd.concat([refit_tf(x, mask, y, folds, ids, extra, arm, months, dev, seeds=(seeds[0],), splits=(1,),
                            quick=True) for arm, seeds in (("sc", pv.SEEDS_R), ("pt", pv.SEEDS_PT))],
                  ignore_index=True)
    s.to_parquet(TF_QUICK, index=False)
    c = tf_correlation(s)
    print(c.to_string(index=False), flush=True)
    return c


# ------------------------------------------------------------------------------------------- score
def shards_present(root) -> int:
    return len(list(root.glob("*.npz"))) if root.exists() else 0


def load_farmland(months_ref, root=None, list_path=None) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Farmland fetch-list rows that have a shard, with x and mask in the cache layout (`pv.check_shard`)."""
    from bo.dl import pv
    from bo.dl.pool import shard_path
    from bo.dl.pv_ee import pool_id

    root = SHARD_DIR if root is None else root
    fl = pd.read_parquet(FETCH_LIST if list_path is None else list_path)
    fl["pool_id"] = fl.site_id.map(pool_id)
    fl = fl[[shard_path(str(p), root).exists() for p in fl.pool_id]].reset_index(drop=True)
    pv.assert_dev_only(fl[["fold"]])
    xs, ms = [], []
    for p in fl.pool_id:
        with np.load(shard_path(str(p), root)) as z:
            a, b = pv.check_shard(z, months_ref, str(p))
            xs.append(np.asarray(a))
            ms.append(np.asarray(b))
    return fl, np.stack(xs), np.stack(ms)


def assemble_runs(scores: pd.DataFrame, pos_ids, farm_ids, arms) -> tuple[np.ndarray, dict]:
    """(y, runs_by_arm): positives first, farmland points after, one score vector per arm and seed."""
    pos_ids, farm_ids = [str(i) for i in pos_ids], [str(i) for i in farm_ids]
    y = np.r_[np.ones(len(pos_ids), int), np.zeros(len(farm_ids), int)]
    runs = {}
    for arm in arms:
        g = scores[scores.arm == arm]
        runs[arm] = []
        for _, h in g.groupby("seed_r"):
            s = h.drop_duplicates("pv_id").set_index("pv_id").p_pv
            if s.index.duplicated().any() or len(h) != h.pv_id.nunique():
                raise ValueError(f"{arm}: a site scored twice in one run")
            runs[arm].append(s.reindex(pos_ids + farm_ids).to_numpy(float))
    return y, runs


def run_score(n_boot: int | None = None) -> int:
    n = shards_present(SHARD_DIR)
    if n == 0:
        print(f"no farmland shards in {SHARD_DIR.name}/ yet (fetch after the 2027-01-01 Earth Engine reset); "
              "nothing to score", flush=True)
        return 0
    from bo.dl import pv, pv_dev
    from bo.dl.d6b import pool_guard
    from bo.dl.train import gb_features, pick_device

    n_boot = pv.N_BOOT if n_boot is None else n_boot
    x, mask, table, months, y, folds = pv._setup()
    fl, xf, mf = load_farmland(months)
    pool_guard(fl)
    n0, m = len(table), len(fl)
    X = np.empty((n0 + m, *x.shape[1:]), np.float16)
    M = np.empty((n0 + m, *mask.shape[1:]), np.uint8)
    X[:n0], M[:n0], X[n0:], M[n0:] = x, mask, xf, mf
    del x, mask, xf, mf
    Y = np.r_[y, -np.ones(m, int)]
    F = np.r_[folds, fl.fold.astype(int).to_numpy()]
    ids = np.r_[table.pv_id.astype(str).to_numpy(), fl.site_id.astype(str).to_numpy()]
    extra = np.r_[np.zeros(n0, bool), np.ones(m, bool)]
    c1, s1 = refit_check_gb(gb_features(X, M, months), Y, F, ids, extra)
    c2, s2 = refit_check_baselines(pv_dev.baseline_feature_table(X, M), Y, F, ids, extra,
                                   pd.read_parquet(pv_dev.BASELINE_FILE))
    check = pd.concat([c1, c2], ignore_index=True).assign(tolerance=REPRO_TOL)
    check.to_csv(REFIT_CHECK, index=False)
    dev = pick_device()
    s_tf = pd.concat([refit_tf(X, M, Y, F, ids, extra, arm, months, dev) for arm in pv.TF_ARMS], ignore_index=True)
    tf_correlation(s_tf).to_csv(TF_CHECK, index=False)
    scores = pd.concat([s1, s2, s_tf], ignore_index=True)
    scores.to_parquet(SCORES, index=False)
    ok = reproduced_arms(check) | set(pv.TF_ARMS)
    pos = table[table.target.eq(1)]
    yy, runs = assemble_runs(scores, pos.pv_id, fl.site_id, [a for a in SCORE_ARMS if a in ok])
    blocks = np.r_[pos.block_id.astype(str).to_numpy(), fl.block_id.astype(str).to_numpy()]
    out = recall_table(yy, runs, blocks, n_boot=n_boot)
    out["scoring"] = out.arm.map(lambda a: "re-fit, new models (b)" if a in pv.TF_ARMS
                                 else "re-fit reproduces frozen parts (a)")
    miss = [a for a in SCORE_ARMS if a not in ok]
    if miss:
        out = pd.concat([out, pd.DataFrame({"arm": miss, "statistic": "recall_at_fpr05_vs_farmland",
                                            "scoring": "not scored (re-fit did not reproduce the stored parts)"})],
                        ignore_index=True)
    assert_no_coordinates(out)
    out.to_csv(RECALL, index=False)
    print(out.to_string(index=False), flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bo.dl.pv_farmland")
    ap.add_argument("cmd", choices=["draw", "refit-check", "refit-tf", "score"])
    ap.add_argument("--quick", action="store_true", help="refit-tf: one seed, split 1, one epoch (smoke test)")
    a = ap.parse_args(argv)
    if a.cmd == "draw":
        print(run_draw().to_string(index=False), flush=True)
        return 0
    if a.cmd == "refit-check":
        print(run_refit_check().to_string(index=False), flush=True)
        return 0
    if a.cmd == "refit-tf":
        if not a.quick:
            print("the full SC/PT re-fit runs inside `score` once the farmland shards exist; use --quick here")
            return 2
        run_refit_tf_quick()
        return 0
    return run_score()


if __name__ == "__main__":
    sys.exit(main())
