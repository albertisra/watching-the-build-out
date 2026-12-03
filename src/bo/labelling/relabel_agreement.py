"""Blind-relabel agreement table `results/labels/relabel_agreement.csv` (analysis plan 5, schema v3 mapping in 13).

Pairs are the first pass-1 label and the first blind relabel of one labeller for one item (`consistency_pairs`).
Per technology (`battery`, `pv`, pooled `all`) and event the table holds:

n_pairs is the number of (site, labeller) pairs behind a value, or technology-pair rows for the pooled `all`
technology (a co-located item counts once per technology); n_sites counts distinct sites.

* `presence`: Cohen's kappa and the identical share of "technology present" (class or visible co-located
  technology); pairs where either answer is `unsure` are left out of presence.
* `class`: kappa and identical share of the six-way site class (technology `all` only).
* `clear`, `struct`, `complete`, `start_label`: share identical (within 0 months), share within 1 month, median
  absolute difference and bracket overlap share. `start_label` is the plan 13 mapping: the clear month, or the
  next visible event when clearing is `not_visible`. Only pairs where both answers carry the technology and a
  month enter. Two equal special values (`before_series`, `after_series`, `not_visible`) count as identical and as
  within 1 month; a dated month against a special value is a disagreement. The median and the bracket overlap use
  dated pairs only. A bracket is [earliest, latest], a point when the labeller set none.
* `phase`: linearly weighted kappa on the monthly phase (U, Cl, UC, Co from `schema.phase_sequence`) over the months
  of the pair spread, padded by one month each side; months undetermined in either answer are skipped.

Intervals: percentile 95 % bootstrap, B = `design.N_BOOT`, seed `bo.paths.SEED`. The unit is the 50 km block when
block ids are given and at least 10 blocks hold pairs, otherwise the site (plan 5, 10). No interval below
`design.MIN_N_INTERVAL` pairs. Quantity type: observed (author labels).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from bo import paths

from .agreement import consistency_pairs
from .labels import effective_rows, read_all_rows
from .schema import (
    EVENTS,
    NOT_VISIBLE,
    active_techs,
    is_month,
    month_index,
    phase_sequence,
)

MIN_BLIND_PAIRS = 30  # plan 5: 10 % of 300 round 1 sites. Separate from the plan 10 rule of no interval below n = 10.
MIN_BLOCKS_FOR_BLOCK_BOOTSTRAP = 10
TECH_NAME = {"bat": "battery", "pv": "pv"}
TABLE_COLUMNS = ["labels_sha256", "technology", "event", "metric", "estimate", "lo", "hi", "level", "n_pairs",
                 "n_sites", "n_units", "unit", "n_boot", "n_boot_valid", "pair_set", "n_blind_pairs", "min_pairs",
                 "quantity_type"]
# The self-relabel table has no pair minimum beyond 1 (plan 13 (d)); the model-author table needs MIN_BLIND_PAIRS.
# n_blind_pairs: number of blind relabel pairs (site, labeller) behind the whole table, after the pair filter;
# min_pairs: the minimum the table was built with. The Phase 4 gate (`bo.models.label_quality.load_agreement`)
# refuses a table unless both are at least MIN_BLIND_PAIRS (review r2 n1).


class TooFewBlindPairsError(RuntimeError):
    """Fewer blind relabel pairs than the minimum; the agreement is not computed."""


def _row_events(row: dict, tech: str, suffix: str) -> dict:
    return {f"{tech}_{e}_{f}": row.get(f"{tech}_{e}_{f}_{suffix}", "") or "" for e in EVENTS
            for f in ("month", "earliest", "latest")}


def _start_event(ev: dict, tech: str) -> tuple[str, str, str]:
    """(month, earliest, latest) of `start_label`: clear, else the next event when clearing is not_visible."""
    for e in EVENTS:
        m = ev.get(f"{tech}_{e}_month", "")
        if m != NOT_VISIBLE:
            return m, ev.get(f"{tech}_{e}_earliest", ""), ev.get(f"{tech}_{e}_latest", "")
    return NOT_VISIBLE, "", ""


def _present(site_class: str, colocated: str, tech: str) -> int:
    return int(tech in active_techs(site_class, colocated))


def _interval(m: str, lo: str, hi: str) -> tuple[int, int]:
    return month_index(lo or m), month_index(hi or m)


def build_long(pairs: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Per-pair rows for each metric family. Every frame carries `queue_id`, `labeller_id`."""
    cls, pres, mon, ph = [], [], [], []
    for _, p in pairs.iterrows():
        d = p.to_dict()
        key = {"queue_id": d["queue_id"], "labeller_id": d["labeller_id"]}
        cls.append({**key, "a": d["site_class_1"], "b": d["site_class_2"]})
        both_sure = "unsure" not in (d["site_class_1"], d["site_class_2"])
        # colocated is not in the pair frame; presence uses the class (co-located technology is read below if present)
        c1, c2 = d.get("colocated_1", "none") or "none", d.get("colocated_2", "none") or "none"
        for t in ("bat", "pv"):
            if both_sure:
                pres.append({**key, "tech": t, "a": _present(d["site_class_1"], c1, t),
                             "b": _present(d["site_class_2"], c2, t)})
            e1, e2 = _row_events(d, t, "1"), _row_events(d, t, "2")
            if not (t in active_techs(d["site_class_1"], c1) and t in active_techs(d["site_class_2"], c2)):
                continue
            for e in (*EVENTS, "start_label"):
                if e == "start_label":
                    a, b = _start_event(e1, t), _start_event(e2, t)
                else:
                    a = tuple(e1[f"{t}_{e}_{f}"] for f in ("month", "earliest", "latest"))
                    b = tuple(e2[f"{t}_{e}_{f}"] for f in ("month", "earliest", "latest"))
                if not a[0] or not b[0]:
                    continue
                dated = is_month(a[0]) and is_month(b[0])
                same_special = (not dated) and a[0] == b[0]
                diff = abs(month_index(a[0]) - month_index(b[0])) if dated else np.nan
                ov = np.nan
                if dated:
                    (l1, h1), (l2, h2) = _interval(*a), _interval(*b)
                    ov = float(max(l1, l2) <= min(h1, h2))
                mon.append({**key, "tech": t, "event": e, "identical": float(a[0] == b[0]),
                            "within1": float((dated and diff <= 1) or same_special), "diff": diff, "overlap": ov})
            months = _span(e1, e2, t)
            if months:
                s1 = phase_sequence(e1, t, months)
                s2 = phase_sequence(e2, t, months)
                k = np.zeros((4, 4))
                for x, y in zip(s1, s2):
                    if x >= 0 and y >= 0:
                        k[x, y] += 1
                if k.sum():
                    ph.append({**key, "tech": t, "k": k})
    return {"class": pd.DataFrame(cls), "presence": pd.DataFrame(pres), "month": pd.DataFrame(mon),
            "phase": pd.DataFrame(ph)}


