"""PV track label set (task PV1): visibility-based "built ground-mounted PV park" labels from OSM plus the registry.

Observed quantities only. OSM solar polygons come from the local Geofabrik extract (ODbL, kept in
``data/processed/registry/osm/``, apart from MaStR tables). Registry columns used here are position, uncertainty,
status, technology, net power and federal state. **No registry date column is read** (circularity guard): the
loader takes an explicit column list and `assert_no_registry_dates` refuses anything date-like.

Classes: A = OSM polygon with a matching operational registry site (high confidence), B = OSM polygon only,
C = operational registry site only. "Built" means mapped by the extract date (2026-11-18); mapping date unknown.

v1 reads closed ways only. v2 (`extract_osm_solar_v2`) adds multipolygon relations and deduplicates.
Run: ``uv run python -m bo.data.pv_labels``.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from bo import paths

PBF = paths.RAW / "osm" / "geofabrik" / "germany-latest.osm.pbf"
OSM_DIR = paths.PROCESSED / "registry" / "osm"
SOLAR_FARMS = OSM_DIR / "osm_solar_farms.parquet"
DL_DIR = paths.PROCESSED / "dl"
FETCH_LIST = DL_DIR / "pv_fetch_list.parquet"
HELD_OUT = DL_DIR / "pv_held_out_fold0_candidates.parquet"
CANDIDATES = DL_DIR / "pv_label_candidates.parquet"
SUMMARY = paths.RESULTS / "dl" / "pv1_label_summary.csv"
SOLAR_FARMS_V2 = OSM_DIR / "osm_solar_farms_v2.parquet"
CANDIDATES_V2 = DL_DIR / "pv_label_candidates_v2.parquet"
HELD_OUT_V2 = DL_DIR / "pv_held_out_fold0_candidates_v2.parquet"
FETCH_LARGE = DL_DIR / "pv_fetch_list_large.parquet"
SUMMARY_V2 = paths.RESULTS / "dl" / "pv1b_label_summary.csv"
DEDUP_COVER = 0.8

METRIC = 3035
MIN_AREA_HA = 1.0
MATCH_M = 200.0
MAX_UNC_M = 50.0
NEG_MIN_DIST_M = 1000.0
POOL_MIN_DIST_M = 1000.0
CAP_CLASSES = [("1-5 MW", 1.0, 5.0), ("5-20 MW", 5.0, 20.0), ("20-100 MW", 20.0, 100.0), (">=100 MW", 100.0, np.inf)]
N_POS, N_NEG = 400, 200
REG_COLUMNS = ["site_id", "technology", "lat", "lon", "net_kw", "reg_status", "bundesland", "coord_unc_m"]
DATE_FRAGMENTS = ("date", "commission", "registr", "inbetrieb_datum")


# ----------------------------------------------------------------------------- pure helpers
def assert_no_registry_dates(columns) -> None:
    bad = [c for c in columns if any(f in str(c).lower() for f in DATE_FRAGMENTS)]
    if bad:
        raise ValueError(f"registry date columns must not be used for PV labels: {bad}")


def is_ground_solar(tags: dict[str, str]) -> bool:
    """Tag rule: solar plant, or photovoltaic generator, and not on a roof or inside a building."""
    power = tags.get("power")
    if power == "plant":
        ok = tags.get("plant:source") == "solar"
    elif power == "generator":
        ok = tags.get("generator:source") == "solar" and tags.get("generator:method") == "photovoltaic"
    else:
        ok = False
    if not ok:
        return False
    if tags.get("location", "").lower() in {"roof", "rooftop"} or "roof" in tags.get("location", "").lower():
        return False
    return tags.get("building") in (None, "", "no")


def capacity_class(mw: float) -> str | None:
    for name, lo, hi in CAP_CLASSES:
        if lo <= mw < hi:
            return name
    return None


def match_polygons(polys: gpd.GeoDataFrame, pts: gpd.GeoDataFrame, radius_m: float = MATCH_M) -> pd.DataFrame:
    """For every point the nearest polygon within `radius_m` (inside counts as distance 0). Both in a metric CRS.
    Returns point index, polygon index, distance."""
    j = gpd.sjoin_nearest(pts[["geometry"]], polys[["geometry"]], how="inner", max_distance=radius_m,
                          distance_col="dist_m")
    j = j[~j.index.duplicated()]
    return pd.DataFrame({"pt_idx": j.index, "poly_idx": j["index_right"].to_numpy(), "dist_m": j["dist_m"].to_numpy()})


def far_from(xy: np.ndarray, others: np.ndarray, min_dist_m: float) -> np.ndarray:
    if len(others) == 0:
        return np.ones(len(xy), bool)
    return cKDTree(others).query(xy)[0] >= min_dist_m


def stratified_take(df: pd.DataFrame, n: int, cls_col: str, state_col: str, rng: np.random.Generator) -> pd.DataFrame:
    """About equal draw per class, inside a class round-robin over states (random within state). Takes all if fewer."""
    if len(df) <= n:
        return df.copy()
    classes = [c for c in sorted(df[cls_col].dropna().unique())]
    quota = {c: 0 for c in classes}
    avail = {c: int((df[cls_col] == c).sum()) for c in classes}
    left = n
    while left > 0 and any(quota[c] < avail[c] for c in classes):  # water-filling for equal shares
        open_c = [c for c in classes if quota[c] < avail[c]]
        share = max(left // len(open_c), 1)
        for c in open_c:
            add = min(share, avail[c] - quota[c], left)
            quota[c] += add
            left -= add
            if left == 0:
                break
    out = []
    for c in classes:
        sub = df[df[cls_col] == c]
        groups = {s: g.iloc[rng.permutation(len(g))] for s, g in sub.groupby(state_col, dropna=False)}
        order = sorted(groups, key=str)
        picked, k = [], 0
        while len(picked) < quota[c]:
            for s in order:
                if k < len(groups[s]) and len(picked) < quota[c]:
                    picked.append(groups[s].iloc[k])
            k += 1
        out.append(pd.DataFrame(picked))
    return pd.concat(out)


# ----------------------------------------------------------------------------- OSM extraction (streaming)
def extract_osm_solar(pbf: Path = PBF, out: Path = SOLAR_FARMS, min_area_ha: float = MIN_AREA_HA) -> gpd.GeoDataFrame:
    """Two streaming passes (ways, then only the needed nodes). Closed ways only; area in EPSG:3035."""
    import osmium
    from shapely.geometry import Polygon

    flt = osmium.filter.TagFilter(("power", "plant"), ("power", "generator"))
    ways: dict[int, tuple[str, list[int]]] = {}
    for w in osmium.FileProcessor(str(pbf), osmium.osm.WAY).with_filter(flt):
        if not w.is_closed() or len(w.nodes) < 4:
            continue
        tags = {t.k: t.v for t in w.tags}
        if is_ground_solar(tags):
            ways[w.id] = (tags["power"], [n.ref for n in w.nodes])
    ids = {r for _, refs in ways.values() for r in refs}
    coords: dict[int, tuple[float, float]] = {}
    for n in osmium.FileProcessor(str(pbf), osmium.osm.NODE).with_filter(osmium.filter.IdFilter(ids)):
        coords[n.id] = (n.location.lon, n.location.lat)
    rows = []
    for wid, (kind, refs) in ways.items():
        if any(r not in coords for r in refs):
            continue
        poly = Polygon([coords[r] for r in refs])
        if poly.is_empty or not poly.is_valid:
            poly = poly.buffer(0)
            if poly.is_empty:
                continue
        rows.append({"osm_id": f"way/{wid}", "osm_power": kind, "geometry": poly})
    g = gpd.GeoDataFrame(rows, geometry="geometry", crs=4326)
    gm = g.to_crs(METRIC)
    g["area_ha"] = gm.area / 1e4
    c = gm.geometry.centroid.to_crs(4326)
    g["lon"], g["lat"] = c.x.to_numpy(), c.y.to_numpy()
    g = g[g["area_ha"] >= min_area_ha].reset_index(drop=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    g.to_parquet(out)
    return g


# ----------------------------------------------------------------------------- v2: relations and dedup
def assemble_multipolygon(outer_lines: list, inner_lines: list):
    """Assemble a (multi)polygon from member way coordinate lists: merge touching lines, polygonize rings, subtract
    inner rings. Returns None when no closed outer ring results (e.g. members cut by the extract boundary)."""
    from shapely.geometry import LineString
    from shapely.ops import linemerge, polygonize, unary_union

    def rings(lines):
        ls = [LineString(c) for c in lines if len(c) >= 2]
        if not ls:
            return []
        return list(polygonize(linemerge(unary_union(ls)) if len(ls) > 1 else ls[0]))

    outers = rings(outer_lines)
    if not outers:
        return None
    geom = unary_union([o if o.is_valid else o.buffer(0) for o in outers])
    inners = rings(inner_lines)
    if inners:
        geom = geom.difference(unary_union([i if i.is_valid else i.buffer(0) for i in inners]))
    return None if geom.is_empty else geom


def dedup_polygons(g: gpd.GeoDataFrame, member_way_ids: set[str], cover: float = DEDUP_COVER) -> gpd.GeoDataFrame:
    """Drop (1) ways that are members of a kept relation and (2) polygons (EPSG:4326 in, areas in EPSG:3035) whose
    area is covered more than `cover` by larger, already kept polygons. Relations win ties against ways."""
    from shapely import STRtree

    g = g[~g.osm_id.isin(member_way_ids)].copy()
    gm = g.to_crs(METRIC)
    order = np.lexsort((gm.osm_id.str.startswith("relation/").to_numpy() == False, -gm.area.to_numpy()))
    geoms = gm.geometry.to_numpy()
    tree = STRtree(geoms)
    keep = np.ones(len(g), bool)
    rank = np.empty(len(g), int)
    rank[order] = np.arange(len(g))
    for i in order:
        a = geoms[i].area
        if a == 0:
            keep[i] = False
            continue
        cov = 0.0
        for j in tree.query(geoms[i], predicate="intersects"):
            if j != i and keep[j] and rank[j] < rank[i]:
                cov += geoms[i].intersection(geoms[j]).area
        if cov / a > cover:
            keep[i] = False
    return g[keep].reset_index(drop=True)


def extract_osm_solar_v2(pbf: Path = PBF, out: Path = SOLAR_FARMS_V2, min_area_ha: float = MIN_AREA_HA,
                         ways_path: Path = SOLAR_FARMS) -> tuple[gpd.GeoDataFrame, dict]:
    """v1 ways plus multipolygon relations with the same tag rules, streamed in three passes (relations, member ways,
    needed nodes). Relation tags decide (old-style untagged relations whose outer way carries the tags are already in
    v1 as closed ways). Returns the table and a small stats dict."""
    import osmium

    flt = osmium.filter.TagFilter(("power", "plant"), ("power", "generator"))
    rels: dict[int, tuple[str, list[tuple[int, str]]]] = {}
    for r in osmium.FileProcessor(str(pbf), osmium.osm.RELATION).with_filter(flt):
        tags = {t.k: t.v for t in r.tags}
        if tags.get("type") not in ("multipolygon", None) or not is_ground_solar(tags):
            continue
        rels[r.id] = (tags["power"], [(m.ref, m.role) for m in r.members if m.type == "w"])
    need = {ref for _, mem in rels.values() for ref, _ in mem}
    way_nodes: dict[int, list[int]] = {}
    for w in osmium.FileProcessor(str(pbf), osmium.osm.WAY).with_filter(osmium.filter.IdFilter(need)):
        way_nodes[w.id] = [n.ref for n in w.nodes]
    ids = {n for refs in way_nodes.values() for n in refs}
    coords: dict[int, tuple[float, float]] = {}
    for n in osmium.FileProcessor(str(pbf), osmium.osm.NODE).with_filter(osmium.filter.IdFilter(ids)):
        coords[n.id] = (n.location.lon, n.location.lat)
    rows, members, incomplete = [], set(), 0
    for rid, (kind, mem) in rels.items():
        if any(ref not in way_nodes or any(n not in coords for n in way_nodes[ref]) for ref, _ in mem):
            incomplete += 1
            continue
        lines = {"outer": [], "inner": []}
        for ref, role in mem:
            lines["inner" if role == "inner" else "outer"].append([coords[n] for n in way_nodes[ref]])
        geom = assemble_multipolygon(lines["outer"], lines["inner"])
        if geom is None:
            incomplete += 1
            continue
        rows.append({"osm_id": f"relation/{rid}", "osm_power": kind, "geometry": geom})
        members |= {f"way/{ref}" for ref, _ in mem}
    rel = gpd.GeoDataFrame(rows, geometry="geometry", crs=4326)
    rm = rel.to_crs(METRIC)
    rel["area_ha"] = rm.area / 1e4
    c = rm.geometry.centroid.to_crs(4326)
    rel["lon"], rel["lat"] = c.x.to_numpy(), c.y.to_numpy()
    rel = rel[rel.area_ha >= min_area_ha].reset_index(drop=True)
    ways = gpd.read_parquet(ways_path)
    allp = pd.concat([ways.assign(source_geom="way"), rel.assign(source_geom="relation")], ignore_index=True)
    allp = gpd.GeoDataFrame(allp, geometry="geometry", crs=4326)
    # members of kept relations only (relations below min area are not kept, their member ways stay)
    kept_members = set()
    for rid in rel.osm_id:
        kept_members |= {f"way/{ref}" for ref, _ in rels[int(rid.split("/")[1])][1]}
    v2 = dedup_polygons(allp, kept_members)
    out.parent.mkdir(parents=True, exist_ok=True)
    v2.to_parquet(out)
    stats = {"relations_tagged": len(rels), "relations_incomplete": incomplete, "relations_ge_1ha": len(rel),
             "ways_v1": len(ways), "ways_dropped_member": int(ways.osm_id.isin(kept_members).sum()),
             "v2_total": len(v2), "v2_relations": int((v2.source_geom == "relation").sum())}
    return v2, stats


def polygon_extent_m(geoms_3035) -> pd.DataFrame:
    """Longest side of the minimum rotated rectangle and the equivalent square side (metres)."""
    ext, eq = [], []
    for g in geoms_3035:
        r = g.minimum_rotated_rectangle
        xy = np.asarray(r.exterior.coords)[:4]
        sides = [float(np.hypot(*(xy[(k + 1) % 4] - xy[k]))) for k in range(2)]
        ext.append(max(sides))
        eq.append(float(np.sqrt(g.area)))
    return pd.DataFrame({"extent_max_m": ext, "extent_eq_m": eq})


# ----------------------------------------------------------------------------- label classes
def load_registry_pv() -> pd.DataFrame:
    assert_no_registry_dates(REG_COLUMNS)
    r = pd.read_parquet(paths.PROCESSED / "registry" / "registry_sites.parquet", columns=REG_COLUMNS)
    r = r[r.technology == "ground_pv"].copy()
    r["mw"] = r.net_kw / 1000.0
    return r


def xy_3035(lon, lat) -> np.ndarray:
    from bo.dl.pool_ee import to_3035

    x, y = to_3035(lon, lat)
    return np.column_stack([x, y])


def build_classes(osm: gpd.GeoDataFrame, reg_all: pd.DataFrame) -> tuple[gpd.GeoDataFrame, pd.DataFrame]:
    """(OSM polygons with class A or B and matched registry capacity, registry-only class C rows).

    Operational ground-PV sites with coord_unc_m <= 50 and a capacity are the match candidates."""
    reg_all = reg_all.assign(mw=reg_all.net_kw / 1000.0)
    reg = reg_all[(reg_all.reg_status == "In Betrieb") & (reg_all.coord_unc_m <= MAX_UNC_M)
                  & reg_all.lat.notna() & reg_all.lon.notna()].reset_index(drop=True)
    pts = gpd.GeoDataFrame(reg, geometry=gpd.points_from_xy(reg.lon, reg.lat), crs=4326).to_crs(METRIC)
    polys = osm.to_crs(METRIC)
    m = match_polygons(polys, pts)
    reg["matched"] = False
    reg.loc[m.pt_idx, "matched"] = True
    o = osm.copy()
    o["label_class"] = "B"
    o["reg_site_id"] = None
    o["reg_mw"] = np.nan
    o["reg_bundesland"] = None
    o["reg_n_matched"] = 0
    # per polygon: the matched site with the largest capacity; count of matches
    mm = m.merge(reg[["site_id", "mw", "bundesland"]], left_on="pt_idx", right_index=True)
    for pid, g in mm.groupby("poly_idx"):
        top = g.sort_values("mw", ascending=False).iloc[0]
        o.loc[pid, ["label_class", "reg_site_id", "reg_mw", "reg_bundesland", "reg_n_matched"]] = [
            "A", top.site_id, g.mw.sum(), top.bundesland, len(g)]
    c = reg[~reg.matched].copy()
    c["label_class"] = "C"
    return o, c


def states_for(lon, lat) -> pd.Series:
    from bo.data.queue import assign_states, german_states

    df = pd.DataFrame({"lat": np.asarray(lat, float), "lon": np.asarray(lon, float)})
    return assign_states(df, german_states())


def fold_table() -> pd.DataFrame:
    b = pd.read_parquet(paths.PROCESSED / "splits" / "blocks_v1.parquet")
    return b.drop_duplicates("block_id").set_index("block_id")["fold"]


def annotate_blocks(df: pd.DataFrame) -> pd.DataFrame:
    """Add block_id (50 km, EPSG:3035 of the point), fold (NaN for blocks without queue sites) and the three
    exclusion reasons of the pool rule (`bo.dl.pool_ee.exclusion_reasons`)."""
    from bo.dl.pool_ee import block_ids, exclusion_reasons, load_exclusion

    xy = xy_3035(df.lon, df.lat)
    out = df.copy()
    out["block_id"] = block_ids(xy[:, 0], xy[:, 1])
    out["fold"] = out["block_id"].map(fold_table())
    f0_blocks, f0_xy, q_xy = load_exclusion()
    r = exclusion_reasons(out.lon.to_numpy(), out.lat.to_numpy(), f0_blocks, f0_xy, q_xy)
    for c in r.columns:
        out[c] = r[c].to_numpy()
    out["held_out"] = r.any(axis=1).to_numpy()
    return out


def random_land(n: int, seed: int, forbid_xy: np.ndarray, min_dist_m: float) -> pd.DataFrame:
    import shapely

    from bo.data.queue import german_states

    land = german_states().geometry.union_all()
    rng = np.random.default_rng(seed)
    minx, miny, maxx, maxy = land.bounds
    rows = []
    while len(rows) < n:
        x, y = rng.uniform(minx, maxx, 4000), rng.uniform(miny, maxy, 4000)
        inside = shapely.contains_xy(land, x, y)
        p = pd.DataFrame({"lon": x[inside], "lat": y[inside]})
        keep = far_from(xy_3035(p.lon, p.lat), forbid_xy, min_dist_m)
        rows.append(p[keep])
        if sum(len(r) for r in rows) >= n:
            break
    return pd.concat(rows).iloc[:n].reset_index(drop=True)


def pool_and_queue_xy() -> np.ndarray:
    q = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1.parquet", columns=["lon", "lat"])
    p = pd.read_parquet(paths.PROCESSED / "dl" / "pool_ee_sites.parquet", columns=["lon", "lat"])
    return xy_3035(np.r_[q.lon, p.lon], np.r_[q.lat, p.lat])


def make_candidates(osm: gpd.GeoDataFrame, seed: int) -> pd.DataFrame:
    """Class A/B/C, negatives, block/fold and exclusion annotation for an OSM polygon table (no file written)."""
    reg_all = load_registry_pv()
    o, c = build_classes(osm, reg_all)
    # everything that must stay 1 km away from a negative: OSM solar, any registry PV or battery site
    reg_full = pd.read_parquet(paths.PROCESSED / "registry" / "registry_sites.parquet", columns=["lat", "lon"]).dropna()
    forbid = np.vstack([xy_3035(reg_full.lon, reg_full.lat), xy_3035(osm.lon, osm.lat)])
    # polygons are larger than their centroid: buffer by the polygon extent via the polygon vertices as well
    om = osm.to_crs(METRIC)
    verts = np.vstack([np.asarray(g.exterior.coords)[:, :2] for g in om.geometry.explode(index_parts=False)
                       if g.geom_type == "Polygon"])
    forbid = np.vstack([forbid, verts[::5]])

    pos = pd.DataFrame(o.drop(columns="geometry"))
    pos["source"] = "osm"
    pos["id"] = pos.osm_id
    cc = c.rename(columns={"site_id": "reg_site_id"}).assign(source="registry", id=lambda d: "reg_" + d.reg_site_id,
                                                           reg_mw=lambda d: d.mw, reg_bundesland=lambda d: d.bundesland)
    pos["bundesland"] = pos.reg_bundesland
    miss = pos.bundesland.isna()
    pos.loc[miss, "bundesland"] = states_for(pos.lon[miss], pos.lat[miss]).to_numpy()
    cc["bundesland"] = cc.bundesland
    cols = ["id", "label_class", "source", "lon", "lat", "bundesland", "reg_mw"]
    allpos = pd.concat([pos[cols + ["area_ha", "osm_id"]], cc[cols]], ignore_index=True)
    allpos["cap_class"] = allpos.reg_mw.map(lambda m: capacity_class(m) if pd.notna(m) else None)

    hard = pd.read_parquet(paths.PROCESSED / "labels" / "osm_hard_negative_candidates.parquet")
    hard = hard[far_from(xy_3035(hard.lon, hard.lat), forbid, NEG_MIN_DIST_M)].copy()
    hard["id"] = hard.osm_id
    hard["label_class"] = "N_lookalike"
    hard["source"] = "osm_lookalike"
    hard["bundesland"] = states_for(hard.lon, hard.lat).to_numpy()
    rnd = random_land(4000, seed, forbid, NEG_MIN_DIST_M)
    rnd["id"] = [f"rndpv_{i:05d}" for i in range(len(rnd))]
    rnd["label_class"] = "N_random"
    rnd["source"] = "random"
    rnd["bundesland"] = states_for(rnd.lon, rnd.lat).to_numpy()
    neg = pd.concat([hard[["id", "label_class", "source", "lon", "lat", "bundesland", "osm_category"]],
                     rnd[["id", "label_class", "source", "lon", "lat", "bundesland"]]], ignore_index=True)

    cand = annotate_blocks(pd.concat([allpos, neg], ignore_index=True))
    ptree = cKDTree(xy_3035(*[pd.read_parquet(paths.PROCESSED / "dl" / "pool_ee_sites.parquet")[k] for k in ("lon", "lat")]))
    cand["near_pool_site"] = ptree.query(xy_3035(cand.lon, cand.lat))[0] < POOL_MIN_DIST_M
    return cand


def build(seed: int = paths.SEED) -> dict:
    rng = np.random.default_rng(seed)
    osm = gpd.read_parquet(SOLAR_FARMS)
    cand = make_candidates(osm, seed)
    DL_DIR.mkdir(parents=True, exist_ok=True)
    cand.to_parquet(CANDIDATES, index=False)

    held = cand[cand.held_out]
    held.to_parquet(HELD_OUT, index=False)
    avail = cand[~cand.held_out & ~cand.near_pool_site]

    posA = avail[avail.label_class == "A"].dropna(subset=["cap_class"])
    pick_pos = stratified_take(posA, N_POS, "cap_class", "bundesland", rng)
    nl = avail[avail.label_class == "N_lookalike"]
    nr = avail[avail.label_class == "N_random"]
    half = N_NEG // 2
    pick_neg = pd.concat([nl.iloc[rng.permutation(len(nl))[:half]], nr.iloc[rng.permutation(len(nr))[:half]]])
    fetch = pd.concat([pick_pos, pick_neg], ignore_index=True)
    fetch = fetch[["id", "label_class", "lon", "lat", "bundesland", "cap_class", "area_ha", "osm_category", "block_id",
                   "fold"]].rename(columns={"id": "site_id"})
    fetch.to_parquet(FETCH_LIST, index=False)
    assert not fetch.site_id.isin(held.id).any()

    write_summary(cand, fetch)
    return {"candidates": len(cand), "held_out": len(held), "fetch": len(fetch)}


def write_summary(cand: pd.DataFrame, fetch: pd.DataFrame, out: Path = SUMMARY) -> None:
    rows = []

    def add(table, group, keys, df):
        for k, n in df.groupby(keys, dropna=False).size().items():
            k = k if isinstance(k, tuple) else (k,)
            rows.append({"table": table, "group": group, "value": "|".join(str(x) for x in k), "n": int(n)})

    cand = cand.copy()
    cand["size_class"] = pd.cut(cand.area_ha, [1, 5, 20, 100, np.inf], right=False,
                                labels=["1-5 ha", "5-20 ha", "20-100 ha", ">=100 ha"]).astype(object)
    cand["fold_s"] = cand.fold.map(lambda f: "none" if pd.isna(f) else str(int(f)))
    fetch = fetch.copy()
    fetch["fold_s"] = fetch.fold.map(lambda f: "none" if pd.isna(f) else str(int(f)))
    for name, df in (("candidates", cand), ("held_out", cand[cand.held_out]), ("fetch_list", fetch)):
        add(name, "class", ["label_class"], df)
        add(name, "state", ["label_class", "bundesland"], df)
        add(name, "fold", ["label_class", "fold_s"], df)
    add("candidates", "osm_area_class", ["label_class", "size_class"], cand[cand.source == "osm"])
    add("candidates", "capacity_class", ["label_class", "cap_class"], cand[cand.cap_class.notna()])
    add("fetch_list", "capacity_class", ["label_class", "cap_class"], fetch)
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out, index=False)


def pick_large_fetch(cand: pd.DataFrame, osm: gpd.GeoDataFrame, existing: pd.DataFrame, rng: np.random.Generator,
                     n_mid: int = 150, n_neg: int = 50, neg_min_area_ha: float = 10.0,
                     near_existing_m: float = 500.0) -> pd.DataFrame:
    """Supplement list: all class A >= 100 MW, up to `n_mid` class A at 20-100 MW, plus `n_neg` large look-alikes.
    Candidates must be outside the exclusion rules and the pool, not in `existing`, and not within `near_existing_m`
    of an existing fetch-list point (a way replaced by a relation would duplicate a site)."""
    avail = cand[~cand.held_out & ~cand.near_pool_site & ~cand.id.isin(existing.site_id)]
    ex_xy = xy_3035(existing.lon, existing.lat)
    avail = avail[far_from(xy_3035(avail.lon, avail.lat), ex_xy, near_existing_m)]
    a = avail[(avail.label_class == "A") & avail.cap_class.isin([">=100 MW", "20-100 MW"])]
    big = a[a.cap_class == ">=100 MW"]
    mid = a[a.cap_class == "20-100 MW"]
    mid = stratified_take(mid.assign(_c="x"), n_mid, "_c", "bundesland", rng).drop(columns="_c")
    pos = pd.concat([big, mid])
    ext = osm.set_index("osm_id").to_crs(METRIC).geometry
    ex = polygon_extent_m(ext.loc[pos.osm_id].to_numpy())
    pos = pos.assign(extent_max_m=ex.extent_max_m.to_numpy(), extent_eq_m=ex.extent_eq_m.to_numpy())
    hard_area = pd.read_parquet(paths.PROCESSED / "labels" / "osm_hard_negative_candidates.parquet",
                                columns=["osm_id", "area_m2"]).set_index("osm_id").area_m2
    nl = avail[avail.label_class == "N_lookalike"].copy()
    nl["area_ha"] = nl.id.map(hard_area) / 1e4  # look-alikes carry area_m2 in the source table, not area_ha
    nl = nl[nl.area_ha >= neg_min_area_ha]
    nl = nl.assign(extent_max_m=np.nan, extent_eq_m=np.sqrt(nl.area_ha * 1e4))
    nl = stratified_take(nl, n_neg, "osm_category", "bundesland", rng)
    out = pd.concat([pos, nl], ignore_index=True)
    out = out[["id", "label_class", "lon", "lat", "bundesland", "cap_class", "area_ha", "osm_category", "block_id",
               "fold", "extent_max_m", "extent_eq_m"]].rename(columns={"id": "site_id"})
    return out


def build_v2(seed: int = paths.SEED) -> dict:
    """v2 candidates, held-out table, supplement fetch list and summary. Never writes the v1 files."""
    rng = np.random.default_rng(seed)
    osm = gpd.read_parquet(SOLAR_FARMS_V2)
    cand = make_candidates(osm, seed)
    cand.to_parquet(CANDIDATES_V2, index=False)
    held = cand[cand.held_out]
    held.to_parquet(HELD_OUT_V2, index=False)
    existing = pd.read_parquet(FETCH_LIST)
    fetch = pick_large_fetch(cand, osm, existing, rng)
    fetch.to_parquet(FETCH_LARGE, index=False)
    assert not fetch.site_id.isin(held.id).any() and not fetch.fold.eq(0).any()
    write_summary(cand, fetch, SUMMARY_V2)
    return {"candidates": len(cand), "held_out": len(held), "fetch_large": len(fetch)}


if __name__ == "__main__":
    import sys

    if "--v2" in sys.argv:
        if "--extract" in sys.argv or not SOLAR_FARMS_V2.exists():
            g, st = extract_osm_solar_v2()
            print(st)
        print(build_v2())
        raise SystemExit

    if "--extract" in sys.argv or not SOLAR_FARMS.exists():
        g = extract_osm_solar()
        print(len(g), g.area_ha.describe())
    print(build())
