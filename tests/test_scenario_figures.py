"""Scenario figure module (bo.scenarios.figures): data preparation, captions, smoke test.

Everything runs on small synthetic tables shaped like the committed ones and writes into
``tmp_path``. No network, no real result file is touched.
"""

import numpy as np
import pandas as pd
import pytest

from bo.scenarios import figures as fg
from bo.scenarios import uncertainty as unc

MONTHS = pd.period_range("2025-08", periods=8, freq="M").astype(str).tolist()
RHO_MONTH = unc.COMMITMENT_SET_RHO_MONTH[unc.COMMITMENT_SET_PRIMARY]  # "2025-12"


def _bands(months=None) -> pd.DataFrame:
    """Stock bands shaped like construction_stock_bands.csv: both technologies, both variants,
    the three plan quantiles per (month, technology, variant) cell."""
    months = MONTHS if months is None else months
    n = len(months)
    rows = []
    for tech, mult in (("battery", 1.0), ("pv", 6.0)):
        base = mult * np.linspace(150.0, 2500.0, n)
        for variant, scales in ((fg.VARIANT_PRIMARY, (0.6, 1.0, 2.4)),
                                (fg.VARIANT_LOWER, (0.5, 0.9, 1.3))):
            for q, scale in zip((0.05, 0.5, 0.95), scales):
                mw = base * scale
                rows.append(pd.DataFrame({
                    "month": months,
                    "technology": tech,
                    "variant": variant,
                    "quantile": q,
                    "capacity_mw": mw,
                    "capacity_mwh": 2.1 * mw if tech == "battery" else 0.0,
                    "quantity_type": "modelled",
                    "n_draws": 60,
                    "n_blocks": 9,
                }))
    return pd.concat(rows, ignore_index=True)


COMMITMENTS = {
    unc.COMMITMENT_SET_PRIMARY: (54200.0, 142400.0),
    unc.COMMITMENT_SET_SECONDARY: (33900.0, 98800.0),
    unc.COMMITMENT_SET_2024_REVISED: (24748.858447488587, 46384.36482084691),
    unc.COMMITMENT_SET_2024_FIRST: (25000.0, 46000.0),
}


def _rho(decision: str = "inconclusive", primary_decision: str | None = None) -> pd.DataFrame:
    """Rho table shaped like pipeline_gap_rho.csv: the four registered sets in both units, the
    primary flag on exactly the primary cells. ``primary_decision`` inverts the committed verdict
    on the two primary cells; the caption must follow, never assume."""
    primary_decision = decision if primary_decision is None else primary_decision
    rows = []
    for name in fg.COMMITMENT_SET_ORDER:
        is_primary = name == unc.COMMITMENT_SET_PRIMARY
        dec = primary_decision if is_primary else decision
        for k, unit in enumerate(fg.UNITS):
            rho = 0.05 + 0.01 * k
            adj = 1.6 if is_primary else 1.0  # the Bonferroni interval is wider on the primary cells
            rows.append({
                "rho_month": fg.COMMITMENT_SET_RHO_MONTH[name],
                "technology": "battery",
                "variant": fg.VARIANT_PRIMARY,
                "commitment_set": name,
                "unit": unit,
                "is_primary": is_primary,
                "level": 0.975 if is_primary else 0.95,
                "exploratory": not is_primary,
                "rho": rho,
                "lo_95": rho - 0.03,
                "hi_95": rho + 0.35 * adj,
                "lo_adjusted": rho - 0.03 * adj,
                "hi_adjusted": rho + 0.55 * adj,
                "decision": dec,
                "commitments": COMMITMENTS[name][k],
                "commitments_quantity_type": "observed",
                "quantity_type": "modelled",
            })
    return pd.DataFrame(rows)


def _no_dash_punctuation(lines) -> None:
    for line in lines:
        assert " -- " not in line and " - " not in line
        assert "\u2014" not in line and "\u2013" not in line and "\u2212" not in line


