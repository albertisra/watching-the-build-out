"""Tests for D9 (src/bo/dl/d9.py): targets from label bounds, circularity allow-list, fold-0 guard, monotone
decoding, the censored loss, the multi-task model and the feasibility gate."""

import itertools
import math

import numpy as np
import pandas as pd
import pytest
import torch

from bo.dl import d9
from bo.dl.model import ModelConfig, SiteTransformer
from bo.labelling.schema import month_index

CFG = ModelConfig(n_months=6, widths=(8, 8, 16, 16), d_model=16, n_heads=2, n_layers=1, ff_dim=32, dropout=0.0)
MONTHS = d9.month_axis("2020-01", "2020-12")


def _row(**ev):
    base = {"site_class": "PV", "colocated": "none"}
    for t in ("bat", "pv"):
        for e in ("clear", "struct", "complete"):
            for s in ("month", "earliest", "latest"):
                base[f"{t}_{e}_{s}"] = ""
    base.update(ev)
    return base


def _m(s):
    return month_index(s) - MONTHS[0]


# ------------------------------------------------------------------------------------- target construction


def test_state_bounds_exact_and_censored():
    r = _row(pv_clear_month="2020-03", pv_clear_earliest="2020-02", pv_clear_latest="2020-04",
             pv_struct_month="2020-06", pv_complete_month="2020-09", pv_complete_earliest="2020-08",
             pv_complete_latest="2020-10")
    lo, hi = d9.state_bounds(r, "pv", MONTHS)
    assert (lo[: _m("2020-02")] == 0).all() and (hi[: _m("2020-02")] == 0).all()  # before the clear bracket: U
    # inside [earliest, latest) of clearing: U or Cl, interval-censored
    assert lo[_m("2020-02")] == 0 and hi[_m("2020-02")] == 1
    assert lo[_m("2020-03")] == 0 and hi[_m("2020-03")] == 1
    assert lo[_m("2020-04")] == 1 and hi[_m("2020-04")] == 1  # latest month: Cl reached
    assert lo[_m("2020-06")] == 2 and hi[_m("2020-06")] == 2  # struct (no bracket): UC
    assert lo[_m("2020-08")] == 2 and hi[_m("2020-08")] == 3  # completion bracket
    assert lo[_m("2020-10")] == 3 and hi[_m("2020-12")] == 3
    assert (lo <= hi).all() and (np.diff(lo) >= 0).all() and (np.diff(hi) >= 0).all()


def test_state_bounds_inactive_technology_is_u():
    lo, hi = d9.state_bounds(_row(pv_clear_month="2020-03", pv_struct_month="2020-04",
                                  pv_complete_month="2020-05"), "battery", MONTHS)
    assert (lo == 0).all() and (hi == 0).all()


def test_state_bounds_before_series_and_not_visible():
    r = _row(pv_clear_month="not_visible", pv_struct_month="before_series", pv_complete_month="2020-05")
    lo, hi = d9.state_bounds(r, "pv", MONTHS)
    assert lo[0] == 2 and hi[0] == 2  # structures before the series, Cl absent
    assert lo[_m("2020-05")] == 3


def test_state_bounds_undetermined_event_widens():
    r = _row(pv_clear_month="2020-02", pv_struct_month="", pv_complete_month="2020-10")
    lo, hi = d9.state_bounds(r, "pv", MONTHS)
    assert lo[_m("2020-05")] == 1 and hi[_m("2020-05")] == 2  # struct undetermined between its neighbours


def test_target_frame_columns_and_exclusions():
    lab = pd.DataFrame([{**_row(pv_clear_month="2020-03", pv_struct_month="2020-04", pv_complete_month="2020-05"),
                         "queue_id": "a", "fold": 1, "excluded": False},
                        {**_row(pv_clear_month="2020-03", pv_struct_month="2020-04", pv_complete_month="2020-05"),
                         "queue_id": "b", "fold": 2, "excluded": True}])
    tf = d9.target_frame(lab, MONTHS)
    assert tuple(tf.columns) == d9.TARGET_FRAME_COLUMNS
    assert set(tf["queue_id"]) == {"a"}  # the registry_date_exposed / coord_coarse item gives no target
    assert len(tf) == 2 * len(MONTHS)


# ------------------------------------------------------------------------------------------- circularity


@pytest.mark.parametrize("col", ["reg_commissioning_date", "commission_month", "mastr_status", "capacity_mw",
                                 "registration_date", "site_class"])
def test_target_columns_refuse_registry_or_unlisted(col):
    with pytest.raises(AssertionError):
        d9.assert_target_columns([*d9.TARGET_FRAME_COLUMNS, col])


def test_target_columns_allow_list_passes():
    d9.assert_target_columns(d9.TARGET_FRAME_COLUMNS)


def test_state_bounds_ignore_registry_fields():
    r = _row(pv_clear_month="2020-03", pv_struct_month="2020-04", pv_complete_month="2020-05")
    a = d9.state_bounds(r, "pv", MONTHS)
    b = d9.state_bounds({**r, "reg_commissioning_date": "2019-01-01", "reg_status": "In Betrieb"}, "pv", MONTHS)
    assert all((x == y).all() for x, y in zip(a, b, strict=True))


# ------------------------------------------------------------------------------------------------- fold 0


