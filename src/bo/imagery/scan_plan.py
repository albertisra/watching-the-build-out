"""Phase 5 national scan planner: transparent tile grid and cost projection, no network I/O.

KICKOFF 6.3 Task B defines discovery candidate areas transparently, for example as a regular
grid. This module lays that grid over Germany or one federal state and projects the cost of
scanning it. It is a pure planning tool: it reads only committed files (the Bremen scan
benchmark and the Sentinel Hub cost model constants), performs no network access, no STAC
query and no imagery read, and invents no number. Nothing here ranks or maps assets: no OSM
grid features and no registry or site coordinates; the only coordinates in any output are the
cell centres of the grid (scope rule 3.5).

Both platform estimates are projections with quantity_type "planning":
- Planetary Computer streaming, as benchmarked on Bremen
  (results/imagery/scan_benchmark.md): projected bytes and wall-clock seconds per tile,
  linear in the area inside the boundary and in months. The benchmark file itself calls this
  linear scaling modelled; the same assumption is stated in a note column of the output table.
- Sentinel Hub Process API alternative: processing units per request from the cost model of
  shcost.py (PU_PER_SAMPLE_BAND, calibrated on the sh_probe rows of
  results/imagery/quota_log.csv), with samples per tile-month projected from the benchmark's
  items per tile-part-month and one request per tile and calendar year (the shcost.py
  one-request-per-site-year convention). The request's input band count is the anchor's
  ``bands`` key (the number of layers its scan read: 1 for the SCL-only variant of option D
  stage 1, 4 for the four-band scan); a benchmark file without the key means the four-band scan.

Budget guards (KICKOFF rule 12 and the author rule of 2026-11-18) refuse any plan over the
caps. ``--allow-over-budget`` prints the plan with an over_budget flag but writes nothing to
results/. The tool is deterministic; there is nothing to seed.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

from bo import paths

BENCH_MD = paths.RESULTS / "imagery" / "scan_benchmark.md"
PLAN_CSV = paths.RESULTS / "imagery" / "scan_national_plan.csv"
GRID_CRS = 3035  # ETRS89-LAEA Europe, metres: the planning grid CRS
CELL_CHOICES = (10.0, 20.0, 50.0)
DEFAULT_CELL_KM = 20.0
DEFAULT_MONTHS = 12
MAX_BYTES_GB = 50.0  # KICKOFF rule 12 stop threshold for downloads
MAX_PU = 9_500.0  # monthly Sentinel Hub PU, author rule of 2026-11-18 (docs/STATUS.md)
MAX_REQUESTS = 9_500  # monthly Sentinel Hub requests, author rule of 2026-11-18 (docs/STATUS.md)
SH_SCAN_INPUT_BANDS = 4  # scan.py band set: B04, B08, B11 plus SCL
CHIP_PX = 64 * 64  # pixel count of the shcost PU chip (shcost.PU_PER_SAMPLE_BAND)
QUANTITY_TYPE = "planning"
NOTE_TILE = "projection: linear in area inside the boundary and in months; the benchmark file calls this scaling modelled"
NOTE_SH = ("Sentinel Hub: PU model of shcost.py, one request per tile and calendar year, samples per "
           "tile-month projected from the benchmark")
COLUMNS = ["tile_id", "cell_x", "cell_y", "centroid_x_m", "centroid_y_m", "cell_km",
           "tile_area_km2", "area_in_km2", "months", "pc_bytes", "pc_seconds", "sh_pu",
           "sh_requests", "quantity_type", "source", "note", "over_budget", "bytes_over",
           "pu_over", "requests_over"]


@dataclass(frozen=True)
class BenchRates:
    """Measured benchmark values; every projection below scales linearly from these.

    Source: results/imagery/scan_benchmark.md (trailing JSON block and setup line), or the
    benchmark file given to ``bench_rates``. ``bands`` is the anchor's layer count (SCL plus the
    reflectance bands its scan read); the committed four-band files carry no ``bands`` key, so
    the default is the four-band scan's layer count.
    """

    state: str
    area_km2: float
    months: int
    tiles: int
    items_read: int
    net_bytes: int
    elapsed_s: float
    scale: int
    source: str
    bands: int = SH_SCAN_INPUT_BANDS

    @property
    def bytes_per_km2_month(self) -> float:
        return self.net_bytes / (self.area_km2 * self.months)

    @property
    def seconds_per_km2_month(self) -> float:
        return self.elapsed_s / (self.area_km2 * self.months)

    @property
    def items_per_tile_month(self) -> float:
        """Cloud-filtered, deduplicated scenes per benchmark tile-part and month."""
        return self.items_read / (self.tiles * self.months)

    @property
    def res_m(self) -> float:
        """Working resolution of the benchmark scan: 10 m times its overview ``scale``."""
        return 10.0 * self.scale


@dataclass(frozen=True)
class BudgetCaps:
    """Hard guards. Exceeded plans are refused unless ``--allow-over-budget`` is given."""

    max_bytes: float = MAX_BYTES_GB * 1e9
    max_pu: float = MAX_PU
    max_requests: float = float(MAX_REQUESTS)


def _rel(path: Path) -> str:
    """Repo-relative path for source columns, so outputs stay portable (rule 9)."""
    try:
        return str(path.resolve().relative_to(paths.REPO_ROOT))
    except ValueError:
        return str(path)


def parse_benchmark(path: Path | str = BENCH_MD) -> dict:
    """Parse the committed benchmark file: its trailing JSON block and measured setup lines.

    Raises ValueError when either is missing; there is no fallback, because a missing anchor
    must not be filled from memory (rule 1).
    """
    p = Path(path)
    text = p.read_text()
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if not m:
        raise ValueError(f"no JSON block in {p}")
    data = json.loads(m.group(1))
    for k in ("net_bytes", "elapsed_s", "months", "tiles", "items_read", "scale"):
        if k not in data:
            raise ValueError(f"benchmark JSON in {p} lacks {k!r}")
    a = re.search(r"State outline: .*?area ([\d,.]+) km2", text)
    if not a:
        raise ValueError(f"no benchmark area line in {p}")
    s = re.search(r"^# National scan benchmark: (.+?),", text, re.MULTILINE)
    return {"state": s.group(1) if s else "", "area_km2": float(a.group(1).replace(",", "")),
            "json": data, "source": _rel(p)}


def bench_rates(path: Path | str = BENCH_MD) -> BenchRates:
    d = parse_benchmark(path)
    j = d["json"]
    return BenchRates(state=d["state"], area_km2=d["area_km2"], months=int(j["months"]),
                      tiles=int(j["tiles"]), items_read=int(j["items_read"]),
                      net_bytes=int(j["net_bytes"]), elapsed_s=float(j["elapsed_s"]),
                      scale=int(j["scale"]), source=d["source"],
                      bands=int(j.get("bands", SH_SCAN_INPUT_BANDS)))


def load_states() -> gpd.GeoDataFrame:
    """Natural Earth admin-1 German states (negatives.german_states). Lazy import: the module
    chain pulls the imagery I/O stack, and the data folder is a symlink that may be absent."""
    from .negatives import german_states

    return german_states()


def boundary_geometry(states: gpd.GeoDataFrame, state: str):
    """One state's polygons or the union of all of them (the national run), in EPSG:3035."""
    sel = states if state in ("all", "Germany") else states[states.bundesland == state]
    if len(sel) == 0:
        known = ", ".join(sorted(states.bundesland.astype(str).unique()))
        raise ValueError(f"unknown federal state {state!r}; known: {known}")
    return sel.to_crs(GRID_CRS).union_all()


