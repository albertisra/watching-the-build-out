"""Phase 4 dry run on a synthetic label fixture (pytest temporary directories only; nothing goes to results/).

The fixture writes labels through the labelling store API (`append_label`, `append_dop_review`) into a temporary
directory, with Sentinel features, a fold table, strata, sizes and DOP image features that carry a known signal.
Every number here is a property of the fake data.
"""

from __future__ import annotations

import inspect
import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from threadpoolctl import threadpool_limits

from bo import paths
from bo.features.allowlist import FEATURE_COLUMNS
from bo.labelling.labels import append_dop_review, append_label
from bo.models import design, dopclf, freeze, label_quality, phase4, sensitivities
from bo.models import timeline_hook as th
from bo.models.detector import Detector, DetectorConfig
from bo.models.floor import floor_check
from bo.models.guards import DOP_IMAGE_FEATURES, CircularityError, LeakageError
from bo.models.threshold import select_threshold
from bo.timeline import bocpd
from bo.timeline import variants as tlv

STATES = ["Bayern", "Brandenburg", "Niedersachsen", "Sachsen", "Hessen", "Nordrhein-Westfalen",
          "Baden-Württemberg", "Thüringen"]
CONFUSERS = ["greenhouse", "industrial_yard", "car_park", "quarry", "warehouse_roof"]
FEATS = ("s1_vv_c", "s1_vh_c", "s2_r1108_c", "s2_ndvi_c", "s2_vnir_c", "s2_qc_flag", "s2_valid_c", "s1_valid_c")


def _m(ts: pd.Timestamp) -> str:
    return f"{ts:%Y-%m}"


AUTHOR = "synthetic"  # the author labeller of the fixture; folds 1 to 4 carry model labels (MODEL_LABELLER)


def make_fixture(root, n_sites: int = 306, n_unsure: int = 6, seed: int = paths.SEED,
                 model_on_fold0: str | None = None):
    """Labels follow plan Section 13, 2026-11-20: fold-0 items by the author, development items by the model
    labeller (`label_source=model`; every fifth with item confidence 2, for the high-confidence sensitivity).
    `model_on_fold0`: also write model labels on fold 0, ``"same"`` answers or ``"inverted"`` (wrong class, no
    events), for the agreement and for the proof that they never enter a fit, threshold or freeze."""
    from bo.models.label_sources import MODEL_LABELLER

    rng = np.random.default_rng(seed)
    months = pd.date_range("2023-01-01", design.D_END, freq="MS")
    n_blocks = 102
    sites = [f"S{i:04d}" for i in range(n_sites)]
    block = np.arange(n_sites) % n_blocks
    fold_of_block = rng.permutation(np.arange(n_blocks) % design.N_FOLDS)
    cls = rng.choice(["battery", "PV", "none"], size=n_sites, p=[0.32, 0.32, 0.36])
    mw = 10 ** rng.uniform(0, 2.3, size=n_sites)
    start = rng.integers(months.get_loc(pd.Timestamp("2023-04-01")), months.get_loc(pd.Timestamp("2026-04-01")),
                         size=n_sites)
    lab_dir = root / "labels"
    feats, meta, sizes, img = [], [], [], []
    for i, sid in enumerate(sites):
        x = pd.DataFrame(rng.normal(0, 1, size=(len(months), len(FEATURE_COLUMNS))), columns=list(FEATURE_COLUMNS))
        x["s2_qc_flag"], x["s2_valid_c"], x["s1_valid_c"] = 0.0, 1.0, 1.0
        winter = months.month.isin([12, 1, 2]) & (rng.random(len(months)) < 0.5)
        x.loc[winter, [c for c in FEATURE_COLUMNS if c.startswith("s2_") and c not in ("s2_qc_flag",)]] = np.nan
        x.loc[winter, "s2_qc_flag"] = 1.0
        gain = 3.0 * np.clip(np.log10(mw[i]) / 1.5, 0.05, 1.0)
        c, s_, e = start[i], start[i] + 2, start[i] + 6
        stratum, osm = "random_negative", None
        if cls[i] == "none":
            stratum = "hard_negative" if rng.random() < 0.5 else "random_negative"
            osm = rng.choice(CONFUSERS) if stratum == "hard_negative" else None
            if osm == "warehouse_roof":
                x["s1_vv_c"] += 1.0  # bright but static
        else:
            stratum = "positive_battery" if cls[i] == "battery" else "positive_pv"
            x.loc[c:, "s2_ndvi_c"] -= 1.5 * gain / 3.0
            col = "s1_vv_c" if cls[i] == "battery" else "s2_r1108_c"
            x.loc[s_:, col] += gain
        x.insert(0, "month", months)
        x.insert(0, "site_id", sid)
        feats.append(x)
        state = STATES[block[i] % len(STATES)]
        meta.append({"site_id": sid, "stratum": stratum, "osm_category": osm, "bundesland": state})
        if cls[i] != "none":
            tech = "battery" if cls[i] == "battery" else "pv"
            sizes.append({"site_id": sid, "technology": tech, "mw": mw[i], "mwh": 2 * mw[i] if tech == "battery"
                          else np.nan})
        # labels (pass 1), exposure and coarse flags at fixed rates
        dev_item = fold_of_block[block[i]] != design.TEST_FOLD
        kw = {"labeller_id": MODEL_LABELLER if dev_item else AUTHOR, "directory": lab_dir, "stratum": stratum,
              "confidence": 2 if (dev_item and i % 5 == 0) else 3,
              "registry_date_exposed": bool(rng.random() < 0.1), "coord_coarse": bool(rng.random() < 0.05),
              "label_source": "model" if dev_item else "author"}
        events = {}
        if cls[i] != "none":
            code = "bat" if cls[i] == "battery" else "pv"
            comp = _m(months[e]) if e < len(months) else "after_series"
            events = {f"{code}_clear_month": _m(months[c]), f"{code}_struct_month": _m(months[s_]),
                      f"{code}_complete_month": comp}
            if rng.random() < 0.3:  # an uncertain bracket on the structures event
                events[f"{code}_struct_earliest"] = _m(months[max(s_ - 1, c)])
                events[f"{code}_struct_latest"] = _m(months[min(s_ + 1, len(months) - 1)])
        lid = append_label(queue_id=sid, site_class=cls[i], events=events, **kw)
        # DOP: one flight per site; class fractions follow the state at the flight, scaled with size
        fl = int(rng.integers(3, len(months) - 4))
        present = cls[i] != "none" and fl >= s_
        frac = 0.3 * np.clip(np.log10(mw[i]) / 2.0, 0.05, 1.0) if present else 0.0
        row = {k: float(np.clip(rng.normal(0.05, 0.03), 0, 1)) for k in DOP_IMAGE_FEATURES}
        row["dopx_panel_f40"] = float(np.clip(row["dopx_panel_f40"] + (frac if cls[i] == "PV" else 0), 0, 1))
        row["dopx_container_f40"] = float(np.clip(row["dopx_container_f40"] + (frac if cls[i] == "battery" else 0),
                                                  0, 1))
        row["dopx_area_m2"] = float(mw[i] * (120 if cls[i] == "battery" else 8800)) if present else 0.0
        src = "flight_date" if rng.random() < 0.5 else "production_date (upper bound)"
        if rng.random() < 0.7:  # a DOP chip and pass 2 for most items, same answers
            img.append({"site_id": sid, "flight_month": months[fl], "flight_month_source": src, **row})
            append_dop_review(pass1_label_id=lid, queue_id=sid, site_class=cls[i], events=events,
                              dop_identity="confirms", dop_footprint="matches", **kw)
        if model_on_fold0 and not dev_item:
            mkw = {**kw, "labeller_id": MODEL_LABELLER, "label_source": "model"}
            wrong = {"battery": "PV", "PV": "none", "none": "battery"}[cls[i]]
            mcls, mev = (cls[i], events) if model_on_fold0 == "same" else (wrong, {})
            if mcls != "none" and not mev:
                code = "bat" if mcls == "battery" else "pv"
                mev = {f"{code}_clear_month": _m(months[0]), f"{code}_struct_month": _m(months[1]),
                       f"{code}_complete_month": _m(months[2])}
            mlid = append_label(queue_id=sid, site_class=mcls, events=mev, **mkw)
            if img and img[-1]["site_id"] == sid:
                append_dop_review(pass1_label_id=mlid, queue_id=sid, site_class=mcls, events=mev,
                                  dop_identity="confirms", dop_footprint="matches", **mkw)
    for j in range(n_unsure):
        append_label(queue_id=f"U{j:03d}", site_class="unsure", labeller_id=AUTHOR, directory=lab_dir,
                     stratum="random_negative", confidence=1)
    splits = pd.DataFrame({"queue_id": sites, "site_id": sites, "block_id": [f"B{b:03d}" for b in block],
                           "cluster_id": sites, "fold": fold_of_block[block],
                           "open_dop": rng.random(n_sites) < 0.85})
    return phase4.Phase4Inputs(features=pd.concat(feats, ignore_index=True), splits=splits,
                               meta=pd.DataFrame(meta), sizes=pd.DataFrame(sizes), dop_images=pd.DataFrame(img),
                               labels_dir=lab_dir, synthetic=True,
                               quota=pd.DataFrame([{"platform": "synthetic", "unit": "PU", "value": 0.0,
                                                    "shared": True}]))


