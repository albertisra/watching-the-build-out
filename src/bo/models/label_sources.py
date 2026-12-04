"""Which labels a Phase 4 quantity may use (plan Section 13, row of 2026-11-20 "Model-assisted labels for the
development folds; author labels for fold 0").

* Development folds 1 to 4: training and tuning targets come from the model labeller only (``labeller_id`` =
  `MODEL_LABELLER`, ``label_source`` = ``model``). These labels are never evaluation truth; every table built on
  them says so (`TRUTH_SOURCE_DEV`).
* Fold 0: every metric, the paired track comparison and the KICKOFF 6.0 table use the author's labels only. The
  model's fold-0 labels exist for the model-versus-author agreement only. `assemble` never returns them, so they
  cannot reach a fit, a threshold or a freeze component; `assert_sources` checks the assembled table again.

The label source of a row is the schema column ``label_source`` when the store carries it (added to the schema by
the labelling owner) and is otherwise derived from the labeller id (`MODEL_LABELLER` is ``model``, every other
labeller ``author``). A row whose column contradicts its labeller id stops the run.

Phase 4 gate (`check_gate`, replaces the 300-label gate of plan 5): every fold-0 item has an author pass-1 label,
and a pass-2 label where a DOP chip exists; every development item has a model pass-1 label, and a pass-2 label
where a DOP chip exists. The agreement tables are checked in `bo.models.label_quality`.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import numpy as np
import pandas as pd

from bo.labelling.labels import effective_dop_rows, effective_rows, read_all_rows

from . import design
from .guards import LeakageError
from .targets import TRACK_LABEL_PASS, primary_labels

MODEL_LABELLER = "ai_v3"  # Section 13, 2026-12-03: replaces ai_v2 unconditionally
# Retired model labellers (analysis plan 13, 2026-11-23): their rows stay in the store as model rows but are never
# selected, because training rows are picked by `MODEL_LABELLER` and fold-0 rows by the author's id.
RETIRED_MODEL_LABELLERS = ("ai_v1", "ai_v2")  # ai_v2 rows feed only the train_ai_v2 sensitivity
# Plan Section 13, 2026-12-03 (c): when `MODEL_LABELLER` is ai_v3, Phase 4 adds one sensitivity whose development
# training labels come from this earlier labeller. While both names are equal the sensitivity is skipped.
SENSITIVITY_MODEL_LABELLER = "ai_v2"
MODEL, AUTHOR = "model", "author"
TRUTH_SOURCE_FOLD0 = "author labels (evaluation truth)"
TRUTH_SOURCE_DEV = "model labels (ai_v3): training targets, not evaluation truth"
HIGH_CONFIDENCE = 3  # entry part (e): model item confidence 3 of 1 to 3 (assumption M27)


class LabelGateError(RuntimeError):
    """The label store does not cover fold 0 with author labels or the development folds with model labels."""


def source_of(rows: pd.DataFrame) -> pd.Series:
    """``model`` or ``author`` per label row: the schema column ``label_source`` where set, else derived from the
    labeller id (`MODEL_LABELLER` is ``model``, others ``author``). Retired model labellers (``ai_v1``,
    `RETIRED_MODEL_LABELLERS`) are ``model`` through the column and are neither training targets nor truth. A `MODEL_LABELLER` row marked
    ``author`` stops the run."""
    derived = pd.Series(np.where(rows["labeller_id"].astype(str) == MODEL_LABELLER, MODEL, AUTHOR),
                        index=rows.index)
    if "label_source" not in rows.columns:
        return derived
    col = rows["label_source"].astype(str).str.strip()
    given = col.ne("") & col.ne("nan")
    out = col.where(given, derived)
    bad = (rows["labeller_id"].astype(str) == MODEL_LABELLER) & (out != MODEL)
    if bad.any():
        raise LeakageError(f"{int(bad.sum())} rows of the model labeller {MODEL_LABELLER!r} marked as author labels")
    return out


def author_id(labels_dir: Path, given: str | None = None) -> str:
    """The author's labeller id: `given`, or the only labeller whose rows are author rows."""
    rows = read_all_rows(labels_dir)
    if not len(rows):
        raise LabelGateError(f"no label in {labels_dir}")
    ids = sorted(set(rows.loc[source_of(rows) == AUTHOR, "labeller_id"].astype(str)))
    if given is not None:
        if given == MODEL_LABELLER or given not in ids:
            raise LabelGateError(f"{given!r} is not an author labeller of the store (author ids: {ids})")
        return given
    if len(ids) != 1:
        raise LabelGateError(f"expected one author labeller, found {ids}; pass labeller_id")
    return ids[0]


def _fold_sets(splits: pd.DataFrame) -> tuple[set[str], set[str]]:
    f = splits["fold"].astype(int)
    q = splits["queue_id"].astype(str)
    return set(q[f == design.TEST_FOLD]), set(q[f != design.TEST_FOLD])


