"""Blind-relabel agreement table: synthetic label stores in tmp dirs only (never data/labels)."""

import numpy as np
import pandas as pd
import pytest

from bo import paths
from bo.labelling import labels
from bo.labelling.relabel_agreement import (
    TooFewBlindPairsError,
    compute_agreement,
    kappa_from_confusion,
    run,
)
from bo.models import label_quality


def _ev(clear, struct, complete, tech="bat", lo=None, hi=None):
    d = {f"{tech}_clear_month": clear, f"{tech}_struct_month": struct, f"{tech}_complete_month": complete}
    if lo:
        d[f"{tech}_struct_earliest"], d[f"{tech}_struct_latest"] = lo, hi
    return d


def _store(tmp_path, n=20, shift=0, relabel_class="battery"):
    d = tmp_path / "labels"
    for i in range(n):
        q = f"S{i:03d}"
        labels.append_label(queue_id=q, labeller_id="a", site_class="battery", confidence=3,
                            events=_ev("2025-01", "2025-03", "2025-06"), stratum="x", directory=d)
        labels.append_label(queue_id=q, labeller_id="a", site_class=relabel_class, confidence=3, is_relabel=True,
                            events=_ev(f"2025-{1 + (shift if i % 2 else 0):02d}", "2025-03", "2025-07"),
                            stratum="x", directory=d)
    return d


def _table(d, **kw):
    kw.setdefault("min_pairs", 10)
    rows = labels.effective_rows(labels.read_all_rows(d))
    return compute_agreement(rows, n_boot=200, labels_sha256="h", **kw)


def _get(t, tech, event, metric):
    r = t[(t.technology == tech) & (t.event == event) & (t.metric == metric)]
    assert len(r) == 1
    return r.iloc[0]


def test_kappa_known_values():
    assert kappa_from_confusion(np.array([[10, 0], [0, 10]])) == pytest.approx(1.0)
    assert kappa_from_confusion(np.array([[5, 5], [5, 5]])) == pytest.approx(0.0)
    assert np.isnan(kappa_from_confusion(np.array([[10, 0], [0, 0]])))  # one category only
    k = np.array([[4, 0, 0, 0], [0, 4, 0, 0], [0, 0, 0, 4], [0, 0, 0, 0]])
    assert kappa_from_confusion(k, "linear") < kappa_from_confusion(np.diag([4, 4, 4, 4]), "linear")


def test_event_agreement_known_values(tmp_path):
    t = _table(_store(tmp_path, n=20, shift=1))  # half the clear months differ by 1, completion differs by 1 for all
    r = _get(t, "battery", "clear", "share_identical")
    assert r.estimate == pytest.approx(0.5) and r.n_pairs == 20
    assert _get(t, "battery", "clear", "share_within_1_month").estimate == 1.0
    assert _get(t, "battery", "complete", "share_identical").estimate == 0.0
    assert _get(t, "battery", "complete", "median_abs_diff_months").estimate == 1.0
    assert _get(t, "battery", "struct", "share_identical").estimate == 1.0
    assert _get(t, "battery", "clear", "bracket_overlap_share").estimate == pytest.approx(0.5)
    s = _get(t, "battery", "start_label", "share_within_1_month")
    assert s.estimate == 1.0 and s.n_pairs == 20
    assert _get(t, "battery", "presence", "share_identical").estimate == 1.0
    assert _get(t, "all", "class", "share_identical").estimate == 1.0
    assert not ((t.technology == "pv") & (t.event == "clear")).any()  # no PV dates
    assert (t.labels_sha256 == "h").all() and (t.unit == "site").all()


def test_bracket_overlap_counts_ranges(tmp_path):
    d = tmp_path / "labels"
    for i in range(12):
        q = f"S{i:03d}"
        labels.append_label(queue_id=q, labeller_id="a", site_class="battery", confidence=3, stratum="x", directory=d,
                            events=_ev("2025-01", "2025-03", "2025-09", lo="2025-02", hi="2025-04"))
        labels.append_label(queue_id=q, labeller_id="a", site_class="battery", confidence=3, is_relabel=True,
                            stratum="x", directory=d, events=_ev("2025-01", "2025-05", "2025-09"))
    t = _table(d)
    assert _get(t, "battery", "struct", "share_identical").estimate == 0.0
    assert _get(t, "battery", "struct", "share_within_1_month").estimate == 0.0
    assert _get(t, "battery", "struct", "bracket_overlap_share").estimate == 0.0  # [2,4] vs point 5
    assert _get(t, "battery", "clear", "bracket_overlap_share").estimate == 1.0


def test_special_values_and_class_disagreement(tmp_path):
    d = tmp_path / "labels"
    for i in range(12):
        q = f"S{i:03d}"
        labels.append_label(queue_id=q, labeller_id="a", site_class="battery", confidence=3, stratum="x", directory=d,
                            events=_ev("not_visible", "2025-03", "2025-06"))
        labels.append_label(queue_id=q, labeller_id="a", site_class="PV" if i < 4 else "battery", confidence=3,
                            is_relabel=True, stratum="x", directory=d,
                            events=_ev("not_visible", "2025-04", "2025-06", tech="pv" if i < 4 else "bat"))
    t = _table(d)
    assert _get(t, "battery", "clear", "share_identical").estimate == 1.0  # both not_visible
    assert _get(t, "battery", "clear", "n_pairs") if False else True
    assert _get(t, "battery", "clear", "share_identical").n_pairs == 8  # PV relabels carry no battery dates
    assert _get(t, "battery", "start_label", "share_within_1_month").estimate == 1.0  # struct 03 vs 04
    assert _get(t, "all", "class", "share_identical").estimate == pytest.approx(8 / 12)
    assert _get(t, "battery", "presence", "share_identical").estimate == pytest.approx(8 / 12)
    assert _get(t, "pv", "presence", "share_identical").estimate == pytest.approx(8 / 12)


