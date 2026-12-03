"""Progress counts: coverage numbers only, never label content, never blind-repeat identities."""

from __future__ import annotations

import pandas as pd
import pytest

from bo.labelling import labels, progress


def _author_pass1(tmp_path, queue_id, labeller="author", site_class="none", **kw):
    return labels.append_label(queue_id=queue_id, labeller_id=labeller, site_class=site_class,
                               confidence=3, directory=tmp_path, **kw)


def _model_pass1(tmp_path, queue_id, labeller="ai_v2", **kw):
    return labels.append_label(queue_id=queue_id, labeller_id=labeller, site_class="none",
                               confidence=2, directory=tmp_path, label_source="model", **kw)


def test_counts_pass1_pass2_and_model_rows(tmp_path):
    lid = _author_pass1(tmp_path, "Q1")
    _author_pass1(tmp_path, "Q2")
    labels.append_dop_review(pass1_label_id=lid, queue_id="Q1", labeller_id="author",
                             site_class="none", confidence=3, dop_identity="confirms",
                             dop_footprint="matches", directory=tmp_path)
    _model_pass1(tmp_path, "Q9")
    counts = progress.author_counts(labels.read_all_rows(directory=tmp_path))
    assert counts["n_rows_author"] == 3
    assert counts["n_rows_model"] == 1
    assert counts["n_items_pass1"] == 2
    assert counts["n_items_pass2"] == 1
    assert counts["n_pass1_relabel_rows"] == 0


def test_relabel_rows_count_as_repeats_without_changing_coverage(tmp_path):
    _author_pass1(tmp_path, "Q1")
    _author_pass1(tmp_path, "Q1", is_relabel=True)
    counts = progress.author_counts(labels.read_all_rows(directory=tmp_path))
    assert counts["n_items_pass1"] == 1
    assert counts["n_pass1_rows"] == 2
    assert counts["n_pass1_relabel_rows"] == 1


def test_report_holds_no_label_answer_or_item_id(tmp_path):
    _author_pass1(tmp_path, "L1-0099", site_class="battery", note="SECRETNOTE",
                  events={"bat_clear_month": "2024-02", "bat_struct_month": "2024-03",
                          "bat_complete_month": "2024-05"})
    text = progress.build_report(labels_dir=tmp_path)
    assert "SECRETNOTE" not in text
    assert "2024-03" not in text
    assert "L1-0099" not in text
    assert "battery" not in text
    assert "pass 1: 1 items" in text


def test_second_human_labeller_raises_a_warning(tmp_path):
    _author_pass1(tmp_path, "Q1", labeller="author")
    _author_pass1(tmp_path, "Q2", labeller="second-human")
    text = progress.build_report(labels_dir=tmp_path)
    assert "2 human labellers" in text
    assert "Section 13 deviation" in text


def test_report_degrades_without_the_fold_table(tmp_path, monkeypatch):
    _author_pass1(tmp_path, "Q1")
    monkeypatch.setattr(progress, "SPLIT_FILE", tmp_path / "missing.parquet")
    text = progress.build_report(labels_dir=tmp_path)
    assert "fold table missing.parquet not found" in text
    assert "phase 4 gate" not in text


def _fold_file(tmp_path, rows):
    df = pd.DataFrame(rows, columns=["queue_id", "site_id", "fold", "block_id"])
    p = tmp_path / "blocks_v1.parquet"
    df.to_parquet(p)
    return p


