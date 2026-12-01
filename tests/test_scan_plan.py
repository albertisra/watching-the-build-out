"""Phase 5 scan planner: grid, cost projection and budget guards, without network or data.

The committed benchmark file results/imagery/scan_benchmark.md is used as the real measured
anchor. Boundaries are synthetic because the Natural Earth state polygons under data/raw are
a symlink that may be absent (KICKOFF rule 8).
"""

from __future__ import annotations

import ast
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from bo import paths
from bo.imagery import scan_plan as P

# Libraries plan mode must not use. urllib and socket are excluded here because geopandas
# pulls urllib.request transitively through pyproj (import only, no I/O); the module source
# check below still forbids them in scan_plan itself.
NETWORK_MODULES = ("requests", "rasterio", "pystac_client", "planetary_computer")
NETWORK_TOP = set(NETWORK_MODULES) | {"urllib", "socket"}


@pytest.fixture(scope="module")
def rates():
    return P.bench_rates()  # the real committed benchmark file


@pytest.fixture()
def states():
    """Two disjoint synthetic federal states, 55 x 35 km each, 200 km apart."""
    return gpd.GeoDataFrame(
        {"bundesland": ["Synthetic A", "Synthetic B"]},
        geometry=[box(0, 0, 55_000, 35_000), box(200_000, 0, 255_000, 35_000)], crs=P.GRID_CRS)


# ------------------------------------------------------------------ benchmark file
def test_parse_benchmark_reads_the_committed_file(rates):
    assert rates.state  # the benchmark state named in the title
    assert rates.area_km2 > 0 and rates.months > 0 and rates.tiles > 0
    assert rates.net_bytes > 0 and rates.elapsed_s > 0
    assert rates.items_read > 0 and rates.res_m == 10.0 * rates.scale
    assert rates.source == "results/imagery/scan_benchmark.md"  # repo-relative source name
    assert Path(P.BENCH_MD).exists()


def test_parse_benchmark_missing_anchor_raises(tmp_path):
    f = tmp_path / "broken.md"
    f.write_text("# National scan benchmark: Nowhere\n\nno JSON block, no area line\n")
    with pytest.raises(ValueError):
        P.parse_benchmark(f)
    f.write_text("# t\n\n```json\n{\"net_bytes\": 1}\n```\n")  # JSON without the setup area
    with pytest.raises(ValueError):
        P.parse_benchmark(f)


def test_bands_key_sets_the_sentinel_hub_input_band_count(tmp_path, rates):
    """An SCL-only anchor (bands = 1 in its JSON block) sets the Sentinel Hub input band count;
    a benchmark file without the key means the four-band scan. The band count changes no
    Planetary Computer figure: bytes and seconds come from the anchor's own measurement."""
    assert rates.bands == P.SH_SCAN_INPUT_BANDS  # the committed four-band files carry no key
    f = tmp_path / "bench_scl.md"
    j = {"net_bytes": 1_000, "elapsed_s": 2.0, "months": 12, "tiles": 2, "items_read": 96,
         "scale": 2, "n_candidates": 0, "bands": 1}
    f.write_text("# National scan benchmark: Nowhere (SCL-only), 2024-01-01 to 2024-12-31\n\n"
                 "- State outline: Natural Earth admin-1, area 100 km2 (low accuracy).\n\n"
                 "```json\n" + json.dumps(j) + "\n```\n")
    r1 = P.bench_rates(f)
    assert r1.bands == 1 and r1.state == "Nowhere (SCL-only)"
    r4 = P.BenchRates(state=r1.state, area_km2=r1.area_km2, months=r1.months, tiles=r1.tiles,
                      items_read=r1.items_read, net_bytes=r1.net_bytes,
                      elapsed_s=r1.elapsed_s, scale=r1.scale, source=r1.source, bands=4)
    caps = P.BudgetCaps(max_bytes=1e12, max_pu=1e12, max_requests=1e12)
    b = box(0, 0, 20_000, 20_000)  # one full 20 km cell
    p1, p4 = P.build_plan(b, 20.0, 12, r1, caps), P.build_plan(b, 20.0, 12, r4, caps)
    assert p1["totals"]["sh_pu"] == pytest.approx(p4["totals"]["sh_pu"] / 4)  # one input band
    assert p1["totals"]["pc_bytes"] == pytest.approx(p4["totals"]["pc_bytes"])
    assert p1["totals"]["pc_seconds"] == pytest.approx(p4["totals"]["pc_seconds"])
    assert P.sh_projection(20.0, 12, r1, bands=4)[0] == pytest.approx(p4["totals"]["sh_pu"])  # override
    assert P.sh_projection(20.0, 12, r1)[0] == pytest.approx(p1["totals"]["sh_pu"])  # anchor default


