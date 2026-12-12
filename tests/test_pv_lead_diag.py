"""Tests of the exploratory L_R diagnosis (`bo.dl.pv_lead_diag`) on synthetic truncated leads."""

from __future__ import annotations

import inspect

import numpy as np
import pandas as pd
import pytest

from bo import paths
from bo.dl import pv_lead_diag as d
from bo.timeline import npmle


def truncated_sample(n: int = 600, mean: float = 12.0, v_max: int = 60, seed: int = paths.SEED) -> pd.DataFrame:
    """Leads L ~ Exp(mean) with month interval censoring (ceil(L) - 1, ceil(L)], kept only if L <= v, v uniform on
    1..v_max (right truncation at the snapshot, as registry-sampled sites)."""
    rng = np.random.default_rng(seed)
    rows = []
    while len(rows) < n:
        lead, v = rng.exponential(mean), int(rng.integers(1, v_max + 1))
        if lead <= v:
            hi = float(np.ceil(lead))
            rows.append((hi - 1.0, min(hi, float(v)), float(v), "observed", f"b{len(rows) % 40}"))
    return pd.DataFrame(rows, columns=["lo", "hi", "trunc_hi", "kind", "block_id"])


def test_truncation_correction_recovers_median_and_naive_is_low():
    iv = truncated_sample()
    true_median = 12.0 * np.log(2.0)
    row = d.diag_cell(iv)
    assert abs(row["median_trunc"] - true_median) <= 2.0
    assert row["median_no_trunc"] < true_median - 1.0
    assert row["naive_median_observed"] < true_median - 1.0
    assert row["mass_above_24_trunc"] > row["mass_above_24_no_trunc"]
    assert row["mass_beyond_max_trunc_bound_trunc"] == 0.0  # no untruncated row: nothing beyond the last bound


def test_single_untruncated_censored_row_carries_the_unidentified_tail():
    base = truncated_sample(n=300, v_max=40)
    extra = pd.DataFrame([(30.0, np.inf, np.inf, "right_censored", "bx"), (2.0, 3.0, np.inf, "observed", "by")],
                         columns=base.columns)
    iv = pd.concat([base, extra], ignore_index=True)
    row = d.diag_cell(iv)
    # Every truncated row's likelihood is invariant to mass beyond 40; the two untruncated rows alone set it.
    assert row["mass_beyond_max_trunc_bound_trunc"] > 0.3
    assert row["median_trunc"] > 20.0
    assert row["tail_beyond_max_bound_flagged_identified"]
    f = npmle.fit(iv.lo, iv.hi, None, iv.trunc_hi, max_iter=200_000, method="squarem")
    w = d.site_weights(f, iv.lo.to_numpy(), iv.hi.to_numpy())
    assert w.sum() == pytest.approx(1.0)
    assert w[len(base)] == pytest.approx(row["trunc_w_top1"])
    assert w[len(base)] >= d.mass_above(f, 40.0) - 1e-9
    # Dropping the one right-censored row removes the tail and brings the median back near the truncated-only fit.
    without = d.diag_cell(iv[iv.kind != "right_censored"].reset_index(drop=True))
    assert without["mass_beyond_max_trunc_bound_trunc"] == 0.0
    assert abs(without["median_trunc"] - d.diag_cell(base)["median_trunc"]) <= 1.0
    assert row["median_trunc_given_le_max_bound"] < 20.0


def test_weights_uniform_without_truncation():
    iv = pd.DataFrame({"lo": np.arange(10.0), "hi": np.arange(10.0) + 1.0})
    f = npmle.fit(iv.lo, iv.hi)
    w = d.site_weights(f, iv.lo.to_numpy(), iv.hi.to_numpy())
    assert np.allclose(w, 0.1)


def test_naive_medians_and_conditional_median():
    iv = pd.DataFrame({"lo": [0.0, 1.0, 2.0, 5.0], "hi": [1.0, 2.0, 3.0, np.inf],
                       "kind": ["observed", "observed", "observed", "right_censored"]})
    m_obs, m_inf = d.naive_medians(iv)
    assert m_obs == pytest.approx(1.5)
    assert m_inf == pytest.approx(1.5)  # lower median of (0.5, 1.5, 2.5, inf)
    f = npmle.Npmle(np.array([0.0, 1.0, 50.0]), np.array([1.0, 2.0, np.inf]), np.array([0.3, 0.2, 0.5]),
                    np.ones(3, bool), 1, True, 0.0)
    assert d.conditional_median(f, 10.0) == pytest.approx(1.0)
    assert d.mass_above(f, 24.0) == pytest.approx(0.5)


def test_registry_and_frozen_guards_in_source():
    src = inspect.getsource(d)
    assert "read_parquet" not in src  # registry dates only through pv.lead_frame -> pv.read_registry_dates
    assert "pv_primary_readings" not in src
    assert "check_freeze(require_manifest=True)" in src
    assert "assert_dev_only" in src
    assert "pv_id" not in src  # no site ids written


def test_has_ground_pv_reference():
    t = pd.DataFrame({"lead_refs": ["[]", '["a"]', '["a", "b"]']})
    assert d.has_ground_pv_reference(t).tolist() == [False, True, True]


def test_reporting_row_states_bound():
    res = pd.DataFrame([{"lead": "L_R", "population": "pooled", "n": 143, "max_truncation_bound": 97.0,
                         "median_trunc_given_le_max_bound": 3.6129, "median_trunc_given_le_max_bound_lo": 1.8,
                         "median_trunc_given_le_max_bound_lo_adj": 1.5}])
    r = d.reporting_row(res)
    assert r["reported_statement"] == ("median at least 3.61 months; lower 98.75 % bound 1.50 months; "
                                       "not identified above 97 months")


def test_adjusted_bounds_are_wider():
    row = d.diag_cell(truncated_sample(n=200), n_boot=200)
    assert row["median_trunc_given_le_max_bound_lo_adj"] <= row["median_trunc_given_le_max_bound_lo"]
    assert row["median_trunc_given_le_max_bound_hi_adj"] >= row["median_trunc_given_le_max_bound_hi"]
    assert row["median_trunc_lo_adj"] <= row["median_trunc_lo"]


def test_tail_not_identified_rule():
    base = truncated_sample(n=300, v_max=40)
    extra = pd.DataFrame([(30.0, np.inf, np.inf, "right_censored", "bx"), (2.0, 3.0, np.inf, "observed", "by")],
                         columns=base.columns)
    bad = d.diag_cell(pd.concat([base, extra], ignore_index=True))
    ok = d.diag_cell(base)
    flag = d.apply_tail_flag(pd.DataFrame([bad, ok]))["tail_not_identified"].tolist()
    assert flag == [True, False]
    assert d.tail_not_identified(0.0, 10.0, 100) is True  # effective n below 0.2 n alone fires
    assert d.tail_not_identified(0.06, 100.0, 100) is True  # tail mass alone fires
    assert d.tail_not_identified(0.0, 100.0, 100) is False
    assert np.isnan(d.tail_not_identified(float("nan"), 1.0, 10))
