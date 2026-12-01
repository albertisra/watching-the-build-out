"""Synthetic software tests for the Phase 5 scenario machinery (plan 7.4, 7.5; KICKOFF 6.5).

No real data is read and nothing is written outside ``tmp_path``. The tests check exact analytic values
wherever the inputs are deterministic, and the guards of `bo.scenarios._io` on every loader and writer.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from bo import paths
from bo.models import design
from bo.paths import SEED
from bo.scenarios import calibration, durations, scenarios, stock, uncertainty
from bo.scenarios import run as run_mod
from bo.scenarios._io import SYNTHETIC_LABEL, SchemaError, assert_aggregate, write_aggregate

ANCHOR = design.D_END  # 2026-10, plan Section 1 [D] A70


def _draws(values, tech="battery", size_class="20-100", col="duration_months"):
    v = np.asarray(values, dtype="float64")
    return pd.DataFrame({"technology": tech, "size_class": size_class, "draw": np.arange(len(v)), col: v})


def _posteriors(rows=None):
    rows = rows or [
        {"site_id": "A", "month": "2026-10", "p_construction": 0.5, "capacity_mw": 10.0,
         "capacity_mwh": 20.0, "technology": "battery", "state": "Bayern"},
        {"site_id": "B", "month": "2026-10", "p_construction": 1.0, "capacity_mw": 20.0,
         "capacity_mwh": 0.0, "technology": "pv", "state": "Bayern"},
    ]
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ durations (plan 7.4)


def test_completion_probabilities_are_exact_and_monotone():
    table = durations.completion_table(_draws([6, 12, 18, 24, 36, 40]))
    row = table[(table["technology"] == "battery") & (table["size_class"] == "20-100")].iloc[0]
    assert row["p_complete_12"] == pytest.approx(2 / 6)
    assert row["p_complete_18"] == pytest.approx(3 / 6)
    assert row["p_complete_24"] == pytest.approx(4 / 6)
    assert row["p_complete_36"] == pytest.approx(5 / 6)
    assert row["stall_share"] == pytest.approx(1 / 6)  # share still incomplete after 36 months (plan 7.4)
    assert row["n_draws"] == 6
    assert row["p_complete_12"] <= row["p_complete_18"] <= row["p_complete_24"] <= row["p_complete_36"]
    assert (table[["p_complete_12", "p_complete_18", "p_complete_24", "p_complete_36"]] <= 1.0).all().all()
    assert (table["quantity_type"] == "detected").all()


def test_completion_probabilities_cap_at_one():
    table = durations.completion_table(_draws([5, 5, 5]))
    row = table.iloc[0]
    assert row["p_complete_12"] == 1.0
    assert row["stall_share"] == 0.0


def test_stall_share_of_a_known_mixture():
    table = durations.completion_table(_draws([10, 40]))
    assert table.iloc[0]["p_complete_36"] == pytest.approx(0.5)
    assert table.iloc[0]["stall_share"] == pytest.approx(0.5)


@pytest.mark.parametrize("drop", durations.DURATION_DRAW_COLUMNS)
def test_duration_loader_refuses_missing_columns(drop):
    df = _draws([3, 6]).drop(columns=[drop])
    with pytest.raises(SchemaError, match=drop):
        durations.load_duration_draws(df)


def test_duration_loader_refuses_bad_values():
    with pytest.raises(SchemaError, match="unknown technology"):
        durations.load_duration_draws(_draws([3], tech="wind"))
    with pytest.raises(SchemaError, match="finite and >= 0"):
        durations.load_duration_draws(_draws([-1]))
    with pytest.raises(SchemaError, match="draw"):
        durations.load_duration_draws(_draws([3]).assign(draw=[None]))


def test_duration_loader_accepts_a_path(tmp_path):
    p = tmp_path / "duration_draws.parquet"
    durations.load_duration_draws(_draws([3, 6, 9])).to_parquet(p)
    out = durations.load_duration_draws(p)
    assert list(out["duration_months"]) == [3, 6, 9]
    with pytest.raises(SchemaError, match="not found"):
        durations.load_duration_draws(tmp_path / "missing.parquet")


def test_draw_loader_refuses_duplicated_draw_rows():
    doubled = pd.concat([_draws([3, 6]), _draws([9])], ignore_index=True)  # draw index 0 twice in one cell
    with pytest.raises(SchemaError, match=r"duplicated \(technology, size_class, draw\)"):
        durations.load_duration_draws(doubled)
    with pytest.raises(SchemaError, match="duplicated"):
        scenarios.load_lag_draws(pd.concat([_draws([1.0], col="lag_months")] * 2, ignore_index=True))


# ------------------------------------------------------------------ stock (plan 7.5)


def test_construction_stock_matches_hand_computation():
    st = stock.construction_stock(_posteriors())
    battery = st[(st["technology"] == "battery") & (st["size_class"] == "5-20")].iloc[0]
    pv = st[(st["technology"] == "pv") & (st["size_class"] == "20-100")].iloc[0]  # 20 MW is in [20, 100)
    assert battery["capacity_mw"] == pytest.approx(0.5 * 10.0)
    assert battery["capacity_mwh"] == pytest.approx(0.5 * 20.0)
    assert battery["sites_expected"] == pytest.approx(0.5)
    assert battery["n_sites"] == 1
    assert pv["capacity_mw"] == pytest.approx(20.0)
    assert pv["sites_expected"] == pytest.approx(1.0)
    assert (st["month"] == "2026-10").all()
    assert (st["variant"] == stock.VARIANT_LOWER).all()  # uncorrected sum is flagged a lower bound (plan 7.5)
    assert (st["recall_corrected"] == False).all()
    assert (st["quantity_type"] == "modelled").all()
    assert_aggregate(st)


def test_recall_correction_multiplies_the_stock():
    grid = pd.DataFrame({"size": [5.0, 50.0], "recall": [0.5, 0.5], "size_col": "mw"})
    corrected = stock.construction_stock(_posteriors(), grid)
    lower = stock.construction_stock(_posteriors(), None)
    keys = ["month", "technology", "size_class", "state"]
    m = corrected.merge(lower, on=keys, suffixes=("_c", "_l"))
    assert len(m) == len(corrected) == len(lower)
    assert np.allclose(m["capacity_mw_c"], 2.0 * m["capacity_mw_l"])  # weight p / 0.5 doubles the stock
    assert np.allclose(m["capacity_mwh_c"], 2.0 * m["capacity_mwh_l"])
    assert np.allclose(m["sites_expected_c"], 2.0 * m["sites_expected_l"])
    assert (corrected["variant"] == stock.VARIANT_PRIMARY).all()
    one = pd.DataFrame({"size": [5.0, 50.0], "recall": [1.0, 1.0], "size_col": "mw"})
    same = stock.construction_stock(_posteriors(), one)
    assert np.allclose(same["capacity_mw"].to_numpy(), lower["capacity_mw"].to_numpy())


def test_recall_curve_clips_at_its_ends_and_refuses_bad_values():
    curve = pd.DataFrame({"size": [10.0, 100.0], "recall": [0.4, 0.9]})
    r = stock.recall_at(curve, np.array([1.0, 10.0, 100.0, 1000.0]), np.array(["battery"] * 4))
    assert np.allclose(r, [0.4, 0.4, 0.9, 0.9])  # no extrapolation beyond the fitted range (SC4)
    with pytest.raises(SchemaError, match="size_col"):
        stock.load_recall_curve(pd.DataFrame({"size": [10.0], "recall": [0.5], "size_col": "mwh"}))
    with pytest.raises(SchemaError, match=r"\(0, 1\]"):
        stock.load_recall_curve(pd.DataFrame({"size": [10.0], "recall": [0.0]}))


def test_stock_loader_refuses_wrong_schema_and_values():
    with pytest.raises(SchemaError, match="p_construction"):
        stock.load_posteriors(_posteriors().drop(columns=["p_construction"]))
    with pytest.raises(SchemaError, match="p_construction must lie in"):
        stock.load_posteriors(_posteriors().assign(p_construction=[1.5, 0.5]))
    with pytest.raises(SchemaError, match="capacity_mwh"):
        stock.load_posteriors(_posteriors().assign(capacity_mwh=[np.nan, 0.0]))
    with pytest.raises(SchemaError, match="out of scope"):
        stock.load_posteriors(_posteriors().assign(capacity_mw=[0.5, 20.0]))  # below the A1/A2 threshold
    with pytest.raises(SchemaError, match="state"):  # month must be a calendar month
        stock.load_posteriors(_posteriors().assign(month=["not-a-month", "2026-10"]))


def test_stock_missing_state_becomes_unknown():
    st = stock.construction_stock(_posteriors().assign(state=[None, "Bayern"]))
    assert set(st["state"]) == {"unknown", "Bayern"}


def test_posterior_loader_refuses_duplicated_site_months():
    doubled = pd.concat([_posteriors(), _posteriors()], ignore_index=True)  # every (site, month) twice
    with pytest.raises(SchemaError, match=r"duplicated \(site_id, month\)"):
        stock.load_posteriors(doubled)


# ------------------------------------------------------------------ recall-curve selection (SC7)

def _phase4_curve_table(recall_primary=0.5, recall_other=0.3):
    """A phase4-shaped curve table (`bo.models.phase4._recall_curves`): one row per size-grid point for the
    size columns mw, mwh and m2 (mwh battery only), every evaluation set and both tracks."""
    rows = []
    for set_name in ("fold0_all", "fold0_open_dop", "fold0_all__pass1_truth", "dev_oof_spatial"):
        for track in ("A", "B"):
            for tech in design.TECHNOLOGIES:
                for size_col in ("mw", "mwh", "m2"):
                    if size_col == "mwh" and tech != "battery":
                        continue  # the producer skips MWh for non-battery technologies
                    recall = recall_primary if (track, set_name, size_col) == ("A", "fold0_all", "mw") \
                        else recall_other
                    rows.append(pd.DataFrame(
                        {"size": np.logspace(0.0, 2.0, 5), "recall": recall, "lo": recall - 0.05,
                         "hi": recall + 0.05, "size_col": size_col, "level": 0.95,
                         "quantity_type": "detected", "set": set_name, "track": track,
                         "technology": tech, "status": "reported", "truth_source": "labels"}))
    return pd.concat(rows, ignore_index=True)


def test_select_primary_recall_curve_picks_track_a_primary_set_mw():
    curve = stock.select_primary_recall_curve(_phase4_curve_table())
    assert list(curve.columns) == ["technology", "size", "recall", "lo", "hi"]  # the band passes (SC8)
    assert set(curve["technology"]) == set(design.TECHNOLOGIES)
    assert len(curve) == 2 * 5  # two technologies, five size-grid points
    assert (curve["recall"] == 0.5).all()  # only the (Track A, fold0_all, mw) cells carry 0.5
    # a producer table without band columns selects a table without band columns
    bare = stock.select_primary_recall_curve(_phase4_curve_table().drop(columns=["lo", "hi"]))
    assert list(bare.columns) == ["technology", "size", "recall"]
    # the stock accepts the selection and corrects by exactly it (SC4, SC7)
    corrected = stock.construction_stock(_posteriors(), curve)
    lower = stock.construction_stock(_posteriors(), None)
    assert np.allclose(corrected["capacity_mw"].to_numpy(), 2.0 * lower["capacity_mw"].to_numpy())


def test_select_primary_recall_curve_reads_the_phase4_csv(tmp_path):
    p = tmp_path / "phase4_recall_curve.csv"
    _phase4_curve_table().to_csv(p, index=False)
    curve = stock.select_primary_recall_curve(p)
    assert (curve["recall"] == 0.5).all()
    with pytest.raises(SchemaError, match="not found"):
        stock.select_primary_recall_curve(tmp_path / "missing.csv")


def test_select_primary_recall_curve_refuses_ambiguity():
    table = _phase4_curve_table()
    # a second copy of the selected rows: more than one curve point per (technology, size)
    dup = pd.concat([table, table[(table["set"] == "fold0_all") & (table["track"] == "A")
                                  & (table["size_col"] == "mw")]], ignore_index=True)
    with pytest.raises(SchemaError, match=r"duplicated \(technology, size\)"):
        stock.select_primary_recall_curve(dup)
    # a table without the phase4 columns is not a phase4 curve table
    with pytest.raises(SchemaError, match="missing required column"):
        stock.select_primary_recall_curve(pd.DataFrame({"size": [10.0], "recall": [0.5]}))
    # no Track A row of the primary set against MW: nothing to select
    with pytest.raises(SchemaError, match="no Track A"):
        stock.select_primary_recall_curve(table[table["track"] == "B"])


# ------------------------------------------------------------------ calibration (A14)


def _synthetic_calibration_table(n=400, seed=SEED, a=-5.0, b=0.95, c=0.04, sigma=0.05):
    rng = np.random.default_rng([seed, 11])
    area = np.exp(rng.normal(np.log(5000.0), 0.6, n))
    year = rng.integers(2019, 2027, n).astype(float)
    log_cap = a + b * np.log(area) + c * (year - year.mean()) + rng.normal(0, sigma, n)
    return pd.DataFrame({"site_id": [f"C{i:04d}" for i in range(n)], "area_m2": area,
                         "capacity": np.exp(log_cap), "commissioning_year": year,
                         "technology": "battery", "track": "A"})


def test_calibration_recovers_known_coefficients():
    table = _synthetic_calibration_table()
    fits = calibration.fit_calibration(table)
    fit = fits[("battery", "A")]
    assert fit.param_names == calibration.PARAM_NAMES_WITH_YEAR
    est = dict(zip(fit.param_names, fit.beta_hat))
    assert est["slope_log_area"] == pytest.approx(0.95, abs=0.02)
    assert est["year"] == pytest.approx(0.04, abs=0.01)
    assert est["intercept"] == pytest.approx(-5.0, abs=0.05)
    rng = np.random.default_rng([SEED, 12])
    draws = fit.coefficient_draws(2000, rng)
    assert np.allclose(draws[list(fit.param_names)].mean().to_numpy(), fit.beta_hat, atol=0.02)
    summary = fit.posterior_summary(2000, np.random.default_rng([SEED, 13]))
    assert (summary["lo"] < summary["estimate"]).all()
    assert (summary["estimate"] < summary["hi"]).all()
    assert (summary["level"] == 0.90).all() and (summary["quantity_type"] == "modelled").all()
    assert_aggregate(summary)


def test_calibration_year_effect_off_is_the_s19_sensitivity():
    fits = calibration.fit_calibration(_synthetic_calibration_table(), year_effect=False)
    fit = fits[("battery", "A")]
    assert fit.param_names == calibration.PARAM_NAMES_NO_YEAR  # plan Section 11, S19
    assert fit.beta_hat[1] == pytest.approx(0.95, abs=0.02)


def test_calibration_capacity_draws_recover_the_truth(tmp_path):
    table = _synthetic_calibration_table()
    fit = calibration.fit_calibration(table)[("battery", "A")]
    rng = np.random.default_rng([SEED, 14])
    areas = table.iloc[:20][["site_id", "area_m2", "commissioning_year", "technology"]]
    draws = fit.capacity_draws(areas, 500, rng)
    assert list(draws.columns) == ["site_id", "draw", "capacity"]
    assert len(draws) == 20 * 500
    med = draws.groupby("site_id")["capacity"].median()
    truth = table.iloc[:20].set_index("site_id")["capacity"]
    assert np.allclose(med.to_numpy(), truth.to_numpy(), rtol=0.1)
    assert draws["capacity"].groupby(draws["site_id"]).std().min() > 0  # uncertainty is carried forward
    with pytest.raises(SchemaError, match="per-site column"):
        write_aggregate(tmp_path / "never.csv", draws)  # a per-site table never reaches results/


def test_calibration_refuses_to_fit_outside_its_registered_purpose():
    with pytest.raises(SchemaError, match="missing required column"):
        calibration.fit_calibration(_synthetic_calibration_table().drop(columns=["track"]))
    with pytest.raises(SchemaError, match="unexpected column"):
        calibration.fit_calibration(_synthetic_calibration_table().assign(reg_commissioning_date=2024))
    with pytest.raises(SchemaError, match="below the minimum"):
        calibration.fit_calibration(_synthetic_calibration_table(n=400).iloc[:4])
    with pytest.raises(SchemaError, match="does not vary"):
        calibration.fit_calibration(_synthetic_calibration_table().assign(commissioning_year=2024.0))
    with pytest.raises(SchemaError, match="commissioning_year"):
        calibration.fit_calibration(_synthetic_calibration_table().assign(commissioning_year=1800.0))
    with pytest.raises(SchemaError, match="not identified"):
        calibration.fit_calibration(_synthetic_calibration_table(n=40).assign(
            area_m2=5000.0))  # a constant area makes the log-log design singular

# ------------------------------------------------------------------ scenarios (plan 7.4, 7.5, A15)


def _pipeline(rows):
    return pd.DataFrame(rows, columns=["site_id", "start_month", "capacity_mw", "capacity_mwh", "technology"])


def test_deterministic_durations_reproduce_analytic_monthly_sums_exactly():
    pipe = _pipeline([("S1", "2026-06", 30.0, 60.0, "battery"),
                      ("S2", "2026-07", 40.0, 80.0, "battery")])
    out = scenarios.operational_capacity_scenarios(
        pipe, _draws([5.0]), _draws([1.0], col="lag_months"), anchor_month=ANCHOR)
    got = out[out["technology"] == "battery"].pivot(index="month", columns="quantile", values="capacity_mw")
    months = [str(pd.Period("2026-11", freq="M") + i) for i in range(24)]
    # S1: start 2026-06 + D 5 = completion 2026-11, + lag 1 = commissioning 2026-12 (offset 2)
    # S2: start 2026-07 + D 5 = completion 2026-12, + lag 1 = commissioning 2027-01 (offset 3)
    analytic = [0.0, 30.0, 70.0] + [70.0] * 21
    assert list(got.index) == months
    for q in scenarios.SCENARIO_QUANTILES:
        assert np.allclose(got[q].to_numpy(), analytic), f"quantile {q}"
    total = out[out["technology"] == scenarios.TOTAL]
    assert np.allclose(total.pivot(index="month", columns="quantile", values="capacity_mw")[0.5].to_numpy(),
                       analytic)
    mwh = out[out["technology"] == "battery"].pivot(index="month", columns="quantile", values="capacity_mwh")
    assert np.allclose(mwh[0.5].to_numpy(), [0.0, 60.0] + [140.0] * 22)
    assert (out["quantity_type"] == "modelled").all() and (out["n_draws"] == design.N_BOOT).all()
    assert_aggregate(out)


def test_scenario_bands_bracket_the_analytic_path():
    cap = 30.0
    pipe = _pipeline([("S1", "2026-10", cap, 2 * cap, "battery")])
    out = scenarios.operational_capacity_scenarios(
        pipe, _draws([2.0, 7.0]), _draws([0.0], col="lag_months"), anchor_month=ANCHOR)
    b = out[out["technology"] == "battery"]
    wide = b.pivot(index="month", columns="quantile", values="capacity_mw")
    # Analytic expectation from the draw distribution: P(D <= m - 1) in months after the anchor.
    for i, month in enumerate(wide.index):
        expected = cap * (1.0 if i >= 6 else (0.5 if i >= 1 else 0.0))
        assert wide.loc[month, 0.05] <= expected + 1e-12
        assert wide.loc[month, 0.95] >= expected - 1e-12
        assert wide.loc[month, 0.05] <= wide.loc[month, 0.5] <= wide.loc[month, 0.95]
    # month 1 (2026-11): D <= 0 is impossible, so all bands are exactly 0
    assert (wide.iloc[0] == 0.0).all()


def test_conditioning_keeps_completions_after_the_anchor():
    pipe = _pipeline([("S1", "2026-01", 30.0, 60.0, "battery")])  # elapsed 9 months at the anchor
    cond = scenarios.commissioning_draws(pipe, _draws([3.0, 6.0]), _draws([0.0], col="lag_months"),
                                         ANCHOR, condition_on_incomplete=True)
    assert cond.n_fallback == 1  # no draw exceeds 9 months: the tail is not identified (SC2)
    assert (cond.offsets == 1).all()  # fallback: completion in the first month after the anchor
    elig = scenarios.commissioning_draws(pipe, _draws([3.0, 6.0, 15.0]), _draws([0.0], col="lag_months"),
                                         ANCHOR, condition_on_incomplete=True)
    assert elig.n_fallback == 0
    assert (elig.offsets == 6).all()  # only 15 exceeds 9: D = 15, offset -9 + 15
    uncond = scenarios.commissioning_draws(pipe, _draws([3.0, 6.0]), _draws([0.0], col="lag_months"),
                                           ANCHOR, condition_on_incomplete=False)
    assert uncond.offsets.min() < 0  # without conditioning a site can complete in the observed past


def test_fallback_rules_are_selectable_and_the_count_is_reported():
    pipe = _pipeline([("S1", "2026-01", 30.0, 60.0, "battery")])  # elapsed 9 months at the anchor
    draws, lags = _draws([3.0, 6.0]), _draws([0.0], col="lag_months")
    nxt = scenarios.commissioning_draws(pipe, draws, lags, ANCHOR, fallback="next_month")
    assert nxt.n_fallback == 1 and (nxt.offsets == 1).all()  # SC2 default
    mx = scenarios.commissioning_draws(pipe, draws, lags, ANCHOR, fallback="cell_max")
    assert mx.n_fallback == 1 and (mx.offsets == -3).all()  # D = 6, the cell maximum: offset -9 + 6 + 0
    with pytest.raises(SchemaError, match="fallback"):
        scenarios.commissioning_draws(pipe, draws, lags, ANCHOR, fallback="cell_minimum")
    # the fallback count travels with the scenario table (SC2: reported next to the capacity bands)
    out = scenarios.operational_capacity_scenarios(pipe, draws, lags, anchor_month=ANCHOR)
    assert (out["n_fallback"] == 1).all()
    assert_aggregate(out)  # a count is an aggregate and may sit in results/
    fine = scenarios.operational_capacity_scenarios(_pipeline([("S1", "2026-08", 30.0, 60.0, "battery")]),
                                                    _draws([5.0]), lags, anchor_month=ANCHOR)
    assert (fine["n_fallback"] == 0).all()


def test_completions_before_the_horizon_count_from_its_first_month():
    pipe = _pipeline([("S1", "2026-02", 30.0, 60.0, "battery")])  # elapsed 8, D 5 unconditioned: offset -3
    out = scenarios.operational_capacity_scenarios(
        pipe, _draws([5.0]), _draws([0.0], col="lag_months"), anchor_month=ANCHOR,
        condition_on_incomplete=False)
    b = out[out["technology"] == "battery"]
    assert (b["capacity_mw"] == 30.0).all()  # operational throughout the horizon (SC6)


def test_completions_beyond_the_horizon_never_enter_the_table():
    # D 30 + lag 5 with a start at the anchor: commissioning 35 months out, beyond the 24-month horizon.
    pipe = _pipeline([("S1", "2026-10", 30.0, 60.0, "battery")])
    out = scenarios.operational_capacity_scenarios(
        pipe, _draws([30.0]), _draws([5.0], col="lag_months"), anchor_month=ANCHOR, horizon_months=24)
    b = out[out["technology"] == "battery"]
    assert (b["capacity_mw"] == 0.0).all()


@pytest.mark.parametrize("drop", scenarios.PIPELINE_COLUMNS)
def test_pipeline_loader_refuses_missing_columns(drop):
    with pytest.raises(SchemaError, match=drop):
        scenarios.load_pipeline(_pipeline([("S1", "2026-06", 10.0, 20.0, "battery")]).drop(columns=[drop]))


def test_scenario_loaders_refuse_wrong_values_and_cells():
    pipe = _pipeline([("S1", "2026-06", 30.0, 60.0, "wind")])
    with pytest.raises(SchemaError, match="unknown technology"):
        scenarios.load_pipeline(pipe)
    with pytest.raises(SchemaError, match="missing required column"):
        scenarios.load_lag_draws(_draws([1.0], col="lag_months").drop(columns=["lag_months"]))
    # a size class without draws is refused by name
    pipe_pv = _pipeline([("S1", "2026-06", 30.0, 60.0, "pv")])
    with pytest.raises(SchemaError, match="size class"):
        scenarios.operational_capacity_scenarios(pipe_pv, _draws([5.0]), _draws([1.0], col="lag_months"),
                                                 anchor_month=ANCHOR)
    # a start after the anchor contradicts the pipeline definition
    with pytest.raises(SchemaError, match="after the anchor"):
        scenarios.operational_capacity_scenarios(
            _pipeline([("S1", "2026-11", 30.0, 60.0, "battery")]), _draws([5.0]),
            _draws([1.0], col="lag_months"), anchor_month=ANCHOR)
    # a duplicated site would double its capacity
    with pytest.raises(SchemaError, match="duplicated site_id"):
        scenarios.load_pipeline(pd.concat([_pipeline([("S1", "2026-06", 30.0, 60.0, "battery")])] * 2,
                                           ignore_index=True))


def test_scenarios_are_seed_deterministic():
    pipe = _pipeline([("S1", "2026-08", 30.0, 60.0, "battery"), ("S2", "2026-05", 40.0, 80.0, "pv")])
    d = pd.concat([_draws([6.0, 9.0]), _draws([9.0, 12.0], tech="pv", size_class="20-100")])
    l = pd.concat([_draws([1.0, 2.0], col="lag_months"),
                   _draws([0.0, 1.0], tech="pv", size_class="20-100", col="lag_months")])
    a = scenarios.operational_capacity_scenarios(pipe, d, l, anchor_month=ANCHOR, n_replicates=500)
    b = scenarios.operational_capacity_scenarios(pipe, d, l, anchor_month=ANCHOR, n_replicates=500)
    pd.testing.assert_frame_equal(a, b)
    assert set(a["technology"]) == {"battery", "pv", "total"}
    assert a["month"].iloc[0] == "2026-11" and a["month"].iloc[-1] == "2028-10"  # A15 horizon


# ------------------------------------------------------------------ plan 7.5 uncertainty layer (SC8)


def _mc_posteriors(rows=None):
    """Two battery sites of different size in two 50 km blocks at both rho months, one pv site and one
    site that never draws a construction month.

    With p_construction 1 the battery stock U(2025-12) takes exactly the values 20, 30 and 40 MW, one per
    block-draw count of the two-block bootstrap, which is what the rho decision test needs. Site A draws
    its first construction month in 2025-12 (p 0 in 2024-12), site B already in 2024-12, so the 2025 flow
    counts A alone; site D (p 0 everywhere) has no drawn start and counts as none.
    """
    rows = rows or [
        {"site_id": "A", "month": "2024-12", "p_construction": 0.0, "capacity_mw": 10.0,
         "capacity_mwh": 20.0, "technology": "battery", "state": "Bayern", "block_id": "BLK1"},
        {"site_id": "B", "month": "2024-12", "p_construction": 1.0, "capacity_mw": 20.0,
         "capacity_mwh": 40.0, "technology": "battery", "state": "Hamburg", "block_id": "BLK2"},
        {"site_id": "C", "month": "2024-12", "p_construction": 1.0, "capacity_mw": 30.0,
         "capacity_mwh": 0.0, "technology": "pv", "state": "Bayern", "block_id": "BLK1"},
        {"site_id": "D", "month": "2024-12", "p_construction": 0.0, "capacity_mw": 50.0,
         "capacity_mwh": 100.0, "technology": "battery", "state": None, "block_id": "BLK1"},
        {"site_id": "A", "month": "2025-12", "p_construction": 1.0, "capacity_mw": 10.0,
         "capacity_mwh": 20.0, "technology": "battery", "state": "Bayern", "block_id": "BLK1"},
        {"site_id": "B", "month": "2025-12", "p_construction": 1.0, "capacity_mw": 20.0,
         "capacity_mwh": 40.0, "technology": "battery", "state": "Hamburg", "block_id": "BLK2"},
        {"site_id": "C", "month": "2025-12", "p_construction": 1.0, "capacity_mw": 30.0,
         "capacity_mwh": 0.0, "technology": "pv", "state": "Bayern", "block_id": "BLK1"},
        {"site_id": "D", "month": "2025-12", "p_construction": 0.0, "capacity_mw": 50.0,
         "capacity_mwh": 100.0, "technology": "battery", "state": None, "block_id": "BLK1"},
    ]
    return pd.DataFrame(rows)


def _mc_curve(recall=0.5, band=0.0):
    """A single-point curve per technology with an optional band, in the `bo.models.recall_curve` shape."""
    lo = max(recall - band, 1e-6)
    hi = min(recall + band, 1.0)
    return pd.DataFrame({"technology": list(design.TECHNOLOGIES), "size": [10.0, 10.0],
                         "recall": [recall, recall], "lo": [lo, lo], "hi": [hi, hi],
                         "size_col": ["mw", "mw"]})


def _commitments(capacity_mw, capacity_mwh):
    """All four plan 7.5 commitment sets; the caller's denominators are synthetic test values."""
    sets = [uncertainty.COMMITMENT_SET_PRIMARY, uncertainty.COMMITMENT_SET_SECONDARY,
            uncertainty.COMMITMENT_SET_2024_REVISED, uncertainty.COMMITMENT_SET_2024_FIRST]
    return pd.DataFrame({
        "commitment_set": sets,
        "capacity_mw": [capacity_mw] * len(sets), "capacity_mwh": [capacity_mwh] * len(sets),
        "reference": ["synthetic test"] * len(sets), "source": ["synthetic test"] * len(sets),
        "quantity_type": ["observed"] * len(sets)})