def _span(e1: dict, e2: dict, tech: str) -> list[str]:
    idx = [month_index(v) for ev in (e1, e2) for k, v in ev.items() if k.startswith(tech) and is_month(v)]
    if not idx:
        return []
    out = []
    for i in range(min(idx) - 1, max(idx) + 2):
        out.append(f"{i // 12:04d}-{i % 12 + 1:02d}")
    return out


def kappa_from_confusion(k: np.ndarray, weights: str = "none") -> float:
    k = np.asarray(k, dtype=float)
    n = k.sum()
    if n == 0:
        return float("nan")
    r = k.shape[0]
    if weights == "linear":
        w = np.abs(np.subtract.outer(np.arange(r), np.arange(r))) / max(r - 1, 1)
    else:
        w = 1.0 - np.eye(r)
    obs = k / n
    exp = np.outer(obs.sum(1), obs.sum(0))
    den = (w * exp).sum()
    if den <= 0:
        return float("nan")
    return float(1.0 - (w * obs).sum() / den)


def _conf(a, b, cats) -> np.ndarray:
    ix = {c: i for i, c in enumerate(cats)}
    k = np.zeros((len(cats), len(cats)))
    for x, y in zip(a, b):
        k[ix[x], ix[y]] += 1
    return k


_CLASSES = ("battery", "PV", "battery+PV", "other", "none", "unsure")