def _settings(tmp, **kw) -> phase4.Phase4Settings:
    base = {"detector_features": FEATS, "variants": {"single_month": ((), ("mean",)), "window_3": ((3,), ("mean",))},
            "detector_grid": lambda b: [b, replace(b, max_leaf_nodes=7)], "detector_base": {"max_iter": 30},
            "timeline_candidates": {"battery": ("s1_vv_c", "s2_ndvi_c"), "pv": ("s2_r1108_c", "s2_ndvi_c")},
            "timeline_max_features": 2, "bocpd_grid": [bocpd.BocpdConfig()], "n_boot": 50,
            "freeze_path": tmp / "model_freeze.json"}
    base.update(kw)
    return phase4.Phase4Settings(**base)


def write_agreement(path, labels_dir, battery=0.6, overall=0.8, n_blind=30, min_pairs=30):
    """A relabel-agreement table in the contract of `bo.models.label_quality` (values are fixture values)."""
    h = label_quality.pass1_store_sha256(labels_dir)
    common = {"labels_sha256": h, "event": "start_label", "metric": "share_within_1_month", "pair_set": "all",
              "n_blind_pairs": n_blind, "min_pairs": min_pairs}
    pd.DataFrame([{**common, "technology": "battery", "estimate": battery, "n_pairs": 12},
                  {**common, "technology": "all", "estimate": overall, "n_pairs": 30}]).to_csv(path, index=False)
    return path


VARIANT_ORDER: dict[str, list[bool]] = {}  # filled by the dry fixture: timeline-variant fit and decode timing


@pytest.fixture(scope="module")
def dry(tmp_path_factory):
    root = tmp_path_factory.mktemp("phase4")
    inputs = make_fixture(root)
    out = root / "out"
    agr = write_agreement(root / "relabel_agreement.csv", inputs.labels_dir)
    fpath = root / "model_freeze.json"
    order = {"fit_before_freeze": [], "decode_after_freeze": []}
    fit0, dec0, grid0 = tlv.fit_variant, tlv.decode_variant, tlv.s16_grid

    def fit(*a, **k):
        order["fit_before_freeze"].append(not fpath.exists())
        return fit0(*a, **k)

    def dec(*a, **k):
        order["decode_after_freeze"].append(fpath.exists())
        return dec0(*a, **k)

    mp = pytest.MonkeyPatch()
    mp.setattr(tlv, "fit_variant", fit)
    mp.setattr(tlv, "decode_variant", dec)
    mp.setattr(tlv, "s16_grid", lambda frozen=None: grid0(frozen)[:2])  # speed: 2 of the 27 S16 grid points
    try:
        with threadpool_limits(limits=2):  # small fits: thread start-up costs more than it saves
            res = phase4.run(inputs, out, _settings(root, relabel_agreement_path=agr))
    finally:
        mp.undo()
    VARIANT_ORDER.update(order)
    return inputs, root, out, res


# ---------------------------------------------------------------------------------------------------- gate, outputs


def test_gate_needs_author_fold0_and_model_development_labels(tmp_path):
    """Plan Section 13, 2026-11-20: every fold-0 item author-labelled (pass 2 where a DOP chip exists), every
    development item model-labelled; a missing item on either side stops the run."""
    from bo.models.label_sources import MODEL_LABELLER

    splits = pd.DataFrame({"queue_id": ["Q0", "Q1", "Q2", "Q3"], "block_id": ["a", "a", "b", "c"],
                           "fold": [0, 0, 1, 2]})
    d = tmp_path / "l"
    with pytest.raises(phase4.InsufficientLabelsError, match="no label"):
        phase4.check_label_gate(d, splits, set())
    for q in ("Q0", "Q1"):
        lid = append_label(queue_id=q, site_class="none", labeller_id="me", directory=d, stratum="r", confidence=3)
    append_label(queue_id="Q2", site_class="none", labeller_id=MODEL_LABELLER, directory=d, stratum="r",
                 confidence=3, label_source="model")
    with pytest.raises(phase4.InsufficientLabelsError, match="development .model.: 1 of 2 items lack a pass-1"):
        phase4.check_label_gate(d, splits, set())
    append_label(queue_id="Q3", site_class="none", labeller_id=MODEL_LABELLER, directory=d, stratum="r",
                 confidence=3, label_source="model")
    assert phase4.check_label_gate(d, splits, set())["author_labeller"] == "me"
    with pytest.raises(phase4.InsufficientLabelsError, match="fold 0 .author.: 1 of 1 items with a DOP chip"):
        phase4.check_label_gate(d, splits, {"Q1"})
    append_dop_review(pass1_label_id=lid, queue_id="Q1", labeller_id="me", site_class="none", confidence=3,
                      dop_identity="confirms", dop_footprint="matches", directory=d)
    assert phase4.check_label_gate(d, splits, {"Q1"})["n_fold0"] == 2
    # model labels on fold 0 do not replace author labels
    e = tmp_path / "m"
    for q in ("Q0", "Q1", "Q2", "Q3"):
        append_label(queue_id=q, site_class="none", labeller_id=MODEL_LABELLER, directory=e, stratum="r",
                     confidence=3, label_source="model")
    with pytest.raises(phase4.InsufficientLabelsError):
        phase4.check_label_gate(e, splits, set())


def _redirect_results(tmp_path, monkeypatch):
    """Results and the shared freeze under tmp, so no test writes the registered run log (review r3 n12)."""
    res = tmp_path / "results"
    monkeypatch.setattr(paths, "RESULTS", res)
    monkeypatch.setattr(freeze, "FREEZE_PATH", res / "timeline" / "model_freeze.json")
    return res


def test_make_target_refuses_without_labels(tmp_path, monkeypatch):
    if phase4.count_labelled(paths.LABELS) >= design.MIN_LABELLED_SITES:
        pytest.skip("real labels exist")
    res = _redirect_results(tmp_path, monkeypatch)
    assert phase4.main([]) == 2
    assert not list((res / "models").glob("phase4_*"))
    log = phase4.read_run_log(res / "timeline" / "fold0_runs.csv")  # review r3 n14: the refusal is logged
    assert list(log["event"]) == ["refused"] and log["detail"].iloc[0].startswith("main:")


def test_dry_run_cannot_write_to_results(tmp_path):
    """A dry run is refused under results/ and figures/ (review m9). The trailing emptiness check holds
    only before the single registered run has written its outputs; afterwards it skips with the reason,
    like every data-dependent test of this suite."""
    inputs = make_fixture(tmp_path, n_sites=12, n_unsure=0)
    for target in (paths.RESULTS / "models", paths.FIGURES):
        with pytest.raises(phase4.OutputLocationError):
            phase4.run(inputs, target, _settings(tmp_path))
    if list((paths.RESULTS / "models").glob("phase4_*")):
        import pytest as _pytest

        _pytest.skip("phase4_* outputs exist: the single registered run (make phase4) has written them")


def test_dry_run_with_default_freeze_path_is_refused(tmp_path):
    """Review B1: the default freeze path lies under results/; a dry run must never write it."""
    existed = freeze.FREEZE_PATH.exists()
    inputs = make_fixture(tmp_path, n_sites=12, n_unsure=0)
    for inp in (inputs, replace(inputs, synthetic=False)):  # synthetic inputs, or a temporary label store
        with pytest.raises(phase4.OutputLocationError, match="freeze"):
            phase4.run(inp, tmp_path / "out", _settings(tmp_path, freeze_path=None))
        with pytest.raises(phase4.OutputLocationError):
            phase4.run(inp, tmp_path / "out", _settings(tmp_path, freeze_path=paths.RESULTS / "x.json"))
    assert freeze.FREEZE_PATH.exists() == existed and not (paths.RESULTS / "x.json").exists()
    assert not (tmp_path / "out").exists()  # refused before anything was computed


