"""Scan benchmark CLI: variants, output-path resolution and file writing, without network access.

``run_scan`` is stubbed and ``german_states`` is replaced with a synthetic frame, so nothing
here touches Planetary Computer (KICKOFF rule 12). The committed Bremen benchmark must never
be clobbered by a per-state run: that rule is what these tests pin down. The SCL-only variant
(``--bands scl``, option D stage 1) gets the same guarantees: its own default path, its own
quota log stage, only the SCL layer in the strip reader, the candidate rule not run, and a
benchmark text that says both. The default variant's template is pinned byte for byte against
the committed Saarland file, because the planner parses that format.
"""

from __future__ import annotations

import json
import re
from types import SimpleNamespace

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from shapely.geometry import box

from bo import paths
from bo.imagery import scan, scan_cli
from bo.imagery.scan import ScanConfig

SAARLAND_MD = paths.RESULTS / "imagery" / "scan_benchmark_saarland.md"


def _states(state="Synth"):
    return gpd.GeoDataFrame({"bundesland": [state]}, geometry=[box(6.0, 50.0, 7.0, 51.0)],
                            crs=4326)


def _summ(bands=None):
    """A run_scan summary in the shape run_scan returns (keys and order included)."""
    summ = {"tiles": 1, "items_read": 2, "elapsed_s": 1.0, "net_bytes": 100,
            "n_candidates": 0, "months": 12, "scale": 2,
            "delta": {"net_tunnels": 1, "cog_opens": 1, "cog_window_reads": 1,
                      "stac_searches": 1, "decoded_bytes": 10}}
    if bands is not None:
        summ["bands"] = bands
    return summ


def test_bremen_default_keeps_the_committed_fixed_path():
    """The historical default invocation writes the historical fixed file."""
    assert scan_cli.benchmark_out_path("Bremen") == paths.RESULTS / "imagery" / "scan_benchmark.md"
    assert scan_cli.BENCH_OUT == paths.RESULTS / "imagery" / "scan_benchmark.md"


def test_other_states_default_to_a_state_suffixed_file():
    p = scan_cli.benchmark_out_path("Saarland")
    assert p == paths.RESULTS / "imagery" / "scan_benchmark_saarland.md"
    assert p != scan_cli.benchmark_out_path("Bremen")  # cannot clobber the committed anchor
    assert p.parent == scan_cli.BENCH_OUT.parent


def test_umlaut_and_hyphen_states_slug_to_filenames():
    assert scan_cli._slug("Baden-Württemberg") == "baden_wuerttemberg"
    assert scan_cli._slug("Mecklenburg-Vorpommern") == "mecklenburg_vorpommern"
    assert scan_cli._slug("Nordrhein-Westfalen") == "nordrhein_westfalen"
    assert scan_cli._slug("Saarland") == "saarland"


def test_explicit_out_wins_for_every_state():
    assert scan_cli.benchmark_out_path("Bremen", "x/y.md").as_posix() == "x/y.md"
    assert scan_cli.benchmark_out_path("Saarland", "x/y.md").as_posix() == "x/y.md"
    assert scan_cli.benchmark_out_path("Saarland", "x/y.md", "scl").as_posix() == "x/y.md"


# ------------------------------------------------------------------ band-set variants
def test_default_is_the_four_band_run_and_scl_drops_only_the_reflectance_bands():
    """--bands scl changes only the band set: grid, cloud filter, strips and rule parameters
    stay those of the four-band scan, so the two benchmarks share everything but the bands."""
    assert ScanConfig().bands == ("B04", "B08", "B11")  # plus SCL: the four-layer scan
    assert scan_cli.scan_config().bands == ("B04", "B08", "B11")
    scl = scan_cli.scan_config("scl")
    assert scl.bands == ()  # SCL is read before the loop, so () means the SCL layer only
    full = ScanConfig()
    for f in ("scale", "strip_rows", "max_scene_cloud", "n_base", "n_recent", "ndvi_base_min",
              "ndvi_drop", "min_clear_months", "min_px", "max_px"):
        assert getattr(scl, f) == getattr(full, f)
    assert scan_cli.stage_name("full") == "scan_benchmark"  # the committed stage name is unchanged
    assert scan_cli.stage_name("scl") == "scan_benchmark_scl"  # its own quota log row


def test_unknown_band_variant_is_refused():
    with pytest.raises(ValueError, match="bands must be one of"):
        scan_cli.scan_config("B12")


