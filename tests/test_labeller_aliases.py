"""Labeller aliases (plan Section 13, 2026-12-03): one person under two ids is read as one labeller,
the store keeps the ids as written, and a second first-pass row is read as a relabel."""

import pandas as pd
import pytest

from bo.labelling import chipview, labels


def ev(clear="2024-03", struct="2024-05", complete="2024-09"):
    return {"pv_clear_month": clear, "pv_struct_month": struct, "pv_complete_month": complete}


def write_aliases(d, rows):
    pd.DataFrame(rows, columns=list(labels.ALIAS_COLUMNS)).to_csv(d / labels.ALIASES_FILE, index=False)


def first_pass(d, q, who, **o):
    return labels.append_label(queue_id=q, labeller_id=who, site_class="PV", confidence=2, events=ev(),
                               directory=d, **o)


def test_alias_merges_ids_and_reads_second_row_as_relabel_after_dop(tmp_path):
    lid = first_pass(tmp_path, "S1", "AI")
    labels.append_dop_review(pass1_label_id=lid, queue_id="S1", labeller_id="AI", site_class="PV", confidence=2,
                             dop_identity="confirms", dop_footprint="matches", events=ev(), directory=tmp_path)
    first_pass(tmp_path, "S1", "author")
    first_pass(tmp_path, "S2", "author")
    write_aliases(tmp_path, [["AI", "author", "author", "2026-12-03", "same person"]])

    rows = labels.read_all_rows(tmp_path)
    assert set(rows["labeller_id"]) == {"author"}
    s1 = rows[(rows["queue_id"] == "S1") & (rows["record_type"] == "label")]
    assert s1["is_relabel"].tolist() == [False, True]
    assert s1["relabel_after_dop_seen"].tolist() == [False, True]
    primary = labels.read_labels(tmp_path, labeller_id="author")
    assert sorted(primary["queue_id"]) == ["S1", "S2"]
    assert primary.set_index("queue_id").loc["S1", "label_id"] == lid  # the earlier row stays the label
    raw = pd.read_csv(tmp_path / labels.LABELS_FILE, dtype=str, keep_default_na=False)
    assert set(raw["labeller_id"]) == {"AI", "author"}  # the file is never rewritten


def test_second_row_without_earlier_dop_is_a_sentinel_only_relabel(tmp_path):
    first_pass(tmp_path, "S1", "AI")
    first_pass(tmp_path, "S1", "author")
    write_aliases(tmp_path, [["AI", "author", "author", "2026-12-03", "same person"]])
    s1 = labels.read_all_rows(tmp_path)
    assert s1["is_relabel"].tolist() == [False, True]
    assert s1["relabel_after_dop_seen"].tolist() == [False, False]


def test_without_alias_file_nothing_changes(tmp_path):
    first_pass(tmp_path, "S1", "AI")
    first_pass(tmp_path, "S1", "author")
    rows = labels.read_all_rows(tmp_path)
    assert sorted(rows["labeller_id"]) == ["AI", "author"]
    assert not rows["is_relabel"].any()


@pytest.mark.parametrize("bad", [
    [["ai_v2", "author", "model", "2026-12-03", "x"]],                    # model ids cannot be aliased
    [["AI", "AI", "author", "2026-12-03", "x"]],                          # alias equals canonical
    [["AI", "author", "author", "d", "x"], ["author", "z", "author", "d", "x"]],  # chained alias
])
def test_invalid_alias_tables_are_refused(tmp_path, bad):
    first_pass(tmp_path, "S1", "author")
    write_aliases(tmp_path, bad)
    with pytest.raises(ValueError):
        labels.read_all_rows(tmp_path)


def test_alias_on_model_rows_is_refused(tmp_path):
    labels.append_label(queue_id="S1", labeller_id="m1", site_class="PV", confidence=2, events=ev(),
                        directory=tmp_path, label_source="model")
    write_aliases(tmp_path, [["m1", "author", "author", "2026-12-03", "x"]])
    with pytest.raises(ValueError):
        labels.read_all_rows(tmp_path)


def test_restricted_state_chip_is_never_usable(monkeypatch, tmp_path):
    tif = tmp_path / "chip.tif"
    tif.write_bytes(b"not read")  # never opened: the state check comes first
    idx = pd.DataFrame({"state": ["Mecklenburg-Vorpommern"], "chip_path": [str(tif)], "chip_ok": [True]},
                       index=pd.Index(["Q1"], name="queue_id"))
    monkeypatch.setattr(chipview, "_dop_index", lambda: idx)
    monkeypatch.setattr(chipview, "_USABLE", {})
    assert chipview.dop_usable("Q1") is False
