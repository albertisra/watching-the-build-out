"""D5 table labels (review dl-d5 D5-5): three columns appended, existing bytes unchanged."""

import pandas as pd
import pytest

from bo.dl import d5_labels


def _write(tmp_path):
    pd.DataFrame({"model": ["gb", "transformer_minus_gb"], "metric": ["accuracy"] * 2, "pooled": [0.5975609756, 0.1]}
                 ).to_csv(tmp_path / "d5_cv_summary.csv", index=False)
    pd.DataFrame({"model": ["gb"], "fold": ["1"], "accuracy": [0.6341463414634146]}).to_csv(
        tmp_path / "d5_cv_metrics.csv", index=False)
    pd.DataFrame({"model": ["gb"], "grouping": ["stratum"], "level": ["pilot"], "n": [33], "share_correct": [0.6]}
                 ).to_csv(tmp_path / "d5_cv_by_stratum.csv", index=False)
    pd.DataFrame({"model": ["gb"], "true": ["none"], "pred": ["pv"], "n": [14]}).to_csv(
        tmp_path / "d5_cv_confusion.csv", index=False)


def test_label_tables_appends_columns_and_keeps_bytes(tmp_path):
    _write(tmp_path)
    before = {n: (tmp_path / n).read_bytes() for n in d5_labels.TABLES}
    d5_labels.label_tables(tmp_path)
    for n in d5_labels.TABLES:
        df = pd.read_csv(tmp_path / n)
        assert list(df.columns[-3:]) == list(d5_labels.NEW_COLUMNS)
        assert df["quantity_type"].str.startswith("detected").all()
        assert df[list(d5_labels.NEW_COLUMNS)].notna().all().all()
        assert d5_labels._core_bytes(df) == before[n]
    s = pd.read_csv(tmp_path / "d5_cv_summary.csv")
    assert s.loc[s.model == "transformer_minus_gb", "population"].iloc[0] == d5_labels.POP_DIFF
    d5_labels.label_tables(tmp_path)  # idempotent
    assert d5_labels._core_bytes(pd.read_csv(tmp_path / "d5_cv_summary.csv")) == before["d5_cv_summary.csv"]


def test_label_tables_refuses_lossy_round_trip(tmp_path):
    _write(tmp_path)
    (tmp_path / "d5_cv_metrics.csv").write_text("model,fold,accuracy\ngb,1,0.10\n")  # pandas writes 0.1
    with pytest.raises(ValueError, match="round trip"):
        d5_labels.label_tables(tmp_path)


def test_results_tables_are_labelled():
    from bo import paths

    for n in d5_labels.TABLES:
        df = pd.read_csv(paths.RESULTS / "dl" / n)
        assert set(d5_labels.NEW_COLUMNS) <= set(df.columns), n