def test_mc_bands_bracket_the_closed_form_expectation():
    # E[U(t)] = sum of p x capacity: the Bernoulli indicator has mean p and the block resampling preserves
    # the mean (each block is drawn once in expectation). With the degenerate band (lo = hi = recall) the
    # primary variant is exactly 1 / recall times the lower bound, so both variants have closed forms.
    rows = [{"site_id": "A", "month": m, "p_construction": 0.5, "capacity_mw": 10.0, "capacity_mwh": 25.0,
             "technology": "battery", "state": "Bayern", "block_id": "BLK1"}
            for m in ("2025-12", "2026-01")] + [
            {"site_id": "B", "month": m, "p_construction": 0.8, "capacity_mw": 20.0, "capacity_mwh": 40.0,
             "technology": "battery", "state": "Hamburg", "block_id": "BLK2"}
            for m in ("2025-12", "2026-01")]
    mc = uncertainty.monte_carlo_stock(pd.DataFrame(rows), _mc_curve(), n_draws=2000)
    bands = uncertainty.stock_band_table(mc)
    assert_aggregate(bands)
    assert (bands["quantity_type"] == "modelled").all() and (bands["n_draws"] == 2000).all()
    assert set(bands["quantile"]) == set(scenarios.SCENARIO_QUANTILES)  # 5/50/95 (plan 2.3, A76)
    assert set(bands["variant"]) == {stock.VARIANT_PRIMARY, stock.VARIANT_LOWER}
    assert set(bands["month"]) == {"2025-12", "2026-01"}
    assert (bands["recall_uncertainty"] == uncertainty.RECALL_BAND_DRAWN).all()
    e_mw, e_mwh = 0.5 * 10.0 + 0.8 * 20.0, 0.5 * 25.0 + 0.8 * 40.0
    ti = mc.months.index(pd.Period("2025-12", freq="M"))
    for variant, factor in ((stock.VARIANT_LOWER, 1.0), (stock.VARIANT_PRIMARY, 2.0)):  # recall 0.5
        sub = bands[(bands["variant"] == variant) & (bands["month"] == "2025-12")]
        mw = sub.pivot(index="technology", columns="quantile", values="capacity_mw")
        mwh = sub.pivot(index="technology", columns="quantile", values="capacity_mwh")
        assert mw.loc["battery", 0.05] <= factor * e_mw <= mw.loc["battery", 0.95]
        assert mwh.loc["battery", 0.05] <= factor * e_mwh <= mwh.loc["battery", 0.95]
        # the closed form is a statement about the expectation: the draw mean matches it (the median of
        # the skewed block-bootstrap distribution need not).
        arr = mc.draws[variant]["battery"][0][:, ti]
        assert abs(arr.mean() - factor * e_mw) <= 0.75


