"""Tests for the PV-track fold-0 runner (src/bo/dl/pv_fold0.py): refusal paths, the one-shot log, the fold-0 guard of
the dry run, the 17.1, 17.4 and DV-PV1f building blocks against the frozen development tables, the 17.3 / 17.5 stop
rules and Holm wording, and the dry-run path end to end on synthetic data. No test reads fold-0 imagery, fold-0
labels or registry dates of fold-0 sites."""

import json

import numpy as np
import pandas as pd
import pytest

from bo import paths
from bo.dl import d8r, pv
from bo.dl import pv_fold0 as f0
from bo.models.guards import LeakageError

needs_freeze = pytest.mark.skipif(not (pv.FREEZE.exists() and pv.MANIFEST.exists()),
                                  reason="no PV freeze record or manifest")


def _boom(*a, **k):
    raise AssertionError("a fold-0 reader was called")


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """Real-mode paths redirected to a temporary directory; every fold-0 and training loader refuses."""
    monkeypatch.setattr(f0, "LOG", tmp_path / "fold0_runs.csv")
    monkeypatch.setattr(f0, "REAL_OUT", tmp_path / "out")
    monkeypatch.setattr(f0, "REAL_PRIVATE", tmp_path / "private")
    monkeypatch.setattr(f0, "REAL_CKPT", tmp_path / "ckpt")
    monkeypatch.setattr(f0, "SAMPLE_MANIFEST", tmp_path / "sample_manifest.json")
    monkeypatch.setattr(pv, "FOLD0_SAMPLE", tmp_path / "pv_fold0_sample.parquet")
    for name in ("load_eval", "load_queue_arrays", "read_fold0_sample", "author_labels", "load_sample_arrays",
                 "registry_dates"):
        monkeypatch.setattr(f0, name, _boom)
    monkeypatch.setattr(f0, "load_training", lambda m: (_ for _ in ()).throw(AssertionError("training started")))
    return tmp_path


def _real(tmp: "Path"):  # noqa: F821
    m = f0.real_mode()
    m.out, m.private, m.ckpt, m.log = tmp / "out", tmp / "private", tmp / "ckpt", tmp / "fold0_runs.csv"
    return m


# ------------------------------------------------------------------------------------------ refusals


@needs_freeze
def test_refuses_without_author_go(isolated):
    with pytest.raises(f0.Refused, match="author-go"):
        f0.run(_real(isolated), author_go=False)
    log = f0.read_log(isolated / "fold0_runs.csv")
    assert list(log["event"]) == ["refused"] and log["attempt_id"].iloc[0].startswith("pv-")
    assert f0.blocking_rows(isolated / "fold0_runs.csv").empty  # a refusal does not consume the one shot


@needs_freeze
def test_refuses_without_secondary_sample(isolated):
    with pytest.raises(f0.Refused, match="not drawn"):
        f0.run(_real(isolated), author_go=True)


@needs_freeze
def test_refuses_without_sample_manifest_and_on_missing_shard(isolated, monkeypatch):
    pd.DataFrame({"id": ["way_x1"]}).to_parquet(pv.FOLD0_SAMPLE)
    with pytest.raises(f0.Refused, match="manifest"):
        f0.run(_real(isolated), author_go=True)
    shard = isolated / "pv_way_x1.npz"
    shard.write_bytes(b"shard")
    monkeypatch.setattr(pv, "shard_path", lambda r: isolated / f"{r['pv_id']}.npz")
    rec = f0.write_sample_manifest(author_go=True)
    assert rec["n_sites"] == 1 and rec["n_missing"] == 0
    assert f0.check_sample_manifest()["n_sites"] == 1
    shard.write_bytes(b"changed")
    with pytest.raises(f0.Refused, match="missing or changed"):
        f0.check_sample_manifest()


@needs_freeze
def test_sample_manifest_needs_go_and_all_shards(isolated, monkeypatch):
    with pytest.raises(f0.Refused, match="author"):
        f0.write_sample_manifest(author_go=False)
    pd.DataFrame({"id": ["way_a", "way_b"]}).to_parquet(pv.FOLD0_SAMPLE)
    monkeypatch.setattr(pv, "shard_path", lambda r: isolated / f"{r['pv_id']}.npz")
    (isolated / "pv_way_a.npz").write_bytes(b"x")
    with pytest.raises(f0.Refused, match="1 of 2"):
        f0.write_sample_manifest(author_go=True)
    assert not f0.SAMPLE_MANIFEST.exists()


@needs_freeze
def test_one_shot_refusal_and_other_tracks_do_not_block(isolated):
    log = isolated / "fold0_runs.csv"
    f0.append_log("completed", "d8r-abc", "D8r run", log)
    assert f0.blocking_rows(log).empty
    f0.append_log("started", "pv-earlier", "a prior PV attempt", log)
    with pytest.raises(f0.Refused, match="one-shot"):
        f0.run(_real(isolated), author_go=True)
    assert list(f0.read_log(log)["event"]) == ["completed", "started", "refused"]


@needs_freeze
def test_recovery_only_before_scoring(isolated):
    log = isolated / "fold0_runs.csv"
    f0.append_log("started", "pv-x", "", log)
    f0.append_log("failed", "pv-x", "crash in training", log)
    assert not f0.blocking_rows(log).empty
    f0.recover("training crashed before fold 0", log, isolated / "ckpt")
    assert f0.blocking_rows(log).empty
    f0.append_log("fold0_scoring", "pv-y", "scored", log)
    with pytest.raises(f0.Refused, match="already scored"):
        f0.recover("again", log, isolated / "ckpt")


@needs_freeze
def test_artefacts_block_but_requirements_file_does_not(isolated):
    m = _real(isolated)
    m.out.mkdir(parents=True)
    (m.out / f0.REQUIREMENTS_FILE).write_text("item,value\n")
    assert f0.real_artefacts(m) == []
    (m.out / "pv_fold0_meta.json").write_text("{}")
    assert f0.real_artefacts(m)


@needs_freeze
def test_dry_run_refuses_results_dir_and_author_go(isolated):
    with pytest.raises(f0.Refused):
        f0.run(f0.dry_mode(isolated / "dry"), author_go=True)
    m = f0.dry_mode(isolated / "dry2")
    m.out = paths.RESULTS / "dl"
    with pytest.raises(f0.Refused, match="results"):
        f0.run(m)


@needs_freeze
def test_real_run_refuses_reduced_config(isolated, monkeypatch):
    monkeypatch.setattr(f0, "check_sample_manifest", lambda: {"n_sites": 1})
    with pytest.raises(f0.Refused, match="frozen 17.5 configuration"):
        f0.run(_real(isolated), author_go=True, cfg=f0.quick_config())


def test_pins_match_current_files():
    assert f0.sha256_file(f0.PROTOCOL) == f0.PROTOCOL_SHA_PINNED
    rows = f0.governing_rows()
    # DV-PV1, DV-PV1b to DV-PV1f, three 2026-12-13 rows, one 2026-12-15 row (reading (14))
    assert len(rows) == len(f0.GOVERNING_ROWS_PINNED) == 10
    assert sum("**DV-PV1" in r for r in rows) == 6
    assert sum("(PV fold-0 run)" in r.split("|")[2] for r in rows) == 4
    assert f0.check_pins("test")["governing_rows_n"] == 10


def _row(text, needle):
    return next(r for r in f0.governing_rows(text) if needle in r)


@pytest.mark.parametrize("needle", ["**Before the PV fold-0 run: how 17.5 is applied",
                                    "**Amendment to the readings row above",
                                    "**Second amendment after the re-review", "**DV-PV1f:",
                                    "**Third amendment: effect of a Task B timing stop"])
