"""Fetch path for the PV fold-0 PV1 sample (analysis plan 17.5).

The sample is drawn by `python -m bo.dl.pv fold0-sample --author-go` into `pv.FOLD0_SAMPLE`. This module fetches its
Earth Engine monthly chip series with the unchanged `bo.dl.pv_ee` / `bo.dl.pool_ee` code, into the shard directory
`pv_ee.OUT_DIR` under the name `pv_ee.pool_id(id)`, which is where `bo.dl.pv_fold0` (manifest, preflight reading (13))
looks. Shard layout and Sentinel-1 orbit fields are therefore those of the PV2 shards. Values are observed.
Contains modified Copernicus Sentinel data 2015-2026.

    python -m bo.dl.pv_fold0_fetch plan
    python -m bo.dl.pv_fold0_fetch fetch --author-go [--limit N] [--workers K] [--max-eecu-h X]

Run one fetch at a time (a lock file enforces it). `plan` is offline. `fetch` needs the author's fold-0 go, the drawn sample, room under the author's monthly Earth Engine
limit and 5 GB free disk. It writes no imagery value to any log; quota notes hold pool ids and counts only.
"""

from __future__ import annotations

import contextlib
import os
import shutil
from pathlib import Path

import pandas as pd

from bo import paths

from . import pool_ee as P
from . import pv, pv_ee

STAGE = "dl_pv_fold0_ee"
AUTHOR_LIMIT_H = 125.0  # author limit 125 EECU-h per calendar month, applies in January 2027
MIN_FREE_BYTES = int(5e9)
RATE_H = P.SITE_COST_S / 3600.0  # EECU-h per site, same constants as the logged requests
REQUIREMENTS = paths.RESULTS / "dl" / "pv_fold0_requirements.csv"
BENCH = paths.PROCESSED / "dl" / "pv_fold0_ee_benchmark.csv"  # per-site rows with ids: private store
MAX_SITES = 174  # analysis plan 17.5
FARMLAND_N = 200  # analysis plan Section 13, row 2026-12-15
FARMLAND_CAP_H = 33.0
LOCK = paths.PROCESSED / "dl" / "pv_fetch.lock"  # one fetch process at a time


class Refused(RuntimeError):
    pass


def sample_sites(sample: pd.DataFrame) -> pd.DataFrame:
    """Rows for `run_pool_ee`: pool id exactly as `pv_fold0` derives it, fixed fetch order (interleaved strata)."""
    s = sample.copy()
    s["pool_id"] = s["id"].astype(str).map(pv_ee.pool_id)
    cap = s["cap_class"].fillna("none").astype(str)
    s["kind"] = s["label_class"].astype(str) + "|" + cap
    s["stratum"] = s["kind"] + "|f0"
    s = s.sort_values("id", kind="stable").reset_index(drop=True)
    return P.interleave(s)


def pending(sites: pd.DataFrame, root: Path | None = None) -> pd.DataFrame:
    root = root or pv_ee.OUT_DIR
    have = sites.pool_id.map(lambda i: P.shard_path(str(i), root).exists()).to_numpy()
    return sites[~have]


LISTS = {  # name: (shard directory, stage, task cap EECU-h (all time, per stage), max sites)
    "pv2rest": (pv_ee.OUT_DIR, "dl_pv_ee_jan", 23.0, 137),  # PV2 sites without a shard; these ARE PV2 shards
    "large": (paths.PROCESSED / "dl" / "pv_ee_large", "dl_pv_large_ee", 12.0, 74),
    "farmland": (paths.PROCESSED / "dl" / "pv_ee_farmland", "dl_pv_farmland_ee", FARMLAND_CAP_H, 200),
}
LARGE_LIST = paths.PROCESSED / "dl" / "pv_fetch_list_large.parquet"


def list_path(name: str) -> Path:
    """Fetch-list file of a named list; refuses cleanly if the list is unknown or not written yet."""
    if name == "large":
        p = LARGE_LIST
    elif name == "pv2rest":
        p = pv_ee.FETCH_LIST
    elif name == "farmland":
        try:
            from . import pv_farmland  # written by another engineer; absent until then
        except ImportError as e:
            raise Refused("farmland list: bo.dl.pv_farmland does not exist yet") from e
        p = getattr(pv_farmland, "FETCH_LIST", None)
        if p is None:
            raise Refused("farmland list: pv_farmland defines no FETCH_LIST path")
    else:
        raise Refused(f"unknown list {name!r}")
    if not Path(p).exists():
        raise Refused(f"{name} fetch list not written: {p}")
    return Path(p)