def test_rho_decision_rule_fires_at_the_three_thresholds():
    # p_construction 1 and two blocks: U(2025-12) of the battery stock takes the values 20, 30, 40 MW
    # (a block drawn 0, 1 or 2 times), the primary variant divides by the recall 0.5, so the commitment
    # denominator moves rho across the plan 7.5 thresholds 0.25 and 0.5.
    mc = uncertainty.monte_carlo_stock(_mc_posteriors(), _mc_curve())
    bands = uncertainty.stock_band_table(mc)
    assert set(bands["technology"]) == {"battery", "pv"}  # plan 7.5: U(t) by technology
    for denom, expected in ((1000.0, uncertainty.DECISION_SUPPORTED),  # rho in [0.04, 0.08]
                            (30.0, uncertainty.DECISION_AGAINST),  # rho in [1.33, 2.67]
                            (120.0, uncertainty.DECISION_INCONCLUSIVE)):  # rho in [1/3, 2/3]
        rho = uncertainty.pipeline_gap_rho(mc, _commitments(denom, 2.0 * denom))
        primary = rho[rho["is_primary"]]
        assert len(rho) == 8 and len(primary) == 2  # 4 commitment sets x 2 units, 2 primary cells
        assert (primary["decision"] == expected).all(), (denom, list(primary["decision"]))
    sup = uncertainty.pipeline_gap_rho(mc, _commitments(1000.0, 2000.0))
    primary = sup[sup["is_primary"]]
    assert (primary["hi_adjusted"] < 0.25).all()  # the interval excludes the threshold entirely
    assert (primary["level"] == 0.975).all()  # Bonferroni over the 2 H4 primary cells (plan 10)
    assert not primary["exploratory"].any()  # the primary cells are not exploratory
    secondary = sup[~sup["is_primary"]]
    assert (secondary["level"] == 0.95).all()  # secondary cells: plain 95 % (plan 10)
    assert secondary["exploratory"].all()  # plan Section 10: the explicit exploratory flag
    assert (sup["lo_95"] <= sup["hi_95"]).all() and (sup["lo_adjusted"] <= sup["hi_adjusted"]).all()
    assert (sup["lo_adjusted"] <= sup["lo_95"]).all() and (sup["hi_95"] <= sup["hi_adjusted"]).all()
    assert (sup["quantity_type"] == "modelled").all()
    assert (sup["commitments_quantity_type"] == "observed").all()
    assert (sup["n_draws"] == design.N_BOOT).all()
    assert (sup["technology"] == "battery").all()
    # the four plan 7.5 sets: the two 2025 sets at 2025-12, the two 2024 sets of the SC12 comparison at
    # 2024-12, the implied revision primary among the 2024 cells
    assert set(sup["commitment_set"]) == set(uncertainty.COMMITMENT_SET_RHO_MONTH)
    sets_2025 = sup["commitment_set"].isin(uncertainty.COMMITMENT_SETS_2025)
    assert set(sup.loc[sets_2025, "rho_month"]) == {uncertainty.RHO_MONTH}
    assert set(sup.loc[~sets_2025, "rho_month"]) == {uncertainty.RHO_MONTH_2024}
    assert (sup["note"].str.startswith("commitments are binding offers")).all()  # plan 7.5 mismatch note
    assert_aggregate(sup)


