"""Shared circularity and leakage guards for the deep learning data loading (review D5-6, D8 M5).

* ``assert_no_registry_columns`` applies the project deny-list of the timeline guard
  (`bo.timeline.guard.forbidden_columns`: `bo.data.registry.registry_columns` plus the name fragments ``reg_``,
  ``commission``, ``registr``, ``status``, ``mastr``, ``inbetrieb``, ``kwh``, ``power``, ``capacity``) to the
  frames that actually reach a model. The timeline feature allow-list is not applied here: deep learning inputs
  are the D4 imagery arrays, whose own allow-lists live in `bo.dl.train` and `bo.dl.shortcut`.
* ``model_frame`` is the only part of the site table that reaches a model (target vector plus join and fold keys).
* ``assert_dev_table`` refuses fold 0 (by fold and by role) and every site that is excluded from development
  because it shares a 50 km block or a 2 km cluster with fold 0, or that sits in more than one fold. It reads the
  block table for these checks only (fold-0 rows are compared, never loaded as data).
"""

from __future__ import annotations

from collections.abc import Iterable

import pandas as pd

from bo import paths
from bo.models.guards import LeakageError, assert_no_test_fold
from bo.timeline.guard import CircularityError, forbidden_columns

BLOCKS = paths.PROCESSED / "splits" / "blocks_v1.parquet"
MODEL_FRAME_COLUMNS = ("queue_id", "fold", "block_id", "role", "target")


def assert_no_registry_columns(columns: Iterable[str] | pd.DataFrame, what: str = "model input") -> list[str]:
    """Raise `CircularityError` if a column is on the shared registry deny-list. Returns the column names."""
    cols = [str(c) for c in (columns.columns if isinstance(columns, pd.DataFrame) else columns)]
    bad = {c: r for c, r in forbidden_columns(cols).items() if "feature allow-list" not in r}
    if bad:
        raise CircularityError(f"{what}: refused registry-like columns: "
                               + "; ".join(f"{c}: {r}" for c, r in sorted(bad.items())))
    return cols


def model_frame(table: pd.DataFrame) -> pd.DataFrame:
    """The columns of the site table that a model may receive, checked against the deny-list."""
    missing = [c for c in MODEL_FRAME_COLUMNS if c not in table]
    if missing:
        raise ValueError(f"site table lacks {missing}")
    out = table[list(MODEL_FRAME_COLUMNS)]
    assert_no_registry_columns(out, "model frame")
    return out


def assert_dev_table(table: pd.DataFrame, blocks: pd.DataFrame | None = None) -> None:
    """Raise `LeakageError` unless every row is a development site that is not excluded.

    Excluded: fold 0 or role "test"; a queue id listed twice; a site, 50 km block or 2 km cluster that appears in
    more than one fold of the block table; a block or cluster shared with a fold-0 site; a queue id missing from
    the block table or carrying a different fold there."""
    assert_no_test_fold(table["fold"], "development table")
    if "role" in table and (table["role"] == "test").any():
        raise LeakageError("development table: test-role rows")
    if table["queue_id"].duplicated().any():
        raise LeakageError("development table: duplicated queue ids")
    b = pd.read_parquet(BLOCKS) if blocks is None else blocks
    for col in ("site_id", "block_id", "cluster_id"):
        if col in b:
            n = b.groupby(col)["fold"].nunique()
            if (n > 1).any():
                raise LeakageError(f"block table: {col} in more than one fold: {list(n.index[n > 1][:5])}")
    bi = b.set_index("queue_id")
    known = table["queue_id"].isin(bi.index)
    if not known.all():
        raise LeakageError(f"queue ids without a fold: {list(table.loc[~known, 'queue_id'][:5])}")
    row = bi.loc[table["queue_id"]]
    if (row["fold"].astype(int).to_numpy() != table["fold"].astype(int).to_numpy()).any():
        raise LeakageError("development table: fold differs from the block table")
    f0 = b[b["fold"].astype(int) == 0]
    for col in ("block_id", "cluster_id"):
        if col in b and row[col].isin(set(f0[col])).any():
            raise LeakageError(f"development table: a {col} is shared with fold 0")
