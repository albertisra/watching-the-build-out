"""PV1 label tests: rooftop exclusion, matching radius, fold-0 exclusion, no registry dates."""

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import Point, box

from bo.data import pv_labels as pl


def test_rooftop_and_building_excluded():
    base = {"power": "plant", "plant:source": "solar"}
    assert pl.is_ground_solar(base)
    assert not pl.is_ground_solar({**base, "location": "roof"})
    assert not pl.is_ground_solar({**base, "building": "yes"})
    gen = {"power": "generator", "generator:source": "solar", "generator:method": "photovoltaic"}
    assert pl.is_ground_solar(gen)
    assert not pl.is_ground_solar({**gen, "location": "rooftop"})
    assert not pl.is_ground_solar({"power": "generator", "generator:source": "solar"})  # not photovoltaic
    assert not pl.is_ground_solar({"power": "plant", "plant:source": "wind"})


def test_matching_radius():
    polys = gpd.GeoDataFrame(geometry=[box(0, 0, 100, 100)], crs=3035)
    pts = gpd.GeoDataFrame(geometry=[Point(50, 50), Point(100 + 150, 50), Point(100 + 250, 50)], crs=3035)
    m = pl.match_polygons(polys, pts, 200.0).set_index("pt_idx")
    assert m.loc[0, "dist_m"] == 0.0
    assert m.loc[1, "dist_m"] == pytest.approx(150.0)
    assert 2 not in m.index


def test_build_classes_uses_status_and_uncertainty():
    osm = gpd.GeoDataFrame({"osm_id": ["way/1"], "osm_power": ["plant"], "area_ha": [5.0], "lon": [10.0], "lat": [50.0]},
                           geometry=[box(9.999, 49.999, 10.001, 50.001)], crs=4326)
    reg = pd.DataFrame({"site_id": ["a", "b", "c", "d"], "lon": [10.0, 10.0, 12.0, 10.0], "lat": [50.0, 50.0, 51.0, 50.0],
                        "net_kw": [2000.0, 3000.0, 4000.0, 1000.0], "reg_status": ["In Betrieb", "In Planung",
                                                                                   "In Betrieb", "In Betrieb"],
                        "bundesland": ["X"] * 4, "coord_unc_m": [7.0, 7.0, 7.0, 500.0]})
    o, c = pl.build_classes(osm, reg)
    assert o.label_class.iloc[0] == "A" and o.reg_site_id.iloc[0] == "a"
    assert list(c.site_id) == ["c"]  # planned and coarse sites are no class C either


def test_fold0_exclusion_applies():
    from bo.dl.pool_ee import exclusion_reasons

    xy0 = pl.xy_3035([10.0], [50.0])
    far = pl.xy_3035([10.0], [53.0])
    r = exclusion_reasons([10.0, 10.01, 10.5], [50.0, 50.0, 50.0], {"E0N0"}, xy0, far)
    assert bool(r.near_fold0_site.iloc[0]) and bool(r.near_fold0_site.iloc[1])  # 0 m and about 700 m
    assert not bool(r.near_fold0_site.iloc[2])


def test_fetch_list_has_no_held_out_and_no_registry_dates():
    pl.assert_no_registry_dates(pl.REG_COLUMNS)
    with pytest.raises(ValueError):
        pl.assert_no_registry_dates(["site_id", "reg_commissioning_date_first"])
    if pl.FETCH_LIST.exists() and pl.HELD_OUT.exists():
        f, h = pd.read_parquet(pl.FETCH_LIST), pd.read_parquet(pl.HELD_OUT)
        assert not f.site_id.isin(h.id).any()
        assert not any(c for c in f.columns if "date" in c or "commission" in c)
        assert not f.fold.eq(0).any()


def test_stratified_take_all_when_few_and_equal_shares():
    rng = np.random.default_rng(1)
    df = pd.DataFrame({"c": ["a"] * 50 + ["b"] * 50 + ["c"] * 5, "s": ["x", "y"] * 52 + ["x"]})
    got = pl.stratified_take(df, 40, "c", "s", rng)
    assert len(got) == 40 and (got.c == "c").sum() == 5
    assert len(pl.stratified_take(df, 500, "c", "s", rng)) == len(df)


# ------------------------------------------------------------------ v2: relations and dedup
def test_assemble_multipolygon_merges_split_outer_and_subtracts_hole():
    # outer ring split over two ways, one inner ring
    outer_a = [(0, 0), (10, 0), (10, 10)]
    outer_b = [(10, 10), (0, 10), (0, 0)]
    inner = [(4, 4), (6, 4), (6, 6), (4, 6), (4, 4)]
    g = pl.assemble_multipolygon([outer_a, outer_b], [inner])
    assert g.area == pytest.approx(100 - 4)
    assert pl.assemble_multipolygon([[(0, 0), (1, 0)]], []) is None  # open ring: no polygon


def test_dedup_drops_member_ways_and_covered_polygons():
    def mk(oid, x0, x1):
        return {"osm_id": oid, "osm_power": "plant", "geometry": box(x0, 50.0, x1, 50.01)}

    g = gpd.GeoDataFrame([mk("relation/1", 10.0, 10.02), mk("way/10", 10.0, 10.01),  # member of the relation
                          mk("way/11", 10.005, 10.015),  # inside the relation
                          mk("way/12", 10.019, 10.04),  # overlaps the relation by a small part only
                          mk("way/13", 11.0, 11.01)], geometry="geometry", crs=4326)
    out = pl.dedup_polygons(g, {"way/10"})
    assert set(out.osm_id) == {"relation/1", "way/12", "way/13"}


def test_dedup_prefers_relation_on_identical_geometry():
    g = gpd.GeoDataFrame([{"osm_id": "way/5", "geometry": box(10, 50, 10.01, 50.01)},
                          {"osm_id": "relation/5", "geometry": box(10, 50, 10.01, 50.01)}], geometry="geometry", crs=4326)
    assert list(pl.dedup_polygons(g, set()).osm_id) == ["relation/5"]


def test_polygon_extent_and_large_fetch_columns():
    ex = pl.polygon_extent_m([box(0, 0, 3000, 400)])
    assert ex.extent_max_m.iloc[0] == pytest.approx(3000.0)
    assert ex.extent_eq_m.iloc[0] == pytest.approx(np.sqrt(3000 * 400))


def test_large_fetch_list_is_disjoint_from_v1_and_held_out():
    if pl.FETCH_LARGE.exists():
        f = pd.read_parquet(pl.FETCH_LARGE)
        v1 = pd.read_parquet(pl.FETCH_LIST)
        h = pd.read_parquet(pl.HELD_OUT_V2)
        assert not f.site_id.isin(v1.site_id).any() and not f.site_id.isin(h.id).any()
        assert not f.fold.eq(0).any() and {"extent_max_m", "extent_eq_m"} <= set(f.columns)
