"""Context-matched farmland negatives (bo.dl.pv_farmland): exclusion geometry on synthetic data, determinism, no
fold-0 block, fetch-list schema, no coordinates in results files."""

import numpy as np
import pandas as pd
import pytest
import shapely
from shapely.geometry import box

from bo import paths
from bo.dl import pv_farmland as F

B = F.BLOCK_M
FETCH_DTYPE_COLS = ("site_id", "label_class", "lon", "lat", "bundesland", "cap_class", "area_ha", "osm_category",
                    "block_id", "fold")


def _ctx(**kw) -> F.Context:
    """Six 50 km blocks in a row E0..E5 (N0): folds 0, 1, 2, 3, 4, 1. One 1 km2 PV polygon in the middle of each
    development block; Germany is the whole strip."""
    block_fold = {f"E{i}N0": f for i, f in enumerate([0, 1, 2, 3, 4, 1])}
    polys = [box(i * B + 24_500, 24_500, i * B + 25_500, 25_500) for i in range(1, 6)]
    base = {"block_fold": block_fold, "land": box(0, 0, 6 * B, B), "osm_ring": polys, "mapped_pv": list(polys),
                "registry_pv_xy": np.empty((0, 2)), "fold0_xy": np.empty((0, 2)), "site_xy": np.empty((0, 2))}
    base.update(kw)
    return F.Context(**base)


def _all_crop(xy):
    return np.full(len(xy), F.CROPLAND)


def test_fold_allocation_largest_remainder():
    a = F.fold_allocation({1: 105, 2: 112, 3: 126, 4: 116}, 200)
    assert sum(a.values()) == 200
    assert a == {1: 46, 2: 49, 3: 55, 4: 50}
    with pytest.raises(ValueError):
        F.fold_allocation({0: 3, 1: 4}, 10)


def test_block_bounds_and_sampling_inside_blocks():
    assert F.block_bounds("E2N-1") == (2 * B, -B, 3 * B, 0.0)
    xy = F.sample_in_blocks(["E1N0", "E3N0"], 500, np.random.default_rng(0))
    ix = np.floor(xy[:, 0] / B).astype(int)
    assert set(ix) == {1, 3} and (xy[:, 1] >= 0).all() and (xy[:, 1] < B).all()


def test_screen_ring_distance_to_polygon_edge():
    ctx = _ctx()
    c = np.array([B + 25_000, 25_000])  # polygon centre, block E1 (fold 1)
    pts = np.array([c, c + [500 + 800, 0], c + [500 + 1200, 0], c + [500 + 4900, 0], c + [500 + 5200, 0],
                    [-10.0, 10.0]])
    s = F.screen(pts, ctx)
    assert s["in_germany"].tolist() == [True, True, True, True, True, False]
    assert s["ring_1_to_5km_osm_pv"].tolist() == [False, False, True, True, False, False]
    assert s.loc[2, "dist_osm_pv_m"] == pytest.approx(1200)


def test_screen_exclusions():
    pts = np.array([[B + 28_000, 25_000], [B + 25_000, 28_000], [B + 25_000, 22_000], [B + 22_000, 25_000],
                    [B + 27_000, 27_000]], float)  # all 2.1 to 2.5 km from the E1 polygon; p4 is the control
    ctx = _ctx(mapped_pv=_ctx().mapped_pv + [box(B + 25_100, 28_100, B + 25_200, 28_200)],  # mapped PV near p1
               registry_pv_xy=np.array([[B + 28_250, 25_000]]),  # registry PV 250 m from p0
               fold0_xy=np.array([[B + 25_000, 18_000]]),  # fold-0 site 4 km from p2
               site_xy=np.array([[B + 20_500, 25_000]]))  # PV-track site 1.5 km from p3
    s = F.screen(pts, ctx)
    assert s["ring_1_to_5km_osm_pv"].all()
    assert s["no_mapped_pv_300m"].tolist() == [True, False, True, True, True]
    assert s["no_registry_pv_300m"].tolist() == [False, False, True, True, True]
    assert s["far_from_fold0_5km"].tolist() == [False, False, False, True, True]
    assert s["far_from_sites_2km"].tolist() == [False, False, False, False, True]
    assert s["footprint_no_fold0_block"].tolist() == [False, False, False, False, True]
    m = s[list(F.STEPS[:8])].to_numpy()
    assert (m[:, 1:] <= m[:, :-1]).all()  # cumulative