def test_fold0_status_counts_and_gate(tmp_path, monkeypatch):
    fold = _fold_file(tmp_path, [("Q1", None, 0, "B1"), ("Q2", None, 0, "B1"),
                                 ("Q3", None, 1, "B2")])
    monkeypatch.setattr(progress, "SPLIT_FILE", fold)
    monkeypatch.setattr(progress, "_dop_usable_ids",
                        lambda ids: ({"Q1", "Q2"}, ""))
    counts = {"items_pass1": {"Q1"}, "items_pass2": {"Q1"}}
    st = progress.fold0_status(counts, ["Q1", "Q2"])
    assert st["n_fold0"] == 2
    assert st["pass1_done"] == 1 and st["pass1_missing"] == 1
    assert st["pass2_required"] == 2 and st["pass2_missing"] == 1
    _author_pass1(tmp_path, "Q1")
    lid = _author_pass1(tmp_path, "Q2")
    labels.append_dop_review(pass1_label_id=lid, queue_id="Q2", labeller_id="author",
                             site_class="none", confidence=3, dop_identity="confirms",
                             dop_footprint="matches", directory=tmp_path)
    text = progress.build_report(labels_dir=tmp_path)
    assert "fold 0 (blocks_v1.parquet): 2 items; pass 1 done: 2 (0 missing)" in text
    assert "pass 2 done: 1 of 2 DOP-usable items (1 missing)" in text
    assert "phase 4 gate: not ready" in text


def test_dop_degradation_note_reaches_the_report(tmp_path, monkeypatch):
    fold = _fold_file(tmp_path, [("Q1", None, 0, "B1")])
    monkeypatch.setattr(progress, "SPLIT_FILE", fold)
    monkeypatch.setattr(progress, "_dop_usable_ids",
                        lambda ids: (set(), "dop usability unavailable"))
    _author_pass1(tmp_path, "Q1")
    text = progress.build_report(labels_dir=tmp_path)
    assert "requirement unknown, dop usability unavailable" in text


def test_empty_store_reports_zeros(tmp_path):
    text = progress.build_report(labels_dir=tmp_path)
    assert "author rows: 0" in text
    assert "author pass 1: 0 items" in text


# ---------------------------------------------------------------- labeller id and sidebar
def test_labeller_id_default_and_warning(tmp_path):
    assert progress.labeller_id_default(labels_dir=tmp_path) == "author"  # empty store: neutral default
    assert progress.labeller_id_warning(labels_dir=tmp_path, typed="whoever") == ""
    _author_pass1(tmp_path, "Q1", labeller="AI")
    assert progress.labeller_id_default(labels_dir=tmp_path) == "AI"
    assert progress.labeller_id_warning(labels_dir=tmp_path, typed="AI") == ""
    warning = progress.labeller_id_warning(labels_dir=tmp_path, typed="author")
    assert "'AI'" in warning and "phase 4 gate" in warning
    assert "model labeller" in progress.labeller_id_warning(labels_dir=tmp_path, typed="ai_v2")


def test_labeller_id_warning_names_every_human_id_and_reserved_model_ids(tmp_path):
    _author_pass1(tmp_path, "Q1", labeller="AI")
    _author_pass1(tmp_path, "Q2", labeller="author")
    assert progress.labeller_id_default(labels_dir=tmp_path) == "author"  # two ids stay neutral
    warning = progress.labeller_id_warning(labels_dir=tmp_path, typed="third-human")
    assert "'AI'" in warning and "'author'" in warning and "phase 4 gate" in warning
    assert "model labeller" in progress.labeller_id_warning(labels_dir=tmp_path, typed="ai_v1")


def test_author_pace_is_the_median_gap_of_author_rows_only(tmp_path):
    assert progress.author_pace(labels.read_all_rows(directory=tmp_path)) == (None, 0)
    _author_pass1(tmp_path, "Q1", now="2026-12-02T01:40:00+00:00")
    assert progress.author_pace(labels.read_all_rows(directory=tmp_path)) == (None, 0)
    _author_pass1(tmp_path, "Q2", now="2026-12-02T01:50:00+00:00")
    _author_pass1(tmp_path, "Q3", now="2026-12-02T02:00:00+00:00")
    _model_pass1(tmp_path, "Q9", now="2026-12-02T03:00:00+00:00")  # model rows never set the author pace
    pace, n_gaps = progress.author_pace(labels.read_all_rows(directory=tmp_path))
    assert pace == pytest.approx(10.0) and n_gaps == 2