def test_real_labels_only_in_the_registered_run(tmp_path, monkeypatch):
    """Review M6: on the real label store the gate cannot be lowered, and nothing runs elsewhere. Every refusal is
    in the (temporary) run log (review r3 n12, n14)."""
    res = _redirect_results(tmp_path, monkeypatch)
    inputs = make_fixture(tmp_path, n_sites=12, n_unsure=0)
    real = replace(inputs, synthetic=False, labels_dir=paths.LABELS)
    with pytest.raises(phase4.RealRunSettingsError):  # real labels, temporary outputs: would spend fold 0
        phase4.run(real, tmp_path / "out", _settings(tmp_path))
    with pytest.raises(phase4.RealRunSettingsError, match="relabel_agreement_path"):
        phase4.run(real, paths.RESULTS / "models", phase4.Phase4Settings(relabel_agreement_path=tmp_path / "a"))
    with pytest.raises(phase4.RealRunSettingsError, match="n_boot"):
        phase4.run(real, paths.RESULTS / "models", phase4.Phase4Settings(n_boot=50))
    if not phase4.count_labelled(paths.LABELS):
        with pytest.raises(phase4.InsufficientLabelsError, match="no label"):
            phase4.run(real, paths.RESULTS / "models", phase4.Phase4Settings())
    assert not list((paths.RESULTS / "models").glob("phase4_*"))
    log = phase4.read_run_log(res / "timeline" / "fold0_runs.csv")
    assert (log["mode"] == "real").all() and (log["event"] == "refused").sum() >= 3


def test_real_run_needs_relabel_agreement_and_ready_sensitivities(tmp_path, monkeypatch):
    """Review M6 and M7 and the 2026-11-20 gate, with the repository paths redirected to a temporary copy: the
    labels pass the gate, then the run refuses without the author's self-relabel table of the current store (any
    n), without a model-versus-author table with at least 30 pairs, then while a Section 13 entry is missing.
    Nothing is written in any case."""
    inputs = make_fixture(tmp_path, n_sites=306, n_unsure=0)
    res_root = tmp_path / "results"
    monkeypatch.setattr(paths, "LABELS", inputs.labels_dir)
    monkeypatch.setattr(paths, "RESULTS", res_root)
    monkeypatch.setattr(freeze, "FREEZE_PATH", res_root / "timeline" / "model_freeze.json")
    real = replace(inputs, synthetic=False)
    with pytest.raises(label_quality.RelabelAgreementError, match="not found"):
        phase4.run(real, res_root / "models")
    agr = label_quality.agreement_path()
    agr.parent.mkdir(parents=True)
    write_agreement(agr, inputs.labels_dir)
    stale = pd.read_csv(agr).assign(labels_sha256="0" * 64)
    stale.to_csv(agr, index=False)
    with pytest.raises(label_quality.RelabelAgreementError, match="hash"):
        phase4.run(real, res_root / "models")
    write_agreement(agr, inputs.labels_dir, n_blind=4, min_pairs=4)  # self-relabel: no minimum
    with pytest.raises(label_quality.RelabelAgreementError, match="model_author_agreement.csv not found"):
        phase4.run(real, res_root / "models")
    mag = label_quality.model_agreement_path()
    write_agreement(mag, inputs.labels_dir, n_blind=29)  # model versus author: at least 30 pairs
    with pytest.raises(label_quality.RelabelAgreementError, match="fewer than 30"):
        phase4.run(real, res_root / "models")
    write_agreement(mag, inputs.labels_dir, n_blind=30)
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "analysis_plan.md").write_text("## 13. Deviations log\n")  # no required entry logged
    monkeypatch.setattr(paths, "DOCS", docs)
    with pytest.raises(sensitivities.SensitivityNotReadyError):
        phase4.run(real, res_root / "models")
    assert not (res_root / "models").exists() and not freeze.FREEZE_PATH.exists()


def test_sensitivity_readiness_checks_section_13():
    plan = "## 13. Deviations log\n" + "\n".join(f"| x | y | **{e}.** text | r | no |"
                                                   for e in sensitivities.REQUIRED_PLAN_ENTRIES)
    assert sensitivities.missing_plan_entries(plan) == []
    assert sensitivities.missing_plan_entries(plan.replace("**Fold-0", "Fold-0")) == ["Fold-0 sensitivity scope"]
    assert sensitivities.missing_plan_entries("**Fold-0 sensitivity scope.** outside Section 13") != []
    reg = sensitivities.register_table()
    assert set(reg["handling"]) <= {sensitivities.IN_RUN, sensitivities.DEV_ONLY, sensitivities.PENDING,
                                    sensitivities.NOT_FOLD0}


# ---------------------------------------------------------------------------------------------------- end to end


def test_dry_run_writes_every_table(dry):
    _, _, out, res = dry
    expected = {"metrics", "metrics_strata", "metrics_season", "precision_floor", "recall_curve",
                "recall_curve_summary", "hard_negatives", "calibration", "paired_track_difference",
                "metrics_dop_contradiction", "sensitivity_no_experimental", "timeline_errors_summary",
                "timeline_paired", "timeline_config", "detector_variants", "thresholds", "fold_audit",
                "runtime_quota", "fp_per_1000km2", "decision_table", "sensitivity_h1", "sensitivity_register",
                "dop_coverage", "timeline_exclusions", "label_noise_floor", "trackb_label_pass"}
    assert expected <= set(res)
    for name in expected:
        assert (out / f"phase4_{name}.csv").exists(), name
    meta = json.loads((out / "phase4_meta.json").read_text())
    assert meta["onset"] == "struct" and meta["brackets"] == "unknown" and meta["synthetic"]
    assert meta["n_labelled_items"] == 306 and meta["stop_rule"] == []
    assert meta["n_track_b_items_pass1_fallback"] > 0  # items without pass 2 fall back to pass 1


def test_identical_test_targets_and_fold_zero_only(dry):
    _, _, _, res = dry
    m = res["metrics"]
    for s in ("fold0_all", "fold0_open_dop"):
        assert set(m.loc[m["set"] == s, "track"]) == {"A", "B"}
    a = m[(m["set"] == "fold0_open_dop") & (m["track"] == "A") & (m["metric"] == "recall")]
    b = m[(m["set"] == "fold0_open_dop") & (m["track"] == "B") & (m["metric"] == "recall")]
    assert (a.set_index("technology")[["n", "n_pos", "n_neg"]] == b.set_index("technology")[["n", "n_pos", "n_neg"]]
            ).all().all()  # same targets, same truth
    audit = res["fold_audit"]
    assert set(audit["fold"]) == set(range(design.N_FOLDS)) and audit["split_content_sha256"].nunique() == 1


def test_signal_recovered_and_floor_applied(dry):
    _, _, _, res = dry
    th_ = res["thresholds"].set_index(["track", "technology"])
    assert th_["valid"].all()  # every cell has an operating point under the floor
    assert (th_["precision"] >= design.PRECISION_FLOOR).all()
    fl = res["precision_floor"]
    prim = fl[fl["set"] == "fold0_all"].set_index(["track", "technology"])
    assert prim.loc[("A", "battery"), "status"] == "pass"
    rs = res["recall_curve_summary"]
    bad = rs[(rs["status"] == "below_precision_floor")]
    assert bad["min_detectable_size"].isna().all()  # no detection limit claimed below the floor
    rc = rs[(rs["set"] == "fold0_all") & (rs["track"] == "A") & (rs["technology"] == "battery")
            & (rs["size_col"] == "mw")].iloc[0]
    assert rc["b1"] > 0  # recall rises with size by construction


def test_hard_negatives_and_area_rate(dry):
    _, _, _, res = dry
    h = res["hard_negatives"]
    assert set(h.loc[h["stratum"] == "hard_negative", "confuser_class"]) <= set(CONFUSERS)
    assert (h["quantity_type"] == "detected").all()
    f = res["fp_per_1000km2"]
    assert len(f) and f["quantity_type"].str.startswith("modelled").all()
    assert np.allclose(f["fp_per_1000km2"], f["fp_rate_per_cell"] * 1000 / f["cell_km2"])
    assert set(f["cell_side_m"]) == set(design.SCAN_CELL_SIDES_M)  # M12: 40, 80 (primary), 160 m
    assert np.allclose(f.loc[f["primary"], "cell_km2"], design.SCAN_CELL_KM2)


def test_timeline_comparison_and_exclusions(dry):
    _, _, _, res = dry
    ts = res["timeline_errors_summary"]
    assert {"hmm", "bocpd"} <= set(ts["method"]) and {"A", "B"} <= set(ts["track"])
    assert set(res["timeline_paired"]["comparison"]) >= {"trackA_bocpd_minus_hmm", "track_B_minus_A_hmm"}
    cfg = res["timeline_config"]
    assert (cfg["features"].str.count(r"\+") < 6).all()


def test_decision_table_covers_kickoff_purposes(dry):
    _, _, _, res = dry
    d = res["decision_table"]
    assert {"national monitoring", "small sites", "timing", "capacity estimates", "runtime and quota"} <= set(
        d["purpose"])
    assert d["recommendation"].notna().all()


def test_freeze_has_every_component_and_only_allow_listed_inputs(dry):
    _, root, _, _ = dry
    rec = json.loads((root / "model_freeze.json").read_text())
    names = set(rec["components"])
    for t in ("A", "B"):
        for tech in design.TECHNOLOGIES:
            assert f"detector_{tech}_track{t}" in names and f"timeline_{tech}_track{t}" in names
    assert {"dop_classifier_battery", "dop_classifier_pv"} <= names
    allowed = set(FEATURE_COLUMNS) | set(DOP_IMAGE_FEATURES) | {"dop_p_battery", "dop_p_pv",
                                                                  "dop_months_since_flight"}
    for c in rec["components"].values():
        for f in c["features"]:
            assert f.split("__")[0] in allowed, f
            assert "date" not in f and "reg_" not in f


