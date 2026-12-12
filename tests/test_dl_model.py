import numpy as np
import pandas as pd
import pytest
import torch

from bo.dl.model import ModelConfig, SiteTransformer, count_parameters
from bo.dl.train import (
    MonthStackDataset,
    assert_inputs_allowed,
    cv_splits,
    gb_feature_names,
    metric_row,
)

CFG = ModelConfig(n_months=6, widths=(8, 8, 16, 16), d_model=16, n_heads=2, n_layers=1, ff_dim=32)


def _batch(b=3, t=6, hw=8, seed=0):
    g = torch.Generator().manual_seed(seed)
    x = torch.randn(b, t, 10, hw, hw, generator=g)
    valid = torch.ones(b, t, dtype=torch.bool)
    return x, valid


def test_forward_shapes_and_size():
    torch.manual_seed(0)
    m = SiteTransformer(CFG).eval()
    x, v = _batch()
    out = m(x, v)
    assert out.shape == (3, 3)
    assert count_parameters(SiteTransformer()) < 1_000_000


def test_all_missing_months_are_ignored_and_finite():
    torch.manual_seed(0)
    m = SiteTransformer(CFG).eval()
    x, v = _batch()
    v[0] = False  # site 0: no valid month at all
    v[1, 2:] = False  # site 1: only two valid months
    out = m(x, v)
    assert torch.isfinite(out).all()
    # values in masked months must not change the output
    x2 = x.clone()
    x2[1, 2:] = 1e3 * torch.randn_like(x2[1, 2:])
    x2[0] = -7.0
    assert torch.allclose(out, m(x2, v), atol=1e-5)


def test_deterministic_on_cpu_with_seed():
    outs = []
    for _ in range(2):
        torch.manual_seed(123)
        m = SiteTransformer(CFG).eval()
        outs.append(m(*_batch()))
    assert torch.equal(outs[0], outs[1])


def _table():
    return pd.DataFrame({
        "queue_id": [f"q{i}" for i in range(12)],
        "fold": [1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4],
        "role": ["development"] * 12,
        "target": [0, 1, 2] * 4,
    })


def test_cv_splits_cover_dev_folds_and_never_fold0():
    t = _table()
    splits = list(cv_splits(t))
    assert [k for k, _, _ in splits] == [1, 2, 3, 4]
    for k, tr, va in splits:
        assert set(t.fold.iloc[va]) == {k}
        assert k not in set(t.fold.iloc[tr]) and 0 not in set(t.fold.iloc[tr])
        assert len(set(tr) & set(va)) == 0
    # selecting one validation fold still trains on the other three
    (_, tr1, _), = list(cv_splits(t, folds=(1,)))
    assert set(t.fold.iloc[tr1]) == {2, 3, 4}


def test_cv_splits_refuse_fold0():
    t = _table()
    t.loc[0, "fold"] = 0
    with pytest.raises(ValueError):
        list(cv_splits(t))
    t2 = _table()
    t2.loc[0, "role"] = "test"
    with pytest.raises(ValueError):
        list(cv_splits(t2))
    with pytest.raises(ValueError):
        list(cv_splits(_table(), folds=(0,)))


def test_dataset_masks_missing_and_augments_consistently():
    x = np.ones((1, 3, 8, 4, 4), dtype=np.float16)
    mask = np.ones((1, 3, 2, 4, 4), dtype=np.uint8)
    mask[0, 1] = 0  # month 1 fully missing
    mask[0, 2, 0] = 0  # month 2: Sentinel-2 missing only
    ds = MonthStackDataset(x, mask, [0], [1], np.zeros(8), np.ones(8))
    arr, valid, y = ds[0]
    assert arr.shape == (3, 10, 4, 4) and int(y) == 1
    assert valid.tolist() == [True, False, True]
    assert (arr[1] == 0).all() and (arr[2, :6] == 0).all() and (arr[2, 6:8] == 1).all()
    ds_aug = MonthStackDataset(x, mask, [0], [1], np.zeros(8), np.ones(8), augment=True, month_dropout=0.0)
    a1, _, _ = ds_aug[0]
    a2, _, _ = ds_aug[0]
    assert torch.equal(a1, a2)  # seeded per (seed, epoch, site)


def test_circularity_guard():
    assert_inputs_allowed(["x", "mask"] + gb_feature_names())
    for bad in ["reg_size_class", "commissioning_date", "capacity_mw", "x_status"]:
        with pytest.raises(AssertionError):
            assert_inputs_allowed([bad])


def test_metric_row_perfect():
    y = np.array([0, 1, 2, 2])
    p = np.eye(3)[y]
    r = metric_row(y, p)
    assert r["accuracy"] == 1.0 and r["macro_f1"] == 1.0 and r["recall_battery"] == 1.0