def assemble(labels_dir: Path, splits: pd.DataFrame, track: str, author: str | None = None,
             rehearsal: bool = False, unusable_dop: Iterable[str] = (), model_labeller: str | None = None,
             **pass_kw) -> pd.DataFrame:
    """Labels of one track: model labels for development items, author labels for fold-0 items, nothing else.
    `pass_kw` overrides `TRACK_LABEL_PASS[track]`. `unusable_dop`: items whose DOP chip is unusable; their pass-2
    rows are ignored, so Track B falls back to pass 1 (``label_pass_used = pre_dop``). ``rehearsal``: the splits hold no real fold-0 item and a
    development fold stands in for fold 0, so every item, the stand-in included, keeps its model label.
    `model_labeller`: the development labeller (default `MODEL_LABELLER`; the Section 13 (c) sensitivity passes
    `SENSITIVITY_MODEL_LABELLER`). Fold-0 rows are the author's in every case."""
    kw = {**TRACK_LABEL_PASS[track], **pass_kw, "unusable_dop": frozenset(map(str, unusable_dop))}
    f0, dev = _fold_sets(splits)
    model = model_labeller or MODEL_LABELLER
    m = primary_labels(labels_dir, model, track=track, **kw)
    if rehearsal:
        out = m[m["site_id"].astype(str).isin(f0 | dev)].assign(label_source=MODEL).reset_index(drop=True)
        assert_sources(out, splits, model, model=model)
        return out
    aid = author_id(labels_dir, author)
    a = primary_labels(labels_dir, aid, track=track, **kw)
    out = pd.concat([m[m["site_id"].astype(str).isin(dev)].assign(label_source=MODEL),
                     a[a["site_id"].astype(str).isin(f0)].assign(label_source=AUTHOR)], ignore_index=True)
    assert_sources(out, splits, aid, model=model)
    return out


def assert_sources(lab: pd.DataFrame, splits: pd.DataFrame, author: str, model: str | None = None) -> None:
    """Development rows come from the model labeller (`model`, default `MODEL_LABELLER`), fold-0 rows from the
    author, one row per item."""
    model = model or MODEL_LABELLER
    f0, dev = _fold_sets(splits)
    s = lab["site_id"].astype(str)
    if s.duplicated().any():
        raise LeakageError("an item carries labels from two sources")
    bad0 = lab[s.isin(f0) & (lab["labeller_id"].astype(str) != author)]
    if len(bad0):
        raise LeakageError(f"{len(bad0)} fold-0 labels not from the author: fold-0 truth is author labels only")
    badd = lab[s.isin(dev) & (lab["labeller_id"].astype(str) != model)]
    if len(badd):
        raise LeakageError(f"{len(badd)} development labels not from {model}")
    if (~s.isin(f0 | dev)).any():
        raise LeakageError("labels of items without a fold")


def high_confidence(lab: pd.DataFrame) -> pd.DataFrame:
    """Entry part (e): development (model) rows only where the model's item confidence is high; fold-0 author rows
    are kept unchanged (they are never training targets)."""
    keep = (lab["label_source"] == AUTHOR) | (pd.to_numeric(lab["confidence"]) >= HIGH_CONFIDENCE)
    return lab[keep].reset_index(drop=True)


def _covered(rows: pd.DataFrame, dop_rows: pd.DataFrame, labeller: str, items: set[str], dop_items: set[str]
             ) -> tuple[set[str], set[str]]:
    p1 = rows[(rows["labeller_id"].astype(str) == labeller) & ~rows["is_relabel"].astype(bool)]
    have1 = set(p1["queue_id"].astype(str))
    ids = set(p1["label_id"].astype(str))
    p2 = dop_rows[dop_rows["pass1_label_id"].astype(str).isin(ids)]
    have2 = set(p2["queue_id"].astype(str))
    return items - have1, (items & dop_items) - have2


def check_gate(labels_dir: Path, splits: pd.DataFrame, dop_items: Iterable[str], author: str | None = None,
               rehearsal: bool = False) -> dict:
    """The Phase 4 label gate of the 2026-11-20 entry. Returns the counts; raises `LabelGateError` with every gap."""
    allrows = read_all_rows(labels_dir)
    if not len(allrows):
        raise LabelGateError(f"no label in {labels_dir}: fold 0 needs author labels, folds 1 to 4 model labels")
    rows = effective_rows(allrows)
    dop_rows = effective_dop_rows(allrows)
    f0, dev = _fold_sets(splits)
    dop_items = {str(x) for x in dop_items}
    problems, out = [], {"n_fold0": len(f0), "n_dev": len(dev)}
    if rehearsal:  # the stand-in fold is a development fold with model labels
        f0, dev, aid = set(), f0 | dev, ""
    else:
        aid = author_id(labels_dir, author) if f0 else ""  # a development-only check needs no author
    for name, labeller, items in (("fold 0 (author)", aid, f0), ("development (model)", MODEL_LABELLER, dev)):
        if not items:
            continue
        miss1, miss2 = _covered(rows, dop_rows, labeller, items, dop_items)
        out[f"{name}: missing pass 1"] = len(miss1)
        out[f"{name}: missing pass 2"] = len(miss2)
        if miss1:
            problems.append(f"{name}: {len(miss1)} of {len(items)} items lack a pass-1 label")
        if miss2:
            problems.append(f"{name}: {len(miss2)} of {len(items & dop_items)} items with a DOP chip lack pass 2")
    if problems:
        raise LabelGateError("Phase 4 label gate (plan Section 13, 2026-11-20): " + "; ".join(problems)
                             + ". Nothing was run.")
    return {**out, "author_labeller": aid}


__all__ = ["AUTHOR", "HIGH_CONFIDENCE", "MODEL", "MODEL_LABELLER", "TRUTH_SOURCE_DEV", "TRUTH_SOURCE_FOLD0",
           "LabelGateError", "assemble", "assert_sources", "author_id", "check_gate", "high_confidence",
           "source_of"]
