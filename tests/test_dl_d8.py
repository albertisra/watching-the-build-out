"""Tests for D8 (src/bo/dl/d8.py): fold-0 guards, sensor-ablation masking, reuse map and the work order."""

import numpy as np
import pandas as pd
import pytest
import torch

from bo.dl import d8
from bo.dl.data import channel_stats
from bo.dl.model import ModelConfig, SiteTransformer
from bo.dl.train import MonthStackDataset

CFG = ModelConfig(n_months=6, widths=(8, 8, 16, 16), d_model=16, n_heads=2, n_layers=1, ff_dim=32, dropout=0.0)


def _toy(n=3, t=6, h=8, seed=0):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(n, t, 8, h, h)).astype(np.float16)
    mask = np.ones((n, t, 2, h, h), np.uint8)
    mask[:, 1, 0] = 0  # month 1: Sentinel-1 only
    mask[:, 2, 1] = 0  # month 2: Sentinel-2 only
    mask[:, 3] = 0  # month 3: nothing
    x[:, :, :6] *= mask[:, :, 0:1]
    x[:, :, 6:] *= mask[:, :, 1:2]
    return x, mask


# ------------------------------------------------------------------------------------------- fold 0


def test_assert_dev_only_refuses_fold0_column():
    with pytest.raises(AssertionError, match="fold 0"):
        d8.assert_dev_only(pd.DataFrame({"fold": [1, 0, 2]}))


def test_assert_dev_only_refuses_test_role():
    with pytest.raises(AssertionError, match="test"):
        d8.assert_dev_only(pd.DataFrame({"fold": [1, 2], "role": ["dev", "test"]}))


def test_assert_dev_only_refuses_fold0_queue_id():
    sites = pd.DataFrame({"queue_id": ["a", "b"], "fold": [1, 0]}).set_index("queue_id")
    with pytest.raises(AssertionError, match="fold 0"):
        d8.assert_dev_only(pd.DataFrame({"queue_id": ["a", "b"]}), sites)
    d8.assert_dev_only(pd.DataFrame({"queue_id": ["a"]}), sites)  # development only: passes


def test_assert_splits_dev_refuses_fold0():
    with pytest.raises(ValueError, match="fold 0"):
        d8.assert_splits_dev([1, 0])
    d8.assert_splits_dev([1, 2, 3, 4])


def test_cli_refuses_fold0(monkeypatch):
    monkeypatch.setattr("sys.argv", ["d8", "run", "--splits", "0"])
    with pytest.raises(ValueError, match="fold 0"):
        d8.main()


def test_no_reused_or_new_part_from_fold0():
    for arm, spec in d8.ARMS.items():
        for f in spec.fractions:
            p = d8.reused_part(arm, f, 0, 1)
            assert p is None or "split1" in p.name
    assert all(k in (1, 2, 3, 4) for *_, k in d8.todo())


# ------------------------------------------------------------------------------------------- ablation


def test_ablate_mask_s2_only_zeroes_s1_and_keeps_input():
    _, mask = _toy()
    before = mask.copy()
    m = d8.ablate_mask(mask, "s2")
    assert (m[:, :, 1] == 0).all()
    assert np.array_equal(m[:, :, 0], mask[:, :, 0])
    assert np.array_equal(mask, before)  # input untouched


def test_ablate_mask_s1_only_and_none():
    _, mask = _toy()
    m = d8.ablate_mask(mask, "s1")
    assert (m[:, :, 0] == 0).all() and np.array_equal(m[:, :, 1], mask[:, :, 1])
    assert d8.ablate_mask(mask, None) is mask
    with pytest.raises(ValueError):
        d8.ablate_mask(mask, "s3")


