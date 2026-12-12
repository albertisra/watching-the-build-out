"""PV track (bo.dl.pv): visibility labels, fold assignment, guards, decoding and metrics. Synthetic data only."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest
import torch

from bo.dl import pv
from bo.dl.model import SiteTransformer
from bo.labelling.schema import month_index
from bo.models.guards import LeakageError
from bo.timeline.guard import CircularityError

MONTHS = np.arange(month_index("2017-01"), month_index("2026-10") + 1)


def _label(site_class="PV", colocated="none", clear="2019-03", struct="2019-05", complete="2019-08"):
    row = {"queue_id": "Q", "site_class": site_class, "colocated": colocated}
    for t in ("bat", "pv"):
        for e in ("clear", "struct", "complete"):
            row[f"{t}_{e}_month"] = ""
            for b in ("earliest", "latest"):
                row[f"{t}_{e}_{b}"] = ""
    if site_class in ("PV", "battery+PV") or colocated == "pv":
        row.update({"pv_clear_month": clear, "pv_struct_month": struct, "pv_complete_month": complete})
    if site_class in ("battery", "battery+PV") or colocated == "battery":
        row.update({"bat_clear_month": "2020-01", "bat_struct_month": "2020-03", "bat_complete_month": "2020-06"})
    return row


def _strata(rows):
    return pd.DataFrame(rows, columns=["queue_id", "technology", "reg_status", "reg_colocated"])


# ------------------------------------------------------------------------------------------ labels


def test_label_state_built_absent_unsure_not_built():
    assert pv.label_pv_state(_label(), MONTHS) == "built"
    assert pv.label_pv_state(_label(site_class="none"), MONTHS) == "absent"
    assert pv.label_pv_state(_label(site_class="battery"), MONTHS) == "absent"
    assert pv.label_pv_state(_label(site_class="battery", colocated="pv"), MONTHS) == "built"
    assert pv.label_pv_state(_label(site_class="unsure"), MONTHS) == "unsure"
    late = _label(struct="after_series", complete="after_series", clear="2026-05")
    assert pv.label_pv_state(late, MONTHS) == "not_built_at_end"


def test_queue_labels_from_visibility_with_registry_consistency():
    strata = _strata([
        ("Q1", "ground_pv", "In Betrieb", False),   # label PV built -> 1
        ("Q2", "ground_pv", "In Betrieb", False),   # label none -> conflict, excluded
        ("Q3", None, None, None),                   # negative stratum, label none -> 0
        ("Q4", None, None, None),                   # negative stratum, label PV -> conflict, excluded
        ("Q5", "battery", "In Betrieb", False),     # battery only, label battery -> 0
        ("Q6", "battery", "In Betrieb", True),      # battery co-located with PV, label battery+PV -> 1
        ("Q7", "ground_pv", "In Betrieb", False),   # no label -> excluded
        ("Q8", "ground_pv", "In Betrieb", False),   # unsure -> excluded
    ])
    rows = {"Q1": _label(), "Q2": _label("none"), "Q3": _label("none"), "Q4": _label(),
            "Q5": _label("battery"), "Q6": _label("battery+PV"), "Q8": _label("unsure")}
    lab = pd.DataFrame([{**v, "queue_id": k} for k, v in rows.items()])
    out = pv.queue_visibility_labels(strata, lab, MONTHS).set_index("pv_id")
    assert out.loc["Q1", "target"] == 1 and out.loc["Q3", "target"] == 0 and out.loc["Q5", "target"] == 0
    assert out.loc["Q6", "target"] == 1
    for q, rule in (("Q2", "conflict_registry_pv_label_none"), ("Q4", "conflict_label_pv_registry_none"),
                    ("Q7", "no_label"), ("Q8", "label_unsure")):
        assert np.isnan(out.loc[q, "target"]) and out.loc[q, "label_rule"] == rule
    pure = pv.queue_visibility_labels(strata, lab, MONTHS, pure=True).set_index("pv_id")
    assert pure.loc["Q2", "target"] == 0 and pure.loc["Q4", "target"] == 1


def test_registry_planned_sites_are_excluded_even_if_pv_is_visible():
    strata = _strata([("P1", "ground_pv", "In Planung", False), ("P2", "battery", "In Planung", True)])
    lab = pd.DataFrame([{**_label(), "queue_id": "P1"}, {**_label("battery+PV"), "queue_id": "P2"}])
    for pure in (False, True):
        out = pv.queue_visibility_labels(strata, lab, MONTHS, pure=pure)
        assert out["target"].isna().all() and set(out["label_rule"]) == {"registry_planned"}


def test_pool_labels_follow_pv1_rules():
    pool = pd.DataFrame({"pool_id": ["reg_a", "reg_b", "reg_c", "osm_x", "rnd_y", "reg_d"],
                         "stratum": ["registry_ground_pv", "registry_ground_pv", "registry_ground_pv",
                                     "osm_look_alike", "random_land", "registry_battery"],
                         "kind": ["ground_pv|In Betrieb|1-5", "ground_pv|In Betrieb|5-20", "ground_pv|In Planung|1-5",
                                  "osm_quarry", "random_land", "battery|In Betrieb|1-5"]})
    out = pv.pool_visibility_labels(pool, np.array([1, 0, 1, 0, 0, 0], bool), np.array([0, 0, 0, 1, 0, 1], bool))
    assert out.target.tolist()[:1] == [1.0] and out.target.iloc[3] == 0.0
    assert out.target.iloc[[1, 2, 4, 5]].isna().all()
    assert out.label_rule.iloc[2] == "registry_planned"


def test_pv1_labels():
    fl = pd.DataFrame({"site_id": ["way/1", "rndpv_00001", "way/2", "way/3"],
                       "label_class": ["A", "N_random", "N_lookalike", "B"]})
    out = pv.pv1_labels(fl)
    assert out.pv_id.tolist()[0] == "pv_way_1"
    assert out.target.tolist()[:3] == [1.0, 0.0, 0.0] and np.isnan(out.target.iloc[3])


# ------------------------------------------------------------------------------------------- folds


def _sites():
    # three blocks with folds from the table (B1 fold 1, B2 fold 2, B0 fold 0), four blocks without a fold
    rows = [("q1", "queue", "B1", 0.0, 0.0, 1.0), ("q2", "queue", "B2", 100e3, 0.0, 2.0),
            ("p1", "pool", "B1", 10e3, 0.0, np.nan),        # block with a fold
            ("p2", "pv_ee", "N1", 200e3, 0.0, np.nan), ("p3", "pv_ee", "N1", 201e3, 0.0, np.nan),
            ("p4", "pv_ee", "N2", 300e3, 0.0, np.nan),
            ("p5", "pv_ee", "N3", 400e3, 0.0, np.nan), ("p6", "pv_ee", "N4", 401e3, 0.0, np.nan),  # 1 km apart: linked
            ("p7", "pool", "N5", 101.5e3, 0.0, np.nan)]     # 1.5 km from q2 (fold 2) in a block without a fold
    return pd.DataFrame(rows, columns=["pv_id", "source", "block_id", "x", "y", "fold"])


BLOCK_FOLD = {"B1": 1, "B2": 2, "B0": 0}


def test_fold_assignment_is_deterministic_and_respects_blocks_and_links():
    a = pv.assign_folds(_sites(), BLOCK_FOLD, seed=7)
    b = pv.assign_folds(_sites().sample(frac=1, random_state=3), BLOCK_FOLD, seed=7)
    pd.testing.assert_series_equal(a.set_index("pv_id")["fold"].sort_index(), b.set_index("pv_id")["fold"].sort_index())
    f = a.set_index("pv_id")["fold"]
    assert f["q1"] == 1 and f["q2"] == 2 and f["p1"] == 1
    assert f["p2"] == f["p3"]  # same block
    assert f["p5"] == f["p6"]  # linked across blocks by a 1 km pair
    assert f["p7"] == 2  # linked to the queue site's block
    assert set(f) <= set(pv.DEV_FOLDS) and not a["dropped"].any()


def test_fold_assignment_refuses_fold0():
    s = _sites()
    s.loc[2, "block_id"] = "B0"
    with pytest.raises(LeakageError):
        pv.assign_folds(s, BLOCK_FOLD)
    s = _sites()
    s.loc[0, "fold"] = 0.0
    with pytest.raises(LeakageError):
        pv.assign_folds(s, BLOCK_FOLD)


def test_cross_fold_neighbour_is_dropped():
    s = _sites()
    # a PV1 site within 2 km of both q1 (fold 1) and q2 (fold 2) is impossible geometrically here; build a bridge
    s = pd.concat([s, pd.DataFrame([("p8", "pv_ee", "B2", 1.5e3, 0.0, np.nan)], columns=s.columns)], ignore_index=True)
    out = pv.assign_folds(s, BLOCK_FOLD)
    assert out.set_index("pv_id").loc["p8", "dropped"]
    kept = out[~out.dropped]
    pv.assert_no_cross_fold_neighbours(kept[["x", "y"]].to_numpy(), kept["fold"].to_numpy())
    with pytest.raises(LeakageError):
        pv.assert_no_cross_fold_neighbours(np.array([[0.0, 0.0], [500.0, 0.0]]), np.array([1, 2]))


# ------------------------------------------------------------------------------------------ guards


def test_fold0_guards():
    with pytest.raises(LeakageError):
        pv.assert_splits_dev([0, 1])
    with pytest.raises(LeakageError):
        pv.assert_dev_only(pd.DataFrame({"fold": [1, 0]}))
    with pytest.raises(LeakageError):
        pv.assert_dev_only(pd.DataFrame({"fold": [1, np.nan]}))
    pv.assert_dev_only(pd.DataFrame({"fold": [1, 4]}))
    y = np.array([1, 0, 1, 0])
    folds = np.array([1, 2, 2, 3])
    with pytest.raises(LeakageError):
        pv.tune_gb(pd.DataFrame({"a": [0.0, 1, 2, 3]}), y, folds, np.array([0, 1, 2]), outer=1, seed=0)


def test_no_registry_date_in_model_inputs():
    pv.assert_model_inputs(["x", "mask", "pv_id", "fold", "target"])
    for bad in ("reg_commissioning_date_first", "commissioning_month", "reg_status", "cap_class", "net_kw"):
        with pytest.raises(CircularityError):
            pv.assert_model_inputs(["x", bad])
    t = pd.DataFrame({"pv_id": ["a"], "source": ["queue"], "fold": [1], "block_id": ["E1N1"], "target": [1],
                      "reg_commissioning_date_first": ["2020-01-01"]})
    assert list(pv.site_frame(t).columns) == list(pv.SITE_FRAME_COLUMNS)


def test_registry_dates_only_through_the_lead_allow_list(tmp_path, monkeypatch):
    monkeypatch.setattr(pv, "DETECTIONS", tmp_path / "det.parquet")
    monkeypatch.setattr(pv, "DET_FREEZE", tmp_path / "det.json")
    assert set(pv.REGISTRY_DATE_ALLOW) == {"reg_registration_date_first", "reg_commissioning_date_first"}
    with pytest.raises(CircularityError):
        pv.read_registry_dates(["s1"], columns=("reg_commissioning_date_last",))
    with pytest.raises(CircularityError):  # detections not frozen yet
        pv.read_registry_dates(["s1"])
    pd.DataFrame({"pv_id": ["a"], "month_index": [1.0]}).to_parquet(pv.DETECTIONS)
    pv.DET_FREEZE.write_text(json.dumps({"sha256": "0" * 64}))
    with pytest.raises(CircularityError):  # hash differs
        pv.read_registry_dates(["s1"])


def test_seed_offsets_are_new():
    pv.assert_new_seeds(pv.SEEDS_R + pv.SEEDS_PT)
    with pytest.raises(ValueError):
        pv.assert_new_seeds([10])


def test_freeze_section_text_bounds():
    text = "x\n## 17. PV track\nbody\nEnd of the PV pre-registration. later notes\n"
    assert pv.section_text(text) == "## 17. PV track\nbody\nEnd of the PV pre-registration."


# ---------------------------------------------------------------------------------------- decoding


def test_monotone_decoding_first_pv_month():
    idx = np.arange(100, 110).astype(float)
    p = np.array([0.1, 0.2, 0.9, 0.05, 0.8, 0.9, 0.95, 0.9, 0.85, 0.9])
    st, mo = pv.decode_first_pv(p, idx)
    assert st == "detected" and mo == 104.0  # the isolated spike at 102 is not enough to switch for good
    p_nan = p.copy()
    p_nan[4] = np.nan  # a missing month is skipped, never filled
    st, mo = pv.decode_first_pv(p_nan, idx)
    assert st == "detected" and mo == 105.0
    assert pv.decode_first_pv(np.full(10, 0.1), idx)[0] == "not_detected"
    assert pv.decode_first_pv(np.full(10, 0.9), idx) == ("left_censored", 100.0)
    assert pv.decode_first_pv(np.full(10, np.nan), idx)[0] == "no_data"


def test_decoding_path_never_goes_back_and_tau_shifts():
    idx = np.arange(20).astype(float)
    rng = np.random.default_rng(0)
    p = rng.uniform(size=20)
    from bo.dl.d9 import monotone_decode

    path = monotone_decode(pv.two_state_logp(p), np.ones(20, bool))
    assert (np.diff(path) >= 0).all()
    p = np.r_[np.full(10, 0.4), np.full(10, 0.6)]
    assert pv.decode_first_pv(p, idx, tau=0.5) == ("detected", 10.0)
    assert pv.decode_first_pv(p, idx, tau=0.3)[0] == "left_censored"
    assert pv.decode_first_pv(p, idx, tau=0.7)[0] == "not_detected"


def test_prefix_probabilities_match_truncated_forward():
    torch.manual_seed(0)
    cfg = pv.model_config(np.array(["2017-01"] + ["x"] * 11))
    from dataclasses import replace

    cfg = replace(cfg, n_months=12, widths=(8, 8), d_model=16, n_heads=2, ff_dim=16)
    model = SiteTransformer(cfg).eval()
    arr = torch.randn(12, 10, 8, 8)
    valid = torch.ones(12, dtype=torch.bool)
    valid[[3, 7]] = False
    out = pv.prefix_pv_proba(model, arr, valid, start=2)
    assert np.isnan(out[:2]).all() and np.isnan(out[3]) and np.isnan(out[7])
    for e in (2, 5, 11):
        v = valid.clone()
        v[e + 1 :] = False
        with torch.no_grad():
            ref = torch.softmax(model(arr[None], v[None]), -1)[0, 1].item()
        assert out[e] == pytest.approx(ref, abs=1e-5)


def test_bracket_error():
    assert pv.bracket_error(105, 103, 106) == 0
    assert pv.bracket_error(100, 103, 106) == -3
    assert pv.bracket_error(110, 103, 106) == 4
    assert pv.bracket_error(np.nan, 103, 106) == np.inf


# ------------------------------------------------------------------------------------------ metrics


def test_recall_at_fixed_fpr():
    y = np.r_[np.zeros(100), np.ones(10)].astype(int)
    s = np.r_[np.linspace(0, 0.99, 100), np.linspace(0.5, 1.0, 10)]
    r, thr = pv.recall_at_fpr(y, s, 0.05)
    assert ((s[y == 0] > thr).mean()) <= 0.05
    assert r == pytest.approx((s[y == 1] > thr).mean())
    r_perfect, _ = pv.recall_at_fpr(np.r_[np.zeros(20), np.ones(5)].astype(int), np.r_[np.zeros(20), np.ones(5)])
    assert r_perfect == 1.0


def test_block_bootstrap_resamples_whole_blocks_and_pairs_arms():
    groups = np.repeat(["a", "b", "c"], [2, 3, 4])
    for idx in pv.boot_draws(groups, 20, 1):
        for g in ("a", "b", "c"):
            k = (groups[idx] == g).sum()
            assert k % (groups == g).sum() == 0
    y = np.array([0, 1] * 10)
    s = [np.linspace(0, 1, 20)]
    ci = pv.paired_interval(lambda yy, ss: pv.recall_at_fpr(yy, ss)[0], y, s, s, np.arange(20) // 2, 200, 0)
    assert ci["lo"] == 0 and ci["hi"] == 0


def test_channel_stats_chunked_equals_reference():
    from bo.dl.data import channel_stats

    rng = np.random.default_rng(0)
    x = rng.normal(size=(7, 4, 8, 5, 5)).astype(np.float16)
    m = (rng.uniform(size=(7, 4, 2, 5, 5)) > 0.3).astype(np.uint8)
    idx = np.array([0, 2, 3, 6])
    a = pv.channel_stats_chunked(x, m, idx, chunk=3)
    b = channel_stats(x[idx], m[idx])
    np.testing.assert_allclose(a[0], b[0], rtol=1e-5, atol=1e-5)
    np.testing.assert_allclose(a[1], b[1], rtol=1e-4, atol=1e-5)


def test_readings():
    assert pv.reading_works(0.85, 0.65, 0.95) == "works"
    assert pv.reading_works(0.7, 0.55, 0.79) == "does not reach the PV-track bar"
    assert pv.reading_works(0.82, 0.55, 0.95) == "inconclusive"
    assert pv.reading_contrast(0.02, 0.1, 0.005, 0.005) == "transformer better"
    assert pv.reading_contrast(0.005, 0.1, 0.005, 0.005) == "inconclusive"
    assert pv.reading_contrast(-0.1, -0.02, 0.005, 0.005) == "GB better"


def test_fit_transformer_fold_path_on_synthetic_tensors():
    """Code path only (random tensors, tiny model, CPU, 2 epochs): rows, shapes, fold checks, prefix output."""
    from dataclasses import replace

    from bo.dl.train import TrainConfig

    rng = np.random.default_rng(0)
    n, t = 24, 14
    x = rng.normal(size=(n, t, 8, 8, 8)).astype(np.float16)
    mask = np.ones((n, t, 2, 8, 8), np.uint8)
    mask[:, 5] = 0  # one missing month everywhere
    x[:, 5] = 0
    folds = np.repeat([1, 2, 3, 4], 6)
    y = np.tile([0, 1, -1], 8)  # -1 = outside Task A
    cfg = replace(pv.model_config(np.array(["2017-01"] * t)), n_months=t, widths=(8, 8), d_model=16, n_heads=2,
                  ff_dim=16)
    tcfg = TrainConfig(batch_size=4, max_epochs=2, min_epochs=1, patience=1)
    tr, sc = pv.splits_rows(y, folds, 2)
    assert (folds[tr] != 2).all() and (y[tr] >= 0).all() and (folds[sc] == 2).all()
    p, monthly, info = pv.fit_transformer(x, mask, y, folds, 2, tr, sc, cfg, tcfg, torch.device("cpu"))
    assert p.shape == (len(sc),) and ((p >= 0) & (p <= 1)).all()
    assert monthly.shape == (len(sc), t)
    assert np.isnan(monthly[:, : pv.MONTHS_INDEX_T0]).all() and np.isfinite(monthly[:, pv.MONTHS_INDEX_T0 :]).all()
    assert info["inner_fold"] in (1, 3, 4)
    with pytest.raises(LeakageError):
        pv.fit_transformer(x, mask, y, folds, 2, np.r_[tr, sc[:1]], sc, cfg, tcfg, torch.device("cpu"))


# ------------------------------------------------------------------- revision after the pre-freeze review


def test_registry_decides_sensitivity_and_label_state():
    strata = _strata([("Q1", "ground_pv", "In Betrieb", False), ("Q2", "ground_pv", "In Betrieb", False),
                      ("Q3", None, None, None), ("Q4", None, None, None), ("P1", "ground_pv", "In Planung", False)])
    lab = pd.DataFrame([{**v, "queue_id": k} for k, v in
                        {"Q1": _label(), "Q2": _label("none"), "Q3": _label("none"), "Q4": _label(),
                         "P1": _label()}.items()])
    out = pv.queue_visibility_labels(strata, lab, MONTHS, registry_decides=True).set_index("pv_id")
    assert out.loc["Q2", "target"] == 1 and out.loc["Q4", "target"] == 0  # conflicts take the registry's answer
    assert out.loc["Q1", "target"] == 1 and out.loc["Q3", "target"] == 0
    assert np.isnan(out.loc["P1", "target"]) and out.loc["P1", "label_state"] == "built"
    with pytest.raises(ValueError):
        pv.queue_visibility_labels(strata, lab, MONTHS, pure=True, registry_decides=True)


def test_lead_population_includes_visible_but_unregistered_sites():
    t = pd.DataFrame({"target": [1.0, np.nan, np.nan, np.nan, 0.0],
                      "label_rule": ["label_pv_built", "registry_planned", "conflict_label_pv_registry_none",
                                     "registry_planned", "label_no_pv"],
                      "label_state": ["built", "built", "built", "absent", "absent"]})
    assert pv.lead_population(t).tolist() == [True, True, True, False, False]


def test_negative_groups():
    assert pv.neg_group("queue", "random_negative") == pv.NEG_RANDOM
    assert pv.neg_group("pool", "random_land") == pv.NEG_RANDOM
    assert pv.neg_group("pv_ee", "N_random") == pv.NEG_RANDOM
    assert pv.neg_group("queue", "hard_negative|quarry") == pv.NEG_LOOKALIKE
    assert pv.neg_group("pool", "osm_greenhouse") == pv.NEG_LOOKALIKE
    assert pv.neg_group("pv_ee", "N_lookalike|car_park") == pv.NEG_LOOKALIKE
    assert pv.neg_group("queue", "positive_battery") == pv.NEG_BATTERY
    assert pv.neg_group("queue", "pilot") == pv.NEG_PILOT
    assert pv.NEG_RANDOM not in pv.CONFUSER_GROUPS


def _freeze_env(tmp_path, monkeypatch):
    plan = tmp_path / "plan.md"
    plan.write_text("intro\n## 17. PV track\nrules\nEnd of the PV pre-registration.\n")
    files = {}
    for name in ("folds", "targets", "taskb_targets", "pv_py", "pv_labels_py", "registry_sites"):
        files[name] = tmp_path / f"{name}.bin"
        files[name].write_bytes(name.encode())
    monkeypatch.setattr(pv, "PLAN", plan)
    monkeypatch.setattr(pv, "PARTS", tmp_path / "parts")
    monkeypatch.setattr(pv, "FREEZE", tmp_path / "parts" / "freeze.json")
    monkeypatch.setattr(pv, "MANIFEST", tmp_path / "parts" / "manifest.json")
    monkeypatch.setattr(pv, "MANIFEST_FREEZE", tmp_path / "parts" / "manifest_freeze.json")
    monkeypatch.setattr(pv, "FOLDS_FILE", files["folds"])
    monkeypatch.setattr(pv, "frozen_files", lambda: files)
    return plan, files


@pytest.mark.parametrize("changed", ["folds", "targets", "taskb_targets", "pv_py", "pv_labels_py", "registry_sites"])
def test_freeze_refuses_after_any_frozen_file_changed(tmp_path, monkeypatch, changed):
    _, files = _freeze_env(tmp_path, monkeypatch)
    rec = pv.freeze(write_tables=False)
    assert set(rec["files"]) == set(files)
    pv.check_freeze()
    files[changed].write_bytes(b"changed")
    with pytest.raises(RuntimeError, match=changed):
        pv.check_freeze()


def test_freeze_refuses_after_section_or_missing_file(tmp_path, monkeypatch):
    plan, files = _freeze_env(tmp_path, monkeypatch)
    pv.freeze(write_tables=False)
    plan.write_text(plan.read_text().replace("rules", "rules changed"))
    with pytest.raises(RuntimeError, match="Section 17"):
        pv.check_freeze()
    plan.write_text("intro\n## 17. PV track\nrules\nEnd of the PV pre-registration.\n")
    files["targets"].unlink()
    with pytest.raises(RuntimeError, match="missing"):
        pv.check_freeze()


def _comp(a_per_fold=80, look_pv1=80, rand_pv1=80, look_other=100):
    rows = [{"source": "pv_ee", "label_rule": "pv1_class_A", "neg_group": "", "cap_class": "1-5 MW", "fold": k,
             "n_listed": 100, "n_with_data": a_per_fold} for k in (1, 2, 3, 4)]
    rows += [{"source": "pv_ee", "label_rule": "pv1_negative_lookalike", "neg_group": "lookalike", "cap_class": "none",
              "fold": 1, "n_listed": 100, "n_with_data": look_pv1},
             {"source": "pv_ee", "label_rule": "pv1_negative_random", "neg_group": "random_land", "cap_class": "none",
              "fold": 1, "n_listed": 100, "n_with_data": rand_pv1},
             {"source": "queue", "label_rule": "label_no_pv", "neg_group": "lookalike", "cap_class": "none",
              "fold": 2, "n_listed": look_other, "n_with_data": look_other}]
    return rows


def test_manifest_floor():
    assert pv.manifest_floor(_comp()) == []
    assert any("fold" in u for u in pv.manifest_floor(_comp(a_per_fold=59)))  # 236 < 300 and per fold < 60
    assert any("pv1_negative_lookalike" in u for u in pv.manifest_floor(_comp(look_pv1=74)))
    assert any("pv1_negative_random" in u for u in pv.manifest_floor(_comp(rand_pv1=10)))
    assert any("look-alike" in u for u in pv.manifest_floor(_comp(look_pv1=75, look_other=10)))
    c = _comp()
    c[0]["n_with_data"] = 20  # fold 1 below its floor although the total of 260 + ... is checked separately
    assert any("fold 1" in u for u in pv.manifest_floor(c))


def test_training_refuses_without_manifest_or_below_floor(tmp_path, monkeypatch):
    _freeze_env(tmp_path, monkeypatch)
    pv.freeze(write_tables=False)
    with pytest.raises(RuntimeError, match="manifest"):
        pv.check_freeze(require_manifest=True)
    pv.MANIFEST.write_text(json.dumps({"pv_ids": [], "completeness": _comp(a_per_fold=10)}))
    pv.MANIFEST_FREEZE.write_text(json.dumps({"manifest_sha256": pv.file_sha(pv.MANIFEST),
                                              "freeze_sha256": pv.file_sha(pv.FREEZE)}))
    with pytest.raises(RuntimeError, match="floor"):
        pv.check_freeze(require_manifest=True)
    pv.MANIFEST.write_text(json.dumps({"pv_ids": [], "completeness": _comp()}))
    with pytest.raises(RuntimeError, match="manifest changed"):
        pv.check_freeze(require_manifest=True)
    pv.MANIFEST_FREEZE.write_text(json.dumps({"manifest_sha256": pv.file_sha(pv.MANIFEST),
                                              "freeze_sha256": pv.file_sha(pv.FREEZE)}))
    pv.check_freeze(require_manifest=True)


def test_fold0_sample_only_from_fold0_blocks_and_far_from_development():
    from bo.dl.pool_ee import block_ids

    rng = np.random.default_rng(0)
    n = 400
    x = rng.uniform(4.0e6, 4.2e6, n)
    y = rng.uniform(3.0e6, 3.1e6, n)
    b = block_ids(x, y)
    blocks = sorted(set(b))
    block_fold = {blk: (0 if i % 2 == 0 else 1 + i % 4) for i, blk in enumerate(blocks)}
    cand = pd.DataFrame({"id": [f"c{i:04d}" for i in range(n)], "x": x, "y": y,
                         "label_class": np.where(np.arange(n) % 3 == 0, "A",
                                                 np.where(np.arange(n) % 3 == 1, "N_lookalike", "N_random")),
                         "cap_class": np.where(np.arange(n) % 3 == 0, "1-5 MW", None),
                         "in_fold0_block": True})
    cand.loc[5, "in_fold0_block"] = False  # stale flag: must be dropped even in a fold-0 block
    dev_xy = np.array([[4.1e6, 3.05e6]])
    sizes = {("A", "1-5 MW"): 10, ("N_lookalike", None): 10, ("N_random", None): 5}
    out = pv.draw_fold0_sample(cand, block_fold, dev_xy, seed=1, sizes=sizes)
    assert (out.block_id.map(block_fold) == 0).all()
    assert "c0005" not in set(out.id)
    d = np.hypot(out.x - dev_xy[0, 0], out.y - dev_xy[0, 1])
    assert (d >= pv.FOLD0_MIN_DIST_M).all()
    assert out.groupby("label_class").size().to_dict() == {"A": 10, "N_lookalike": 10, "N_random": 5}
    again = pv.draw_fold0_sample(cand.sample(frac=1, random_state=3), block_fold, dev_xy, seed=1, sizes=sizes)
    assert sorted(again.id) == sorted(out.id)  # deterministic, independent of row order
    with pytest.raises(RuntimeError):
        pv.fold0_sample(author_go=False)


def _lead_frame(n, seed, registry_sampled, t_x=200.0, mu=6.0, sd=4.0, d_min=100):
    rng = np.random.default_rng(seed)
    d = rng.integers(d_min, int(t_x) - 1, n).astype(float)
    start = d + rng.uniform(0, 1, n)
    r = start + rng.normal(mu, sd, n)
    df = pd.DataFrame({"status": "detected", "d": d, "r": r, "c": r, "pre_registry": False,
                       "registry_sampled": registry_sampled, "selected_operational": registry_sampled,
                       "block_id": [f"b{i % 40}" for i in range(n)]})
    late = df.r >= t_x  # not registered by the snapshot
    if registry_sampled:
        return df[~late].reset_index(drop=True)  # drawn from the registry: right-truncated sample
    df.loc[late, ["r", "c"]] = np.nan  # drawn by detection: right-censored at the snapshot
    return df


def test_lead_right_censoring_recovers_the_median_on_synthetic_data():
    t_x = 200.0
    df = _lead_frame(800, 0, registry_sampled=False, t_x=t_x, d_min=185)  # recent detections: heavy censoring
    iv, dropped = pv.lead_intervals(df, "L_R", t_x, t_end=199.0)
    assert dropped == {}
    cens = iv.kind.eq("right_censored")
    assert cens.sum() == df.r.isna().sum() and cens.sum() > 100
    assert np.isinf(iv.hi[cens]).all() and (iv.lo[cens] == t_x - iv.d[cens]).all()
    med = pv.lead_outcomes(pv.fit_lead(iv))["median"]  # true median 6 (N(6, 4) from the start inside month d)
    naive = float(np.median((df.r - df.d - 0.5).dropna()))  # unregistered sites dropped
    assert abs(med - 6.0) <= 1.0
    assert naive < 6.0 - 1.0  # dropping the unregistered sites shortens the lead


def test_lead_right_truncation_for_registry_sampled_sites():
    t_x = 200.0
    df = _lead_frame(1500, 1, registry_sampled=True, t_x=t_x)
    iv, _ = pv.lead_intervals(df, "L_R", t_x, t_end=199.0)
    assert np.allclose(iv.trunc_hi, t_x - iv.d) and (iv.hi <= iv.trunc_hi + 1e-9).all()
    med = pv.lead_outcomes(pv.fit_lead(iv))["median"]
    untrunc = pv.lead_outcomes(pv.fit_lead(iv.assign(trunc_hi=np.inf)))["median"]
    assert abs(med - 6.0) <= 1.0
    assert untrunc <= med


def test_lead_special_rows():
    t_x, t_end = 200.0, 199.0
    df = pd.DataFrame({"status": ["detected", "left_censored", "not_detected", "not_detected", "detected"],
                       "d": [150.0, 110.0, np.nan, np.nan, 150.0], "r": [160.2, 150.5, 190.0, np.nan, 120.0],
                       "c": [160.2, 150.5, 190.0, np.nan, 120.0], "pre_registry": [False, False, False, False, True],
                       "registry_sampled": False, "selected_operational": False, "block_id": "b"})
    iv, dropped = pv.lead_intervals(df, "L_R", t_x, t_end)
    assert len(iv) == 1 and dropped == {"left_censored_detection": 1, "not_detected": 2, "pre_registry": 1}
    iv, dropped = pv.lead_intervals(df, "L_R", t_x, t_end, include_left_censored=True, include_misses=True)
    lc = iv[iv.kind == "left_censored_detection"].iloc[0]
    assert lc.lo == pytest.approx(150.5 - 110 - 1) and np.isinf(lc.hi)
    ms = iv[iv.kind == "miss"].iloc[0]
    assert np.isneginf(ms.lo) and ms.hi == pytest.approx(190.0 - t_end - 1)
    assert dropped["not_detected_without_date"] == 1
    iv_c, dropped_c = pv.lead_intervals(df, "L_C", t_x, t_end)
    assert "pre_registry" not in dropped_c and len(iv_c) == 2  # L_C keeps pre-registry sites (A18)


def test_holm_and_p_values():
    adj = pv.holm({"a": 0.01, "b": 0.04, "c": 0.03, "d": 0.5})
    assert adj["a"] == pytest.approx(0.04) and adj["c"] == pytest.approx(0.09) and adj["b"] == pytest.approx(0.09)
    assert adj["d"] == pytest.approx(0.5)
    assert pv.holm({"a": float("nan"), "b": 0.001})["a"] == 1.0
    v = np.r_[np.full(990, 0.9), np.full(10, 0.5)]
    assert pv.p_above(v, 0.6) == pytest.approx(2 * 11 / 1001)
    assert pv.p_two_sided(np.r_[np.ones(500), -np.ones(500)]) == 1.0


def test_confirmatory_readings_and_timing_gate():
    assert pv.reading_works_confirmatory(0.85, 0.01, 0.95) == "works"
    assert pv.reading_works_confirmatory(0.85, 0.2, 0.95) == "inconclusive"
    assert pv.reading_works_confirmatory(0.6, 0.2, 0.75) == "does not reach the PV-track bar"
    assert pv.reading_contrast_confirmatory(0.1, 0.01) == "transformer better"
    assert pv.reading_contrast_confirmatory(-0.1, 0.01) == "GB better"
    assert pv.reading_lead(3.0, 0.01, 6.0, 0.1, True) == "supported"
    assert pv.reading_lead(0.5, 0.01, 6.0, 0.1, True) == "inconclusive"  # median below 1 month
    assert pv.reading_lead(-2.0, 0.9, -0.5, 0.1, True) == "evidence against"
    assert pv.reading_lead(2.0, 0.2, 3.0, 0.55, True) == "evidence against"
    assert pv.reading_lead(3.0, 0.01, 6.0, 0.1, False).startswith("not read")
    ev = pd.DataFrame({"arm": ["sc"], "tau": [pv.TAU], "event": ["struct"], "period": ["all"],
                       "reading_h2": ["inconclusive"], "signed_median_non_miss": [1.0]})
    assert pv.timing_gate(ev)[0]
    assert not pv.timing_gate(ev.assign(signed_median_non_miss=-3.0))[0]
    assert not pv.timing_gate(ev.assign(reading_h2="evidence against"))[0]


def test_event_period_split():
    h = month_index(pv.H_START)
    assert pv.event_period(h - 5, h - 1) == "before_H"
    assert pv.event_period(h, h + 2) == "inside_H"
    assert pv.event_period(h - 1, h + 1) == "straddles_H"


def test_source_reading_and_cue_inputs():
    assert pv.source_reading(0.95) == "stop: sources separable"
    assert pv.source_reading(0.75) == "flag: within-source readings bind"
    assert pv.source_reading(0.6) == "no flag"
    pv.assert_model_inputs(list(pv.CUE_COLUMNS) + list(pv.MASK_FEATURES))
    rng = np.random.default_rng(0)
    n = 80
    feats = pd.DataFrame({"a": rng.normal(size=n), "b": rng.normal(size=n)})
    is_ee = np.r_[np.zeros(40, bool), np.ones(40, bool)]
    feats.loc[is_ee, "a"] += 3.0  # a separable cue
    folds = np.tile([1, 2, 3, 4], 20)
    p = pv.source_probe_scores(feats, is_ee, folds, np.arange(n), seed=0)
    from sklearn.metrics import roc_auc_score

    assert np.isfinite(p).all() and roc_auc_score(is_ee, p) > 0.9


def test_completeness_counts():
    t = pd.DataFrame({"pv_id": list("abcd"), "source": ["pv_ee"] * 4, "label_rule": ["pv1_class_A"] * 4,
                      "neg_group": ["", "", "", ""], "cap_class": ["1-5 MW", "1-5 MW", None, None],
                      "fold": [1, 1, 2, 2]})
    c = pd.DataFrame(pv.completeness(t, np.array([True, False, True, True])))
    assert c.n_listed.sum() == 4 and c.n_with_data.sum() == 3


def test_frozen_files_cover_plan_inputs_and_code():
    f = pv.frozen_files()
    assert {"folds", "targets", "taskb_targets", "pv_py", "pv_labels_py", "registry_sites", "osm_solar_farms",
            "pv1_fetch_list", "pool_sites", "fold0_candidates", "blocks_v1"} <= set(f)
    assert f["pv_py"].name == "pv.py" and f["pv_labels_py"].name == "pv_labels.py"