def test_editing_a_governing_row_refuses(needle):
    text = pv.PLAN.read_text()
    row = _row(text, needle)
    changed = text.replace(row, row.replace(" | ", " |  ", 1).replace("(1)", "(1 edited)").replace(
        "(7)", "(7 edited)").replace("300 m", "301 m"), 1)
    assert changed != text
    with pytest.raises(f0.Refused, match="govern the PV fold-0 run changed"):
        f0.check_pins("test", changed)
    with pytest.raises(f0.Refused, match="govern"):  # removing the row refuses too
        f0.check_pins("test", text.replace(row + "\n", "", 1))


def test_later_unrelated_row_does_not_break_the_pin():
    text = pv.PLAN.read_text()
    last = f0.governing_rows(text)[-1]
    extra = "| 2027-01-05 | 12.3 (Track B) | **An unrelated later decision.** | Review | none |"
    assert f0.check_pins("test", text.replace(last, last + "\n" + extra, 1))["governing_rows_n"] == 10
    governed = "| 2027-01-05 | 17.5 (PV fold-0 run) | **A later governing row.** | Review | none |"
    with pytest.raises(f0.Refused):  # a new row that governs the run must be pinned by a deviation entry
        f0.check_pins("test", text.replace(last, last + "\n" + governed, 1))


@needs_freeze
def test_cli_refuses_without_go_and_quick_real(isolated):
    with pytest.raises(SystemExit) as e:
        f0.main(["run"])
    assert e.value.code == 2
    with pytest.raises(SystemExit) as e:
        f0.main(["run", "--quick"])
    assert e.value.code == 2


def test_log_is_append_only(tmp_path):
    log = tmp_path / "log.csv"
    f0.append_log("refused", "pv-a", "first, with a comma", log)
    before = log.read_bytes()
    f0.append_log("refused", "pv-b", "second", log)
    assert log.read_bytes().startswith(before)
    assert list(f0.read_log(log)["note"]) == ["first, with a comma", "second"]


def _withheld(m, attempt="pv-abc123"):
    (m.private / f0.WITHHELD).mkdir(parents=True)
    m.out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"a": [1], "quantity_type": ["detected"]}).to_csv(m.private / f0.WITHHELD / "pv_fold0_x.csv",
                                                                   index=False)
    pd.DataFrame({"reading": ["lead_L_R"], "result": ["supported"], "quantity_type": ["detected"]}).to_csv(
        m.private / f0.WITHHELD / "pv_fold0_primary_readings.csv", index=False)
    (m.private / "pv_fold0_meta_full.json").write_text(json.dumps({"flags": [], "n_sites": {"p": 3}}))
    (m.out / "pv_fold0_meta.json").write_text(json.dumps({"attempt_id": attempt}))


def test_release_needs_go_audit_in_reviews_and_attempt_id(tmp_path):
    m = _real(tmp_path)
    _withheld(m)
    with pytest.raises(f0.Refused, match="author-go"):
        f0.release(tmp_path / "audit.md", False, m)
    with pytest.raises(f0.Refused, match="audit"):
        f0.release(tmp_path / "audit.md", True, m)
    (tmp_path / "audit.md").write_text("pv-abc123: no leakage found")
    with pytest.raises(f0.Refused, match="docs/reviews"):  # review F-m4
        f0.release(tmp_path / "audit.md", True, m)
    d = f0.dry_mode(tmp_path / "dry")
    _withheld(d)
    (tmp_path / "audit2.md").write_text("no leakage found")
    with pytest.raises(f0.Refused, match="does not name the attempt"):
        f0.release(tmp_path / "audit2.md", True, d)
    out = f0.release(tmp_path / "audit.md", True, d)
    assert any("released after the leakage audit" in pd.read_csv(o)["quantity_type"].iloc[0] for o in out)
    meta = json.loads((d.out / "pv_fold0_meta.json").read_text())
    assert meta["readings"] == {"lead_L_R": "supported"} and meta["n_sites"] == {"p": 3}
    log = f0.read_log(d.log)
    assert log["note"].iloc[-1].startswith("completed: release after the leakage audit audit.md")


def test_dry_run_dir_inside_repository_refused_without_writing(tmp_path):
    m = f0.dry_mode(paths.DOCS / "pv_fold0_dry_should_not_exist")
    with pytest.raises(f0.Refused, match="outside the repository"):
        f0.run(m)
    assert not m.out.exists()
    f0.check_dry_location(f0.dry_mode(tmp_path / "ok"))


def test_dry_rehearsal_rows_reach_the_shared_log(tmp_path):
    shared = tmp_path / "shared.csv"
    m = f0.dry_mode(tmp_path / "dry", shared_log=shared)
    f0._event(m, "started", "pv-r1", "x")
    f0._event(m, "freeze_written", "pv-r1", "y")
    log = f0.read_log(shared)
    assert list(log["event"]) == ["rehearsal"] and f0.blocking_rows(shared).empty


def test_failure_after_scoring_logs_type_only(tmp_path):
    m = f0.dry_mode(tmp_path / "dry")
    f0._event(m, "fold0_scoring", "pv-f1", "scored")
    note = f0.safe_note(m, "pv-f1", ValueError("site q-0001 value 0.93"))
    assert "q-0001" not in note and note.startswith("ValueError")
    assert "q-0001" in (m.private / "failure_pv-f1.txt").read_text()
    assert "q-9" in f0.safe_note(m, "pv-other", ValueError("q-9"))  # before scoring: the full message


# ------------------------------------------------------------------------------------------ fold-0 guard


def test_assert_may_read_guards_fold0(tmp_path):
    dry = f0.dry_mode(tmp_path)
    with pytest.raises(LeakageError):
        f0.assert_may_read(dry, 0)
    with pytest.raises(LeakageError):
        f0.assert_may_read(dry, 3)  # only the stand-in fold
    f0.assert_may_read(dry, 4)
    with pytest.raises(LeakageError):
        f0.assert_may_read(f0.real_mode(), 4)
    with pytest.raises(LeakageError):
        f0.read_fold0_sample(dry)


def test_dry_run_labels_never_call_author_labels(tmp_path, monkeypatch):
    monkeypatch.setattr(f0, "author_labels", _boom)
    from bo.dl import d9

    monkeypatch.setattr(d9, "dev_labels", lambda lid: pd.DataFrame({"queue_id": ["q1", "q2"], "labeller_id": lid}))
    lab = f0.eval_labels(f0.dry_mode(tmp_path), ["q1"])
    assert list(lab.queue_id) == ["q1"] and set(lab.labeller_id) == {d9.LABELLER}


@needs_freeze
def test_eval_queue_frame_dry_reads_standin_fold_only(tmp_path):
    t = f0.eval_queue_frame(f0.dry_mode(tmp_path))
    assert len(t) and set(t["fold"]) == {4} and (t["role"] == "development").all()


@needs_freeze
@pytest.mark.slow
def test_load_eval_dry_reads_no_fold0_site(tmp_path, monkeypatch):
    """The real loaders in dry mode: every array read and every label belongs to the stand-in fold."""
    from bo.dl.data import site_table

    f0ids = set(site_table().query("fold == 0").queue_id)
    seen = {}
    real_arrays = f0.load_queue_arrays

    def spy(mode, ids, months):
        seen["ids"] = list(ids)
        return real_arrays(mode, ids, months)

    monkeypatch.setattr(f0, "load_queue_arrays", spy)
    monkeypatch.setattr(f0, "author_labels", _boom)
    monkeypatch.setattr(f0, "read_fold0_sample", _boom)
    from bo.dl.d9 import month_axis  # noqa: F401
    from bo.dl.train import load_dev

    months = load_dev()[3]
    ev = f0.load_eval(f0.dry_mode(tmp_path), months)
    assert not (set(seen["ids"]) & f0ids) and not (set(ev.table.pv_id) & f0ids)
    pv.assert_dev_only(ev.table)
    assert set(ev.table.fold) == {4} and set(ev.table.population) == set(f0.POPULATIONS)