def test_scl_default_path_cannot_clobber_a_four_band_benchmark():
    """The SCL-only variant adds _scl to its default name for every state, Bremen included."""
    for state in ("Bremen", "Saarland", "Baden-Württemberg"):
        p = scan_cli.benchmark_out_path(state, bands="scl")
        assert p != scan_cli.benchmark_out_path(state)  # never the four-band file
        assert p.name == f"scan_benchmark_{scan_cli._slug(state)}_scl.md"
        assert p.parent == scan_cli.BENCH_OUT.parent
    assert scan_cli.benchmark_out_path("Bremen", bands="scl") != scan_cli.BENCH_OUT
    assert (scan_cli.benchmark_out_path("Saarland", bands="scl")
            == paths.RESULTS / "imagery" / "scan_benchmark_saarland_scl.md")


def test_scl_variant_strip_reader_reads_only_the_scl_layer(monkeypatch):
    """The strip reader touches only the SCL asset under the SCL-only config; the default
    reads SCL plus the three reflectance bands."""
    reads = []

    def fake_read(href, window, out_hw, resampling):
        reads.append(href)
        return np.full(out_hw, 4, np.uint8)  # SCL class 4, clear under rule A5

    monkeypatch.setattr(scan, "_read", fake_read)
    monkeypatch.setattr(scan, "dn_to_reflectance", lambda dn, bl: dn.astype(np.float32))

    def item():
        return SimpleNamespace(
            assets={"SCL": SimpleNamespace(href="scl.tif"),
                    "B04": SimpleNamespace(href="b04.tif"),
                    "B08": SimpleNamespace(href="b08.tif"),
                    "B11": SimpleNamespace(href="b11.tif")},
            properties={"s2:processing_baseline": "05.00"})

    out = scan.read_scene_strip(item(), 0, 4, 0, 4, scan_cli.scan_config("scl"))
    assert reads == ["scl.tif"]  # one read, the SCL layer only
    assert list(out) == ["clear"]  # no reflectance key exists to composite
    reads.clear()
    scan.read_scene_strip(item(), 0, 4, 0, 4, scan_cli.scan_config())
    assert reads == ["scl.tif", "b04.tif", "b08.tif", "b11.tif"]  # the four-band order


def test_scan_part_skips_the_candidate_rule_in_the_scl_variant(monkeypatch):
    """With no reflectance bands the candidate rule is not run at all (it needs NDVI and B11),
    so no candidate can be produced; the default variant still runs it on the empty series."""
    called = []
    monkeypatch.setattr(scan, "candidate_mask",
                        lambda *a: called.append(1) or np.zeros((1, 1), bool))
    tr = rasterio.Affine(10.0, 0, 400_000, 0, -10.0, 5_000_000)
    bounds = (400_000, 4_999_800, 400_100, 5_000_000)  # 5 x 10 cells of the 20 m grid
    rows = scan.scan_part({}, ["2024-01"], bounds, tr, (200, 200), scan_cli.scan_config("scl"))
    assert rows == [] and called == []  # the rule was not run, candidates 0 by construction
    scan.scan_part({}, ["2024-01"], bounds, tr, (200, 200), scan_cli.scan_config())
    assert called == [1]  # the default runs the rule (no candidate on an all-NaN series)


# ------------------------------------------------------------------ CLI file writing
def test_cli_writes_the_requested_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(scan_cli, "german_states", lambda: _states())
    monkeypatch.setattr(paths, "PROCESSED", tmp_path)  # candidate polygons stay in the test dir
    seen = {}

    def fake_run(parts, start, end, cfg, stage="scan_benchmark"):
        seen["cfg"], seen["stage"] = cfg, stage
        return gpd.GeoDataFrame(), _summ()

    monkeypatch.setattr(scan_cli, "run_scan", fake_run)
    out = tmp_path / "bench.md"
    scan_cli.main(["--state", "Synth", "--start", "2024-01-01", "--end", "2024-12-31",
                   "--out", str(out)])
    text = out.read_text()
    assert "# National scan benchmark: Synth, 2024-01-01 to 2024-12-31" in text
    assert "Reduced band set: B04, B08, B11 and SCL" in text
    assert "stage `scan_benchmark`" in text
    assert seen["cfg"].bands == ("B04", "B08", "B11")  # no --bands: the four-band run
    assert seen["stage"] == "scan_benchmark"  # the committed stage name is unchanged
    assert f"wrote {out}" in capsys.readouterr().out
    assert not (tmp_path / "scan").exists() or not list((tmp_path / "scan").iterdir())


