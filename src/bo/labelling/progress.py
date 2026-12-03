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
from bo.models.label_sources import AUTHOR, MODEL_LABELLER, RETIRED_MODEL_LABELLERS, source_of
from bo.timeline.splits import SPLIT_FILE

QUEUE_VIEW = paths.PROCESSED / "labels" / "queue_round1_view.parquet"


def fold0_queue_ids(split_file: Path | None = None) -> list[str]:
    """The fold-0 queue_ids of the split table. Labels are keyed by queue_id only; `fold_map` also maps registry
    site_ids, which would count each positive fold-0 item twice (140 keys for 82 items)."""
    split = pd.read_parquet(split_file or SPLIT_FILE)  # read at call time, so a patched SPLIT_FILE applies
    return sorted(split.loc[split["fold"].astype(int) == 0, "queue_id"].astype(str).unique())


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


def human_labellers(rows: pd.DataFrame) -> list[str]:
    """The labeller ids under which the store holds author rows."""
    src = source_of(rows)
    return sorted(set(rows.loc[src == AUTHOR, "labeller_id"].astype(str)))


def labeller_id_default(labels_dir: Path | None = None) -> str:
    """The id the labelling app prefills: the store's single human id, else the neutral "author"."""
    ids = human_labellers(read_all_rows(directory=labels_dir))
    return ids[0] if len(ids) == 1 else "author"


def labeller_id_warning(labels_dir: Path | None = None, typed: str | None = None) -> str:
    """"" if `typed` is safe to label under, else a warning naming the store's human id(s). The app
    shows it next to the id box; it holds ids only, never label content."""
    ids = human_labellers(read_all_rows(directory=labels_dir))
    if not typed or not ids or typed in ids:
        return ""
    if typed in (MODEL_LABELLER, *RETIRED_MODEL_LABELLERS):
        return f"'{typed}' is a model labeller of this store; label under your own human id."
    names = ", ".join(repr(i) for i in ids)
    return (f"rows already exist under {names}; label under the id you used before: every additional "
            "human id stops the phase 4 gate.")


def author_pace(rows: pd.DataFrame) -> tuple[float | None, int]:
    """The author's median minutes between consecutive saved rows, and the number of gaps behind it.
    Durations only; a store with fewer than two author rows has no pace."""
    src = source_of(rows)
    ts = pd.to_datetime(rows.loc[src == AUTHOR, "timestamp_utc"], utc=True, errors="coerce").dropna()
    if len(ts) < 2:
        return None, 0
    gaps = (ts.sort_values().diff().dt.total_seconds() / 60).dropna()
    gaps = gaps[gaps > 0]
    if not len(gaps):
        return None, 0
    return float(gaps.median()), len(gaps)


def sidebar_status(labels_dir: Path | None = None, relabel_fraction: float | None = None) -> dict:
    """What the app's sidebar shows: coverage counts, the author's pace and a rough remaining time.
    Counts and durations only, never a label answer or an item id (the discipline of `build_report`).
    Without the fold table only store counts are returned; without a usable DOP index the pass-2
    requirement stays unknown and is left out of the remaining time."""
    rows = read_all_rows(directory=labels_dir)
    counts = author_counts(rows)
    src = source_of(rows)
    author = rows[src == AUTHOR]
    counts["items_pass1"] = set(author.loc[author["record_type"] == "label", "queue_id"].astype(str))
    counts["items_pass2"] = set(author.loc[author["record_type"] == "dop_review", "queue_id"].astype(str))
    pace_min, n_gaps = author_pace(rows)
    out = {**counts, "pace_min": pace_min, "n_pace_gaps": n_gaps, "fold0": None, "eta_min": None,
           "rows_left": None}
    if not SPLIT_FILE.is_file():
        return out
    fold0_ids = fold0_queue_ids()
    st = fold0_status(counts, fold0_ids)
    out["fold0"] = st
    if relabel_fraction is None:
        try:
            from bo.labelling.queue import load_config
            relabel_fraction = float(load_config()["queue"]["relabel_fraction"])
        except Exception:  # noqa: BLE001 - an ETA without the relabel share is still useful
            relabel_fraction = 0.0
    relab_missing = max(0, round(st["n_fold0"] * relabel_fraction) - counts["n_pass1_relabel_rows"])
    rows_left = st["pass1_missing"] + relab_missing
    if st["pass2_required"] is not None:
        rows_left += st["pass2_missing"]
    out["rows_left"] = rows_left
    if pace_min is not None and rows_left:
        out["eta_min"] = pace_min * rows_left
    return out


def sidebar_text(status: dict) -> list[str]:
    """The sidebar lines for `sidebar_status`. No label answer, no item id, no blind-repeat identity."""
    lines = []
    f = status.get("fold0")
    if f is None:
        lines.append(f"pass 1 done: {status['n_items_pass1']} items; "
                     f"pass 2 done: {status['n_items_pass2']} items (no fold table: no totals)")
    elif f["pass2_required"] is None:
        lines.append(f"fold 0: {f['pass1_done']} of {f['n_fold0']} pass 1 done; "
                     f"DOP reviews done: {f['pass2_done']} (requirement unknown)")
    else:
        lines.append(f"fold 0: {f['pass1_done']} of {f['n_fold0']} pass 1 done; "
                     f"{f['pass2_done']} of {f['pass2_required']} DOP reviews done")
    if status["pace_min"] is None:
        lines.append("your pace: unknown yet (label a few items first)")
    else:
        lines.append(f"your pace: {status['pace_min']:.1f} min median between your saves "
                     f"(from {status['n_pace_gaps']} saves)")
        eta = status.get("eta_min")
        if eta is not None:
            lines.append(f"roughly {eta / 60:.1f} h of labelling left at that pace" if eta >= 90
                         else f"roughly {eta:.0f} min of labelling left at that pace")
    return lines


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
        fold0_ids = fold0_queue_ids()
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