# ---------------------------------------------------------------------------------------------------- circularity


def test_registry_date_never_enters_features(tmp_path):
    inputs = make_fixture(tmp_path, n_sites=12, n_unsure=0)
    s = _settings(tmp_path)
    bad = inputs.features.assign(reg_commissioning_date_first=pd.Timestamp("2024-01-01"))
    with pytest.raises(CircularityError):
        phase4.run(replace(inputs, features=bad), tmp_path / "o1", s)
    with pytest.raises(CircularityError):
        phase4.run(inputs, tmp_path / "o2", replace(s, detector_features=(*FEATS, "reg_registration_date_first")))
    img = inputs.dop_images.assign(reg_commissioning_date_first=pd.Timestamp("2024-01-01"))
    with pytest.raises(CircularityError):
        phase4.run(replace(inputs, dop_images=img), tmp_path / "o3", s)
    # the real loader reads capacity columns only from the registry, never a date
    src = inspect.getsource(phase4.load_real_inputs)
    assert "date" not in src.split("registry_sites.parquet")[1].split(")")[0]


def test_predictions_invariant_to_registry_columns(tmp_path):
    """Adding registry dates and capacity to the rows changes no prediction (inputs come from the allow-list)."""
    inputs = make_fixture(tmp_path, n_sites=40, n_unsure=0)
    lab = phase4.label_sources.assemble(inputs.labels_dir, inputs.splits, "A")
    t = phase4.monthly_targets(lab, inputs.features[["site_id", "month"]], onset="struct", brackets="unknown")
    data = phase4._join(inputs.features, t, inputs.splits)
    dev = data[data["fold"].isin(design.DEV_FOLDS) & (data["month"] <= design.DEV_END)
               & (data["technology"] == "battery")]
    cfg = DetectorConfig("battery", ("s1_vv_c", "s2_ndvi_c"), windows=(3,), max_iter=20)
    p1 = Detector(cfg).fit(dev).predict(dev)["p"].to_numpy()
    rng = np.random.default_rng(0)
    noisy = dev.assign(reg_commissioning_date_first=pd.to_datetime("2020-01-01")
                       + pd.to_timedelta(rng.integers(0, 2000, len(dev)), unit="D"),
                       mw=rng.uniform(1, 100, len(dev)))
    p2 = Detector(cfg).fit(noisy).predict(noisy)["p"].to_numpy()
    assert np.array_equal(p1, p2)


# ---------------------------------------------------------------------------------------------------- units


def _table(truth, det, site_class=None, blocks=None):
    n = len(truth)
    return pd.DataFrame({"truth": truth, "detected": det, "block_id": blocks if blocks is not None else
                         [f"b{i % 20}" for i in range(n)],
                         "site_class": site_class if site_class is not None else
                         np.where(np.asarray(truth) == 1, "battery", "none")})


def test_floor_rule_cases():
    rng = np.random.default_rng(1)
    y = (rng.random(200) < 0.35).astype(int)
    flag_all = floor_check(_table(y, np.ones(200, bool)), n_boot=200)
    assert flag_all["status"] == "below_precision_floor" and not flag_all["reportable"]
    good = floor_check(_table(y, (y == 1) | (rng.random(200) < 0.05)), n_boot=200)
    assert good["status"] == "pass" and good["reportable"]
    y2 = (rng.random(200) < 0.7).astype(int)  # prevalence above the floor: flag-all fails the lift test
    assert floor_check(_table(y2, np.ones(200, bool)), n_boot=200)["status"] == "no_lift_over_prevalence"
    few = np.zeros(200, bool)
    few[np.flatnonzero(y)[:5]] = True
    assert floor_check(_table(y, few), n_boot=200)["status"] == "too_few_detections"
    assert floor_check(_table(y, few), valid_threshold=False)["status"] == "no_operating_point"


def test_floor_counts_signal_free_negatives_separately():
    # other-technology negatives are easy; against signal-free negatives the detector is no better than chance
    n = 300
    truth = np.r_[np.ones(100), np.zeros(200)].astype(int)
    cls = np.r_[["battery"] * 100, ["PV"] * 100, ["none"] * 100]
    det = np.r_[np.ones(100, bool), np.zeros(100, bool), np.ones(100, bool)]
    r = floor_check(_table(truth, det, cls, [f"b{i % 30}" for i in range(n)]), n_boot=200)
    # precision 0.5 in both sets, but only against all negatives does it beat the prevalence (1/3 against 1/2)
    assert r["pass_lift"] and not r["sf_pass_lift"] and r["status"] == "no_lift_over_prevalence"


def test_threshold_floor_on_no_signal_class():
    rng = np.random.default_rng(3)
    y = rng.random(300) < 0.35
    s = rng.random(300)
    plain = select_threshold(y, s)
    assert plain.recall > 0.8  # F1 maximisation drifts towards flagging most targets
    fl = select_threshold(y, s, min_precision=0.5, min_detections=10)
    assert (not fl.valid) or fl.precision >= 0.5
    sig = select_threshold(y, s + 2 * y, min_precision=0.5, min_detections=10)
    assert sig.valid and sig.precision >= 0.5


def test_dop_slot_never_predicts_own_fold():
    img = pd.DataFrame({"site_id": [f"s{i}" for i in range(40)], "flight_month": pd.Timestamp("2024-06-01"),
                        **{k: np.linspace(0, 0.5, 40) for k in DOP_IMAGE_FEATURES}})
    folds = pd.Series(np.arange(40) % 4 + 1, index=img["site_id"])
    tg = pd.DataFrame({"site_id": img["site_id"], "month": pd.Timestamp("2024-06-01"),
                       "technology": "battery", "y": (np.arange(40) > 20).astype(float)})
    tg = pd.concat([tg, tg.assign(technology="pv", y=(np.arange(40) % 2).astype(float))])
    cfgs = {t: dopclf.DopClfConfig(t) for t in design.TECHNOLOGIES}
    with pytest.raises(LeakageError):
        dopclf.slot(img, tg, folds, cfgs, [1, 2], ["s0", "s1"])  # s1 is in fold 2
    cf = dopclf.cross_fit_slot(img, tg, folds, cfgs, [1, 2, 3, 4])
    assert sorted(cf["site_id"]) == sorted(img["site_id"])
    with pytest.raises(LeakageError):
        dopclf.fit(img, tg, folds.replace(4, 0), cfgs["pv"], [0, 1])


def test_timeline_population_excludes_flagged_items():
    t = pd.DataFrame({"site_id": ["a", "b", "c", "d"], "technology": "battery", "present": True,
                      "colocated_target": [False, False, True, False], "registry_date_exposed": [False, True, False,
                                                                                                  False],
                      "coord_coarse": [False, False, False, True]})
    assert th.date_population(t, "battery") == {"a"}


def test_count_bootstrap_equals_block_bootstrap():
    from bo.models.bootstrap import block_bootstrap
    from bo.models.metrics import METRICS, count_bootstrap

    rng = np.random.default_rng(0)
    for trial in range(6):
        n = int(rng.integers(5, 120))
        d = pd.DataFrame({"truth": rng.random(n) < 0.4, "detected": rng.random(n) < 0.5,
                          "block_id": rng.integers(0, int(rng.integers(1, 15)), n)})
        if trial % 2:
            d["dop_contradicted"] = rng.random(n) < 0.2
        c = count_bootstrap(d, n_boot=300)
        for k, f in METRICS.items():
            b = block_bootstrap(d, f, n_boot=300)
            for attr in ("estimate", "lo", "hi", "n_boot_valid", "n_blocks"):
                assert np.isclose(getattr(c[k], attr), getattr(b, attr), equal_nan=True), (k, attr)


# ---------------------------------------------------------------------------------------------------- review fixes


def test_floor_level_is_the_registered_cell_level(dry):
    """Review B2: the lift test and the largest-class intervals of the H1 primary cells run at 98.75 %."""
    _, _, _, res = dry
    h1 = design.bonferroni_level(design.H1_PRIMARY_CELLS)
    assert h1 == pytest.approx(0.9875)
    fl = res["precision_floor"]
    for _, r in fl.iterrows():
        want = h1 if design.base_set(r["set"]) == design.H1_PRIMARY_SET[r["track"]] else 0.95
        assert r["level"] == pytest.approx(want), (r["set"], r["track"])
        assert r["level"] == pytest.approx(design.cell_level(r["set"], r["track"]))
    prim = fl[(fl["set"] == "fold0_all") & (fl["track"] == "A")]
    assert (prim["level"] == h1).all()
    assert (fl[(fl["set"] == "fold0_open_dop") & (fl["track"] == "B")]["level"] == h1).all()
    assert (fl[(fl["set"] == "fold0_open_dop") & (fl["track"] == "A")]["level"] == 0.95).all()
    lc = res["metrics_strata"]
    lc = lc[lc["stratum"] == "largest_class_primary"]
    assert all(r["level"] == pytest.approx(design.cell_level(r["set"], r["track"])) for _, r in lc.iterrows())


