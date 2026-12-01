"""Scan design options costing: aggregation over the planner, without network or real data.

Synthetic states stand in for the Natural Earth frame (KICKOFF rule 8: data/ may be absent).
State A and State B are adjacent and share one border cell, so the sum-versus-union caveat of
``scan_options`` is exercised on exact numbers.
"""

from __future__ import annotations

import json
import math

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from bo.imagery import scan_options as O
from bo.imagery import scan_plan as P
from bo.imagery.scan_plan import BenchRates

SYNTH = ("Synth A", "Synth B", "Synth C")
SCL_SOURCE = "results/imagery/scan_benchmark_saarland_scl.md"


@pytest.fixture(scope="module")
def rates():
    return P.bench_rates()  # the real committed benchmark file


@pytest.fixture()
def states():
    """A and B adjacent (they share cell x1), C 140 km away; all 10 km tall."""
    return gpd.GeoDataFrame(
        {"bundesland": list(SYNTH)},
        geometry=[box(0, 0, 30_000, 10_000), box(30_000, 0, 60_000, 10_000),
                  box(200_000, 0, 260_000, 10_000)], crs=P.GRID_CRS)


def _menu_kwargs():
    return {"track_b": ("Synth A", "Synth B"), "track_b_plus": SYNTH,
            "extra": ("Synth C",), "pilots": ("Synth A", "Synth C")}


def test_sum_matches_union_bytes_but_overcounts_tiles_and_pu(states, rates):
    """Border cells: bytes follow area inside the cells (sum = union), tiles and PU do not."""
    rows = O.build_rows(states, [rates], **_menu_kwargs())
    df = pd.DataFrame(rows)
    s = df[df.option == "B_trackb_sum"].iloc[0]
    u = df[df.option == "B_trackb_union"].iloc[0]
    assert s.n_tiles == 4 and u.n_tiles == 3  # the shared cell counts twice in the sum
    assert s.area_in_km2 == pytest.approx(u.area_in_km2)  # 600 km2 both ways
    assert s.pc_bytes == pytest.approx(u.pc_bytes)  # bytes follow the area, not the cell count
    assert s.pc_seconds == pytest.approx(u.pc_seconds)
    assert s.sh_pu == pytest.approx(u.sh_pu * 4.0 / 3.0)  # a border tile costs a full cell
    assert s.sh_requests == 4 and u.sh_requests == 3
    assert "border cell counts once per state" in s.note


def test_state_and_aggregate_rows_and_quantity_type(states, rates):
    rows = O.build_rows(states, [rates], **_menu_kwargs())
    df = pd.DataFrame(rows)
    assert list(df.scope[df.option == "state"]) == ["Synth A", "Synth B", "Synth C"]
    assert set(df.option) == {"state", "A_national", "B_trackb_sum", "B_trackb_union",
                              "B_trackb_plus_sum", "B_trackb_plus_union", "C_pilot_pair_sum"}
    assert (df.quantity_type == "planning").all()
    nat = df[df.option == "A_national"].iloc[0]
    assert nat.n_tiles == 6  # A, B and C cells; the gap between B and C has none
    pilot = df[df.option == "C_pilot_pair_sum"].iloc[0]
    assert pilot.n_tiles == 5 and pilot.area_in_km2 == pytest.approx(900.0)
    assert (df.anchor == "Bremen").all()  # the anchor state of the committed benchmark
    assert (df.anchor_source == "results/imagery/scan_benchmark.md").all()


def test_over_budget_flags_follow_the_caps(states, rates):
    rows = O.build_rows(states, [rates], caps=P.BudgetCaps(max_bytes=1.0, max_pu=1.0,
                                                           max_requests=1), **_menu_kwargs())
    df = pd.DataFrame(rows)
    assert df.over_budget.all()
    assert df.bytes_over.all() and df.pu_over.all() and df.requests_over.all()
    ok = O.build_rows(states, [rates], caps=P.BudgetCaps(max_bytes=1e12, max_pu=1e12,
                                                         max_requests=1e12), **_menu_kwargs())
    assert not pd.DataFrame(ok).over_budget.any()


def test_two_anchors_double_the_rows(states, rates):
    from bo.imagery.scan_plan import BenchRates

    other = BenchRates(state="Nowhere", area_km2=rates.area_km2, months=rates.months,
                       tiles=rates.tiles, items_read=2 * rates.items_read,
                       net_bytes=2 * rates.net_bytes, elapsed_s=2 * rates.elapsed_s,
                       scale=rates.scale, source="results/imagery/made_up.md")
    rows = O.build_rows(states, [rates, other], **_menu_kwargs())
    df = pd.DataFrame(rows)
    assert len(df) == 2 * 9  # 3 state rows and 6 aggregates, once per anchor
    assert set(df.anchor) == {"Bremen", "Nowhere"}
    doubled = df[(df.anchor == "Nowhere") & (df.option == "B_trackb_union")].iloc[0]
    base = df[(df.anchor == "Bremen") & (df.option == "B_trackb_union")].iloc[0]
    assert doubled.pc_bytes == pytest.approx(2 * base.pc_bytes)  # the anchor drives the rates
    assert doubled.sh_pu == pytest.approx(2 * base.sh_pu)  # items per tile-month double too


