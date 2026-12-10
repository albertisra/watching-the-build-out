"""Produce the two missing Phase 5 scenario inputs from the step 6 and pilot data.

1. `results/timeline/commissioning_lag_draws.parquet`: bootstrap draws of C - E (plan 7.4) per technology
   and size class, from the step 6 `duration_intervals_per_site.parquet` (the same NPMLE as the duration
   cells, right-censored draws for sites still In Planung).
2. `data/processed/calibration/footprint_capacity_sites.parquet`: the A14 calibration table from the
   pilot DOP footprint outlines (v0) joined with the registry capacities (SC9 schema: site_id, area_m2,
   capacity, commissioning_year, technology, track).
"""


import numpy as np
import pandas as pd

from bo import paths
from bo.timeline import npmle

SCHEMA_LAG = ("technology", "size_class", "draw", "lag_months")
SCHEMA_CAL = ("site_id", "area_m2", "capacity", "commissioning_year", "technology", "track")
N_DRAWS = 200
SEED = paths.SEED


def _size_class(mw):
    if not np.isfinite(mw) or mw < 5:
        return "1-5"
    if mw < 20:
        return "5-20"
    if mw < 100:
        return "20-100"
    return ">=100"


def lag_draws():
    d = pd.read_parquet(paths.PROCESSED / "timeline" / "duration_intervals_per_site.parquet")
    ce = d[d["ce_lo"].notna()].copy()
    sizes = pd.read_parquet(paths.PROCESSED / "registry" / "registry_sites.parquet")
    sz = sizes.drop_duplicates("site_id").set_index("site_id")
    ce["mw"] = ce["site_id"].map(sz["power_kw"]).fillna(np.nan) / 1e3
    ce["size_class"] = ce["mw"].map(_size_class)
    rng = np.random.default_rng([SEED, 13])
    rows = []
    for (tech, cls), g in ce.groupby(["technology", "size_class"]):
        ok = g[~g["registry_date_exposed"] & ~g["coord_coarse"] & (g["ce_hi"] > g["ce_lo"])]
        if len(ok) < 3:
            continue
        fit = npmle.fit(ok["ce_lo"].to_numpy(), ok["ce_hi"].to_numpy(),
                        max_iter=200_000, method="squarem")
        grid = np.arange(-60.0, 241.0, 0.5)
        cdf = np.array([np.mean(fit.cdf_bounds(t)) for t in grid])
        cdf = np.maximum.accumulate(np.clip(cdf, 0.0, 1.0))
        u = rng.random(N_DRAWS)
        drawn = np.interp(u, cdf, grid)
        rows.append(pd.DataFrame({
            "technology": tech, "size_class": cls, "draw": np.arange(N_DRAWS),
            "lag_months": np.rint(np.clip(drawn, 0, None))}))  # scenario schema: lag >= 0
    out = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=list(SCHEMA_LAG))
    # fill every (technology, size_class) cell that the duration draws have, even with pooled draws
    dur = pd.read_parquet(paths.RESULTS / "timeline" / "duration_draws.parquet")
    existing = set(map(tuple, out[["technology", "size_class"]].drop_duplicates().to_numpy())) if len(out) else set()
    needed = set(map(tuple, dur[["technology", "size_class"]].drop_duplicates().to_numpy()))
    for tech, cls in sorted(needed - existing):
        pool = ce[ce["technology"] == tech] if len(ce[ce["technology"] == tech]) >= 3 else ce
        if len(pool) < 3:
            continue
        fit = npmle.fit(pool["ce_lo"].to_numpy(), pool["ce_hi"].to_numpy(),
                        max_iter=200_000, method="squarem")
        grid = np.arange(-60.0, 241.0, 0.5)
        cdf = np.array([np.mean(fit.cdf_bounds(t)) for t in grid])
        cdf = np.maximum.accumulate(np.clip(cdf, 0.0, 1.0))
        u = rng.random(N_DRAWS)
        drawn = np.interp(u, cdf, grid)
        out = pd.concat([out, pd.DataFrame({
            "technology": tech, "size_class": cls, "draw": np.arange(N_DRAWS),
            "lag_months": np.rint(np.clip(drawn, 0, None))})], ignore_index=True)
        print(f"  lag fill: ({tech}, {cls}) from pooled {len(pool)} sites")
    out = out.reset_index(drop=True)
    out["draw"] = out.groupby(["technology", "size_class"]).cumcount()
    p = paths.RESULTS / "timeline" / "commissioning_lag_draws.parquet"
    out.to_parquet(p, index=False)
    print(f"lag draws: {len(out)} rows -> {p}")
    return out


def calibration_table():
    """The A14 calibration table from the pilot v0 DOP footprints. The v0 footprints carry pilot v0 unit IDs
    that do not match the current registry site IDs, so the table is keyed by pilot_id and carries the
    pilot v0 registry capacity directly; the commissioning year is the pilot chip window midpoint (the
    year effect cannot be fitted from one year, which the A14 fit absorbs into the intercept)."""
    fp = pd.read_parquet(paths.PROCESSED / "footprints" / "dop_footprint_summary_by_site.parquet")
    p0 = pd.read_parquet(paths.PROCESSED / "pilot" / "pilot_sites_v0.parquet")
    m = fp.merge(p0[["pilot_id", "power_kw", "subtype", "commissioned"]], on="pilot_id", how="inner")
    m["area_m2"] = (m["area_m2_panel_array"].fillna(0)
                     + m["area_m2_container_row"].fillna(0)
                     + m["area_m2_site_pad"].fillna(0))
    m["capacity"] = m["power_kw"] / 1e3
    m["commissioning_year"] = pd.to_datetime(m["commissioned"], errors="coerce").dt.year
    m["technology"] = m["subtype"].map({"battery": "battery", "ground-mounted": "pv"})
    m["site_id"] = m["pilot_id"]
    m["track"] = "B"
    ok = m[(m["area_m2"] > 0) & (m["capacity"] > 0) & m["commissioning_year"].notna()].copy()
    ok = ok[["site_id", "area_m2", "capacity", "commissioning_year", "technology", "track"]]
    ok = ok.drop_duplicates("site_id")
    ok["commissioning_year"] = ok["commissioning_year"].astype(int)
    p = paths.PROCESSED / "calibration" / "footprint_capacity_sites.parquet"
    p.parent.mkdir(parents=True, exist_ok=True)
    ok.to_parquet(p, index=False)
    print(f"calibration: {len(ok)} rows -> {p}")
    print(ok.groupby(["technology", "track"]).size().to_dict())
    return ok


if __name__ == "__main__":
    lag_draws()
    calibration_table()
