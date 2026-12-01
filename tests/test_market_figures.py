"""Market figure module (bo.market.figures): data preparation, captions, smoke test.

Everything runs on small synthetic tables shaped like the committed ones and writes into
``tmp_path``. No network, no real result file is touched.
"""

import numpy as np
import pandas as pd
import pytest

from bo.market import figures as fg
from bo.market import link
from bo.paths import SEED

SWITCH = "2025-10"


def _spreads(n: int = 27, first: str = "2024-01") -> pd.DataFrame:
    """Monthly spreads in both bases; the last hourly month is flagged partial, like the live
    table (the current month)."""
    months = pd.period_range(first, periods=n, freq="M").astype(str)
    val = 40.0 + 60.0 * np.arange(n) / max(n - 1, 1)
    hourly, qh = val, val + 25.0
    df = pd.DataFrame({
        "month": np.concatenate([months, months]),
        "basis": ["hourly"] * n + ["quarterhour"] * n,
        "max_min_mean": np.concatenate([hourly, qh]),
        "top_bottom_mean": np.concatenate([0.8 * hourly, 0.8 * qh]),
        "evening_midday_mean": np.concatenate([0.6 * hourly, 0.6 * qh]),
        "is_partial_month": False,
        "quantity": "observed",
    })
    df.loc[df.index[n - 1], "is_partial_month"] = True  # the current hourly month
    return df


def _capacity(months) -> pd.DataFrame:
    n = len(months)
    return pd.DataFrame({
        "month": np.concatenate([months, months]),
        "technology": ["battery"] * n + ["ground_pv"] * n,
        "gross_mw": np.concatenate([np.geomspace(300.0, 4000.0, n), np.full(n, 9000.0)]),
        "is_partial_month": False,
    })


def _panel(months) -> pd.DataFrame:
    """Association panel shaped like association_panel_monthly.csv, both samples."""
    n = len(months)
    cap = np.geomspace(300.0, 4000.0, n)
    spread = 45.0 + 10.0 * np.log(cap / cap[0])
    p = pd.DataFrame({
        "sample": "full",
        "month": months,
        "capacity": cap,
        "log_capacity": np.log(cap),
        "top_bottom_mean": 0.8 * spread,
        "max_min_mean": spread,
        "evening_midday_mean": 0.6 * spread,
        "d_post_switch": np.array([str(m) >= SWITCH for m in months], dtype=float),
        "d_crisis": 0.0,
        "solar_share": np.full(n, 0.12),
        "wind_share": np.full(n, 0.27),
        "load_twh": np.full(n, 42.0),
        "quantity_type": "observed",
    })
    pre = p[p["month"] <= "2025-09"].copy()
    pre["sample"] = "to_2025-09"
    pre["d_post_switch"] = 0.0
    return pd.concat([p, pre], ignore_index=True)


def _coef(swap: bool = False) -> pd.DataFrame:
    """Coefficient table for both samples. ``swap`` inverts the committed verdict: intervals
    that do not span zero and a met sentence rule; the captions must follow, never assume."""
    rows = []
    for i, metric in enumerate(fg.METRICS):
        lo, hi = (4.0, 20.0 + float(i)) if swap else (-20.0 + float(i), 30.0 + float(i))
        rows.append({
            "metric": metric, "sample": "full", "coef_log_capacity": 10.0 + float(i),
            "ci95_lo": lo, "ci95_hi": hi, "n_months": 27, "block_len": 12, "seed": SEED,
            "sentence_rule_met": np.nan,
            "quantity_type": "descriptive association; not causal"})
        rows.append({
            "metric": metric, "sample": "to_2025-09", "coef_log_capacity": 9.0 + float(i),
            "ci95_lo": lo + 1.0, "ci95_hi": hi + 1.0, "n_months": 21, "block_len": 12,
            "seed": SEED, "sentence_rule_met": bool(swap),
            "quantity_type": "descriptive association; not causal"})
    return pd.DataFrame(rows)


def _no_dash_punctuation(lines) -> None:
    for line in lines:
        assert " -- " not in line and " - " not in line
        assert "\u2014" not in line and "\u2013" not in line and "\u2212" not in line