def test_unmatched_sites_draw_capacity_matched_sites_keep_observed():
    # One matched site (p 1, one block): every draw is the observed capacity over the recall.
    post = _mc_posteriors(rows=[
        {"site_id": "A", "month": "2025-12", "p_construction": 1.0, "capacity_mw": 10.0,
         "capacity_mwh": 20.0, "technology": "battery", "state": "Bayern", "block_id": "BLK1"}])
    matched = uncertainty.monte_carlo_stock(post, _mc_curve())
    mw, mwh = matched.draws[stock.VARIANT_PRIMARY]["battery"]
    assert (mw == 20.0).all() and (mwh == 40.0).all()  # 10 MW / 0.5 recall and 20 MWh / 0.5 recall
    # An unmatched discovered site draws its capacity from the A14 posterior predictive (SC5): the draws
    # vary, centre on the fit's prediction, and its MWh keeps the point estimate's energy-to-power ratio.
    table = _synthetic_calibration_table()
    truth = table.iloc[7]
    areas = pd.DataFrame([{"site_id": "B", "area_m2": truth["area_m2"],
                           "commissioning_year": truth["commissioning_year"],
                           "technology": "battery", "track": "A"}])
    post2 = pd.concat([post, pd.DataFrame([
        {"site_id": "B", "month": "2025-12", "p_construction": 1.0, "capacity_mw": truth["capacity"],
         "capacity_mwh": 2.0 * truth["capacity"], "technology": "battery", "state": "Bayern",
         "block_id": "BLK1"}])], ignore_index=True)
    mc = uncertainty.monte_carlo_stock(post2, _mc_curve(), calibration_table=table, unmatched_areas=areas)
    mw2, mwh2 = mc.draws[stock.VARIANT_PRIMARY]["battery"]
    assert mw2.std() > 0  # the A14 draw carries the conversion uncertainty (KICKOFF 6.5)
    assert np.median(mw2) == pytest.approx(20.0 + 2.0 * truth["capacity"], rel=0.15)
    assert np.median(mwh2) == pytest.approx(40.0 + 4.0 * truth["capacity"], rel=0.15)


