"""Reviewer checks of docs/reviews/dl-d8.md (M2, m5, m7) moved into repository code (review dl-pv-closure m13).

Development folds 1 to 4 for every model quantity; `bo.dl.d8` and `bo.dl.train` loaders refuse fold 0. The pool
distance check reads the queue coordinates of all folds through `bo.dl.pool_ee.load_exclusion` (the same input the pool
exclusion rule used); it writes distances and counts only, never a coordinate, and reads no fold-0 label or image.

CLI:
    uv run python -m bo.dl.d8_review_checks mcbounds    # results/dl/d8_review_mc_bounds.csv (dl-d8 M2)
    uv run python -m bo.dl.d8_review_checks s1coverage  # results/dl/d8_review_s1_coverage.csv (dl-d8 m5)
    uv run python -m bo.dl.d8_review_checks pooldist    # results/dl/d8_review_pool_distance.csv (dl-d8 m7)
"""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from bo import paths
from bo.dl.data import CLASSES, site_table
from bo.dl.train import OUT_DIR

MC_FILE = OUT_DIR / "d8_review_mc_bounds.csv"
S1_FILE = OUT_DIR / "d8_review_s1_coverage.csv"
POOL_FILE = OUT_DIR / "d8_review_pool_distance.csv"
N_BOOT = 2000
EXTRA_SEEDS = tuple(paths.SEED + i for i in range(1, 10))
CHOICE_SEED = 7  # the reviewer's independent implementation (blocks drawn with rng.choice, seed 7)
QT = "detected (model output from imagery); development folds 1 to 4, fold 0 unused; review check"


def _contrast_arrays(arm_a: str = "scratch", arm_b: str = "gb", frac: float = 1.0):
    from bo.dl import d8

    pred, _ = d8.load_predictions()
    sites = site_table().set_index("queue_id")
    d8.assert_dev_only(pred, sites)
    order = sorted(set(pred["queue_id"]))
    y = sites.loc[order, "target"].to_numpy()
    blocks = sites.loc[order, "block_id"].to_numpy()
    arr = {}
    for (arm, f, r), g in pred.groupby(["arm", "fraction", "seed_r"]):
        if (arm in (arm_a, arm_b)) and np.isclose(f, frac):
            g = g.set_index("queue_id")
            if set(g.index) == set(order):
                arr.setdefault(arm, {})[int(r)] = g.loc[order, d8.PCOLS].to_numpy()
    common = sorted(set(arr[arm_a]) & set(arr[arm_b]))
    return y, blocks, [arr[arm_a][r] for r in common], [arr[arm_b][r] for r in common]


def _diffs(y, pa, pb, draws) -> np.ndarray:
    from bo.dl import d8

    return np.array([d8._seed_mean(y, pa, i, "macro_f1") - d8._seed_mean(y, pb, i, "macro_f1") for i in draws])


def choice_draws(groups: np.ndarray, n_boot: int, seed: int) -> list[np.ndarray]:
    """Independent block bootstrap: blocks drawn with `rng.choice` instead of `rng.integers`."""
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    members = {g: np.flatnonzero(groups == g) for g in ug}
    return [np.concatenate([members[g] for g in rng.choice(ug, len(ug))]) for _ in range(n_boot)]


def mc_bounds(n_boot: int = N_BOOT) -> pd.DataFrame:
    """Lower and upper 97.5 % block bounds of scratch minus GB macro F1 at 100 % under other bootstrap seeds."""
    from bo.dl import d8

    y, blocks, pa, pb = _contrast_arrays()
    rows = []
    for impl, seed in [("d8.boot_draws", paths.SEED), *[("d8.boot_draws", s) for s in EXTRA_SEEDS],
                       ("rng.choice", CHOICE_SEED)]:
        draws = d8.boot_draws(blocks, n_boot, seed) if impl == "d8.boot_draws" else choice_draws(blocks, n_boot, seed)
        lo, hi = d8.interval(_diffs(y, pa, pb, draws), 0.975)
        rows.append({"contrast": "scratch_minus_gb", "fraction": 1.0, "implementation": impl, "boot_seed": seed,
                     "is_registered_seed": impl == "d8.boot_draws" and seed == paths.SEED,
                     "block_boot_lo_975": lo, "block_boot_hi_975": hi, "n_boot": n_boot, "n_seeds_r": len(pa),
                     "n_sites": len(y), "n_blocks": len(np.unique(blocks))})
    t = pd.DataFrame(rows)
    extra = t[~t.is_registered_seed & t.implementation.eq("d8.boot_draws")]
    t["extra_seed_lo_min"], t["extra_seed_lo_max"] = extra.block_boot_lo_975.min(), extra.block_boot_lo_975.max()
    t["interval_method"] = ("paired percentile 97.5 % (Bonferroni, as d8_contrasts.csv), resampling 50 km blocks; each "
                            "replicate averages the fine-tuning seeds")
    t["quantity_type"] = QT
    return t


