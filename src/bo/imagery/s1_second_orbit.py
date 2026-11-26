"""Second Sentinel-1 relative orbit as a separate series (sensitivity S18, assumption A67), Earth Engine only.

Development sites only (fold 0 of ``blocks_v1`` is never touched). Per site: catalogue check (one metadata query), then
S1 on the second orbit for 2015-01 to 2026-10 with the A42 per-scene window, written to ``data/chips/ee_r1_orbit2/`` as
a copy of the ee_r1 store whose S1 variables are replaced (S2 variables unchanged, orbit attributes of the second orbit,
``s1_orbit_series = second``). The primary orbit series is never touched and never mixed with this one. A site without a
second covering orbit is listed as ``no_second_orbit`` and gets no store; nothing is filled from the primary orbit.

Usage: ``uv run python -m bo.imagery.s1_second_orbit check|run|features``
"""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from bo import paths

from .eequeue import EECU_PER_REQUEST, START, YEARS_S1
from .s1_refetch import grid_of
from .store import read_site, site_path, write_site

SRC = paths.CHIPS / "ee_r1"
ROOT = paths.CHIPS / "ee_r1_orbit2"
PLAN = paths.RESULTS / "imagery" / "s1_second_orbit_plan.csv"
STAGE_CHECK, STAGE_RUN = "ee_s1_orbit2_check", "ee_s1_orbit2_req"
MIN_SHARE = 0.5  # second orbit needs at least this share of the primary orbit's acquisition days (A67)


def pick_second(cands, primary_orbit: int, min_share: float = MIN_SHARE):
    """cands: ((orbit, direction, n_days), ...) ranked. Returns (orbit, direction, days, primary_days) or None (pure)."""
    prim = [c for c in cands if c[0] == primary_orbit]
    pdays = prim[0][2] if prim else 0
    for o, d, n in cands:
        if o != primary_orbit and n >= min_share * max(pdays, 1):
            return o, d, n, pdays
    return None


def own_attrs(orbit: int, direction: str, second_days: int, primary_orbit: int, primary_days: int,
              fetch_date: str) -> dict:
    """Metadata of a second-orbit store about its own S1 series (review n3); nothing is inherited from the primary."""
    import json

    from .s1 import S1_DB_CEIL, S1_DB_FLOOR

    return {
        "s1_relative_orbit": int(orbit), "s1_pass_direction": direction,
        "s1_orbit_series": "second (A67); primary orbit series is in ee_r1",
        "s1_orbit_rule": "A67: second most acquisition days among scenes intersecting the chip, at least "
                         f"{MIN_SHARE} of the primary orbit's days; A42 window per scene day",
        "s1_orbit_candidates_orbit_dir_ndates": json.dumps(
            {"second": [int(orbit), direction, int(second_days)], "primary": [int(primary_orbit), int(primary_days)]}),
        "s1_validity_mask": json.dumps({
            "assumption": "A42", "applied": "server-side per scene day before the monthly median and count (Earth Engine "
            "s1_validity_mask); not applied in place to cached values", "floor_db": S1_DB_FLOOR, "ceiling_db": S1_DB_CEIL}),
        "s1_scene_list": "not kept: Earth Engine aggregates server-side; scene ids per month are not recorded",
        "s1_items_by_month": "{}",
        "s1_fetch_date": fetch_date,
    }


def dev_sites() -> list[str]:
    s = pd.read_parquet(paths.PROCESSED / "splits" / "blocks_v1.parquet")
    ids = s.loc[s.fold.astype(int) != 0, "queue_id"].astype(str)
    return sorted(i for i in ids if site_path(i, SRC).exists())


def check_one(qid: str) -> dict:
    from . import eechips as E
    from .quota import append_ee_row

    ds = read_site(qid, SRC)
    grid = grid_of(ds)
    prim = int(ds.attrs["s1_relative_orbit"])
    ch = E.choose_orbit(E.chip_geometry(grid), START, "2026-11-01")
    append_ee_row(STAGE_CHECK, EECU_PER_REQUEST["s1"], f"ESTIMATE batch x3 (one metadata query), {qid}")
    cands = ch.candidates if ch else ()
    sec = pick_second(cands, prim)
    pdays = next((n for o, _, n in cands if o == prim), 0)
    return {"queue_id": qid, "primary_orbit": prim, "primary_direction": ds.attrs["s1_pass_direction"],
            "second_orbit": sec[0] if sec else "", "second_direction": sec[1] if sec else "",
            "second_days": sec[2] if sec else 0, "primary_days": pdays,
            "status": "ok" if sec else "no_second_orbit"}