def test_mc_never_invents_blocks():
    with pytest.raises(SchemaError, match="block_id"):
        uncertainty.monte_carlo_stock(_mc_posteriors().drop(columns=["block_id"]), _mc_curve())
    missing_block = _mc_posteriors()
    missing_block.loc[missing_block.index[0], "block_id"] = None
    with pytest.raises(SchemaError, match="block_id must not be missing"):
        uncertainty.monte_carlo_stock(missing_block, _mc_curve())
    two_blocks = _mc_posteriors()
    two_blocks.loc[(two_blocks["site_id"] == "B") & (two_blocks["month"] == "2024-12"),
                   "block_id"] = "BLK3"
    with pytest.raises(SchemaError, match="more than one block_id"):
        uncertainty.monte_carlo_stock(two_blocks, _mc_curve())  # a site sits in exactly one block (A71)


def test_mc_area_table_guards():
    post, table = _mc_posteriors(), _synthetic_calibration_table()
    good = pd.DataFrame([{"site_id": "B", "area_m2": 5000.0, "commissioning_year": 2022.0,
                           "technology": "battery", "track": "A"}])
    with pytest.raises(SchemaError, match="calibration table is required"):
        uncertainty.monte_carlo_stock(post, _mc_curve(), None, good)
    with pytest.raises(SchemaError, match="not in the posterior table"):
        uncertainty.monte_carlo_stock(post, _mc_curve(), table, good.assign(site_id="ZZZ"))
    with pytest.raises(SchemaError, match="duplicated site_id"):
        uncertainty.monte_carlo_stock(post, _mc_curve(), table, pd.concat([good, good]))
    with pytest.raises(SchemaError, match="no A14 fit"):
        uncertainty.monte_carlo_stock(post, _mc_curve(), table, good.assign(track="B"))
    with pytest.raises(SchemaError, match="unexpected column"):
        uncertainty.load_unmatched_areas(good.assign(note="x"))
    with pytest.raises(SchemaError, match="area_m2"):
        uncertainty.load_unmatched_areas(good.assign(area_m2=0.0))
    with pytest.raises(SchemaError, match="commissioning_year"):
        uncertainty.load_unmatched_areas(good.assign(commissioning_year=1800.0))
    # an empty area table is valid: no unmatched site, every capacity stays observed
    empty = pd.DataFrame(columns=list(uncertainty.AREA_COLUMNS))
    mc = uncertainty.monte_carlo_stock(post, _mc_curve(), table, empty)
    assert stock.VARIANT_PRIMARY in mc.draws
    with pytest.raises(SchemaError, match="not found"):
        uncertainty.load_unmatched_areas("/nonexistent/unmatched.parquet")


def test_commitments_loader_guards_and_the_committed_reference(tmp_path):
    good = _commitments(1000.0, 2000.0)
    with pytest.raises(SchemaError, match="duplicated commitment_set"):
        uncertainty.load_commitments(pd.concat([good, good], ignore_index=True))
    with pytest.raises(SchemaError, match="missing commitment set"):
        uncertainty.load_commitments(good.iloc[[1]])  # three of the four sets are gone
    with pytest.raises(SchemaError, match="unknown commitment_set"):
        uncertainty.load_commitments(pd.concat(
            [good, good.iloc[[0]].assign(commitment_set="2026_total")], ignore_index=True))
    with pytest.raises(SchemaError, match="finite and > 0"):
        uncertainty.load_commitments(good.assign(capacity_mw=0.0))
    with pytest.raises(SchemaError, match="quantity_type"):
        uncertainty.load_commitments(good.assign(quantity_type="modelled"))
    with pytest.raises(SchemaError, match="missing required column"):
        uncertainty.load_commitments(good.drop(columns=["source"]))
    with pytest.raises(SchemaError, match="source must not be empty"):
        uncertainty.load_commitments(good.assign(source=""))
    with pytest.raises(SchemaError, match="not found"):
        uncertainty.load_commitments(tmp_path / "missing_commitments.csv")
    # the committed reference: all four plan 7.5 sets, citing the research file that verified the numbers
    comm = uncertainty.load_commitments(paths.RESULTS / "registry" / "bnetza_commitments.csv")
    assert set(comm["commitment_set"]) == set(uncertainty.COMMITMENT_SET_RHO_MONTH)
    assert (comm["source"] == uncertainty.COMMITMENTS_SOURCE).all()
    assert (comm["quantity_type"] == "observed").all()
    assert (comm["reference"].str.len() > 0).all()
    # the SC12 derivation: the implied revision is exactly the published percentages inverted
    rev = comm[comm["commitment_set"] == uncertainty.COMMITMENT_SET_2024_REVISED].iloc[0]
    prim = comm[comm["commitment_set"] == uncertainty.COMMITMENT_SET_PRIMARY].iloc[0]
    assert rev["capacity_mw"] == pytest.approx(prim["capacity_mw"] / 2.19)  # +119 % power (fact 3)
    assert rev["capacity_mwh"] == pytest.approx(prim["capacity_mwh"] / 3.07)  # +207 % energy
    first = comm[comm["commitment_set"] == uncertainty.COMMITMENT_SET_2024_FIRST].iloc[0]
    assert first["capacity_mw"] == 25000.0 and first["capacity_mwh"] == 46000.0  # fact 7


def test_recall_band_draw_and_fixed_curve_fallback_are_flagged():
    post = _mc_posteriors()
    banded = uncertainty.monte_carlo_stock(post, _mc_curve(0.5, 0.1))
    assert set(banded.recall_uncertainty.values()) == {uncertainty.RECALL_BAND_DRAWN}
    no_band = uncertainty.monte_carlo_stock(post, _mc_curve(0.5, 0.1).drop(columns=["lo", "hi"]))
    assert set(no_band.recall_uncertainty.values()) == {uncertainty.RECALL_FIXED}
    nan_band = uncertainty.monte_carlo_stock(post, _mc_curve(0.5, 0.1).assign(lo=[np.nan, np.nan]))
    assert set(nan_band.recall_uncertainty.values()) == {uncertainty.RECALL_FIXED}
    with pytest.raises(SchemaError, match=r"0 < lo <= hi <= 1"):
        uncertainty.monte_carlo_stock(post, _mc_curve(0.5, 0.1).assign(lo=[0.7, 0.7]))  # lo above hi
    no_curve = uncertainty.monte_carlo_stock(post, None)
    assert set(no_curve.recall_uncertainty.values()) == {uncertainty.RECALL_NONE}
    assert stock.VARIANT_PRIMARY not in no_curve.draws  # only the lower bound exists (plan 7.5)
    # the band draw widens the primary bands: the recall uncertainty enters the stock (KICKOFF 6.5)
    tight = uncertainty.stock_band_table(uncertainty.monte_carlo_stock(post, _mc_curve(0.5, 0.0)))
    wide = uncertainty.stock_band_table(banded)
    t = tight[tight["variant"] == stock.VARIANT_PRIMARY].pivot(index=["month", "technology"],
                                                                columns="quantile", values="capacity_mw")
    w = wide[wide["variant"] == stock.VARIANT_PRIMARY].pivot(index=["month", "technology"],
                                                             columns="quantile", values="capacity_mw")
    assert (w[0.95] - w[0.05] > t[0.95] - t[0.05]).all()


