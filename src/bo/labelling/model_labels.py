"""Model-labeller writer (analysis plan 13, 2026-11-20): validates a model labeller's answers against the label schema
and appends them as `label_source=model` rows through the normal labels API.

    python -m bo.labelling.model_labels write --labeller ai_v1 --file answers.json [--panels DIR] [--labels DIR]

Answers file: {"answers": [entry, ...]}. Entries are processed in file order. An entry is
{"queue_id", "pass": 1 or 2, "site_class", "colocated", "confidence", "events": {<tech>_<event>_month ...}, "note",
 and for pass 2 "dop_identity", "dop_footprint"}.

Rules: pass 1 is immutable (a second pass 1 for an item is refused); pass 2 needs a pass 1 for the same item that is
already in the store or earlier in the file, so an item whose pass 2 precedes its pass 1 is refused; pass 2 is only
accepted for an item that has a pass-2 panel when the panels directory exists; event months must be listed months of the
item's panel. A labeller ID that already has author rows is refused. Refused items are reported and nothing of them is
written; the other items are written. Exit code 1 if anything was refused.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import labels
from .panels import PANEL_DIR
from .schema import EVENT_COLUMNS, SPECIAL_MONTHS, is_month

SOURCE = "model"
ENTRY_KEYS = {"queue_id", "pass", "site_class", "colocated", "confidence", "events", "note", "dop_identity",
              "dop_footprint"}


class Refused(ValueError):
    pass


def _panel_months(panels: Path | None, queue_id: str) -> tuple[set[str] | None, bool]:
    """(listed months, has pass-2 panel) of an item; (None, True) when no panels directory is given."""
    if panels is None:
        return None, True
    p1 = panels / queue_id / "pass1" / "panel.json"
    if not p1.exists():
        raise Refused(f"no panel for item {queue_id}")
    return set(json.loads(p1.read_text(encoding="utf-8"))["months"]), (panels / queue_id / "pass2" / "panel.json").exists()


def _check_entry(e: dict, months: set[str] | None) -> None:
    extra = set(e) - ENTRY_KEYS
    if extra:
        raise Refused(f"unknown keys {sorted(extra)}")
    if e.get("pass") not in (1, 2):
        raise Refused("pass must be 1 or 2")
    ev = e.get("events") or {}
    bad = sorted(set(ev) - set(EVENT_COLUMNS) - {c for c in ev if c.endswith("_conf")})
    if bad:
        raise Refused(f"unknown event keys {bad}")
    if months is not None:
        for k, v in ev.items():
            dated = k.endswith(("_month", "_earliest", "_latest")) and v and v not in SPECIAL_MONTHS
            if dated and (not is_month(v) or v not in months):
                raise Refused(f"{k}={v!r} is not a month of the panel")


def write(answers: list[dict], labeller: str, *, directory: Path | None = None, panels: Path | None = PANEL_DIR,
          now: str | None = None) -> dict:
    """Validate and append. Returns {"written": n_rows, "refused": [(queue_id, pass, reason)]}."""
    if panels is not None and not Path(panels).exists():
        panels = None
    rows = labels.read_all_rows(directory)
    if ((rows["labeller_id"] == labeller) & (rows["label_source"] != SOURCE) & (rows["record_type"] != "void")).any():
        raise ValueError(f"labeller {labeller!r} has author rows; model labels need their own labeller ID")
    first_label: dict[str, str] = {}  # queue_id -> pass-1 label_id of this labeller (store plus this file)
    eff = labels.effective_rows(rows)
    for _, r in eff[(eff["labeller_id"] == labeller) & ~eff["is_relabel"]].iterrows():
        first_label.setdefault(r["queue_id"], r["label_id"])
    dop_done = {(r["queue_id"], r["labeller_id"]) for _, r in labels.effective_dop_rows(rows).iterrows()}
    refused, written, refused_items = [], 0, set()
    for e in answers:
        q, ps = str(e.get("queue_id", "")), e.get("pass")
        try:
            if not q:
                raise Refused("entry without queue_id")
            if q in refused_items:
                raise Refused("an earlier entry of this item was refused")
            months, has_p2 = _panel_months(panels, q)
            _check_entry(e, months)
            common = {"queue_id": q, "labeller_id": labeller, "site_class": e.get("site_class"),
                      "colocated": e.get("colocated", "none"), "events": e.get("events") or {},
                      "confidence": e.get("confidence"), "note": e.get("note", ""),
                      "chip_stores": "model panel export", "directory": directory, "label_source": SOURCE, "now": now}
            if ps == 1:
                if q in first_label:
                    raise Refused("pass 1 already exists for this item and is immutable")
                first_label[q] = labels.append_label(**common)
            else:
                if q not in first_label:
                    raise Refused("pass 2 precedes pass 1 (no pass-1 row for this item and labeller)")
                if (q, labeller) in dop_done:
                    raise Refused("pass 2 already exists for this item")
                if not has_p2:
                    raise Refused("the item has no pass-2 panel (no DOP chip)")
                labels.append_dop_review(pass1_label_id=first_label[q], dop_identity=e.get("dop_identity"),
                                         dop_footprint=e.get("dop_footprint"), **common)
                dop_done.add((q, labeller))
            written += 1
        except (Refused, ValueError, labels.LockedError, labels.DuplicatePass1Error, TypeError) as exc:
            refused_items.add(q)
            refused.append((q, ps, str(exc)))
    return {"written": written, "refused": refused}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write")
    w.add_argument("--labeller", required=True)
    w.add_argument("--file", required=True, type=Path)
    w.add_argument("--panels", type=Path, default=PANEL_DIR)
    w.add_argument("--labels", type=Path, default=None, help="label store directory (default data/labels)")
    a = ap.parse_args(argv)
    data = json.loads(a.file.read_text(encoding="utf-8"))
    res = write(data["answers"] if isinstance(data, dict) else data, a.labeller, directory=a.labels, panels=a.panels)
    print(f"written rows: {res['written']}; refused entries: {len(res['refused'])}")
    for q, ps, why in res["refused"]:
        print(f"  refused {q} pass {ps}: {why}", file=sys.stderr)
    return 1 if res["refused"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
