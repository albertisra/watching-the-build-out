"""Task PV2: Earth Engine monthly chip series for the PV fetch list (`data/processed/dl/pv_fetch_list.parquet`).

Same shard layout and fetch code as `bo.dl.pool_ee` (x float16 (118, 8, 32, 32), mask uint8 (118, 2, 32, 32), one fixed
Sentinel-1 orbit per site, missing months stay missing). Shards go to `data/processed/dl/pv_ee/`. Only the 32 px chip is
stored: a 64 px chip would be about 4x larger and would break the free-disk floor. Budget: at most 65 EECU-h for this
task (stage `dl_pv_ee_req`), calendar-month Earth Engine total at most 120 EECU-h, stop below 3.0 GB free disk.
Values are observed (measurements). Contains modified Copernicus Sentinel data 2015-2026.
"""

from __future__ import annotations

import shutil

import numpy as np
import pandas as pd

from bo import paths

from . import pool_ee as P

FETCH_LIST = paths.PROCESSED / "dl" / "pv_fetch_list.parquet"
OUT_DIR = paths.PROCESSED / "dl" / "pv_ee"
BENCH = paths.PROCESSED / "dl" / "pv_ee_benchmark.csv"  # per-site rows with ids: private store
SUMMARY = paths.RESULTS / "dl" / "pv2_fetch_summary.csv"
STAGE = "dl_pv_ee_req"
TASK_CAP_H = 65.0
MONTH_CAP_H = 120.0
MIN_FREE_BYTES = int(3.0e9)
# Top-up (author go 2026-12-11): the missing sites the PV3 manifest floor needs, in a fixed order with a margin for
# sites that come back empty. Own stage and task cap; the author raised the December total to at most 125 EECU-h.
TOPUP_STAGE = "dl_pv_ee_topup"
TOPUP_TASK_CAP_H = 11.0
TOPUP_MONTH_CAP_H = 125.0
TOPUP_CELLS = {("A", 1): 12, ("A", 2): 8, ("A", 3): 8, ("A", 4): 8, ("N_lookalike", None): 12, ("N_random", None): 11}


def pool_id(site_id: str) -> str:
    return "pv_" + str(site_id).replace("/", "_")


def ordered_sites(fl: pd.DataFrame, seed: int = paths.SEED) -> pd.DataFrame:
    """Fetch order: random within cells of label class x capacity class x fold, cells interleaved proportionally."""
    fl = fl.copy()
    fl["pool_id"] = fl.site_id.map(pool_id)
    cap = fl.cap_class.fillna("none").astype(str)
    fold = fl.fold.map(lambda v: "na" if pd.isna(v) else str(int(v)))
    fl["stratum"] = fl.label_class.astype(str) + "|" + cap + "|f" + fold
    fl["kind"] = fl.label_class.astype(str) + "|" + cap
    fl = fl.iloc[np.random.default_rng(seed).permutation(len(fl))].reset_index(drop=True)
    return P.interleave(fl)


def topup_sites(sites: pd.DataFrame, root=None) -> pd.DataFrame:
    """The first missing sites of each top-up cell, in the fixed fetch order. Uses only list fields and whether a
    shard file exists; no imagery value is read."""
    root = root or OUT_DIR
    miss = sites[~sites.pool_id.map(lambda i: P.shard_path(str(i), root).exists()).to_numpy()]
    parts = []
    for (cls, fold), k in TOPUP_CELLS.items():
        m = miss.label_class.eq(cls)
        if fold is not None:
            m &= miss.fold.eq(fold)
        parts.append(miss[m].head(k))
    return pd.concat(parts).reset_index(drop=True)


def guard(fl: pd.DataFrame) -> None:
    from .d6b import pool_guard

    pool_guard(fl.assign(pool_id=fl.site_id.map(pool_id)))


def summary(sites: pd.DataFrame, root=None, eecu_h: float = 0.0) -> pd.DataFrame:
    root = root or OUT_DIR
    have = sites.pool_id.map(lambda i: P.shard_path(str(i), root).exists())
    s = sites.assign(fetched=have.to_numpy())
    s["cap_class"] = s.cap_class.fillna("none")
    s["fold"] = s.fold.map(lambda v: "na" if pd.isna(v) else str(int(v)))
    rows = []
    for dim in ("label_class", "cap_class", "fold"):
        g = s.groupby(dim).fetched.agg(["size", "sum"])
        for k, r in g.iterrows():
            rows.append({"dimension": dim, "value": k, "n_listed": int(r["size"]), "n_fetched": int(r["sum"]),
                         "n_left_for_january": int(r["size"] - r["sum"])})
    mb = sum(p.stat().st_size for p in root.glob("*.npz")) / 1e6 if root.exists() else 0.0
    rows.append({"dimension": "total", "value": "all", "n_listed": len(s), "n_fetched": int(s.fetched.sum()),
                 "n_left_for_january": int(len(s) - s.fetched.sum()), "eecu_h_task_logged": round(eecu_h, 2),
                 "mb_written": round(mb, 1), "free_disk_gb": round(shutil.disk_usage(paths.REPO_ROOT).free / 1e9, 2)})
    return pd.DataFrame(rows)


def main(argv: list[str] | None = None) -> None:
    import argparse

    from bo.imagery import eechips as E

    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--summary-only", action="store_true")
    ap.add_argument("--topup", action="store_true", help="fetch only the manifest-floor top-up cells")
    ap.add_argument("--min-free-gb", type=float, default=MIN_FREE_BYTES / 1e9,
                    help="stop when free disk falls below this many GB (default 3.0)")
    a = ap.parse_args(argv)
    fl = pd.read_parquet(FETCH_LIST)
    guard(fl)
    print("pool_guard passed on", len(fl), "sites", flush=True)
    sites = ordered_sites(fl)
    if not a.summary_only:
        E.init()
        if a.topup:
            todo = topup_sites(sites)
            print("top-up sites:", len(todo), todo.groupby(["label_class", "fold"], dropna=False).size().to_dict(),
                  flush=True)
            print(P.run_pool_ee(todo, root=OUT_DIR, workers=min(a.workers, 3), limit=a.limit,
                                task_cap_h=TOPUP_TASK_CAP_H, month_cap_h=TOPUP_MONTH_CAP_H, disk_cap=10**13,
                                bench=BENCH, stage=TOPUP_STAGE, min_free_bytes=int(a.min_free_gb * 1e9)), flush=True)
        else:
            print(P.run_pool_ee(sites, root=OUT_DIR, workers=min(a.workers, 3), limit=a.limit,
                                task_cap_h=TASK_CAP_H, month_cap_h=MONTH_CAP_H, disk_cap=10**13, bench=BENCH,
                                stage=STAGE, min_free_bytes=int(a.min_free_gb * 1e9)), flush=True)
    s = summary(sites, eecu_h=P.task_and_month_use(stage=STAGE)[0] / 3600)
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    s.to_csv(SUMMARY, index=False)
    print(s.to_string(), flush=True)


if __name__ == "__main__":
    main()