def tile_grid(boundary, cell_km: float) -> pd.DataFrame:
    """Square grid over the bbox of ``boundary`` (a geometry in EPSG:3035 metres).

    Cell edges sit at multiples of ``cell_km`` in projected coordinates, so tile ids are
    stable across runs and a state grid and the national grid agree where they overlap. A
    cell is kept when its intersection with the boundary has positive area; cells that only
    touch an edge are dropped. Centroids are cell centres of the grid, never centroids of
    anything inside the boundary.
    """
    if cell_km not in CELL_CHOICES:
        raise ValueError(f"cell_km must be one of {CELL_CHOICES}, got {cell_km}")
    c = cell_km * 1000.0
    minx, miny, maxx, maxy = boundary.bounds
    rows = []
    for ix in range(math.floor(minx / c), math.ceil(maxx / c)):
        for iy in range(math.floor(miny / c), math.ceil(maxy / c)):
            cell = box(ix * c, iy * c, (ix + 1) * c, (iy + 1) * c)
            a_in = cell.intersection(boundary).area / 1e6
            if a_in <= 0.0:
                continue
            rows.append({"tile_id": f"x{ix}_y{iy}", "cell_x": ix, "cell_y": iy,
                         "centroid_x_m": round((ix + 0.5) * c),
                         "centroid_y_m": round((iy + 0.5) * c),
                         "tile_area_km2": cell_km * cell_km, "area_in_km2": a_in})
    if not rows:
        raise ValueError("boundary has no positive-area grid cells")
    return pd.DataFrame(rows).sort_values(["cell_y", "cell_x"], ignore_index=True)