# ---------------------------------------------------------------------- 17.1, 17.4, DV-PV1f building blocks


@needs_freeze
def test_taskb_targets_from_matches_frozen_dev_targets():
    from bo.dl.d9 import LABELLER, dev_labels

    got = f0.taskb_targets_from(dev_labels(LABELLER)).sort_values(["pv_id", "event"]).reset_index(drop=True)
    ref = pd.read_parquet(pv.TASKB_TARGETS_FILE).sort_values(["pv_id", "event"]).reset_index(drop=True)
    pd.testing.assert_frame_equal(got, ref[got.columns], check_dtype=False)


@needs_freeze
def test_queue_targets_match_frozen_targets_on_standin_fold(tmp_path):
    from bo.dl.d9 import LABELLER, dev_labels, month_axis

    qf = f0.eval_queue_frame(f0.dry_mode(tmp_path))
    lab = dev_labels(LABELLER)
    got = f0.queue_targets(qf, lab[lab.queue_id.isin(qf.queue_id)], month_axis()).set_index("pv_id")
    ref = pv.frozen_targets().set_index("pv_id").loc[got.index]
    for c in ("target", "target_pure", "target_label_conflict_flip"):
        assert got[c].fillna(-9).equals(ref[c].fillna(-9)), c
    assert got.label_rule.equals(ref.label_rule)


def test_lead_references_dv_pv1f():
    from bo.dl.pool_ee import to_3035

    lon0, lat0 = 11.0, 50.0
    dlat = 1 / 111_320.0  # metres to degrees of latitude
    reg = pd.DataFrame({"site_id": ["g100", "g250", "g290", "far"],
                        "lon": [lon0] * 4, "lat": [lat0 + 100 * dlat, lat0 - 250 * dlat, lat0 + 290 * dlat,
                                                   lat0 + 900 * dlat]})
    t = pd.DataFrame({"pv_id": ["bat", "bat_none", "gpv", "s1", "neg"], "source": ["queue", "queue", "queue",
                                                                                   "pv_ee", "queue"],
                      "lon": [lon0, lon0 + 1, lon0, 12.0, lon0], "lat": [lat0, lat0, lat0, 51.0, lat0],
                      "queue_technology": ["battery", "battery", "ground_pv", None, None],
                      "registry_ref": ["r_bat", "r_bat2", "own", "way_1", None],
                      "lead_pop": [True, True, True, True, False]})
    x, y = to_3035(t.lon, t.lat)
    t["x"], t["y"] = x, y
    osm = pd.DataFrame({"osm_id": ["way_1", "way_1"], "site_id": ["m2", "m1"]})
    out = f0.lead_references(t, reg, osm).set_index("pv_id")
    refs = out.lead_refs.map(json.loads)
    assert refs["bat"] == ["g100"] and not out.at["bat", "no_ground_pv_reference"]  # nearest within 300 m
    assert refs["bat_none"] == [] and out.at["bat_none", "no_ground_pv_reference"]  # none: excluded and counted
    assert refs["gpv"] == ["g100", "g250", "g290", "own"]  # own site plus every unit within 300 m (17.4)
    assert refs["s1"] == ["m1", "m2"] and refs["neg"] == []


def test_lead_frame_drops_and_counts_no_reference():
    base = pd.DataFrame({"pv_id": ["a", "b"], "lead_pop": [True, True], "no_ground_pv_reference": [False, True],
                         "lead_refs": ['["r1"]', "[]"], "source": "queue", "block_id": "B", "cap_class": None,
                         "registry_sampled": True, "selected_operational": False})
    det = pd.DataFrame({"pv_id": ["a", "b"], "arm": "sc", "tau": 0.5, "status": "detected", "month_index": 30.0})
    dates = pd.DataFrame({"site_id": ["r1"], "net_kw": [1000.0], "reg_status": ["In Betrieb"],
                          "reg_registration_date_first": ["2020-01-10"], "reg_commissioning_date_first": ["2020-03-01"]})
    base["x"], base["y"] = [0.0, 10_000.0], [0.0, 0.0]
    t, n, nc = f0.lead_frame(base, det, dates, "sc", 0.5)
    assert n == 1 and nc == 0 and list(t.pv_id) == ["a"] and np.isfinite(t.r.iloc[0])


def test_duplicated_park_collapses_onto_the_queue_row():
    """Reading (7): a PV1-sample polygon of the same park as a queue site (within 300 m, or sharing a registry
    reference) is one lead row; the queue row is kept and the collapse is counted."""
    base = pd.DataFrame({"pv_id": ["q1", "s_near", "s_ref", "s_far", "s_far2"],
                         "source": ["queue", "pv_ee", "pv_ee", "pv_ee", "pv_ee"],
                         "population": [f0.POP_PRIMARY] + [f0.POP_SECONDARY] * 4,
                         "x": [0.0, 250.0, 5_000.0, 20_000.0, 40_000.0], "y": 0.0,
                         "lead_refs": ['["r1"]', '["r9"]', '["r1", "r5"]', '["r7"]', '["r8"]'],
                         "lead_pop": True, "no_ground_pv_reference": False, "block_id": "B", "cap_class": None,
                         "registry_sampled": True, "selected_operational": False})
    det = pd.DataFrame({"pv_id": base.pv_id, "arm": "sc", "tau": 0.5, "status": "detected", "month_index": 30.0})
    dates = pd.DataFrame({"site_id": ["r1", "r5", "r7", "r8", "r9"], "net_kw": 1000.0, "reg_status": "In Betrieb",
                          "reg_registration_date_first": "2020-01-10", "reg_commissioning_date_first": "2020-03-01"})
    t, n_noref, nc = f0.lead_frame(base, det, dates, "sc", 0.5)
    assert nc == 2 and n_noref == 0 and sorted(t.pv_id) == ["q1", "s_far", "s_far2"]
    t2, _, nc2 = f0.lead_frame(base[base.population == f0.POP_SECONDARY], det, dates, "sc", 0.5)
    assert nc2 == 0 and len(t2) == 4  # the sample stratum alone: s_near and s_ref are not linked to each other
    kept, n = f0.collapse_parks(base.iloc[[1, 2]])  # without the queue row: the lowest id is kept
    assert n == 0 and len(kept) == 2


def test_draw_cell_counts_match_draw_fold0_sample():
    from bo.dl.pool_ee import block_ids

    rng = np.random.default_rng(1)
    n = 400
    cand = pd.DataFrame({"id": [f"c{i:03d}" for i in range(n)], "x": rng.uniform(4.0e6, 4.3e6, n),
                         "y": rng.uniform(2.9e6, 3.2e6, n),
                         "label_class": rng.choice(["A", "N_lookalike", "N_random"], n),
                         "cap_class": rng.choice(["1-5 MW", "5-20 MW", "20-100 MW", ">=100 MW"], n),
                         "in_fold0_block": rng.random(n) < 0.9})
    b = block_ids(cand.x.to_numpy(), cand.y.to_numpy())
    bf = {k: (0 if i % 2 == 0 else 1) for i, k in enumerate(sorted(set(b)))}
    dev = rng.uniform([4.0e6, 2.9e6], [4.3e6, 3.2e6], size=(30, 2))
    sizes = {("A", "1-5 MW"): 7, ("A", ">=100 MW"): 40, ("N_lookalike", None): 9, ("N_random", None): 5}
    counts = f0.draw_cell_counts(cand, bf, dev, sizes=sizes)
    drawn = pv.draw_fold0_sample(cand, bf, dev, sizes=sizes)
    assert counts.n_to_draw.sum() == len(drawn)
    a100 = counts[(counts.label_class == "A") & (counts.cap_class == ">=100 MW")].iloc[0]
    assert a100.n_to_draw == a100.n_eligible < 40  # "all available where fewer"