def _metrics(long: dict[str, pd.DataFrame]) -> list[dict]:
    """Metric specs: technology, event, metric, frame, statistic function of a row-index array, and n function."""
    specs = []

    def add(tech, event, metric, frame, fn, nfn=None):
        if len(frame):
            specs.append({"technology": tech, "event": event, "metric": metric, "frame": frame.reset_index(drop=True),
                          "fn": fn, "nfn": nfn or (lambda f: len(f))})

    c = long["class"]
    if len(c):
        ca = c["a"].to_numpy()
        cb = c["b"].to_numpy()
        add("all", "class", "cohens_kappa", c, lambda f, i: kappa_from_confusion(_conf(ca[i], cb[i], _CLASSES)))
        add("all", "class", "share_identical", c, lambda f, i: float((ca[i] == cb[i]).mean()) if len(i) else np.nan)
    p = long["presence"]
    for tech in (*TECH_NAME, "all"):
        f = p if tech == "all" else p[p["tech"] == tech]
        if not len(f):
            continue
        a, b = f["a"].to_numpy(), f["b"].to_numpy()
        tn = TECH_NAME.get(tech, tech)
        add(tn, "presence", "cohens_kappa", f, lambda ff, i, a=a, b=b: kappa_from_confusion(_conf(a[i], b[i], (0, 1))))
        add(tn, "presence", "share_identical", f,
            lambda ff, i, a=a, b=b: float((a[i] == b[i]).mean()) if len(i) else np.nan)
    m = long["month"]
    for tech in (*TECH_NAME, "all"):
        for e in (*EVENTS, "start_label"):
            f = m[(m["event"] == e) & ((m["tech"] == tech) | (tech == "all"))]
            if not len(f):
                continue
            tn = TECH_NAME.get(tech, tech)
            ident, w1 = f["identical"].to_numpy(), f["within1"].to_numpy()
            diff, ov = f["diff"].to_numpy(), f["overlap"].to_numpy()
            add(tn, e, "share_identical", f, lambda ff, i, x=ident: float(x[i].mean()) if len(i) else np.nan)
            add(tn, e, "share_within_1_month", f, lambda ff, i, x=w1: float(x[i].mean()) if len(i) else np.nan)

            def _med(ff, i, x=diff):
                v = x[i][~np.isnan(x[i])]
                return float(np.median(v)) if len(v) else np.nan

            def _ovl(ff, i, x=ov):
                v = x[i][~np.isnan(x[i])]
                return float(v.mean()) if len(v) else np.nan
            add(tn, e, "median_abs_diff_months", f, _med, lambda ff, x=diff: int((~np.isnan(x)).sum()))
            add(tn, e, "bracket_overlap_share", f, _ovl, lambda ff, x=ov: int((~np.isnan(x)).sum()))
    ph = long["phase"]
    for tech in (*TECH_NAME, "all"):
        f = ph[(ph["tech"] == tech) | (tech == "all")] if len(ph) else ph
        if not len(f):
            continue
        ks = np.stack(f["k"].to_list())
        add(TECH_NAME.get(tech, tech), "phase", "weighted_kappa_linear", f,
            lambda ff, i, ks=ks: kappa_from_confusion(ks[i].sum(0), "linear") if len(i) else np.nan)
    return specs