def test_assert_dev_only_refuses_fold0():
    with pytest.raises(AssertionError, match="fold 0"):
        d9.assert_dev_only(pd.DataFrame({"fold": [1, 0]}))
    sites = pd.DataFrame({"fold": [1, 0]}, index=pd.Index(["a", "b"], name="queue_id"))
    with pytest.raises(AssertionError, match="fold 0"):
        d9.assert_dev_only(pd.DataFrame({"queue_id": ["a", "b"]}), sites)
    d9.assert_dev_only(pd.DataFrame({"queue_id": ["a"]}), sites)


def test_dev_labels_drops_fold0_rows(monkeypatch):
    sites = pd.DataFrame({"fold": [1, 2], "block_id": ["x", "y"], "role": ["dev", "dev"]},
                         index=pd.Index(["a", "c"], name="queue_id"))
    fake = pd.DataFrame([{**_row(), "site_id": s, "registry_date_exposed": False, "coord_coarse": False}
                         for s in ("a", "f0", "c")])
    monkeypatch.setattr(d9, "primary_labels", lambda *a, **k: fake)
    monkeypatch.setattr(d9, "exposed_ids", lambda: {"c"})
    lab = d9.dev_labels("ai_v3", sites)
    assert set(lab["queue_id"]) == {"a", "c"}
    assert lab.set_index("queue_id")["excluded"].to_dict() == {"a": False, "c": True}


def test_cli_refuses_fold0():
    with pytest.raises(ValueError, match="fold 0"):
        d9.main(["feasibility", "--folds", "0"])


# ---------------------------------------------------------------------------------------------- decoding


def _brute(logp, valid):
    idx = np.flatnonzero(valid)
    best, arg = -np.inf, None
    for p in itertools.product(range(logp.shape[1]), repeat=len(idx)):
        if any(b < a for a, b in itertools.pairwise(p)):
            continue
        s = sum(logp[t, k] for t, k in zip(idx, p, strict=True))
        if s > best:
            best, arg = s, p
    return best, arg


def test_monotone_decode_matches_brute_force_and_masks_missing():
    rng = np.random.default_rng(0)
    for _ in range(20):
        logp = np.log(rng.dirichlet(np.ones(4), size=6))
        valid = rng.random(6) > 0.3
        path = d9.monotone_decode(logp, valid)
        assert (path[~valid] == -1).all()  # missing months stay masked, never filled
        v = path[valid]
        assert (np.diff(v) >= 0).all()  # no step backwards
        if valid.any():
            best, _ = _brute(logp, valid)
            assert math.isclose(sum(logp[t, k] for t, k in zip(np.flatnonzero(valid), v, strict=True)), best)


def test_monotone_decode_overrides_backward_argmax():
    p = np.full((4, 4), 0.01)
    p[0, 0] = p[1, 3] = p[2, 0] = p[3, 3] = 0.97  # argmax goes U, Co, U, Co
    path = d9.monotone_decode(np.log(p), np.ones(4, bool))
    assert (np.diff(path) >= 0).all()


def test_events_from_path():
    months = np.arange(100, 106)
    ev = d9.events_from_path(np.array([0, -1, 1, 2, 3, 3]), months)
    assert ev["S"] == ("detected", 102.0) and ev["E"] == ("detected", 104.0)
    ev = d9.events_from_path(np.array([-1, 1, 1, 1, 1, 1]), months)
    assert ev["S"][0] == "before_series" and ev["E"][0] == "not_detected"
    assert d9.events_from_path(np.full(6, -1), months)["S"][0] == "not_detected"


# ------------------------------------------------------------------------------------------ loss and model


def test_censored_nll():
    logits = torch.log(torch.tensor([[0.1, 0.2, 0.3, 0.4]] * 4))
    lo, hi = torch.tensor([2, 0, 0, 1]), torch.tensor([2, 1, 3, 3])
    valid = torch.tensor([True, True, True, False])
    got = d9.censored_nll(logits, lo, hi, valid)
    want = -(math.log(0.3) + math.log(0.3)) / 2  # exact month; bracket {U, Cl}; unconstrained and invalid ignored
    assert math.isclose(float(got), want, rel_tol=1e-5)
    assert float(d9.censored_nll(logits, torch.zeros(4, dtype=torch.long), torch.full((4,), 3), valid)) == 0.0


def test_state_model_shapes_and_class_head_unchanged():
    torch.manual_seed(0)
    m = d9.StateSiteTransformer(CFG).eval()
    base = SiteTransformer(CFG).eval()
    base.load_state_dict({k: v for k, v in m.state_dict().items() if not k.startswith("state_head")})
    x = torch.randn(2, 6, 10, 8, 8)
    valid = torch.tensor([[1, 1, 0, 1, 1, 1], [1, 0, 0, 0, 1, 1]], dtype=torch.bool)
    c, s = m(x, valid)
    assert c.shape == (2, 3) and s.shape == (2, 6, 2, 4)
    assert torch.allclose(c, base(x, valid), atol=1e-5)


# ----------------------------------------------------------------------------------------------- gate


def test_gate():
    c = pd.DataFrame({"population": ["all_present", "all_present", "not_colocated"],
                      "n_starts_in_series": [5, 29, 100], "n_completions_in_series": [4, 29, 100]})
    g = d9.gate(c)
    assert not g["met"] and g["n_starts_pooled"] == 34 and g["shortfall_completions"] == 7
    c.loc[1, ["n_starts_in_series", "n_completions_in_series"]] = 40
    assert d9.gate(c)["met"]