def list_sites(df: pd.DataFrame) -> pd.DataFrame:
    """Rows of a pv_fetch_list-schema frame for `run_pool_ee` (ids only change: pool_id = pv_ee.pool_id(site_id))."""
    s = df.copy()
    s["pool_id"] = s["site_id"].astype(str).map(pv_ee.pool_id)
    cap = s["cap_class"].fillna("none").astype(str) if "cap_class" in s else "none"
    s["kind"] = s["label_class"].astype(str) + "|" + cap
    s["stratum"] = s["kind"]
    return P.interleave(s.sort_values("site_id", kind="stable").reset_index(drop=True))


def run_list(name: str, author_go: bool = False, **kw) -> dict:
    """Fetch a named list into its own shard directory under its own stage."""
    if not author_go:
        raise Refused(f"the {name} fetch runs only under the author's go (--author-go)")
    path = list_path(name)
    root, stage, task_cap, max_sites = LISTS[name]
    kw.setdefault("root", root)
    kw.setdefault("bench", paths.PROCESSED / "dl" / f"{stage}_benchmark.csv")
    df = pd.read_parquet(path)
    sites = pv_ee.ordered_sites(df) if name == "pv2rest" else list_sites(df)
    if name == "pv2rest":
        sites = pending(sites, kw["root"])  # only the 137-ish sites without a shard count against the cap
    return run_fetch(author_go=True, sites=sites, stage=stage, task_cap_h=task_cap, max_sites=max_sites,
                     label=name, **kw)


def month_used_h(log: Path | None = None) -> float:
    from bo.imagery.quota import QUOTA_LOG

    if not Path(log or QUOTA_LOG).exists():
        return 0.0
    return P.task_and_month_use(log=log, stage=STAGE)[1] / 3600.0


def plan(sample_file: Path | None = None, root: Path | None = None, log: Path | None = None) -> dict:
    """Counts and EECU-h estimate. No network."""
    sample_file = sample_file or pv.FOLD0_SAMPLE
    if sample_file.exists():
        sites = sample_sites(pd.read_parquet(sample_file))
        n_sample, n_todo, src = len(sites), len(pending(sites, root)), "sample file"
    else:
        r = pd.read_csv(REQUIREMENTS).set_index("item")["value"]
        n_sample = n_todo = int(r["secondary_sample_sites_to_fetch"])
        src = "results/dl/pv_fold0_requirements.csv (sample not drawn)"
    return {"source": src, "n_sample": n_sample, "n_to_fetch": n_todo, "eecu_h_per_site": round(RATE_H, 4),
            "eecu_h_estimate": round(n_todo * RATE_H, 2), "max_sites_17_5": MAX_SITES,
            "month_eecu_h_logged": round(month_used_h(log), 2), "author_limit_h": AUTHOR_LIMIT_H}


PLAN_FILE = paths.RESULTS / "dl" / "january_quota_plan.csv"