def test_floor_check_level_changes_the_lift_bound():
    rng = np.random.default_rng(5)
    y = (rng.random(200) < 0.35).astype(int)
    t = _table(y, (y == 1) | (rng.random(200) < 0.2))
    a = floor_check(t, n_boot=300, level=0.95)
    b = floor_check(t, n_boot=300, level=design.cell_level("fold0_all", "A"))
    assert b["level"] == pytest.approx(0.9875) and b["lift_lo"] < a["lift_lo"]


def test_stop_rule_checks_track_a_on_all_of_fold0():
    """Review M5: a perfect Track A start error outside the open-DOP states fires the rule."""
    base = {"technology": "battery", "method": "hmm", "event": "S", "n": 25, "sensitivity": "primary"}
    ts = pd.DataFrame([{**base, "set": "fold0_all (Track B: open-DOP)", "track": "A", "mdae": 0.0,
                        "share_within_0": 0.95},
                       {**base, "set": "fold0_open_dop", "track": "A", "mdae": 1.0, "share_within_0": 0.4}])
    assert phase4.stop_rule(ts, pd.DataFrame()) != []
    assert phase4.stop_rule(ts.assign(mdae=1.0), pd.DataFrame()) == []
    bocpd_ = ts.assign(method="bocpd", mdae=[0.0, 0.0], share_within_0=[0.2, 0.92])
    assert phase4.stop_rule(bocpd_, pd.DataFrame()) != []  # every method
    ms = pd.DataFrame([{"set": "fold0_all__pass1_truth", "track": "A", "technology": "pv", "stratum": "size_class",
                        "value": design.SIZE_CLASS_LABELS[0], "metric": "recall", "estimate": 1.0, "n": 3}])
    assert phase4.stop_rule(pd.DataFrame(), ms) == []  # subset variant with n < 10
    assert phase4.stop_rule(pd.DataFrame(), ms.assign(set="fold0_all", n=12)) != []


def test_stop_rule_needs_ten_targets_in_pooled_sets_too():
    """Section 13, 2026-12-04: a perfect score on fewer than 10 targets is flagged, not a stop."""
    ts = pd.DataFrame([{"technology": "battery", "method": "hmm", "event": "S", "n": 2, "sensitivity": "primary",
                        "set": "fold0_all (Track B: open-DOP)", "track": "B", "mdae": 0.0, "share_within_0": 1.0}])
    ms = pd.DataFrame([{"set": "fold0_all", "track": "B", "technology": "pv", "stratum": "size_class",
                        "value": design.SIZE_CLASS_LABELS[0], "metric": "recall", "estimate": 1.0, "n": 6}])
    assert phase4.stop_rule(ts, ms) == []
    assert len(phase4.stop_rule_small_n(ts, ms)) == 2
    assert phase4.stop_rule(ts.assign(n=10), ms.assign(n=10)) != []
    assert phase4.stop_rule_small_n(ts.assign(n=10), ms.assign(n=10)) == []


def test_contradicted_detection_counts_once():
    """Review M8: a detected target that the DOP contradicts is one false positive, not also a false negative."""
    from bo.models.metrics import _counts

    df = pd.DataFrame({"truth": [1, 1, 0], "detected": [True, False, False],
                       "dop_contradicted": [True, False, False]})
    tp, fp, fn, tn = _counts(df)
    assert (tp, fp, fn, tn) == (0, 1, 1, 1) and tp + fp + fn + tn == len(df)
    fl = floor_check(_table(np.r_[np.ones(20), np.zeros(20)].astype(int), np.r_[np.ones(20, bool),
                                                                               np.zeros(20, bool)]).assign(
        dop_contradicted=np.r_[np.ones(5, bool), np.zeros(35, bool)]), n_boot=50)
    assert fl["tp"] == 15 and fl["fp"] == 5 and fl["n_pos"] == 15  # same rule in the floor


def test_author_contradiction_uses_the_pass2_answer():
    from bo.models.trackb import author_contradicted

    sites = pd.DataFrame({"site_id": ["a", "a", "b", "c"], "technology": ["battery", "pv", "battery", "battery"]})
    lab = pd.DataFrame({"site_id": ["a", "b", "c"], "dop_identity": ["contradicts", "confirms", ""]})
    tr = pd.DataFrame({"site_id": ["a", "a", "b", "c"], "technology": ["battery", "pv", "battery", "battery"],
                       "truth": [0.0, 1.0, 0.0, 0.0]})
    assert author_contradicted(sites, lab, tr).tolist() == [True, False, False, False]


def test_paired_timeline_counts_one_sided_targets():
    """Plan Section 13, 2026-12-10: the paired timeline comparison runs on the common targets and counts the
    one-sided ones (plan 7.2's series-bounds rule can drop a target from one side's series); nothing raises,
    nothing is silently dropped."""
    e = pd.DataFrame({"site_id": ["a", "b"], "technology": "pv", "event": "S", "capped_abs_error": [1.0, 2.0]})
    blocks = pd.Series({"a": "b1", "b": "b2"})
    r = phase4._paired_timeline(e, e.iloc[:1], blocks, 10, "x")  # only site a is common
    assert len(r) == 1
    assert r[0]["n_targets"] == 1 and r[0]["n_only_first"] == 1 and r[0]["n_only_second"] == 0
    assert r[0]["mean_capped_abs_error_diff_second_minus_first"] == 0.0
    r2 = phase4._paired_timeline(e, e.assign(event=["S", "E"]), blocks, 10, "x")
    assert sum(x["n_unmatched_events"] for x in r2) > 0  # event mismatch is counted, not hidden


def test_quarantine_never_under_results(tmp_path):
    """Review m9."""
    q = phase4.quarantine_dir(paths.RESULTS / "models")
    assert not phase4._protected(q) and phase4._within(q, paths.PROCESSED)
    assert phase4.quarantine_dir(tmp_path) == tmp_path / "quarantine_leakage_audit"


def test_fold0_sensitivities_run_in_the_single_run(dry):
    """Review M7: every in-run sensitivity of the register appears in the outputs of the one fold-0 run, and every
    fitted or selected sensitivity component is in the freeze."""
    _, root, _, res = dry
    sh = res["sensitivity_h1"]
    names = set(sh["sensitivity"])
    want = {"primary", "plain_f1", "detection_rule_k1", "detection_rule_k3", "variant_other", "no_experimental",
            "isotonic", "onset_clear", "floor_0.4", "floor_0.6", "pass1_truth", "bracket_midpoint",
            "s2_only_usable", "low_confidence_dropped", "size_threshold_5mw", "size_threshold_10mw",
            "flight_date_known", "contradiction_author", "contradiction_classifier_0.3",
            "contradiction_classifier_0.5", "contradiction_classifier_0.7",
            *[f"seed_{paths.SEED + i}" for i in range(1, design.N_FURTHER_SEEDS + 1)]}
    assert want <= names, want - names
    assert "dop_area_only" in set(sh.loc[sh["track"] == "B", "sensitivity"])
    assert sh["decision_unchanged"].notna().all()
    assert set(sh["level"]) == {design.bonferroni_level(design.H1_PRIMARY_CELLS)}  # primary cells only
    rec = json.loads((root / "model_freeze.json").read_text())["components"]
    for comp in res["thresholds"]["component"]:
        assert comp in rec, comp
    assert {"dop_classifier_battery__dop_area_only", "dop_classifier_pv__dop_area_only"} <= set(rec)
    th_ = res["thresholds"]
    assert set(th_.loc[th_["sensitivity"] == "detection_rule_k3", "k"]) == {3}
    assert th_.loc[th_["sensitivity"] == "plain_f1", "min_precision"].isna().all()
    ts = res["timeline_errors_summary"]
    assert {"primary", "bracket_midpoint", "low_confidence_dropped", "no_dop_emission"} <= set(ts["sensitivity"])
    assert "S_prime" in set(ts["event"])
    assert set(ts.loc[ts["sensitivity"] == "no_dop_emission", "track"]) == {"B"}
    cal = res["calibration"]
    assert {"primary", "isotonic"} <= set(cal["sensitivity"])
    reg = res["sensitivity_register"]
    assert (reg["handling"] == sensitivities.IN_RUN).sum() >= 15


def test_freeze_marks_timeline_track(dry):
    """Review m8: the timeline components carry their own track."""
    _, root, _, _ = dry
    rec = json.loads((root / "model_freeze.json").read_text())["components"]
    for t in ("A", "B"):
        for tech in design.TECHNOLOGIES:
            assert rec[f"timeline_{tech}_track{t}"]["config"]["track"] == t