def test_ablated_sensor_is_missing_in_the_dataset():
    """Dropped channels are zero, their mask channel is zero, and months with only the dropped sensor become
    missing months (valid False) through the unchanged mask logic."""
    x, mask = _toy()
    for keep, dropped_ch, dropped_m, only_dropped_month in (("s2", slice(6, 8), 9, 1), ("s1", slice(0, 6), 8, 2)):
        m = d8.ablate_mask(mask, keep)
        mean, std = channel_stats(x, m)
        assert np.isfinite(mean).all() and np.isfinite(std).all()
        ds = MonthStackDataset(x, m, np.arange(len(x)), np.zeros(len(x), int), mean, std)
        arr, valid, _ = ds[0]
        assert torch.all(arr[:, dropped_ch] == 0)
        assert torch.all(arr[:, dropped_m] == 0)
        assert not valid[only_dropped_month] and not valid[3]
        assert valid[0]
        logits = SiteTransformer(CFG)(arr[None], valid[None])
        assert torch.isfinite(logits).all()


def test_full_mask_keeps_single_sensor_months_valid():
    x, mask = _toy()
    mean, std = channel_stats(x, mask)
    _, valid, _ = MonthStackDataset(x, mask, np.arange(len(x)), np.zeros(len(x), int), mean, std)[0]
    assert valid[1] and valid[2] and not valid[3]


# ------------------------------------------------------------------------------------------- design


def test_arm_specs_match_the_brief():
    assert d8.ARMS["pool_default"].clip == d8.CLIP and d8.ARMS["scratch"].clip is None
    assert d8.ARMS["scratch_clip"].clip == d8.CLIP and d8.ARMS["scratch_clip"].fractions == (0.25, 1.0)
    assert d8.ARMS["scratch_s2only"].keep_sensor == "s2" and d8.ARMS["scratch_s1only"].keep_sensor == "s1"
    assert set(d8.FRACTIONS) == {0.10, 0.25, 0.50, 1.0}
    assert {a for a, _ in d8.PRIORITY} == set(d8.ARMS)


def test_clip_matches_d6b():
    from bo.dl import d6b

    assert d6b.CLIP == d8.CLIP


def test_reuse_only_for_identical_configurations():
    assert d8.reused_part("scratch", 0.25, 1, 2).name == "scratch_f025_r1_split2.csv"
    assert d8.reused_part("pool_default", 1.0, 2, 3).name == "pool_pretrained_f100_r2_split3_sdefault.csv"
    for arm, f in (("scratch", 0.10), ("scratch", 0.50), ("pool_default", 0.25), ("scratch_clip", 1.0),
                   ("scratch_s2only", 1.0)):
        assert d8.reused_part(arm, f, 0, 1) is None


def test_interval_levels():
    v = np.arange(1001, dtype=float)
    lo95, hi95 = d8.interval(v)
    lo975, hi975 = d8.interval(v, 0.975)
    assert lo975 < lo95 < hi95 < hi975


# ------------------------------------------------------------------------------- reused parts (m9)


def _reused_json(tmp_path, monkeypatch, info):
    import json

    p = tmp_path / "scratch_f1.0_r0_split1.csv"
    p.with_suffix(".json").write_text(json.dumps(info))
    monkeypatch.setattr(d8, "reused_part", lambda *a: p)


def test_check_reused_requires_train_config(tmp_path, monkeypatch):
    _reused_json(tmp_path, monkeypatch, {"fold": 1, "fraction": 1.0, "seed_r": 0})
    with pytest.raises(ValueError, match="no train_config"):
        d8.check_reused("scratch", 1.0, 0, 1)


def test_check_reused_accepts_matching_train_config(tmp_path, monkeypatch):
    from dataclasses import asdict

    from bo import paths
    from bo.dl.train import TrainConfig

    tc = asdict(TrainConfig(seed=paths.SEED))
    _reused_json(tmp_path, monkeypatch, {"fold": 1, "fraction": 1.0, "seed_r": 0, "train_config": tc})
    assert d8.check_reused("scratch", 1.0, 0, 1)["fold"] == 1
    _reused_json(tmp_path, monkeypatch, {"fold": 1, "fraction": 1.0, "seed_r": 0,
                                         "train_config": {**tc, "seed": tc["seed"] + 1}})
    with pytest.raises(ValueError, match="differs"):
        d8.check_reused("scratch", 1.0, 0, 1)


def test_d8_status_is_qualified():
    assert "neither" in d8.STATUS and "pre-registered test" in d8.STATUS
    assert any("M1" in q for q in d8.D8_QUALIFICATIONS) and any("M3" in q for q in d8.D8_QUALIFICATIONS)
