"""DV-PV1 module (bo.dl.pv_dev): AP lift, stop flags, readings with Task A p = 1, fold guard. Synthetic data only."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from bo import paths
from bo.dl import pv, pv_dev
from bo.models.guards import LeakageError


def test_ap_lift_definition():
    assert pv_dev.ap_lift(1.0, 0.6) == pytest.approx(1.0)
    assert pv_dev.ap_lift(0.6, 0.6) == pytest.approx(0.0)
    assert pv_dev.ap_lift(0.8, 0.6) == pytest.approx(0.5)
    assert np.isnan(pv_dev.ap_lift(0.9, 1.0))
    assert np.isnan(pv_dev.ap_lift(float("nan"), 0.5))


def test_cell_metrics_share_and_lift_match_binary_metrics():
    rng = np.random.default_rng(paths.SEED)
    y = np.r_[np.ones(30), np.zeros(70)].astype(int)
    s = np.clip(0.3 * y + rng.uniform(0, 0.7, 100), 0, 1)
    m = pv_dev.cell_metrics(y, s)
    b = pv.binary_metrics(y, s)
    assert m["positive_share"] == pytest.approx(0.3)
    assert m["average_precision"] == pytest.approx(b["average_precision"])
    assert m["ap_lift"] == pytest.approx((b["average_precision"] - 0.3) / 0.7)


def test_stop_flags():
    r05 = {"sc": 0.9, "gbt": 0.6, "gb_mask": 0.87, "gb_cues": 0.5}
    f = pv_dev.cell_stop_flags("sc", 0.995, r05, 1.0, 12, False)
    assert any("AP" in x for x in f) and any("1-5 MW" in x for x in f) and any("sc - gbt" in x for x in f)
    # fewer than 10 class positives: no 1-5 MW flag; AP below the bar: no AP flag
    assert pv_dev.cell_stop_flags("sc", 0.98, {"sc": 0.9, "gbt": 0.8}, 1.0, 9, False) == []
    # cue arms: no 1-5 MW flag, but the DLA10 margin applies
    f = pv_dev.cell_stop_flags("gb_mask", 0.5, r05, 1.0, 50, False)
    assert f == ["gb_mask within 0.05 of sc in recall at FPR 0.05"]
    assert pv_dev.cell_stop_flags("gb_cues", 0.5, r05, 0.2, 50, False) == []
    # the source probe is global
    assert pv_dev.cell_stop_flags("pt", 0.5, r05, 0.5, 50, True) == ["source probe on negatives AUC >= 0.9"]


def test_replicate_interval_matches_pv_paired_interval():
    rng = np.random.default_rng(1)
    n = 120
    y = (rng.uniform(size=n) < 0.4).astype(int)
    groups = np.array([f"b{i % 15}" for i in range(n)])
    runs = [np.clip(0.4 * y + rng.uniform(0, 0.8, n), 0, 1) for _ in range(3)]
    reps, dropped = pv_dev.replicate_metrics(y, {"a": runs}, groups, 200, paths.SEED, metrics=("recall_at_fpr05",))
    lo, hi = pv_dev.percentile_interval(reps["a"][:, 0], dropped, 200)
    ref = pv.paired_interval(lambda yy, ss: pv.recall_at_fpr(yy, ss)[0], y, runs, [], groups, 200, paths.SEED)
    assert (lo, hi) == pytest.approx((ref["lo"], ref["hi"]))
    assert dropped == ref["n_dropped"]


def _lead(p_r=0.004, p_c=0.03, gate="gate met"):
    rows = []
    for lead, p, med in (("L_R", p_r, 6.0), ("L_C", p_c, 3.0)):
        rows.append({"arm": "sc", "population": "primary_cohort", "lead": lead, "median": med, "p_median_le_0": p,
                     "median_hi_adj": med + 4, "p_le0_lo_adj": 0.05, "timing_gate": gate})
        rows.append({"arm": "pt", "population": "primary_cohort", "lead": lead, "median": -5.0, "p_median_le_0": 0.9,
                     "median_hi_adj": -1.0, "p_le0_lo_adj": 0.9, "timing_gate": gate})
    return pd.DataFrame(rows)


def test_readings_task_a_p_one_and_holm_over_four():
    out = pv_dev.primary_readings_dev(_lead(), {"flags": []}).set_index("reading")
    assert tuple(out.index) == pv.PRIMARY_READINGS
    for k in pv_dev.TASK_A_READINGS:
        assert out.loc[k, "p_raw"] == 1.0 and out.loc[k, "p_holm"] == 1.0
        assert out.loc[k, "result"] == "not read (stop rule fired)"
    # Holm over four: smallest 0.004 x 4, next max(0.016, 0.03 x 3)
    assert out.loc["lead_L_R", "p_holm"] == pytest.approx(0.016)
    assert out.loc["lead_L_C", "p_holm"] == pytest.approx(0.09)
    assert out.loc["lead_L_R", "result"] == "supported"
    assert out.loc["lead_L_C", "result"] == "inconclusive"
    assert (out.quantity_type == pv.QT).all()
    assert (out.loc[["lead_L_R", "lead_L_C"], "caveat"] == pv_dev.LEAD_CAVEAT).all()
    assert "AUC 0.944" in pv_dev.LEAD_CAVEAT and "upward" in pv_dev.LEAD_CAVEAT
    assert (out.loc[list(pv_dev.TASK_A_READINGS), "caveat"] == "").all()
    gate = pv_dev.primary_readings_dev(_lead(gate="gate failed"), {"flags": []}).set_index("reading")
    assert gate.loc["lead_L_R", "result"] == "not read (timing gate failed)"


def test_readings_requires_lead_file(tmp_path, monkeypatch):
    monkeypatch.setattr(pv, "check_freeze", lambda require_manifest=False: {})
    monkeypatch.setattr(pv_dev, "LEAD_FILE", tmp_path / "pv_taskB_lead.csv")
    with pytest.raises(FileNotFoundError, match="pv_taskB_lead.csv"):
        pv_dev.readings()
    monkeypatch.setattr(pv_dev, "readings", lambda: (_ for _ in ()).throw(FileNotFoundError("missing")))
    assert pv_dev.main(["readings"]) == 2


# ------------------------------------------------------------------------------------- fold-0 guard


def _folds_targets(fold0: bool = False):
    ids = [f"S{i}" for i in range(6)]
    folds = pd.DataFrame({"pv_id": ids, "source": "pv_ee", "block_id": [f"B{i}" for i in range(6)],
                          "fold": [1, 2, 3, 4, 1, 2], "registry_ref": "", "cap_class": "1-5 MW", "category": "A"})
    if fold0:
        folds.loc[0, "fold"] = 0
    tg = folds[["pv_id", "source", "fold", "block_id", "registry_ref", "cap_class", "category"]].copy()
    tg["target"] = [1.0, 0.0, 1.0, 0.0, 1.0, 0.0]
    tg["reg_osm_positive"] = False
    return folds, tg


def test_build_base_refuses_fold0():
    folds, tg = _folds_targets()
    base = pv_dev.build_base(folds, tg, folds.pv_id)
    assert set(base.fold) <= set(pv.DEV_FOLDS)
    f0, t0 = _folds_targets(fold0=True)
    with pytest.raises(LeakageError):
        pv_dev.build_base(f0, tg, f0.pv_id)
    with pytest.raises(LeakageError):
        pv_dev.build_base(folds, t0, folds.pv_id)


def test_scores_refuse_fold0_parts_and_wrong_fold():
    folds, tg = _folds_targets()
    base = pv_dev.build_base(folds, tg, folds.pv_id)
    parts = pd.DataFrame({"pv_id": base.pv_id, "fold": base.fold, "seed_r": 20, "p_pv": 0.5})
    assert len(pv_dev.scores_by_run(parts, base)) == 1
    bad = parts.copy()
    bad.loc[0, "fold"] = 0
    with pytest.raises(LeakageError):
        pv_dev.scores_by_run(bad, base)
    moved = parts.copy()
    moved.loc[0, "fold"] = 4
    with pytest.raises(LeakageError):
        pv_dev.scores_by_run(moved, base)


def test_module_never_names_fold0_entry_points():
    src = (paths.REPO_ROOT / "src" / "bo" / "dl" / "pv_dev.py").read_text()
    for forbidden in ("fold0_sample", "draw_fold0_sample", "read_registry_dates", "FOLD0"):
        assert forbidden not in src


# ---------------------------------------------------------------------------------- DV-PV1b baselines


def _arrays(n=40, t=24, seed=0):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(n, t, 8, 4, 4)).astype(np.float16)
    mask = np.ones((n, t, 2, 4, 4), np.uint8)
    return x, mask


def test_baseline_features_last12_median_and_masks():
    x, mask = _arrays(n=2)
    x[0, -12:, 6] = -14.0  # VV in the last 12 months
    x[0, :-12, 6] = 50.0  # earlier months must not enter
    x[0, -12:, 6, 0, 0] = 99.0
    mask[0, -12:, 1, 0, 0] = 0  # S1-invalid pixel is excluded
    mask[1, -12:, 0] = 0  # no valid S2 pixel: NaN for S2 channels, S1 unaffected
    f = pv_dev.baseline_feature_table(x, mask)
    assert f.loc[0, "VV_med_last12"] == pytest.approx(-14.0)
    assert np.isnan(f.loc[1, "B11_med_last12"]) and np.isfinite(f.loc[1, "VV_med_last12"])
    assert set(pv_dev.BASELINE_FEATURES["lr5"]) <= set(f.columns)


def test_baseline_allow_list_refuses_registry_fields():
    pv_dev.assert_baseline_inputs(["VV_med_last12", "B04_med_last12"])
    for bad in (["net_kw"], ["reg_commissioning_date_first"], ["VV_med_last12", "cap_class"]):
        with pytest.raises(pv.CircularityError):
            pv_dev.assert_baseline_inputs(bad)


def test_baseline_oof_fits_training_folds_only(monkeypatch):
    rng = np.random.default_rng(paths.SEED)
    n = 80
    folds = np.repeat([1, 2, 3, 4], n // 4)
    y = (rng.uniform(size=n) < 0.5).astype(int)
    y[::9] = -1  # unlabelled rows: scored, never fitted
    feats = pd.DataFrame({c: rng.normal(size=n) - 2.0 * (y == 1) for c in pv_dev.BASELINE_FEATURES["lr5"]})
    seen = []
    real = pv_dev.baseline_model

    class Spy:
        def __init__(self):
            self.m = real()

        def fit(self, X, yy):
            seen.append((X.index.to_numpy(), yy))
            self.m.fit(X, yy)
            return self

        def predict_proba(self, X):
            return self.m.predict_proba(X)

    monkeypatch.setattr(pv_dev, "baseline_model", Spy)
    out = pv_dev.baseline_oof(feats, y, folds)
    assert set(out) == set(pv_dev.BASELINE_ARMS)
    assert all(np.isfinite(v).all() for v in out.values())
    for k, (idx, yy) in zip([1, 2, 3, 4] * 2, seen, strict=True):
        assert (folds[idx] != k).all() and (yy >= 0).all()
    assert np.corrcoef(out["lr5"], -feats["VV_med_last12"])[0, 1] > 0.5
    with pytest.raises(LeakageError):
        pv_dev.baseline_oof(feats, y, np.where(folds == 1, 0, folds))


# ------------------------------------------------------------------------- DV-PV1b false detections


def test_false_detection_table():
    rows = []
    base = pd.DataFrame({
        "pv_id": [f"S{i}" for i in range(12)], "fold": [1, 2, 3, 4] * 3, "block_id": [f"B{i}" for i in range(12)],
        "source": ["queue"] * 6 + ["pv_ee"] * 6,
        "target": [0, 0, 0, 0, 1, np.nan, 0, 0, 0, 0, 1, np.nan],
        "neg_group": ["lookalike", "lookalike", "random_land", "battery_site", "", "",
                      "lookalike", "lookalike", "random_land", "random_land", "", ""],
        "category": ["osm_quarry", "osm_quarry", "random_negative", "battery", "", "",
                     "N_lookalike|quarry", "N_lookalike|quarry", "N_random", "N_random", "", ""],
        "label_rule": ["x"] * 5 + ["registry_planned"] + ["x"] * 5 + ["registry_planned"],
        "label_state": [None] * 5 + ["absent"] + [None] * 6})
    status = ["detected", "not_detected", "left_censored", "not_detected", "detected", "detected",
              "not_detected", "not_detected", "detected", "not_detected", "detected", "not_detected"]
    for tau in (0.3, 0.5):
        for arm in ("sc", "pt"):
            for i, st in enumerate(status):
                rows.append({"pv_id": f"S{i}", "arm": arm, "tau": tau, "fold": base.fold[i], "month_index": 2025 * 12,
                             "status": st if (arm, tau) == ("sc", 0.5) else "detected"})
    out = pv_dev.false_detection_table(pd.DataFrame(rows), base, n_boot=50).set_index(["population", "grouping",
                                                                                         "level"])
    allneg = out.loc[("task_a_negatives", "all", "all")]
    assert allneg["n"] == 8 and allneg["n_flagged"] == 3 and allneg["value"] == pytest.approx(3 / 8)
    assert out.loc[("task_a_negatives", "category", "osm_quarry"), "value"] == pytest.approx(0.5)
    assert out.loc[("task_a_negatives", "source", "pv_ee"), "value"] == pytest.approx(0.25)
    plan = out.loc[("registry_planned", "all", "all")]
    assert plan["n"] == 2 and plan["value"] == pytest.approx(0.5)
    assert out["quantity_type"].str.contains("post-hoc").all()
    pd_ = out.loc["registry_planned_with_decoded_pv"]
    assert pd_.loc[("decode_status", "detected"), "n_flagged"] == 1
    assert pd_.loc[("decoded_period", "2025_to_2026"), "n_flagged"] == 1
    assert pd_.loc[("image_label_ai_v3", "absent"), "n_flagged"] == 1
    assert "pv_id" not in out.reset_index().columns
    bad = pd.DataFrame(rows).assign(fold=0)
    with pytest.raises(LeakageError):
        pv_dev.false_detection_table(bad, base)


# --------------------------------------------------------------- review pv-results M4 and M2 additions


def test_label_selection_flag_rule():
    assert pv_dev.label_selection_flag(0.95, 0.70) == (pytest.approx(0.25), "label-selection dependent")
    assert pv_dev.label_selection_flag(0.95, 0.75)[1] == "not label-selection dependent"  # 0.20 is not > 0.20
    assert pv_dev.label_selection_flag(np.nan, 0.5)[1] == "not evaluable"


def _ls_base():
    rng = np.random.default_rng(paths.SEED)
    rows = []
    for i in range(120):
        kind = ["qpos", "conf", "neg", "pv1pos"][i % 4]
        rows.append({"pv_id": f"S{i}", "fold": 1 + i % 4, "block_id": f"B{i % 30}", "cap_class": "1-5 MW",
                     "source": "pv_ee" if kind == "pv1pos" else "queue",
                     "target": {"qpos": 1.0, "conf": np.nan, "neg": 0.0, "pv1pos": 1.0}[kind],
                     "neg_group": "lookalike" if kind == "neg" else "",
                     "label_rule": pv_dev.CONFLICT_RULE if kind == "conf" else "x",
                     "reg_osm_positive": kind in ("qpos", "conf"),
                     "target_label_conflict_flip": {"qpos": 1.0, "conf": 1.0, "neg": 0.0, "pv1pos": 1.0}[kind],
                     "target_pure": {"qpos": 1.0, "conf": 0.0, "neg": 0.0, "pv1pos": 1.0}[kind]})
    base = pd.DataFrame(rows)
    base["reg_osm_target"] = np.where(base.reg_osm_positive, 1.0, np.where(base.target.eq(0), 0.0, np.nan))
    # SC: positives high, confuser negatives low, conflicts lowest (below every negative)
    runs = {"sc": [], "gbt": []}
    for r in range(2):
        s = np.where(base.target.eq(1), 0.9, np.where(base.label_rule.eq(pv_dev.CONFLICT_RULE), -0.1, 0.1))
        s = s + rng.uniform(0, 0.05, len(base))
        runs["sc"].append(pd.Series(s, index=base.pv_id))
        runs["gbt"].append(pd.Series(rng.uniform(size=len(base)), index=base.pv_id))
    return base, runs


def test_label_selection_table():
    base, runs = _ls_base()
    out = pv_dev.label_selection(base, runs, False, n_boot=50)
    ls = out[out.kind == "label_selection"].set_index("level")
    assert ls.loc["queue_positives", "value"] == pytest.approx(1.0)
    assert ls.loc["registry_pv_conflicts", "value"] == pytest.approx(0.0)
    assert ls.loc["gap_queue_positives_minus_conflicts", "flag"] == "label-selection dependent"
    pops = set(out[out.kind == "population"].population)
    assert pops == set(pv_dev.LABELSEL_POPULATIONS)
    # registry decides: conflicts become positives, so SC recall at FPR 0.05 drops below 1
    sc = out[(out.kind == "population") & (out.arm == "sc")].set_index("population")
    assert sc.loc["sensitivity_pure_visibility", "recall_at_fpr05"] == pytest.approx(1.0)
    assert sc.loc["sensitivity_registry_decides", "recall_at_fpr05"] < 0.9
    assert out.status.eq(pv_dev.LATE_TAG).all() and out.quantity_type.str.contains("computed late").all()


def test_timing_tails_table():
    # struct brackets [10, 12]; decoded months give errors -70, -13, 0, +1, +30, miss
    tg = pd.DataFrame({"pv_id": [f"Q{i}" for i in range(6)], "event": "struct", "a": 10.0, "b": 12.0})
    months = [-60.0, -3.0, 11.0, 13.0, 42.0, np.nan]
    rows = []
    for arm in ("sc", "pt"):
        for tau in (0.3, 0.5):
            for i, m in enumerate(months):
                rows.append({"pv_id": f"Q{i}", "arm": arm, "tau": tau, "fold": 1, "block_id": f"B{i}",
                             "month_index": m if tau == 0.5 else 11.0})
    out = pv_dev.timing_tails_table(pd.DataFrame(rows), tg).set_index("arm")
    r = out.loc["sc"]
    assert r["n"] == 6 and r["n_miss"] == 1
    assert r["n_abs_gt12"] == 3 and r["n_early_gt12"] == 2 and r["n_late_gt12"] == 1
    assert r["n_abs_gt24"] == 2 and r["n_early_gt24"] == 1 and r["n_late_gt24"] == 1
    assert r["share_abs_gt12"] == pytest.approx(0.5)
    assert r["n_err_<= -12"] == 2 and r["n_err_-2 to 2"] == 2 and r["n_err_>= 3"] == 1
    # without |e| > 12: errors 0, 1, miss -> MdAE 1, within 2 = 2/3
    assert r["n_without_gt12"] == 3 and r["mdae_without_gt12"] == pytest.approx(1.0)
    assert r["share_within_2_without_gt12"] == pytest.approx(2 / 3)
    assert "pv_id" not in out.reset_index().columns
    assert set(out.event) == {"struct"}


def test_scan_precision_and_extra_table():
    assert pv_dev.scan_precision(0.01, 0.9, 0.01) == pytest.approx(0.009 / (0.009 + 0.0099))
    assert np.isnan(pv_dev.scan_precision(float("nan"), 0.9, 0.01))
    base, runs = _ls_base()
    rnd = base.index[base.neg_group.eq("lookalike")][:10]
    base.loc[rnd, "neg_group"] = "random_land"  # a random-land group for the FP projection
    out = pv_dev.extra_tables(base, runs, 0.005, n_boot=50)
    assert set(out.arm) == {"sc", "gbt"} and out.status.eq(pv_dev.LATE_TAG).all()
    sc = out[out.arm == "sc"].set_index(["item", "statistic", "population"])
    fpr = sc.loc[("random_land_at_primary_threshold", "fpr_random_land", "random_land"), "value"]
    fp = sc.loc[("random_land_at_primary_threshold", "fp_per_1000km2", "random_land")]
    assert fp["value"] == pytest.approx(fpr * 1000 / pv.CHIP_KM2)
    assert fp["quantity_type"].startswith("modelled")
    prec = sc.loc[("random_land_at_primary_threshold", "precision_at_scan_prevalence",
                   "primary_positives_and_random_land")]
    assert prec["quantity_type"].startswith("modelled") and 0 <= prec["value"] <= 1
    ex = sc.loc[("excluded_group_share", "share_above_primary_threshold", f"excluded:{pv_dev.CONFLICT_RULE}")]
    assert ex["value"] == pytest.approx(0.0) and "no truth" in ex["quantity_type"]
    cal = sc.loc[("calibration", "brier", "primary_confuser_negatives")]
    pa, py, _ = pv._pop(base, *pv.population_masks(base)["primary_confuser_negatives"])
    ref = np.mean([pv.binary_metrics(py, s.loc[pa.pv_id].to_numpy())["brier"] for s in runs["sc"]])
    assert cal["value"] == pytest.approx(ref)


def test_planned_breakdown_helpers():
    assert pv_dev.image_label_class("built") == "pv_present"
    assert pv_dev.image_label_class(float("nan")) == "no_label"
    assert pv_dev.image_label_class("absent") == "absent"
    assert pv_dev.detection_period("left_censored", 0) == "series_start_left_censored"
    assert pv_dev.detection_period("detected", 2024 * 12 + 11) == "before_2025"
    assert pv_dev.detection_period("detected", 2025 * 12) == "2025_to_2026"