def test_screen_footprint_near_fold0_block_is_excluded():
    ctx = _ctx(osm_ring=[box(B + 1_600, 24_500, B + 2_600, 25_500)], mapped_pv=[])
    near_edge = np.array([[B + 100, 25_000]])  # 100 m inside fold-1 block E1, chip half-width 160 m
    s = F.screen(near_edge, ctx)
    assert s.loc[0, "far_from_sites_2km"] and not s.loc[0, "footprint_no_fold0_block"]


def test_draw_deterministic_dev_only_and_valid():
    ctx = _ctx()
    alloc = {1: 6, 2: 5, 3: 4, 4: 5}
    a, ca = F.draw_points(ctx, alloc, _all_crop, seed=paths.SEED, n_gen=3000)
    b, cb = F.draw_points(ctx, alloc, _all_crop, seed=paths.SEED, n_gen=3000)
    pd.testing.assert_frame_equal(a, b)
    pd.testing.assert_frame_equal(ca, cb)
    c, _ = F.draw_points(ctx, alloc, _all_crop, seed=paths.SEED + 1, n_gen=3000)
    assert not np.allclose(a[["x", "y"]].to_numpy(), c[["x", "y"]].to_numpy())
    assert a.groupby("fold").size().to_dict() == alloc
    assert a.fold.isin(F.DEV_FOLDS).all()
    assert not a.block_id.map(ctx.block_fold).eq(0).any()
    assert all(not (F.footprint_blocks_3035(x, y) & ctx.fold0_blocks) for x, y in a[["x", "y"]].to_numpy())
    d = F.dist_to_geoms(a[["x", "y"]].to_numpy(), ctx.osm_ring, 1e9)
    assert ((d >= F.RING_MIN_M) & (d <= F.RING_MAX_M)).all()
    assert a.site_id.is_unique
    drawn = ca[ca.step == "drawn"].set_index("fold").n.to_dict()
    assert drawn == alloc


def test_draw_respects_landcover_and_counts_checked():
    ctx = _ctx()

    def half_crop(xy):  # cropland where x is in the western half of its block
        return np.where((xy[:, 0] % B) < B / 2, F.CROPLAND, 30)

    pts, counts = F.draw_points(ctx, {1: 5, 2: 5, 3: 5, 4: 5}, half_crop, n_gen=3000)
    assert ((pts.x % B) < B / 2).all()
    c = counts.set_index(["fold", "step"]).n
    for f in F.DEV_FOLDS:
        assert c[(f, "cropland")] <= c[(f, "cropland_checked")] <= c[(f, "footprint_no_fold0_block")]


def test_draw_refuses_fold0_and_short_supply():
    with pytest.raises(ValueError):
        F.draw_points(_ctx(), {0: 3}, _all_crop, n_gen=100)
    with pytest.raises(RuntimeError):
        F.draw_points(_ctx(), {1: 5}, lambda xy: np.zeros(len(xy), int), n_gen=500)


def test_assert_dev_points_rejects_fold0_violations():
    ctx = _ctx(fold0_xy=np.array([[B + 30_000, 25_000]]))
    p = pd.DataFrame({"fold": [1], "x": [B + 28_000.0], "y": [25_000.0], "block_id": ["E1N0"]})
    with pytest.raises(AssertionError):
        F.assert_dev_points(p, ctx)
    with pytest.raises(AssertionError):
        F.assert_dev_points(p.assign(fold=0), _ctx())