def s1_coverage() -> pd.DataFrame:
    """Per class: sites with Sentinel-1 data in every series month, and the minimum number of S1 months (cache masks)."""
    from bo.dl.train import load_dev

    _, mask, table, months = load_dev()
    s1_months = mask[:, :, 1].reshape(len(table), len(months), -1).any(-1).sum(1)
    s2_months = mask[:, :, 0].reshape(len(table), len(months), -1).any(-1).sum(1)
    rows = []
    for ci, c in enumerate(CLASSES):
        sel = table["target"].to_numpy() == ci
        v, w = s1_months[sel], s2_months[sel]
        rows.append({"class": c, "n_sites": int(sel.sum()), "n_series_months": len(months),
                     "s1_all_months_n": int((v == len(months)).sum()),
                     "s1_missing_any_n": int((v < len(months)).sum()),
                     "s1_missing_any_share": float((v < len(months)).mean()), "s1_months_min": int(v.min()),
                     "s1_months_median": float(np.median(v)), "s2_months_median": float(np.median(w))})
    t = pd.DataFrame(rows)
    t["population"] = "D5 to D8 development sites (folds 1 to 4), cache " + "ee_r1_c32_2017-01_2026-10"
    t["quantity_type"] = "observed (imagery availability from the chip validity masks); not a model output"
    return t


def pool_distance() -> pd.DataFrame:
    """Minimum distance of the 300 pool sites to any queue site and to a fold-0 queue site; counts within radii."""
    from pyproj import Geod, Transformer
    from scipy.spatial import cKDTree

    from bo.dl.pool_ee import load_exclusion, to_3035

    pool = pd.read_parquet(paths.PROCESSED / "dl" / "pool_ee_sites.parquet")
    _, fold0_xy, queue_xy = load_exclusion()
    px, py = to_3035(pool.lon, pool.lat)
    xy = np.column_stack([px, py])
    rows = []
    for name, ref in (("any_queue_site", queue_xy), ("fold0_queue_site", fold0_xy)):
        d = cKDTree(ref).query(xy)[0]
        j = cKDTree(ref).query(xy)[1]
        rlon, rlat = Transformer.from_crs(3035, 4326, always_xy=True).transform(ref[j, 0], ref[j, 1])
        geod = Geod(ellps="WGS84").inv(pool.lon.to_numpy(float), pool.lat.to_numpy(float), rlon, rlat)[2]
        row = {"reference": name, "n_pool_sites": len(pool), "n_reference_sites": len(ref),
               "min_distance_m_epsg3035": float(d.min()), "min_distance_m_geodesic": float(np.min(geod))}
        for km in (2.0, 2.5, 3.0, 5.0, 10.0):
            row[f"n_pool_within_{km:g}km"] = int((d < km * 1000).sum())
        rows.append(row)
    t = pd.DataFrame(rows)
    t["distance_method"] = ("Euclidean in EPSG:3035 (Lambert azimuthal equal area) between chip centres; geodesic "
                            "(WGS84) to the same nearest reference site; radius counts use EPSG:3035")
    t["quantity_type"] = "observed (geometry of site centres); no coordinate written"
    return t


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["mcbounds", "s1coverage", "pooldist"])
    a = ap.parse_args(argv)
    pd.set_option("display.width", 200)
    fn, out = {"mcbounds": (mc_bounds, MC_FILE), "s1coverage": (s1_coverage, S1_FILE),
               "pooldist": (pool_distance, POOL_FILE)}[a.cmd]
    t = fn()
    t.to_csv(out, index=False)
    print(t.drop(columns=[c for c in ("interval_method", "quantity_type", "population", "distance_method")
                          if c in t]).to_string())


if __name__ == "__main__":
    main()