# ---------- data preparation ----------

def test_constants_track_the_registered_rule():
    """The figures use exactly the registered sets, months and thresholds of the producer module
    (bo.scenarios.uncertainty, plan 7.5 and plan Section 10)."""
    assert fg.COMMITMENT_SET_ORDER == (unc.COMMITMENT_SET_PRIMARY, unc.COMMITMENT_SET_SECONDARY,
                                       unc.COMMITMENT_SET_2024_REVISED, unc.COMMITMENT_SET_2024_FIRST)
    assert fg.RHO_SUPPORTED_BELOW == unc.RHO_SUPPORTED_BELOW
    assert fg.RHO_AGAINST_ABOVE == unc.RHO_AGAINST_ABOVE


def test_stock_frame_keeps_exact_rows_and_columns():
    raw = _bands()
    out = fg.stock_frame(raw)
    assert list(out.columns) == list(fg.STOCK_COLUMNS)
    assert len(out) == len(raw)  # every row of the committed grid is plotted
    assert out["month"].tolist() == sorted(out["month"].tolist())
    # the row order is fixed, whatever the row order of the input is
    assert out.equals(fg.stock_frame(raw.sort_values("capacity_mw", ascending=False)))


def test_stock_frame_refuses_wrong_schema():
    raw = _bands()
    with pytest.raises(ValueError, match="missing columns"):
        fg.stock_frame(raw.drop(columns=["capacity_mwh"]))
    with pytest.raises(ValueError, match="technology"):
        fg.stock_frame(raw.replace({"technology": {"pv": "wind"}}))
    with pytest.raises(ValueError, match="variant"):
        fg.stock_frame(raw.replace({"variant": {fg.VARIANT_LOWER: "other"}}))
    with pytest.raises(ValueError, match="quantile"):
        fg.stock_frame(raw[raw["quantile"] != 0.95])
    with pytest.raises(ValueError, match="exactly once"):
        fg.stock_frame(pd.concat([raw, raw[raw["quantile"] == 0.5]], ignore_index=True))
    with pytest.raises(ValueError, match="grid"):
        fg.stock_frame(raw.drop(index=0))  # one quantile of one cell is missing
    with pytest.raises(ValueError, match="finite"):
        fg.stock_frame(raw.assign(capacity_mw=raw["capacity_mw"].where(raw["month"] != MONTHS[0])))
    with pytest.raises(ValueError, match="quantity_type"):
        fg.stock_frame(raw.assign(quantity_type="observed"))
    bad = raw.copy()
    bad.loc[0, "month"] = "2025-13"
    with pytest.raises(ValueError, match="calendar month"):
        fg.stock_frame(bad)


def test_rho_frame_orders_cells_and_keeps_figure_columns():
    out = fg.rho_frame(_rho())
    assert list(out.columns) == list(fg.RHO_FIGURE_COLUMNS)
    assert len(out) == 8
    # the primary set first, then the secondary, then the 2024 comparison, each in MW and MWh
    assert out["commitment_set"].tolist() == [s for s in fg.COMMITMENT_SET_ORDER for _ in fg.UNITS]
    assert out["unit"].tolist() == ["mw", "mwh"] * 4
    assert out["rho"].between(0, 1).all()