def test_cli_scl_variant_writes_its_own_benchmark_text(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(scan_cli, "german_states", lambda: _states())
    monkeypatch.setattr(paths, "PROCESSED", tmp_path)
    seen = {}

    def fake_run(parts, start, end, cfg, stage="scan_benchmark"):
        seen["cfg"], seen["stage"] = cfg, stage
        return gpd.GeoDataFrame(), _summ(bands=1)

    monkeypatch.setattr(scan_cli, "run_scan", fake_run)
    out = tmp_path / "bench_scl.md"
    scan_cli.main(["--state", "Synth", "--start", "2024-01-01", "--end", "2024-12-31",
                   "--bands", "scl", "--out", str(out)])
    text = out.read_text()
    assert seen["cfg"].bands == ()  # the variant reaches run_scan as the SCL-only config
    assert seen["stage"] == "scan_benchmark_scl"  # its own quota log row
    assert "# National scan benchmark: Synth (SCL-only), 2024-01-01 to 2024-12-31" in text
    assert "Band set: SCL only at 20 m" in text
    assert "stage `scan_benchmark_scl`" in text
    assert "The candidate rule (A35) was not run because it" in text
    assert "needs reflectance bands: NDVI from B04 and B08" in text
    assert "| Candidate polygons kept | 0 (by construction; the candidate rule was not run) |" in text
    flat = " ".join(text.split())  # the md wraps lines; the statement must survive unwrapping
    assert "Candidates are 0 by construction, not a measured 0" in flat
    assert "The flagged fraction of cells stays a planning variable, not a measurement" in flat
    assert '"bands": 1' in text  # the key the planner reads as the Sentinel Hub input band count
    assert f"wrote {out}" in capsys.readouterr().out
    assert not (tmp_path / "scan").exists() or not list((tmp_path / "scan").iterdir())


def test_cli_scl_default_out_is_the_scl_suffixed_file(tmp_path, monkeypatch):
    """Without --out the SCL variant lands on its own _scl file, never on a four-band one."""
    states = gpd.GeoDataFrame(
        {"bundesland": ["Saarland", "Bremen"]},
        geometry=[box(6.0, 49.0, 7.0, 50.0), box(8.0, 52.5, 9.0, 53.5)], crs=4326)
    monkeypatch.setattr(scan_cli, "german_states", lambda: states)
    monkeypatch.setattr(paths, "PROCESSED", tmp_path)
    monkeypatch.setattr(scan_cli, "BENCH_OUT", tmp_path / "scan_benchmark.md")
    monkeypatch.setattr(scan_cli, "run_scan",
                        lambda parts, start, end, cfg, stage="scan_benchmark":
                        (gpd.GeoDataFrame(), _summ(bands=1)))
    scan_cli.main(["--state", "Saarland", "--bands", "scl"])
    out = tmp_path / "scan_benchmark_saarland_scl.md"
    assert out.exists()
    assert "# National scan benchmark: Saarland (SCL-only)" in out.read_text()
    assert not (tmp_path / "scan_benchmark_saarland.md").exists()  # the four-band file stays
    scan_cli.main(["--state", "Bremen", "--bands", "scl"])
    assert (tmp_path / "scan_benchmark_bremen_scl.md").exists()
    assert not (tmp_path / "scan_benchmark.md").exists()  # the committed Bremen anchor stays


# ------------------------------------------------------------------ the committed anchor format
def _summary_from_benchmark_file(path):
    """The summary a benchmark file's own numbers reconstruct (JSON block plus cost table)."""
    text = path.read_text()
    summ = json.loads(re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL).group(1))
    summ["delta"] = {
        "net_tunnels": int(re.search(r"TLS tunnels opened \| (\d+)", text).group(1)),
        "cog_opens": int(re.search(r"COG opens / window reads \| (\d+)", text).group(1)),
        "cog_window_reads": int(re.search(r"window reads \| (\d+) /", text).group(1)),
        "stac_searches": int(re.search(r"STAC searches \| (\d+)", text).group(1)),
        "decoded_bytes": int(float(re.search(
            r"Decoded bytes returned to Python \| ([\d.]+) GB", text).group(1)) * 1e9),
    }
    return summ


def test_default_variant_template_reproduces_the_committed_saarland_file(tmp_path, monkeypatch):
    """The four-band template is the planner's anchor format (JSON block and area line), so a
    refactor must not change it: feeding the committed Saarland file's own numbers back must
    reproduce it byte for byte. The synthetic state is a box with the file's rounded area."""
    summ = _summary_from_benchmark_file(SAARLAND_MD)
    monkeypatch.setattr(scan_cli, "run_scan",
                        lambda parts, start, end, cfg, stage="scan_benchmark":
                        (gpd.GeoDataFrame(), summ))
    # 50 x 53.08 km in the metric CRS: 2,654 km2, the file's rounded area
    states = gpd.GeoDataFrame({"bundesland": ["Saarland"]},
                              geometry=[box(500_000, 5_300_000, 550_000, 5_353_080)], crs=25832)
    monkeypatch.setattr(scan_cli, "german_states", lambda: states)
    monkeypatch.setattr(paths, "PROCESSED", tmp_path)
    out = tmp_path / "replica.md"
    scan_cli.main(["--state", "Saarland", "--start", "2024-01-01", "--end", "2024-12-31",
                   "--out", str(out)])
    assert out.read_text() == SAARLAND_MD.read_text()