def test_fetch_list_schema_matches_pv_fetch_list():
    pts = pd.DataFrame({"site_id": ["farmland_f1_000", "farmland_f2_000"], "lon": [10.0, 11.0], "lat": [50.0, 51.0],
                        "bundesland": ["Bayern", "Sachsen"], "block_id": ["E1N0", "E2N0"], "fold": [1, 2]})
    fl = F.fetch_list(pts)
    assert list(fl.columns) == F.FETCH_COLUMNS
    assert (fl.label_class == F.LABEL_CLASS).all() and fl.fold.dtype == float and fl.area_ha.isna().all() and fl.cap_class.isna().all()
    ref = paths.PROCESSED / "dl" / "pv_fetch_list.parquet"
    if ref.exists():
        import pyarrow.parquet as pq

        assert pq.read_schema(ref).names == F.FETCH_COLUMNS
        r = pd.read_parquet(ref).head(2)
        for c in FETCH_DTYPE_COLS:
            assert fl[c].dtype == r[c].dtype
    from bo.dl.pv_ee import ordered_sites

    o = ordered_sites(fl)  # the PV2 recipe accepts the list
    assert set(o.pool_id) == {"pv_farmland_f1_000", "pv_farmland_f2_000"}


def test_no_coordinates_in_results(tmp_path):
    ctx = _ctx()
    pos, alloc = {1: 3, 2: 3, 3: 3, 4: 3}, {1: 2, 2: 2, 3: 2, 4: 2}
    _, counts = F.draw_points(ctx, alloc, _all_crop, n_gen=2000)
    out = pd.concat([pd.DataFrame(F.allocation_rows(pos, alloc)), counts, F.total_rows(counts)])
    F.assert_no_coordinates(out)
    assert list(out.columns) == F.COUNT_COLUMNS
    with pytest.raises(AssertionError):
        F.assert_no_coordinates(pd.DataFrame({"lon": [1.0]}))
    for p in [F.COUNTS, F.RECALL]:
        if p.exists():
            r = pd.read_csv(p)
            F.assert_no_coordinates(r)
            assert not r.astype(str).apply(lambda s: s.str.contains("farmland_f")).any().any()


def test_recall_table_on_synthetic_scores():
    rng = np.random.default_rng(0)
    n = 120
    y = np.r_[np.ones(60, int), np.zeros(60, int)]
    blocks = np.array([f"B{i % 12}" for i in range(n)])
    good = [np.r_[rng.uniform(0.6, 1, 60), rng.uniform(0, 0.4, 60)] for _ in range(2)]
    flat = [rng.uniform(size=n)]
    t = F.recall_table(y, {"sc": good, "lr5": flat}, blocks, n_boot=200)
    t = t.set_index("arm")
    assert t.loc["sc", "value"] == 1.0 and t.loc["lr5", "value"] < 0.5
    assert t.loc["sc", "n_runs"] == 2 and t.loc["sc", "n_neg"] == 60
    with pytest.raises(ValueError):
        F.recall_table(y, {"sc": [np.full(n, np.nan)]}, blocks, n_boot=10)


def test_score_without_shards_is_a_noop(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "SHARD_DIR", tmp_path / "none")
    assert F.shards_present(tmp_path / "none") == 0
    assert F.run_score() == 0
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "pv_farmland_f1_000.npz").write_bytes(b"")
    assert F.shards_present(tmp_path / "s") == 1
    assert F.main(["refit-tf"]) == 2  # the full SC/PT re-fit runs only inside `score`


def test_shapely_contains_on_strip():
    assert shapely.contains_xy(_ctx().land, 10.0, 10.0)


# ------------------------------------------------------------------------------- scoring amendment (a) and (b)
def _gb_data(n_dev=40, n_farm=4, seed=0):
    from bo.dl.train import gb_feature_names

    rng = np.random.default_rng(seed)
    cols = list(gb_feature_names())[:5]
    y = np.r_[np.arange(n_dev) % 2, -np.ones(n_farm, int)]
    feats = pd.DataFrame(rng.normal(size=(n_dev + n_farm, 5)) + y[:, None].clip(0) * 0.8, columns=cols)
    folds = np.r_[np.arange(n_dev) % 4 + 1, np.arange(n_farm) % 4 + 1]
    ids = np.array([f"d{i}" for i in range(n_dev)] + [f"farmland_f{f}_{i:03d}" for i, f in
                                                      enumerate(folds[n_dev:])])
    extra = np.r_[np.zeros(n_dev, bool), np.ones(n_farm, bool)]
    return feats, y, folds, ids, extra


