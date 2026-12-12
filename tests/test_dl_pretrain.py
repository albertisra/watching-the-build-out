"""Tests for the D6 masked pretraining objective and weight transfer (src/bo/dl/pretrain.py, d6.py)."""

import numpy as np
import pandas as pd
import pytest
import torch

from bo.dl.d6 import fast_metrics, subsample
from bo.dl.model import ModelConfig, SiteTransformer
from bo.dl.pretrain import (
    MaskedPretrainer,
    PretrainConfig,
    choose_hidden_months,
    choose_sensor_drops,
    encoder_state,
    load_pretrained,
    make_pretrain_item,
    masked_recon_loss,
    pretrain_split,
)
from bo.dl.train import cv_splits, metric_row

CFG = ModelConfig(n_months=12, widths=(8, 8, 16, 16), d_model=16, n_heads=2, n_layers=1, ff_dim=32, dropout=0.0)
HW = 16


def _site(t=12, seed=0, missing_months=(2, 5, 6), s1_missing=(8,)):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(t, 8, HW, HW)).astype(np.float16)
    m = np.ones((t, 2, HW, HW), dtype=np.uint8)
    for mm in missing_months:
        m[mm] = 0
        x[mm] = 0
    for mm in s1_missing:
        m[mm, 1] = 0
        x[mm, 6:] = 0
    m[3, 0, :4, :4] = 0  # partial cloud in month 3
    x[3, :6, :4, :4] = 0
    return x, m


def test_hidden_months_only_valid_and_never_all():
    rng = np.random.default_rng(1)
    valid = np.array([1, 0, 1, 1, 0, 0, 1, 1, 1, 0], bool)
    for _ in range(500):
        h = choose_hidden_months(valid, 0.4, rng)
        assert not (h & ~valid).any()
        assert 1 <= h.sum() < valid.sum()
    assert not choose_hidden_months(np.array([0, 1, 0], bool), 0.9, rng).any()  # one valid month: nothing hidden


def test_sensor_drops_only_where_both_sensors_valid_and_visible():
    rng = np.random.default_rng(2)
    gv = np.array([[1, 1], [1, 0], [0, 1], [1, 1], [0, 0]], bool)
    hidden = np.array([0, 0, 0, 1, 0], bool)
    for _ in range(300):
        d = choose_sensor_drops(gv, hidden, 0.9, rng)
        assert not d[1:].any()  # month 0 is the only visible month with both sensors
        assert d.sum(axis=1).max() <= 1


def test_item_never_scores_missing_pixels_and_hides_inputs():
    x, m = _site()
    mean, std = np.zeros(8, np.float32)[:, None, None], np.ones(8, np.float32)[:, None, None]
    cfg = PretrainConfig(mask_ratio=0.5, sensor_drop=0.5)
    for s in range(50):
        inp, _target, pix, valid, hidden = make_pretrain_item(x, m, mean, std, cfg, np.random.default_rng(s), False)
        assert not (hidden & ~valid).any()
        assert not valid[[2, 5, 6]].any()
        # scored pixels are observed-valid: S2 channels need the S2 mask, S1 channels the S1 mask
        assert not (pix[:, :6] & (torch.from_numpy(m[:, 0:1]) == 0)).any()
        assert not (pix[:, 6:] & (torch.from_numpy(m[:, 1:2]) == 0)).any()
        assert not pix[[2, 5, 6]].any()
        # the encoder input of hidden months is all zero (values and validity channels)
        assert (inp[hidden] == 0).all()
        # every scored pixel lies in a hidden month or a dropped group, whose input is zeroed
        assert (inp[:, :8][pix] == 0).all()


def test_augmented_item_keeps_pixels_aligned():
    x, m = _site()
    mean, std = np.zeros(8, np.float32)[:, None, None], np.ones(8, np.float32)[:, None, None]
    _inp, _target, pix, _valid, hidden = make_pretrain_item(x, m, mean, std, PretrainConfig(), np.random.default_rng(3))
    # the partial cloud corner of month 3 must stay unscored wherever the rotation put it
    if hidden[3]:
        assert pix[3, 0].sum() == HW * HW - 16