# ------------------------------------------------------------------------------------ stop rules and Holm


def _pop_base(n_pos=20, n_conf=20, n_rand=10, n_blocks=8, source="pv_ee", seed=0):
    rng = np.random.default_rng(seed)
    n = n_pos + n_conf + n_rand
    target = np.r_[np.ones(n_pos), np.zeros(n_conf + n_rand)]
    ng = [""] * n_pos + [pv.NEG_LOOKALIKE] * n_conf + [pv.NEG_RANDOM] * n_rand
    cat = ["A"] * n_pos + ["N_lookalike"] * n_conf + ["N_random"] * n_rand
    return pd.DataFrame({"pv_id": [f"s{i}" for i in range(n)], "source": source, "block_id": [f"B{i % n_blocks}"
                                                                                               for i in range(n)],
                         "target": target, "target_pure": target, "target_label_conflict_flip": target,
                         "neg_group": ng, "category": cat, "reg_osm_positive": target == 1,
                         "reg_osm_target": np.where(target == 1, 1.0, 0.0),
                         "cap_class": np.where(target == 1, rng.choice(["1-5 MW", "5-20 MW"], n), None),
                         "label_rule": "x"}), rng


def _runs(base, rng, arms, perfect=(), k=2):
    out = {}
    y = base.target.to_numpy()
    for a in arms:
        if a in perfect:
            out[a] = [pd.Series(np.where(y == 1, 0.9 + 0.05 * rng.random(len(y)), 0.1 * rng.random(len(y))),
                                index=base.pv_id) for _ in range(k)]
        else:
            out[a] = [pd.Series(np.clip(0.5 * y + 0.5 * rng.random(len(y)), 0, 1), index=base.pv_id)
                      for _ in range(k)]
    return out


def _cfg():
    return f0.RunConfig(n_boot=60, n_boot_primary=60, mc_repeats=2, n_boot_lead=20)


def test_stop_rules_fire_on_perfect_scores_per_population():
    base, rng = _pop_base(n_pos=24)
    base["cap_class"] = np.where(base.target == 1, "1-5 MW", None)
    runs = _runs(base, rng, ("sc", "gbt", "pt", "gb_mask", "gb_cues"), perfect=("sc", "pt"))
    res = f0.evaluate_population(f0.POP_SECONDARY, base, runs, 0.001, _cfg())
    fired = {(s["rule"].split(" (")[0], s["arm"]) for s in res["stops"] if s["fired"]}
    assert ("run-mean average precision >= 0.99", "sc") in fired
    assert ("macro F1 >= 0.95 at 0.5, highest single run", "sc") in fired
    assert ("recall 1.0 in the 1-5 MW class", "sc") in fired
    assert all(s["population"] == f0.POP_SECONDARY for s in res["stops"])


def test_cue_and_delta_rules():
    base, rng = _pop_base()
    runs = _runs(base, rng, ("sc", "gbt", "gb_mask", "gb_cues"), perfect=("gb_cues",))
    res = f0.evaluate_population(f0.POP_PRIMARY, base, runs, 0.001, _cfg())
    by_rule = {(s["rule"].split(" (")[0], s["arm"]): s for s in res["stops"]}
    assert by_rule[("gb_cues within 0.05 of SC in the primary metric", "gb_cues")]["fired"]
    runs = _runs(base, rng, ("sc", "gbt"), perfect=("sc",))
    runs["gbt"] = [pd.Series(rng.random(len(base)), index=base.pv_id) for _ in range(2)]
    res = f0.evaluate_population(f0.POP_PRIMARY, base, runs, 0.001, _cfg())
    d = next(s for s in res["stops"] if s["rule"].startswith("|SC minus GBt| >= 0.25"))
    assert d["fired"] and d["value"] >= 0.25


def test_inert_rules_below_ten():
    base, rng = _pop_base(n_pos=4, n_conf=4, n_rand=1, n_blocks=3)  # every Task A set below n 10
    runs = _runs(base, rng, ("sc", "gbt"), perfect=("sc",))
    res = f0.evaluate_population(f0.POP_PRIMARY, base, runs, 0.001, _cfg())
    f1 = [s for s in res["stops"] if s["rule"].startswith("macro F1")]
    assert f1 and all(s["status"].startswith("inert") and not s["fired"] for s in f1)
    ap = [s for s in res["stops"] if s["rule"].startswith("run-mean average precision") and s["arm"] == "sc"]
    assert ap[0]["fired"]  # the 17.3 AP rule has no minimum n
    row = next(r for r in res["rows"] if r.get("arm") == "sc" and r.get("population") == "primary_confuser_negatives")
    assert row["reading_exploratory"].startswith("not estimable")  # 17.3: points only below 10 sites or 5 blocks


def test_stop_thresholds_are_the_preregistered_values():
    assert pv.STOP_AP_QUEUE == 0.99 and pv.STOP_DELTA == 0.25 and pv.MEANINGFUL == 0.05
    assert pv.SOURCE_AUC_STOP == 0.90 and pv.LABEL_SELECTION_GAP == 0.20
    assert f0.STOP_F1 == 0.95 and f0.STOP_EXACT_SHARE == 0.90 and f0.MIN_N_STOP == 10
    assert pv.PRIMARY_READINGS == ("taskA_sc_works", "taskA_sc_minus_gbt", "lead_L_R", "lead_L_C")
    assert abs(pv.ADJ_LEVEL - 0.9875) < 1e-12


def _reading_inputs(p_works=0.01, p_con=0.004, mcse=0.001, p_lr=0.02, p_lc=0.03):
    s = pd.DataFrame([{"population_17_5": f0.POP_PRIMARY, "arm": "sc", "population": "primary_confuser_negatives",
                       "p_recall_le_060": p_works, "recall_at_fpr05": 0.85, "r05_block_hi_adj": 0.95}])
    c = pd.DataFrame([{"population_17_5": f0.POP_PRIMARY, "contrast": "sc_minus_gbt", "metric": "recall_at_fpr05",
                       "p_two_sided": p_con, "mcse_p": mcse, "delta": 0.07}])
    lead = pd.DataFrame([{"arm": "sc", "lead": w, "population": "primary_cohort", "p_median_le_0": p,
                          "median": 4.0, "median_hi_adj": 9.0, "p_le0_lo_adj": 0.1, "timing_gate": "gate met",
                          "tail_not_identified": False} for w, p in (("L_R", p_lr), ("L_C", p_lc))])
    return s, c, lead


def test_holm_family_of_four():
    s, c, lead = _reading_inputs()
    r = f0.primary_readings(s, c, lead, False, []).set_index("reading")
    assert list(r.index) == list(pv.PRIMARY_READINGS)
    raw = {"taskA_sc_works": 0.01, "taskA_sc_minus_gbt": 0.006, "lead_L_R": 0.02, "lead_L_C": 0.03}
    assert r.p_raw.to_dict() == pytest.approx(raw)
    # Holm: sorted 0.006, 0.01, 0.02, 0.03 -> 0.024, 0.03, 0.04, 0.04
    assert r.p_holm.to_dict() == pytest.approx({"taskA_sc_minus_gbt": 0.024, "taskA_sc_works": 0.03,
                                                "lead_L_R": 0.04, "lead_L_C": 0.04})
    assert r.at["taskA_sc_works", "result"] == "works"
    assert r.at["taskA_sc_minus_gbt", "result"] == "transformer better"
    assert r.at["lead_L_R", "result"] == "supported"


