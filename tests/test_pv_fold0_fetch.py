"""Offline tests of the fold-0 fetch path (bo.dl.pv_fold0_fetch). Earth Engine is mocked; no network."""

import numpy as np
import pandas as pd
import pytest

from bo.dl import pool_ee as P
from bo.dl import pv, pv_ee, pv_fold0
from bo.dl import pv_fold0_fetch as F
from bo.imagery.composite import month_index
from bo.imagery.quota import FIELDS, check_note, note_has_coordinates


def _sample(n=4):
    return pd.DataFrame({"id": [f"osm/{i}" for i in range(n)], "label_class": ["A"] * (n - 1) + ["N_random"],
                         "cap_class": ["1-5 MW"] * (n - 1) + [None], "lon": 10.0, "lat": 50.0})


def _months():
    return month_index(P.DEFAULT_START, P.DEFAULT_END)


def _fake(calls):
    months = _months()
    T = len(months)
    rng = np.random.default_rng(0)
    s2 = rng.uniform(0, 0.3, (T, 6, 32, 32)).astype(np.float32)
    vv = rng.uniform(-20, -5, (T, 32, 32)).astype(np.float32)
    vh = rng.uniform(-25, -10, (T, 32, 32)).astype(np.float32)

    def fake(pid, lon, lat, cfg, budget, log_request):
        calls.append(pid)
        log_request("s2", 2020)
        return P.composites_to_dataset(months, s2, vv, vh, 32), 44, "ascending", 10

    return fake


@pytest.fixture
def env(tmp_path):
    sf = tmp_path / "sample.parquet"
    _sample().to_parquet(sf, index=False)
    log = tmp_path / "quota.csv"
    log.write_text(",".join(FIELDS) + "\n")
    return {"sample_file": sf, "root": tmp_path / "shards", "log": log, "bench": tmp_path / "b.csv",
            "free": lambda root: 10 * 10**9, "lock": tmp_path / "f.lock", "log_request_factory": lambda pid: (lambda k, y: None)}


def test_refuses_without_author_go(env):
    with pytest.raises(F.Refused, match="author"):
        F.run_fetch(author_go=False, **env)


def test_refuses_without_sample(env, tmp_path):
    env["sample_file"] = tmp_path / "none.parquet"
    with pytest.raises(F.Refused, match="not drawn"):
        F.run_fetch(author_go=True, **env)


def test_refuses_when_month_budget_exceeded(env):
    # one row worth 124.9 EECU-h this month on another stage: 4 sites (0.64 h) no longer fit under 125
    import csv
    import time

    with open(env["log"], "a", newline="") as f:
        csv.DictWriter(f, fieldnames=FIELDS).writerow({
            "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "stage": "other",
            "platform": "earthengine", "eecu_seconds": 124.9 * 3600})
    calls = []
    with pytest.raises(F.Refused, match="exceeds"):
        F.run_fetch(author_go=True, fetch=_fake(calls), **env)
    assert calls == []


def test_refuses_above_author_limit_and_low_disk(env):
    with pytest.raises(F.Refused, match="author limit"):
        F.run_fetch(author_go=True, max_eecu_h=130, **env)
    env["free"] = lambda root: 4 * 10**9
    with pytest.raises(F.Refused, match="free disk"):
        F.run_fetch(author_go=True, fetch=_fake([]), **env)


def test_resume_and_shard_compatible_with_manifest_checks(env):
    calls = []
    res = F.run_fetch(author_go=True, limit=2, workers=1, fetch=_fake(calls), **env)
    assert res["done"] == 2 and len(calls) == 2
    res = F.run_fetch(author_go=True, workers=1, fetch=_fake(calls), **env)
    assert res["done"] == 2 and len(calls) == 4  # the first two are skipped
    res = F.run_fetch(author_go=True, workers=1, fetch=_fake(calls), **env)
    assert res["n_pending"] == 0 and len(calls) == 4
    months = np.asarray(_months()).astype(str)
    for i in _sample()["id"]:
        p = P.shard_path(pv_ee.pool_id(i), env["root"])
        assert p.name == pv.shard_path({"source": "pv_ee", "pv_id": pv_ee.pool_id(i)}).name
        h = pv_fold0.check_shard_header(p, months, pv_ee.pool_id(i))  # reading (13) header check
        assert h["x"][0][0] == len(months)
        with np.load(p) as z:
            assert int(z["s1_relative_orbit"]) == 44 and str(z["s1_direction"]) == "ascending"
            assert str(z["source"]) == "earthengine"


