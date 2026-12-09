"""Tests for the P7 (d) rerun: cohort bounds and the registry_mix checks with empirical bounds.

Synthetic only. The label-store integration of ``cohort_bounds`` follows the well-tested
``bo.models.targets.primary_labels`` path; here the pure pieces are checked: the start mapping,
the exclusion rules, the empirical-bound samplers (against the registered generator structure) and the
P4 summary rules.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from bo.labelling.schema import month_index
from bo.timeline import cohort_bounds as cb


def _label_row(site_id: str, site_class: str, colocated: str = "none", exposed: bool = False,
               coarse: bool = False, **events) -> dict:
    row = {f"{t}_{e}_{f}": "" for t in ("bat", "pv") for e in ("clear", "struct", "complete")
           for f in ("month", "earliest", "latest")}
    row.update(events)
    return {"site_id": site_id, "site_class": site_class, "colocated": colocated,
            "registry_date_exposed": exposed, "coord_coarse": coarse, **row}


class TestStartIndex:
    def test_dated_clear_month(self):
        r = _label_row("a", "battery", bat_clear_month="2024-06")
        assert cb.start_index(r, "bat") == month_index("2024-06")

    def test_brackets_do_not_change_the_start(self):
        r = _label_row("a", "battery", bat_clear_month="2024-06",
                       bat_clear_earliest="2024-03", bat_clear_latest="2024-08")
        assert cb.start_index(r, "bat") == month_index("2024-06")

    def test_not_visible_falls_to_struct(self):
        r = _label_row("a", "PV", pv_clear_month="not_visible", pv_struct_month="2023-02")
        assert cb.start_index(r, "pv") == month_index("2023-02")

    def test_before_series_is_excluded(self):
        r = _label_row("a", "battery", bat_clear_month="before_series", bat_struct_month="2024-01")
        assert cb.start_index(r, "bat") is None  # left-censored: outside the H3 population

    def test_after_series_falls_to_the_next_event(self):
        r = _label_row("a", "PV", pv_clear_month="after_series", pv_struct_month="2025-05")
        assert cb.start_index(r, "pv") == month_index("2025-05")

    def test_no_dated_event(self):
        assert cb.start_index(_label_row("a", "battery"), "bat") is None

    def test_wrong_technology_events_do_not_count(self):
        r = _label_row("a", "battery", pv_clear_month="2024-06")
        assert cb.start_index(r, "bat") is None


class TestEligibleBounds:
    def _frame(self, *rows) -> pd.DataFrame:
        return pd.DataFrame(rows)

    def test_inclusions_and_exclusions(self):
        lab = self._frame(
            _label_row("ok_bat", "battery", bat_clear_month="2024-06"),           # primary: v = 24 + 5
            _label_row("ok_pv", "PV", pv_clear_month="2025-09"),                  # secondary: v = 14
            _label_row("recent", "battery", bat_clear_month="2026-03"),           # secondary: v = 8
            _label_row("exposed", "battery", bat_clear_month="2024-01", exposed=True),      # excluded
            _label_row("coarse", "PV", pv_clear_month="2024-01", coarse=True),             # excluded
            _label_row("coloc", "battery+PV", bat_clear_month="2024-01",
                       pv_clear_month="2024-02"),                                  # co-located: excluded
            _label_row("coloc2", "battery", colocated="pv", bat_clear_month="2024-01",
                       pv_clear_month="2024-02"),                                  # visible co-located: excluded
            _label_row("before", "battery", bat_clear_month="before_series"),     # excluded
            _label_row("nodate", "PV"),                                            # excluded
            _label_row("unsure", "unsure"),                                        # no active technology
        )
        out = cb._eligible_bounds(lab)
        assert list(out["queue_id"]) == ["recent", "ok_pv", "ok_bat"]  # sorted by v ascending
        assert out.loc[out["queue_id"] == "ok_bat", "v_months"].iloc[0] == 29
        assert out.loc[out["queue_id"] == "ok_pv", "v_months"].iloc[0] == 14
        assert out.loc[out["queue_id"] == "recent", "v_months"].iloc[0] == 8
        assert set(out["cohort"]) == {"primary", "secondary"}
        assert (out.loc[out["cohort"] == "primary", "v_months"] >= 24).all()

    def test_start_after_t_x_raises(self):
        lab = self._frame(_label_row("future", "battery", bat_clear_month="2027-01"))
        with pytest.raises(ValueError, match="after T_x"):
            cb._eligible_bounds(lab)

    def test_empty_eligible_raises(self):
        with pytest.raises(ValueError, match="no H3-eligible"):
            cb._eligible_bounds(self._frame(_label_row("n", "none")))

    def test_histogram_is_aggregate_only(self):
        lab = self._frame(
            _label_row("a", "battery", bat_clear_month="2024-06"),
            _label_row("b", "battery", bat_clear_month="2024-06"),
            _label_row("c", "PV", pv_clear_month="2025-09"),
        )
        hist = cb.bounds_histogram(cb._eligible_bounds(lab))
        assert list(hist.columns) == ["v_months", "cohort", "n_items", "quantity_type"]
        a = hist[hist["v_months"] == 29].iloc[0]
        assert a["n_items"] == 2 and a["cohort"] == "primary"
        assert "queue_id" not in hist.columns


class TestRegistryMixSample:
    def test_large_bounds_share_zero_is_interval_censoring(self):
        rng = np.random.default_rng([1, 2, 3])
        lo, hi, tl, th = cb.registry_mix_sample(rng, 200, np.array([40, 60, 100]), 0.0)
        assert np.isfinite(hi).all() and np.isfinite(lo).all()
        assert (th <= 100).all() and (tl == -np.inf).all()
        assert (hi <= th).all()  # observed intervals clipped at the bound

    def test_small_bounds_mixed_selection(self):
        rng = np.random.default_rng([4, 5, 6])
        lo, hi, _tl, th = cb.registry_mix_sample(rng, 400, np.array([1.0, 2.0, 4.0]), 0.5)
        # every drawn bound comes from the given values
        finite_th = th[np.isfinite(th)]
        assert set(np.unique(finite_th)) <= {1.0, 2.0, 4.0}
        # registry rows (finite th) are the observed, truncated observations: the month interval at or below
        # the bound; x > v never enters the registry sample
        reg = np.isfinite(th)
        assert reg.sum() > 0 and (hi[reg] <= th[reg]).all() and (lo[reg] < hi[reg]).all()
        # discovered rows censored at their bound: lo equals a drawn bound, hi is infinite, no truncation
        cens = np.isinf(hi)
        assert cens.sum() > 0 and np.isinf(th[cens]).all()
        assert set(np.unique(lo[cens])) <= {1.0, 2.0, 4.0}

    def test_no_registry_rows_above_their_bound(self):
        rng = np.random.default_rng([7, 8, 9])
        _lo, hi, _tl, th = cb.registry_mix_sample(rng, 200, np.array([2.0]), 0.0)
        assert np.isfinite(hi).all()  # x > v never enters the registry sample
        assert (th == 2.0).all() and (hi <= th).all()


class TestJointSample:
    def test_selection_acts_on_lr_only(self):
        rng = np.random.default_rng([10, 11, 12])
        d = cb.joint_sample(rng, 300, 0.5, np.array([1.0, 3.0, 6.0]), 0.2)
        assert len(d["r_lo"]) == 300
        # registry rows (finite r_trunc) satisfy x_r <= v: the r interval lies at or below the bound
        reg = np.isfinite(d["r_trunc"])
        assert reg.sum() > 0
        assert (d["r_lo"][reg] <= d["r_trunc"][reg]).all()
        # discovered rows carry no truncation
        assert np.isinf(d["r_trunc"][~reg]).all()

    def test_lc_censoring_at_the_bound(self):
        rng = np.random.default_rng([13, 14, 15])
        d = cb.joint_sample(rng, 300, 0.9, np.array([2.0]), 0.0)
        # with v = 2 many L_C draws lie above the bound and are right-censored there
        cens = d["c_lo"] == 2.0
        assert cens.sum() > 0 and np.isinf(d["c_hi"][cens]).all()


class TestP4Summary:
    def _per(self, cohort: str, n: int, err: float, seeds: int = 20) -> pd.DataFrame:
        rows = []
        for k in range(seeds):
            rows.append({"cohort": cohort, "seed": k, "n": n, "discovered_share": 0.0,
                         "converged": True, "sup_abs_err": abs(err) * 1.1,
                         **{f"err_t{t}": err for t in (-3, 0, 9)}})
        return pd.DataFrame(rows)

    def test_p4a_flags_bias_beyond_the_rule(self):
        per = pd.concat([self._per("primary", 2000, 0.010),   # 0.010 > max(3 SE, 0.005) when SE small
                         self._per("primary", 8000, 0.002),
                         self._per("all_eligible", 2000, 0.001),
                         self._per("all_eligible", 8000, 0.001)], ignore_index=True)
        # give the primary n=2000 seeds a small SE: err 0.010 with tiny noise
        per.loc[(per["cohort"] == "primary") & (per["n"] == 2000), "err_t0"] = 0.012
        per.loc[(per["cohort"] == "primary") & (per["n"] == 2000), "err_t-3"] = 0.0
        per.loc[(per["cohort"] == "primary") & (per["n"] == 2000), "err_t9"] = 0.0
        summ = cb.p4_summary(per)
        prim = summ[(summ["cohort"] == "primary") & (summ["n"] == 2000)].iloc[0]
        assert prim["n_grid_points_failing_p4a"] >= 1
        ok = summ[(summ["cohort"] == "all_eligible") & (summ["n"] == 2000)].iloc[0]
        assert ok["n_grid_points_failing_p4a"] == 0
        # P4 (b) columns are present for both cohorts
        assert {"ratio_4n_over_n", "p4b_pass_4n_le_0p6_times_n"} <= set(summ.columns)

    def test_p4b_pass_and_fail(self):
        per = pd.concat([self._per("c", 2000, 0.010), self._per("c", 8000, 0.003)], ignore_index=True)
        summ = cb.p4_summary(per)
        assert summ.iloc[0]["p4b_pass_4n_le_0p6_times_n"]  # 0.0033 <= 0.6 x 0.011
        per = pd.concat([self._per("d", 2000, 0.002), self._per("d", 8000, 0.002)], ignore_index=True)
        summ = cb.p4_summary(per)
        assert not summ.iloc[0]["p4b_pass_4n_le_0p6_times_n"]


class TestJointSummary:
    def test_groups_and_counts(self):
        rows = []
        for k in range(4):
            err = np.linspace(-0.001, 0.001, len(cb.LC_GRID))
            rows.append({"cohort": "primary", "rho": 0.5, "seed": k, "n": 100, "lead": "L_C",
                         "estimator": "joint_bivariate", "converged": True, "median_hat": 6.0,
                         "sup_abs_err": 0.001, "share_registry": 1.0,
                         **{f"err_t{t}": float(e) for t, e in zip(cb.LC_GRID, err, strict=True)}})
        summ = cb.joint_summary(pd.DataFrame(rows))
        assert len(summ) == 1
        assert summ.iloc[0]["n_seeds"] == 4 and summ.iloc[0]["n_grid_points_failing_p4a"] == 0