# ---------- data preparation ----------

def test_metrics_track_the_pre_registered_model():
    """The figures show exactly the metrics of the committed association (bo.market.link)."""
    assert fg.METRICS == link.METRICS


def test_select_basis_complete_excludes_partial_and_other_basis():
    raw = _spreads()
    sel = fg.select_basis_complete(raw)
    assert set(sel["basis"]) == {"hourly"}
    assert sel["month"].tolist() == sorted(sel["month"])
    partial = set(raw.loc[raw["is_partial_month"], "month"])
    assert partial == {"2026-03"} and "2026-03" not in set(sel["month"])
    q = fg.select_basis_complete(raw, basis="quarterhour")
    assert set(q["basis"]) == {"quarterhour"} and "2026-03" in set(q["month"])


def test_battery_capacity_takes_battery_only_and_drops_partial():
    months = pd.period_range("2024-01", periods=6, freq="M").astype(str).tolist()
    raw = _capacity(months)
    raw.loc[raw.index[len(months) - 1], "is_partial_month"] = True  # the last battery month
    out = fg.battery_capacity(raw)
    assert (out["battery_gross_mw"] < 9000.0).all()  # ground_pv rows are gone
    assert out["month"].tolist() == months[:-1]
    assert (out["battery_gross_mw"] > 0).all()


def test_post_switch_marks_months_from_the_switch():
    m = pd.Series(["2025-09", "2025-10", "2025-11", "2026-03"])
    assert fg.post_switch(m).tolist() == [False, True, True, True]
    assert fg.post_switch(pd.Series(["2024-06"])).tolist() == [False]


def test_monthly_frame_joins_and_flags():
    months = pd.period_range("2024-01", periods=27, freq="M").astype(str).tolist()
    raw_spreads = _spreads()
    frame = fg.monthly_frame(raw_spreads, _capacity(months))
    raw = _capacity(months)
    raw = raw[raw["technology"] == "battery"].set_index("month")
    for row in frame.itertuples():
        assert row.battery_gross_mw == pytest.approx(raw.loc[row.month, "gross_mw"])
    partial = set(raw_spreads.loc[raw_spreads["is_partial_month"], "month"])
    assert partial and not partial <= set(frame["month"])  # plan 7.6: partial months out
    assert frame[list(fg.METRICS)].notna().all().all()
    zero = _capacity(months)
    zero.loc[zero["technology"] == "battery", "gross_mw"] = 0.0
    with pytest.raises(ValueError, match="positive"):
        fg.monthly_frame(raw_spreads, zero)
    gap = raw_spreads.copy()
    gap.loc[gap.index[0], "max_min_mean"] = np.nan
    with pytest.raises(ValueError, match="missing"):
        fg.monthly_frame(gap, _capacity(months))


def test_association_scatter_uses_log_axis_and_full_sample():
    months = pd.period_range("2024-01", periods=27, freq="M").astype(str).tolist()
    sc = fg.association_scatter(_panel(months))
    assert set(sc["metric"]) == set(fg.METRICS)
    assert set(sc["quantity_type"]) == {"observed"}
    assert len(sc) == 3 * len(months)  # the to_2025-09 rows of the panel never enter
    assert set(sc["month"]) == set(months)
    assert np.allclose(sc["log_capacity"], np.log(sc["capacity_mw"]))
    ps = sc.set_index("month")
    assert [bool(v) for v in ps.loc["2025-10", "post_switch"]] == [True] * 3
    assert [bool(v) for v in ps.loc["2025-09", "post_switch"]] == [False] * 3
    bad = _panel(months)
    bad.loc[bad["sample"] == "full", "log_capacity"] += 0.01
    with pytest.raises(ValueError, match="natural log"):
        fg.association_scatter(bad)
    with pytest.raises(ValueError, match="full"):
        fg.association_scatter(_panel(months)[lambda d: d["sample"] != "full"])