# ------------------------------------------------------------------ tile grid
def test_tile_grid_counts_and_area_math():
    g = P.tile_grid(box(0, 0, 55_000, 35_000), 20.0)  # 55 x 35 km
    assert len(g) == 6  # 3 x 2 cells
    assert (g.tile_area_km2 == 400.0).all()
    assert g.area_in_km2.sum() == pytest.approx(1925.0)  # nothing clipped away, nothing doubled
    corner = g[(g.cell_x == 2) & (g.cell_y == 0)].iloc[0]  # 15 of 20 km inside in x
    assert corner.area_in_km2 == pytest.approx(300.0)
    assert (corner.centroid_x_m, corner.centroid_y_m) == (50_000, 10_000)
    edge_only = P.tile_grid(box(0, 0, 20_000, 20_000), 20.0)  # the next cell only touches
    assert len(edge_only) == 1


def test_tile_grid_rejects_other_cell_sizes():
    with pytest.raises(ValueError):
        P.tile_grid(box(0, 0, 55_000, 35_000), 30.0)


def test_state_filter_picks_the_right_tiles(states):
    ga = P.boundary_geometry(states, "Synthetic A")
    tiles_a = P.tile_grid(ga, 20.0)
    assert len(tiles_a) == 6
    assert tiles_a.area_in_km2.sum() == pytest.approx(1925.0)
    assert (tiles_a.centroid_x_m < 60_000).all()  # no tile reaches into state B
    tiles_all = P.tile_grid(P.boundary_geometry(states, "all"), 20.0)
    assert len(tiles_all) == 12  # both states, the gap between them has no tiles
    assert tiles_all.area_in_km2.sum() == pytest.approx(2 * 1925.0)
    with pytest.raises(ValueError):
        P.boundary_geometry(states, "Nowhere")


# ------------------------------------------------------------------ cost projection
def test_cost_scaling_reproduces_the_benchmark_numbers(rates):
    """A boundary with the benchmark area and window reproduces the measured totals."""
    side = math.sqrt(rates.area_km2) * 1000.0
    plan = P.build_plan(box(0, 0, side, side), 20.0, rates.months, rates, P.BudgetCaps())
    assert plan["totals"]["pc_bytes"] == pytest.approx(rates.net_bytes, rel=1e-6)
    assert plan["totals"]["pc_seconds"] == pytest.approx(rates.elapsed_s, rel=1e-6)
    doubled = P.build_plan(box(0, 0, side, side), 20.0, rates.months * 2, rates, P.BudgetCaps())
    assert doubled["totals"]["pc_bytes"] == pytest.approx(2 * rates.net_bytes, rel=1e-6)


def test_pc_projection_is_linear_per_tile(rates):
    plan = P.build_plan(box(0, 0, 55_000, 35_000), 20.0, rates.months, rates, P.BudgetCaps())
    t = plan["tiles"]
    assert (t.pc_bytes == t.area_in_km2 * rates.bytes_per_km2_month * rates.months).all()
    assert (t.pc_seconds == t.area_in_km2 * rates.seconds_per_km2_month * rates.months).all()


def test_sh_pu_core_matches_the_probe_measurement():
    """shcost.py documents 6.083 PU measured for 146 samples and 8 input bands on a 64 x 64
    chip; the planner rescales that same model to tile requests."""
    assert P.sh_pu(64.0, 146.0, 8) == pytest.approx(6.083, abs=2e-3)


def test_sh_projection_requests_and_pu(rates):
    from bo.imagery.shcost import PU_PER_SAMPLE_BAND

    pu, req = P.sh_projection(20.0, rates.months, rates)
    px = (20_000.0 / rates.res_m) ** 2
    samples = rates.items_per_tile_month * rates.months
    assert pu == pytest.approx(PU_PER_SAMPLE_BAND * P.SH_SCAN_INPUT_BANDS * samples * px / P.CHIP_PX)
    assert req == 1
    assert P.sh_projection(20.0, 25, rates)[1] == 3  # 25 months span three calendar years
    with pytest.raises(ValueError):
        P.sh_projection(20.0, 0, rates)