def compute_agreement(rows: pd.DataFrame, *, blocks: dict[str, str] | None = None, n_boot: int | None = None,
                      level: float = 0.95, seed: int = paths.SEED, min_pairs: int = MIN_BLIND_PAIRS,
                      relabel_after_dop_seen: bool | None = None, labels_sha256: str = "") -> pd.DataFrame:
    """Agreement table from effective pass-1 rows (first labels and blind relabels, `effective_rows`).
    `relabel_after_dop_seen` None keeps all pairs, False only Sentinel-only repeats, True only after-DOP repeats.
    Raises `TooFewBlindPairsError` below `min_pairs` pairs (counted after the filter)."""
    from bo.models import design
    n_boot = design.N_BOOT if n_boot is None else n_boot
    pairs = consistency_pairs(rows)
    if relabel_after_dop_seen is not None and len(pairs):
        pairs = pairs[pairs["relabel_after_dop_seen"] == relabel_after_dop_seen].reset_index(drop=True)
    if len(pairs) < min_pairs:
        raise TooFewBlindPairsError(
            f"{len(pairs)} blind relabel pairs, at least {min_pairs} are needed (plan 5 expects about 10 % of the "
            "300 round 1 sites); label and relabel more items before computing the agreement")
    # colocated is part of the content columns but not of consistency_pairs; add it from the rows
    first = rows[~rows["is_relabel"]].groupby(["queue_id", "labeller_id"]).head(1)
    again = rows[rows["is_relabel"]].groupby(["queue_id", "labeller_id"]).head(1)
    for suffix, src in (("1", first), ("2", again)):
        pairs = pairs.merge(src[["queue_id", "labeller_id", "colocated"]].rename(columns={"colocated": f"colocated_{suffix}"}),
                            on=["queue_id", "labeller_id"], how="left")
    return _table_from_pairs(pairs, blocks=blocks, n_boot=n_boot, level=level, seed=seed, min_pairs=min_pairs,
                             pair_set={None: "all", False: "sentinel_only", True: "after_dop_seen"}[relabel_after_dop_seen],
                             quantity_type="observed (author labels)", labels_sha256=labels_sha256)


def _table_from_pairs(pairs: pd.DataFrame, *, blocks, n_boot, level, seed, min_pairs, pair_set, quantity_type,
                      labels_sha256) -> pd.DataFrame:
    """Metric table for pair rows with `_1` and `_2` columns (`consistency_pairs` layout plus `colocated_1/2`)."""
    from bo.models import design
    long = build_long(pairs)
    specs = _metrics(long)

    sites = sorted(pairs["queue_id"].unique())
    blk = {s: (blocks or {}).get(s) for s in sites}
    use_blocks = bool(blocks) and all(isinstance(v, str) for v in blk.values()) \
        and len({*blk.values()}) >= MIN_BLOCKS_FOR_BLOCK_BOOTSTRAP
    unit_of = blk if use_blocks else {s: s for s in sites}
    units = sorted(set(unit_of.values()))
    unit_ix = {u: j for j, u in enumerate(units)}
    draws = np.random.default_rng(seed).integers(0, len(units), size=(n_boot, len(units)))
    a = (1.0 - level) / 2.0

    out = []
    for sp in specs:
        f = sp["frame"]
        n = int(sp["nfn"](f))
        est = float(sp["fn"](f, np.arange(len(f))))
        row_unit = f["queue_id"].map(lambda s: unit_ix[unit_of[s]]).to_numpy()
        per_unit = [np.flatnonzero(row_unit == j) for j in range(len(units))]
        lo = hi = float("nan")
        valid = 0
        n_units = len({*row_unit})
        n_sites = int(f["queue_id"].nunique())
        if min(n, n_sites) >= design.MIN_N_INTERVAL and n_units >= 2:
            vals = []
            for d in draws:
                idx = np.concatenate([per_unit[j] for j in d])
                v = sp["fn"](f, idx)
                if v is not None and np.isfinite(v):
                    vals.append(v)
            valid = len(vals)
            if vals:
                lo, hi = (float(x) for x in np.quantile(vals, [a, 1.0 - a]))
        out.append({"labels_sha256": labels_sha256, "technology": sp["technology"], "event": sp["event"],
                    "metric": sp["metric"], "estimate": est, "lo": lo, "hi": hi, "level": level, "n_pairs": n,
                    "n_sites": n_sites, "n_units": n_units, "unit": "block" if use_blocks else "site",
                    "n_boot": n_boot if valid else 0, "n_boot_valid": valid,
                    "pair_set": pair_set,
                    "n_blind_pairs": len(pairs), "min_pairs": int(min_pairs), "quantity_type": quantity_type})
    return pd.DataFrame(out, columns=TABLE_COLUMNS)