def test_holm_with_task_a_stop_sets_p_to_one():
    s, c, lead = _reading_inputs()
    r = f0.primary_readings(s, c, lead, True, ["x"]).set_index("reading")
    assert r.at["taskA_sc_works", "p_raw"] == 1.0 and r.at["taskA_sc_minus_gbt", "p_raw"] == 1.0
    assert r.at["taskA_sc_works", "result"] == f0.TASKA_NOT_READ == "not read (stop rule fired)"
    # leads: 0.02 x 4 = 0.08 and 0.03 x 3 = 0.09 -> not supported at 0.05 (conservative, DV-PV1 (c))
    assert r.at["lead_L_R", "p_holm"] == pytest.approx(0.08) and r.at["lead_L_R", "result"] == "inconclusive"


def test_timing_stop_makes_lead_readings_not_read():
    """Reading (14): a Task B timing stop sets both lead p-values to 1 in the Holm family and reads them as not read;
    Task A readings are those of the run without the timing stop."""
    s, c, lead = _reading_inputs()
    base = f0.primary_readings(s, c, lead, False, []).set_index("reading")
    r = f0.primary_readings(s, c, lead, False, [], timing_stopped=True).set_index("reading")
    for k in ("lead_L_R", "lead_L_C"):
        assert r.at[k, "p_raw"] == 1.0 and r.at[k, "p_holm"] == 1.0
        assert r.at[k, "result"] == f0.LEAD_NOT_READ == "not read (timing stop fired)"
    assert r.at["taskA_sc_works", "p_raw"] == base.at["taskA_sc_works", "p_raw"]
    assert r.at["taskA_sc_works", "result"] == base.at["taskA_sc_works", "result"] == "works"
    assert r.at["taskA_sc_minus_gbt", "result"] == base.at["taskA_sc_minus_gbt", "result"]
    # Holm with the leads at 1: 0.006 x 4 = 0.024, 0.01 x 3 = 0.03 (Task A p-values themselves unchanged)
    assert r.p_holm.to_dict()["taskA_sc_minus_gbt"] == pytest.approx(0.024)
    assert r.p_holm.to_dict()["taskA_sc_works"] == pytest.approx(0.03)
    # the tail branch is overridden too
    lead["tail_not_identified"] = True
    lead["median_given_le_max_bound"] = 3.0
    lead["p_bound_le_0"] = 0.001
    r = f0.primary_readings(s, c, lead, False, [], timing_stopped=True).set_index("reading")
    assert r.at["lead_L_R", "result"] == f0.LEAD_NOT_READ and r.at["lead_L_R", "p_raw"] == 1.0


def test_timing_stop_fired_reads_only_the_task_b_stop():
    det = pd.DataFrame({"pv_id": [f"p{i}" for i in range(12)], "arm": "sc", "tau": 0.5, "month_index": 30.0})
    tg = pd.DataFrame({"pv_id": [f"p{i}" for i in range(12)], "event": "struct", "a": 29.0, "b": 31.0})
    fired = f0.taskb_exact_stop(det, tg)
    assert fired["fired"] and f0.timing_stop_fired([fired])
    task_a = f0.stop_record("macro F1", f0.POP_PRIMARY, "sc", 20, True, True, 1.0, "pooled_negatives")
    assert not f0.timing_stop_fired([task_a])
    tg.loc[:3, ["a", "b"]] = 40.0
    assert not f0.timing_stop_fired([f0.taskb_exact_stop(det, tg), task_a])


def test_lead_reading_needs_gate():
    s, c, lead = _reading_inputs()
    lead["timing_gate"] = "signed median error 5.0 outside +-2 months"
    r = f0.primary_readings(s, c, lead, False, []).set_index("reading")
    assert r.at["lead_L_R", "result"] == "not read (timing gate failed)"


def test_tail_rule_governs_the_lead_reading():
    """Reading (8): DV-PV1e fired, the point median is >= 1 and would be supported, but the bound median is below 1:
    the reading is not "supported"; the Holm family uses the p of the bound."""
    s, c, lead = _reading_inputs()
    lead["tail_not_identified"] = True
    lead["median_given_le_max_bound"] = 0.6
    lead["p_bound_le_0"] = 0.001
    r = f0.primary_readings(s, c, lead, False, []).set_index("reading")
    assert r.at["lead_L_R", "p_raw"] == pytest.approx(0.001)
    assert r.at["lead_L_R", "result"] == f0.TAIL_NOT_IDENTIFIED == "inconclusive (tail not identified)"
    lead["median_given_le_max_bound"] = 3.0
    r = f0.primary_readings(s, c, lead, False, []).set_index("reading")
    assert r.at["lead_L_R", "result"] == "supported (bound, tail not identified)"
    lead["p_bound_le_0"] = 0.2  # adjusted lower bound of the bound median not above 0
    r = f0.primary_readings(s, c, lead, False, []).set_index("reading")
    assert r.at["lead_L_R", "result"] == f0.TAIL_NOT_IDENTIFIED
    lead["p_le0_lo_adj"] = 0.6  # evidence against stays on the identified P(L <= 0)
    lead["median_hi_adj"] = 50.0
    r = f0.primary_readings(s, c, lead, False, []).set_index("reading")
    assert r.at["lead_L_R", "result"] == "evidence against"
    assert f0.reading_lead_tail(3.0, 0.01, 0.1, False) == "not read (timing gate failed)"


def test_taskb_exact_stop():
    det = pd.DataFrame({"pv_id": [f"p{i}" for i in range(12)], "arm": "sc", "tau": 0.5, "status": "detected",
                        "month_index": 30.0})
    tg = pd.DataFrame({"pv_id": [f"p{i}" for i in range(12)], "event": "struct", "a": 29.0, "b": 31.0})
    assert f0.taskb_exact_stop(det, tg)["fired"]
    tg.loc[:3, ["a", "b"]] = 40.0
    assert not f0.taskb_exact_stop(det, tg)["fired"]
    assert not f0.taskb_exact_stop(det.iloc[:5], tg.iloc[:5])["fired"]  # n < 10: inert


def test_taskb_exact_stop_checks_pt_too():
    det = pd.DataFrame({"pv_id": [f"q{i}" for i in range(12)] * 2, "arm": ["sc"] * 12 + ["pt"] * 12, "tau": 0.5,
                        "month_index": [5.0] * 12 + [5.0] * 12})
    tg = pd.DataFrame({"pv_id": [f"q{i}" for i in range(12)], "event": "struct", "a": 5.0, "b": 5.0})
    rec = f0.taskb_exact_stop(det, tg, "pt")
    assert rec["arm"] == "pt" and rec["fired"]


def test_macro_f1_rule_on_every_task_a_set():
    base, rng = _pop_base(n_pos=24)
    runs = _runs(base, rng, ("sc", "gbt"), perfect=("sc",))
    res = f0.evaluate_population(f0.POP_PRIMARY, base, runs, 0.001, _cfg())
    f1 = [s for s in res["stops"] if s["rule"].startswith("macro F1") and s["arm"] == "sc"]
    sets = {s["task_a_set"] for s in f1}
    assert {"pooled_negatives", "primary_confuser_negatives"} <= sets
    assert all(s["fired"] for s in f1 if s["n"] >= 10)
    ap = [s for s in res["stops"] if s["rule"].startswith("run-mean average precision")]
    assert {s["task_a_set"] for s in ap} == {"primary_confuser_negatives"}


