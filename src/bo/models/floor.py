"""Precision floor of the Phase 4 evaluation (decision item 6, `docs/research/precision_floor.md`, assumption M10).

Why a floor. At a threshold chosen by maximising F1, a technology without any usable signal is flagged almost
everywhere: for a random subset that flags a share q of the targets, F1 = 2 q pi / (q + pi) rises with q, so the
maximiser drifts to "flag all", where recall is 1 at every site size and precision equals the share pi of positives
in the evaluation set. The synthetic no-signal class of `bo.models.synthetic` shows this: 66 of 111 negatives
flagged, recall 1.0, precision 0.43 (`results/models/synthetic_metrics.csv`, row ``pv``). A recall-versus-size curve
read at such an operating point is flat at 1 and would report a minimum detectable size below the smallest site.

The rule (`floor_check`). A technology-track cell has a reportable operating point only if, on the evaluation set:

1. at least ``MIN_DETECTIONS_FOR_FLOOR`` targets are detected (tp + fp);
2. precision >= ``PRECISION_FLOOR`` (0.5: at least as many true as false detections);
3. precision beats the no-signal detector: the lower bound of the block-bootstrap interval of precision minus pi
   (pi recomputed in every replicate) is above 0;
4. conditions 2 and 3 also hold when the negatives are restricted to signal-free negatives (author class
   ``none`` or ``other``: random and hard negatives), because a positive of the other technology can be ranked low
   through its own signal without any evidence for the technology in question.

Recall points, the recall-versus-size curve and the minimum detectable size of a cell that fails are written with
status ``below_precision_floor`` (counts kept, no detection limit claimed).

`simulate` gives the operating characteristic of the rule on the fold composition of the split
(`results/timeline/split_v1_summary.csv`): how often a no-signal detector would be reported, and how often a real one
passes. ``uv run python -m bo.models.floor`` writes `results/models/precision_floor_sim.csv` (synthetic design
calculation, not a result).
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.stats import norm

from bo import paths

from . import design
from .bootstrap import block_indices, replicate_draws
from .threshold import select_threshold

SIGNAL_FREE_CLASSES = ("none", "other")


def _prec_lift(tp: np.ndarray, fp: np.ndarray, pos: np.ndarray, n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    with np.errstate(invalid="ignore", divide="ignore"):
        prec = tp / (tp + fp)
        return prec, prec - pos / n


def _lift_lower(truth: np.ndarray, det: np.ndarray, blocks: pd.Series, n_boot: int, level: float, seed: int
                ) -> float:
    groups = block_indices(blocks)
    if len(groups) < 2:
        return float("nan")
    tp_b = np.array([(det[g] & truth[g]).sum() for g in groups], float)
    fp_b = np.array([(det[g] & ~truth[g]).sum() for g in groups], float)
    pos_b = np.array([truth[g].sum() for g in groups], float)
    n_b = np.array([len(g) for g in groups], float)
    draws = replicate_draws(len(groups), n_boot, seed)
    _, lift = _prec_lift(tp_b[draws].sum(1), fp_b[draws].sum(1), pos_b[draws].sum(1), n_b[draws].sum(1))
    lift = lift[np.isfinite(lift)]
    if not len(lift):
        return float("nan")
    return float(np.quantile(lift, (1 - level) / 2))


def _one(df: pd.DataFrame, n_boot: int, level: float, seed: int, floor: float, min_det: int) -> dict:
    t = df["truth"].astype(bool).to_numpy()
    d = df["detected"].astype(bool).to_numpy()
    if "dop_contradicted" in df:
        c = df["dop_contradicted"].fillna(False).astype(bool).to_numpy()
        t = t & ~c  # a contradicted detection is never a true positive (KICKOFF 6.0)
    tp, fp = int((d & t).sum()), int((d & ~t).sum())
    n, pos = len(t), int(t.sum())
    prec = tp / (tp + fp) if tp + fp else float("nan")
    pi = pos / n if n else float("nan")
    lo = _lift_lower(t, d, df["block_id"], n_boot, level, seed) if tp + fp >= min_det else float("nan")
    return {"n": n, "n_pos": pos, "tp": tp, "fp": fp, "n_detected": tp + fp, "precision": prec, "prevalence": pi,
            "lift": prec - pi if tp + fp else float("nan"), "lift_lo": lo,
            "evaluable": tp + fp >= min_det, "pass_floor": bool(tp + fp >= min_det and prec >= floor),
            "pass_lift": bool(np.isfinite(lo) and lo > 0)}


def floor_check(sites: pd.DataFrame, n_boot: int = design.N_BOOT, level: float = 0.95, seed: int = paths.SEED,
                floor: float = design.PRECISION_FLOOR, min_det: int = design.MIN_DETECTIONS_FOR_FLOOR,
                valid_threshold: bool = True) -> dict:
    """Floor rule for one cell. `sites`: one row per target with ``truth`` (0/1), ``detected``, ``block_id`` and
    ``site_class`` (author class of the item, for the signal-free negative set)."""
    d = sites[sites["truth"].notna()]
    out = {"floor": floor, "min_detections": min_det, "level": level}
    if not valid_threshold:
        return {**out, "status": "no_operating_point", "reportable": False}
    a = _one(d, n_boot, level, seed, floor, min_det)
    sf = d[(d["truth"] == 1) | d["site_class"].isin(SIGNAL_FREE_CLASSES)]
    b = _one(sf, n_boot, level, seed, floor, min_det)
    out.update({k: v for k, v in a.items()})
    out.update({f"sf_{k}": v for k, v in b.items()})
    if not a["evaluable"]:
        status = "too_few_detections"
    elif not (a["pass_floor"] and b["pass_floor"]):
        status = "below_precision_floor"
    elif not (a["pass_lift"] and b["pass_lift"]):
        status = "no_lift_over_prevalence"
    else:
        status = "pass"
    return {**out, "status": status, "reportable": status == "pass"}


# ---------------------------------------------------------------------------------------------------- simulation


def _fold_design() -> dict[str, tuple[int, int, int, int]]:
    """(dev targets, dev positives, test targets, test positives) per technology from the split summary (queue
    composition counts, registry-based design values; no label)."""
    s = pd.read_csv(paths.RESULTS / "timeline" / "split_v1_summary.csv")
    s = s[s["fold"] != "all"].astype({"fold": int})
    dev, test = s[s["fold"] != design.TEST_FOLD], s[s["fold"] == design.TEST_FOLD]
    out = {}
    for tech, col in (("battery", "n_battery"), ("pv", "n_pv")):
        out[tech] = (int(dev["n_sites"].sum()), int(dev[col].sum()), int(test["n_sites"].sum()), int(test[col].sum()))
    out["_test_blocks"] = (int(test["n_blocks"].sum()),) * 4
    return out


def _scores(rng, n, n_pos, d_pos, nosig_share):
    y = np.zeros(n, bool)
    y[rng.choice(n, n_pos, replace=False)] = True
    shift = np.where(y, d_pos, 0.0)
    if nosig_share > 0:
        ip = np.flatnonzero(y)
        shift[ip[rng.random(len(ip)) < nosig_share]] = 0.0
    return y, rng.normal(shift, 1.0)


def simulate(n_sim: int = 1000, n_boot: int = design.N_BOOT, seed: int = paths.SEED, aucs=(0.5, 0.6, 0.7, 0.8, 0.9, 0.95),
             prevalences=(None, 0.2, 0.5, 0.6), nosig_shares=(0.0, 0.31), level: float = 0.95) -> pd.DataFrame:
    """Operating characteristic of the rule. Site scores are binormal (negatives N(0,1), positives N(d,1),
    d = sqrt(2) Phi^-1(AUC)); a share of positives can carry no signal (the small-site tail). theta is chosen on the
    development composition (F1, with and without the dev-side floor), then applied to an independent test fold of
    the fold-0 composition with sites spread over its blocks; the rule is evaluated there."""
    lay = _fold_design()
    n_blocks = lay.pop("_test_blocks")[0]
    rng = np.random.default_rng(seed)
    a = (1 - level) / 2
    rows = []
    for tech, (n_dev, p_dev, n_te, p_te) in lay.items():
        for prev in prevalences:
            pd_, pt_ = (p_dev, p_te) if prev is None else (round(prev * n_dev), round(prev * n_te))
            blocks = np.arange(n_te) % n_blocks
            groups = [np.flatnonzero(blocks == b) for b in range(n_blocks)]
            draws = rng.integers(0, n_blocks, size=(n_boot, n_blocks))
            for auc in aucs:
                dpos = float(np.sqrt(2) * norm.ppf(auc))
                for nss in nosig_shares:
                    if auc == 0.5 and nss > 0:
                        continue
                    acc = {k: [] for k in ("flag_share", "precision", "recall", "rep_none", "rep_floor",
                                           "rep_lift", "rep_rule", "valid_dev_floor", "rep_rule_devfloor",
                                           "flat_recall")}
                    for _ in range(n_sim):
                        yd, sd = _scores(rng, n_dev, pd_, dpos, nss)
                        yt, st = _scores(rng, n_te, pt_, dpos, nss)
                        for variant, mp in (("plain", None), ("devfloor", design.PRECISION_FLOOR)):
                            th = select_threshold(yd, sd, min_precision=mp,
                                                  min_detections=design.MIN_DETECTIONS_FOR_FLOOR)
                            det = st >= th.theta
                            tp_b = np.array([(det[g] & yt[g]).sum() for g in groups], float)
                            fp_b = np.array([(det[g] & ~yt[g]).sum() for g in groups], float)
                            pos_b = np.array([yt[g].sum() for g in groups], float)
                            n_b = np.array([len(g) for g in groups], float)
                            tp, fp = tp_b.sum(), fp_b.sum()
                            ndet = tp + fp
                            prec = tp / ndet if ndet else np.nan
                            _, lift = _prec_lift(tp_b[draws].sum(1), fp_b[draws].sum(1), pos_b[draws].sum(1),
                                                 n_b[draws].sum(1))
                            lift = lift[np.isfinite(lift)]
                            lo = np.quantile(lift, a) if len(lift) else np.nan
                            ev = ndet >= design.MIN_DETECTIONS_FOR_FLOOR
                            pf = bool(ev and prec >= design.PRECISION_FLOOR)
                            pl = bool(ev and np.isfinite(lo) and lo > 0)
                            if variant == "plain":
                                acc["flag_share"].append(ndet / n_te)
                                acc["precision"].append(prec)
                                acc["recall"].append(tp / yt.sum())
                                acc["flat_recall"].append(tp / yt.sum() >= 0.95)
                                acc["rep_none"].append(bool(ndet > 0))
                                acc["rep_floor"].append(pf)
                                acc["rep_lift"].append(pl)
                                acc["rep_rule"].append(pf and pl)
                            else:
                                acc["valid_dev_floor"].append(th.valid)
                                acc["rep_rule_devfloor"].append(th.valid and pf and pl)
                    rows.append({"technology": tech, "prevalence_dev": pd_ / n_dev, "prevalence_test": pt_ / n_te,
                                 "prevalence_source": "split_v1 queue composition" if prev is None else "sensitivity",
                                 "auc": auc, "no_signal_positive_share": nss, "n_dev": n_dev, "n_test": n_te,
                                 "n_test_blocks": n_blocks, "n_sim": n_sim, "n_boot": n_boot,
                                 "mean_flag_share_plain": float(np.mean(acc["flag_share"])),
                                 "mean_precision_plain": float(np.nanmean(acc["precision"])),
                                 "mean_recall_plain": float(np.mean(acc["recall"])),
                                 "p_recall_ge_0.95_plain": float(np.mean(acc["flat_recall"])),
                                 "p_report_no_floor": float(np.mean(acc["rep_none"])),
                                 "p_report_floor_only": float(np.mean(acc["rep_floor"])),
                                 "p_report_lift_only": float(np.mean(acc["rep_lift"])),
                                 "p_report_rule": float(np.mean(acc["rep_rule"])),
                                 "p_dev_operating_point_with_floor": float(np.mean(acc["valid_dev_floor"])),
                                 "p_report_rule_with_dev_floor": float(np.mean(acc["rep_rule_devfloor"])),
                                 "precision_floor": design.PRECISION_FLOOR,
                                 "min_detections": design.MIN_DETECTIONS_FOR_FLOOR,
                                 "level": level,
                                 "interval": f"block bootstrap of the test fold, {100 * level:g} %, lower bound of "
                                             "precision minus pi",
                                 "quantity_type": "modelled",
                                 "data": "synthetic design calculation (no label, no imagery), not a result"})
    return pd.DataFrame(rows)


def negative_design() -> pd.DataFrame:
    """Queue negatives per stratum, confuser class and fold role (design counts from the queue and the fold file;
    no label is read). Shows how many hard negatives each evaluation set can hold."""
    q = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1.parquet", columns=["queue_id", "stratum",
                                                                                      "osm_category"])
    sp = pd.read_parquet(paths.PROCESSED / "splits" / "blocks_v1.parquet", columns=["queue_id", "fold"])
    m = q.merge(sp, on="queue_id")
    m = m[m["stratum"].isin(["hard_negative", "random_negative"])]
    m["confuser_class"] = m["osm_category"].fillna("random")
    m["role"] = np.where(m["fold"] == design.TEST_FOLD, "test fold 0", "development folds 1 to 4")
    out = m.groupby(["stratum", "confuser_class", "role"]).size().rename("n_queue_items").reset_index()
    out["quantity_type"] = "observed (queue composition counts)"
    return out


def main(argv: list[str] | None = None) -> None:
    """Default: the 95 % design file and the negative design counts. ``h1-level``: the same simulation at the level
    of the H1 primary cells (98.75 %, `design.cell_level`), design prevalence only (review B2)."""
    import argparse

    ap = argparse.ArgumentParser(description="precision floor simulation (synthetic design calculation)")
    ap.add_argument("what", nargs="?", choices=["design", "h1-level"], default="design")
    args = ap.parse_args(argv)
    if args.what == "h1-level":
        out = paths.RESULTS / "models" / "precision_floor_sim_h1_level.csv"
        df = simulate(prevalences=(None,), level=design.cell_level("fold0_all", "A"))
        df.to_csv(out, index=False)
        print(json.dumps({"written": [str(out.relative_to(paths.REPO_ROOT))], "rows": len(df)}))
        return
    out = paths.RESULTS / "models" / "precision_floor_sim.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    neg = paths.RESULTS / "models" / "precision_floor_negative_design.csv"
    negative_design().to_csv(neg, index=False)
    df = simulate()
    df.to_csv(out, index=False)
    print(json.dumps({"written": [str(x.relative_to(paths.REPO_ROOT)) for x in (out, neg)], "rows": len(df)}))


if __name__ == "__main__":
    main()
