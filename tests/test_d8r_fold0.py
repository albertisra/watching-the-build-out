"""Tests for the D8r fold-0 run (src/bo/dl/d8r_fold0.py): refusals, one-shot rule, epoch rounding, fold 0 never
loaded by `check` or the dry run, the dry-run path end to end on synthetic data, and the stop rule."""

import json

import numpy as np
import pandas as pd
import pytest

from bo import paths
from bo.dl import d8r
from bo.dl import d8r_fold0 as f0

needs_freeze = pytest.mark.skipif(not d8r.FREEZE.exists(), reason="no Section 16 freeze record")


def _no_fold0(*a, **k):
    raise AssertionError("fold 0 loader called")


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """Real-mode paths redirected to a temporary directory; fold 0 and development loaders refuse."""
    monkeypatch.setattr(f0, "LOG", tmp_path / "fold0_runs.csv")
    monkeypatch.setattr(f0, "REAL_OUT", tmp_path / "out")
    monkeypatch.setattr(f0, "REAL_PRIVATE", tmp_path / "private")
    monkeypatch.setattr(f0, "REAL_CKPT", tmp_path / "ckpt")
    monkeypatch.setattr(f0, "load_fold0", _no_fold0)
    monkeypatch.setattr(f0, "load_dev_data", lambda: (_ for _ in ()).throw(AssertionError("training started")))
    return tmp_path


# ------------------------------------------------------------------------------------- rounding


def test_median_epoch_rounds_half_up():
    assert f0.median_epoch([5, 6, 7, 9]) == 7  # median 6.5
    assert f0.median_epoch([5, 5, 6, 6]) == 6  # 5.5
    assert f0.median_epoch([4, 5, 6, 30]) == 6  # 5.5
    assert f0.median_epoch([10, 12, 13, 40]) == 13  # 12.5
    assert f0.median_epoch([7, 7, 8, 9]) == 8  # 7.5, banker's rounding would give 8 too
    assert f0.median_epoch([5, 6, 6, 7]) == 6
    assert f0.median_epoch([1, 2]) == 2  # 1.5
    assert f0.round_half_up(2.5) == 3 and f0.round_half_up(4.5) == 5 and f0.round_half_up(4.49) == 4
    with pytest.raises(ValueError):
        f0.median_epoch([])


# ------------------------------------------------------------------------------------- refusals


@needs_freeze
def test_refuses_without_author_go(isolated):
    with pytest.raises(f0.Refused, match="author-go"):
        f0.run(f0.real_mode(), author_go=False)
    log = f0.read_log(f0.LOG)
    assert list(log["event"]) == ["refused"]
    assert log["attempt_id"].iloc[0].startswith(f0.ATTEMPT_PREFIX)
    assert f0.blocking_rows(f0.LOG).empty  # a refusal does not consume the one shot


@needs_freeze
def test_cli_refuses_without_author_go(isolated):
    with pytest.raises(SystemExit) as e:
        f0.main(["run"])
    assert e.value.code == 2


@needs_freeze
def test_one_shot_refusal(isolated):
    f0.append_log("started", f0.ATTEMPT_PREFIX + "earlier", "a prior attempt", f0.LOG)
    with pytest.raises(f0.Refused, match="one-shot"):
        f0.run(f0.real_mode(), author_go=True)
    assert list(f0.read_log(f0.LOG)["event"]) == ["started", "refused"]


@needs_freeze
def test_other_models_rows_do_not_block_but_d8r_scoring_does(isolated):
    f0.append_log("completed", "other-model", "not D8r", f0.LOG)
    assert f0.blocking_rows(f0.LOG).empty
    f0.append_log("fold0_scoring", f0.ATTEMPT_PREFIX + "x", "scored", f0.LOG)
    f0.append_log("failed", f0.ATTEMPT_PREFIX + "x", "crash", f0.LOG)
    with pytest.raises(f0.Refused, match="already scored"):
        f0.recover("try again", f0.LOG, f0.REAL_CKPT)
    assert not f0.blocking_rows(f0.LOG).empty