def pc_projection(area_in_km2: float, months: int, rates: BenchRates) -> tuple[float, float]:
    """Projected Planetary Computer bytes and seconds, linear in area and months."""
    return (rates.bytes_per_km2_month * area_in_km2 * months,
            rates.seconds_per_km2_month * area_in_km2 * months)


def sh_pu(px_side: float, samples: float, bands: int) -> float:
    """Sentinel Hub PU for one request of ``px_side`` x ``px_side`` pixels and ``samples``
    samples in the time range, from the shcost.py model: PU = px / 512^2 / 3 * input bands *
    samples (16-bit output), here rescaled from the 64 x 64 chip of PU_PER_SAMPLE_BAND."""
    from .shcost import PU_PER_SAMPLE_BAND  # lazy: shcost imports the imagery I/O stack

    return PU_PER_SAMPLE_BAND * bands * samples * (px_side * px_side / CHIP_PX)


def sh_projection(cell_km: float, months: int, rates: BenchRates,
                  bands: int | None = None) -> tuple[float, int]:
    """Projected Sentinel Hub PU and request count for one tile.

    The request covers the full cell at the benchmark's working resolution (a border tile
    fetches the whole cell). Samples are the benchmark's items per tile-part-month scaled to
    the window. Requests follow the shcost.py convention of one request per site and calendar
    year and sensor, here one request per tile and calendar year. The input band count
    defaults to the anchor's ``bands`` (its layer count). The Process API per-request
    size limit was not verified against the documentation (gap, see the summary).
    """
    if months < 1:
        raise ValueError("months must be at least 1")
    if bands is None:
        bands = rates.bands
    samples = rates.items_per_tile_month * months
    pu = sh_pu(cell_km * 1000.0 / rates.res_m, samples, bands)
    requests = max(1, math.ceil(months / 12))
    return pu, requests


def build_plan(boundary, cell_km: float, months: int, rates: BenchRates, caps: BudgetCaps,
               bands: int | None = None) -> dict:
    """Tile table, totals and budget flags for one boundary, cell size and window.

    The guards compare the projections of the whole window against the caps, assuming the
    window is executed within one calendar month (Sentinel Hub quotas reset monthly;
    docs/research/access_platforms.md addendum). The guard is strict: a projection exactly at
    the cap is inside the budget. ``bands`` overrides the anchor's Sentinel Hub input band
    count; ``None`` (the default) uses the anchor's ``bands``.
    """
    if months < 1:
        raise ValueError("months must be at least 1")
    tiles = tile_grid(boundary, cell_km)
    pc_b, pc_s = pc_projection(tiles["area_in_km2"], months, rates)
    tiles["pc_bytes"], tiles["pc_seconds"] = pc_b, pc_s
    pu, req = sh_projection(cell_km, months, rates, bands)
    tiles["sh_pu"], tiles["sh_requests"] = pu, req
    totals = {"n_tiles": len(tiles),
              "tile_area_km2": float(tiles.tile_area_km2.sum()),
              "area_in_km2": float(tiles.area_in_km2.sum()),
              "pc_bytes": float(tiles.pc_bytes.sum()),
              "pc_seconds": float(tiles.pc_seconds.sum()),
              "sh_pu": float(tiles.sh_pu.sum()),
              "sh_requests": int(tiles.sh_requests.sum())}
    flags = {"bytes_over": totals["pc_bytes"] > caps.max_bytes,
             "pu_over": totals["sh_pu"] > caps.max_pu,
             "requests_over": totals["sh_requests"] > caps.max_requests}
    flags["over_budget"] = any(flags.values())
    return {"tiles": tiles, "totals": totals, "flags": flags, "rates": rates, "caps": caps,
            "cell_km": cell_km, "months": months}


