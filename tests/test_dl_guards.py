"""Leakage and circularity tests of the deep learning track (review D5-4, D5-6; review D8 M5)."""

import numpy as np
import pandas as pd
import pytest
import torch

import bo.dl.guards as G
import bo.dl.train as T
from bo import paths
from bo.dl.d8 import boot_draws
from bo.dl.model import ModelConfig
from bo.dl.shortcut import GB_ARMS, draws, family_columns, mask_features
from bo.models.guards import LeakageError
from bo.timeline.guard import CircularityError

CFG = ModelConfig(n_months=4, widths=(8, 8), d_model=16, n_heads=2, n_layers=1, ff_dim=32)


def _arrays(n=12, t=4, hw=8, seed=0):
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 1, (n, t, 8, hw, hw)).astype(np.float16)
    mask = (rng.random((n, t, 2, hw, hw)) > 0.2).astype(np.uint8)
    x[:, :, :6][~np.repeat(mask[:, :, :1], 6, axis=2).astype(bool)] = 0
    x[:, :, 6:][~np.repeat(mask[:, :, 1:], 2, axis=2).astype(bool)] = 0
    y = np.arange(n) % 3
    return x, mask, y


# ------------------------------------------------------------------------- normalisation (protocol 5.4.2)


def test_channel_stats_unchanged_when_held_out_tensors_are_perturbed():
    """`_fit` computes the statistics from the training rows only: perturbing every held-out value and mask leaves
    them bit-identical."""
    x, mask, y = _arrays()
    tr, va = np.arange(8), np.arange(8, 12)
    tc = T.TrainConfig(batch_size=4, max_epochs=1)
    _, m1, s1, _, _ = T._fit(x, mask, y, tr, None, CFG, tc, torch.device("cpu"), n_epochs=1)
    x2, mask2 = x.copy(), mask.copy()
    x2[va] = 1000.0
    mask2[va] = 1 - mask2[va]
    _, m2, s2, _, _ = T._fit(x2, mask2, y, tr, None, CFG, tc, torch.device("cpu"), n_epochs=1)
    np.testing.assert_array_equal(m1, m2)
    np.testing.assert_array_equal(s1, s2)
    # and the statistics do move if a training row is perturbed (the test can fail)
    x3 = x.copy()
    x3[tr[0]] = 1000.0
    _, m3, _, _, _ = T._fit(x3, mask, y, tr, None, CFG, tc, torch.device("cpu"), n_epochs=1)
    assert not np.array_equal(m1, m3)


# ------------------------------------------------------------------------------ bootstrap grouping, pairing