@needs_freeze
def test_recovery_before_scoring_releases(isolated):
    f0.append_log("started", f0.ATTEMPT_PREFIX + "x", "", f0.LOG)
    f0.append_log("failed", f0.ATTEMPT_PREFIX + "x", "crash in training", f0.LOG)
    assert not f0.blocking_rows(f0.LOG).empty
    f0.recover("training crashed before fold 0", f0.LOG, f0.REAL_CKPT)
    assert f0.blocking_rows(f0.LOG).empty


def test_log_columns_are_protocol_5_3(tmp_path):
    p = tmp_path / "log.csv"
    pd.DataFrame(columns=["timestamp", "x"]).to_csv(p, index=False)
    with pytest.raises(ValueError, match="protocol 5.3"):
        f0.read_log(p)
    assert set(f0.LOG_COLUMNS) >= {"timestamp_utc", "attempt_id", "event", "protocol_sha256", "freeze_sha256",
                                   "label_store_sha256", "code_commit", "note"}


@needs_freeze
def test_dry_run_refuses_results_dir_and_author_go(isolated):
    with pytest.raises(f0.Refused):
        f0.run(f0.dry_mode(isolated / "dry"), author_go=True)
    m = f0.dry_mode(isolated / "dry2")
    m.out = paths.RESULTS / "dl"
    with pytest.raises(f0.Refused, match="results"):
        f0.run(m)


# ------------------------------------------------------------------------------------ check


@needs_freeze
def test_check_never_loads_fold0(isolated):
    if not (paths.PROCESSED / "dl" / "ee_r1_c32_2017-01_2026-10.npz").exists():
        pytest.skip("no tensor cache")
    out = f0.check(f0.LOG)
    assert out["section16_hash_ok"] and out["one_shot_ok"]
    assert out["training_sites"] == 328 and out["fold0_sites"] == 82
    assert out["fold0_primary_sites"] <= out["fold0_sites"]
    assert "50 transformer fits" in out["sc_plan"]
    assert not any(k.startswith("fold0") and "class" in k for k in out)  # no fold-0 class counts


# ------------------------------------------------------------------------------- synthetic dry run


def _synthetic_dev(n_per_block=3, blocks_per_fold=5, t=14, hw=16, seed=0) -> f0.Bundle:
    rng = np.random.default_rng(seed)
    rows = []
    for k in (1, 2, 3, 4):
        for b in range(blocks_per_fold):
            for i in range(n_per_block):
                rows.append({"queue_id": f"S{k}{b}{i}", "fold": k, "block_id": f"B{k}_{b}", "role": "development",
                             "target": i % 3, "reg_size_class": "1-5 MW" if i % 3 else None,
                             "reg_colocated": True if (i % 3 and b == 0) else None})
    table = pd.DataFrame(rows)
    n = len(table)
    y = table["target"].to_numpy()
    x = rng.normal(size=(n, t, 8, hw, hw)).astype(np.float16)
    x[:, :, 0] += (0.05 * y[:, None, None, None]).astype(np.float16)  # weak signal: the stop rule must not fire
    mask = np.ones((n, t, 2, hw, hw), np.uint8)
    cols = list(d8r.phys_columns())
    phys = pd.DataFrame(rng.normal(size=(n, len(cols))), columns=cols)
    phys.iloc[:, 0] += 0.3 * y
    months = np.array(pd.date_range("2017-01-01", periods=t, freq="MS").strftime("%Y-%m"))
    return f0.Bundle(x, mask, table, phys, np.ones(n, bool), months)


@needs_freeze
def _synthetic_setup(tmp_path, monkeypatch):
    monkeypatch.setattr(f0, "LOG", tmp_path / "real_log.csv")
    monkeypatch.setattr(f0, "REAL_OUT", tmp_path / "real_out")
    monkeypatch.setattr(f0, "load_fold0", _no_fold0)
    monkeypatch.setattr(f0, "load_dev_data", _synthetic_dev)
    small = d8r.grid()[:1]
    monkeypatch.setattr(d8r, "grid", lambda: [{**small[0], "max_iter": 5, "min_samples_leaf": 2}])
    return f0.dry_mode(tmp_path / "dry")