# ------------------------------------------------------------------ budget guards
def test_over_budget_guard_triggers_exactly_at_the_caps(rates):
    boundary = box(0, 0, 55_000, 35_000)
    at = P.build_plan(boundary, 20.0, rates.months, rates, P.BudgetCaps())
    tb, tp, tr = at["totals"]["pc_bytes"], at["totals"]["sh_pu"], at["totals"]["sh_requests"]
    exactly = P.BudgetCaps(max_bytes=tb, max_pu=tp, max_requests=tr)
    plan = P.build_plan(boundary, 20.0, rates.months, rates, exactly)
    assert not plan["flags"]["over_budget"]  # exactly at the cap is inside (strict guard)
    assert not any(plan["flags"][k] for k in ("bytes_over", "pu_over", "requests_over"))
    below = P.BudgetCaps(max_bytes=tb * (1 - 1e-9), max_pu=tp * (1 - 1e-9),
                         max_requests=tr - 0.5)
    plan = P.build_plan(boundary, 20.0, rates.months, rates, below)
    assert plan["flags"]["over_budget"]
    assert all(plan["flags"][k] for k in ("bytes_over", "pu_over", "requests_over"))
    only_bytes = P.BudgetCaps(max_bytes=tb - 1, max_pu=tp * 10, max_requests=tr * 10)
    plan = P.build_plan(boundary, 20.0, rates.months, rates, only_bytes)
    assert plan["flags"]["over_budget"] and plan["flags"]["bytes_over"]
    assert not plan["flags"]["pu_over"] and not plan["flags"]["requests_over"]
    with pytest.raises(ValueError):
        P.build_plan(boundary, 20.0, 0, rates, P.BudgetCaps())


# ------------------------------------------------------------------ output table
def test_plan_frame_totals_source_and_flags(rates):
    plan = P.build_plan(box(0, 0, 55_000, 35_000), 20.0, 12, rates, P.BudgetCaps())
    f = P.plan_frame(plan)
    assert list(f.columns) == P.COLUMNS
    total = f[f.tile_id == "TOTAL"].iloc[0]
    tiles = f[f.tile_id != "TOTAL"]
    assert len(tiles) == plan["totals"]["n_tiles"]
    assert total.pc_bytes == tiles.pc_bytes.sum()  # the TOTAL row is the sum of the rows
    assert (f.quantity_type == "planning").all()
    assert "scan_benchmark" in total.source and "shcost" in total.source
    assert "linear" in total.note
    assert (f.over_budget == plan["flags"]["over_budget"]).all()
    assert (tiles.months == 12).all()


def test_scope_centroids_are_tile_centres_not_area_centroids():
    """The only coordinates are grid cell centres; a sliver boundary does not move them."""
    g = P.tile_grid(box(0, 0, 500, 500), 20.0)  # 0.25 km2 in the corner of one 20 km cell
    assert len(g) == 1
    row = g.iloc[0]
    assert (row.centroid_x_m, row.centroid_y_m) == (10_000, 10_000)
    assert row.area_in_km2 == pytest.approx(0.25)
    assert "geometry" not in g.columns
    assert not any(c in g.columns for c in ("lat", "lon", "site", "x", "y"))


def test_write_plan_roundtrip(tmp_path, rates):
    plan = P.build_plan(box(0, 0, 55_000, 35_000), 20.0, 12, rates, P.BudgetCaps())
    out = P.write_plan(plan, tmp_path / "plan.csv")
    df = pd.read_csv(out)
    assert len(df) == plan["totals"]["n_tiles"] + 1
    assert P.PLAN_CSV == paths.RESULTS / "imagery" / "scan_national_plan.csv"


