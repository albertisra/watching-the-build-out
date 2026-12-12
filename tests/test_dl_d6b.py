"""Tests for D6b: pool exclusion guard, per-split pretraining corpus, shard format checks, clipping and the
fine-tuning schedules (src/bo/dl/d6b.py, src/bo/dl/train.py)."""

import numpy as np
import pandas as pd
import pytest
import torch

from bo.dl import d6b
from bo.dl.model import ModelConfig, SiteTransformer
from bo.dl.pool_ee import footprint_blocks, to_3035
from bo.dl.train import (
    ENCODER_LR_FACTOR,
    MonthStackDataset,
    TrainConfig,
    drop_encoder_grads,
    make_optimizer,
)

CFG = ModelConfig(n_months=12, widths=(8, 8, 16, 16), d_model=16, n_heads=2, n_layers=1, ff_dim=32, dropout=0.0)
LON, LAT = 11.5, 49.0  # a point in Germany (synthetic pool site)


def _pool(lons, lats, ids=None):
    return pd.DataFrame({"pool_id": ids or [f"P{i}" for i in range(len(lons))], "lon": lons, "lat": lats})


def _far_xy():
    x, y = to_3035(np.array([6.0]), np.array([54.0]))
    return np.column_stack([x, y])


def test_pool_guard_passes_clean_site():
    r = d6b.pool_guard(_pool([LON], [LAT]), (set(), _far_xy(), _far_xy()))
    assert not r.to_numpy().any()


def test_pool_guard_raises_on_fold0_block():
    blocks = footprint_blocks(LON, LAT)
    with pytest.raises(AssertionError, match="fold-0"):
        d6b.pool_guard(_pool([LON], [LAT]), (blocks, _far_xy(), _far_xy()))


@pytest.mark.parametrize("which", ["fold0", "queue"])
def test_pool_guard_raises_within_2km(which):
    x, y = to_3035(np.array([LON]), np.array([LAT]))
    near = np.column_stack([x + 1500.0, y])  # 1.5 km away
    excl = (set(), near, _far_xy()) if which == "fold0" else (set(), _far_xy(), near)
    with pytest.raises(AssertionError, match="2 km"):
        d6b.pool_guard(_pool([LON], [LAT]), excl)
    far = np.column_stack([x + 2500.0, y])  # 2.5 km away passes
    excl = (set(), far, _far_xy()) if which == "fold0" else (set(), _far_xy(), far)
    d6b.pool_guard(_pool([LON], [LAT]), excl)


def test_pool_guard_raises_on_queue_ids():
    with pytest.raises(AssertionError, match="queue ids"):
        d6b.pool_guard(_pool([LON], [LAT], ["L0001"]), (set(), _far_xy(), _far_xy()))


def _table(folds):
    return pd.DataFrame({"queue_id": [f"q{i}" for i in range(len(folds))], "fold": folds,
                         "role": ["development"] * len(folds), "target": [i % 3 for i in range(len(folds))]})


BLOCKS = pd.DataFrame({"block_id": ["b0", "b1", "b2", "b3", "b4"], "fold": [0, 1, 2, 3, 4]})


def test_split_pool_rows_drops_validation_and_fold0_blocks():
    pool_blocks = [{"b1"}, {"b2"}, {"b2", "b1"}, {"b0"}, {"b3", "bX"}]
    keep = d6b.split_pool_rows(pool_blocks, _table([1, 2]), 1, BLOCKS)
    assert keep.tolist() == [False, True, False, False, True]


def test_corpus_rows_training_folds_plus_kept_pool_only():
    t = _table([1, 2, 3, 4] * 3)
    n_dev = len(t)
    pool = pd.DataFrame({"blocks": ["b1", "b2", "b3;b1", "b4"]})
    tr = np.flatnonzero(t.fold != 1)
    idx = d6b.corpus_rows(t, pool, n_dev, 1, tr, BLOCKS)
    assert set(idx[idx < n_dev]) == set(tr)
    assert (t.fold.to_numpy()[idx[idx < n_dev]] != 1).all()
    assert list(idx[idx >= n_dev] - n_dev) == [1, 3]
    with pytest.raises(ValueError, match="validation fold"):
        d6b.corpus_rows(t, pool, n_dev, 1, np.arange(n_dev), BLOCKS)
    t0 = _table([0, 2, 3, 4] * 3)
    with pytest.raises(ValueError, match="fold 0"):
        d6b.corpus_rows(t0, pool, n_dev, 1, np.flatnonzero(t0.fold != 1), BLOCKS)
    with pytest.raises(ValueError, match="development rows"):
        d6b.corpus_rows(t, pool, n_dev, 1, np.array([0, n_dev + 1]), BLOCKS)


def _write_shard(path, months, x=None, mask=None, source="earthengine"):
    t = len(months)
    x = np.zeros((t, 8, 32, 32), np.float16) if x is None else x
    mask = np.zeros((t, 2, 32, 32), np.uint8) if mask is None else mask
    np.savez(path, x=x, mask=mask, months=np.array(months), source=np.array(source))