def _toy_predictions(n=60, seed=1):
    rng = np.random.default_rng(seed)
    y = rng.integers(0, 3, n)
    pa = rng.dirichlet(np.ones(3), n)
    pb = rng.dirichlet(np.ones(3), n)
    groups = np.repeat(np.arange(n // 5), 5)
    return y, pa, pb, groups


def test_bootstrap_draws_resample_whole_groups():
    _, _, _, groups = _toy_predictions()
    for d in (boot_draws(groups, n_boot=50), draws(groups, n_boot=50)):
        for idx in d:
            counts = pd.Series(groups[idx]).value_counts()
            sizes = pd.Series(groups).value_counts()
            assert (counts % sizes.loc[counts.index] == 0).all()  # every drawn group enters with all its members
            assert len(idx) == len(groups) or len(idx) % 5 == 0


def test_bootstrap_single_group_is_degenerate():
    y, pa, _, _ = _toy_predictions()
    one = np.zeros(len(y), dtype=int)
    lo, hi = T.bootstrap_ci(y, pa, one, n_boot=20)["macro_f1"]
    point = T.metric_row(y, pa)["macro_f1"]
    assert lo == pytest.approx(point) and hi == pytest.approx(point)


def test_paired_difference_uses_the_same_draws_for_both_arms():
    y, pa, pb, groups = _toy_predictions()
    assert T.paired_diff_ci(y, pa, pa, groups, n_boot=200) == (0.0, 0.0)
    # independent re-implementation with the same generator: identical draws for both arms
    rng = np.random.default_rng(paths.SEED)
    ug = np.unique(groups)
    members = [np.flatnonzero(groups == g) for g in ug]
    d = []
    for _ in range(200):
        idx = np.concatenate([members[j] for j in rng.integers(len(ug), size=len(ug))])
        d.append(T.metric_row(y[idx], pa[idx])["macro_f1"] - T.metric_row(y[idx], pb[idx])["macro_f1"])
    lo, hi = T.paired_diff_ci(y, pa, pb, groups, n_boot=200)
    assert lo == pytest.approx(np.percentile(d, 2.5)) and hi == pytest.approx(np.percentile(d, 97.5))


# ------------------------------------------------------------------------------- shared deny-list (2.2.3)


@pytest.mark.parametrize("col", ["reg_size_class", "mastr_id", "inbetriebnahme", "power_kw", "usable_kwh",
                                 "registry_status", "commissioning_date", "capacity_mw"])
def test_shared_deny_list_refuses_registry_columns(col):
    with pytest.raises(CircularityError):
        G.assert_no_registry_columns(["x", col])


def test_deny_list_passes_the_actual_model_inputs():
    G.assert_no_registry_columns(T.gb_feature_names(), "gb")
    G.assert_no_registry_columns(("x", "mask"), "arrays")
    t = pd.DataFrame({"queue_id": ["a"], "fold": [1], "block_id": ["b"], "role": ["development"], "target": [0],
                      "reg_size_class": ["1-5"], "stratum": ["positive"]})
    assert list(G.model_frame(t).columns) == list(G.MODEL_FRAME_COLUMNS)
    with pytest.raises(CircularityError):
        G.assert_no_registry_columns(t)  # the full table would be refused; only model_frame reaches a model


# -------------------------------------------------------------------------- fold 0 and excluded sites


def _blocks():
    return pd.DataFrame({
        "queue_id": ["L1-0001", "L1-0002", "L1-0003", "L1-0004", "L1-0005"],
        "site_id": ["s1", "s2", "s3", "s4", "s5"],
        "cluster_id": ["c1", "c2", "c3", "c4", "c5"],
        "block_id": ["b0", "b1", "b2", "b3", "b4"],
        "fold": [0, 1, 2, 3, 4],
        "role": ["test"] + ["development"] * 4,
    })


def test_dev_table_guard_refuses_fold0_and_excluded_sites():
    b = _blocks()
    dev = b[b.fold > 0]
    G.assert_dev_table(dev, b)  # passes
    with pytest.raises(LeakageError):
        G.assert_dev_table(b, b)  # fold 0 row
    with pytest.raises(LeakageError):
        G.assert_dev_table(pd.concat([dev, dev.iloc[:1]]), b)  # duplicated site
    shared = b.copy()
    shared.loc[1, "block_id"] = "b0"  # development site in a fold-0 block
    with pytest.raises(LeakageError):
        G.assert_dev_table(dev.assign(block_id=shared.block_id[1:].to_numpy()), shared)
    clus = b.copy()
    clus.loc[2, "cluster_id"] = "c1"  # cluster shared with fold 0 (and in two folds)
    with pytest.raises(LeakageError):
        G.assert_dev_table(dev, clus)
    wrong = dev.copy()
    wrong.loc[wrong.index[0], "fold"] = 2
    with pytest.raises(LeakageError):
        G.assert_dev_table(wrong, b)


def _site_table(blocks):
    t = blocks[["queue_id", "block_id", "fold", "role"]].copy()
    t["stratum"], t["technology"], t["reg_size_class"], t["reg_colocated"] = "positive", "battery", "1-5", False
    t["target"] = 2
    return t


def test_load_dev_drops_fold0_before_arrays_are_returned(tmp_path, monkeypatch):
    b = _blocks()
    n = len(b)
    x = np.zeros((n, 2, 8, 4, 4), np.float16)
    mask = np.ones((n, 2, 2, 4, 4), np.uint8)
    for i, f in enumerate(b.fold):
        x[i] = 100 + f  # value encodes the fold
    cfg = T.CacheConfig(store="toy", crop=4)
    np.savez(tmp_path / f"{cfg.name}.npz", x=x, mask=mask, queue_id=b.queue_id.to_numpy().astype(str),
             months=np.array(["2017-01", "2017-02"]))
    b.to_parquet(tmp_path / "blocks.parquet")
    monkeypatch.setattr(T, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(T, "site_table", lambda: _site_table(b))
    monkeypatch.setattr(G, "BLOCKS", tmp_path / "blocks.parquet")
    xs, _ms, table, _months = T.load_dev(cfg)
    assert set(table.fold) == {1, 2, 3, 4} and "L1-0001" not in set(table.queue_id)
    assert not (xs == 100).any()  # no fold-0 value survives
    np.testing.assert_array_equal(xs[:, 0, 0, 0, 0].astype(int), 100 + table.fold.to_numpy())


def test_load_dev_refuses_a_site_table_with_excluded_sites(tmp_path, monkeypatch):
    b = _blocks()
    bad = b.copy()
    bad.loc[1, "block_id"] = "b0"  # a development site shares the fold-0 block
    cfg = T.CacheConfig(store="toy", crop=4)
    np.savez(tmp_path / f"{cfg.name}.npz", x=np.zeros((5, 1, 8, 4, 4), np.float16),
             mask=np.ones((5, 1, 2, 4, 4), np.uint8), queue_id=b.queue_id.to_numpy().astype(str), months=np.array(["2017-01"]))
    bad.to_parquet(tmp_path / "blocks.parquet")
    monkeypatch.setattr(T, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(T, "site_table", lambda: _site_table(bad))
    monkeypatch.setattr(G, "BLOCKS", tmp_path / "blocks.parquet")
    with pytest.raises(LeakageError):
        T.load_dev(cfg)


@pytest.mark.skipif(not (paths.PROCESSED / "splits" / "blocks_v1.parquet").exists(), reason="no split table")
def test_real_split_table_passes_the_dev_guard():
    """On the project's own tables: the development rows the loader keeps pass the shared guard and are exactly
    the development folds (fold 0 compared by id only, no array read)."""
    from bo.dl.data import site_table

    t = site_table()
    dev = t[t["fold"].isin(T.DEV_FOLDS)]
    G.assert_dev_table(dev)
    G.model_frame(dev)
    b = pd.read_parquet(G.BLOCKS)
    assert set(dev.queue_id).isdisjoint(set(b.loc[b.fold == 0, "queue_id"]))


# ------------------------------------------------------------------------------- shortcut probe pieces


def test_input_views():
    x, mask, y = _arrays(n=2)
    mean, std = np.zeros(8, np.float32), np.ones(8, np.float32)
    mask[0, 1] = 0  # site 0: month 1 fully missing
    full = T.MonthStackDataset(x, mask, [0], y[:1], mean, std)[0]
    default = T.MonthStackDataset(x, mask, [0], y[:1], mean, std, view="full")[0]
    assert all(torch.equal(a, b) for a, b in zip(full, default, strict=True))
    mo = T.MonthStackDataset(x, mask, [0], y[:1], mean, std, view="mask_only")[0]
    assert (mo[0][:, :8] == 0).all() and torch.equal(mo[0][:, 8:], full[0][:, 8:]) and torch.equal(mo[1], full[1])
    assert not bool(mo[1][1])  # missing month stays missing
    vo = T.MonthStackDataset(x, mask, [0], y[:1], mean, std, view="values_only")[0]
    assert (vo[0][:, 8:] == 1).all() and bool(vo[1].all()) and torch.equal(vo[0][:, :8], full[0][:, :8])
    with pytest.raises(ValueError):
        T.MonthStackDataset(x, mask, [0], y[:1], mean, std, view="other")


@pytest.mark.filterwarnings("ignore::RuntimeWarning")
def test_mask_features_use_masks_only():
    _x, mask, _ = _arrays(n=3)
    months = np.array(["2017-01", "2017-02", "2018-01", "2018-02"])
    f = mask_features(mask, months)
    assert len(f) == 3 and f["s2_valid_share_2017"].notna().all()
    assert (f["s2_valid_months"] <= 4).all()
    G.assert_no_registry_columns(f.add_prefix("mask_"), "cue frame")
    frame = pd.DataFrame(columns=["mask_a", "acq_b", "qc_c", "loc_d"])
    assert family_columns(frame, GB_ARMS["gb_all_trivial"]) == ["mask_a", "acq_b", "loc_d"]
    assert "qc_c" in family_columns(frame, GB_ARMS["gb_all_cues"])