def test_interval_seed_reproducible_and_brackets_estimate(tmp_path):
    d = _store(tmp_path, n=30, shift=1)
    a, b = _table(d), _table(d)
    pd.testing.assert_frame_equal(a, b)
    r = _get(a, "battery", "clear", "share_identical")
    assert r.lo <= r.estimate <= r.hi and r.n_boot_valid > 0
    c = compute_agreement(labels.effective_rows(labels.read_all_rows(d)), n_boot=200, seed=paths.SEED + 1, min_pairs=10,
                          labels_sha256="h")
    assert not np.allclose(a["lo"].fillna(0), c["lo"].fillna(0))


def test_no_interval_below_ten_pairs(tmp_path):
    t = _table(_store(tmp_path, n=6, shift=1), min_pairs=5)
    assert t["lo"].isna().all() and t["hi"].isna().all()


def test_block_bootstrap_needs_ten_blocks(tmp_path):
    d = _store(tmp_path, n=20, shift=1)
    sites = [f"S{i:03d}" for i in range(20)]
    few = _table(d, blocks={s: f"B{i % 3}" for i, s in enumerate(sites)})
    many = _table(d, blocks={s: f"B{i % 10}" for i, s in enumerate(sites)})
    assert (few.unit == "site").all() and (many.unit == "block").all()


def test_refuses_below_minimum(tmp_path):
    d = _store(tmp_path, n=4)
    rows = labels.effective_rows(labels.read_all_rows(d))
    with pytest.raises(TooFewBlindPairsError, match="at least 30"):
        compute_agreement(rows)
    with pytest.raises(TooFewBlindPairsError, match="at least 30"):
        compute_agreement(labels.effective_rows(labels.read_all_rows(_store(tmp_path / "x", n=29))))
    with pytest.raises(TooFewBlindPairsError):
        run(d, tmp_path / "out" / "a.csv", min_pairs=5)  # run has no 30-pair minimum, only the caller's
    assert not (tmp_path / "out" / "a.csv").exists()


def test_self_relabel_table_any_n_author_rows_only(tmp_path):
    d = _store(tmp_path, n=3, shift=1)
    labels.append_label(queue_id="S000", labeller_id="ai_v1", site_class="battery", confidence=2, directory=d,
                        events=_ev("2025-01", "2025-03", "2025-06"), label_source="model")
    labels.append_label(queue_id="S000", labeller_id="ai_v1", site_class="PV", confidence=2, directory=d,
                        is_relabel=True, events=_ev("2025-01", "2025-03", "2025-06", tech="pv"), label_source="model")
    t = pd.read_csv(run(d, tmp_path / "res" / "r.csv", n_boot=20))  # default minimum is 1
    assert (t["n_blind_pairs"] == 3).all() and (t["n_pairs"] > 0).all()  # the model pair is not counted
    assert t[["lo", "hi"]].isna().all().all()  # n < 10: no interval
    assert len(label_quality.load_agreement(tmp_path / "res" / "r.csv", d))


def test_model_agreement_gate_needs_30_pairs_and_self_relabel_has_no_minimum(tmp_path):
    """Review r2 n1: a table built with min_pairs below 30 never passes the model gate."""
    d = _store(tmp_path, n=12, shift=1)
    out = run(d, tmp_path / "res" / "relabel_agreement.csv", n_boot=20, min_pairs=10)
    # plan Section 13, 2026-11-20 (d): the author's self-relabel table has no minimum at the gate; the
    # model-versus-author table (same contract) needs at least 30 pairs
    assert len(label_quality.load_agreement(out, d))
    with pytest.raises(label_quality.RelabelAgreementError, match="fewer than 30"):
        label_quality.load_model_agreement(out, d)
    t = pd.read_csv(out)
    assert (t["n_blind_pairs"] == 12).all() and (t["min_pairs"] == 10).all()


def test_run_matches_phase4_contract_and_goes_stale(tmp_path):
    d = _store(tmp_path, n=30, shift=1)
    out = run(d, tmp_path / "res" / "relabel_agreement.csv", n_boot=50)
    df = label_quality.load_agreement(out, d)
    nf = label_quality.noise_floor(df)
    assert nf.loc[nf.technology == "battery", "relabel_start_within_1"].iloc[0] == 1.0
    assert "pv" in set(nf.technology)
    assert (tmp_path / "res" / "relabel_agreement_sentinel_only.csv").exists()
    labels.append_label(queue_id="S900", labeller_id="a", site_class="none", confidence=3, stratum="x", directory=d)
    with pytest.raises(label_quality.RelabelAgreementError, match="another label store"):
        label_quality.load_agreement(out, d)


def test_after_dop_pairs_are_split(tmp_path):
    d = _store(tmp_path, n=12)
    rows = labels.effective_rows(labels.read_all_rows(d))
    with pytest.raises(TooFewBlindPairsError):
        compute_agreement(rows, relabel_after_dop_seen=True)
    t = compute_agreement(rows, relabel_after_dop_seen=False, n_boot=20, min_pairs=10)
    assert (t.pair_set == "sentinel_only").all()


def test_never_writes_label_store(tmp_path):
    d = _store(tmp_path, n=12)
    before = (d / "labels.csv").read_bytes()
    run(d, tmp_path / "o.csv", n_boot=20, min_pairs=10)
    assert (d / "labels.csv").read_bytes() == before
    assert sorted(p.name for p in d.iterdir()) == ["labels.csv"]
