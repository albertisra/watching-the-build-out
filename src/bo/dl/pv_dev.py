"""PV track after deviation DV-PV1 (docs/analysis_plan.md Section 13, entry of 2026-12-12), parts (a) to (c).

The pre-registered `bo.dl.pv.summarise` stopped on the 17.3 rule "run-mean average precision >= 0.99"
(results/dl/pv_meta.json) and wrote no table. DV-PV1 keeps that stop on record and continues as follows:

(a) No confirmatory Task A reading: `taskA_sc_works` and `taskA_sc_minus_gbt` enter the Holm family with p = 1 and the
    result "not read (stop rule fired)".
(b) Task A tables from the existing parts, labelled exploratory because pooled results were seen: the 17.3 metrics by
    source (queue, pool, PV1), pooled and queue plus pool, by capacity class (1 to 5 MW is the headline stratum) and
    by negative category, with ROC AUC and the AP lift over the positive share added. Every cell lists the 17.3 stop
    conditions that hold for it.
(c) `readings` writes `pv_primary_readings.csv` with `bo.dl.pv.holm` and `bo.dl.pv.reading_lead` over the family of
    four, once the orchestrator has run `python -m bo.dl.pv lead` (this module never reads a registry date).

Every metric, threshold, interval and reading is the `bo.dl.pv` function of 17.3 (reused, not reimplemented):
`recall_at_fpr`, `binary_metrics`, `boot_draws`, `run_mean` semantics, `p_two_sided`, `holm`, `reading_lead`,
`reading_works`, `population_masks`, `load_parts`, `load_folds`, `frozen_targets`, `check_freeze`. The only new
quantity is the AP lift (AP - share) / (1 - share). `bo.dl.pv` and every frozen file stay unchanged; every stage
starts with `check_freeze(require_manifest=True)`. Fold 0 is never loaded: the fold table, the target table and
every part pass `bo.dl.pv.assert_dev_only`, and every scored site must be a development site of the base table.

DV-PV1b (Section 13, second entry of 2026-12-12) amends this: part (d) of DV-PV1 is withdrawn (17.5 stands), the
audit's two simple baselines join the exploratory Task A tables (`vv_median`: the last-12-month chip median of
Sentinel-1 VV alone; `lr5`: logistic regression on the last-12-month chip medians of VV, VH, B11, B08 and B04; both
fitted out of fold on the 17.2 splits, training folds only), `falsedet` writes the post-hoc Task B false-detection
check (M3 (i)) and every lead reading carries the M3 (ii) caveat.

CLI:
    uv run python -m bo.dl.pv_dev baselines  # out-of-fold vv_median and lr5 scores (private store; loads imagery)
    uv run python -m bo.dl.pv_dev taskA      # results/dl/pv_dev_taskA_{summary,by_group,contrasts}.csv
    uv run python -m bo.dl.pv_dev falsedet   # results/dl/pv_dev_taskB_false_detections.csv
    uv run python -m bo.dl.pv_dev readings   # results/dl/pv_primary_readings.csv (needs pv_taskB_lead.csv)
    uv run python -m bo.dl.pv_dev labelsel   # results/dl/pv_dev_label_selection.csv (17.1/17.3 [P], computed late)
    uv run python -m bo.dl.pv_dev timingtails  # results/dl/pv_dev_taskB_timing_tails.csv (review pv-results M2)
    uv run python -m bo.dl.pv_dev extra      # results/dl/pv_dev_taskA_extra.csv (17.3 [P] secondary, computed late)
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings

import numpy as np
import pandas as pd

from bo import paths
from bo.dl import pv
from bo.models.guards import LeakageError
from bo.timeline.guard import CircularityError

DEV_TAG = "; exploratory after DV-PV1 (pooled results seen)"
QT_DEV = pv.QT + DEV_TAG
NOT_READ = "not read (stop rule fired)"
TASK_A_READINGS = ("taskA_sc_works", "taskA_sc_minus_gbt")
HEADLINE_CAP = "1-5 MW"

# Populations of DV-PV1 (b): positives plus confuser negatives (17.3 primary definition), pooled and within source.
POPULATIONS = ("primary_confuser_negatives", "within_queue", "within_pool", "within_pv_ee", "within_queue_pool")
METRICS = ("recall_at_fpr05", "average_precision", "roc_auc", "positive_share", "ap_lift", "macro_f1")
CONTRAST_PAIRS = (("sc", "gbt"), ("pt", "sc"), ("pt", "gbt"), ("sc", "lr5"), ("sc", "vv_median"))
CONTRAST_METRICS = ("recall_at_fpr05", "average_precision", "roc_auc", "macro_f1")


LEAD_FILE = pv.OUT_DIR / "pv_taskB_lead.csv"

# DV-PV1b baselines (audit docs/reviews/pv-leakage-audit.md, I3; feature definitions of the audit script a06).
BASELINE_ARMS = ("vv_median", "lr5")
BASELINE_MONTHS = 12
BASELINE_FEATURES = {"vv_median": ("VV_med_last12",),
                     "lr5": ("VV_med_last12", "VH_med_last12", "B11_med_last12", "B08_med_last12", "B04_med_last12")}
BASELINE_ALLOW = frozenset(f"{c}_med_last{BASELINE_MONTHS}" for c in pv.CHANNELS)  # circularity allow-list
BASELINE_FILE = pv.CACHE_DIR / "pv_dev_baseline_scores.parquet"  # per-site scores: private store
BASELINE_SEED_R = 0

# Review pv-results M4: pre-registered label-selection checks of 17.1 and 17.3, never computed by `summarise`.
LATE_TAG = "pre-registered (17.3), computed late after review pv-results M4"
QT_LATE = pv.QT + "; " + LATE_TAG
CONFLICT_RULE = "conflict_registry_pv_label_none"
LABELSEL_POPULATIONS = ("registry_osm", "sensitivity_registry_decides", "sensitivity_pure_visibility")

# Review pv-results M2: step-1 timing tails.
TAIL_LIMITS = (12, 24)
SIGNED_BINS = (("<= -12", -np.inf, -12), ("-11 to -3", -12, -3), ("-2 to 2", -3, 2), (">= 3", 2, np.inf))

# DV-PV1b (M3): Task B false detections and the lead caveat.
FALSEDET_ARM, FALSEDET_TAU = "sc", pv.TAU
DECODED_PV = ("detected", "left_censored")
PLANNED_RULE = "registry_planned"  # frozen target table label rule (identity filter; no registry date)
LEAD_CAVEAT = ("DV-PV1b (M3)(ii), added after the leakage audit: pre-construction site context separates PV sites "
               "from confusers (audit I2, AUC 0.944) and can pull the detected month D earlier, which biases L_R and "
               "L_C upward; the 17.4 reading rule is unchanged")


# ------------------------------------------------------------------------------------------- metrics


def ap_lift(ap: float, share: float) -> float:
    """Average precision above the positive share as a fraction of the distance to 1: (AP - share) / (1 - share).
    0 = no better than a random ranking, 1 = perfect ranking; NaN if the share is 1 or either input is missing."""
    if not (np.isfinite(ap) and np.isfinite(share)) or share >= 1.0:
        return float("nan")
    return float((ap - share) / (1.0 - share))


def cell_metrics(y: np.ndarray, s: np.ndarray) -> dict:
    """`bo.dl.pv.binary_metrics` plus the positive share and the AP lift."""
    m = pv.binary_metrics(y, s)
    share = float(np.mean(np.asarray(y).astype(int))) if len(y) else float("nan")
    m["positive_share"] = share
    m["ap_lift"] = ap_lift(m["average_precision"], share)
    return m


def run_mean_metrics(y: np.ndarray, scores: list[np.ndarray], idx: np.ndarray | None = None,
                     metrics=METRICS) -> np.ndarray:
    """Run mean (NaN-skipping, as `bo.dl.pv.run_mean`) of each metric on rows `idx`."""
    idx = np.arange(len(y)) if idx is None else idx
    vals = np.array([[cell_metrics(y[idx], s[idx])[k] for k in metrics] for s in scores], float)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmean(vals, axis=0)


def replicate_metrics(y: np.ndarray, scores_by_arm: dict, groups: np.ndarray, n_boot: int, seed: int,
                      metrics=METRICS) -> tuple[dict, int]:
    """Run-mean metrics of every arm on the same whole-block draws (`bo.dl.pv.boot_draws`), so that per-arm intervals
    match `bo.dl.pv.paired_interval(stat, y, a, [], ...)` and arm differences are paired as in 17.3. A replicate
    without a positive or a negative is dropped and counted (as `bo.dl.pv.boot_values`)."""
    out = {arm: [] for arm in scores_by_arm}
    dropped = 0
    for idx in pv.boot_draws(groups, n_boot, seed):
        yy = y[idx]
        if yy.min() == yy.max():
            dropped += 1
            continue
        for arm, sc in scores_by_arm.items():
            out[arm].append(run_mean_metrics(y, sc, idx, metrics))
    return {arm: np.asarray(v, float).reshape(-1, len(metrics)) for arm, v in out.items()}, dropped


def percentile_interval(values: np.ndarray, dropped: int, n_boot: int, level: float = 0.95) -> tuple[float, float]:
    """Percentile interval; NaN if more than `bo.dl.pv.DROP_MAX` of the replicates were dropped (17.3)."""
    v = np.asarray(values, float)
    v = v[np.isfinite(v)]
    if dropped > pv.DROP_MAX * n_boot or not len(v):
        return float("nan"), float("nan")
    q = (1 - level) / 2
    return float(np.quantile(v, q)), float(np.quantile(v, 1 - q))


def interval_allowed(n: int, n_blocks: int) -> bool:
    """17.3 (review m2): block intervals where n >= 10 and blocks >= 5, points otherwise."""
    return n >= pv.MIN_N and n_blocks >= pv.MIN_BLOCKS


# ------------------------------------------------------------------------------------------ stop flags


def cell_stop_flags(arm: str, ap_run_mean: float, r05_by_arm: dict, recall_1to5: float, n_1to5: int,
                    probe_stop: bool) -> list[str]:
    """The 17.3 stop conditions that hold for one (arm, population) cell. The AP condition is evaluated in every cell
    (17.3 names the queue rows, the primary population and queue plus pool); the 1 to 5 MW condition applies to
    detector arms with at least 10 positives in the class; the |SC - GBt| condition to the sc and gbt cells; the
    cue condition to the GB-mask and GB-cues cells; the source-probe condition is global. Part-level conditions
    (fold-0, test-role or out-of-fold rows, a site scored twice) raise in `bo.dl.pv.load_parts` instead."""
    flags = []
    if np.isfinite(ap_run_mean) and ap_run_mean >= pv.STOP_AP_QUEUE:
        flags.append(f"run-mean AP >= {pv.STOP_AP_QUEUE}")
    if arm not in pv.CUE_ARMS and n_1to5 >= pv.MIN_N and np.isfinite(recall_1to5) and recall_1to5 >= 1.0:
        flags.append("recall 1.0 in the 1-5 MW class")
    if arm in ("sc", "gbt") and {"sc", "gbt"} <= set(r05_by_arm) \
            and abs(r05_by_arm["sc"] - r05_by_arm["gbt"]) >= pv.STOP_DELTA:
        flags.append(f"|sc - gbt| >= {pv.STOP_DELTA} in recall at FPR 0.05")
    if arm in pv.CUE_ARMS and "sc" in r05_by_arm and arm in r05_by_arm \
            and r05_by_arm["sc"] - r05_by_arm[arm] < pv.MEANINGFUL:
        flags.append(f"{arm} within {pv.MEANINGFUL} of sc in recall at FPR 0.05")
    if probe_stop:
        flags.append(f"source probe on negatives AUC >= {pv.SOURCE_AUC_STOP}")
    return flags


# -------------------------------------------------------------------------------------------- inputs


def build_base(folds: pd.DataFrame, targets: pd.DataFrame, manifest_ids) -> pd.DataFrame:
    """The evaluation base of `bo.dl.pv.summarise`: fold table joined to the frozen targets, restricted to the
    manifest, development folds only (raises `LeakageError` on any fold-0 or missing fold)."""
    pv.assert_dev_only(folds)
    pv.assert_dev_only(targets)
    tg = targets.drop(columns=["source", "fold", "block_id", "registry_ref", "cap_class", "category"])
    base = folds.merge(tg, on="pv_id", validate="1:1")
    base = base[base.pv_id.isin(set(manifest_ids))].reset_index(drop=True)
    base["reg_osm_target"] = np.where(base.reg_osm_positive.astype(bool), 1.0,
                                      np.where(base.target.eq(0), 0.0, np.nan))
    pv.assert_dev_only(base)
    return base


def dev_population_masks(base: pd.DataFrame) -> dict:
    """`bo.dl.pv.population_masks` plus within queue and within pool (positives plus confuser negatives)."""
    m = pv.population_masks(base)
    prim = m["primary_confuser_negatives"][0]
    m["within_queue"] = (prim & base.source.eq("queue"), "target")
    m["within_pool"] = (prim & base.source.eq("pool"), "target")
    return {k: m[k] for k in POPULATIONS}


def scores_by_run(parts: pd.DataFrame, base: pd.DataFrame) -> list[pd.Series]:
    """Per run: P(PV) by pv_id. Every scored site must be a development site of the base (fold guard)."""
    pv.assert_dev_only(parts)
    if (pd.to_numeric(parts["fold"]) == 0).any():
        raise LeakageError("pv_dev: a part holds a fold-0 row")
    known = base.set_index("pv_id")["fold"]
    sub = parts[parts.pv_id.isin(known.index)]
    if (sub["fold"].to_numpy() != known.loc[sub.pv_id].to_numpy()).any():
        raise LeakageError("pv_dev: a part row is scored outside its fold")
    return [g.set_index("pv_id")["p_pv"] for _, g in parts.groupby("seed_r")]


def load_inputs() -> tuple[pd.DataFrame, dict]:
    pv.check_freeze(require_manifest=True)
    ids_all = json.loads(pv.MANIFEST.read_text())["pv_ids"]
    base = build_base(pv.load_folds(), pv.frozen_targets(), ids_all)
    runs = {}
    for arm in pv.ARMS:
        d = pv.load_parts(arm)
        if len(d):
            runs[arm] = scores_by_run(d, base)
    for arm in BASELINE_ARMS:
        runs[arm] = scores_by_run(load_baseline_parts(arm), base)
    return base, runs


def baseline_feature_table(x: np.ndarray, mask: np.ndarray, months: int = BASELINE_MONTHS,
                           chunk: int = 64) -> pd.DataFrame:
    """Per site and channel: median over the valid pixels of the last `months` months (audit a06). S2 channels use
    the S2 validity mask (mask[:, :, 0]), S1 channels the S1 mask (mask[:, :, 1]); NaN if no valid pixel."""
    n, t = x.shape[:2]
    cols = {f"{c}_med_last{months}": np.full(n, np.nan) for c in pv.CHANNELS}
    for a in range(0, n, chunk):
        b = min(a + chunk, n)
        m = mask[a:b, t - months:].astype(bool)
        for ci, c in enumerate(pv.CHANNELS):
            sens = 0 if ci < len(pv.CHANNELS) - 2 else 1
            v = np.where(m[:, :, sens], x[a:b, t - months:, ci].astype(np.float32), np.nan)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                cols[f"{c}_med_last{months}"][a:b] = np.nanmedian(v.reshape(b - a, -1), axis=1)
    return pd.DataFrame(cols)


def assert_baseline_inputs(names) -> list[str]:
    """Circularity guard for the baselines: only imagery channel medians on the allow-list."""
    from bo.dl.guards import assert_no_registry_columns

    names = [str(c) for c in names]
    bad = [c for c in names if c not in BASELINE_ALLOW]
    if bad:
        raise CircularityError(f"baseline inputs not on the allow-list: {bad}")
    assert_no_registry_columns(names, "PV baseline input")
    return names


def baseline_model():
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                         LogisticRegression(max_iter=1000, random_state=paths.SEED))


def baseline_oof(feats: pd.DataFrame, y: np.ndarray, folds: np.ndarray) -> dict:
    """Out-of-fold P(PV) per baseline arm on the 17.2 splits: fit on the labelled rows of the other development folds
    (`bo.dl.pv.splits_rows`), score every row of the held-out fold. Imputation and scaling are fitted inside."""
    pv.assert_splits_dev(np.unique(folds))
    out = {}
    for arm, cols in BASELINE_FEATURES.items():
        assert_baseline_inputs(cols)
        p = np.full(len(y), np.nan)
        for k in pv.DEV_FOLDS:
            tr, sc = pv.splits_rows(y, folds, k)
            if not len(sc):
                continue
            if np.intersect1d(tr, sc).size or (folds[tr] == k).any():
                raise LeakageError("baseline: a training row in the held-out fold")
            m = baseline_model().fit(feats.iloc[tr][list(cols)], y[tr])
            p[sc] = m.predict_proba(feats.iloc[sc][list(cols)])[:, 1]
        out[arm] = p
    return out


def run_baselines() -> pd.DataFrame:
    """Load the development imagery (fold 0 never loaded: `bo.dl.pv.load_arrays`), compute the audit features and
    write the out-of-fold baseline scores in the part layout (pv_id, fold, source, arm, seed_r, p_pv)."""
    pv.check_freeze(require_manifest=True)
    x, mask, table, months = pv.load_arrays()
    pv.assert_dev_only(table)
    if str(months[-1]) != pv.SERIES_END:
        raise ValueError("month axis differs from the pre-registered series (last month)")
    feats = baseline_feature_table(x, mask)
    del x, mask
    y = table["target"].fillna(-1).astype(int).to_numpy()
    folds = table["fold"].astype(int).to_numpy()
    oof = baseline_oof(feats, y, folds)
    parts = pd.concat([pd.DataFrame({"pv_id": table.pv_id, "fold": folds, "source": table.source, "arm": arm,
                                     "seed_r": BASELINE_SEED_R, "p_pv": p}) for arm, p in oof.items()],
                      ignore_index=True)
    pv.assert_dev_only(parts)
    parts.to_parquet(BASELINE_FILE, index=False)
    return parts


def load_baseline_parts(arm: str) -> pd.DataFrame:
    if not BASELINE_FILE.exists():
        raise RuntimeError("no baseline scores: run `python -m bo.dl.pv_dev baselines` first (DV-PV1b)")
    d = pd.read_parquet(BASELINE_FILE)
    d = d[d.arm == arm].reset_index(drop=True)
    pv.assert_dev_only(d)
    if d.groupby("seed_r")["pv_id"].apply(lambda s: s.duplicated().any()).any():
        raise LeakageError(f"{arm}: a site scored twice within one run")
    return d


def source_probe_stop() -> bool:
    f = pv.OUT_DIR / "pv_source_probe.csv"
    if not f.exists():
        raise RuntimeError("run `python -m bo.dl.pv probe` before the DV-PV1 tables (review M3)")
    sp = pd.read_csv(f).set_index("population")
    return str(sp.loc["negatives_only", "reading"]).startswith("stop")


# ----------------------------------------------------------------------------------------- Task A


def _share_above(runs: list[pd.Series], thr: list[float], sites) -> np.ndarray:
    """Per site: share of runs scored strictly above that run's threshold (`summarise.above`)."""
    v = [s.reindex(sites).to_numpy(float) > t for s, t in zip(runs, thr, strict=True)]
    return np.mean(v, axis=0)