def test_pass1_truth_and_dop_coverage_next_to_primary(dry):
    """Review M3 and M4."""
    _, _, _, res = dry
    p = res["paired_track_difference"]
    assert {("open_dop", "pass2"), ("open_dop", "pass1"), ("with_dop_flight", "pass2"),
            ("flight_date_known", "pass2")} <= set(zip(p["population"], p["truth"], strict=True))
    d = res["decision_table"]
    small = d[d["purpose"] == "small sites"]
    assert small["recommendation_pass1_truth"].notna().all() and small["recommendation_with_dop_flight"].notna().all()
    nat = d[d["purpose"] == "national monitoring"]
    assert nat["recommendation_pass1_truth"].notna().all()
    cov = res["dop_coverage"]
    c = cov[(cov["set"] == "fold0_open_dop") & (cov["by"] == "all")]
    assert (c["n_with_dop_flight"] <= c["n_targets"]).all() and (c["n_flight_date_known"] <= c["n_with_dop_flight"]
                                                                  ).all()


def test_label_noise_flag_in_h2_tables(dry):
    """Review M6 / plan 5: the start_label agreement below 0.7 marks the H2 rows of that technology."""
    _, _, _, res = dry
    ts = res["timeline_errors_summary"]
    assert set(ts.loc[ts["technology"] == "battery", "label_noise"]) == {"limited by label noise"}
    assert set(ts.loc[ts["technology"] == "pv", "label_noise"]) == {"above noise floor"}
    t = res["decision_table"]
    assert set(t.loc[t["purpose"] == "timing", "label_noise"]) == {"limited by label noise", "above noise floor"}


def test_h2_exclusions_and_colocated_report(dry):
    """Review m7."""
    _, _, _, res = dry
    ex = res["timeline_exclusions"]
    assert {"n_colocated", "n_registry_date_exposed", "n_coord_coarse", "n_eligible_not_colocated"} <= set(ex)
    assert (ex["n_eligible_not_colocated"] <= ex["n_present"]).all()


def test_h1_rule_without_interval_is_inconclusive():
    """Review m5: n < 10 gives no interval and therefore no 'not supported'."""
    t = pd.DataFrame({"estimate": [0.9, 0.9], "lo": [np.nan, np.nan], "hi": [np.nan, np.nan]},
                     index=["recall", "precision"])
    assert phase4.h1_rule(t) == "inconclusive (no interval)"
    assert phase4.h1_rule(t.assign(lo=0.7, hi=0.95)) == "supported"
    assert phase4.h1_rule(t.assign(lo=0.5, hi=0.79)) == "evidence against"
    assert phase4.h1_rule(t.assign(lo=0.5, hi=0.95)) == "inconclusive"


def test_detector_is_deterministic_across_seeds(tmp_path):
    """S21 (A17): the fitted models do not depend on the seed, so the seed sensitivity is the bootstrap seed."""
    inputs = make_fixture(tmp_path, n_sites=40, n_unsure=0)
    lab = phase4.label_sources.assemble(inputs.labels_dir, inputs.splits, "A")
    t = phase4.monthly_targets(lab, inputs.features[["site_id", "month"]], onset="struct", brackets="unknown")
    data = phase4._join(inputs.features, t, inputs.splits)
    dev = data[data["fold"].isin(design.DEV_FOLDS) & (data["month"] <= design.DEV_END)
               & (data["technology"] == "battery")]
    cfg = DetectorConfig("battery", ("s1_vv_c", "s2_ndvi_c"), windows=(3,), max_iter=20)
    p1 = Detector(cfg).fit(dev).predict(dev)["p"].to_numpy()
    p2 = Detector(replace(cfg, seed=paths.SEED + 1)).fit(dev).predict(dev)["p"].to_numpy()
    assert np.array_equal(p1, p2)


def test_timeline_variants_run_in_the_single_fold0_run_from_frozen_components(dry):
    """S3, S15, S16, S17: every variant is fitted on development folds before the freeze, is a freeze component,
    and is decoded on fold 0 only after the freeze, inside the one run; its errors reach the H2 summary."""
    _, root, _, res = dry
    order = VARIANT_ORDER
    n = len(tlv.VARIANTS) * len(phase4.TRACKS) * len(design.TECHNOLOGIES)
    assert len(order["fit_before_freeze"]) == n and all(order["fit_before_freeze"])
    assert order["decode_after_freeze"] and all(order["decode_after_freeze"])
    comps = json.loads((root / "model_freeze.json").read_text())["components"]
    for t in phase4.TRACKS:
        for tech in design.TECHNOLOGIES:
            for name in tlv.VARIANTS:
                assert f"timeline_{tech}_track{t}__{name}" in comps
    ts = res["timeline_errors_summary"]
    got = set(ts["sensitivity"])
    assert set(tlv.VARIANTS) <= got
    s16 = ts[ts["sensitivity"] == "s16_hazard_mid"]
    assert set(s16["method"]) == {"bocpd"}
    assert not sensitivities.pending()
    reg = sensitivities.register_table().set_index("id")
    assert (reg.loc[["S3", "S15", "S16", "S17"], "handling"] == sensitivities.IN_RUN).all()


# ---------------------------------------------------------------------------------------------------- review round 2


def test_copied_real_label_store_is_refused_wherever_it_sits(tmp_path, monkeypatch):
    """Review r2 n2: the guard compares label content, not the path."""
    import shutil

    res = _redirect_results(tmp_path, monkeypatch)
    inputs = make_fixture(tmp_path / "a", n_sites=12, n_unsure=0)
    monkeypatch.setattr(paths, "LABELS", inputs.labels_dir)  # this store plays the real one
    copy = tmp_path / "elsewhere" / "labels"
    shutil.copytree(inputs.labels_dir, copy)
    with pytest.raises(phase4.CopiedLabelStoreError):
        phase4.run(replace(inputs, labels_dir=copy), tmp_path / "o", _settings(tmp_path))
    assert not (tmp_path / "o").exists() and not (tmp_path / "model_freeze.json").exists()
    log = phase4.read_run_log(res / "timeline" / "fold0_runs.csv")
    assert list(log["mode"]) == ["copied_store"] and list(log["event"]) == ["refused"]
    # review r3 n15: the same answers under new label ids are still the real store
    rebuilt = tmp_path / "rebuilt" / "labels"
    rebuilt.mkdir(parents=True)
    tab = pd.read_csv(copy / "labels.csv", dtype=str)
    new_id = {v: f"rebuilt-{i:05d}" for i, v in enumerate(tab["label_id"])}
    for c in ("label_id", "pass1_label_id", "voids_label_id"):
        tab[c] = tab[c].map(lambda v, m=new_id: m.get(v, v))
    tab.to_csv(rebuilt / "labels.csv", index=False)
    assert not phase4.label_ids(rebuilt) & phase4.label_ids(inputs.labels_dir)
    with pytest.raises(phase4.CopiedLabelStoreError, match="label answers"):
        phase4.guard_output(tmp_path / "o", replace(inputs, labels_dir=rebuilt), _settings(tmp_path))
    # a non-synthetic dry run holding primary fold-0 sites is refused even on fresh labels
    other = make_fixture(tmp_path / "c", n_sites=12, n_unsure=0, seed=paths.SEED + 7)  # other answers
    f0 = set(other.splits.loc[other.splits["fold"] == design.TEST_FOLD, "queue_id"])
    monkeypatch.setattr(phase4, "primary_fold0_ids", lambda: f0 or {"S0000"})
    with pytest.raises(phase4.CopiedLabelStoreError, match="locked fold 0"):
        phase4.guard_output(tmp_path / "o", replace(other, synthetic=False), _settings(tmp_path))
    other = make_fixture(tmp_path / "b", n_sites=12, n_unsure=0, seed=paths.SEED + 8)  # other labels: allowed
    assert phase4.guard_output(tmp_path / "o", other, _settings(tmp_path)) is False


def test_crash_after_freeze_is_logged_and_recovered_without_deletion(tmp_path, monkeypatch):
    """Review r2 n2: every attempt is in the append-only run log; a crash after the freeze leaves the freeze, a new
    run refuses, and only the logged recovery moves (never deletes) it."""
    inputs = make_fixture(tmp_path, n_sites=120, n_unsure=0)
    st = _settings(tmp_path, sensitivities=False, run_timeline=False, detector_grid=None,
                   variants={"single_month": ((), ("mean",))})
    out = tmp_path / "out"

    def boom(*a, **k):
        raise RuntimeError("simulated crash in fold-0 evaluation")

    monkeypatch.setattr(phase4, "evaluate_sets", boom)
    with pytest.raises(RuntimeError, match="simulated crash"):
        phase4.run(inputs, out, st)
    log = phase4.read_run_log(out / "fold0_runs.csv")
    assert list(log["event"]) == ["started", "freeze_written", "fold0_scoring", "failed"]
    assert log["attempt_id"].nunique() == 1
    fpath = tmp_path / "model_freeze.json"
    assert fpath.exists()
    with pytest.raises(phase4.FreezeExistsError):
        phase4.run(inputs, out, st)
    with pytest.raises(ValueError):
        phase4.recover_freeze("", fpath, out / "fold0_runs.csv")
    moved = phase4.recover_freeze("crash in evaluate_sets, fixed", fpath, out / "fold0_runs.csv")
    assert moved.exists() and not fpath.exists()
    log = phase4.read_run_log(out / "fold0_runs.csv")
    assert log["event"].iloc[-1] == "recovery" and "second fold-0 evaluation" in log["detail"].iloc[-1]
    assert len(log) == 5  # appended, nothing rewritten
    with pytest.raises(RuntimeError, match="not 'failed'"):
        fpath.write_text("{}")
        phase4.recover_freeze("again", fpath, out / "fold0_runs.csv")