def test_loss_ignores_unselected_pixels():
    torch.manual_seed(0)
    pred = torch.randn(4, 8, HW, HW, requires_grad=True)
    target = torch.randn(4, 8, HW, HW)
    pix = torch.zeros(4, 8, HW, HW, dtype=torch.bool)
    pix[0, :, :5, :5] = True
    base = masked_recon_loss(pred, target, pix)
    target2 = target.clone()
    target2[~pix] = 1e6  # arbitrary values at missing pixels change nothing
    assert torch.allclose(base, masked_recon_loss(pred, target2, pix))
    base.backward()
    assert (pred.grad[~pix] == 0).all()
    assert masked_recon_loss(pred, target, torch.zeros_like(pix)).item() == 0.0


def test_pretrainer_ignores_hidden_and_missing_month_content():
    torch.manual_seed(0)
    model = MaskedPretrainer(CFG, HW).eval()
    x = torch.randn(2, 12, 10, HW, HW)
    valid = torch.ones(2, 12, dtype=torch.bool)
    valid[0, 4] = False
    hidden = torch.zeros(2, 12, dtype=torch.bool)
    hidden[:, 1] = True
    tm = hidden.clone()
    out = model(x, valid, hidden, tm)
    assert out.shape == (2, 8, HW, HW)
    x2 = x.clone()
    x2[:, 1] = 99.0  # hidden content
    x2[0, 4] = -99.0  # missing content
    assert torch.allclose(out, model(x2, valid, hidden, tm), atol=1e-5)


def test_weight_transfer_keys_match():
    torch.manual_seed(0)
    pre = MaskedPretrainer(CFG, HW)
    state = encoder_state(pre)
    assert not any(k.startswith("head.") for k in state)
    clf = SiteTransformer(CFG)
    expected = {k for k in clf.state_dict() if not k.startswith("head.")}
    assert set(state) == expected
    load_pretrained(clf, state)
    for k, v in state.items():
        assert torch.equal(clf.state_dict()[k], v)
    with pytest.raises(KeyError):
        load_pretrained(SiteTransformer(CFG), {**state, "bogus.weight": torch.zeros(1)})
    with pytest.raises(KeyError):
        load_pretrained(SiteTransformer(CFG), {k: v for k, v in state.items() if not k.startswith("encoder.")})


def _table(folds):
    return pd.DataFrame({"queue_id": [f"q{i}" for i in range(len(folds))], "fold": folds,
                         "role": ["test" if f == 0 else "development" for f in folds],
                         "target": [i % 3 for i in range(len(folds))]})


def test_fold0_unreachable():
    t = _table([0, 1, 2, 3, 4] * 3)
    with pytest.raises(ValueError):
        list(cv_splits(t))
    with pytest.raises(ValueError):
        list(cv_splits(_table([1, 2, 3, 4] * 3), folds=[0]))
    x = np.zeros((15, 12, 8, HW, HW), np.float16)
    m = np.ones((15, 12, 2, HW, HW), np.uint8)
    with pytest.raises(ValueError, match="fold 0"):
        pretrain_split(x, m, t, 1, np.flatnonzero(t.fold != 1), CFG, PretrainConfig(epochs=1), "cpu")


def test_pretrain_refuses_validation_fold():
    t = _table([1, 2, 3, 4] * 3)
    x = np.zeros((12, 12, 8, HW, HW), np.float16)
    m = np.ones((12, 12, 2, HW, HW), np.uint8)
    with pytest.raises(ValueError, match="validation fold"):
        pretrain_split(x, m, t, 1, np.arange(12), CFG, PretrainConfig(epochs=1), "cpu")


def test_subsample_stratified_nested_and_inside_training_rows():
    y = np.array([0] * 40 + [1] * 50 + [2] * 30)
    tr = np.arange(0, 120, 1)[np.arange(120) % 4 != 0]
    s25 = subsample(tr, y, 0.25, 0, 1)
    s50 = subsample(tr, y, 0.5, 0, 1)
    assert set(s25) <= set(s50) <= set(tr)
    for c in range(3):
        assert abs((y[s25] == c).sum() - 0.25 * (y[tr] == c).sum()) <= 1
    assert not np.array_equal(s25, subsample(tr, y, 0.25, 1, 1))
    assert np.array_equal(subsample(tr, y, 1.0, 0, 1), np.sort(tr))


def test_fast_metrics_match_sklearn_version():
    rng = np.random.default_rng(0)
    y = rng.integers(3, size=200)
    p = rng.dirichlet(np.ones(3), size=200)
    a, b = fast_metrics(y, p), metric_row(y, p)
    for k in b:
        assert a[k] == pytest.approx(b[k])