def test_registry_dates_refuse_before_detection_freeze(tmp_path):
    from bo.timeline.guard import CircularityError

    p = tmp_path / "det.parquet"
    with pytest.raises(CircularityError):
        f0.registry_dates(["x"], p, "0" * 64)
    pd.DataFrame({"a": [1]}).to_parquet(p)
    with pytest.raises(CircularityError):
        f0.registry_dates(["x"], p, "0" * 64)


def test_assert_disjoint():
    tr = pd.DataFrame({"pv_id": ["a"], "fold": [1], "block_id": ["B1"], "x": [0.0], "y": [0.0]})
    ev = pd.DataFrame({"pv_id": ["b"], "fold": [0], "block_id": ["B2"], "x": [5000.0], "y": [0.0]})
    f0.assert_disjoint(tr, ev, 0)
    with pytest.raises(LeakageError, match="2 km"):
        f0.assert_disjoint(tr, ev.assign(x=1500.0), 0)
    with pytest.raises(LeakageError, match="block"):
        f0.assert_disjoint(tr, ev.assign(block_id="B1"), 0)
    with pytest.raises(LeakageError):
        f0.assert_disjoint(tr, ev.assign(fold=4), 0)


# ----------------------------------------------------------------------------------- synthetic dry run

T, HW = 20, 16


def _months():
    """Two months per year, 2017 to 2026, so every yearly feature of the GB arms has data."""
    return np.array([f"{y}-{m:02d}" for y in range(2017, 2027) for m in (1, 7)])