def test_rho_refuses_a_missing_curve_month_or_technology():
    # a posterior table without 2024-12: the 2024 comparison has no U(t) month to divide
    only_2025 = _mc_posteriors()
    only_2025 = only_2025[only_2025["month"] == "2025-12"]
    mc25 = uncertainty.monte_carlo_stock(only_2025, _mc_curve())
    with pytest.raises(SchemaError, match="the month of commitment set"):
        uncertainty.pipeline_gap_rho(mc25, _commitments(1000.0, 2000.0))
    no_curve = uncertainty.monte_carlo_stock(_mc_posteriors(), None)
    with pytest.raises(SchemaError, match="recall-corrected"):
        uncertainty.pipeline_gap_rho(no_curve, _commitments(1000.0, 2000.0))
    pv_only = _mc_posteriors(rows=[
        {"site_id": "C", "month": "2024-12", "p_construction": 1.0, "capacity_mw": 30.0,
         "capacity_mwh": 0.0, "technology": "pv", "state": "Bayern", "block_id": "BLK1"},
        {"site_id": "C", "month": "2025-12", "p_construction": 1.0, "capacity_mw": 30.0,
         "capacity_mwh": 0.0, "technology": "pv", "state": "Bayern", "block_id": "BLK1"}])
    with pytest.raises(SchemaError, match="battery"):
        uncertainty.pipeline_gap_rho(uncertainty.monte_carlo_stock(pv_only, _mc_curve()),
                                     _commitments(1000.0, 2000.0))


def test_mc_and_rho_are_seed_deterministic():
    a = uncertainty.monte_carlo_stock(_mc_posteriors(), _mc_curve())
    c = uncertainty.monte_carlo_stock(_mc_posteriors(), _mc_curve())
    pd.testing.assert_frame_equal(uncertainty.stock_band_table(a), uncertainty.stock_band_table(c))
    pd.testing.assert_frame_equal(uncertainty.stock_band_state_table(a),
                                  uncertainty.stock_band_state_table(c))
    pd.testing.assert_frame_equal(uncertainty.pipeline_gap_rho(a, _commitments(1000.0, 2000.0)),
                                  uncertainty.pipeline_gap_rho(c, _commitments(1000.0, 2000.0)))
    pd.testing.assert_frame_equal(uncertainty.pipeline_secondary_outcomes(
        a, _commitments(1000.0, 2000.0)),
        uncertainty.pipeline_secondary_outcomes(c, _commitments(1000.0, 2000.0)))
    assert np.allclose(a.flow_2025[stock.VARIANT_PRIMARY][0], c.flow_2025[stock.VARIANT_PRIMARY][0])
    d = uncertainty.monte_carlo_stock(_mc_posteriors(), _mc_curve(), seed=SEED + 1)
    assert not np.allclose(a.draws[stock.VARIANT_LOWER]["battery"][0],
                           d.draws[stock.VARIANT_LOWER]["battery"][0])
    assert not np.allclose(a.flow_2025[stock.VARIANT_PRIMARY][0],
                           d.flow_2025[stock.VARIANT_PRIMARY][0])


def test_flow_of_2025_starts_matches_the_closed_form():
    # A (10 MW, 20 MWh, BLK1) draws its first construction month in 2025-12 (p 0 in 2024-12); B already
    # draws one in 2024-12 and D never; the flow counts A alone, weighted by its block multiplier m(BLK1)
    # of the two-block bootstrap, Binomial(2, 0.5): {0, 1, 2} with probabilities {.25, .5, .25}.
    mc = uncertainty.monte_carlo_stock(_mc_posteriors(), _mc_curve())
    for variant, cap in ((stock.VARIANT_LOWER, 10.0), (stock.VARIANT_PRIMARY, 20.0)):  # recall 0.5
        mw, mwh = mc.flow_2025[variant]
        assert set(np.unique(mw)) == {0.0, cap, 2.0 * cap}
        assert np.mean(mw == cap) == pytest.approx(0.5, abs=0.02)
        assert np.mean(mw == 0.0) == pytest.approx(0.25, abs=0.02)
        assert np.median(mw) == pytest.approx(cap)
        assert np.allclose(mwh, 2.0 * mw)  # the MWh flow keeps the capacity ratio
    # the secondary-outcomes table divides the flow by the 2025 commitments of both sets; both sets of
    # the helper carry the same denominator, so both flow rows are 20 MW / 1000 MW = 0.02
    sec = uncertainty.pipeline_secondary_outcomes(mc, _commitments(1000.0, 2000.0))
    flow = sec[sec["outcome"] == uncertainty.OUTCOME_FLOW]
    assert set(flow["commitment_set"]) == set(uncertainty.COMMITMENT_SETS_2025)
    assert flow[flow["unit"] == "mw"]["value"].tolist() == pytest.approx([0.02, 0.02])
    assert flow[flow["unit"] == "mwh"]["value"].tolist() == pytest.approx([0.02, 0.02])
    assert flow["period"].eq("calendar 2025").all()
    assert flow["lo_95"].min() == 0.0 and flow["hi_95"].max() == pytest.approx(0.04)
    assert flow["note"].str.contains("first drawn construction month").all()  # the flow definition


def test_gap_g_equals_commitments_minus_the_same_u_draws_as_rho():
    mc = uncertainty.monte_carlo_stock(_mc_posteriors(), _mc_curve())
    comm = _commitments(1000.0, 2000.0)
    rho = uncertainty.pipeline_gap_rho(mc, comm)
    sec = uncertainty.pipeline_secondary_outcomes(mc, comm)
    gap = sec[sec["outcome"] == uncertainty.OUTCOME_GAP]
    assert set(gap["period"]) == {uncertainty.RHO_MONTH}  # G = commitments - U(2025-12)
    assert len(gap) == 4  # 2 sets x 2 units
    m = rho.merge(gap, on=["commitment_set", "unit"], suffixes=("_rho", "_gap"))
    assert len(m) == 4
    # a constant shift moves every quantile: G = commitments x (1 - rho), cell by cell
    assert np.allclose(m["value"], m["commitments_rho"] * (1.0 - m["rho"]))
    assert np.allclose(m["lo_95_gap"], m["commitments_rho"] * (1.0 - m["hi_95_rho"]))
    assert np.allclose(m["hi_95_gap"], m["commitments_rho"] * (1.0 - m["lo_95_rho"]))
    assert (m["level_gap"] == 0.95).all() and m["exploratory_gap"].all()
    assert "decision" not in gap.columns  # the decision rule belongs to rho alone (plan 7.5)


def test_secondary_outcomes_refuse_missing_inputs():
    with pytest.raises(SchemaError, match="recall-corrected"):
        uncertainty.pipeline_secondary_outcomes(
            uncertainty.monte_carlo_stock(_mc_posteriors(), None), _commitments(1000.0, 2000.0))
    with pytest.raises(SchemaError, match="battery"):
        pv_only = _mc_posteriors(rows=[
            {"site_id": "C", "month": "2024-12", "p_construction": 1.0, "capacity_mw": 30.0,
             "capacity_mwh": 0.0, "technology": "pv", "state": "Bayern", "block_id": "BLK1"},
            {"site_id": "C", "month": "2025-12", "p_construction": 1.0, "capacity_mw": 30.0,
             "capacity_mwh": 0.0, "technology": "pv", "state": "Bayern", "block_id": "BLK1"}])
        uncertainty.pipeline_secondary_outcomes(
            uncertainty.monte_carlo_stock(pv_only, _mc_curve()), _commitments(1000.0, 2000.0))
    # a window without any 2025 month cannot observe the flow: refuse instead of writing zeros
    only_2024 = _mc_posteriors()
    only_2024 = only_2024[only_2024["month"] == "2024-12"]
    with pytest.raises(SchemaError, match="no month of calendar 2025"):
        uncertainty.pipeline_secondary_outcomes(
            uncertainty.monte_carlo_stock(only_2024, _mc_curve()), _commitments(1000.0, 2000.0))
    # a window with 2025 months but without 2025-12 cannot state G (a 2025-06 month alone)
    post = _mc_posteriors()
    no_gap_month = pd.concat([post[post["month"] == "2024-12"],
                              post[post["month"] == "2025-12"].assign(month="2025-06")],
                             ignore_index=True)
    with pytest.raises(SchemaError, match="gap month"):
        uncertainty.pipeline_secondary_outcomes(
            uncertainty.monte_carlo_stock(no_gap_month, _mc_curve()), _commitments(1000.0, 2000.0))


def test_state_bands_sum_to_the_national_table_and_carry_the_exploratory_flag():
    # One 50 km block, p 1 and a fixed recall (band 0): every per-state draw is constant, so the national
    # quantiles are exactly the sum over the states of the per-state quantiles.
    rows = [
        {"site_id": "A", "month": m, "p_construction": 1.0, "capacity_mw": 10.0, "capacity_mwh": 20.0,
         "technology": "battery", "state": "Bayern", "block_id": "BLK1"}
        for m in ("2024-12", "2025-12")] + [
        {"site_id": "B", "month": m, "p_construction": 1.0, "capacity_mw": 20.0, "capacity_mwh": 40.0,
         "technology": "battery", "state": None, "block_id": "BLK1"}
        for m in ("2024-12", "2025-12")] + [
        {"site_id": "C", "month": m, "p_construction": 0.0, "capacity_mw": 30.0, "capacity_mwh": 0.0,
         "technology": "pv", "state": "Hamburg", "block_id": "BLK1"}
        for m in ("2024-12", "2025-12")]
    mc = uncertainty.monte_carlo_stock(pd.DataFrame(rows), _mc_curve())
    national = uncertainty.stock_band_table(mc)
    by_state = uncertainty.stock_band_state_table(mc)
    assert set(by_state["state"]) == {"Bayern", "unknown", "Hamburg"}  # missing state -> unknown (SC6)
    assert by_state["exploratory"].all()  # plan Section 10: secondary results are labelled exploratory
    assert (by_state["quantity_type"] == "modelled").all()
    assert (by_state["n_draws"] == design.N_BOOT).all()
    assert_aggregate(by_state)
    keys = ["month", "technology", "variant", "quantile"]
    summed = by_state.groupby(keys, as_index=False)[["capacity_mw", "capacity_mwh"]].sum()
    m = national.merge(summed, on=keys, suffixes=("_nat", "_sum"))
    assert len(m) == len(national)
    assert np.allclose(m["capacity_mw_nat"], m["capacity_mw_sum"])
    assert np.allclose(m["capacity_mwh_nat"], m["capacity_mwh_sum"])
    # the pv site never draws a construction month: its state column carries zeros, like the national table
    pv = by_state[by_state["technology"] == "pv"]
    assert (pv["capacity_mw"] == 0.0).all()