def test_batch_note_has_ids_only_and_guard_refuses_coordinates(env):
    from bo.imagery.quota import append_ee_row

    F.run_fetch(author_go=True, workers=1, fetch=_fake([]), **env)
    q = pd.read_csv(env["log"])
    assert q.stage.eq(F.STAGE).all() and "pv_osm_0" in q.note.iloc[-1]
    assert not any(note_has_coordinates(n) for n in q.note.astype(str))
    with pytest.raises(ValueError):
        check_note("fold0 pv_x 10.123456, 50.654321")
    with pytest.raises(ValueError):
        append_ee_row(F.STAGE, 0.0, "at 10.123456, 50.654321", log=env["log"])


def test_plan_without_sample_uses_requirements_and_with_sample_counts_pending(env, tmp_path):
    p = F.plan(sample_file=tmp_path / "none.parquet", log=tmp_path / "nolog.csv")
    assert p["n_to_fetch"] == p["n_sample"] and p["eecu_h_estimate"] == round(p["n_to_fetch"] * F.RATE_H, 2)
    p = F.plan(sample_file=env["sample_file"], root=env["root"], log=tmp_path / "nolog.csv")
    assert p["n_sample"] == 4 and p["n_to_fetch"] == 4


def test_rate_matches_logged_rate():
    assert round(F.RATE_H, 4) == 0.1607


def test_january_plan_totals(tmp_path):
    df = F.january_plan(out=tmp_path / "plan.csv")
    assert df.order.tolist() == [1, 2, 3, 4] and df.running_total_eecu_h.is_monotonic_increasing
    assert df.fits_under_limit.all() and df.n_sites.iloc[-1] == 200


def _list_df(n=3):
    return pd.DataFrame({"site_id": [f"x/{i}" for i in range(n)], "label_class": "N_random", "lon": 10.0, "lat": 50.0})


def test_fetch_list_refusals_and_separate_dirs(env, tmp_path, monkeypatch):
    with pytest.raises(F.Refused, match="author"):
        F.run_list("large", author_go=False)
    lf = tmp_path / "large.parquet"
    monkeypatch.setattr(F, "LARGE_LIST", lf)
    with pytest.raises(F.Refused, match="not written"):
        F.run_list("large", author_go=True, **{k: env[k] for k in ("log", "free", "lock")})
    import sys
    monkeypatch.setitem(sys.modules, "bo.dl.pv_farmland", None)  # absent module -> ImportError
    import bo.dl
    monkeypatch.delattr(bo.dl, "pv_farmland", raising=False)  # a cached submodule attribute would bypass sys.modules
    with pytest.raises(F.Refused, match="farmland"):
        F.list_path("farmland")
    _list_df().to_parquet(lf, index=False)
    calls = []
    root = tmp_path / "large_shards"
    res = F.run_list("large", author_go=True, root=root, bench=env["bench"], log=env["log"], free=env["free"], lock=env["lock"],
                     fetch=_fake(calls), workers=1, log_request_factory=env["log_request_factory"])
    assert res["done"] == 3 and (root / "pv_x_0.npz").exists() and not (env["root"]).exists()
    assert F.LISTS["large"][0] != pv_ee.OUT_DIR != F.LISTS["farmland"][0]
    q = pd.read_csv(env["log"])
    assert q.stage.eq("dl_pv_large_ee").all()