def test_association_fit_line_band_and_crossing():
    months = pd.period_range("2024-01", periods=27, freq="M").astype(str).tolist()
    panel, coef = _panel(months), _coef()
    fit = fg.association_fit(panel, coef)
    assert set(fit["quantity_type"]) == {"descriptive association; not causal"}
    assert set(fit["metric"]) == set(fg.METRICS)
    full = panel[panel["sample"] == "full"]
    for metric in fg.METRICS:
        f = fit[fit["metric"] == metric].reset_index(drop=True)
        r = coef[(coef["sample"] == "full") & (coef["metric"] == metric)].iloc[0]
        y_bar = float(full[metric].mean())
        x_bar = float(full["log_capacity"].mean())
        # the line is ybar + b * (x - xbar), so its slope is b
        slope = np.polyfit(f["log_capacity"], f["fit_eur_mwh"], 1)[0]
        assert slope == pytest.approx(r.coef_log_capacity)
        assert len(f) == fg.GRID_POINTS and f["log_capacity"].is_monotonic_increasing
        # the band is the two edge lines of the coefficient interval, ordered pointwise
        for i, x in enumerate(f["log_capacity"]):
            dx = x - x_bar
            lo = y_bar + min(r.ci95_lo, r.ci95_hi) * dx
            hi = y_bar + max(r.ci95_lo, r.ci95_hi) * dx
            assert f["band_lo_eur_mwh"].iloc[i] == pytest.approx(min(lo, hi))
            assert f["band_hi_eur_mwh"].iloc[i] == pytest.approx(max(lo, hi))
            assert min(lo, hi) <= f["fit_eur_mwh"].iloc[i] + 1e-9 <= max(lo, hi) + 1e-9


def test_association_fit_refuses_wrong_coefficient_table():
    months = pd.period_range("2024-01", periods=27, freq="M").astype(str).tolist()
    panel, coef = _panel(months), _coef()
    with pytest.raises(ValueError, match="full"):
        fg.association_fit(panel, coef[coef["sample"] != "full"])
    with pytest.raises(ValueError, match="exactly one"):
        fg.association_fit(panel, pd.concat([coef, coef.head(1)], ignore_index=True))
    with pytest.raises(ValueError, match="missing columns"):
        fg.association_fit(panel, coef.drop(columns=["block_len"]))


# ---------- captions ----------

def test_spreads_caption_states_design_and_writing_rules():
    months = pd.period_range("2024-01", periods=27, freq="M").astype(str).tolist()
    frame = fg.monthly_frame(_spreads(), _capacity(months))
    lines = fg.spreads_caption(frame)
    text = "\n".join(lines)
    _no_dash_punctuation(lines)
    assert "descriptive" in text and "observed" in text and "no causal claim" in text
    assert "Partial months are excluded" in text
    assert "quarter-hour basis is not plotted" in text
    assert fg.CRISIS[0] in text and fg.CRISIS[1] in text  # the crisis dummy window of A84
    assert "2025-10-01" in text  # the product switch
    assert "2022-05-11" in text  # the price cap change of delivery day
    assert fg.PRICE_ATTRIBUTION in text and "Marktstammdatenregister" in text
    assert "results/market/spreads_monthly.csv" in text
    assert "results/registry/capacity_monthly_national.csv" in text
    first, last = frame["month"].iloc[0], frame["month"].iloc[-1]
    assert f"{frame['battery_gross_mw'].iloc[0]:,.0f} MW in {first}" in text
    assert f"{frame['battery_gross_mw'].iloc[-1]:,.0f} MW in {last}" in text


@pytest.mark.parametrize("swap", [False, True], ids=["committed", "inverted"])
def test_association_caption_follows_the_committed_verdict(swap):
    lines = fg.association_caption(_coef(swap))
    text = "\n".join(lines)
    _no_dash_punctuation(lines)
    assert "descriptive association, not a causal effect" in text
    if swap:  # the caption follows the committed numbers, it never assumes them
        assert "sentence rule is met for at least one metric" in text
        assert "the intervals are in" in text
    else:
        assert "spans zero for every metric in both samples" in text
        assert "no association beyond the shared trend was found" in text
    assert f"blocks of 12 months, seed {SEED}" in text
    assert fg.PRICE_ATTRIBUTION in text and fg.PRODUCTION_ATTRIBUTION in text
    assert "results/market/association_panel_monthly.csv" in text