def _write_gb_parts(tmp_path, feats, y, folds, ids, extra, seeds=(20, 21), gi=0):
    import json

    from bo.dl import pv
    from bo.dl.d8r import grid, make_gbp

    dev = ~extra  # the stored parts never saw farmland rows
    for r in seeds:
        for k in F.DEV_FOLDS:
            tr, sc = pv.splits_rows(y[dev], folds[dev], k)
            clf = make_gbp(grid()[gi], paths.SEED + r).fit(feats[dev].iloc[tr], y[dev][tr])
            name = pv.part_name("gbt", r, k)
            pd.DataFrame({"pv_id": ids[dev][sc], "fold": k, "p_pv": pv.pv_col(clf, feats[dev].iloc[sc])}).to_csv(
                tmp_path / f"{name}.csv", index=False)
            (tmp_path / f"{name}.json").write_text(json.dumps({"chosen_grid_index": gi,
                                                               "chosen_params": grid()[gi]}))


def test_refit_check_gb_reproduces_and_detects_drift(tmp_path):
    feats, y, folds, ids, extra = _gb_data()
    _write_gb_parts(tmp_path, feats, y, folds, ids, extra)
    chk, sc = F.refit_check_gb(feats, y, folds, ids, extra, parts_dir=tmp_path, seeds=(20, 21))
    assert len(chk) == 8 and (chk.reproduced == "yes").all() and (chk.max_abs_diff <= F.REPRO_TOL).all()
    assert (chk.n_compared == chk.n_stored).all()
    assert F.reproduced_arms(chk) == {"gbt"}
    assert sc.is_farmland.sum() == 2 * extra.sum()  # farmland scored once per seed, in its own fold
    assert (sc[sc.is_farmland].pv_id.str.slice(10, 11).astype(int) == sc[sc.is_farmland].fold).all()
    p = tmp_path / "gbt_r21_split3.csv"
    d = pd.read_csv(p)
    d.loc[0, "p_pv"] += 1e-6
    d.to_csv(p, index=False)
    chk2, _ = F.refit_check_gb(feats, y, folds, ids, extra, parts_dir=tmp_path, seeds=(20, 21))
    bad = chk2[chk2.reproduced == "no"]
    assert list(zip(bad.seed_r, bad.split, strict=True)) == [(21, 3)]
    assert F.reproduced_arms(chk2) == set()


def test_refit_check_baselines(tmp_path):
    from bo.dl import pv, pv_dev

    rng = np.random.default_rng(3)
    _, y, folds, ids, extra = _gb_data()
    cols = sorted(pv_dev.BASELINE_ALLOW)
    bfe = pd.DataFrame(rng.normal(size=(len(y), len(cols))), columns=cols)
    dev = ~extra
    oof = pv_dev.baseline_oof(bfe[dev].reset_index(drop=True), y[dev], folds[dev])
    stored = pd.concat([pd.DataFrame({"pv_id": ids[dev], "fold": folds[dev], "arm": a, "seed_r": 0, "p_pv": p})
                        for a, p in oof.items()])
    chk, _ = F.refit_check_baselines(bfe, y, folds, ids, extra, stored)
    assert set(chk.arm) == {"lr5", "vv_median"} and (chk.reproduced == "yes").all()
    stored.loc[stored.arm == "lr5", "p_pv"] *= 0.5
    chk2, _ = F.refit_check_baselines(bfe, y, folds, ids, extra, stored)
    assert F.reproduced_arms(chk2) == {"vv_median"}
    assert pv.FPR_TARGET == 0.05


def test_compare_scores_requires_full_coverage():
    st = pd.DataFrame({"pv_id": ["a", "b", "c"], "p_pv": [0.1, 0.2, 0.3]})
    ok = F.compare_scores(["a", "b", "c", "f"], [0.1, 0.2, 0.3, 0.9], [False, False, False, True], st)
    assert ok["reproduced"] == "yes" and ok["n_compared"] == 3
    part = F.compare_scores(["a", "b"], [0.1, 0.2], [False, False], st)
    assert part["reproduced"] == "no"