def plan_frame(plan: dict) -> pd.DataFrame:
    """Output table: one row per tile plus a TOTAL row, with source, note and flag columns."""
    f = plan["tiles"].copy()
    f["months"] = plan["months"]
    f["cell_km"] = plan["cell_km"]
    f["pc_bytes"] = f.pc_bytes.round(0).astype("int64")
    f["pc_seconds"] = f.pc_seconds.round(3)
    f["sh_pu"] = f.sh_pu.round(3)
    src = f"{plan['rates'].source}; src/bo/imagery/shcost.py"
    f["quantity_type"] = QUANTITY_TYPE
    f["source"] = src
    f["note"] = f"{NOTE_TILE}; {NOTE_SH}"
    fl = plan["flags"]
    for k in ("over_budget", "bytes_over", "pu_over", "requests_over"):
        f[k] = fl[k]
    total = {"tile_id": "TOTAL", "cell_x": "", "cell_y": "", "centroid_x_m": "",
             "centroid_y_m": "", "cell_km": plan["cell_km"],
             "tile_area_km2": f.tile_area_km2.sum(), "area_in_km2": f.area_in_km2.sum(),
             "months": plan["months"], "pc_bytes": f.pc_bytes.sum(),
             "pc_seconds": float(f.pc_seconds.sum().round(3)),
             "sh_pu": float(f.sh_pu.sum().round(3)), "sh_requests": int(f.sh_requests.sum()),
             "quantity_type": QUANTITY_TYPE, "source": src, "note": f"{NOTE_TILE}; {NOTE_SH}",
             **fl}
    return pd.concat([f, pd.DataFrame([total])], ignore_index=True)[COLUMNS]


def write_plan(plan: dict, path: Path | str = PLAN_CSV) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    plan_frame(plan).to_csv(p, index=False)
    return p


def _yesno(b: bool) -> str:
    return "yes" if b else "no"