# ---------- figure data and figures (smoke, synthetic inputs) ----------

def test_write_figure_data_and_rebuild(tmp_path):
    months = pd.period_range("2024-01", periods=27, freq="M").astype(str).tolist()
    frame = fg.monthly_frame(_spreads(), _capacity(months))
    panel, coef = _panel(months), _coef()
    scatter, fit = fg.association_scatter(panel), fg.association_fit(panel, coef)
    written = fg.write_figure_data(frame, scatter, fit, tmp_path)
    assert [p.name for p in written] == ["figure_data_monthly.csv", "figure_data_association.csv",
                                         "figure_data_association_fit.csv"]
    monthly = pd.read_csv(tmp_path / "figure_data_monthly.csv")
    assert set(monthly["quantity_type"]) == {"observed"} and len(monthly) == len(frame)
    sc = pd.read_csv(tmp_path / "figure_data_association.csv")
    assert set(sc["quantity_type"]) == {"observed"}
    ft = pd.read_csv(tmp_path / "figure_data_association_fit.csv")
    assert set(ft["quantity_type"]) == {"descriptive association; not causal"}
    assert monthly["post_switch"].dtype == bool and sc["post_switch"].dtype == bool
    # the figures rebuild from the written tables plus the committed coefficient table alone
    redrawn = (fg.draw_spreads_vs_capacity(monthly, tmp_path)
               + fg.draw_association(sc, ft, coef, tmp_path))
    assert [p.name for p in redrawn] == ["spreads_vs_capacity.svg", "spreads_vs_capacity.png",
                                         "association_log_capacity.svg",
                                         "association_log_capacity.png"]


def test_figures_smoke(tmp_path):
    """Both figures are written, non-empty and carry no dash punctuation in the rendered text."""
    months = pd.period_range("2024-01", periods=27, freq="M").astype(str).tolist()
    frame = fg.monthly_frame(_spreads(), _capacity(months))
    panel, coef = _panel(months), _coef()
    scatter, fit = fg.association_scatter(panel), fg.association_fit(panel, coef)
    paths = (fg.draw_spreads_vs_capacity(frame, tmp_path)
             + fg.draw_association(scatter, fit, coef, tmp_path))
    assert {p.parent for p in paths} == {tmp_path}
    assert all(p.stat().st_size > 1000 for p in paths)
    assert (tmp_path / "spreads_vs_capacity.png").stat().st_size > 5000
    assert (tmp_path / "association_log_capacity.png").stat().st_size > 5000
    for name in ("spreads_vs_capacity", "association_log_capacity"):
        svg = (tmp_path / f"{name}.svg").read_text()
        assert "\u2014" not in svg and "\u2013" not in svg and " \u2212 " not in svg
    svg = (tmp_path / "association_log_capacity.svg").read_text()
    assert "descriptive association" in svg and "not a causal effect" in svg


def test_figures_rerun_is_byte_identical(tmp_path):
    """Two builds of the same inputs produce identical bytes (review phase-5-prep finding 19).

    The mechanism is the fixed SVG hash salt and the suppressed matplotlib date (module docstring);
    this test pins it against matplotlib changes.
    """
    def build(target):
        months = pd.period_range("2024-01", periods=27, freq="M").astype(str).tolist()
        frame = fg.monthly_frame(_spreads(), _capacity(months))
        panel, coef = _panel(months), _coef()
        scatter, fit = fg.association_scatter(panel), fg.association_fit(panel, coef)
        return fg.draw_spreads_vs_capacity(frame, target) + fg.draw_association(scatter, fit, coef, target)

    first, second = tmp_path / "a", tmp_path / "b"
    build(first)
    build(second)
    for name in ("spreads_vs_capacity.svg", "spreads_vs_capacity.png",
                 "association_log_capacity.svg", "association_log_capacity.png"):
        assert (first / name).read_bytes() == (second / name).read_bytes(), f"{name} differs between runs"