def _group_row(arm, grouping, level, statistic, g, val, threshold_population) -> dict:
    """`summarise.share_row`: mean share above the threshold with a 50 km block bootstrap (B = 2,000)."""
    row = {"arm": arm, "threshold_population": threshold_population, "grouping": grouping, "level": str(level),
           "statistic": statistic, "n": len(g), "n_blocks": int(g.block_id.nunique()),
           "value": float(val.mean()) if len(val) else float("nan"), "block_lo": float("nan"),
           "block_hi": float("nan"), "headline": grouping == "cap_class" and level == HEADLINE_CAP}
    if interval_allowed(len(g), g.block_id.nunique()):
        bs = [val[j].mean() for j in pv.boot_draws(g.block_id.to_numpy(), pv.N_BOOT, paths.SEED)]
        row["block_lo"], row["block_hi"] = float(np.quantile(bs, 0.025)), float(np.quantile(bs, 0.975))
    return row


def population_cells(base: pd.DataFrame, runs: dict, pops: dict, probe_stop: bool, n_boot: int = pv.N_BOOT
                     ) -> tuple[list, list, dict]:
    """Per (arm, population) cell: run-mean metrics with 95 % block intervals, stop flags, and the paired contrasts;
    also each run's threshold at FPR 0.05 per population."""
    rows, con = [], []
    thresholds = {}  # (population, arm) -> per-run thresholds
    for name, (sel, col) in pops.items():
        pa, py, pb = pv._pop(base, sel, col)
        if not len(pa) or len(set(py.tolist())) < 2:
            continue
        ids = pa.pv_id.to_numpy()
        scores = {arm: pv._scores_for(r, ids) for arm, r in runs.items()}
        point = {arm: dict(zip(METRICS, run_mean_metrics(py, sc), strict=True)) for arm, sc in scores.items()}
        r05 = {arm: p["recall_at_fpr05"] for arm, p in point.items()}
        nb = int(pd.Series(pb).nunique())
        ok = interval_allowed(len(py), nb)
        reps, dropped = replicate_metrics(py, scores, pb, n_boot, paths.SEED) if ok else ({}, 0)
        onepv = pa[(py == 1) & pa.cap_class.eq(HEADLINE_CAP).to_numpy()].pv_id.to_numpy()
        for arm, sc in scores.items():
            thr = [pv.recall_at_fpr(py, v)[1] for v in sc]
            thresholds[(name, arm)] = thr
            rec15 = float(_share_above(runs[arm], thr, onepv).mean()) if len(onepv) else float("nan")
            p = point[arm]
            row = {"arm": arm, "population": name, "n_runs": len(sc), "n": len(py), "n_pos": int(py.sum()),
                   "n_blocks": nb, **p}
            for j, k in enumerate(METRICS):
                lo, hi = percentile_interval(reps[arm][:, j], dropped, n_boot) if ok else (np.nan, np.nan)
                row[f"{k}_lo"], row[f"{k}_hi"] = lo, hi
            row.update({"n_boot": n_boot if ok else 0, "n_dropped": dropped,
                        "recall_1to5mw_at_cell_threshold": rec15, "n_pos_1to5mw": len(onepv),
                        "reading_exploratory": pv.reading_works(p["recall_at_fpr05"], row["recall_at_fpr05_lo"],
                                                                row["recall_at_fpr05_hi"]) if ok else "points only",
                        "stop_flags": "; ".join(cell_stop_flags(arm, p["average_precision"], r05, rec15,
                                                                len(onepv), probe_stop))})
            rows.append(row)
        for aa, bb in CONTRAST_PAIRS:
            if not {aa, bb} <= set(scores):
                continue
            for k in CONTRAST_METRICS:
                j = METRICS.index(k)
                rec = {"contrast": f"{aa}_minus_{bb}", "metric": k, "population": name, "n": len(py),
                       "n_pos": int(py.sum()), "n_blocks": nb, "delta": point[aa][k] - point[bb][k],
                       "lo": np.nan, "hi": np.nan, "p_two_sided": np.nan, "n_boot": n_boot if ok else 0,
                       "n_dropped": dropped, "level": 0.95, "role": "exploratory (paired block bootstrap)"}
                if ok:
                    d = reps[aa][:, j] - reps[bb][:, j]
                    rec["lo"], rec["hi"] = percentile_interval(d, dropped, n_boot)
                    if np.isfinite(rec["lo"]):
                        rec["p_two_sided"] = pv.p_two_sided(d[np.isfinite(d)])
                rec["meaningful"] = bool(abs(rec["delta"]) >= pv.MEANINGFUL)
                con.append(rec)
    return rows, con, thresholds