def test_task_cap_refusal(env):
    with pytest.raises(F.Refused, match="task cap"):
        F.run_fetch(author_go=True, sites=F.list_sites(_list_df(250)), max_sites=300, task_cap_h=1.0, stage="s",
                    fetch=_fake([]), **env)


def test_append_ee_row_writes_header_on_new_log(tmp_path):
    from bo.imagery.quota import append_ee_row

    p = tmp_path / "q.csv"
    append_ee_row("s", 1.0, "n", log=p)
    append_ee_row("s", 2.0, "n", log=p)
    q = pd.read_csv(p)
    assert len(q) == 2 and q.eecu_seconds.tolist() == [1.0, 2.0]


def test_january_plan_has_farmland_200(tmp_path):
    df = F.january_plan(out=tmp_path / "p.csv")
    r = df[df.order == 4].iloc[0]
    assert r.n_sites == 200 and df.fits_under_limit.all()


def _pv2_df(n=5):
    return pd.DataFrame({"site_id": [f"p/{i}" for i in range(n)], "label_class": "A", "cap_class": "1-5 MW",
                         "fold": 1, "lon": 10.0, "lat": 50.0})


def test_pv2rest_only_pending_own_stage_and_notes(env, tmp_path, monkeypatch):
    lf = tmp_path / "pv2.parquet"
    _pv2_df().to_parquet(lf, index=False)
    monkeypatch.setattr(pv_ee, "FETCH_LIST", lf)
    root = tmp_path / "pv2shards"
    P.shard_path("pv_p_0", root).parent.mkdir(parents=True)
    P.shard_path("pv_p_0", root).write_bytes(b"x")  # existing shard is skipped, not refetched
    calls = []
    res = F.run_list("pv2rest", author_go=True, root=root, bench=env["bench"], log=env["log"], free=env["free"],
                     lock=env["lock"], fetch=_fake(calls), workers=1,
                     log_request_factory=env["log_request_factory"])
    assert res["done"] == 4 and "pv_p_0" not in calls and F.LISTS["pv2rest"][1] == "dl_pv_ee_jan"
    assert F.LISTS["pv2rest"][2] == 23.0 and F.LISTS["large"][2] == 12.0 and F.AUTHOR_LIMIT_H == 125.0
    q = pd.read_csv(env["log"])
    assert q.stage.eq("dl_pv_ee_jan").all() and q.note.str.startswith("pv2rest batch").all()


def test_task_cap_counts_earlier_use_of_same_stage(env):
    import csv
    import time

    with open(env["log"], "a", newline="") as f:
        csv.DictWriter(f, fieldnames=FIELDS).writerow({
            "timestamp_utc": "2020-01-01T00:00:00Z", "stage": "s", "platform": "earthengine",
            "eecu_seconds": 0.9 * 3600})  # old month: counts for the task cap, not for the month limit
    del time
    with pytest.raises(F.Refused, match="task cap"):
        F.run_fetch(author_go=True, sites=F.list_sites(_list_df(3)), max_sites=9, task_cap_h=1.0, stage="s",
                    fetch=_fake([]), **env)


def test_lock_blocks_second_process_and_replaces_stale(tmp_path, env):
    lock = tmp_path / "x.lock"
    with F.fetch_lock(lock):
        with pytest.raises(F.Refused, match="another fetch"), F.fetch_lock(lock):
            pass
        with pytest.raises(F.Refused, match="another fetch"):
            F.run_fetch(author_go=True, **{**env, "lock": lock})
    assert not lock.exists()
    lock.write_text("2147483646")  # a pid that is not running
    with F.fetch_lock(lock):
        assert lock.read_text() == str(__import__("os").getpid())
    assert not lock.exists()


def test_notes_name_the_list(env, tmp_path):
    F.run_fetch(author_go=True, sites=F.list_sites(_list_df(2)), max_sites=9, stage="dl_pv_farmland_ee",
                label="farmland", fetch=_fake([]), **env)
    q = pd.read_csv(env["log"])
    assert q.note.iloc[-1].startswith("farmland batch") and "fold0" not in q.note.iloc[-1]
