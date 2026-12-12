"""Tests for D8r (src/bo/dl/d8r.py): fold-0 guards, new seeds, inner-only tuning, feature guard, bootstrap."""

import numpy as np
import pandas as pd
import pytest

from bo import paths
from bo.dl import d8r
from bo.dl.d6 import fast_metrics
from bo.dl.guards import assert_dev_table
from bo.models.guards import LeakageError
from bo.timeline.guard import CircularityError

# ------------------------------------------------------------------------------------------- fold 0


def test_splits_refuse_fold0():
    with pytest.raises(ValueError, match="fold 0"):
        d8r.assert_splits_dev([1, 0])
    d8r.assert_splits_dev([1, 2, 3, 4])


def test_cli_refuses_fold0():
    with pytest.raises(ValueError, match="fold 0"):
        d8r.main(["run", "--splits", "0"])
    with pytest.raises(ValueError, match="fold 0"):
        d8r.main(["gb", "--splits", "0", "1"])


def test_dev_table_guard_refuses_fold0():
    """The shared guard of bo.dl.guards, which load_dev and load_phys call, refuses fold-0 rows."""
    blocks = pd.read_parquet(paths.PROCESSED / "splits" / "blocks_v1.parquet")
    f0 = blocks[blocks["fold"] == 0].head(2)
    with pytest.raises(LeakageError):
        assert_dev_table(f0[["queue_id", "fold", "block_id", "role"]], blocks)
    with pytest.raises(LeakageError):
        d8r.load_phys(f0[["queue_id", "fold", "block_id", "role"]])


def test_assert_dev_only_refuses_fold0():
    with pytest.raises(AssertionError, match="fold 0"):
        d8r.assert_dev_only(pd.DataFrame({"fold": [1, 0]}))
    sites = pd.DataFrame({"queue_id": ["a", "b"], "fold": [2, 0]}).set_index("queue_id")
    with pytest.raises(AssertionError, match="fold 0"):
        d8r.assert_dev_only(pd.DataFrame({"queue_id": ["b"]}), sites)


def test_existing_parts_hold_no_fold0():
    if not any(d8r.PARTS.glob("*_split*.csv")):
        pytest.skip("no D8r parts yet")
    pred = d8r.load_parts()
    assert not (pred["fold"] == 0).any()
    blocks = pd.read_parquet(paths.PROCESSED / "splits" / "blocks_v1.parquet").set_index("queue_id")
    assert (blocks.loc[pred["queue_id"], "fold"] != 0).all()


# ------------------------------------------------------------------------------------------- seeds


def test_seeds_are_new_and_five():
    assert len(d8r.SEEDS_R) == 5 and len(set(d8r.SEEDS_R)) == 5
    assert not set(d8r.SEEDS_R) & d8r.PRIOR_SEED_OFFSETS
    from bo.dl import d8

    assert not set(d8r.SEEDS_R) & set(d8.SEEDS)
    assert {0, 1, 2, 3} <= d8r.PRIOR_SEED_OFFSETS  # D5 to D8 (0 to 2) and Phase 4 bootstrap (1 to 3)
    mc = {d8r.MC_SEED_OFFSET + i for i in range(1, d8r.MC_REPEATS + 1)}
    assert not mc & (set(d8r.SEEDS_R) | d8r.PRIOR_SEED_OFFSETS)


def test_old_seeds_refused():
    with pytest.raises(ValueError, match="used before"):
        d8r.assert_new_seeds((0, 10))
    with pytest.raises(ValueError, match="used before"):
        d8r.main(["run", "--seeds", "2"])


# --------------------------------------------------------------------------------- inner-only tuning