def test_planned_registry_loader_guards_and_national_table():
    good = pd.DataFrame([
        {"technology": "battery", "bundesland": "Bayern", "units": 4, "gross_mw": 100.0,
         "net_mw": 90.0, "usable_mwh": 200.0},
        {"technology": "ground_pv", "bundesland": "Bayern", "units": 2, "gross_mw": 50.0,
         "net_mw": 45.0, "usable_mwh": None}])
    with pytest.raises(SchemaError, match="unexpected column"):
        uncertainty.load_planned_registry_capacity(good.assign(note="x"))
    with pytest.raises(SchemaError, match="unknown technology"):
        uncertainty.load_planned_registry_capacity(good.assign(technology="wind"))
    with pytest.raises(SchemaError, match="unknown federal state"):
        uncertainty.load_planned_registry_capacity(good.assign(bundesland="Nowhere"))
    with pytest.raises(SchemaError, match="bundesland must not be missing"):
        uncertainty.load_planned_registry_capacity(good.assign(bundesland=None))
    with pytest.raises(SchemaError, match="units"):
        uncertainty.load_planned_registry_capacity(good.assign(units=2.5))
    with pytest.raises(SchemaError, match="units"):
        uncertainty.load_planned_registry_capacity(good.assign(units=-1))
    with pytest.raises(SchemaError, match="gross_mw"):
        uncertainty.load_planned_registry_capacity(good.assign(gross_mw=-1.0))
    with pytest.raises(SchemaError, match="usable_mwh"):
        uncertainty.load_planned_registry_capacity(good.assign(usable_mwh=-1.0))
    with pytest.raises(SchemaError, match="duplicated"):
        uncertainty.load_planned_registry_capacity(pd.concat([good, good], ignore_index=True))
    with pytest.raises(SchemaError, match="holds no row"):
        uncertainty.load_planned_registry_capacity(good.iloc[0:0])
    # the national table: sums per technology, usable_mwh empty for the technology without storage energy
    table = uncertainty.planned_registry_capacity_table(good, source="synthetic test")
    assert table["technology"].tolist() == ["battery", "ground_pv"]
    row = table[table["technology"] == "battery"].iloc[0]
    assert row["units"] == 4 and row["gross_mw"] == pytest.approx(100.0)
    assert row["net_mw"] == pytest.approx(90.0) and row["usable_mwh"] == pytest.approx(200.0)
    assert row["n_states"] == 1 and row["quantity_type"] == "observed"
    pv = table[table["technology"] == "ground_pv"].iloc[0]
    assert pv["usable_mwh"] is None or pd.isna(pv["usable_mwh"])
    assert "In Planung" in row["note"]
    assert_aggregate(table)
    # the committed registry snapshot loads and its national sums match the raw file
    pl = uncertainty.load_planned_registry_capacity(paths.RESULTS / "registry"
                                                     / "registry_pipeline_planned_by_state.csv")
    raw = pd.read_csv(paths.RESULTS / "registry" / "registry_pipeline_planned_by_state.csv")
    table = uncertainty.planned_registry_capacity_table(pl, source="synthetic test")
    assert (table["quantity_type"] == "observed").all()
    assert set(table["technology"]) == set(raw["technology"])
    for tech in table["technology"]:
        assert float(table.loc[table["technology"] == tech, "gross_mw"].iloc[0]) == pytest.approx(
            float(raw.loc[raw["technology"] == tech, "gross_mw"].sum()))


def test_recall_curve_loaders_sort_an_unsorted_size_grid():
    # np.interp needs increasing xp: an unsorted curve file used to mis-correct silently (finding 13)
    unsorted = pd.DataFrame({"technology": ["battery", "battery", "battery"],
                             "size": [100.0, 5.0, 20.0], "recall": [0.9, 0.5, 0.7],
                             "size_col": ["mw"] * 3})
    loaded = stock.load_recall_curve(unsorted)
    assert loaded["size"].tolist() == [5.0, 20.0, 100.0]  # ascending within the technology
    assert loaded["recall"].tolist() == [0.5, 0.7, 0.9]  # the values follow their sizes
    r = stock.recall_at(loaded, np.array([10.0, 50.0]), np.array(["battery"] * 2))
    # linear interpolation on log10 MW between (5, 0.5), (20, 0.7) and (100, 0.9), the SC4 rule
    expected = [0.5 + (np.log10(10.0) - np.log10(5.0)) / (np.log10(20.0) - np.log10(5.0)) * 0.2,
                0.7 + (np.log10(50.0) - np.log10(20.0)) / (np.log10(100.0) - np.log10(20.0)) * 0.2]
    assert np.allclose(r, expected)  # the correct interpolation on the sorted grid
    # the same unsorted file through a path, and recall_at on the raw unsorted frame agree with it
    r_raw = stock.recall_at(unsorted, np.array([10.0, 50.0]), np.array(["battery"] * 2))
    assert np.allclose(r_raw, r)
    # the phase4 selection sorts its (technology, size) grid too
    table = _phase4_curve_table()
    shuffled = table.sample(frac=1.0, random_state=7).reset_index(drop=True)
    sel = stock.select_primary_recall_curve(shuffled)
    for tech in design.TECHNOLOGIES:
        sizes = sel.loc[sel["technology"] == tech, "size"].to_numpy()
        assert (np.diff(sizes) > 0).all()
    assert np.allclose(stock.recall_at(sel, np.array([10.0, 50.0]), np.array(["battery"] * 2)),
                       [0.5, 0.5])  # the flat 0.5 curve of the stand-in table, whatever the file order


# ------------------------------------------------------------------ results writers (plan 8)


@pytest.mark.parametrize("col", ["site_id", "queue_id", "location_id", "block_id", "lat", "lon", "geometry"])
def test_every_results_writer_refuses_per_site_columns(tmp_path, col):
    df = pd.DataFrame({col: ["x"], "month": ["2026-10"], "capacity_mw": [1.0], "quantity_type": ["modelled"]})
    with pytest.raises(SchemaError, match="aggregates only"):
        write_aggregate(tmp_path / f"bad_{col}.csv", df)


def test_writer_stamps_the_synthetic_label(tmp_path):
    p = write_aggregate(tmp_path / "ok.csv", pd.DataFrame({"month": ["2026-10"], "capacity_mw": [1.0]}),
                        data_label=SYNTHETIC_LABEL)
    out = pd.read_csv(p)
    assert (out["data"] == SYNTHETIC_LABEL).all()


# ------------------------------------------------------------------ CLI