def check() -> pd.DataFrame:
    from . import eechips as E

    E.init()
    ids = dev_sites()
    with ThreadPoolExecutor(6) as ex:
        rows = list(ex.map(check_one, ids))
    d = pd.DataFrame(rows)
    d.to_csv(PLAN, index=False)
    return d


def build_one(r) -> int:
    from . import eechips as E
    from .quota import append_ee_row

    ds = read_site(r.queue_id, SRC).load()
    grid = grid_of(ds)
    months = pd.DatetimeIndex(ds.month.values)
    vv, vh = np.full(ds.s1_vv_db.shape, np.nan, np.float32), np.full(ds.s1_vh_db.shape, np.nan, np.float32)
    cnt, n1 = np.zeros(ds.s1_count.shape, np.uint16), np.zeros(len(months), ds.s1_n_scenes.dtype)
    n = 0
    for y in YEARS_S1:
        a = E.split_s1(E.fetch_array(E.s1_year_image(E.chip_geometry(grid), y, int(r.second_orbit), r.second_direction), grid))
        append_ee_row(STAGE_RUN, EECU_PER_REQUEST["s1"], f"ESTIMATE batch x3, {r.queue_id} s1 {y} second orbit")
        n += 1
        for mo in range(12):
            idx = np.nonzero((months.year == y) & (months.month == mo + 1))[0]
            if len(idx):
                i = int(idx[0])
                vv[i], vh[i], cnt[i] = a["db"][mo, 0], a["db"][mo, 1], a["count"][mo]
                n1[i] = int(cnt[i].max())
    ds["s1_vv_db"].values[:] = vv
    ds["s1_vh_db"].values[:] = vh
    ds["s1_count"].values[:] = cnt
    ds["s1_n_scenes"].values[:] = n1
    ds.attrs.update(own_attrs(r.second_orbit, r.second_direction, r.second_days, r.primary_orbit, r.primary_days,
                              pd.Timestamp.now("UTC").strftime("%Y-%m-%d")))
    ds.attrs.pop("s1_refetch_a42", None)
    write_site(ds, r.queue_id, ROOT)
    return n


def run() -> None:
    from . import eechips as E

    E.init()
    plan = pd.read_csv(PLAN)
    todo = [r for r in plan[plan.status == "ok"].itertuples() if not site_path(r.queue_id, ROOT).exists()]
    with ThreadPoolExecutor(6) as ex:
        for r, n in zip(todo, ex.map(build_one, todo), strict=True):
            print(r.queue_id, n, flush=True)


def repair_metadata() -> int:
    """Rewrite the S1 provenance attributes of existing stores in place (no fetch, no quota). The fetch date is the
    store's modification date, since it was not recorded at build time."""
    import datetime as dt

    plan = pd.read_csv(PLAN)
    n = 0
    for r in plan[plan.status == "ok"].itertuples():
        p = site_path(r.queue_id, ROOT)
        if not p.exists():
            continue
        day = dt.datetime.fromtimestamp(p.stat().st_mtime, dt.UTC).strftime("%Y-%m-%d")
        ds = read_site(r.queue_id, ROOT).load()
        if "s1_metadata_repaired" in ds.attrs:  # already repaired: the modification date is no longer the fetch date
            continue
        ds.attrs.update(own_attrs(r.second_orbit, r.second_direction, r.second_days, r.primary_orbit, r.primary_days, day))
        ds.attrs["s1_metadata_repaired"] = "review n3: attributes rewritten in place, data unchanged"
        write_site(ds, r.queue_id, ROOT)
        n += 1
    return n


def features() -> str:
    from bo.features.allowlist import FEATURE_COLUMNS, ID_COLUMNS
    from bo.features.site import site_features
    from bo.imagery import store

    plan = pd.read_csv(PLAN)
    ids = [i for i in plan[plan.status == "ok"].queue_id if site_path(i, ROOT).exists()]
    df = pd.concat([site_features(store.read_series(s, [ROOT]), site_id=s) for s in ids], ignore_index=True)
    assert tuple(df.columns) == ID_COLUMNS + FEATURE_COLUMNS
    out = paths.PROCESSED / "features" / "features_ee_r1__orbit_second.parquet"
    df.to_parquet(out, index=False)
    return str(out)


if __name__ == "__main__":
    {"check": check, "run": run, "features": features, "repair": repair_metadata}[sys.argv[1]]()
