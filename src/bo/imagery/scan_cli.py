"""Run the scan benchmark on one federal state and write a benchmark file.

``uv run python -m bo.imagery.scan_cli --state Bremen --start 2024-01-01 --end 2024-12-31``
keeps the committed default path ``results/imagery/scan_benchmark.md``. Any other state gets a
state-suffixed file instead (``--state Saarland`` writes ``results/imagery/scan_benchmark_saarland.md``),
so the committed Bremen benchmark is never clobbered; ``--out`` overrides the path for every
state. Candidate polygons are written to ``data/processed/scan/`` (not committed).

``--bands scl`` runs the SCL-only variant of option D stage 1
(``docs/research/scan_design_options.md``): the same STAC search, scene cloud filter, tile grid,
strip reading and per-item handling, but only the SCL layer is read. The candidate rule is not
run (it needs reflectance bands), so candidates are 0 by construction, never a measured 0, and
the file says so. Its default output path carries an ``_scl`` suffix for every state, so it can
overwrite no four-band benchmark, and its quota log stage is ``scan_benchmark_scl``.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import geopandas as gpd

from bo import paths

from .negatives import METRIC, german_states
from .scan import ScanConfig, run_scan

GERMANY_KM2 = 357_000.0  # approximate national area; used only to scale the benchmark (modelled)
BENCH_OUT = paths.RESULTS / "imagery" / "scan_benchmark.md"  # committed Bremen anchor
BAND_CHOICES = ("full", "scl")  # full = B04, B08, B11 and SCL; scl = SCL layer only


def _slug(state: str) -> str:
    """Filesystem-safe lowercase form of a state name (Baden-Württemberg -> baden_wuerttemberg)."""
    s = state.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def scan_config(bands: str = "full") -> ScanConfig:
    """Config of one band-set variant: ``full`` reads B04, B08, B11 and SCL, ``scl`` only SCL."""
    if bands not in BAND_CHOICES:
        raise ValueError(f"bands must be one of {BAND_CHOICES}, got {bands!r}")
    return ScanConfig(bands=()) if bands == "scl" else ScanConfig()


def stage_name(bands: str = "full") -> str:
    """Quota log stage of a variant, so an SCL-only row is distinguishable from a four-band row."""
    return "scan_benchmark_scl" if bands == "scl" else "scan_benchmark"


def benchmark_out_path(state: str, out: str | Path | None = None, bands: str = "full") -> Path:
    """Benchmark output path: the fixed committed file for a Bremen run, state-suffixed otherwise.

    The default invocation (Bremen, no ``--out``) keeps the historical path so existing
    references stay valid. Every other state defaults to ``scan_benchmark_<state>.md`` in the
    same directory, which cannot overwrite the committed Bremen anchor. An explicit ``out``
    always wins. The SCL-only variant adds ``_scl`` to its default name for every state,
    Bremen included, so it can overwrite no four-band benchmark file either.
    """
    if out is not None:
        return Path(out)
    if bands == "scl":
        return BENCH_OUT.parent / f"scan_benchmark_{_slug(state)}_scl.md"
    name = BENCH_OUT.name if state == "Bremen" else f"scan_benchmark_{_slug(state)}.md"
    return BENCH_OUT.parent / name


def _text_blocks(scl: bool, cfg: ScanConfig, n_candidates: int) -> dict:
    """The variant-dependent text blocks of the benchmark file; the shared lines stay shared.

    The default blocks reproduce the committed four-band files word for word.
    """
    if scl:
        return {
            "stored": ("  month and strip. Nothing is stored: the SCL-only variant writes no "
                       "candidate polygon."),
            "band_set": (
                "- Band set: SCL only at 20 m through the COG overviews (`--bands scl`, "
                "`ScanConfig.bands = ()`,\n"
                f"  `ScanConfig.scale = {cfg.scale}`): the same STAC search, scene cloud filter, "
                "tile grid, strip reading and\n"
                "  per-item handling as the four-band run, with the three reflectance bands "
                "dropped. Scene cloud cover\n"
                f"  below {cfg.max_scene_cloud:.0f} percent from STAC metadata. The tile geometry "
                "comes from one B04 COG header open per\n"
                "  tile-part, as in the four-band run; those header bytes are inside the measured "
                "total below and the\n"
                "  counting proxy cannot separate them."),
            "cand_cell": "0 (by construction; the candidate rule was not run)",
            "same_bands": "same band set (SCL only)",
            "band_word": "SCL-only",
            "unit_div": 1.0,
            "unit": "GB",
            "limits": (
                "## Limits\n\n"
                "- This is an I/O cost benchmark of the SCL-only read, stage 1 of a possible "
                "two-stage design\n"
                "  (option D in `docs/research/scan_design_options.md`). The candidate rule (A35) "
                "was not run because it\n"
                "  needs reflectance bands: NDVI from B04 and B08 and the B11 no-fall term. "
                "Candidates are 0 by\n"
                "  construction, not a measured 0, and no candidate polygon is written.\n"
                "- An SCL-based screen rule does not exist yet, so this file says nothing about "
                "which cells a screen\n"
                "  would flag. The flagged fraction of cells stays a planning variable, not a "
                "measurement.\n"
                "- 20 m pixels (400 m2) cannot resolve a 1 MW battery site (R2); a screen built "
                "on this layer inherits\n"
                "  that limit."),
        }
    return {
        "stored": "  month and strip. Nothing is stored except candidate polygons and their monthly series.",
        "band_set": (
            "- Reduced band set: B04, B08, B11 and SCL at 20 m through the COG overviews "
            f"(`ScanConfig.scale = {cfg.scale}`).\n"
            f"  Scene cloud cover below {cfg.max_scene_cloud:.0f} percent from STAC metadata. "
            "Clear rule SCL 4, 5, 6 (A5);\n"
            "  baseline offset per item (R5)."),
        "cand_cell": f"{n_candidates}",
        "same_bands": "same band set",
        "band_word": "reduced",
        "unit_div": 1000.0,
        "unit": "TB",
        "limits": (
            "## Limits\n\n"
            "- 20 m pixels (400 m2) cannot resolve a 1 MW battery site (R2). The scan finds "
            "ground-mounted PV\n"
            "  and large clearing events at best; it is a cost and design benchmark, not a "
            "detector.\n"
            "- No seasonality removal (A8) and no land-cover mask: the candidate count is "
            "dominated by field\n"
            "  operations and other seasonal vegetation change. It is a volume figure for the "
            "output size of the\n"
            "  streaming design, not a detection rate.\n"
            "- The candidate rule is a placeholder (A35) and is not validated here. Candidates "
            "are *detected*\n"
            "  objects, not confirmed sites."),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default="Bremen")
    ap.add_argument("--start", default="2024-01-01")
    ap.add_argument("--end", default="2024-12-31")
    ap.add_argument("--bands", default="full", choices=BAND_CHOICES,
                    help="band set: full = B04, B08, B11 and SCL (default); scl = SCL layer only, "
                         "candidate rule not run (option D stage 1 cost variant)")
    ap.add_argument("--out", default=None,
                    help="benchmark output path; default is results/imagery/scan_benchmark.md "
                         "for Bremen and scan_benchmark_<state>.md for any other state "
                         "(scan_benchmark_<state>_scl.md with --bands scl)")
    a = ap.parse_args(argv)
    states = german_states()
    st = states[states.bundesland == a.state]
    area_km2 = float(st.to_crs(METRIC).area.sum() / 1e6)
    parts = gpd.GeoDataFrame(geometry=list(st.explode(index_parts=False).geometry), crs=4326)
    scl = a.bands == "scl"
    cfg = scan_config(a.bands)
    cands, summ = run_scan(parts, a.start, a.end, cfg, stage=stage_name(a.bands))
    out = paths.PROCESSED / "scan"
    out.mkdir(parents=True, exist_ok=True)
    if len(cands):
        cands.to_parquet(out / f"candidates_{a.state}_{a.start[:4]}.parquet")
    d = summ["delta"]
    gb = summ["net_bytes"] / 1e9
    scale = GERMANY_KM2 / area_km2
    b = _text_blocks(scl, cfg, summ["n_candidates"])
    title_state = f"{a.state} (SCL-only)" if scl else a.state
    md = f"""# National scan benchmark: {title_state}, {a.start} to {a.end}

