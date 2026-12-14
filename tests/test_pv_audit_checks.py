"""PV audit follow-ups (bo.dl.pv_audit_checks): SCL table, parts integrity, stop-output freeze, site context."""

import json

import numpy as np
import pandas as pd
import pytest

from bo.dl import pv
from bo.dl import pv_audit_checks as ac
from bo.models.guards import LeakageError


def test_subcategory_strips_source_prefix():
    assert ac.subcategory("N_lookalike|quarry", "lookalike", 0.0) == "quarry"
    assert ac.subcategory("hard_negative|car_park", "lookalike", 0.0) == "car_park"
    assert ac.subcategory("osm_greenhouse", "lookalike", 0.0) == "greenhouse"
    assert ac.subcategory("A", None, 1.0) == "pv_positive"
    assert ac.subcategory("random_negative", "random_land", 0.0) == "random_land"


def test_block_boot_mean_point_only_for_small_cells():
    v, b = np.arange(5.0), np.arange(5)
    assert np.isnan(ac.block_boot_mean(v, b)[0])
    rng = np.random.default_rng(0)
    v, b = rng.normal(size=60), np.repeat(np.arange(20), 3)
    lo, hi = ac.block_boot_mean(v, b, n_boot=300)
    assert lo < v.mean() < hi


def _site(n=40, fold=1):
    rng = np.random.default_rng(1)
    return pd.DataFrame({
        "pv_id": [f"s{i}" for i in range(n)], "source": ["queue"] * (n // 2) + ["pv_ee"] * (n - n // 2),
        "fold": fold, "block_id": [f"B{i % 8}" for i in range(n)],
        "target": [1.0 if i % 2 else 0.0 for i in range(n)],
        "neg_group": [None if i % 2 else "lookalike" for i in range(n)],
        "subcategory": ["pv_positive" if i % 2 else "quarry" for i in range(n)],
        **{m: rng.uniform(size=n) for m in ac.MASK_METRICS},
        **{m: np.where(np.arange(n) < n // 2, rng.uniform(size=n), np.nan) for m in ac.SCL_METRICS}})


def test_scl_table_cells_and_scope():
    t = ac.scl_table(_site())
    assert set(t.pooling) == {"by_source", "all_sources", "all_sources_group"}
    q = t[(t.pooling == "by_source") & (t.source == "pv_ee")]
    assert q["scl27_share_mean"].isna().all()  # no SCL proxies outside the queue stores
    assert t["quantity_type"].str.startswith("observed").all()


def test_scl_table_refuses_fold0():
    with pytest.raises(LeakageError):
        ac.scl_table(_site(fold=0))


def _write_part(root, arm, r, k, ids, fold=None, dup=False, outer=None):
    d = pd.DataFrame({"pv_id": ids, "fold": fold if fold is not None else k, "source": "queue", "task_a": True,
                      "arm": arm, "seed_r": r, "p_pv": np.linspace(0, 1, len(ids))})
    if dup:
        d = pd.concat([d, d.iloc[:1]], ignore_index=True)
    d.to_csv(root / f"{pv.part_name(arm, r, k)}.csv", index=False)
    info = {"arm": arm, "seed_r": r, "fold": k}
    if arm in pv.GB_ARMS:
        info["tuning"] = [{"outer_fold": outer if outer is not None else k}]
    (root / f"{pv.part_name(arm, r, k)}.json").write_text(json.dumps(info))


def test_check_part_ok_and_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(pv, "PARTS", tmp_path)
    base = pd.DataFrame({"pv_id": ["a", "b", "c"], "fold": [1, 1, 2]})
    _write_part(tmp_path, "gbt", 20, 1, ["a", "b"])
    row = ac.check_part("gbt", 20, 1, base)
    assert row["ok"] and len(row["csv_sha256"]) == 64
    _write_part(tmp_path, "gbt", 21, 1, ["a", "b"], dup=True)
    assert not ac.check_part("gbt", 21, 1, base)["ok"]
    _write_part(tmp_path, "gbt", 22, 1, ["a", "c"])  # c belongs to fold 2
    r = ac.check_part("gbt", 22, 1, base)
    assert not r["ok"] and r["n_fold_ne_fold_table"] == 1
    _write_part(tmp_path, "gbt", 23, 1, ["a", "b"], outer=2)
    assert ac.check_part("gbt", 23, 1, base)["n_tuning_outer_fold_ne_split"] == 1
    _write_part(tmp_path, "gbt", 24, 1, ["a"])  # b of fold 1 missing
    assert ac.check_part("gbt", 24, 1, base)["n_fold_table_sites_missing"] == 1
    assert not ac.check_part("sc", 20, 1, base)["ok"]  # absent part


def test_stop_freeze_matches_commit_and_detects_change(monkeypatch):
    rec = ac.stop_freeze()
    assert rec["all_equal"] and len(rec["files"]) == 3
    monkeypatch.setattr(ac, "git_sha256", lambda c, rel: "0" * 64)
    assert not ac.stop_freeze()["all_equal"]


def test_stop_freeze_file_records_commit():
    rec = json.loads(ac.STOP_FREEZE_FILE.read_text())
    assert rec["commit"] == ac.STOP_COMMIT and rec["all_equal"]
    assert {f["path"] for f in rec["files"]} == set(ac.STOP_OUTPUTS)


def _context_frame(n=160, fold_zero=False):
    rng = np.random.default_rng(3)
    y = (np.arange(n) % 4 == 0).astype(float)
    F = pd.DataFrame({"pv_id": [f"s{i}" for i in range(n)], "target": y,
                      "neg_group": np.where(y == 1, None, np.where(np.arange(n) % 3 == 0, "random_land", "lookalike")),
                      "fold": (np.arange(n) // 4) % 4 + 1, "block_id": [f"B{i % 40}" for i in range(n)],
                      "struct_a": np.where(y == 1, 2019 * 12, np.nan)})
    if fold_zero:
        F.loc[0, "fold"] = 0
    X = pd.DataFrame({"f_2017": rng.normal(size=n) + 2 * y, "g_2017": rng.normal(size=n)})
    return F, X


def test_site_context_table_columns_and_guard():
    F, X = _context_frame()
    t = ac.site_context_table(F, X, n_boot=50)
    assert list(t.cell) == ["late_queue_positives_vs_confusers", "late_queue_positives_vs_random_land",
                            "all_primary_rows"]
    assert (t.auc > 0.5).all() and (t.auc_block_lo <= t.auc_block_hi).all()
    F0, X0 = _context_frame(fold_zero=True)
    with pytest.raises(LeakageError):
        ac.site_context_table(F0, X0, n_boot=10)


def test_lofo_scores_every_row_out_of_fold():
    F, X = _context_frame()
    y = F.target.astype(int).to_numpy()
    rows = np.arange(len(F))
    p = ac.lofo_scores(X, y, F.fold.to_numpy(), rows, seed=1)
    assert np.isfinite(p).all()
    with pytest.raises(LeakageError):
        ac.lofo_scores(X, y, np.where(rows == 0, 0, F.fold.to_numpy()), rows, seed=1)


def test_results_files_written():
    t = pd.read_csv(ac.SITE_CONTEXT_FILE)
    assert {"auc", "auc_block_lo", "auc_block_hi", "quantity_type", "interval_method"} <= set(t.columns)
    i = pd.read_csv(ac.INTEGRITY_FILE)
    assert i["ok"].all() and (i.level == "part").sum() == sum(len(ac.expected_seeds(a)) * 4 for a in pv.ARMS)
