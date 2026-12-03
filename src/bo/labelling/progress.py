"""Progress counts for the author's labelling round.

``make label-progress`` prints counts of the author's label rows only: pass 1 and pass 2 coverage
of the fold 0 test sites and what the Phase 4 gate still needs. It shows no label answer, no
per-item detail and no model label content, and it never names the items drawn as blind repeats
(their draw stays hidden until the app shows them). Counting model rows is allowed; their answers
are never read (plan Section 13, row of 2026-11-20; HANDOVER "Labels stay blind").
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from bo import paths
from bo.labelling.labels import read_all_rows
from bo.models.label_sources import AUTHOR, source_of
from bo.timeline.splits import SPLIT_FILE

QUEUE_VIEW = paths.PROCESSED / "labels" / "queue_round1_view.parquet"


def author_counts(rows: pd.DataFrame) -> dict:
    """Coverage counts from the effective label rows.

    ``rows`` is the output of :func:`bo.labelling.labels.read_all_rows` (voided rows already
    dropped, latest row per item, labeller and record type). Model rows are counted and never
    read further.
    """
    src = source_of(rows)
    author = rows[src == AUTHOR]
    model = rows[src != AUTHOR]
    pass1 = author[author["record_type"] == "label"]
    pass2 = author[author["record_type"] == "dop_review"]
    return {
        "n_rows_author": len(author),
        "n_rows_model": len(model),
        "n_pass1_rows": len(pass1),
        "n_pass1_relabel_rows": int(pass1["is_relabel"].fillna(False).astype(bool).sum()),
        "n_pass2_rows": len(pass2),
        "n_items_pass1": pass1["queue_id"].nunique(),
        "n_items_pass2": pass2["queue_id"].nunique(),
        "labellers": sorted(pass1["labeller_id"].astype(str).unique().tolist()),
    }


def _dop_usable_ids(fold0_ids: list[str]) -> tuple[set[str], str]:
    """The fold 0 items whose DOP chip counts for pass 2, with a degradation note."""
    try:
        from bo.labelling.chipview import dop_usable
        usable = {q for q in fold0_ids if dop_usable(q)}
        return usable, ""
    except Exception as err:  # noqa: BLE001 - degradation on any missing local input, reason printed
        return set(), f"dop usability unavailable ({type(err).__name__}: {err})"


def fold0_status(counts: dict, fold0_ids: list[str]) -> dict:
    """Fold 0 coverage against the Phase 4 gate: pass 1 everywhere, pass 2 where the DOP is usable."""
    # Which fold 0 items carry an author pass 1 or pass 2 row is derived from the counts by
    # re-reading the rows; to keep the label store the single source, the caller passes the
    # item sets through `counts` extended by `items_pass1` / `items_pass2`.
    p1 = set(counts.get("items_pass1", set()))
    p2 = set(counts.get("items_pass2", set()))
    usable, note = _dop_usable_ids(fold0_ids)
    status = {
        "n_fold0": len(fold0_ids),
        "pass1_done": len(p1 & set(fold0_ids)),
        "pass2_done": len(p2 & set(fold0_ids)),
        "pass2_required": len(usable) if usable else None,
        "note": note,
    }
    if not usable:
        status["pass1_missing"] = len(fold0_ids) - status["pass1_done"]
        return status
    status["pass1_missing"] = len(fold0_ids) - status["pass1_done"]
    status["pass2_missing"] = len(usable - p2)
    return status


def build_report(labels_dir: Path | None = None) -> str:
    """The progress text. Never contains a label answer or an item id."""
    rows = read_all_rows(directory=labels_dir)
    counts = author_counts(rows)
    p1 = rows[source_of(rows) == AUTHOR]
    p1 = p1[p1["record_type"] == "label"]
    p2 = rows[source_of(rows) == AUTHOR]
    p2 = p2[p2["record_type"] == "dop_review"]
    counts["items_pass1"] = set(p1["queue_id"].astype(str))
    counts["items_pass2"] = set(p2["queue_id"].astype(str))

    lines = [
        f"label store rows (effective): {len(rows)}",
        f"author rows: {counts['n_rows_author']} (model rows present: {counts['n_rows_model']}, never read)",
        (f"author pass 1: {counts['n_items_pass1']} items ({counts['n_pass1_rows']} rows, "
         f"{counts['n_pass1_relabel_rows']} blind repeat rows)"),
        f"author pass 2: {counts['n_items_pass2']} items ({counts['n_pass2_rows']} rows)",
    ]
    if len(counts["labellers"]) > 1:
        lines.append(
            f"warning: {len(counts['labellers'])} human labellers; a second person labelling is a"
            " Section 13 deviation and needs the author's agreement"
        )
    if SPLIT_FILE.is_file():
        # Labels are keyed by queue_id only. `fold_map` also maps registry site_ids, which would count each
        # positive fold-0 item twice (140 keys for 82 items), so the queue_id column is read directly.
        split = pd.read_parquet(SPLIT_FILE)
        fold0_ids = sorted(split.loc[split["fold"].astype(int) == 0, "queue_id"].astype(str).unique())
        st = fold0_status(counts, fold0_ids)
        lines.append(
            f"fold 0 ({SPLIT_FILE.name}): {st['n_fold0']} items; pass 1 done: {st['pass1_done']}"
            f" ({st['pass1_missing']} missing)"
        )
        if st["pass2_required"] is None:
            lines.append(
                f"pass 2 done: {st['pass2_done']}; requirement unknown, {st['note']}"
            )
        else:
            lines.append(
                f"pass 2 done: {st['pass2_done']} of {st['pass2_required']} DOP-usable items"
                f" ({st['pass2_missing']} missing)"
            )
        gate_ready = st["pass1_missing"] == 0 and (
            st["pass2_required"] is None or st["pass2_missing"] == 0
        )
        lines.append(
            "phase 4 gate: ready" if gate_ready
            else "phase 4 gate: not ready yet; see the counts above"
        )
    else:
        lines.append(
            f"fold table {SPLIT_FILE.name} not found; fold 0 coverage not computed"
            " (run on the data machine or after make registry and the fold build)"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--labels-dir", type=Path, default=None,
                    help="label directory (default: data/labels)")
    args = ap.parse_args(argv)
    print(build_report(labels_dir=args.labels_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