def test_menu_state_lists():
    assert len(O.TRACK_B_STATES) == 12 and len(set(O.TRACK_B_STATES)) == 12
    assert "Hessen" not in O.TRACK_B_STATES  # the brief's 12-state list omits it (open problem)
    assert O.TRACK_B_STATES_PLUS == O.TRACK_B_STATES + ("Hessen",)
    assert "Saarland" not in O.TRACK_B_STATES_PLUS  # its DOP is not usable (dop_sources.md)
    assert set(O.PILOT_STATES) == {"Saarland", "Brandenburg"}
    assert "Mecklenburg-Vorpommern" not in O.TRACK_B_STATES  # excluded 2026-11-19
    assert "Hamburg" not in O.TRACK_B_STATES  # aerial/satellite split unknown (dop_sources.md)


# ------------------------------------------------------------------ option D rows
def _scl_rates(rates, net_bytes, elapsed_s):
    """A stand-in for the SCL-only anchor: one layer read, its own measured bytes and clock."""
    return BenchRates(state="Saarland (SCL-only)", area_km2=rates.area_km2, months=rates.months,
                      tiles=rates.tiles, items_read=rates.items_read, net_bytes=net_bytes,
                      elapsed_s=elapsed_s, scale=rates.scale, bands=1, source=SCL_SOURCE)


def test_option_d_stage1_row_and_stage2_arithmetic(states, rates):
    scl = _scl_rates(rates, rates.net_bytes / 4.0, rates.elapsed_s / 4.0)
    rows = O.build_rows(states, [rates], scl=scl, **_menu_kwargs())
    df = pd.DataFrame(rows)
    d1 = df[df.option == O.D_STAGE1].iloc[0]
    assert d1.anchor == "Saarland (SCL-only)" and d1.anchor_source == SCL_SOURCE
    assert d1.scope == "Germany (union of federal states), SCL-only stage 1"
    assert d1.quantity_type == "planning" and d1.n_tiles == 6  # the national grid, A and B and C
    assert "candidates 0 by construction" in d1.note
    # stage 2: the f-arithmetic on the four-band anchor's own national plan (option A)
    a = df[df.option == "A_national"].iloc[0]
    labels = {f"D_stage2_f{f:g}": f for f in O.OPTION_D_FRACTIONS}
    assert set(labels) == set(df.option[df.option.str.startswith("D_stage2_f")])
    for label, f in labels.items():
        r = df[df.option == label].iloc[0]
        assert r.anchor == "Bremen"  # the four-band anchor, never the SCL one
        assert r.n_tiles == math.ceil(f * a.n_tiles)  # flagged whole cells
        assert r.sh_requests == math.ceil(f * a.sh_requests)
        assert r.area_in_km2 == pytest.approx(f * a.area_in_km2)
        assert r.pc_bytes == pytest.approx(f * a.pc_bytes)
        assert r.pc_seconds == pytest.approx(f * a.pc_seconds)
        assert r.sh_pu == pytest.approx(f * a.sh_pu)
        assert r.quantity_type == "planning"
        assert "f is a planning variable, not a measurement" in r.note
        if f == 1.0:
            assert r.pc_bytes == pytest.approx(a.pc_bytes)  # f = 1: the full four-band plan
            assert r.n_tiles == a.n_tiles
    # stage 1 uses one Sentinel Hub input band: a quarter of the same rates with four
    scl4 = BenchRates(state=scl.state, area_km2=scl.area_km2, months=scl.months, tiles=scl.tiles,
                      items_read=scl.items_read, net_bytes=scl.net_bytes,
                      elapsed_s=scl.elapsed_s, scale=scl.scale, source=scl.source, bands=4)
    plan4 = P.build_plan(P.boundary_geometry(states, "all"), 20.0, 12, scl4, P.BudgetCaps())
    assert d1.sh_pu == pytest.approx(plan4["totals"]["sh_pu"] / 4)
    assert d1.pc_bytes == pytest.approx(plan4["totals"]["pc_bytes"])  # bands change no PC figure


def test_option_d_fractions_are_the_planning_grid():
    assert O.OPTION_D_FRACTIONS == (0.05, 0.1, 0.25, 0.5, 1.0)