def _tf_data(n_dev=16, n_farm=2, t=24):
    from bo.dl import pv

    rng = np.random.default_rng(5)
    n = n_dev + n_farm
    months = np.array([f"{2017 + i // 12}-{i % 12 + 1:02d}" for i in range(t)])
    x = rng.normal(size=(n, t, len(pv.CHANNELS), 32, 32)).astype(np.float16)
    mask = np.ones((n, t, 2, 32, 32), np.uint8)
    y = np.r_[np.arange(n_dev) % 2, -np.ones(n_farm, int)]
    folds = np.r_[np.arange(n_dev) % 4 + 1, [1, 2][:n_farm]]
    ids = np.array([f"d{i}" for i in range(n_dev)] + [f"farmland_f{f}_000" for f in folds[n_dev:]])
    extra = np.r_[np.zeros(n_dev, bool), np.ones(n_farm, bool)]
    return x, mask, y, folds, ids, extra, months


def test_refit_tf_quick_scores_fold_rows_and_farmland(tmp_path):
    import torch

    x, mask, y, folds, ids, extra, months = _tf_data()
    s = F.refit_tf(x, mask, y, folds, ids, extra, "sc", months, torch.device("cpu"), seeds=(20,), splits=(1, 2),
                   quick=True)
    assert set(s.fold) == {1, 2} and s.p_pv.between(0, 1).all()
    for k in (1, 2):
        assert set(s[s.fold == k].pv_id) == set(ids[folds == k])
    assert s.is_farmland.sum() == 2
    called = []

    def loader(k):
        called.append(k)
        return None, None

    p = F.refit_tf(x, mask, y, folds, ids, extra, "pt", months, torch.device("cpu"), seeds=(20,), splits=(3,),
                   quick=True, pt_loader=loader)
    assert called == [3] and set(p.pv_id) == set(ids[folds == 3])
    with pytest.raises(ValueError):
        F.refit_tf(x, mask, y, folds, ids, extra, "gbt", months, torch.device("cpu"))
    # correlation check against a stored part equal to the re-fit
    from bo.dl import pv

    d = s[(s.fold == 1) & ~s.is_farmland]
    d[["pv_id", "fold", "p_pv"]].to_csv(tmp_path / f"{pv.part_name('sc', 20, 1)}.csv", index=False)
    c = F.tf_correlation(s, parts_dir=tmp_path)
    r1 = c[c.split == 1].iloc[0]
    assert r1.n_compared == len(d) and r1.max_abs_diff == 0
    assert c[c.split == 2].iloc[0].n_compared == 0


def test_assemble_runs_and_load_farmland(tmp_path):
    from bo.dl.pool import shard_path
    from bo.dl.pv_ee import pool_id

    sc = pd.DataFrame({"pv_id": ["p1", "p2", "f1", "p1", "p2", "f1"], "arm": "sc", "seed_r": [20] * 3 + [21] * 3,
                       "p_pv": [0.9, 0.8, 0.1, 0.7, 0.6, 0.2]})
    y, runs = F.assemble_runs(sc, ["p1", "p2"], ["f1"], ["sc"])
    assert y.tolist() == [1, 1, 0] and len(runs["sc"]) == 2 and runs["sc"][1].tolist() == [0.7, 0.6, 0.2]
    with pytest.raises(ValueError):
        F.assemble_runs(pd.concat([sc, sc.head(1)]), ["p1"], ["f1"], ["sc"])
    months = np.array([f"2017-{m:02d}" for m in range(1, 13)])
    fl = F.fetch_list(pd.DataFrame({"site_id": ["farmland_f1_000", "farmland_f2_000"], "lon": [10.0, 11.0],
                                    "lat": [50.0, 51.0], "bundesland": ["B", "S"], "block_id": ["E1N0", "E2N0"],
                                    "fold": [1, 2]}))
    lp = tmp_path / "fl.parquet"
    fl.to_parquet(lp, index=False)
    np.savez(shard_path(pool_id("farmland_f2_000"), tmp_path), source="earthengine", months=months,
             x=np.zeros((12, 8, 32, 32), np.float16), mask=np.zeros((12, 2, 32, 32), np.uint8))
    got, xf, mf = F.load_farmland(months, root=tmp_path, list_path=lp)
    assert got.site_id.tolist() == ["farmland_f2_000"] and xf.shape == (1, 12, 8, 32, 32) and mf.shape[2] == 2