def _synthetic_run(mode):
    import torch

    return f0.run(mode, seeds=(10, 11), fractions=(1.0, 0.25), device=torch.device("cpu"), n_boot=40,
                  mc_repeats=2, tcfg_overrides={"max_epochs": 2, "min_epochs": 1, "patience": 1})


@needs_freeze
def test_dry_run_end_to_end_never_loads_fold0(tmp_path, monkeypatch):
    mode = _synthetic_setup(tmp_path, monkeypatch)
    meta = _synthetic_run(mode)
    assert meta["dry_run"] and meta["evaluation_fold"] == 4 and meta["train_folds"] == [1, 2, 3]
    assert "DRY RUN" in meta["quantity_type"]
    for name in ("summary", "contrasts", "size_recall"):
        df = pd.read_csv(mode.out / f"d8r_fold0_{name}.csv")
        assert len(df) and df["quantity_type"].str.contains("DRY RUN").all()
    cons = pd.read_csv(mode.out / "d8r_fold0_contrasts.csv")
    assert set(cons.loc[cons["role"] == "primary", "fraction"]) == {1.0, 0.25}
    pred = pd.read_csv(mode.private / "d8r_fold0_predictions.csv")
    assert set(pred["fold"]) == {4}
    freeze = json.loads((mode.ckpt / "model_freeze.json").read_text())
    assert all(1 <= m["refit_epochs"] <= 2 and len(m["es_best_epochs"]) == 3 for m in freeze["models"])
    assert all(m["inner_folds"] == [1, 2, 3] for m in freeze["models"])
    log = f0.read_log(mode.log)
    assert set(log["event"]) == {"rehearsal"}
    assert [n.split(":")[0] for n in log["note"]] == ["started", "freeze_written", "fold0_scoring", "completed"]
    assert not f0.LOG.exists() and not f0.REAL_OUT.exists()  # nothing written to the real locations
    # I1: three populations, the secondary scored by protocol 2.3(a), the stratum-class row labelled
    summ = pd.read_csv(mode.out / "d8r_fold0_summary.csv")
    assert set(summ["population"]) == {"primary_protocol_2_3", "all_fold_sites", "all_fold_sites_stratum_truth"}
    assert summ.loc[summ["population"] == "all_fold_sites_stratum_truth", "truth"].str.contains(
        "Section 16 development convention").all()
    # I2: inert 1-5 MW checks stated in the meta and the stop-rule output
    assert meta["stop_rules"]["inert"] and all("inert" in s["status"] for s in meta["stop_rules"]["inert"])
    status = json.loads((mode.private / "stop_rule_status.json").read_text())
    assert any(s["rule"].startswith("recall 1.0") and s["status"].startswith("inert") for s in status)
    # I3 and M4: pinned protocol hash and code hashes beyond src/bo/dl
    assert meta["protocol_sha256"] == f0.PROTOCOL_SHA_PINNED and "pinned" in meta["protocol_sha256_source"]
    assert "models/detector.py" in meta["code_sha256"] and "features/allowlist.py" in meta["code_sha256"]
    size = pd.read_csv(mode.out / "d8r_fold0_size_recall.csv")
    assert size["interval"].str.contains("B = 2,000").all()
    assert not summ["interval"].str.contains("97.5").any()