def test_no_option_d_rows_without_the_scl_anchor(states, rates):
    """A plain rerun keeps the menu's four-band form: option D needs both stages or none."""
    df = pd.DataFrame(O.build_rows(states, [rates], **_menu_kwargs()))
    assert len(df) == 9
    assert not df.option.str.startswith("D_").any()


def test_option_d_anchor_guards(states, rates):
    scl = _scl_rates(rates, 1, 1)
    with pytest.raises(ValueError, match="must be the four-band scan"):
        O.build_rows(states, [scl], **_menu_kwargs())  # an SCL anchor is not a menu anchor
    with pytest.raises(ValueError, match="must be the SCL-only scan"):
        O.build_rows(states, [rates], scl=rates, **_menu_kwargs())  # a four-band file as stage 1


def test_stage2_totals_round_tiles_up():
    t = O.stage2_totals({"totals": {"n_tiles": 1023, "area_in_km2": 1000.0, "pc_bytes": 10.0,
                                    "pc_seconds": 4.0, "sh_pu": 2.0, "sh_requests": 1023}}, 0.05)
    assert t["n_tiles"] == t["sh_requests"] == 52  # ceil(0.05 x 1023) = 52 whole cells
    assert t["pc_bytes"] == pytest.approx(0.5) and t["sh_pu"] == pytest.approx(0.1)


def test_subset_boundary_refuses_unknown_states(states):
    with pytest.raises(ValueError, match="unknown federal state"):
        O.subset_boundary(states, ("Synth A", "Nowhere"))


def test_cli_writes_the_csv(tmp_path, monkeypatch, states, rates, capsys):
    monkeypatch.setattr(O, "TRACK_B_STATES", ("Synth A", "Synth B"))
    monkeypatch.setattr(O, "TRACK_B_STATES_PLUS", SYNTH)
    monkeypatch.setattr(O, "EXTRA_STATES", ("Synth C",))
    monkeypatch.setattr(O, "PILOT_STATES", ("Synth A", "Synth C"))
    monkeypatch.setattr(O.scan_plan, "load_states", lambda: states)
    out = tmp_path / "options.csv"
    assert O.main(["--out", str(out)]) == 0
    df = pd.read_csv(out)
    assert list(df.columns) == O.COLUMNS
    assert len(df) == 9 and (df.quantity_type == "planning").all()  # 3 states, 6 aggregates
    assert f"wrote {out}" in capsys.readouterr().out


def _write_bench(path, state, bands=None, net_bytes=1e9, elapsed_s=60.0, items=12, area=100.0):
    """A benchmark file in the anchor format (title, area line, JSON block)."""
    j = {"net_bytes": int(net_bytes), "elapsed_s": elapsed_s, "months": 12, "tiles": 1,
         "items_read": items, "scale": 2, "n_candidates": 0}
    if bands is not None:
        j["bands"] = bands
    path.write_text(f"# National scan benchmark: {state}, 2024-01-01 to 2024-12-31\n\n"
                    f"- State outline: Natural Earth admin-1, area {area} km2 "
                    "(low accuracy, benchmark only).\n\n"
                    "```json\n" + json.dumps(j) + "\n```\n")
    return path


def test_cli_bench_scl_adds_the_option_d_rows(tmp_path, monkeypatch, states, rates, capsys):
    monkeypatch.setattr(O, "TRACK_B_STATES", ("Synth A", "Synth B"))
    monkeypatch.setattr(O, "TRACK_B_STATES_PLUS", SYNTH)
    monkeypatch.setattr(O, "EXTRA_STATES", ("Synth C",))
    monkeypatch.setattr(O, "PILOT_STATES", ("Synth A", "Synth C"))
    monkeypatch.setattr(O.scan_plan, "load_states", lambda: states)
    scl_md = _write_bench(tmp_path / "bench_scl.md", "Synth (SCL-only)", bands=1)
    out = tmp_path / "options_d.csv"
    assert O.main(["--out", str(out), "--bench-scl", str(scl_md)]) == 0
    df = pd.read_csv(out)
    assert (df.option == O.D_STAGE1).sum() == 1
    assert (df.option.str.startswith("D_stage2_f")).sum() == len(O.OPTION_D_FRACTIONS)
    assert len(df) == 9 + 1 + len(O.OPTION_D_FRACTIONS)
    d1 = df[df.option == O.D_STAGE1].iloc[0]
    assert d1.anchor == "Synth (SCL-only)" and (df.quantity_type == "planning").all()
    assert f"wrote {out}" in capsys.readouterr().out
    # a four-band file passed as --bench-scl is refused by name, nothing written
    four_md = _write_bench(tmp_path / "bench4.md", "Synth")
    out2 = tmp_path / "options_refused.csv"
    assert O.main(["--out", str(out2), "--bench-scl", str(four_md)]) == 3
    assert not out2.exists()
    assert "must be the SCL-only scan" in capsys.readouterr().err