Written by `src/bo/imagery/scan_cli.py`. Quantities labelled **measured** come from this run
(counters in `results/imagery/quota_log.csv`, stage `{stage_name(a.bands)}`); **modelled** quantities are
plain area scaling of the measured ones and carry no uncertainty estimate.

## Setup (measured)

- State outline: Natural Earth admin-1, area {area_km2:,.0f} km2 (low accuracy, benchmark only).
- Platform: Planetary Computer `sentinel-2-l2a`, anonymous, COG windowed reads, 8 reader threads per
{b['stored']}
{b['band_set']}
- Months: {summ["months"]}. Tiles processed: {summ["tiles"]} (tile-part pairs). Items read: {summ["items_read"]}.

## Cost (measured)

| Quantity | Value |
|---|---|
| Wall-clock time | {summ["elapsed_s"] / 60:.1f} min |
| Bytes received by GDAL (counting proxy, TLS included) | {gb:.2f} GB |
| TLS tunnels opened | {d["net_tunnels"]} |
| COG opens / window reads | {d["cog_opens"]} / {d["cog_window_reads"]} |
| STAC searches | {d["stac_searches"]} |
| Decoded bytes returned to Python | {d["decoded_bytes"] / 1e9:.2f} GB |
| Candidate polygons kept | {b['cand_cell']} |

HTTP requests inside GDAL are not visible to Python; the tunnel count is a lower bound because curl
reuses connections. No Sentinel Hub or openEO quota was used by the scan.

## Scaling to Germany (modelled, area factor {scale:,.0f})

Linear scaling of the measured cost by area and then by months to a 12-month window ({summ["months"]}
months were run), {b['same_bands']}: about {gb * scale * 12 / summ["months"] / b['unit_div']:,.1f} {b['unit']} read and about
{summ["elapsed_s"] * scale * 12 / summ["months"] / 3600:,.0f} hours of wall-clock time on this machine and
connection, one year of Germany. Real figures will differ: the state outline excludes tile
margins that a national run shares, the cloud filter and overlap vary by region, and the
benchmark state is one small region with its own land cover and cloud regime. The access note's
range for all bands at 10 m is
7 to 34 TB per year (`docs/research/access_platforms.md`, derived); the {b['band_word']} band set and 20 m
overview read are what bring the figure down.

{b['limits']}
- Contains modified Copernicus Sentinel data 2024.

```json
{json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in summ.items() if k != "delta"})}
```
"""
    out_path = benchmark_out_path(a.state, a.out, a.bands)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md)
    print(f"wrote {out_path}")
    print(md)


if __name__ == "__main__":
    main()