def _toy_gb(n_per_fold=30, seed=0):
    rng = np.random.default_rng(seed)
    folds = np.repeat([1, 2, 3, 4], n_per_fold)
    y = np.tile(np.arange(3), len(folds) // 3)
    cols = list(d8r.phys_columns())[:6]
    x = pd.DataFrame(rng.normal(size=(len(folds), len(cols))), columns=cols)
    x.iloc[:, 0] += y  # some signal
    prim = np.ones(len(folds), bool)
    return x, y, prim, folds


def test_tuning_refuses_outer_rows():
    x, y, prim, folds = _toy_gb()
    with pytest.raises(AssertionError, match="outer fold"):
        d8r.tune_gbp(x, y, prim, folds, np.arange(len(y)), outer=1, seed=paths.SEED + 10)


def test_tuning_ignores_outer_fold_values(monkeypatch):
    """Tuning on the training rows of outer split 1 gives the same choice and scores whatever the outer rows hold."""
    small = d8r.grid()[:2]
    monkeypatch.setattr(d8r, "grid", lambda: small)
    x, y, prim, folds = _toy_gb()
    tr = np.flatnonzero(folds != 1)
    a = d8r.tune_gbp(x, y, prim, folds, tr, outer=1, seed=paths.SEED + 10)
    x2, y2 = x.copy(), y.copy()
    x2.loc[folds == 1] = 1e6
    y2[folds == 1] = 0
    b = d8r.tune_gbp(x2, y2, prim, folds, tr, outer=1, seed=paths.SEED + 10)
    assert a[0] == b[0]
    assert [r["inner_macro_f1"] for r in a[1]] == [r["inner_macro_f1"] for r in b[1]]
    assert all(r["inner_folds"] == [2, 3, 4] and r["outer_fold"] == 1 for r in a[1])


def test_tuning_scores_primary_rows_only(monkeypatch):
    small = d8r.grid()[:1]
    monkeypatch.setattr(d8r, "grid", lambda: small)
    x, y, prim, folds = _toy_gb()
    tr = np.flatnonzero(folds != 4)
    a = d8r.tune_gbp(x, y, prim, folds, tr, outer=4, seed=paths.SEED + 10)
    prim2 = prim.copy()
    prim2[(folds == 1) & (y == 0)] = False
    b = d8r.tune_gbp(x, y, prim2, folds, tr, outer=4, seed=paths.SEED + 10)
    assert a[1][0]["inner_macro_f1"] != b[1][0]["inner_macro_f1"]


def test_tie_rule_prefers_earliest(monkeypatch):
    monkeypatch.setattr(d8r, "grid", lambda: [{"learning_rate": 0.05, "max_iter": 5, "max_leaf_nodes": 7,
                                               "min_samples_leaf": 5, "l2_regularization": 1.0}] * 3)
    x, y, prim, folds = _toy_gb()
    gi, _ = d8r.tune_gbp(x, y, prim, folds, np.flatnonzero(folds != 2), outer=2, seed=paths.SEED + 10)
    assert gi == 0


def test_grid_is_detector_default_grid():
    g = d8r.grid()
    assert len(g) == 8
    assert [(e["max_leaf_nodes"], e["max_iter"], e["learning_rate"]) for e in g][:2] == [(7, 100, 0.05), (7, 100, 0.1)]
    assert {e["min_samples_leaf"] for e in g} == {20} and {e["l2_regularization"] for e in g} == {1.0}


def test_proba3_absent_class_zero():
    from sklearn.ensemble import HistGradientBoostingClassifier

    x = np.random.default_rng(0).normal(size=(20, 2))
    y = np.array([0, 2] * 10)
    clf = HistGradientBoostingClassifier(max_iter=5).fit(x, y)
    p = d8r.proba3(clf, x)
    assert p.shape == (20, 3) and np.all(p[:, 1] == 0)
    assert np.allclose(p.sum(1), 1)


# ------------------------------------------------------------------------------------ circularity


def test_phys_allow_list_and_deny_list():
    cols = d8r.phys_columns()
    assert len(cols) == 250
    d8r.assert_phys_inputs(cols)
    with pytest.raises(AssertionError, match="allow-list"):
        d8r.assert_phys_inputs([*cols[:3], "reg_power_kw__med"])
    with pytest.raises((AssertionError, CircularityError)):
        d8r.assert_phys_inputs(["capacity__med"])


def test_summaries_keep_missing_and_yoy_sign():
    months = pd.date_range(d8r.MONTH_START, d8r.MONTH_END, freq="MS")
    t = len(months)
    a = np.full((3, t), np.nan)
    a[0] = np.arange(t, dtype=float)
    a[1, 5] = 1.0
    a[1, 17] = -4.0  # one valid yoy pair: -5
    s = d8r.summarise_series(a, months)
    assert np.isnan(s["med"][2]) and np.isnan(s["yoy_maxabs"][2])  # all missing stays missing
    assert s["yoy_maxabs"][0] == 12.0
    assert s["yoy_maxabs"][1] == -5.0
    assert s["med_last12"][0] == np.median(np.arange(t)[months >= pd.Timestamp(d8r.LAST12_START)])
    assert np.isnan(s["med_last12"][1])


# -------------------------------------------------------------------------------------- bootstrap


def test_block_bootstrap_matches_resampling():
    rng = np.random.default_rng(1)
    n = 60
    groups = rng.integers(0, 15, size=n).astype(str)
    y = np.tile(np.arange(3), n // 3)
    p = rng.dirichlet(np.ones(3), size=n)
    w, gidx = d8r.block_weights(groups, 50, 7)
    nb = w.shape[1]
    fast = d8r.macro_f1_cm(w @ d8r.block_confusion(y, p.argmax(1), gidx, nb))
    members = [np.flatnonzero(gidx == j) for j in range(nb)]
    for b in range(50):
        idx = np.concatenate([np.repeat(members[j], int(w[b, j])) for j in range(nb)])
        assert np.isclose(fast[b], fast_metrics(y[idx], p[idx])["macro_f1"])
    assert np.all(w.sum(1) == nb)


def test_paired_draws_same_for_both_arms():
    rng = np.random.default_rng(2)
    n = 45
    groups = rng.integers(0, 9, size=n)
    y = np.tile(np.arange(3), n // 3)
    p = rng.dirichlet(np.ones(3), size=n)
    w, gidx = d8r.block_weights(groups, 30, 3)
    d = d8r.arm_boot(w, y, gidx, w.shape[1], [p]) - d8r.arm_boot(w, y, gidx, w.shape[1], [p])
    assert np.all(d == 0)


def test_decision_rule():
    assert d8r.decide(0.01, 0.2, 0.002, 0.01) == "transformer better"
    assert d8r.decide(0.003, 0.2, 0.002, 0.01) == "inconclusive"  # bound within 2 MCSE of 0
    assert d8r.decide(-0.2, -0.02, 0.01, 0.005) == "GB better"
    assert d8r.decide(-0.05, 0.05, 0.01, 0.01) == "inconclusive"
    assert d8r.overall(["transformer better", "inconclusive"]).startswith("no pooled")
    assert d8r.overall(["GB better", "GB better"]) == "GB better"


def test_plan_section_frozen():
    if not d8r.FREEZE.exists():
        pytest.skip("no freeze record")
    d8r.check_freeze()
    text = d8r.section_text()
    assert "10, 11, 12, 13, 14" in text and "B = 10,000" in text
