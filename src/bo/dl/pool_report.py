"""Pilot benchmark and pool projection from the pool fetch log (task D7). Numbers come from the log only.

The per-location benchmark holds coordinates, so it is written to the private store `data/processed/dl/`
(review D8 M4); only the aggregate projection goes to `results/dl/`."""

from __future__ import annotations

import shutil

import pandas as pd

from bo import paths

from .pool import POOL_DIR

OUT = paths.RESULTS / "dl"
PILOT_BENCH = paths.PROCESSED / "dl" / "d7_pilot_benchmark.csv"  # coordinates: never under results/
POOL_SIZES = (1000, 3000, 10000)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    log = pd.read_csv(POOL_DIR / "fetch_log.csv")
    ok = log[log.status == "ok"].copy()
    ok["net_gb"] = ok.net_bytes / 1e9
    PILOT_BENCH.parent.mkdir(parents=True, exist_ok=True)
    ok.to_csv(PILOT_BENCH, index=False)
    b, s, n = ok.bytes.mean(), ok.seconds.mean(), ok.net_bytes.mean()
    free_gb = shutil.disk_usage(paths.PROCESSED).free / 1e9
    rows = [{"pool_size": k, "n_pilot_sites": len(ok), "mean_shard_bytes": b, "sites_per_gb_disk": 1e9 / b,
             "disk_gb": k * b / 1e9, "mean_seconds_per_site": s, "hours_per_1000_sites": s * 1000 / 3600,
             "fetch_hours": k * s / 3600, "mean_net_gb_per_site": n / 1e9, "net_gb": k * n / 1e9,
             "free_disk_gb_now": free_gb, "quantity_type": "measured (pilot extrapolation)"} for k in POOL_SIZES]
    pd.DataFrame(rows).to_csv(OUT / "d7_pool_projection.csv", index=False)


if __name__ == "__main__":
    main()