def test_hard_kill_after_freeze_needs_the_explicit_unterminated_recovery(tmp_path):
    """Review r3 n16: an attempt killed after the freeze has no terminal event; recovery needs --unterminated, is
    logged as such, keeps the fold-0 disclosure, and never deletes the freeze."""
    lp = tmp_path / "fold0_runs.csv"
    fpath = tmp_path / "model_freeze.json"
    fpath.write_text(json.dumps({"config_hash": "abc"}))
    rl = phase4.RunLog(lp, "real", "h")
    for ev in ("started", "freeze_written", "fold0_scoring"):
        rl.event(ev)
    with pytest.raises(RuntimeError, match="--unterminated"):
        phase4.recover_freeze("killed by OOM", fpath, lp)
    moved = phase4.recover_freeze("killed by OOM", fpath, lp, unterminated=True)
    assert moved.exists() and not fpath.exists()
    log = phase4.read_run_log(lp)
    assert len(log) == 4 and log["event"].iloc[-1] == "recovery"
    assert "unterminated after 'fold0_scoring'" in log["detail"].iloc[-1]
    assert "second fold-0 evaluation" in log["detail"].iloc[-1]


def test_rehearsal_drops_fold0_and_writes_only_under_processed(tmp_path, monkeypatch):
    inputs = make_fixture(tmp_path, n_sites=40, n_unsure=0)
    f0 = set(inputs.splits.loc[inputs.splits["fold"] == design.TEST_FOLD, "queue_id"])
    monkeypatch.setattr(phase4, "primary_fold0_ids", lambda: f0)
    monkeypatch.setattr(paths, "PROCESSED", tmp_path / "processed")
    r = phase4.rehearsal_inputs(inputs)
    assert r.rehearsal and not set(r.features["site_id"]) & f0 and not set(r.splits["queue_id"]) & f0
    four = set(inputs.splits.loc[inputs.splits["fold"] == max(design.DEV_FOLDS), "queue_id"])
    assert set(r.splits.loc[r.splits["fold"] == design.TEST_FOLD, "queue_id"]) == four
    root = phase4.rehearsal_dir()
    ok = _settings(tmp_path, freeze_path=root / "x" / "model_freeze.json")
    assert phase4.guard_output(root / "x", r, ok) is False
    with pytest.raises(phase4.OutputLocationError):
        phase4.guard_output(tmp_path / "o", r, ok)
    with pytest.raises(LeakageError):
        phase4.guard_output(root / "x", replace(inputs, rehearsal=True), ok)


def test_decision_table_flags_robustness_to_the_shared_dop(dry):
    dt = dry[3]["decision_table"]
    rows = dt[dt["recommendation_pass1_truth"].notna()]
    assert len(rows) and rows["robust_to_shared_dop"].notna().all()
    assert (rows["robust_to_shared_dop"] == (rows["recommendation"] == rows["recommendation_pass1_truth"])).all()


def test_contradiction_sensitivity_is_judged_on_pass1_truth(dry):
    sh = dry[3]["sensitivity_h1"]
    p1 = sh[sh["sensitivity"] == f"contradiction_author{phase4.PASS1_SUFFIX}"]
    assert len(p1) and (p1["reference"] == "pass1_truth").all()
    ref = sh[sh["sensitivity"] == "pass1_truth"].set_index(["track", "technology"])
    for _, r in p1.iterrows():
        assert r["primary_h1_decision"] == ref.loc[(r["track"], r["technology"]), "h1_decision"]
    p2 = sh[sh["sensitivity"] == "contradiction_author"]
    assert (p2["note"].str.contains("identical to the primary by construction")).all()


@pytest.mark.slow
def test_rehearsal_runs_end_to_end_without_fold0(tmp_path, monkeypatch):
    """Review r3 n17: the rehearsal on the fixture (labels of fold-0 items present, their features absent) completes,
    writes only under the rehearsal dir plus `rehearsal` rows in the run log, and no output holds a fold-0 site."""
    res = _redirect_results(tmp_path, monkeypatch)
    monkeypatch.setattr(paths, "PROCESSED", tmp_path / "processed")
    inputs = make_fixture(tmp_path, n_sites=200, n_unsure=0)
    f0 = set(inputs.splits.loc[inputs.splits["fold"] == design.TEST_FOLD, "queue_id"])
    monkeypatch.setattr(phase4, "primary_fold0_ids", lambda: f0)
    r = phase4.rehearsal_inputs(inputs)
    out = phase4.rehearsal_dir() / "t"
    agr = write_agreement(tmp_path / "relabel_agreement.csv", inputs.labels_dir)
    st = _settings(tmp_path, freeze_path=out / "model_freeze.json", sensitivities=False,
                   relabel_agreement_path=agr)
    with threadpool_limits(limits=2):
        resd = phase4.run(r, out, st)
    assert len(resd["decision_table"]) and (out / "model_freeze.json").exists()
    assert not (res / "models").exists()
    log = phase4.read_run_log(res / "timeline" / "fold0_runs.csv")
    assert (log["mode"] == "rehearsal").all() and log["event"].iloc[-1] == "completed"
    assert "fold0_scoring" in set(log["event"])
    for f in out.glob("*.csv"):
        d = pd.read_csv(f, dtype=str)
        for c in d.columns:
            assert not set(d[c].dropna()) & f0, (f.name, c)
    assert not (set(resd["fold_audit"]["fold"].astype(int)) - set(range(design.N_FOLDS)))


# ---------------------------------------------------------------------------------------------------- label sources


def test_assembled_labels_take_fold0_from_the_author_only(tmp_path):
    """Plan Section 13, 2026-11-20: development rows are model labels, fold-0 rows author labels, and the model's
    fold-0 labels (here deliberately wrong) are never returned."""
    from bo.models import label_sources as ls

    inputs = make_fixture(tmp_path, n_sites=40, n_unsure=0, model_on_fold0="inverted")
    sp = inputs.splits
    f0 = set(sp.loc[sp["fold"] == design.TEST_FOLD, "queue_id"])
    truth = make_fixture(tmp_path / "clean", n_sites=40, n_unsure=0)
    for t in phase4.TRACKS:
        lab = ls.assemble(inputs.labels_dir, sp, t)
        a = lab[lab["site_id"].isin(f0)]
        assert len(a) and (a["labeller_id"] == AUTHOR).all() and (a["label_source"] == "author").all()
        assert (lab.loc[~lab["site_id"].isin(f0), "labeller_id"] == ls.MODEL_LABELLER).all()
        ref = ls.assemble(truth.labels_dir, truth.splits, t).set_index("site_id")
        assert (a.set_index("site_id")["site_class"] == ref.loc[a["site_id"], "site_class"]).all()
    with pytest.raises(LeakageError):
        ls.assert_sources(lab.assign(labeller_id=ls.MODEL_LABELLER), sp, AUTHOR)


@pytest.mark.slow
def test_model_fold0_labels_never_reach_a_fit_threshold_or_freeze(tmp_path):
    """Two stores that differ only in wrong model labels on fold 0 give identical freeze components, thresholds
    and fold-0 metrics."""
    st = {"sensitivities": False, "detector_grid": None, "variants": {"single_month": ((), ("mean",))}}
    out = {}
    for name, extra in (("clean", None), ("poisoned", "inverted")):
        root = tmp_path / name
        inputs = make_fixture(root, n_sites=160, n_unsure=0, model_on_fold0=extra)
        with threadpool_limits(limits=2):
            res = phase4.run(inputs, root / "out", _settings(root, **st))
        comps = json.loads((root / "model_freeze.json").read_text())["components"]
        out[name] = (res, {k: v["config_hash"] for k, v in comps.items()})
    (ra, ca), (rb, cb) = out["clean"], out["poisoned"]
    assert ca == cb
    pd.testing.assert_frame_equal(ra["thresholds"], rb["thresholds"])
    ma, mb = (r["metrics_strata"] for r in (ra, rb))
    pd.testing.assert_frame_equal(ma.reset_index(drop=True), mb.reset_index(drop=True))
    assert set(ma.loc[ma["set"].str.startswith("fold0"), "truth_source"]) == {"author labels (evaluation truth)"}
    assert set(ma.loc[~ma["set"].str.startswith("fold0"), "truth_source"]) == {
        "model labels (ai_v3): training targets, not evaluation truth"}