# ------------------------------------------------------------------ CLI
def test_cli_guards_and_writes(tmp_path, monkeypatch, states, rates, capsys):
    monkeypatch.setattr(P, "load_states", lambda: states)
    out = tmp_path / "plan.csv"
    tiny = ["--state", "Synthetic A", "--max-gb", "0.0001", "--out", str(out)]
    assert P.main([*tiny, "--write"]) == 2  # over budget: refused, nothing written
    assert not out.exists()
    assert P.main([*tiny, "--allow-over-budget", "--write"]) == 0  # printed, still no write
    assert not out.exists()
    assert "Over budget: yes" in capsys.readouterr().out
    ok = ["--state", "Synthetic A", "--max-gb", "50000", "--max-pu", "1e9",
          "--max-requests", "1e9", "--out", str(out)]
    assert P.main(ok) == 0  # within budget but no --write: nothing on disk
    assert not out.exists()
    assert P.main([*ok, "--write"]) == 0
    assert out.exists()
    df = pd.read_csv(out)
    assert (df.tile_id == "TOTAL").sum() == 1
    assert "Over budget: no" in capsys.readouterr().out


def test_cli_summary_states_the_grid_scope(tmp_path, monkeypatch, states, rates, capsys):
    monkeypatch.setattr(P, "load_states", lambda: states)
    assert P.main(["--state", "all", "--out", str(tmp_path / "p.csv")]) == 0
    out = capsys.readouterr().out
    assert "transparent regular square grid" in out
    assert "No grid infrastructure" in out
    assert "quantity_type = planning" in out
    assert "Synthetic" not in out  # the national label, not a state name


def test_both_sentinel_hub_caps_cite_the_author_rule(tmp_path, monkeypatch, states, rates, capsys):
    """PU and requests share the author rule of 2026-11-18 (docs/STATUS.md, decisions): up to 9,500 of the
    free 10,000 per calendar month; neither cap is a planner-invented margin (review finding 2)."""
    monkeypatch.setattr(P, "load_states", lambda: states)
    assert P.main(["--state", "all", "--out", str(tmp_path / "p.csv")]) == 0
    out = capsys.readouterr().out
    assert "Sentinel Hub PU per month (author rule 2026-11-18)" in out
    assert "Sentinel Hub requests per month (author rule 2026-11-18)" in out
    assert P.MAX_PU == P.MAX_REQUESTS == 9_500


# ------------------------------------------------------------------ purity: plan mode has no network
def test_module_import_pulls_no_network_libraries():
    code = ("import sys\n"
            "import bo.imagery.scan_plan\n"
            f"bad = sorted(m for m in {NETWORK_MODULES!r} "
            "if any(k == m or k.startswith(m + '.') for k in sys.modules))\n"
            "print(','.join(bad))\n"
            "sys.exit(1 if bad else 0)\n")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    r = subprocess.run([sys.executable, "-c", code], cwd=paths.REPO_ROOT, env=env,
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr


def test_full_plan_runs_without_opening_a_socket(tmp_path):
    """A complete plan (grid, both cost models, guards, summary, CSV) with sockets blocked.
    A raising subclass keeps ssl's ``class SSLSocket(socket)`` importable, so this blocks any
    socket creation, not just calls through one name."""
    out = (tmp_path / "p.csv").as_posix()
    code = (
        "import socket\n"
        "class _NoSocket(socket.socket):\n"
        "    def __init__(self, *a, **k):\n"
        "        raise AssertionError('network I/O in plan mode')\n"
        "socket.socket = _NoSocket\n"
        "socket.create_connection = lambda *a, **k: (_ for _ in ()).throw("
        "AssertionError('network I/O in plan mode'))\n"
        "from shapely.geometry import box\n"
        "from bo.imagery import scan_plan as P\n"
        "r = P.bench_rates()\n"
        "plan = P.build_plan(box(0, 0, 55000, 35000), 20.0, 12, r, P.BudgetCaps())\n"
        f"P.write_plan(plan, '{out}')\n"
        "P.markdown_summary(plan, 'Synthetic')\n"
        "print(plan['totals']['n_tiles'])\n")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    r = subprocess.run([sys.executable, "-c", code], cwd=paths.REPO_ROOT, env=env,
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert int(r.stdout.strip()) == 6


def test_no_toplevel_network_imports_in_module_source():
    tree = ast.parse(Path(P.__file__).read_text())
    for node in tree.body:
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        for n in names:
            assert n.split(".")[0] not in NETWORK_TOP, f"top-level import of {n}"