MODEL_AUTHOR_FILE = "model_author_agreement.csv"


def model_author_pairs(rows: pd.DataFrame, author: str, model: str, items: set[str]) -> pd.DataFrame:
    """Pairs (author first label `_1`, model first label `_2`) for `items`, from effective pass-1 rows. Only rows
    of the two labellers with the right `label_source` count; blind relabels are not used. `labeller_id` of a pair is
    the model labeller."""
    from .agreement import _PAIR_COLUMNS

    r = rows[~rows["is_relabel"] & rows["queue_id"].isin(items)]
    a = r[(r["labeller_id"] == author) & (r["label_source"] == "author")].groupby("queue_id").head(1).set_index("queue_id")
    m = r[(r["labeller_id"] == model) & (r["label_source"] == "model")].groupby("queue_id").head(1).set_index("queue_id")
    out = []
    for q in sorted(set(a.index) & set(m.index)):
        out.append({"queue_id": q, "labeller_id": model, "relabel_after_dop_seen": False,
                    **{f"{c}_1": a.loc[q, c] for c in (*_PAIR_COLUMNS, "colocated")},
                    **{f"{c}_2": m.loc[q, c] for c in (*_PAIR_COLUMNS, "colocated")}})
    return pd.DataFrame(out)


def compute_model_author_agreement(rows: pd.DataFrame, author: str, model: str, items: set[str], *,
                                   blocks: dict[str, str] | None = None, n_boot: int | None = None,
                                   level: float = 0.95, seed: int = paths.SEED, min_pairs: int = MIN_BLIND_PAIRS,
                                   labels_sha256: str = "") -> pd.DataFrame:
    """The relabel-agreement metrics for the model labeller against the author on `items` (fold 0). Raises
    `TooFewBlindPairsError` below `min_pairs` pairs. Columns `n_blind_pairs` counts the model-author pairs."""
    from bo.models import design
    pairs = model_author_pairs(rows, author, model, items)
    if len(pairs) < min_pairs:
        raise TooFewBlindPairsError(f"{len(pairs)} model-author pairs on the given items, at least {min_pairs} are needed")
    return _table_from_pairs(pairs, blocks=blocks, n_boot=design.N_BOOT if n_boot is None else n_boot, level=level,
                             seed=seed, min_pairs=min_pairs, pair_set="all",  # the Phase 4 gate reads pooled rows of pair_set "all"
                             quantity_type="agreement of detected model labels with observed author labels",
                             labels_sha256=labels_sha256)