def january_plan(root: Path | None = None, out: Path | None = PLAN_FILE) -> pd.DataFrame:
    """One row per planned January fetch; counts come from files, EECU-h per site from the logged request constants
    (`pool_ee.SITE_COST_S`, 0.1607 h). Order: fold-0 sample first (it gates the pre-registered evaluation), then the
    PV2 sites still without a shard, then the large-park list. Modelled estimates, not logged use."""
    root = root or pv_ee.OUT_DIR
    fl = pv_ee.ordered_sites(pd.read_parquet(pv_ee.FETCH_LIST))
    n_pv2 = len(pending(fl, root))
    n_large = len(pending(list_sites(pd.read_parquet(LARGE_LIST)), LISTS["large"][0]))
    try:  # drawn farmland list if it exists, else the registered 200 (analysis plan Section 13, 2026-12-15)
        n_farm, farm_src = len(pd.read_parquet(list_path("farmland"))), "drawn farmland fetch list"
    except (Refused, OSError):
        n_farm, farm_src = FARMLAND_N, "analysis_plan.md Section 13 row 2026-12-15 (list not drawn yet)"
    if pv.FOLD0_SAMPLE.exists():
        n_f0, f0src = len(pending(sample_sites(pd.read_parquet(pv.FOLD0_SAMPLE)), root)), "pv_fold0_sample.parquet"
    else:
        n_f0 = int(pd.read_csv(REQUIREMENTS).set_index("item")["value"]["secondary_sample_sites_to_fetch"])
        f0src = "results/dl/pv_fold0_requirements.csv (sample not drawn yet)"
    rows = [
        ("fold0_pv1_sample", n_f0, f0src, "dl_pv_fold0_ee", "python -m bo.dl.pv_fold0_fetch fetch --author-go"),
        ("pv2_remaining", n_pv2, "pv_fetch_list.parquet minus existing shards", "dl_pv_ee_jan",
         "python -m bo.dl.pv_fold0_fetch fetch-list --list pv2rest --author-go"),
        ("large_parks", n_large, "pv_fetch_list_large.parquet (none has a shard)", "dl_pv_large_ee",
         "python -m bo.dl.pv_fold0_fetch fetch-list --list large --author-go"),
        ("context_matched_farmland_negatives", n_farm, farm_src, "dl_pv_farmland_ee",
         "python -m bo.dl.pv_fold0_fetch fetch-list --list farmland --author-go"),
    ]
    run, recs = 0.0, []
    for k, (name, n, src, stage, cmd) in enumerate(rows, 1):
        tot = None if n is None else round(n * RATE_H, 2)
        run += tot or 0.0
        recs.append({"order": k, "fetch": name, "n_sites": n, "n_source": src, "eecu_h_per_site": round(RATE_H, 4),
                     "eecu_h_total": tot, "running_total_eecu_h": round(run, 2), "limit_eecu_h": AUTHOR_LIMIT_H,
                     "fits_under_limit": bool(run <= AUTHOR_LIMIT_H), "stage": stage, "command": cmd,
                     "quantity_type": "modelled (sites x per-site rate; not logged use)"})
    df = pd.DataFrame(recs)
    df["task_cap_eecu_h"] = [None, LISTS["pv2rest"][2], LISTS["large"][2], FARMLAND_CAP_H]
    df["stage_used_eecu_h"] = [round(stage_used_h(st), 2) for st in df.stage]
    df["fits_task_cap"] = df.task_cap_eecu_h.isna() | (df.stage_used_eecu_h + df.eecu_h_total <= df.task_cap_eecu_h)
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out, index=False)
    return df


def stage_used_h(stage: str, log: Path | None = None) -> float:
    """All-time logged EECU-h of one stage (task caps are all-time; the 125 limit is per calendar month)."""
    from bo.imagery.quota import QUOTA_LOG

    if not Path(log or QUOTA_LOG).exists():
        return 0.0
    return P.task_and_month_use(log=log, stage=stage)[0] / 3600.0


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@contextlib.contextmanager
def fetch_lock(path: Path | None = None):
    """Exclusive lock file holding the pid; a lock of a dead pid is stale and replaced."""
    path = Path(path or LOCK)
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                pid = int(path.read_text().strip())
            except (OSError, ValueError):
                pid = -1
            if pid > 0 and _pid_alive(pid):
                raise Refused(f"another fetch process (pid {pid}) holds {path.name}") from None
            with contextlib.suppress(FileNotFoundError):
                path.unlink()  # stale
            continue
        with os.fdopen(fd, "w") as f:
            f.write(str(os.getpid()))
        break
    else:
        raise Refused("could not take the fetch lock")
    try:
        yield
    finally:
        with contextlib.suppress(FileNotFoundError):
            path.unlink()


def free_bytes(root: Path) -> int:
    p = Path(root)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free


def run_fetch(author_go: bool = False, limit: int | None = None, workers: int = 3, max_eecu_h: float | None = None,
              sample_file: Path | None = None, root: Path | None = None, log: Path | None = None,
              bench: Path | None = None, fetch=None, log_request_factory=None, free=None, init=None,
              sites: pd.DataFrame | None = None, stage: str = STAGE, task_cap_h: float | None = None,
              max_sites: int = MAX_SITES, label: str = "fold0", lock: Path | None = None) -> dict:
    """Fetch the pending shards of the fold-0 sample (default) or of a prepared `sites` frame (pool_id, lon, lat,
    kind, stratum). Refuses before any request is made."""
    if not author_go:
        raise Refused("the fold-0 fetch runs only under the author's fold-0 go (--author-go)")
    with fetch_lock(lock):
        return _run_fetch(label=label, limit=limit, workers=workers, max_eecu_h=max_eecu_h, sample_file=sample_file,
                          root=root, log=log, bench=bench, fetch=fetch, log_request_factory=log_request_factory,
                          free=free, init=init, sites=sites, stage=stage, task_cap_h=task_cap_h, max_sites=max_sites)