def test_load_pool_checks_layout(tmp_path, monkeypatch):
    import bo.dl.pool_ee as pe

    monkeypatch.setattr(pe, "POOL_DIR", tmp_path)
    months = np.array([f"2017-{m:02d}" for m in range(1, 4)])
    mask = np.ones((3, 2, 32, 32), np.uint8)
    x = np.ones((3, 8, 32, 32), np.float16)
    _write_shard(tmp_path / "P0.npz", months, x, mask)
    have, xs, ms = d6b.load_pool(_pool([LON, LON], [LAT, LAT]), months)  # P1 missing: skipped
    assert list(have.pool_id) == ["P0"] and xs.shape == (1, 3, 8, 32, 32) and ms.dtype == np.uint8
    out_x, out_m = np.zeros((3, 3, 8, 32, 32), np.float16), np.zeros((3, 3, 2, 32, 32), np.uint8)
    d6b.load_pool(_pool([LON], [LAT]), months, out_x, out_m, offset=2)
    assert out_x[2].min() == 1 and out_x[:2].max() == 0
    _write_shard(tmp_path / "P0.npz", months[::-1], x, mask)
    with pytest.raises(ValueError, match="month axis"):
        d6b.load_pool(_pool([LON], [LAT]), months)
    _write_shard(tmp_path / "P0.npz", months, x, mask, source="sentinelhub")
    with pytest.raises(ValueError, match="source"):
        d6b.load_pool(_pool([LON], [LAT]), months)
    bad = mask.copy()
    bad[0, 1] = 0  # S1 invalid but x holds S1 values there
    _write_shard(tmp_path / "P0.npz", months, x, bad)
    with pytest.raises(ValueError, match="mask is 0"):
        d6b.load_pool(_pool([LON], [LAT]), months)
    _write_shard(tmp_path / "P0.npz", months, np.zeros((3, 8, 16, 16), np.float16), mask[..., :16, :16])
    with pytest.raises(ValueError, match="layout"):
        d6b.load_pool(_pool([LON], [LAT]), months)


def test_clip_in_finetune_dataset():
    x = np.full((1, 2, 8, 4, 4), 100.0, np.float16)
    m = np.ones((1, 2, 2, 4, 4), np.uint8)
    mean, std = np.zeros(8), np.ones(8)
    xb, _, _ = MonthStackDataset(x, m, [0], [0], mean, std, clip=6.0)[0]
    assert float(xb[:, :8].max()) == 6.0
    xb, _, _ = MonthStackDataset(x, m, [0], [0], mean, std)[0]
    assert float(xb[:, :8].max()) == 100.0


def test_default_schedule_is_single_group_and_low_lr_groups():
    model = SiteTransformer(CFG)
    tcfg = TrainConfig()
    opt = make_optimizer(model, tcfg, "default")
    assert len(opt.param_groups) == 1 and opt.param_groups[0]["lr"] == tcfg.lr
    opt = make_optimizer(model, tcfg, "low_encoder_lr")
    lrs = {g["name"]: g["lr"] for g in opt.param_groups}
    assert lrs == {"encoder": pytest.approx(tcfg.lr * ENCODER_LR_FACTOR), "head": tcfg.lr}
    n_all = sum(1 for _ in model.parameters())
    assert sum(len(g["params"]) for g in opt.param_groups) == n_all
    with pytest.raises(ValueError):
        make_optimizer(model, tcfg, "nope")


def test_drop_encoder_grads_freezes_encoder_only():
    torch.manual_seed(0)
    model = SiteTransformer(CFG)
    opt = make_optimizer(model, TrainConfig(), "head_then_unfreeze")
    before = {n: p.detach().clone() for n, p in model.named_parameters()}
    x = torch.randn(2, 12, 10, 16, 16)
    v = torch.ones(2, 12, dtype=torch.bool)
    loss = model(x, v).sum()
    opt.zero_grad()
    loss.backward()
    drop_encoder_grads(model)
    opt.step()
    for n, p in model.named_parameters():
        if n.startswith("head."):
            assert not torch.equal(p, before[n]), n
        else:
            assert torch.equal(p, before[n]), n  # no gradient step and no weight decay


def test_schedule_from_inner_uses_inner_losses_of_the_fraction(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(d6b, "PARTS", tmp_path)
    for r, losses in enumerate(({"default": 1.0, "low_encoder_lr": 0.8}, {"default": 0.9, "low_encoder_lr": 0.95})):
        info = {"candidates": {s: {"inner_val_loss": v} for s, v in losses.items()}}
        (tmp_path / f"pool_pretrained_f025_r{r}_split1.json").write_text(json.dumps(info))
    (tmp_path / "pool_pretrained_f100_r0_split1.json").write_text(
        json.dumps({"candidates": {"default": {"inner_val_loss": 0.1}}}))
    assert d6b.schedule_from_inner("pool_pretrained", 0.25) == "low_encoder_lr"
    with pytest.raises(FileNotFoundError):
        d6b.schedule_from_inner("d6_pretrained", 0.25)