def test_high_confidence_training_sensitivity_runs_in_the_single_run(dry):
    _, root, _, res = dry
    th_ = res["thresholds"]
    assert set(th_.loc[th_["sensitivity"] == "train_high_confidence", "track"]) == set(phase4.TRACKS)
    comps = json.loads((root / "model_freeze.json").read_text())["components"]
    assert any(k.endswith("__train_high_confidence") for k in comps)
    assert "train_high_confidence" in set(res["sensitivity_h1"]["sensitivity"])
    assert "train_high_confidence" in set(res["timeline_errors_summary"]["sensitivity"])
    reg = sensitivities.register_table()
    assert (reg.loc[reg["variant"] == "train_high_confidence", "handling"] == sensitivities.IN_RUN).all()



# ---------------------------------------------------------------------------------------------------- blank DOP chips


def _blank_dop_fixture(tmp_path):
    """Fixture plus one fold-0 and one development item whose DOP chip is declared unusable (blank), both with
    pass-2 rows in the store, and a second model labeller writing a pass-2 row on the fold-0 one."""
    inputs = make_fixture(tmp_path, n_sites=40, n_unsure=0)
    sp, img = inputs.splits, set(inputs.dop_images["site_id"])
    f0 = sp.loc[sp["fold"] == design.TEST_FOLD, "queue_id"]
    dev = sp.loc[sp["fold"] != design.TEST_FOLD, "queue_id"]
    blank = {next(q for q in f0 if q in img), next(q for q in dev if q in img)}
    return replace(inputs, dop_usable=lambda q: q in img and q not in blank), blank


def test_gate_needs_pass2_only_where_the_dop_chip_is_usable(tmp_path):
    from bo.models import label_sources as ls

    inputs, blank = _blank_dop_fixture(tmp_path)
    usable, unusable = phase4.dop_usability(inputs)
    assert blank <= unusable and not blank & usable
    no_pass2 = tmp_path / "np"  # same answers, but no pass 2 for the blank items
    rows = pd.read_csv(inputs.labels_dir / "labels.csv", dtype=str)
    no_pass2.mkdir()
    rows[~((rows["record_type"] == "dop_review") & rows["queue_id"].isin(blank))].to_csv(
        no_pass2 / "labels.csv", index=False)
    assert ls.check_gate(no_pass2, inputs.splits, usable)
    with pytest.raises(ls.LabelGateError, match="with a DOP chip lack pass 2"):
        ls.check_gate(no_pass2, inputs.splits, usable | blank)


def test_pass2_rows_of_unusable_chips_are_ignored_and_counted(tmp_path):
    from bo.models import label_sources as ls

    inputs, blank = _blank_dop_fixture(tmp_path)
    f0_blank = next(q for q in blank if q in set(inputs.splits.loc[inputs.splits["fold"] == 0, "queue_id"]))
    lid = pd.read_csv(inputs.labels_dir / "labels.csv", dtype=str).query(
        "queue_id == @f0_blank and record_type == 'label'")["label_id"].iloc[0]
    assert lid
    mlid = append_label(queue_id=f0_blank, site_class="none", labeller_id="ai_v2", directory=inputs.labels_dir,
                        stratum="r", confidence=3, label_source="model")  # another model labeller, as in the store
    append_dop_review(pass1_label_id=mlid, queue_id=f0_blank, labeller_id="ai_v2", site_class="none", confidence=3,
                      dop_identity="contradicts", dop_footprint="matches", directory=inputs.labels_dir,
                      label_source="model")
    _, unusable = phase4.dop_usability(inputs)
    before = ls.assemble(inputs.labels_dir, inputs.splits, "B").set_index("site_id")
    after = ls.assemble(inputs.labels_dir, inputs.splits, "B", unusable_dop=unusable).set_index("site_id")
    assert (before.loc[list(blank), "label_pass_used"] == "post_dop").all()
    assert (after.loc[list(blank), "label_pass_used"] == "pre_dop").all()  # pass-1 fallback, flagged
    assert (after.loc[list(blank), "dop_identity"] == "").all()
    others = [q for q in after.index if q not in blank]
    pd.testing.assert_frame_equal(before.loc[others], after.loc[others])
    rep = phase4.trackb_fallback(after.reset_index(), unusable, inputs.labels_dir, inputs.splits).set_index("items")
    assert rep.loc["fold0", "n_pass2_rows_ignored_unusable_dop"] == 1
    assert rep.loc["development", "n_pass2_rows_ignored_unusable_dop"] == 1
    assert (rep["n_pass1_fallback_no_usable_dop"] >= rep["n_pass2_rows_ignored_unusable_dop"]).all()
    # Track A targets never read pass 2; only the DOP answers carried as evaluation metadata drop out
    a0 = ls.assemble(inputs.labels_dir, inputs.splits, "A")
    a1 = ls.assemble(inputs.labels_dir, inputs.splits, "A", unusable_dop=unusable)
    meta = ["dop_identity", "dop_footprint"]
    pd.testing.assert_frame_equal(a0.drop(columns=meta), a1.drop(columns=meta))
    assert (a1.set_index("site_id").loc[list(blank), "dop_identity"] == "").all()


def test_join_predicts_every_fold_site_and_still_guards_folds():
    """Rehearsal 2026-12-03: an item labelled "unsure" has no target rows and is absent from the
    target-restricted splits; the join drops its feature rows instead of refusing. A site with targets but no
    fold still raises."""
    feats = pd.DataFrame({"site_id": ["S1", "S1", "S2", "S3"], "month": ["2024-01", "2024-02", "2024-01", "2024-01"]})
    targets = pd.DataFrame({"site_id": ["S1", "S1"], "month": ["2024-01", "2024-02"], "technology": "pv", "y": [0, 1]})
    splits = pd.DataFrame({"queue_id": ["S1"], "site_id": [None], "cluster_id": [1], "block_id": ["B1"], "fold": [1],
                           "role": ["development"]})
    out = phase4._join(feats, targets, splits)
    assert set(out["site_id"]) == {"S1"} and len(out) == 4  # two months x two technologies
    assert out["y"].notna().sum() == 2 and out.loc[out["technology"] == "battery", "y"].isna().all()
    # a site of the fold table without any label still gets prediction rows, with y unknown
    sp2 = pd.concat([splits, splits.assign(queue_id="S2", cluster_id=2, block_id="B2")], ignore_index=True)
    out2 = phase4._join(feats, targets, sp2)
    assert set(out2["site_id"]) == {"S1", "S2"} and out2.loc[out2["site_id"] == "S2", "y"].isna().all()
    with pytest.raises(LeakageError):
        phase4._join(feats, targets.assign(site_id=["S2", "S2"]), splits)


def test_assemble_with_the_earlier_model_labeller_keeps_author_fold0(tmp_path):
    """Plan Section 13, 2026-12-03 (c): the sensitivity takes development labels from another model labeller;
    fold-0 rows stay the author's, and the source check names the labeller it was given."""
    from bo.models import label_sources as ls

    splits = pd.DataFrame({"queue_id": ["Q0", "Q1", "Q2"], "block_id": ["a", "b", "c"], "fold": [0, 1, 2]})
    d = tmp_path / "l"
    ev = {"pv_clear_month": "2024-01", "pv_struct_month": "2024-03", "pv_complete_month": "2024-06"}
    append_label(queue_id="Q0", site_class="PV", events=ev, labeller_id="me", directory=d, stratum="r", confidence=3)
    for who, cls in (("new_model", "PV"), ("old_model", "none")):
        for q in ("Q1", "Q2"):
            append_label(queue_id=q, site_class=cls, events=ev if cls == "PV" else None, labeller_id=who,
                         directory=d, stratum="r", confidence=3, label_source="model")
    lab = ls.assemble(d, splits, "A", "me", model_labeller="old_model")
    by = lab.set_index("site_id")
    assert by.loc["Q0", "labeller_id"] == "me" and by.loc["Q0", "site_class"] == "PV"
    assert (by.loc[["Q1", "Q2"], "labeller_id"] == "old_model").all()
    assert (by.loc[["Q1", "Q2"], "site_class"] == "none").all()
    with pytest.raises(LeakageError):
        ls.assert_sources(lab, splits, "me", model="new_model")


def test_sensitivity_labeller_is_skipped_while_it_equals_the_primary(monkeypatch):
    """No ai_v2 sensitivity variant while MODEL_LABELLER is still ai_v2; one per technology once it differs."""
    from bo.models import label_sources as ls

    assert ls.SENSITIVITY_MODEL_LABELLER == "ai_v2"
    src = inspect.getsource(phase4.sensitivity_variants)
    assert "SENSITIVITY_MODEL_LABELLER" in src and "train_{prev}" in src