def run_model_author(author: str | None = None, model: str = "ai_v2", labels_dir: Path | None = None,
                     out_path: Path | None = None, *, splits=None, fold: int = 0, min_pairs: int = MIN_BLIND_PAIRS,
                     n_boot: int | None = None) -> Path:
    """Write `results/labels/model_author_agreement.csv` for the fold-`fold` items of `splits` (default
    `bo.models.splits.load_splits()`). `author` None (the default) auto-detects the author's labeller id
    (`bo.models.label_sources.author_id`: the only labeller whose rows are author rows, so a personal id such as
    "AI" works like "author"; two human ids stop the run). Never writes into the label store. As for `run`, a
    minimum below the registered one may not write under results/."""
    from bo.models import label_quality
    from bo.models.label_sources import author_id
    from bo.models.splits import load_splits
    labels_dir = labels_dir or paths.LABELS
    if author is None:
        author = author_id(labels_dir, None)
    out_path = Path(out_path) if out_path else paths.RESULTS / "labels" / MODEL_AUTHOR_FILE
    if min_pairs < MIN_BLIND_PAIRS and out_path.resolve().is_relative_to(paths.RESULTS.resolve()):
        raise ValueError(f"min_pairs {min_pairs} is below the registered minimum {MIN_BLIND_PAIRS}")
    s = load_splits() if splits is None else splits
    items = set(s.loc[s["fold"] == fold, "queue_id"])
    blocks = dict(zip(s["queue_id"], s["block_id"].astype(str)))
    rows = effective_rows(read_all_rows(labels_dir))
    table = compute_model_author_agreement(rows, author, model, items, blocks=blocks, n_boot=n_boot,
                                           min_pairs=min_pairs, labels_sha256=label_quality.pass1_store_sha256(labels_dir))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(out_path, index=False)
    return out_path


def run(labels_dir: Path | None = None, out_path: Path | None = None, *, min_pairs: int = 1,
        n_boot: int | None = None, blocks: dict[str, str] | None = None) -> Path:
    """Compute the table on the store in `labels_dir` and write it (default `results/labels/relabel_agreement.csv`).
    Also writes the Sentinel-only repeat subset next to it when it has enough pairs. Never writes into the store.
    Author-only self-relabel table (`label_source=author`; plan 13, 2026-11-20, part (d)): written at any n of at least
    1 (`n_pairs` and `n_blind_pairs` state n in every row), intervals only from n = 10 (`design.MIN_N_INTERVAL`)."""
    from bo.models import label_quality
    labels_dir = labels_dir or paths.LABELS
    out_path = Path(out_path) if out_path else label_quality.agreement_path()
    if min_pairs < 1:
        raise ValueError("min_pairs must be at least 1")
    sha = label_quality.pass1_store_sha256(labels_dir)
    rows = effective_rows(read_all_rows(labels_dir))
    rows = rows[rows["label_source"] == "author"].reset_index(drop=True)  # model rows never enter the self-relabel table
    table = compute_agreement(rows, blocks=blocks, n_boot=n_boot, min_pairs=min_pairs, labels_sha256=sha)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(out_path, index=False)
    try:
        sub = compute_agreement(rows, blocks=blocks, n_boot=n_boot, min_pairs=min_pairs,
                                relabel_after_dop_seen=False, labels_sha256=sha)
        sub.to_csv(out_path.with_name(out_path.stem + "_sentinel_only.csv"), index=False)
    except TooFewBlindPairsError:
        pass
    return out_path


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n-boot", type=int, default=None)
    ap.add_argument("--model-vs-author", metavar="MODEL_LABELLER", default=None,
                    help="write results/labels/model_author_agreement.csv for the fold-0 items instead")
    ap.add_argument("--author", default=None, help="author labeller id; default: auto-detect the store's one human id")
    args = ap.parse_args(argv)
    if args.model_vs_author:
        try:
            print(f"wrote {run_model_author(args.author, args.model_vs_author, n_boot=args.n_boot)}")
        except TooFewBlindPairsError as exc:
            print(f"refused: {exc}")
            return 1
        return 0
    blocks = None
    try:
        from bo.models.splits import load_splits
        s = load_splits()
        blocks = dict(zip(s["queue_id"], s["block_id"].astype(str)))
    except (OSError, ValueError, KeyError) as exc:  # splits absent: site bootstrap (plan 5)
        print(f"block ids not available ({type(exc).__name__}); using the site bootstrap")
    try:
        p = run(n_boot=args.n_boot, blocks=blocks)
    except TooFewBlindPairsError as exc:
        print(f"refused: {exc}")
        return 1
    print(f"wrote {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
