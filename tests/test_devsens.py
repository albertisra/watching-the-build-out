"""Development-only sensitivities (`bo.models.devsens`) on the synthetic Phase 4 fixture (tmp directories only).

The central check: no site of the locked test fold enters any fit, slot, timeline or output. Every number here is a
property of the fake data.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from bo import paths
from bo.features.site import FeatureConfig, site_features
from bo.models import design, devsens, dopclf, phase4, sensitivities
from bo.models import timeline_hook as th
from bo.models.detector import Detector
from bo.models.guards import LeakageError
from bo.timeline import splits as tsp
from test_features import synthetic_chip
from test_phase4 import _settings, make_fixture


def _coords(splits: pd.DataFrame) -> pd.DataFrame:
    b = splits["block_id"].str[1:].astype(int).to_numpy()
    rng = np.random.default_rng(paths.SEED)
    return pd.DataFrame({"queue_id": splits["queue_id"], "lat": 47.6 + (b % 10) * 0.5 + rng.normal(0, 0.01, len(b)),
                         "lon": 6.5 + (b // 10) * 0.8 + rng.normal(0, 0.01, len(b)),
                         "bundesland": [phase4_state(x) for x in b]})


def phase4_state(b: int) -> str:
    from test_phase4 import STATES

    return STATES[b % len(STATES)]


def _dev_inputs(root, n_sites=200):
    inp = make_fixture(root, n_sites=n_sites, n_unsure=0)
    rng = np.random.default_rng(1)
    alt = inp.features.copy()
    alt["s1_vv_c"] = alt["s1_vv_c"] + rng.normal(0, 0.3, len(alt))  # a perturbed "keep_bright" table
    sizes1000 = inp.sizes.assign(mw=inp.sizes["mw"] * 1.5)
    co = inp.sizes[["site_id", "technology"]].assign(reg_colocated=False)
    co1000 = co.assign(reg_colocated=rng.random(len(co)) < 0.3)
    return devsens.DevInputs(inp, _coords(inp.splits), {"keep_bright": alt}, {"grouping_1000m": sizes1000},
                             {"coloc_300m": co, "coloc_1000m": co1000})


SPECS_SMALL = ("blocks_25km", "holdout_6", "keep_bright", "centre_80m", "grouping_1000m", "coloc_1000m")


@pytest.fixture(scope="module")
def dev_run(tmp_path_factory):
    root = tmp_path_factory.mktemp("devsens")
    di = _dev_inputs(root)
    f0 = devsens.fold0_ids(di.base.splits)
    seen: dict[str, set] = {"detector": set(), "dop": set(), "timeline": set()}
    mp = pytest.MonkeyPatch()
    fit0, dfit0, tfit0 = Detector.fit, dopclf.fit, th.fit_timeline

    def fit(self, df):
        seen["detector"] |= set(df["site_id"].astype(str))
        return fit0(self, df)

    def dfit(img, targets, folds, cfg, fit_folds):
        seen["dop"] |= set(folds[folds.isin(list(fit_folds))].index.astype(str))
        return dfit0(img, targets, folds, cfg, fit_folds)

    def tfit(features, targets, folds, sites, *a, **k):
        seen["timeline"] |= set(map(str, sites))
        return tfit0(features, targets, folds, sites, *a, **k)

    mp.setattr(Detector, "fit", fit)
    mp.setattr(dopclf, "fit", dfit)
    mp.setattr(th, "fit_timeline", tfit)
    s = devsens.DevSettings(p4=_settings(root, detector_grid=None,
                                         variants={"single_month": ((), ("mean",))}),
                            specs=SPECS_SMALL)
    try:
        res = devsens.run(di, root / "out", s)
    finally:
        mp.undo()
    return res, seen, f0, root


@pytest.mark.slow
def test_no_fold0_site_in_any_fit_or_output(dev_run):
    _, seen, f0, root = dev_run
    assert seen["detector"] and seen["timeline"]
    for k, ids in seen.items():
        assert not ids & f0, k
    fold_file = pd.read_parquet(root / "out" / "devsens_blocks_25km.parquet")
    assert not set(fold_file["queue_id"]) & f0
    assert set(fold_file["fold"]) <= set(design.DEV_FOLDS)
    assert fold_file.groupby("cluster_id")["fold"].nunique().max() == 1
    meta = (root / "out" / "devsens_meta.json").read_text()
    assert '"n_fold0_sites_dropped": ' in meta


@pytest.mark.slow
def test_specs_run_or_report_missing_input(dev_run):
    res = dev_run[0]
    st = res["status"].set_index("spec")["status"]
    assert st["centre_80m"] == "input_missing"
    for name in ("blocks_25km", "holdout_6", "keep_bright", "grouping_1000m", "coloc_1000m"):
        assert st[name] == "run", name
    specs = set(res["h1"]["spec"])
    assert {devsens.REF_SPATIAL, devsens.REF_HOLDOUT, "blocks_25km", "holdout_6", "keep_bright",
            "grouping_1000m", "coloc_300m", "coloc_1000m"} <= specs
    d = res["h1_delta"]
    assert set(d["reference"]) >= {devsens.REF_SPATIAL, devsens.REF_HOLDOUT, "coloc_300m"}
    same = d[(d["spec"] == "blocks_25km")]
    assert (same["n_only_reference"] == 0).all() and (same["n_only_variant"] == 0).all()
    assert len(res["h2"]) and len(res["fold_summary"])
    # the grouping variant re-scores the reference models: identical detections, other size strata
    h1 = res["h1"]
    a = h1[(h1["spec"] == devsens.REF_SPATIAL) & (h1["metric"] == "f1")].set_index(["track", "technology"])
    b = h1[(h1["spec"] == "grouping_1000m") & (h1["metric"] == "f1")].set_index(["track", "technology"])
    assert np.allclose(a["estimate"], b.loc[a.index, "estimate"], equal_nan=True)


@pytest.mark.slow
def test_signal_is_recovered_out_of_fold(dev_run):
    h1 = dev_run[0]["h1"]
    r = h1[(h1["spec"] == devsens.REF_SPATIAL) & (h1["metric"] == "f1")]
    assert (r["estimate"] > 0.5).all()  # the fixture carries a strong signal


@pytest.mark.slow
def test_one_class_technology_is_recorded_not_estimable_and_the_run_continues(tmp_path):
    """Plan Section 13 (f) of 2026-12-03, applied to the development sensitivities: a technology whose
    development training rows hold one class is recorded with its reason and never filled in; the other
    technologies and the whole run continue. Here every model-row battery item becomes `none`, so every
    battery training fold holds class 0 only."""
    from bo.models.label_sources import MODEL_LABELLER

    root = tmp_path / "one_class"
    di = _dev_inputs(root, n_sites=80)
    p = di.base.labels_dir / "labels.csv"
    store = pd.read_csv(p, dtype=str, keep_default_na=False)
    model = store["labeller_id"] == MODEL_LABELLER
    bat_cols = [c for c in store.columns if c.startswith("bat_") and
                c.endswith(("_month", "_earliest", "_latest"))]
    is_battery = model & store["site_class"].isin(["battery", "battery+PV"])
    store.loc[is_battery, "site_class"] = "none"
    store.loc[is_battery, bat_cols] = ""
    store.to_csv(p, index=False)
    s = devsens.DevSettings(p4=_settings(root, detector_grid=None,
                                         variants={"single_month": ((), ("mean",))}),
                            specs=(), run_timeline=False)
    res = devsens.run(di, root / "out", s)
    ne = res["not_estimable"]
    assert len(ne) == 4  # the reference choice (2 tracks) plus the reference arm (2 tracks), battery only
    assert set(ne["technology"]) == {"battery"} and set(ne["track"]) == set(devsens.TRACKS)
    assert (ne["arm"] == "primary_choice").sum() == 2
    assert ne["reason"].str.contains("one.class", regex=True).all()
    assert (res["h1"]["technology"] == "battery").sum() == 0
    assert (res["h1"]["technology"] == "pv").any()  # the other technology still produced metrics
    assert (root / "out" / "devsens_not_estimable.csv").is_file()


def test_dev_only_drops_fold0_everywhere(tmp_path):
    inp = make_fixture(tmp_path, n_sites=40, n_unsure=0)
    di = devsens.DevInputs(inp, _coords(inp.splits), {"keep_bright": inp.features}, {}, {})
    out, audit = devsens.dev_only(di)
    f0 = audit["fold0"]
    assert f0 and audit["n_fold0_sites_dropped"] == len(f0)
    for df in (out.base.features, out.base.dop_images, out.base.sizes, out.alt_features["keep_bright"]):
        assert not set(df["site_id"]) & f0
    assert not set(out.coords["queue_id"]) & f0
    assert (out.base.splits["fold"] != design.TEST_FOLD).all()
    with pytest.raises(LeakageError):
        devsens.assert_no_fold0(inp.features, f0, "check")


def test_dev_block_folds_refuses_fold0_and_keeps_clusters(tmp_path):
    inp = make_fixture(tmp_path, n_sites=60, n_unsure=0)
    comp = inp.sizes.drop_duplicates("site_id").set_index("site_id")["technology"]
    with pytest.raises(LeakageError):
        devsens.dev_block_folds(inp.splits, _coords(inp.splits), comp, 25_000.0)
    dev = inp.splits[inp.splits["fold"] != design.TEST_FOLD].copy()
    dev["cluster_id"] = dev["block_id"]  # whole primary blocks as atomic clusters
    for scheme in (25_000.0, 100_000.0, "state"):
        alt = devsens.dev_block_folds(dev, _coords(dev), comp, scheme)
        assert set(alt["fold"]) <= set(design.DEV_FOLDS) and len(alt) == len(dev)
        assert alt.groupby("cluster_id")["fold"].nunique().max() == 1
        assert alt.groupby("block_id")["fold"].nunique().max() == 1


def test_dry_run_may_not_write_results(tmp_path):
    inp = make_fixture(tmp_path, n_sites=12, n_unsure=0)
    di = devsens.DevInputs(inp)
    with pytest.raises(phase4.OutputLocationError):
        devsens.run(di, paths.RESULTS / "models", devsens.DevSettings())
    with pytest.raises(phase4.OutputLocationError):
        devsens.run(di, tmp_path / "o", devsens.DevSettings(splits_dir=paths.RESULTS / "x"))


def test_every_development_only_register_entry_has_specs():
    dev_ids = {r[0] for r in sensitivities.REGISTER if r[3] == sensitivities.DEV_ONLY}
    assert dev_ids <= devsens.spec_register_ids()
    names = [s.name for s in devsens.SPECS]
    assert len(names) == len(set(names))
    for s in devsens.SPECS:
        if s.kind == "features" and s.producer == "bo.models.devsens":
            assert s.name in devsens.FEATURE_VARIANTS


def test_feature_variants_keep_defaults_and_change_their_columns():
    ds = synthetic_chip()
    base = site_features(ds)
    pd.testing.assert_frame_equal(base, site_features(ds, FeatureConfig()))
    tw = site_features(ds, devsens.FEATURE_VARIANTS["trail_6"])
    changed = [c for c in base.columns[2:] if not base[c].equals(tw[c])]
    assert set(changed) <= {"s2_ndvi_c_sd12", "s2_vnir_c_sd12", "s2_n_valid_12", "s1_vv_c_cv12", "s1_vh_c_cv12",
                            "s1_n_valid_12"} and changed
    ds2 = ds.copy()
    flag = np.zeros(ds.sizes["month"], bool)
    flag[10] = True
    ds2["s2_flag_bright"] = (("month",), flag)
    assert np.isnan(site_features(ds2).loc[10, "s2_ndvi_c"])
    kb = site_features(ds2, devsens.FEATURE_VARIANTS["keep_bright"])
    assert np.isfinite(kb.loc[10, "s2_ndvi_c"]) and kb.loc[10, "s2_qc_flag"] == 0
    assert devsens.trail_min_valid(6) == 4 and devsens.trail_min_valid(12) == 6 and devsens.trail_min_valid(24) == 9


def test_alt_registry_tables_map_queue_items_by_capacity_share():
    # two battery units 500 m apart (one site at 1,000 m, two at 300 m) and a PV unit 200 m from the first
    lat0, lon0 = 52.0, 13.0
    dlat = 500 / 111_000
    units = pd.DataFrame({
        "unit_id": ["U1", "U2", "U3"], "technology": ["battery", "battery", "ground_pv"],
        "location_id": ["", "", ""], "lat": [lat0, lat0 + dlat, lat0 - 200 / 111_000], "lon": [lon0] * 3,
        "coord_state": ["ok"] * 3, "gross_kw": [3000.0, 1000.0, 5000.0], "net_kw": [3000.0, 1000.0, 5000.0],
        "power_kw": [3000.0, 1000.0, 5000.0], "usable_kwh_alloc": [6000.0, 2000.0, np.nan],
        "reg_status": ["In Betrieb"] * 3, "bundesland": ["Brandenburg"] * 3,
        "reg_registration_date": pd.NaT, "reg_commissioning_date": pd.NaT, "reg_planned_commissioning_date": pd.NaT,
        "site_id": ["B1", "B2", "P1"]})
    strata = pd.DataFrame({"queue_id": ["Q1", "Q2"], "site_id": ["B1", "P1"], "technology": ["battery", "ground_pv"]})
    s300, c300 = devsens.alt_registry_tables(units, strata, 300.0, 300.0)
    s1k, c1k = devsens.alt_registry_tables(units, strata, 1000.0, 1000.0)
    assert c1k.set_index("site_id").loc["Q2", "reg_colocated"]
    assert s300.set_index("site_id").loc["Q1", "mw"] == pytest.approx(3.0)
    assert s1k.set_index("site_id").loc["Q1", "mw"] == pytest.approx(4.0)
    assert s1k.set_index("site_id").loc["Q1", "mwh"] == pytest.approx(8.0)
    assert c300.set_index("site_id").loc["Q1", "reg_colocated"]
    summ = devsens.registry_grouping_summary(units, strata, s300, distances=(300.0, 1000.0)).set_index(
        ["distance_m", "technology"])
    assert summ.loc[(300.0, "battery"), "n_sites"] == 2 and summ.loc[(1000.0, "battery"), "n_sites"] == 1
    assert summ.loc[(300.0, "battery"), "n_queue_items_size_changed_vs_primary"] == 0
    assert summ.loc[(1000.0, "battery"), "n_queue_items_size_changed_vs_primary"] == 1
    _ = tsp  # the fold builder reuses the primary balancing rule