def markdown_summary(plan: dict, state_label: str) -> str:
    t, fl, r, caps = plan["totals"], plan["flags"], plan["rates"], plan["caps"]
    return f"""# National scan plan: {state_label}, {plan['months']} months, {plan['cell_km']:g} km grid

Candidate areas are a transparent regular square grid in EPSG:3035 (KICKOFF 6.3 Task B): every
cell that intersects the boundary, selected and ranked by nothing. No grid infrastructure, no
OSM features and no site coordinates enter this plan; the only coordinates are cell centres.
All cost figures are projections (quantity_type = {QUANTITY_TYPE}); the measured anchor is the
committed benchmark `{r.source}`, which itself calls the linear scaling modelled.

## Measured anchor ({r.source})

| Quantity | Value |
|---|---|
| Benchmark | {r.state}, area {r.area_km2:,.0f} km2, {r.months} months, {r.tiles} tile-parts, {r.items_read} scenes, scale {r.scale} |
| Bytes received | {r.net_bytes / 1e9:.2f} GB |
| Wall clock | {r.elapsed_s / 60:.1f} min |

## Projection, {t['n_tiles']:,} tiles

| Quantity | Value |
|---|---|
| Area inside the boundary | {t['area_in_km2']:,.0f} km2 |
| Planetary Computer bytes | {t['pc_bytes'] / 1e9:,.2f} GB |
| Planetary Computer wall clock | {t['pc_seconds'] / 3600:,.1f} h |
| Sentinel Hub processing units | {t['sh_pu']:,.0f} |
| Sentinel Hub requests (one per tile and calendar year) | {t['sh_requests']:,} |

## Budget guards (window executed within one calendar month)

| Guard | Cap | Projected | Over |
|---|---|---|---|
| Bytes received (KICKOFF rule 12) | {caps.max_bytes / 1e9:g} GB | {t['pc_bytes'] / 1e9:,.2f} GB | {_yesno(fl['bytes_over'])} |
| Sentinel Hub PU per month (author rule 2026-11-18) | {caps.max_pu:,.0f} | {t['sh_pu']:,.0f} | {_yesno(fl['pu_over'])} |
| Sentinel Hub requests per month (author rule 2026-11-18) | {caps.max_requests:,.0f} | {t['sh_requests']:,} | {_yesno(fl['requests_over'])} |

Over budget: {_yesno(fl['over_budget'])}.

## Assumptions and gaps

- Planetary Computer bytes and seconds scale linearly with the area inside the boundary and
  with months. The benchmark file lists why real figures will differ: tile margins shared in a
  national run, regional cloud and overlap variation, and an urban, flat benchmark state.
- Sentinel Hub samples per tile-month are the benchmark's items per tile-part-month
  ({r.items_per_tile_month:.2f}, cloud-filtered and deduplicated), assumed constant across
  Germany and the year. Scene counts were measured only at the benchmark state. The request's
  input band count is the anchor's layer count ({r.bands} layer{'s' if r.bands != 1 else ''}).
- Sentinel Hub requests follow the shcost.py convention of one request per site and calendar
  year, here one per tile; the request covers the full cell, so border tiles cost as full
  cells. The Process API per-request size limit was not verified against the documentation.
- Requests on the Planetary Computer route are invisible to Python (benchmark file), so there
  is no request guard for that platform.
- Guards assume the whole window runs inside one calendar month; Sentinel Hub quotas reset
  monthly (docs/research/access_platforms.md addendum of 2026-11-18).
- The 20 m overview read cannot resolve a 1 MW battery site (R2 in the benchmark file); this
  plan changes nothing about that limit.
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Phase 5 scan planner: tile grid and cost "
                                             "projection, no network I/O, nothing fetched")
    ap.add_argument("--state", default="all",
                    help="federal state as in Natural Earth admin-1 (for example Bremen), "
                         "or 'all' for the national union")
    ap.add_argument("--cell-km", type=float, default=DEFAULT_CELL_KM, choices=CELL_CHOICES)
    ap.add_argument("--months", type=int, default=DEFAULT_MONTHS)
    ap.add_argument("--max-gb", type=float, default=MAX_BYTES_GB,
                    help="projected byte cap, decimal GB (KICKOFF rule 12)")
    ap.add_argument("--max-pu", type=float, default=MAX_PU,
                    help="monthly Sentinel Hub PU cap (author rule 2026-11-18)")
    ap.add_argument("--max-requests", type=float, default=float(MAX_REQUESTS),
                    help="monthly Sentinel Hub request cap (author rule 2026-11-18)")
    ap.add_argument("--bench", default=str(BENCH_MD))
    ap.add_argument("--out", default=str(PLAN_CSV))
    ap.add_argument("--write", action="store_true", help="write the tile table CSV")
    ap.add_argument("--allow-over-budget", action="store_true",
                    help="print an over-budget plan with a flag; never writes it")
    a = ap.parse_args(argv)
    rates = bench_rates(a.bench)
    try:
        states = load_states()
        boundary = boundary_geometry(states, a.state)
    except (OSError, ValueError, RuntimeError) as e:
        # missing data symlink (DataSourceError is a RuntimeError) or unknown state: no
        # silent substitute (rule 11)
        print(f"error: could not load the boundary ({e}); the planner needs the Natural Earth "
              "state polygons under data/raw (KICKOFF rule 8)", file=sys.stderr)
        return 3
    caps = BudgetCaps(max_bytes=a.max_gb * 1e9, max_pu=a.max_pu, max_requests=a.max_requests)
    plan = build_plan(boundary, a.cell_km, a.months, rates, caps)
    label = "Germany (union of federal states)" if a.state == "all" else a.state
    print(markdown_summary(plan, label))
    fl = plan["flags"]
    if fl["over_budget"] and not a.allow_over_budget:
        over = [n for n, k in (("bytes", "bytes_over"), ("PU", "pu_over"),
                               ("requests", "requests_over")) if fl[k]]
        print(f"refused: projected {' and '.join(over)} over the caps; rerun with "
              f"--allow-over-budget to print the plan anyway (nothing is written to results/)",
              file=sys.stderr)
        return 2
    if a.write and not fl["over_budget"]:
        print(f"wrote {write_plan(plan, a.out)}")
    elif a.write:
        print("over budget: nothing written to results/ (--allow-over-budget)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