@needs_freeze
def test_reeval_from_saved_predictions(tmp_path, monkeypatch):
    """A crash after fold0_scoring: reeval rebuilds the tables from the saved predictions, without retraining or
    any imagery read, once."""
    mode = _synthetic_setup(tmp_path, monkeypatch)
    dev = _synthetic_dev()
    real_finish = f0._finish

    def crash(*a, **k):
        raise RuntimeError("simulated crash after scoring")

    monkeypatch.setattr(f0, "_finish", crash)
    with pytest.raises(RuntimeError, match="simulated"):
        _synthetic_run(mode)
    assert not any(mode.out.glob("d8r_fold0_*"))
    monkeypatch.setattr(f0, "_finish", real_finish)
    monkeypatch.setattr(f0, "load_dev_data", lambda: (_ for _ in ()).throw(AssertionError("retraining")))

    def labels(ids, fold):
        t = dev.table.set_index("queue_id").loc[list(ids)].reset_index()
        assert set(t["fold"]) == {fold}
        return t, np.ones(len(t), bool)

    monkeypatch.setattr(f0, "load_eval_labels", labels)
    meta = f0.reeval(mode, n_boot=40, mc_repeats=2)
    assert meta["reeval"].startswith("reeval from saved predictions")
    assert (mode.out / "d8r_fold0_contrasts.csv").exists()
    with pytest.raises(f0.Refused):
        f0.reeval(mode, n_boot=40, mc_repeats=2)
    stages = [n.split(":")[0] for n in f0.read_log(mode.log)["note"]]
    assert stages[-2:] == ["recovery", "completed"] and "failed" in stages


@needs_freeze
def test_reeval_refuses_without_scoring_and_real_needs_go(isolated):
    with pytest.raises(f0.Refused, match="author-go"):
        f0.reeval(f0.real_mode())
    with pytest.raises(f0.Refused, match="fold0_scoring"):
        f0.reeval(f0.real_mode(), author_go=True)


# ------------------------------------------------------------------------------- protocol hash, log, guards


@needs_freeze
def test_protocol_hash_mismatch_refuses(isolated, monkeypatch):
    monkeypatch.setattr(f0, "PROTOCOL_SHA_PINNED", "0" * 64)
    with pytest.raises(f0.Refused, match="dl_eval_protocol"):
        f0.run(f0.real_mode(), author_go=True)
    assert list(f0.read_log(f0.LOG)["event"]) == ["refused"]


def test_protocol_hash_pinned_matches_current_file():
    assert f0.sha256_file(f0.PROTOCOL) == f0.PROTOCOL_SHA_PINNED


def test_log_is_append_only(tmp_path):
    log = tmp_path / "log.csv"
    f0.append_log("refused", f0.ATTEMPT_PREFIX + "a", "first, with a comma", log)
    before = log.read_bytes()
    f0.append_log("refused", f0.ATTEMPT_PREFIX + "b", "second", log)
    after = log.read_bytes()
    assert after.startswith(before) and len(after) > len(before)
    assert list(f0.read_log(log)["note"]) == ["first, with a comma", "second"]


@needs_freeze
def test_artefacts_without_recovery_refuse(isolated):
    (f0.REAL_PRIVATE).mkdir(parents=True)
    (f0.REAL_PRIVATE / f0.PREDICTIONS).write_text("queue_id\n")
    with pytest.raises(f0.Refused, match="artefacts"):
        f0.run(f0.real_mode(), author_go=True)


@needs_freeze
def test_renamed_freeze_needs_recovery_row(isolated):
    f0.REAL_CKPT.mkdir(parents=True)
    (f0.REAL_CKPT / "model_freeze.20261212T000000.json").write_text("{}")
    with pytest.raises(f0.Refused, match="artefacts"):
        f0.run(f0.real_mode(), author_go=True)
    f0.recover("training crashed", f0.LOG, f0.REAL_CKPT)
    assert f0.real_artefacts(f0.real_mode()) == []


# ------------------------------------------------------------------------------- fold-0 loader (stand-in)