def _synthetic_training(mode, n_per_block=4, blocks_per_fold=4, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for k in mode.train_folds:
        for b in range(blocks_per_fold):
            for i in range(n_per_block):
                src = ("queue", "pool", "pv_ee", "pv_ee")[i % 4]
                tgt = np.nan if (i == 1 and b == 0) else float(i % 2)
                rows.append({"pv_id": f"T{k}{b}{i}", "source": src, "fold": k, "block_id": f"TB{k}_{b}",
                             "x": 4.0e6 + 1.0e5 * k + 1.0e4 * b + 3000 * i, "y": 3.0e6, "target": tgt,
                             "label_rule": "x"})
    table = pd.DataFrame(rows)
    n = len(table)
    y = table.target.fillna(0).to_numpy()
    x = rng.normal(size=(n, T, 8, HW, HW)).astype(np.float16)
    x[:, :, 0] += (0.5 * y[:, None, None, None]).astype(np.float16)
    mask = np.ones((n, T, 2, HW, HW), np.uint8)
    return x, mask, table, _months()


def _synthetic_eval(mode, months, seed=1):
    from bo.dl.pool_ee import to_3035

    rng = np.random.default_rng(seed)
    nq, ns = 24, 24
    lon = 6.0 + 0.1 * np.arange(nq)
    lat = np.full(nq, 47.6)
    tech = np.array(["ground_pv", "battery", None, None] * (nq // 4), dtype=object)
    qf = pd.DataFrame({"queue_id": [f"Q{i}" for i in range(nq)], "lon": lon, "lat": lat, "osm_category": None,
                       "stratum": np.where(tech == "ground_pv", "positive_pv", "hard_negative"),
                       "fold": mode.eval_fold, "block_id": [f"QB{i % 6}" for i in range(nq)],
                       "reg_size_class": np.where(pd.notna(tech), "1-5 MW", None),
                       "site_id": [f"r{i}" for i in range(nq)], "technology": tech,
                       "reg_status": "In Betrieb", "reg_colocated": np.where(tech == "battery", True, None)})
    pos = np.isin(tech, ["ground_pv", "battery"])
    qt = pd.DataFrame({"pv_id": qf.queue_id, "target": pos.astype(float), "label_rule": "label",
                       "label_state": np.where(pos, "built", "absent"), "target_pure": pos.astype(float),
                       "target_label_conflict_flip": pos.astype(float)})
    sample = pd.DataFrame({"id": [f"way_{i}" for i in range(ns)], "lon": 7.0 + 0.1 * np.arange(ns),
                           "lat": np.full(ns, 48.4), "osm_category": None,
                           "label_class": np.array(["A", "A", "N_lookalike", "N_random"] * (ns // 4)),
                           "cap_class": np.array(["5-20 MW", "1-5 MW", None, None] * (ns // 4), dtype=object)})
    osm = pd.DataFrame({"osm_id": [f"way_{i}" for i in range(ns)], "site_id": [f"m{i}" for i in range(ns)]})
    t = f0.build_eval_table(qf, qt, sample, set(osm.site_id), mode.eval_fold)
    rx, ry = t.lon.to_numpy(), t.lat.to_numpy() + 0.001
    reg = pd.DataFrame({"site_id": [f"g{i}" for i in range(len(t))], "lon": rx, "lat": ry})
    t = f0.lead_references(t, reg, osm)
    n = len(t)
    yy = t.target.fillna(0).to_numpy()
    x = rng.normal(size=(n, T, 8, HW, HW)).astype(np.float16)
    x[:, :, 0] += (0.5 * yy[:, None, None, None]).astype(np.float16)
    mask = np.ones((n, T, 2, HW, HW), np.uint8)
    from bo.labelling.schema import month_index

    a = float(month_index(str(months[12])))
    tg = pd.DataFrame({"pv_id": [q for q, p in zip(qf.queue_id, pos, strict=True) if p][:10],
                       "event": "struct", "a": a, "b": a + 2})
    assert np.isfinite(to_3035(t.lon, t.lat)[0]).all()
    return f0.EvalSet(x, mask, t, tg, {})


def _synthetic_dates(site_ids, det_path, det_sha):
    assert det_path.exists() and f0.sha256_file(det_path) == det_sha  # detections frozen before any date
    ids = list(site_ids)
    rng = np.random.default_rng(5)
    reg = pd.to_datetime("2019-06-01") + pd.to_timedelta(rng.integers(0, 900, len(ids)), "D")
    return pd.DataFrame({"site_id": ids, "net_kw": 2000.0, "reg_status": "In Betrieb",
                         "reg_registration_date_first": reg.strftime("%Y-%m-%d"),
                         "reg_commissioning_date_first": (reg + pd.Timedelta(days=120)).strftime("%Y-%m-%d")})


def _synthetic_setup(tmp_path, monkeypatch):
    monkeypatch.setattr(f0, "LOG", tmp_path / "real_log.csv")
    monkeypatch.setattr(f0, "REAL_OUT", tmp_path / "real_out")
    monkeypatch.setattr(f0, "load_training", _synthetic_training)
    monkeypatch.setattr(f0, "load_eval", _synthetic_eval)
    monkeypatch.setattr(f0, "registry_dates", _synthetic_dates)
    monkeypatch.setattr(f0, "acquisition_cues", lambda t: pd.DataFrame(
        {"acq_s1_relative_orbit": np.where(t.source.eq("pv_ee"), 44.0, 117.0), "acq_s1_ascending": 1.0}))
    monkeypatch.setattr(f0, "scan_prevalence", lambda: 0.001)
    for name in ("read_fold0_sample", "author_labels", "load_queue_arrays", "load_sample_arrays"):
        monkeypatch.setattr(f0, name, _boom)
    small = d8r.grid()[:2]
    monkeypatch.setattr(d8r, "grid", lambda: [{**g, "max_iter": 5, "min_samples_leaf": 2} for g in small])
    from bo.dl import d6b

    monkeypatch.setattr(d6b, "POOL_PRETRAIN", f0.replace(d6b.POOL_PRETRAIN, batch_size=8))
    return f0.dry_mode(tmp_path / "dry")


def _synthetic_cfg():
    return f0.RunConfig(seeds_sc=(20, 21), seeds_pt=(20,), seeds_gb=(20,),
                        tcfg_overrides={"max_epochs": 2, "min_epochs": 1, "patience": 1}, pretrain_epochs=1,
                        n_boot=40, n_boot_primary=40, mc_repeats=2, n_boot_lead=10)


@needs_freeze
def test_dry_run_end_to_end_synthetic(tmp_path, monkeypatch):
    import torch

    mode = _synthetic_setup(tmp_path, monkeypatch)
    meta = f0.run(mode, cfg=_synthetic_cfg(), device=torch.device("cpu"))
    assert meta["dry_run"] and meta["evaluation_fold"] == 4 and meta["train_folds"] == [1, 2, 3]
    assert "DRY RUN" in meta["quantity_type"] and not meta["config_frozen"]
    log = f0.read_log(mode.log)
    assert set(log["event"]) == {"rehearsal"} and log["attempt_id"].str.startswith("pv-").all()
    stages = [n.split(":")[0] for n in log["note"]]
    # scoring row, artefact-hash row (R2-m2), detection-hash row before the date read (F-m3)
    assert stages[:5] == ["started", "freeze_written"] + ["fold0_scoring"] * 3 and stages[5] in ("completed",
                                                                                                "stopped")
    assert "frozen artefacts" in log["note"].iloc[3] and "Task B detections frozen" in log["note"].iloc[4]
    assert not f0.LOG.exists() and not f0.REAL_OUT.exists()  # nothing written to the real locations
    freeze = json.loads((mode.ckpt / "model_freeze.json").read_text())
    tf = freeze["transformers"]
    assert [m["arm"] for m in tf] == ["sc", "sc", "pt"]
    assert all(len(m["es_best_epochs"]) == 3 and m["refit_epochs"] == f0.median_epoch(m["es_best_epochs"])
               for m in tf)  # one early-stopping fit per training fold, median rounded half up
    assert all(g["inner_folds"] == [1, 2, 3] for g in freeze["gb"])
    assert {g["arm"] for g in freeze["gb"]} == set(pv.GB_ARMS)
    det = pd.read_parquet(mode.private / f0.DETECTIONS)
    assert set(det.fold) == {4} and set(det.tau) == {0.5, 0.3, 0.7}
    pred = pd.read_csv(mode.private / f0.PREDICTIONS)
    assert not pred.duplicated(["pv_id", "arm", "seed_r"]).any()
    where = mode.out if meta["status"] == "completed" else mode.private / f0.WITHHELD
    for name in ("taskA_summary", "taskA_by_group", "taskA_contrasts", "source_probe", "taskB_lead",
                 "primary_readings", "stop_rules"):
        df = pd.read_csv(where / f"pv_fold0_{name}.csv")
        assert len(df) and df["quantity_type"].str.contains("DRY RUN").all(), name
    readings = pd.read_csv(where / "pv_fold0_primary_readings.csv")
    assert list(readings.reading) == list(pv.PRIMARY_READINGS)
    summ = pd.read_csv(where / "pv_fold0_taskA_summary.csv")
    assert set(summ.population_17_5) == set(f0.POPULATIONS)
    lead = pd.read_csv(where / "pv_fold0_taskB_lead.csv")
    assert (lead["n_dropped_no_ground_pv_reference"].dropna() >= 0).all()
    if meta["status"] != "completed":
        assert meta["stop_rules_fired"] and "readings" not in meta  # no fold-0 number in the public meta
        assert not any(mode.out.glob("pv_fold0_*.csv"))
    else:
        assert not meta["stop_rules_fired"]


@needs_freeze
def test_dry_run_never_calls_fold0_readers(tmp_path, monkeypatch):
    """The synthetic dry run with every fold-0 reader replaced by a failure: nothing calls one."""
    import torch

    mode = _synthetic_setup(tmp_path, monkeypatch)
    cfg = f0.replace(_synthetic_cfg(), seeds_sc=(20,), seeds_gb=(20,))
    real_finish = f0._finish
    monkeypatch.setattr(f0, "_finish", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("crash at q-77")))
    with pytest.raises(RuntimeError):
        f0.run(mode, cfg=cfg, device=torch.device("cpu"))
    assert (mode.ckpt / "model_freeze.json").exists()
    log = f0.read_log(mode.log)
    assert log["note"].iloc[-1] == "failed: RuntimeError after fold0_scoring (message in the private store)"
    for name in f0.SCORED_ARTEFACTS:  # reading (10): frozen before any table
        assert (mode.private / name).exists(), name
    # finish: tables from the frozen artefacts only; no loader, no scoring
    monkeypatch.setattr(f0, "_finish", real_finish)
    for name in ("load_eval", "load_training", "load_sc_model", "score_transformer", "gb_feature_sets"):
        monkeypatch.setattr(f0, name, _boom)
    assert (mode.private / f0.ARTEFACT_HASHES).exists()
    pred_p = mode.private / f0.PREDICTIONS
    good = pred_p.read_bytes()
    pred_p.write_bytes(good + b"\n")
    with pytest.raises(f0.Refused, match="changed after scoring"):  # review R2-m2
        f0.finish(mode)
    pred_p.write_bytes(good)
    meta = f0.finish(mode)
    assert meta["status"] in ("completed",) or meta["status"].startswith("stopped")
    notes = list(f0.read_log(mode.log)["note"])
    assert "finished from frozen artefacts" in notes[-1]
    i_det = next(i for i, x in enumerate(notes) if "Task B detections frozen" in x)  # review F-m3
    assert i_det == len(notes) - 2
    with pytest.raises(f0.Refused, match="already"):
        f0.finish(mode)
    lead = pd.read_csv((mode.out if meta["status"] == "completed" else mode.private / f0.WITHHELD)
                       / "pv_fold0_taskB_lead.csv")
    assert "n_collapsed_duplicate_parks" in lead and "primary_cohort_by_population_17_5" in set(lead.population)


def test_lead_tables_primary_cohort_and_tail_flag():
    from bo.labelling.schema import month_index

    rng = np.random.default_rng(2)
    n = 30
    d = float(month_index("2020-01")) + rng.integers(0, 24, n)
    t = pd.DataFrame({"pv_id": [f"p{i}" for i in range(n)], "status": "detected", "d": d,
                      "r": d + 3 + rng.random(n) * 6, "c": d + 8 + rng.random(n) * 6, "pre_registry": False,
                      "registry_sampled": True, "selected_operational": np.arange(n) % 2 == 0,
                      "block_id": [f"B{i % 7}" for i in range(n)], "source": np.where(np.arange(n) % 3, "pv_ee",
                                                                                      "queue"),
                      "cap_class": "5-20 MW"})
    t["queue_technology"] = np.where(np.arange(n) == 0, "battery", None)  # row 0 is a queue row (0 % 3 == 0)
    t.loc[0, "r"], t.loc[0, "c"] = t.loc[0, "d"] + 30, t.loc[0, "d"] + 32  # one long DV-PV1f lead (R2-M1)
    out = f0.lead_tables(t, 2, True, "gate met", "sc", 0.5, 30)
    prim = out[out.population == "primary_cohort"].set_index("lead")
    assert set(prim.index) == {"L_R", "L_C"} and (prim.n == n).all()
    assert (prim.n_dropped_no_ground_pv_reference == 2).all()
    assert prim.loc["L_R", "median"] > 0 and np.isfinite(prim.loc["L_R", "p_median_le_0"])
    assert prim.tail_not_identified.isin([True, False]).all()
    assert prim.reported_as.str.contains("DV-PV1e").all()
    assert {"primary_cohort_by_source", "primary_cohort_by_cap_class"} <= set(out.population)
    # reading (12): sensitivity without DV-PV1f rows, single-row influence, untruncated count
    wo = out[out.population == "primary_cohort_without_dv_pv1f"].set_index("lead")
    assert (wo.n_dv_pv1f_rows_removed == 1).all() and (wo.n == n - 1).all()
    inf = out[out.population == "primary_cohort_influence_drop_one"].set_index("lead")
    assert (inf.max_abs_median_change_drop_one >= 0).all() and set(inf.dropped_row_kind) <= {"observed",
                                                                                              "right_censored"}
    # L_R: every row registry-sampled (truncated); L_C: selected_operational False on odd rows (untruncated)
    assert prim.at["L_R", "n_untruncated"] == 0 and prim.at["L_C", "n_untruncated"] == n // 2
    src = out[out.population == "primary_cohort_by_source"].set_index("level")
    assert src.loc["pv_ee", "timing_validated"].iloc[0] == "timing not validated"


# ------------------------------------------------------------------------------------------ preflight (F-M1 a)


def _label_store(tmp, rows):
    from bo.labelling.schema import SCHEMA_VERSION

    head = pd.read_csv(paths.LABELS / "labels.csv", nrows=0).columns
    df = pd.DataFrame([{c: "" for c in head} | {"record_type": "label", "schema_version": SCHEMA_VERSION,
                                                 "is_relabel": "False", "label_source": "author",
                                                 "timestamp_utc": "2026-11-01T00:00:00+00:00", **r} for r in rows])
    tmp.mkdir(parents=True, exist_ok=True)
    df.to_csv(tmp / "labels.csv", index=False)
    return tmp


def test_label_structure_on_key_columns(tmp_path):
    d = _label_store(tmp_path / "ok", [{"label_id": "L1", "queue_id": "q1", "labeller_id": "auth"},
                                       {"label_id": "L2", "queue_id": "q2", "labeller_id": "auth"}])
    assert f0.label_structure(["q1", "q2"], d)["author_labelled_items"] == 2
    with pytest.raises(f0.Refused, match="without a first author pass-1 label"):
        f0.label_structure(["q1", "q3"], d)
    d = _label_store(tmp_path / "dup", [{"label_id": "L1", "queue_id": "q1", "labeller_id": "auth"},
                                        {"label_id": "L1", "queue_id": "q2", "labeller_id": "auth"}])
    with pytest.raises(f0.Refused, match="not unique"):
        f0.label_structure(["q1", "q2"], d)
    d = _label_store(tmp_path / "schema", [{"label_id": "L1", "queue_id": "q1", "labeller_id": "auth",
                                            "schema_version": "0"}])
    with pytest.raises(f0.Refused, match="schema_version"):
        f0.label_structure(["q1"], d)


@needs_freeze
def test_preflight_inputs_on_standin_and_dev_freeze_mismatch(tmp_path, monkeypatch):
    m = f0.dry_mode(tmp_path / "dry")
    rec = f0.preflight_inputs(m)
    assert rec["eval_queue_items"] > 0 and rec["chip_stores_without_cue_attrs"] == 0
    fake = tmp_path / "taskb_freeze.json"
    fake.write_text(json.dumps({"sha256": "0" * 64}))
    monkeypatch.setattr(pv, "DET_FREEZE", fake)
    with pytest.raises(f0.Refused, match="differ from their freeze"):
        f0.preflight_inputs(m)


def _shard(path, mon, **over):
    from bo.dl.pool_ee import SOURCE

    t = len(mon)
    d = {"x": np.zeros((t, len(pv.CHANNELS), 32, 32), np.float16), "mask": np.zeros((t, 2, 32, 32), np.uint8),
         "months": np.asarray(mon), "source": np.array(SOURCE), "s1_relative_orbit": np.array(44.0),
         "s1_direction": np.array("ASCENDING")}
    d.update(over)
    d = {k: v for k, v in d.items() if v is not None}
    np.savez(path, **d)
    return path


def test_shard_header_check(tmp_path, monkeypatch):
    """Reading (13): layout and orbit fields from headers and metadata members; `x` and `mask` never loaded."""
    months = np.array(["2017-01", "2017-02", "2017-03"])
    ok = _shard(tmp_path / "ok.npz", months)
    h = f0.check_shard_header(ok, months, "ok")
    assert h["x"] == ((3, len(pv.CHANNELS), 32, 32), np.dtype(np.float16))
    real_load = np.load

    class Guard:
        def __init__(self, z):
            self.z = z

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.z.close()

        def __getitem__(self, k):
            assert k not in ("x", "mask"), "pixel member read"
            return self.z[k]

    monkeypatch.setattr(np, "load", lambda p, *a, **k: Guard(real_load(p, *a, **k)))
    f0.check_shard_header(ok, months, "ok")
    monkeypatch.setattr(np, "load", real_load)
    for name, over, msg in (("dtype", {"x": np.zeros((3, len(pv.CHANNELS), 32, 32), np.float32)}, "header"),
                            ("orbit", {"s1_relative_orbit": None}, "missing"),
                            ("dir", {"s1_direction": np.array("")}, "orbit fields"),
                            ("src", {"source": np.array("other")}, "source"),
                            ("months", {"months": np.array(["2017-01", "2017-02", "2017-04"])}, "month axis")):
        with pytest.raises(f0.Refused, match=msg):
            f0.check_shard_header(_shard(tmp_path / f"{name}.npz", months, **over), months, name)
    with pytest.raises(f0.Refused, match="missing"):
        f0.check_shard_header(tmp_path / "none.npz", months, "none")


@needs_freeze
def test_sample_shards_checked_in_preflight_on_standin(tmp_path):
    assert f0.check_sample_shards(f0.dry_mode(tmp_path / "dry")) > 0


def test_population_without_confuser_class_logs_not_evaluable():
    base, rng = _pop_base(n_pos=12)
    base = base[base.target.eq(1)].reset_index(drop=True)
    runs = _runs(base, rng, ("sc",), perfect=("sc",))
    res = f0.evaluate_population(f0.POP_PRIMARY, base, runs, 0.001, _cfg())
    assert res["stops"] and res["stops"][0]["status"].startswith("not evaluable") and res["flags"]


def test_author_labels_on_synthetic_store(tmp_path):
    """Review R2-m5: the real `author_labels` path (author id, pass-1 targets, exclusion flags)."""
    d = _label_store(tmp_path / "lab", [
        {"label_id": "L1", "queue_id": "q1", "labeller_id": "auth", "site_class": "pv", "pv_struct_month": "2021-05",
         "pv_struct_conf": "2", "confidence": "2", "colocated": "False", "registry_date_exposed": "False",
         "coord_coarse": "False", "pass_id": "1"},
        {"label_id": "L2", "queue_id": "q2", "labeller_id": "auth", "site_class": "none", "confidence": "3",
         "colocated": "False", "registry_date_exposed": "True", "coord_coarse": "False", "pass_id": "1"},
        {"label_id": "L3", "queue_id": "q3", "labeller_id": "auth", "site_class": "pv", "confidence": "3",
         "colocated": "False", "registry_date_exposed": "False", "coord_coarse": "True", "pass_id": "1"}])
    lab = f0.author_labels(["q1", "q2", "q3"], d).set_index("queue_id")
    assert lab.at["q1", "site_class"] == "pv" and not lab.at["q1", "excluded"]
    assert lab.at["q2", "excluded"] and lab.at["q3", "excluded"]
    assert len(f0.author_labels(["q1"], d)) == 1