def _run_fetch(label, limit, workers, max_eecu_h, sample_file, root, log, bench, fetch, log_request_factory, free,
               init, sites, stage, task_cap_h, max_sites) -> dict:
    from bo.imagery import quota

    sample_file = sample_file or pv.FOLD0_SAMPLE
    if sites is None and not sample_file.exists():
        raise Refused("fold-0 sample not drawn: `python -m bo.dl.pv fold0-sample --author-go` first")
    root = root or pv_ee.OUT_DIR
    cap = AUTHOR_LIMIT_H if max_eecu_h is None else float(max_eecu_h)
    if cap > AUTHOR_LIMIT_H:
        raise Refused(f"--max-eecu-h {cap} is above the author limit of {AUTHOR_LIMIT_H} EECU-h per month")
    if sites is None:
        sites = sample_sites(pd.read_parquet(sample_file))
    if len(sites) > max_sites:
        raise Refused(f"list has {len(sites)} sites, more than the {max_sites} allowed")
    todo = pending(sites, root)
    if limit:
        todo = todo.head(limit)
    used = month_used_h(log)
    task_cap = cap if task_cap_h is None else min(cap, task_cap_h)
    est = len(todo) * RATE_H
    if used + est > cap:
        raise Refused(f"month logged {used:.2f} EECU-h + estimate {est:.2f} exceeds the limit {cap:.1f} EECU-h")
    stage_used = stage_used_h(stage, log)
    if stage_used + est > task_cap:
        raise Refused(f"stage {stage} logged {stage_used:.2f} EECU-h + estimate {est:.2f} exceeds the task cap "
                      f"{task_cap:.1f} EECU-h")
    fb = (free or free_bytes)(root)
    if fb < MIN_FREE_BYTES:
        raise Refused(f"free disk {fb / 1e9:.1f} GB is below 5 GB")
    if not len(todo):
        return {"done": 0, "failed": 0, "skipped": len(sites), "stopped": "", "n_pending": 0}
    quota.check_note(f"{label} fetch batch {len(todo)} sites")
    if init is not None:
        init()  # Earth Engine session, only after every refusal check has passed
    kw = {"fetch": fetch, "log_request_factory": log_request_factory}
    if log is not None and log_request_factory is None:
        from bo.imagery.quota import append_ee_row

        kw["log_request_factory"] = lambda pid: (lambda kind, y: append_ee_row(
            stage, P.EECU_PER_REQUEST[kind], f"ESTIMATE batch x3, {pid} {kind} {y}", log=log))
    res = P.run_pool_ee(todo, root=root, workers=min(workers, 3), limit=None, task_cap_h=task_cap, month_cap_h=cap,
                        disk_cap=10**13, bench=bench or BENCH, stage=stage, min_free_bytes=MIN_FREE_BYTES, **kw)
    res["n_pending"] = len(todo)
    ids = todo.pool_id.astype(str).tolist()
    note = f"{label} batch ids {ids[0]}..{ids[-1]} n={len(ids)} done={res['done']} failed={res['failed']}"
    _batch_row(note, log, stage)
    return res


def _batch_row(note: str, log: Path | None, stage: str = STAGE) -> None:
    """Zero-EECU summary row per batch (the per-request rows carry the EECU-s); pool ids only."""
    from bo.imagery.quota import append_ee_row

    append_ee_row(stage, 0.0, note, log=log)


def main(argv: list[str] | None = None) -> None:
    import argparse

    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    sub.add_parser("january-plan")
    f = sub.add_parser("fetch")
    f.add_argument("--author-go", action="store_true")
    f.add_argument("--limit", type=int, default=None)
    f.add_argument("--workers", type=int, default=3)
    f.add_argument("--max-eecu-h", type=float, default=None)
    g = sub.add_parser("fetch-list")
    g.add_argument("--list", choices=sorted(LISTS), required=True)
    g.add_argument("--author-go", action="store_true")
    g.add_argument("--limit", type=int, default=None)
    g.add_argument("--workers", type=int, default=3)
    g.add_argument("--max-eecu-h", type=float, default=None)
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        for k, v in plan().items():
            print(f"{k}: {v}")
        return
    if a.cmd == "january-plan":
        print(january_plan().to_string())
        return
    from bo.imagery import eechips as E

    try:
        if a.cmd == "fetch-list":
            print(run_list(a.list, author_go=a.author_go, limit=a.limit, workers=a.workers,
                           max_eecu_h=a.max_eecu_h, init=E.init), flush=True)
            return
        print(run_fetch(author_go=a.author_go, limit=a.limit, workers=a.workers, max_eecu_h=a.max_eecu_h,
                        init=E.init), flush=True)
    except Refused as e:
        raise SystemExit(f"refused: {e}") from e


if __name__ == "__main__":
    main()