@pytest.mark.slow
def test_fold0_loader_with_standin_fold():
    """`load_fold0` run on development fold 4 (never fold 0) gives the arrays, features and flags of the
    development loader for the same sites."""
    if not (paths.PROCESSED / "dl" / "ee_r1_c32_2017-01_2026-10.npz").exists():
        pytest.skip("no tensor cache")
    dev = f0.load_dev_data()
    idx = np.flatnonzero(dev.table["fold"].to_numpy() == 4)
    ref = f0.subset(dev, idx)
    months = dev.months
    del dev
    got = f0.load_fold0(months, fold=4)
    order = pd.Index(got.table["queue_id"]).get_indexer(ref.table["queue_id"])
    assert (order >= 0).all() and len(order) == len(got.table)
    assert np.array_equal(got.x[order], ref.x) and np.array_equal(got.mask[order], ref.mask)
    pd.testing.assert_frame_equal(got.phys.iloc[order].reset_index(drop=True), ref.phys, check_exact=True)
    assert np.array_equal(got.prim[order], ref.prim)
    assert set(got.table["fold"]) == {4} and got.extra["fold0_sites_without_cache"] == []


# ----------------------------------------------------------------------------------- evaluation


def _eval_set(n_blocks=8, per=6, seed=3):
    rng = np.random.default_rng(seed)
    blocks = np.repeat([f"B{i}" for i in range(n_blocks)], per)
    y = np.tile(np.arange(3), len(blocks) // 3)
    size = np.where(y > 0, "1-5 MW", None)
    return rng, y, blocks, np.ones(len(y), bool), size


def test_evaluate_decision_and_paired_cells():
    rng, y, blocks, prim, size = _eval_set()
    noisy = [np.eye(3)[np.where(rng.random(len(y)) < 0.6, y, rng.integers(0, 3, len(y)))] for _ in range(2)]
    probas = {(a, f): noisy for a in ("sc", "gbp") for f in (1.0, 0.25)}
    res = f0.evaluate(y, blocks, prim, size, probas, n_boot=200, mc_repeats=3)
    prim_rows = [r for r in res["contrasts"] if r["role"] == "primary"]
    assert len(prim_rows) == 2 and all(r["macro_f1_diff"] == 0 for r in prim_rows)
    assert all(r["block_boot_lo_975"] == 0 == r["block_boot_hi_975"] for r in prim_rows)
    assert res["decisions"] == ["inconclusive", "inconclusive"]
    assert not res["stops"]


def test_evaluate_stop_rule_fires_on_perfect_scores():
    _, y, blocks, prim, size = _eval_set()
    perfect = [np.eye(3)[y]]
    probas = {("sc", 1.0): perfect, ("gbp", 1.0): perfect}
    res = f0.evaluate(y, blocks, prim, size, probas, n_boot=50, mc_repeats=2)
    assert any("0.95" in s for s in res["stops"]) and any("1-5 MW" in s for s in res["stops"])


def test_secondary_truth_protocol_2_3a():
    y = np.array([2, 1, 0])
    coloc = np.array([True, False, False])
    proba = np.eye(3)[[1, 2, 2]]  # co-located battery site predicted pv: correct under 2.3(a)
    assert list(f0.truth_23a(y, coloc, proba)) == [1, 1, 0]
    proba = np.eye(3)[[0, 1, 0]]  # predicted none: stays wrong
    assert list(f0.truth_23a(y, coloc, proba)) == [2, 1, 0]


def test_evaluate_secondary_rows():
    _, y, blocks, prim, size = _eval_set()
    coloc = (y == 2) & (np.arange(len(y)) % 2 == 0)
    pred = y.copy()
    pred[coloc] = 1  # co-located battery predicted pv
    p = [np.eye(3)[pred]]
    probas = {("sc", 1.0): p, ("gbp", 1.0): p}
    res = f0.evaluate(y, blocks, prim, size, probas, coloc, n_boot=50, mc_repeats=2)
    s = {r["population"]: r["macro_f1"] for r in res["summary"] if r["arm"] == "sc"}
    assert s["all_fold_sites"] == 1.0 and s["all_fold_sites_stratum_truth"] < 1.0


def test_evaluate_not_estimable_with_few_blocks():
    rng, y, blocks, prim, size = _eval_set(n_blocks=3)
    p = [rng.dirichlet(np.ones(3), size=len(y))]
    res = f0.evaluate(y, blocks, prim, size, {("sc", 1.0): p, ("gbp", 1.0): p}, n_boot=50, mc_repeats=2)
    assert res["decisions"] == ["not estimable"]