def test_rho_frame_refuses_wrong_schema():
    raw = _rho()
    with pytest.raises(ValueError, match="missing columns"):
        fg.rho_frame(raw.drop(columns=["lo_adjusted"]))
    with pytest.raises(ValueError, match="battery"):
        fg.rho_frame(raw.assign(technology="pv"))
    with pytest.raises(ValueError, match="recall_corrected"):
        fg.rho_frame(raw.assign(variant=fg.VARIANT_LOWER))
    with pytest.raises(ValueError, match="registered sets"):
        fg.rho_frame(raw.assign(commitment_set=raw["commitment_set"].replace(
            unc.COMMITMENT_SET_2024_FIRST, "2026_requests")))
    with pytest.raises(ValueError, match="unit"):
        fg.rho_frame(raw.assign(unit=raw["unit"].replace("mwh", "gw")))
    with pytest.raises(ValueError, match="one row per"):
        fg.rho_frame(pd.concat([raw, raw.head(1)], ignore_index=True))
    with pytest.raises(ValueError, match="is_primary"):
        fg.rho_frame(raw.assign(is_primary=~raw["is_primary"]))
    with pytest.raises(ValueError, match="registered month"):
        fg.rho_frame(raw.assign(rho_month="2026-12"))
    with pytest.raises(ValueError, match="between 0 and 1"):
        fg.rho_frame(raw.assign(rho=raw["rho"] + 1.0))
    with pytest.raises(ValueError, match="contain rho"):
        fg.rho_frame(raw.assign(hi_95=raw["rho"] - 0.01))
    with pytest.raises(ValueError, match="contain the plain"):
        fg.rho_frame(raw.assign(hi_adjusted=raw["hi_95"] - 0.01))
    with pytest.raises(ValueError, match="positive"):
        fg.rho_frame(raw.assign(commitments=raw["commitments"] * 0.0))
    with pytest.raises(ValueError, match="decision"):
        fg.rho_frame(raw.assign(decision=""))
    with pytest.raises(ValueError, match="observed"):
        fg.rho_frame(raw.assign(commitments_quantity_type="modelled"))
    with pytest.raises(ValueError, match="quantity_type"):
        fg.rho_frame(raw.assign(quantity_type="observed"))


# ---------- captions ----------

def test_stock_caption_states_design_and_writing_rules():
    frame = fg.stock_frame(_bands())
    lines = fg.stock_caption(frame, RHO_MONTH)
    text = "\n".join(lines)
    _no_dash_punctuation(lines)
    assert f"{MONTHS[0]} to {MONTHS[-1]}" in text
    assert "modelled construction stock U(t)" in text
    assert "5th to 95th percentile band" in text  # the quantile values come from the frame
    assert "not recall-corrected" in text and "battery detector is not estimable" in text
    assert "full recall uncertainty" in text
    assert "lower bound" in text
    assert "The PV stock is recall-corrected" in text
    assert RHO_MONTH in text
    assert "no causal claim" in text and "stock estimate" in text
    assert "results/scenarios/construction_stock_bands.csv" in text
    assert "results/scenarios/pipeline_gap_rho.csv" in text
    assert "results/scenarios/figure_data_stock.csv" in text


@pytest.mark.parametrize("swap", [False, True], ids=["committed", "inverted"])
def test_rho_caption_follows_the_committed_verdict(swap):
    raw = _rho(primary_decision="supported (much smaller)" if swap else None)
    lines = fg.rho_caption(fg.rho_frame(raw))
    text = "\n".join(lines)
    _no_dash_punctuation(lines)
    assert "one row per commitment set and unit" in text
    assert (f"{fg.COMMITMENT_SET_RHO_MONTH[unc.COMMITMENT_SET_PRIMARY]} for the 2025 sets" in text
            and f"{fg.COMMITMENT_SET_RHO_MONTH[unc.COMMITMENT_SET_2024_REVISED]} for the 2024 sets"
            in text)
    assert "modelled (quantity_type modelled)" in text
    assert "plan 7.5 rule reads supported if the adjusted upper bound is below 0.25" in text
    assert "evidence against if the adjusted lower bound is at least 0.5" in text
    assert fg.COMMITMENTS_WORDING in text
    for name in fg.COMMITMENT_SET_ORDER:  # the commitments values come from the frame, per row group
        mw, mwh = COMMITMENTS[name]
        assert f"{name.replace('_', ' ')} {mw:,.0f} MW and {mwh:,.0f} MWh" in text
    if swap:  # the caption follows the committed decisions, it never assumes them
        assert "reads supported (much smaller) for the primary cells" in text
        assert "inconclusive for every secondary cell" in text
    else:
        assert ("reads inconclusive for the primary cells (2025 including older requests, MW and MWh) "
                "and for every secondary cell" in text)
    assert "results/scenarios/pipeline_gap_rho.csv" in text
    assert "results/scenarios/figure_data_rho.csv" in text