def test_sidebar_status_and_text_with_eta_and_blindness(tmp_path, monkeypatch):
    fold = _fold_file(tmp_path, [("Q1", None, 0, "B1"), ("Q2", None, 0, "B1"),
                                 ("Q3", None, 0, "B1"), ("Q4", None, 0, "B1")])
    monkeypatch.setattr(progress, "SPLIT_FILE", fold)
    monkeypatch.setattr(progress, "_dop_usable_ids", lambda ids: ({"Q1", "Q2", "Q3"}, ""))
    lid = _author_pass1(tmp_path, "Q1", labeller="AI", site_class="battery", note="SECRETNOTE",
                        now="2026-12-02T01:40:00+00:00",
                        events={"bat_clear_month": "2024-02", "bat_struct_month": "2024-03",
                                "bat_complete_month": "2024-05"})
    labels.append_dop_review(pass1_label_id=lid, queue_id="Q1", labeller_id="AI", site_class="battery",
                             confidence=3, dop_identity="confirms", dop_footprint="matches",
                             directory=tmp_path, now="2026-12-02T01:50:00+00:00",
                             events={"bat_clear_month": "2024-02", "bat_struct_month": "2024-03",
                                      "bat_complete_month": "2024-05"})
    _author_pass1(tmp_path, "Q2", labeller="AI", now="2026-12-02T02:00:00+00:00")
    status = progress.sidebar_status(labels_dir=tmp_path, relabel_fraction=0.25)
    assert status["fold0"]["n_fold0"] == 4 and status["fold0"]["pass1_missing"] == 2
    assert status["fold0"]["pass2_required"] == 3 and status["fold0"]["pass2_missing"] == 2
    assert status["pace_min"] == pytest.approx(10.0) and status["n_pace_gaps"] == 2
    assert status["rows_left"] == 5  # 2 pass 1 + 1 blind repeat due + 2 DOP reviews
    assert status["eta_min"] == pytest.approx(50.0)
    text = progress.sidebar_text(status)
    assert "fold 0: 2 of 4 pass 1 done; 1 of 3 DOP reviews done" in text
    assert any("your pace: 10.0 min" in line for line in text)
    assert any("roughly 50 min" in line for line in text)
    joined = " ".join(text)
    for banned in ("Q1", "Q2", "Q3", "Q4", "battery", "2024-03", "SECRETNOTE"):
        assert banned not in joined


def test_sidebar_status_degrades_without_the_fold_table(tmp_path, monkeypatch):
    monkeypatch.setattr(progress, "SPLIT_FILE", tmp_path / "missing.parquet")
    _author_pass1(tmp_path, "Q1", now="2026-12-02T01:40:00+00:00")
    _author_pass1(tmp_path, "Q2", now="2026-12-02T01:50:00+00:00")
    status = progress.sidebar_status(labels_dir=tmp_path, relabel_fraction=0.25)
    assert status["fold0"] is None and status["eta_min"] is None and status["rows_left"] is None
    text = progress.sidebar_text(status)
    assert any("no fold table" in line for line in text)
    assert any("your pace: 10.0 min" in line for line in text)


def test_sidebar_without_a_usable_dop_index_leaves_pass_2_out_of_the_eta(tmp_path, monkeypatch):
    fold = _fold_file(tmp_path, [("Q1", None, 0, "B1"), ("Q2", None, 0, "B1")])
    monkeypatch.setattr(progress, "SPLIT_FILE", fold)
    monkeypatch.setattr(progress, "_dop_usable_ids", lambda ids: (set(), "dop usability unavailable"))
    _author_pass1(tmp_path, "Q1", now="2026-12-02T01:40:00+00:00")
    status = progress.sidebar_status(labels_dir=tmp_path, relabel_fraction=0.5)
    assert status["fold0"]["pass2_required"] is None  # unknown, so no pass-2 rows in the estimate
    assert status["rows_left"] == 2  # 1 pass 1 + 1 blind repeat due, no DOP reviews counted
    assert status["eta_min"] is None  # a single author row gives no pace yet
    text = progress.sidebar_text(status)
    assert any("requirement unknown" in line for line in text)
    assert any("unknown yet" in line for line in text)