def task_a(base: pd.DataFrame, runs: dict, probe_stop: bool, n_boot: int = pv.N_BOOT
           ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """The three DV-PV1 (b) tables (pure function of the base table and the per-run scores)."""
    rows, con, thresholds = population_cells(base, runs, dev_population_masks(base), probe_stop, n_boot)
    by = []
    # by group at the primary (pooled) threshold of each run, as in summarise
    pos, neg = base[base.target.eq(1)], base[base.target.eq(0)]
    prim = "primary_confuser_negatives"
    for arm, arm_runs in runs.items():
        if (prim, arm) not in thresholds:
            continue
        thr = thresholds[(prim, arm)]

        def emit(grouping, statistic, frame, key, arm=arm, arm_runs=arm_runs, thr=thr):
            for lev, g in frame.groupby(key):
                val = _share_above(arm_runs, thr, g.pv_id.to_numpy())
                by.append(_group_row(arm, grouping, lev, statistic, g, val, prim))

        emit("cap_class", "recall_at_primary_threshold", pos, pos.cap_class.fillna("none"))
        emit("source_x_cap_class", "recall_at_primary_threshold", pos,
             pos.source + "|" + pos.cap_class.fillna("none"))
        emit("positive_source", "recall_at_primary_threshold", pos, pos.source)
        emit("neg_group", "flag_rate_at_primary_threshold", neg, neg.neg_group.fillna("none"))
        emit("category", "flag_rate_at_primary_threshold", neg, neg.category.fillna("none"))
    out = []
    for df in (pd.DataFrame(rows), pd.DataFrame(by), pd.DataFrame(con)):
        df["quantity_type"] = QT_DEV
        out.append(df)
    return out[0], out[1], out[2]


def run_task_a() -> dict:
    base, runs = load_inputs()
    s, b, c = task_a(base, runs, source_probe_stop())
    pv.OUT_DIR.mkdir(parents=True, exist_ok=True)
    files = {"summary": "pv_dev_taskA_summary.csv", "by_group": "pv_dev_taskA_by_group.csv",
             "contrasts": "pv_dev_taskA_contrasts.csv"}
    for df, f in zip((s, b, c), files.values(), strict=True):
        df.to_csv(pv.OUT_DIR / f, index=False)
    return {k: str(pv.OUT_DIR / f) for k, f in files.items()}


# ------------------------------------------------------------------------ label selection (17.1, 17.3)


def label_selection_flag(recall_queue_pos: float, recall_conflicts: float) -> tuple[float, str]:
    """17.3 [P]: "label-selection dependent" if SC recall on the registry-PV conflicts is more than 0.20 below its
    recall on queue positives (both at each run's primary threshold); the same rule as `bo.dl.pv.summarise`."""
    gap = float(recall_queue_pos - recall_conflicts)
    if not np.isfinite(gap):
        return gap, "not evaluable"
    return gap, ("label-selection dependent" if gap > pv.LABEL_SELECTION_GAP else "not label-selection dependent")


def label_selection(base: pd.DataFrame, runs: dict, probe_stop: bool, n_boot: int = pv.N_BOOT) -> pd.DataFrame:
    """The label-selection flag (SC), the registry-plus-OSM population and the registry-decides and pure-visibility
    sensitivities (`bo.dl.pv.population_masks`), every arm, with 95 % block intervals (exploratory bounds)."""
    pm = pv.population_masks(base)
    prim = {"primary_confuser_negatives": pm["primary_confuser_negatives"]}
    pops = {k: pm[k] for k in LABELSEL_POPULATIONS}
    rows, con, _ = population_cells(base, runs, pops, probe_stop, n_boot)
    out = [{"kind": "population", **r} for r in rows]
    out += [{"kind": "contrast", **c} for c in con]
    if "sc" in runs:
        pa, py, _ = pv._pop(base, *prim["primary_confuser_negatives"])
        thr = [pv.recall_at_fpr(py, v)[1] for v in pv._scores_for(runs["sc"], pa.pv_id.to_numpy())]
        qp = base[base.target.eq(1) & base.source.eq("queue")]
        cf = base[base.label_rule.eq(CONFLICT_RULE)]
        vq = _share_above(runs["sc"], thr, qp.pv_id.to_numpy())
        vc = _share_above(runs["sc"], thr, cf.pv_id.to_numpy())
        for lev, g, v in (("queue_positives", qp, vq), ("registry_pv_conflicts", cf, vc)):
            r = _group_row("sc", "label_selection", lev, "recall_at_primary_threshold", g, v,
                           "primary_confuser_negatives")
            r.pop("headline")
            out.append({"kind": "label_selection", **r})
        gap, flag = label_selection_flag(float(vq.mean()) if len(vq) else np.nan,
                                         float(vc.mean()) if len(vc) else np.nan)
        row = {"kind": "label_selection", "arm": "sc", "threshold_population": "primary_confuser_negatives",
               "grouping": "label_selection", "level": "gap_queue_positives_minus_conflicts",
               "statistic": "recall_gap", "n": len(qp) + len(cf),
               "n_blocks": int(pd.concat([qp.block_id, cf.block_id]).nunique()), "value": gap,
               "block_lo": np.nan, "block_hi": np.nan, "flag": flag, "flag_rule": f"gap > {pv.LABEL_SELECTION_GAP}"}
        both = pd.concat([qp.assign(_v=vq, _q=True), cf.assign(_v=vc, _q=False)], ignore_index=True)
        if len(qp) and len(cf) and interval_allowed(len(both), both.block_id.nunique()):
            v, isq = both._v.to_numpy(), both._q.to_numpy()
            d = [v[j][isq[j]].mean() - v[j][~isq[j]].mean()
                 for j in pv.boot_draws(both.block_id.to_numpy(), n_boot, paths.SEED) if isq[j].any() and (~isq[j]).any()]
            row["block_lo"], row["block_hi"] = percentile_interval(np.asarray(d), n_boot - len(d), n_boot)
        out.append(row)
    df = pd.DataFrame(out)
    df["status"] = LATE_TAG
    df["quantity_type"] = QT_LATE
    return df


def labelsel() -> pd.DataFrame:
    base, runs = load_inputs()
    out = label_selection(base, runs, source_probe_stop())
    out.to_csv(pv.OUT_DIR / "pv_dev_label_selection.csv", index=False)
    return out


# ------------------------------------------------- remaining 17.3 secondary items (review pv-results M4)


EXTRA_ARMS = ("sc", "pt", "gbt", "lr5")
CALIBRATION_POPULATIONS = ("primary_confuser_negatives", "pooled_negatives", "lookalike_negatives_only")
CALIBRATION_METRICS = ("brier", "ece10")
QT_MODELLED = ("modelled (projection of the detected random-land false-positive rate and recall to a national "
               "scan; scan prevalence from OSM ground-PV area share, a lower bound); " + LATE_TAG)


def scan_precision(pi: float, recall: float, fpr_random: float) -> float:
    """17.3: precision reweighted to the scan prevalence pi, pi R / (pi R + (1 - pi) FPR_random) (as `summarise`)."""
    den = pi * recall + (1 - pi) * fpr_random
    return float(pi * recall / den) if np.isfinite(pi) and den > 0 else float("nan")


def extra_tables(base: pd.DataFrame, runs: dict, pi: float, n_boot: int = pv.N_BOOT) -> pd.DataFrame:
    """Brier and ECE (10 bins) on the primary, pooled-negative and look-alike populations; at each run's primary
    threshold the random-land FPR, its projection to false positives per 1,000 km2 (FPR x 1,000 / one 32 px chip at
    10 m) and the precision at scan prevalence; and the share above the primary threshold of each excluded group
    (descriptive, no truth). Definitions of `bo.dl.pv.summarise`; 95 % 50 km block intervals."""
    arms = [a for a in EXTRA_ARMS if a in runs]
    pm = pv.population_masks(base)
    out = []
    thr = {}
    pa, py, _ = pv._pop(base, *pm["primary_confuser_negatives"])
    for arm in arms:
        thr[arm] = [pv.recall_at_fpr(py, v)[1] for v in pv._scores_for(runs[arm], pa.pv_id.to_numpy())]
    for name in CALIBRATION_POPULATIONS:
        qa, qy, qb = pv._pop(base, *pm[name])
        scores = {a: pv._scores_for(runs[a], qa.pv_id.to_numpy()) for a in arms}
        nb = int(pd.Series(qb).nunique())
        ok = interval_allowed(len(qy), nb)
        reps, dropped = replicate_metrics(qy, scores, qb, n_boot, paths.SEED, CALIBRATION_METRICS) if ok else ({}, 0)
        for a in arms:
            pt_ = run_mean_metrics(qy, scores[a], metrics=CALIBRATION_METRICS)
            for j, k in enumerate(CALIBRATION_METRICS):
                lo, hi = percentile_interval(reps[a][:, j], dropped, n_boot) if ok else (np.nan, np.nan)
                out.append({"item": "calibration", "arm": a, "population": name, "statistic": k, "n": len(qy),
                            "n_pos": int(qy.sum()), "n_blocks": nb, "value": float(pt_[j]), "block_lo": lo,
                            "block_hi": hi, "quantity_type": QT_LATE})
    pos = pa[py == 1]
    rnd = base[base.target.eq(0) & base.neg_group.eq(pv.NEG_RANDOM)]
    for a in arms:
        vr = _share_above(runs[a], thr[a], rnd.pv_id.to_numpy())
        vp = _share_above(runs[a], thr[a], pos.pv_id.to_numpy())
        r = _group_row(a, "random_land", "all", "fpr_at_primary_threshold", rnd, vr, "primary_confuser_negatives")
        common = {"item": "random_land_at_primary_threshold", "arm": a, "population": "random_land",
                  "n": len(rnd), "n_pos": 0, "n_blocks": r["n_blocks"]}
        out.append({**common, "statistic": "fpr_random_land", "value": r["value"], "block_lo": r["block_lo"],
                    "block_hi": r["block_hi"], "quantity_type": QT_LATE})
        k = 1000.0 / pv.CHIP_KM2
        out.append({**common, "statistic": "fp_per_1000km2", "value": r["value"] * k,
                    "block_lo": r["block_lo"] * k, "block_hi": r["block_hi"] * k, "quantity_type": QT_MODELLED})
        # precision at scan prevalence: positives and random land drawn on the same block replicates
        both = pd.concat([pos.assign(_v=vp, _p=True), rnd.assign(_v=vr, _p=False)], ignore_index=True)
        v, isp = both._v.to_numpy(), both._p.to_numpy()
        bs = [scan_precision(pi, v[j][isp[j]].mean(), v[j][~isp[j]].mean())
              for j in pv.boot_draws(both.block_id.to_numpy(), n_boot, paths.SEED) if isp[j].any() and (~isp[j]).any()]
        lo, hi = percentile_interval(np.asarray(bs), n_boot - len(bs), n_boot)
        out.append({**common, "population": "primary_positives_and_random_land", "n": len(both),
                    "n_pos": len(pos), "n_blocks": int(both.block_id.nunique()),
                    "statistic": "precision_at_scan_prevalence", "value": scan_precision(pi, vp.mean(), vr.mean()),
                    "block_lo": lo, "block_hi": hi, "scan_prevalence": pi, "quantity_type": QT_MODELLED})
        for lev, g in base[base.target.isna()].groupby("label_rule"):
            gr = _group_row(a, "excluded_from_task_a", lev, "share_above_primary_threshold", g,
                            _share_above(runs[a], thr[a], g.pv_id.to_numpy()), "primary_confuser_negatives")
            out.append({"item": "excluded_group_share", "arm": a, "population": f"excluded:{lev}",
                        "statistic": "share_above_primary_threshold", "n": gr["n"], "n_pos": np.nan,
                        "n_blocks": gr["n_blocks"], "value": gr["value"], "block_lo": gr["block_lo"],
                        "block_hi": gr["block_hi"],
                        "quantity_type": QT_LATE + "; descriptive, no truth for these sites"})
    df = pd.DataFrame(out)
    df.insert(0, "status", LATE_TAG)
    return df


def extra() -> pd.DataFrame:
    base, runs = load_inputs()
    prev = pd.read_csv(pv.OUT_DIR / "pv_freeze_checks.csv").set_index("check")["value"]
    pi = float(prev.get("scan_prevalence_osm_ground_pv_area_share", np.nan))
    out = extra_tables(base, runs, pi)
    out.to_csv(pv.OUT_DIR / "pv_dev_taskA_extra.csv", index=False)
    return out


# ---------------------------------------------------------------------------------- Task B timing tails


def timing_tails_table(det: pd.DataFrame, tg: pd.DataFrame) -> pd.DataFrame:
    """Review pv-results M2: step-1 errors (`bo.dl.pv.bracket_error`, decoded month against the frozen ai_v3 bracket)
    for SC and PT at tau 0.5, struct and complete. Per cell: the signed error distribution, the count and share of
    items with |error| > 12 and > 24 months (finite errors; split early/late), and MdAE and share within 2 months
    (`bo.dl.pv._taskb_stats`, misses kept as +infinity as in 17.4) on all items and without each tail. Aggregates
    only, no site ids."""
    pv.assert_dev_only(det)
    rows = []
    d0 = det[np.isclose(det.tau, pv.TAU) & det.arm.isin(pv.TF_ARMS)]
    for arm, ev in ((a, v) for a in pv.TF_ARMS for v in ("struct", "complete")):
        d = d0[d0.arm == arm].set_index("pv_id")
        g = tg[(tg.event == ev) & tg.pv_id.isin(d.index)]
        if g.empty:
            continue
        mo = d.loc[g.pv_id, "month_index"].to_numpy(float)
        e = np.array([pv.bracket_error(m, a, b) for m, a, b in zip(mo, g.a, g.b, strict=True)])
        fin = np.isfinite(e)
        row = {"arm": arm, "tau": pv.TAU, "event": ev, "n": len(e), "n_miss": int((~fin).sum()),
               "n_blocks": int(d.loc[g.pv_id, "block_id"].nunique()), **pv._taskb_stats(e)}
        for name, lo, hi in SIGNED_BINS:
            row[f"n_err_{name}"] = int((fin & (e > lo) & (e <= hi)).sum())
        for lim in TAIL_LIMITS:
            tail = fin & (np.abs(e) > lim)
            row[f"n_abs_gt{lim}"] = int(tail.sum())
            row[f"share_abs_gt{lim}"] = float(tail.mean())
            row[f"n_early_gt{lim}"] = int((fin & (e < -lim)).sum())
            row[f"n_late_gt{lim}"] = int((fin & (e > lim)).sum())
            rest = e[~tail]
            st = pv._taskb_stats(rest) if len(rest) else {"mdae": np.nan, "share_within_2": np.nan}
            row[f"n_without_gt{lim}"] = len(rest)
            row[f"mdae_without_gt{lim}"] = st["mdae"]
            row[f"share_within_2_without_gt{lim}"] = st["share_within_2"]
        rows.append(row)
    out = pd.DataFrame(rows)
    out["quantity_type"] = ("detected (Task B decoded month) against ai_v3 pass-1 model labels (not ground truth); "
                            "development folds 1 to 4; exploratory, added after review pv-results M2; errors in "
                            "months, negative = decoded before the bracket (early)")
    return out


def timingtails() -> pd.DataFrame:
    pv.check_freeze(require_manifest=True)
    _check_detections()
    out = timing_tails_table(pd.read_parquet(pv.DETECTIONS), pd.read_parquet(pv.TASKB_TARGETS_FILE))
    out.to_csv(pv.OUT_DIR / "pv_dev_taskB_timing_tails.csv", index=False)
    return out


def _check_detections() -> None:
    if not pv.DET_FREEZE.exists():
        raise RuntimeError("Task B detections are not frozen: `python -m bo.dl.pv decode` runs first")
    if pv.file_sha(pv.DETECTIONS) != json.loads(pv.DET_FREEZE.read_text())["sha256"]:
        raise RuntimeError("Task B detections changed after their freeze")


# ------------------------------------------------------------------------------ Task B false detections


def image_label_class(state) -> str:
    """ai_v3 pass-1 label state of the frozen target table, coarsened: PV present, absent, unsure or no label."""
    s = "" if pd.isna(state) else str(state)
    if s in ("built", "not_built_at_end"):
        return "pv_present"
    return s if s in ("absent", "unsure") else "no_label"


def detection_period(status: str, month_index: float) -> str:
    """Aggregated period of the decoded month: series start (left-censored), before 2025, or 2025 to 2026."""
    if status == "left_censored":
        return "series_start_left_censored"
    return "before_2025" if int(month_index) // 12 < 2025 else "2025_to_2026"


def planned_breakdown(d: pd.DataFrame, plan: pd.DataFrame) -> list[dict]:
    """Review pv-results M3 / dl-writeup M4: the registry-planned sites with a decoded PV month (SC, tau 0.5),
    counted by decode status, by aggregated decoded period and by the ai_v3 image label. Counts only, no site ids;
    planned status from the frozen target table, no registry date."""
    dd = d.set_index("pv_id")
    flagged = plan[plan.pv_id.isin(dd.index[dd.status.isin(DECODED_PV)])]
    if flagged.empty:
        return []
    st = dd.loc[flagged.pv_id, "status"].to_numpy()
    mo = dd.loc[flagged.pv_id, "month_index"].to_numpy(float)
    keys = {"decode_status": pd.Series(st),
            "decoded_period": pd.Series([detection_period(s, m) for s, m in zip(st, mo, strict=True)]),
            "image_label_ai_v3": pd.Series([image_label_class(x) for x in flagged.label_state]),
            "source": pd.Series(flagged.source.to_numpy())}
    rows = []
    for grouping, key in keys.items():
        for lev, cnt in key.value_counts().sort_index().items():
            rows.append({"population": "registry_planned_with_decoded_pv", "tau": FALSEDET_TAU,
                         "arm": FALSEDET_ARM, "grouping": grouping, "level": str(lev),
                         "statistic": "count_of_decoded_planned_sites", "n": len(flagged), "n_flagged": int(cnt),
                         "value": cnt / len(flagged), "n_blocks": int(flagged.block_id.nunique())})
    return rows


def false_detection_table(det: pd.DataFrame, base: pd.DataFrame, n_boot: int = pv.N_BOOT) -> pd.DataFrame:
    """DV-PV1b (M3)(i): share of sites with a decoded PV month (status detected or left_censored; SC, tau 0.5) among
    the development Task A negatives (all, by negative group, category and source) and among registry-planned sites
    (label rule of the frozen target table), with the 50 km block bootstrap of `_group_row`."""
    pv.assert_dev_only(det)
    d = det[(det.arm == FALSEDET_ARM) & np.isclose(det.tau, FALSEDET_TAU)]
    if d.pv_id.duplicated().any():
        raise LeakageError("falsedet: a site decoded twice for one arm and tau")
    flag = d.set_index("pv_id")["status"].isin(DECODED_PV)
    rows = []

    def emit(population, grouping, frame, key):
        frame = frame[frame.pv_id.isin(flag.index)]
        for lev, g in frame.groupby(key):
            val = flag.loc[g.pv_id].to_numpy(float)
            r = _group_row(FALSEDET_ARM, grouping, lev, "share_with_decoded_pv_month", g, val, "none (decoder)")
            r.pop("threshold_population")
            r.pop("headline")
            rows.append({"population": population, "tau": FALSEDET_TAU, **r,
                         "n_flagged": int(val.sum())})

    neg = base[base.target.eq(0)]
    emit("task_a_negatives", "all", neg, pd.Series("all", index=neg.index))
    emit("task_a_negatives", "neg_group", neg, neg.neg_group.fillna("none"))
    emit("task_a_negatives", "category", neg, neg.category.fillna("none"))
    emit("task_a_negatives", "source", neg, neg.source)
    emit("task_a_negatives", "source_x_neg_group", neg, neg.source + "|" + neg.neg_group.fillna("none"))
    plan = base[base.label_rule.eq(PLANNED_RULE)]
    if len(plan):
        emit("registry_planned", "all", plan, pd.Series("all", index=plan.index))
        emit("registry_planned", "source", plan, plan.source)
        rows += planned_breakdown(d, plan)
    out = pd.DataFrame(rows)
    out["quantity_type"] = ("detected (Task B decoded month, SC, tau 0.5); PV track, development folds 1 to 4, fold 0 "
                            "never loaded; post-hoc check added after the leakage audit (DV-PV1b (M3)(i)), "
                            "exploratory; reading rules of 17.4 unchanged")
    return out


def falsedet() -> pd.DataFrame:
    pv.check_freeze(require_manifest=True)
    _check_detections()
    ids_all = json.loads(pv.MANIFEST.read_text())["pv_ids"]
    base = build_base(pv.load_folds(), pv.frozen_targets(), ids_all)
    out = false_detection_table(pd.read_parquet(pv.DETECTIONS), base)
    out.to_csv(pv.OUT_DIR / "pv_dev_taskB_false_detections.csv", index=False)
    return out


# --------------------------------------------------------------------------------------- readings


def primary_readings_dev(lead: pd.DataFrame, meta: dict) -> pd.DataFrame:
    """`bo.dl.pv.primary_readings` with the DV-PV1 (a) change: both Task A readings enter Holm with p = 1 and are
    "not read (stop rule fired)"; the lead readings are adjusted over the family of four as pre-registered."""
    lr = lead[(lead.population == "primary_cohort") & (lead.lead == "L_R") & (lead.arm == "sc")].iloc[0]
    lc = lead[(lead.population == "primary_cohort") & (lead.lead == "L_C") & (lead.arm == "sc")].iloc[0]
    p = {"taskA_sc_works": 1.0, "taskA_sc_minus_gbt": 1.0,
         "lead_L_R": float(lr.get("p_median_le_0", np.nan)), "lead_L_C": float(lc.get("p_median_le_0", np.nan))}
    assert tuple(p) == pv.PRIMARY_READINGS
    adj = pv.holm(p)
    gate_ok = str(lr.get("timing_gate", "")) == "gate met"
    read = {k: NOT_READ for k in TASK_A_READINGS}
    for key, row in (("lead_L_R", lr), ("lead_L_C", lc)):
        read[key] = pv.reading_lead(float(row.get("median", np.nan)), adj[key],
                                    float(row.get("median_hi_adj", np.nan)), float(row.get("p_le0_lo_adj", np.nan)),
                                    gate_ok)
    flags = "; ".join(meta.get("flags", []))
    out = pd.DataFrame([{"reading": k, "p_raw": p[k], "p_holm": adj[k], "result": read[k],
                         "task_a_flags": flags if k.startswith("taskA") else "",
                         "caveat": LEAD_CAVEAT if k.startswith("lead") else ""} for k in pv.PRIMARY_READINGS])
    out["quantity_type"] = pv.QT
    return out


def readings() -> pd.DataFrame:
    pv.check_freeze(require_manifest=True)
    if not LEAD_FILE.exists():
        raise FileNotFoundError(f"{LEAD_FILE.name} is missing: the orchestrator runs `python -m bo.dl.pv decode` "
                                "and `python -m bo.dl.pv lead` first (DV-PV1 (c))")
    meta = json.loads((pv.OUT_DIR / "pv_meta.json").read_text())
    out = primary_readings_dev(pd.read_csv(LEAD_FILE), meta)
    out.to_csv(pv.OUT_DIR / "pv_primary_readings.csv", index=False)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["baselines", "taskA", "falsedet", "readings", "labelsel", "timingtails", "extra"])
    a = ap.parse_args(argv)
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    if a.cmd == "baselines":
        print(run_baselines().groupby("arm").p_pv.describe().to_string())
    elif a.cmd == "taskA":
        print(json.dumps(run_task_a(), indent=1))
    elif a.cmd == "extra":
        print(extra().drop(columns=["quantity_type", "status"]).to_string())
    elif a.cmd == "labelsel":
        print(labelsel().to_string())
    elif a.cmd == "timingtails":
        print(timingtails().to_string())
    elif a.cmd == "falsedet":
        print(falsedet().to_string())
    else:
        try:
            print(readings().to_string())
        except FileNotFoundError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