def test_cli_refuses_without_synthetic_and_names_every_missing_input(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(paths, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(paths, "PROCESSED", tmp_path / "processed")
    with pytest.raises(SystemExit) as e:
        run_mod.main([])
    assert e.value.code == 1
    err = capsys.readouterr().err
    assert "refusing to run" in err
    for label, p in run_mod.real_inputs():
        assert str(p) in err, label


def test_cli_synthetic_demo_writes_aggregate_outputs_only(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(paths, "RESULTS", tmp_path / "results")
    run_mod.main(["--synthetic"])
    files = sorted((tmp_path / "results" / "scenarios").glob("synthetic_*.csv"))
    assert [f.name for f in files] == ["synthetic_calibration_summary.csv", "synthetic_duration_summary.csv",
                                       "synthetic_planned_registry_capacity.csv", "synthetic_rho.csv",
                                       "synthetic_scenarios.csv", "synthetic_secondary_outcomes.csv",
                                       "synthetic_stock.csv", "synthetic_stock_bands.csv",
                                       "synthetic_stock_bands_by_state.csv"]
    for f in files:
        df = pd.read_csv(f)
        assert_aggregate(df)  # no per-site column reaches results/
        assert (df["data"] == SYNTHETIC_LABEL).all()
    scen = pd.read_csv(tmp_path / "results" / "scenarios" / "synthetic_scenarios.csv")
    assert set(scen["technology"]) == {"battery", "pv", "total"}
    assert set(scen["quantile"]) == set(scenarios.SCENARIO_QUANTILES)
    assert (scen["n_draws"] == design.N_BOOT).all()
    st = pd.read_csv(tmp_path / "results" / "scenarios" / "synthetic_stock.csv")
    assert set(st["variant"]) == {stock.VARIANT_PRIMARY, stock.VARIANT_LOWER}
    # the plan 7.5 Monte Carlo outputs (SC8), stamped synthetic like every demo table
    bands = pd.read_csv(tmp_path / "results" / "scenarios" / "synthetic_stock_bands.csv")
    assert set(bands["technology"]) == {"battery", "pv"}
    assert set(bands["variant"]) == {stock.VARIANT_PRIMARY, stock.VARIANT_LOWER}
    assert set(bands["quantile"]) == set(scenarios.SCENARIO_QUANTILES)
    assert (bands["quantity_type"] == "modelled").all()
    assert (bands["n_draws"] == design.N_BOOT).all() and (bands["n_blocks"] > 1).all()
    rho = pd.read_csv(tmp_path / "results" / "scenarios" / "synthetic_rho.csv")
    assert len(rho) == 8  # 4 commitment sets x MW and MWh (SC12)
    assert set(rho["decision"]) <= {uncertainty.DECISION_SUPPORTED, uncertainty.DECISION_AGAINST,
                                    uncertainty.DECISION_INCONCLUSIVE}
    assert (rho["quantity_type"] == "modelled").all() and (rho["n_draws"] == design.N_BOOT).all()
    assert set(rho["commitment_set"]) == set(uncertainty.COMMITMENT_SET_RHO_MONTH)
    assert rho.loc[~rho["is_primary"], "exploratory"].all()
    # the plan 7.5 secondary outcomes (SC12): the flow, the gap G and the per-state bands
    sec = pd.read_csv(tmp_path / "results" / "scenarios" / "synthetic_secondary_outcomes.csv")
    assert set(sec["outcome"]) == {uncertainty.OUTCOME_FLOW, uncertainty.OUTCOME_GAP}
    assert len(sec) == 8 and sec["exploratory"].all() and (sec["level"] == 0.95).all()
    assert (sec["quantity_type"] == "modelled").all()
    assert not sec["is_primary"].any() and "decision" not in sec.columns
    by_state = pd.read_csv(tmp_path / "results" / "scenarios" / "synthetic_stock_bands_by_state.csv")
    assert by_state["exploratory"].all() and (by_state["quantity_type"] == "modelled").all()
    planned = pd.read_csv(tmp_path / "results" / "scenarios" / "synthetic_planned_registry_capacity.csv")
    assert set(planned["technology"]) <= set(uncertainty.PLANNED_REGISTRY_TECHNOLOGIES)
    assert (planned["quantity_type"] == "observed").all()  # registry data, not a model output
    capsys.readouterr()


def test_cli_real_run_writes_all_tables_and_selects_the_track_a_curve(monkeypatch, tmp_path):
    """The real path on tiny synthetic stand-ins for the nine inputs: the plan 7.4 completion table is
    written (review finding 6), the recall curve is filtered to the Track A primary-set MW curve (SC7,
    finding 1), the fallback count travels with the scenario table (SC2, finding 5) and the plan 7.5
    Monte Carlo writes the stock bands, rho, the secondary outcomes, the per-state bands and the observed
    planned registry stock (SC8, SC12, finding 12)."""
    results, processed = tmp_path / "results", tmp_path / "processed"
    monkeypatch.setattr(paths, "RESULTS", results)
    monkeypatch.setattr(paths, "PROCESSED", processed)
    for sub in (results / "timeline", results / "models", results / "registry", processed / "timeline",
                processed / "calibration"):
        sub.mkdir(parents=True)
    d = pd.concat([_draws([5.0, 7.0]), _draws([6.0, 8.0], tech="pv")], ignore_index=True)
    l = pd.concat([_draws([1.0], col="lag_months"), _draws([0.0], col="lag_months", tech="pv")],
                  ignore_index=True)
    d.to_parquet(results / "timeline" / "duration_draws.parquet")
    l.to_parquet(results / "timeline" / "commissioning_lag_draws.parquet")
    _mc_posteriors().to_parquet(processed / "timeline" / "site_state_posteriors.parquet")
    _pipeline([("S1", "2026-06", 30.0, 60.0, "battery"), ("S2", "2026-07", 20.0, 0.0, "pv")]).to_parquet(
        processed / "timeline" / "pipeline_sites.parquet")
    _phase4_curve_table().to_csv(results / "models" / "phase4_recall_curve.csv", index=False)
    _synthetic_calibration_table().to_parquet(processed / "calibration" / "footprint_capacity_sites.parquet")
    pd.DataFrame([{"site_id": "B", "area_m2": 5000.0, "commissioning_year": 2022.0,
                   "technology": "battery", "track": "A"}]).to_parquet(
        processed / "timeline" / "discovered_unmatched_areas.parquet")
    _commitments(1000.0, 2000.0).to_csv(results / "registry" / "bnetza_commitments.csv", index=False)
    pd.DataFrame([{"technology": "battery", "bundesland": "Bayern", "units": 4, "gross_mw": 100.0,
                   "net_mw": 90.0, "usable_mwh": 200.0},
                  {"technology": "ground_pv", "bundesland": "Bayern", "units": 2, "gross_mw": 50.0,
                   "net_mw": 45.0, "usable_mwh": None}]).to_csv(
        results / "registry" / "registry_pipeline_planned_by_state.csv", index=False)
    run_mod.main([])
    files = sorted(f.name for f in (results / "scenarios").glob("*.csv"))
    assert files == ["calibration_coefficients.csv", "construction_stock.csv",
                     "construction_stock_bands.csv", "construction_stock_bands_by_state.csv",
                     "duration_summary.csv", "operational_capacity_scenarios.csv",
                     "pipeline_gap_rho.csv", "pipeline_secondary_outcomes.csv",
                     "planned_registry_capacity.csv"]
    # plan 7.4 P(D <= k) and the stall share are outputs of the real run too
    dur = pd.read_csv(results / "scenarios" / "duration_summary.csv")
    assert set(dur["technology"]) == {"battery", "pv"} and (dur["quantity_type"] == "detected").all()
    assert (dur["p_complete_12"] == 1.0).all() and (dur["stall_share"] == 0.0).all()
    # the stock was corrected with the Track A fold0_all MW curve (recall 0.5 of the stand-in table):
    # exactly double the uncorrected lower bound, not the 0.3 of every other curve in the file
    st = pd.read_csv(results / "scenarios" / "construction_stock.csv")
    assert set(st["variant"]) == {stock.VARIANT_PRIMARY, stock.VARIANT_LOWER}
    piv = st.pivot_table(index=["technology", "size_class"], columns="variant", values="capacity_mw")
    assert np.allclose(piv[stock.VARIANT_PRIMARY], 2.0 * piv[stock.VARIANT_LOWER])
    # the plan 7.5 Monte Carlo (SC8): bands by technology and month, rho against all four sets
    bands = pd.read_csv(results / "scenarios" / "construction_stock_bands.csv")
    assert set(bands["technology"]) == {"battery", "pv"}
    assert set(bands["variant"]) == {stock.VARIANT_PRIMARY, stock.VARIANT_LOWER}
    assert set(bands["quantile"]) == set(scenarios.SCENARIO_QUANTILES)
    assert (bands["n_draws"] == design.N_BOOT).all()
    assert (bands["quantity_type"] == "modelled").all()
    assert "data" not in bands.columns  # the real outputs carry no synthetic label
    rho = pd.read_csv(results / "scenarios" / "pipeline_gap_rho.csv")
    assert len(rho) == 8 and rho["is_primary"].sum() == 2
    assert (rho["n_draws"] == design.N_BOOT).all() and "data" not in rho.columns
    assert (rho["quantity_type"] == "modelled").all()
    assert (rho["commitments_quantity_type"] == "observed").all()
    assert (rho["recall_uncertainty"] == uncertainty.RECALL_BAND_DRAWN).all()  # the curve has a band
    # the plan 7.5 secondary outcomes (SC12) and the per-state bands
    sec = pd.read_csv(results / "scenarios" / "pipeline_secondary_outcomes.csv")
    assert set(sec["outcome"]) == {uncertainty.OUTCOME_FLOW, uncertainty.OUTCOME_GAP}
    assert sec["exploratory"].all() and (sec["level"] == 0.95).all()
    assert (sec["commitments_quantity_type"] == "observed").all()
    assert "data" not in sec.columns
    by_state = pd.read_csv(results / "scenarios" / "construction_stock_bands_by_state.csv")
    assert set(by_state["state"]) >= {"Bayern", "Hamburg", "unknown"}
    assert by_state["exploratory"].all() and "data" not in by_state.columns
    planned = pd.read_csv(results / "scenarios" / "planned_registry_capacity.csv")
    assert set(planned["technology"]) == {"battery", "ground_pv"}
    assert (planned["quantity_type"] == "observed").all()
    assert planned[planned["technology"] == "battery"]["usable_mwh"].iloc[0] == pytest.approx(200.0)
    assert planned[planned["technology"] == "ground_pv"]["usable_mwh"].isna().iloc[0]
    assert "results/registry/registry_pipeline_planned_by_state.csv" in planned["source"].iloc[0]
    # SC2: the fallback count is part of the scenario table
    scen = pd.read_csv(results / "scenarios" / "operational_capacity_scenarios.csv")
    assert (scen["n_fallback"] == 0).all() and (scen["n_draws"] == design.N_BOOT).all()
    assert "data" not in scen.columns  # the real outputs carry no synthetic label