def test_rho_caption_refuses_ambiguous_months():
    frame = fg.rho_frame(_rho())
    frame.loc[frame["commitment_set"] == unc.COMMITMENT_SET_2024_FIRST, "rho_month"] = "2024-11"
    with pytest.raises(ValueError, match="unique per survey year"):
        fg.rho_caption(frame)


# ---------- figure data and figures (smoke, synthetic inputs) ----------

def test_write_figure_data_and_rebuild(tmp_path):
    stock, rho = fg.stock_frame(_bands()), fg.rho_frame(_rho())
    written = fg.write_figure_data(stock, rho, tmp_path)
    assert [p.name for p in written] == ["figure_data_stock.csv", "figure_data_rho.csv"]
    stock_csv = pd.read_csv(tmp_path / "figure_data_stock.csv")
    assert list(stock_csv.columns) == list(fg.STOCK_COLUMNS)
    assert len(stock_csv) == len(stock)
    rho_csv = pd.read_csv(tmp_path / "figure_data_rho.csv")
    assert list(rho_csv.columns) == list(fg.RHO_FIGURE_COLUMNS)
    assert len(rho_csv) == len(rho)
    # the figures rebuild from the written tables alone (plus the registered constants)
    redrawn = fg.draw_stock_bands(stock_csv, RHO_MONTH, tmp_path) + fg.draw_pipeline_gap_rho(rho_csv,
                                                                                             tmp_path)
    assert [p.name for p in redrawn] == ["construction_stock_bands.svg",
                                         "construction_stock_bands.png",
                                         "pipeline_gap_rho.svg", "pipeline_gap_rho.png"]


def test_figures_smoke(tmp_path):
    """Both figures are written, non-empty and carry no dash punctuation in the rendered text."""
    stock, rho = fg.stock_frame(_bands()), fg.rho_frame(_rho())
    written = (fg.draw_stock_bands(stock, RHO_MONTH, tmp_path)
               + fg.draw_pipeline_gap_rho(rho, tmp_path))
    assert {p.parent for p in written} == {tmp_path}
    assert all(p.stat().st_size > 1000 for p in written)
    assert (tmp_path / "construction_stock_bands.png").stat().st_size > 5000
    assert (tmp_path / "pipeline_gap_rho.png").stat().st_size > 5000
    for name in ("construction_stock_bands", "pipeline_gap_rho"):
        svg = (tmp_path / f"{name}.svg").read_text()
        assert "\u2014" not in svg and "\u2013" not in svg and " \u2212 " not in svg
    svg = (tmp_path / "pipeline_gap_rho.svg").read_text()
    assert "inconclusive" in svg and fg.COMMITMENTS_WORDING in svg
    svg = (tmp_path / "construction_stock_bands.svg").read_text()
    assert "recall-corrected" in svg and "no causal claim" in svg


def test_figures_rerun_is_byte_identical(tmp_path):
    """Two builds of the same inputs produce identical bytes (fixed SVG hash salt, suppressed
    matplotlib date; module docstring). This test pins it against matplotlib changes."""

    def build(target):
        stock, rho = fg.stock_frame(_bands()), fg.rho_frame(_rho())
        return (fg.draw_stock_bands(stock, RHO_MONTH, target)
                + fg.draw_pipeline_gap_rho(rho, target))

    first, second = tmp_path / "a", tmp_path / "b"
    build(first)
    build(second)
    for name in ("construction_stock_bands.svg", "construction_stock_bands.png",
                 "pipeline_gap_rho.svg", "pipeline_gap_rho.png"):
        assert (first / name).read_bytes() == (second / name).read_bytes(), f"{name} differs"
