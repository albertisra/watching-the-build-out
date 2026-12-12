"""D8r: confirmatory development comparison of the scratch transformer with the physics-feature gradient boosting.

Pre-registered in `docs/analysis_plan.md` Section 16 before any D8r model was trained (`freeze` records the file
time and the SHA-256 of the section; `run`, `gb` and `summarise` refuse to start if the section text changed).
Development evidence on folds 1 to 4 (validation fold k, training the other three); fold 0 is never loaded:
`bo.dl.train.load_dev` and `bo.dl.guards.assert_dev_table` refuse it, the physics feature table is read with a
filter on development queue ids, and every part and table is checked again (`assert_dev_only`).

Arms (inputs are imagery or imagery-derived features only; registry identity is the target, registry status and
co-location are evaluation filters only):

* ``sc``: SiteTransformer, D5 configuration, random initialisation (`bo.dl.train.run_transformer_fold`).
* ``gbp``: protocol 3.4 comparator. One three-class HistGradientBoosting on five site summaries of each Phase 4
  allow-listed physics feature (`PHYS_STATS`), grid `bo.models.detector.default_grid`, tuned by
  leave-one-training-fold-out inside the outer split only (`tune_gbp`), class weights balanced.
* ``gbp_noexp`` (without `EXPERIMENTAL` columns), ``gbp_unw`` (no class weights), ``gbs`` (the D5 same-cache GB):
  secondary comparators, no decision.

Runs r = 10 to 14 (training seed `SEED + r`, subsample draw r), fractions 100 % and 25 %.

Outputs (detected, development evidence): results/dl/d8r_summary.csv, d8r_contrasts.csv, d8r_size_recall.csv,
d8r_meta.json (aggregates only); per-site parts in data/processed/dl/d8r_parts/.

CLI (resumable; `run` exits with code 3 while transformer parts remain):
    uv run python -m bo.dl.d8r freeze
    uv run python -m bo.dl.d8r gb
    uv run python -m bo.dl.d8r run --max-parts 4
    uv run python -m bo.dl.d8r status
    uv run python -m bo.dl.d8r summarise
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import platform
import resource
import sys
import time
import warnings
from dataclasses import asdict

import numpy as np
import pandas as pd

from bo import paths
from bo.dl.d6 import PCOLS, fast_metrics, model_config, part_name, subsample
from bo.dl.data import CACHE_DIR, CLASSES, site_table
from bo.dl.guards import assert_dev_table, assert_no_registry_columns
from bo.dl.train import DEV_FOLDS, OUT_DIR, TrainConfig, cv_splits

PARTS = CACHE_DIR / "d8r_parts"
FREEZE = PARTS / "plan_freeze.json"
PLAN = paths.DOCS / "analysis_plan.md"
SECTION_START = "## 16. D8r:"
SECTION_END = "End of the D8r pre-registration."
FEATURES_FILE = paths.PROCESSED / "features" / "features_ee_r1.parquet"

SEEDS_R = (10, 11, 12, 13, 14)
# seed offsets r (SEED + r) used before D8r: D5, D6, D6b, D8, D9 plan (0 to 2), Phase 4 bootstrap sensitivity (1 to 3)
PRIOR_SEED_OFFSETS = frozenset({0, 1, 2, 3})
FRACTIONS = (1.0, 0.25)
N_BOOT = 10_000
MC_REPEATS = 10
MC_SEED_OFFSET = 1000
LEVEL_PRIMARY = 0.975
DROP_MAX = 0.05
TIE = 0.01
MEANINGFUL = 0.05
MONTH_START, MONTH_END = "2017-01-01", "2026-10-01"
LAST12_START = "2025-11-01"
PHYS_STATS = ("med", "p10", "p90", "med_last12", "yoy_maxabs")
GB_ARMS = ("gbp", "gbp_noexp", "gbp_unw", "gbs")
ARMS = ("sc", *GB_ARMS)
PRIMARY = (("sc", "gbp", 1.0), ("sc", "gbp", 0.25))
STOP_F1 = 0.95
STOP_DELTA = 0.25
QT = "detected (model output from imagery); development folds 1 to 4, fold 0 never loaded; D8r development evidence"


# ------------------------------------------------------------------------------------------- freeze


def section_text(text: str | None = None) -> str:
    """Section 16 from its heading up to and including the end marker (later additions are not hashed)."""
    text = PLAN.read_text() if text is None else text
    a = text.index(SECTION_START)
    b = text.index(SECTION_END, a) + len(SECTION_END)
    return text[a:b]


def section_sha() -> str:
    return hashlib.sha256(section_text().encode()).hexdigest()


def freeze() -> dict:
    """Write the plan freeze record once (SHA-256 of Section 16 and the file time of the plan at freeze)."""
    if FREEZE.exists():
        return json.loads(FREEZE.read_text())
    PARTS.mkdir(parents=True, exist_ok=True)
    if any(PARTS.glob("*_split*.csv")):
        raise RuntimeError("D8r parts exist before the freeze record")
    mtime = PLAN.stat().st_mtime
    rec = {"section": "docs/analysis_plan.md Section 16", "section_sha256": section_sha(),
           "plan_mtime_utc": dt.datetime.fromtimestamp(mtime, dt.UTC).isoformat(),
           "plan_mtime_epoch": mtime,
           "frozen_at_utc": dt.datetime.now(dt.UTC).isoformat()}
    FREEZE.write_text(json.dumps(rec, indent=1))
    return rec


def check_freeze() -> dict:
    if not FREEZE.exists():
        raise RuntimeError("no D8r freeze record: run `python -m bo.dl.d8r freeze` after writing Section 16")
    rec = json.loads(FREEZE.read_text())
    if section_sha() != rec["section_sha256"]:
        raise RuntimeError("docs/analysis_plan.md Section 16 changed after the freeze; log a deviation first")
    return rec


# ------------------------------------------------------------------------------------------- guards


def assert_new_seeds(seeds=SEEDS_R) -> None:
    clash = set(seeds) & PRIOR_SEED_OFFSETS
    if clash:
        raise ValueError(f"seed offsets {sorted(clash)} were used before D8r")


def assert_splits_dev(splits) -> None:
    if any(int(k) not in DEV_FOLDS for k in splits):
        raise ValueError("only development folds 1 to 4 are allowed; fold 0 is held out")


def assert_dev_only(frame: pd.DataFrame, sites: pd.DataFrame | None = None) -> None:
    if "fold" in frame and (frame["fold"].astype(int) == 0).any():
        raise AssertionError("fold 0 rows must never enter D8r")
    if "role" in frame and (frame["role"] == "test").any():
        raise AssertionError("test-role rows must never enter D8r")
    if sites is not None and "queue_id" in frame and (sites.loc[frame["queue_id"], "fold"].astype(int) == 0).any():
        raise AssertionError("fold 0 sites found in D8r predictions")


def primary_flags(table: pd.DataFrame) -> np.ndarray:
    """Protocol 2.3 primary population (evaluation filter only): not co-located and not "In Planung"."""
    strata = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1_strata.parquet").set_index("queue_id")
    st = strata.reindex(table["queue_id"])
    return (~(st["reg_colocated"].eq(True) | st["reg_status"].eq("In Planung"))).to_numpy()


# ------------------------------------------------------------------------------------- physics features


def phys_columns(features=None) -> tuple[str, ...]:
    """Explicit allow-list of GBp input columns: five summaries of each allow-listed physics feature."""
    from bo.features.allowlist import FEATURE_COLUMNS

    feats = FEATURE_COLUMNS if features is None else features
    return tuple(f"{f}__{s}" for f in feats for s in PHYS_STATS)


def assert_phys_inputs(columns) -> None:
    """Circularity guard: every column is on the explicit allow-list, its base passes the Phase 4 track A input
    guard, and no column matches the shared registry deny-list."""
    from bo.models.guards import assert_model_inputs

    cols = list(columns)
    allowed = set(phys_columns())
    bad = [c for c in cols if c not in allowed]
    if bad:
        raise AssertionError(f"GBp inputs not on the allow-list: {bad[:5]}")
    assert_model_inputs(sorted({c.split("__")[0] for c in cols}), track="A")
    assert_no_registry_columns(cols, "GBp feature frame")


def summarise_series(arr: np.ndarray, months: pd.DatetimeIndex) -> dict[str, np.ndarray]:
    """(N, T) monthly values on a gap-free month axis, NaN where missing, to the five site summaries."""
    out = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        out["med"] = np.nanmedian(arr, axis=1)
        out["p10"] = np.nanpercentile(arr, 10, axis=1)
        out["p90"] = np.nanpercentile(arr, 90, axis=1)
        out["med_last12"] = np.nanmedian(arr[:, months >= pd.Timestamp(LAST12_START)], axis=1)
    d = arr[:, 12:] - arr[:, :-12]
    a = np.where(np.isfinite(d), np.abs(d), -1.0)
    j = a.argmax(1)
    v = d[np.arange(len(d)), j]
    out["yoy_maxabs"] = np.where(a.max(1) >= 0, v, np.nan)
    return out


def phys_features(feat: pd.DataFrame, queue_ids) -> pd.DataFrame:
    """Site summaries (rows in the order of `queue_ids`) from a monthly feature table keyed by site_id = queue id."""
    from bo.features.allowlist import FEATURE_COLUMNS

    months = pd.date_range(MONTH_START, MONTH_END, freq="MS")
    f = feat[(feat["month"] >= months[0]) & (feat["month"] <= months[-1])]
    cols = {}
    for c in FEATURE_COLUMNS:
        wide = f.pivot(index="site_id", columns="month", values=c).reindex(index=list(queue_ids), columns=months)
        for s, v in summarise_series(wide.to_numpy(dtype=float), months).items():
            cols[f"{c}__{s}"] = v
    df = pd.DataFrame(cols)[list(phys_columns())]
    assert_phys_inputs(df.columns)
    return df


def load_phys(table: pd.DataFrame) -> pd.DataFrame:
    """Physics feature summaries for the development sites of `table`; fold-0 rows are filtered out at read time."""
    from bo.models.assemble import check_feature_table

    assert_dev_table(table)
    ids = list(table["queue_id"])
    feat = check_feature_table(pd.read_parquet(FEATURES_FILE, filters=[("site_id", "in", ids)]))
    if set(feat["site_id"]) - set(ids):
        raise AssertionError("feature rows outside the development table")
    missing = set(ids) - set(feat["site_id"])
    if missing:
        raise ValueError(f"no physics features for {len(missing)} development sites")
    return phys_features(feat, ids)


# ----------------------------------------------------------------------------------------- GB arms


def grid() -> list[dict]:
    """`bo.models.detector.default_grid` (8 entries, simple to complex) as HistGradientBoosting settings."""
    from bo.models.detector import DetectorConfig, default_grid

    base = DetectorConfig(technology="battery", features=("s1_vv_c",))
    return [{"learning_rate": c.learning_rate, "max_iter": c.max_iter, "max_leaf_nodes": c.max_leaf_nodes,
             "min_samples_leaf": c.min_samples_leaf, "l2_regularization": c.l2_regularization}
            for c in default_grid(base)]


def make_gbp(params: dict, seed: int, weighted: bool = True):
    from sklearn.ensemble import HistGradientBoostingClassifier

    return HistGradientBoostingClassifier(**params, early_stopping=False,
                                          class_weight="balanced" if weighted else None,
                                          random_state=seed % 2**32)


def proba3(clf, x) -> np.ndarray:
    """Class probabilities in CLASSES order; a class absent from training gets probability 0."""
    p = clf.predict_proba(x)
    out = np.zeros((len(x), len(CLASSES)))
    out[:, clf.classes_.astype(int)] = p
    return out


def tune_gbp(x: pd.DataFrame, y: np.ndarray, prim: np.ndarray, folds: np.ndarray, train_idx: np.ndarray,
             outer: int, seed: int, weighted: bool = True) -> tuple[int, list[dict]]:
    """Leave-one-training-fold-out tuning inside one outer split. Only rows in `train_idx` are touched; scoring uses
    the primary-population rows of the held-out training fold. Returns (chosen grid index, records)."""
    train_idx = np.asarray(train_idx)
    tf = folds[train_idx]
    if (tf == outer).any() or (tf == 0).any():
        raise AssertionError("tuning rows include the outer fold or fold 0")
    inner = sorted(set(tf.tolist()))
    if len(inner) < 2:
        raise ValueError("tuning needs at least two training folds")
    recs = []
    for gi, params in enumerate(grid()):
        scores = []
        for j in inner:
            fit = train_idx[tf != j]
            ev = train_idx[(tf == j) & prim[train_idx]]
            if not len(ev):
                continue
            clf = make_gbp(params, seed, weighted).fit(x.iloc[fit], y[fit])
            scores.append(fast_metrics(y[ev], proba3(clf, x.iloc[ev]))["macro_f1"])
        recs.append({"grid_index": gi, **params, "inner_folds": inner, "outer_fold": outer,
                     "inner_macro_f1": float(np.mean(scores)) if scores else float("nan"), "n_inner": len(scores)})
    vals = np.array([r["inner_macro_f1"] for r in recs])
    best = np.nanmax(vals)
    chosen = int(np.flatnonzero(vals >= best - TIE)[0])
    return chosen, recs


def _write_part(table, va, arm, frac, r, k, proba, info) -> None:
    df = table.iloc[va][["queue_id", "fold"]].reset_index(drop=True)
    df["arm"], df["fraction"], df["seed_r"] = arm, frac, r
    for i, c in enumerate(CLASSES):
        df[f"p_{c}"] = proba[:, i]
    assert_dev_only(df)
    name = part_name(arm, frac, r, k)
    df.to_csv(PARTS / f"{name}.csv", index=False)
    (PARTS / f"{name}.json").write_text(json.dumps(info, indent=1, default=str))


def run_gb(seeds=SEEDS_R, fractions=FRACTIONS, splits=DEV_FOLDS) -> None:
    """All GB arms on the D8r subsamples; CPU only."""
    from bo.dl.train import gb_features, load_dev, make_gb

    check_freeze()
    assert_new_seeds(seeds)
    assert_splits_dev(splits)
    x, mask, table, months = load_dev()
    assert_dev_only(table)
    y = table["target"].to_numpy()
    folds = table["fold"].to_numpy()
    prim = primary_flags(table)
    t0 = time.time()
    phys = load_phys(table)
    gbs_x = gb_features(x, mask, months)
    feat_s = time.time() - t0
    del x, mask
    from bo.features.allowlist import EXPERIMENTAL

    noexp = [c for c in phys.columns if c.split("__")[0] not in EXPERIMENTAL]
    PARTS.mkdir(parents=True, exist_ok=True)
    for frac in fractions:
        for r in seeds:
            seed = paths.SEED + r
            for k, tr, va in cv_splits(table, splits):
                tr_sub = subsample(tr, y, frac, r, k)
                for arm in GB_ARMS:
                    name = part_name(arm, frac, r, k)
                    if (PARTS / f"{name}.csv").exists():
                        continue
                    t1 = time.time()
                    info = {"fold": k, "arm": arm, "fraction": frac, "seed_r": r, "seed": seed,
                            "n_train": len(tr_sub), "n_val": len(va), "feature_runtime_s_total": feat_s}
                    if arm == "gbs":
                        clf = make_gb(seed).fit(gbs_x.iloc[tr_sub], y[tr_sub])
                        proba = proba3(clf, gbs_x.iloc[va])
                        info["n_features"] = gbs_x.shape[1]
                    else:
                        xa = phys[noexp] if arm == "gbp_noexp" else phys
                        assert_phys_inputs(xa.columns)
                        weighted = arm != "gbp_unw"
                        gi, recs = tune_gbp(xa, y, prim, folds, tr_sub, k, seed, weighted)
                        params = grid()[gi]
                        clf = make_gbp(params, seed, weighted).fit(xa.iloc[tr_sub], y[tr_sub])
                        proba = proba3(clf, xa.iloc[va])
                        info.update({"n_features": xa.shape[1], "chosen_grid_index": gi, "chosen_params": params,
                                     "class_weight": "balanced" if weighted else None, "tuning": recs})
                    info["runtime_s"] = time.time() - t1
                    _write_part(table, va, arm, frac, r, k, proba, info)
                    print(f"{name}: macro F1 {fast_metrics(y[va], proba)['macro_f1']:.3f}", flush=True)


# ------------------------------------------------------------------------------------- transformer


def todo_tf(seeds=SEEDS_R, fractions=FRACTIONS, splits=DEV_FOLDS) -> list[tuple[float, int, int]]:
    order = sorted(fractions)  # 25 % first: cheap
    return [(f, r, k) for f in order for r in seeds for k in splits
            if not (PARTS / f"{part_name('sc', f, r, k)}.csv").exists()]


def release_device_memory() -> None:
    import gc

    import torch

    gc.collect()
    if torch.backends.mps.is_available():
        torch.mps.empty_cache()


def run_tf(seeds=SEEDS_R, fractions=FRACTIONS, splits=DEV_FOLDS, max_parts: int | None = None) -> int:
    from bo.dl.train import load_dev, pick_device, run_transformer_fold

    check_freeze()
    assert_new_seeds(seeds)
    assert_splits_dev(splits)
    jobs = todo_tf(seeds, fractions, splits)
    if not jobs:
        return 0
    x, mask, table, months = load_dev()
    assert_dev_only(table)
    y = table["target"].to_numpy()
    device = pick_device()
    mcfg = model_config(months)
    by_k = {k: (tr, va) for k, tr, va in cv_splits(table, splits)}
    PARTS.mkdir(parents=True, exist_ok=True)
    for n, (frac, r, k) in enumerate(jobs):
        if max_parts is not None and n >= max_parts:
            break
        tr, va = by_k[k]
        tr_sub = subsample(tr, y, frac, r, k)
        tcfg = TrainConfig(seed=paths.SEED + r)
        name = part_name("sc", frac, r, k)
        print(f"== {name}: {len(tr_sub)} training sites", flush=True)
        t0 = time.time()
        proba, info = run_transformer_fold(x, mask, table, k, tr_sub, va, mcfg, tcfg, device)
        for h in ("history_inner", "history_refit"):
            info[h + "_n_epochs"] = len(info.pop(h))
        release_device_memory()
        info.update({"arm": "sc", "fraction": frac, "seed_r": r, "device": str(device), "train_config": asdict(tcfg),
                     "model_config": mcfg.to_dict(), "runtime_s": time.time() - t0,
                     "max_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20})
        _write_part(table, va, "sc", frac, r, k, proba, info)
        print(f"== {name}: macro F1 {fast_metrics(y[va], proba)['macro_f1']:.3f} epoch {info['best_epoch']} "
              f"{info['runtime_s']:.0f}s rss {info['max_rss_mb']:.0f} MB", flush=True)
    return len(todo_tf(seeds, fractions, splits))


# ----------------------------------------------------------------------------------------- bootstrap


def block_weights(groups: np.ndarray, n_boot: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """(W, gidx): W[b, j] counts how often block j is drawn in replicate b (blocks drawn with replacement, as many
    as there are blocks); gidx maps each row to its block. Resampling blocks = weighting their confusion counts."""
    ub, gidx = np.unique(groups, return_inverse=True)
    rng = np.random.default_rng(seed)
    nb = len(ub)
    w = np.zeros((n_boot, nb))
    for b in range(n_boot):
        w[b] = np.bincount(rng.integers(nb, size=nb), minlength=nb)
    return w, gidx


def block_confusion(y: np.ndarray, pred: np.ndarray, gidx: np.ndarray, nb: int) -> np.ndarray:
    """(nb, 9) confusion counts per block, cell = true * 3 + pred."""
    n_c = len(CLASSES)
    c = np.zeros((nb, n_c * n_c))
    np.add.at(c, (gidx, y * n_c + pred), 1)
    return c


def macro_f1_cm(cm: np.ndarray) -> np.ndarray:
    """Macro F1 from (..., 9) confusion counts; zero division gives 0 (as `fast_metrics`)."""
    n_c = len(CLASSES)
    m = cm.reshape(*cm.shape[:-1], n_c, n_c)
    tp = np.diagonal(m, axis1=-2, axis2=-1)
    row, col = m.sum(-1), m.sum(-2)
    with np.errstate(divide="ignore", invalid="ignore"):
        rec = np.where(row > 0, tp / row, 0.0)
        prec = np.where(col > 0, tp / col, 0.0)
        f1 = np.where(prec + rec > 0, 2 * prec * rec / (prec + rec), 0.0)
    return f1.mean(-1)


def defined(w: np.ndarray, y: np.ndarray, gidx: np.ndarray, nb: int) -> np.ndarray:
    """Replicates in which every class has at least one true site."""
    cnt = np.zeros((nb, len(CLASSES)))
    np.add.at(cnt, (gidx, y), 1)
    return ((w @ cnt) > 0).all(1)


def arm_boot(w, y, gidx, nb, probas: list[np.ndarray]) -> np.ndarray:
    """Per replicate, the mean over runs of the run macro F1."""
    return np.mean([macro_f1_cm(w @ block_confusion(y, p.argmax(1), gidx, nb)) for p in probas], axis=0)


def interval(v: np.ndarray, level: float) -> tuple[float, float]:
    a = (1 - level) / 2 * 100
    return float(np.percentile(v, a)), float(np.percentile(v, 100 - a))


def decide(lo: float, hi: float, mc_lo: float, mc_hi: float) -> str:
    """Section 16 decision rule for one primary cell."""
    if lo > 0 and lo > 2 * mc_lo:
        return "transformer better"
    if hi < 0 and -hi > 2 * mc_hi:
        return "GB better"
    return "inconclusive"


def protocol_reading(lo: float, hi: float, delta: float) -> str:
    parts = []
    if lo > -MEANINGFUL:
        parts.append("transformer non-inferior (L > -0.05)")
    if hi < -MEANINGFUL:
        parts.append("evidence against the transformer (U < -0.05)")
    if hi < MEANINGFUL and lo > -MEANINGFUL:
        parts.append("no meaningful difference either way (interval inside +-0.05)")
    parts.append("meaningful size" if abs(delta) >= MEANINGFUL else "below the 0.05 margin")
    return "; ".join(parts)


def overall(decisions: list[str]) -> str:
    if all(d == "transformer better" for d in decisions):
        return "transformer better"
    if all(d == "GB better" for d in decisions):
        return "GB better"
    return "no pooled verdict; cells reported separately"


# ------------------------------------------------------------------------------------------- summary


def load_parts() -> pd.DataFrame:
    frames = [pd.read_csv(p) for p in sorted(PARTS.glob("*_split*.csv"))]
    if not frames:
        raise FileNotFoundError("no D8r parts")
    return pd.concat(frames, ignore_index=True)


def summarise() -> dict:
    rec = check_freeze()
    pred = load_parts()
    sites = site_table().set_index("queue_id")
    assert_dev_only(pred, sites)
    if pred.groupby(["arm", "fraction", "seed_r", "queue_id"]).size().max() > 1:
        raise AssertionError("a site is predicted twice in one run")
    for p in PARTS.glob("*_split*.csv"):
        if p.stat().st_mtime < rec["plan_mtime_epoch"]:
            raise AssertionError(f"{p.name} is older than Section 16")
    gb_infos = {p.stem: json.loads(p.read_text()) for p in PARTS.glob("gbp*_split*.json")}
    for name, info in gb_infos.items():
        if any(int(t["outer_fold"]) in t["inner_folds"] or 0 in t["inner_folds"] for t in info["tuning"]):
            raise AssertionError(f"STOP: {name} tuning touched the outer fold or fold 0")

    order = sorted(set(pred["queue_id"]))
    dev = sites.loc[order].reset_index()
    assert_dev_table(dev[["queue_id", "fold", "block_id", "role"]])
    y_all = dev["target"].to_numpy()
    prim_all = primary_flags(dev)
    size_all = dev["reg_size_class"].to_numpy()
    arrays: dict[tuple[str, float], dict[int, np.ndarray]] = {}
    incomplete = []
    for (arm, frac, r), g in pred.groupby(["arm", "fraction", "seed_r"]):
        g = g.set_index("queue_id")
        if len(g) == len(order):
            arrays.setdefault((arm, float(frac)), {})[int(r)] = g.loc[order, PCOLS].to_numpy()
        else:
            incomplete.append(f"{arm} f{frac} r{r}: {len(g)} of {len(order)} sites")
    for key, by_r in arrays.items():
        if sorted(by_r) != list(SEEDS_R):
            incomplete.append(f"{key}: runs {sorted(by_r)}")
    pops = {"primary_protocol_2_3": prim_all, "all_development": np.ones(len(order), bool)}

    summary, contrasts, srec = [], [], []
    stops = []
    boot = {}
    for pop, sel in pops.items():
        y, blocks = y_all[sel], dev["block_id"].to_numpy()[sel]
        w, gidx = block_weights(blocks, N_BOOT, paths.SEED)
        nb = w.shape[1]
        ok = defined(w, y, gidx, nb)
        boot[pop] = (w, gidx, nb, ok, y)
        for (arm, frac), by_r in sorted(arrays.items()):
            ps = [by_r[r][sel] for r in sorted(by_r)]
            runs = [fast_metrics(y, p) for p in ps]
            f1s = np.array([m["macro_f1"] for m in runs])
            bv = arm_boot(w, y, gidx, nb, ps)[ok]
            row = {"population": pop, "arm": arm, "fraction": frac, "n_runs": len(ps), "n_sites": int(sel.sum()),
                   "n_blocks": nb, "macro_f1": float(f1s.mean()), "macro_f1_sd_over_runs": float(f1s.std(ddof=1))
                   if len(f1s) > 1 else float("nan"), "macro_f1_run_min": float(f1s.min()),
                   "macro_f1_run_max": float(f1s.max())}
            for c in CLASSES:
                row[f"recall_{c}"] = float(np.mean([m[f"recall_{c}"] for m in runs]))
                row[f"precision_{c}"] = float(np.mean([m[f"precision_{c}"] for m in runs]))
            row["n_dropped_replicates"] = int((~ok).sum())
            if (~ok).mean() <= DROP_MAX:
                row["block_boot_lo"], row["block_boot_hi"] = interval(bv, 0.95)
            summary.append(row)
            if f1s.max() >= STOP_F1:
                stops.append(f"{arm} {frac} {pop}: run macro F1 {f1s.max():.3f} >= {STOP_F1}")
            if pop == "primary_protocol_2_3":
                bl = dev["block_id"].to_numpy()[sel]
                for ci, c in ((1, "pv"), (2, "battery")):
                    for sc in ("1-5 MW", "5-20 MW", "20-100 MW", ">=100 MW"):
                        idx = np.flatnonzero((y == ci) & (size_all[sel] == sc))
                        if not len(idx):
                            continue
                        hits = np.mean([p[idx].argmax(1) == ci for p in ps], axis=0)
                        srow = {"population": pop, "arm": arm, "fraction": frac, "class": c, "size_class": sc,
                                "n_sites": len(idx), "n_blocks": len(np.unique(bl[idx])),
                                "recall": float(hits.mean()), "n_runs": len(ps)}
                        if len(idx) >= 10 and len(np.unique(bl[idx])) >= 5:
                            ws, gs = block_weights(bl[idx], 2000, paths.SEED)
                            num = ws @ np.bincount(gs, weights=hits, minlength=ws.shape[1])
                            den = ws @ np.bincount(gs, minlength=ws.shape[1])
                            srow["block_boot_lo"], srow["block_boot_hi"] = interval(num / den, 0.95)
                        else:
                            srow["note"] = "fewer than 10 sites or 5 blocks: point only"
                        if sc == "1-5 MW" and len(idx) >= 10 and hits.mean() == 1.0:
                            stops.append(f"{arm} {frac}: recall 1.0 among {len(idx)} {c} sites of 1-5 MW")
                        srec.append(srow)

    pairs = [(a, b, f, "primary" if (a, b, f) in PRIMARY else "secondary")
             for f in FRACTIONS for a, b in (("sc", "gbp"), ("sc", "gbs"), ("sc", "gbp_noexp"), ("sc", "gbp_unw"),
                                             ("gbp", "gbs"))]
    decisions = []
    for pop, sel in pops.items():
        w, gidx, nb, ok, y = boot[pop]
        blocks = dev["block_id"].to_numpy()[sel]
        for a, b, frac, role in pairs:
            if (a, frac) not in arrays or (b, frac) not in arrays:
                continue
            primary = role == "primary" and pop == "primary_protocol_2_3"
            pa = [arrays[(a, frac)][r][sel] for r in sorted(arrays[(a, frac)])]
            pb = [arrays[(b, frac)][r][sel] for r in sorted(arrays[(b, frac)])]
            fa = np.array([fast_metrics(y, p)["macro_f1"] for p in pa])
            fb = np.array([fast_metrics(y, p)["macro_f1"] for p in pb])
            delta = float(fa.mean() - fb.mean())
            diff = (arm_boot(w, y, gidx, nb, pa) - arm_boot(w, y, gidx, nb, pb))[ok]
            row = {"population": pop, "contrast": f"{a}_minus_{b}", "arm_a": a, "arm_b": b, "fraction": frac,
                   "role": "primary" if primary else "secondary", "n_runs_a": len(pa), "n_runs_b": len(pb),
                   "n_sites": int(sel.sum()), "n_blocks": nb, "macro_f1_a": float(fa.mean()),
                   "macro_f1_b": float(fb.mean()), "macro_f1_diff": delta,
                   "n_dropped_replicates": int((~ok).sum())}
            if len(pa) == len(pb):
                row["macro_f1_diff_per_run"] = ";".join(f"{v:.4f}" for v in fa - fb)
            if (~ok).mean() <= DROP_MAX:
                row["block_boot_lo_95"], row["block_boot_hi_95"] = interval(diff, 0.95)
                if primary:
                    lo, hi = interval(diff, LEVEL_PRIMARY)
                    los, his = [], []
                    for i in range(1, MC_REPEATS + 1):
                        wi, gi = block_weights(blocks, N_BOOT, paths.SEED + MC_SEED_OFFSET + i)
                        oki = defined(wi, y, gi, nb)
                        di = (arm_boot(wi, y, gi, nb, pa) - arm_boot(wi, y, gi, nb, pb))[oki]
                        li, hi_i = interval(di, LEVEL_PRIMARY)
                        los.append(li)
                        his.append(hi_i)
                    mc_lo, mc_hi = float(np.std(los, ddof=1)), float(np.std(his, ddof=1))
                    dec = decide(lo, hi, mc_lo, mc_hi)
                    decisions.append(dec)
                    row.update({"block_boot_lo_975": lo, "block_boot_hi_975": hi, "mcse_lo_975": mc_lo,
                                "mcse_hi_975": mc_hi, "mc_lo_975_range": f"{min(los):.4f};{max(los):.4f}",
                                "mc_hi_975_range": f"{min(his):.4f};{max(his):.4f}", "decision": dec,
                                "protocol_6_3_reading": protocol_reading(lo, hi, delta)})
                    if abs(delta) >= STOP_DELTA:
                        stops.append(f"primary cell {a}-{b} {frac}: |delta| {abs(delta):.3f} >= {STOP_DELTA}")
            contrasts.append(row)
    if stops:
        (PARTS / "STOP.txt").write_text("\n".join(stops))
        raise SystemExit("STOP (Section 16 stop rule), leakage audit before any report:\n" + "\n".join(stops))

    interval_txt = ("paired percentile intervals from a 50 km block bootstrap, B = 10,000, seed bo.paths.SEED, same "
                    "block draws for both arms and all runs, each replicate averaging the runs; 97.5 % (Bonferroni over "
                    "the two primary cells) and 95 %")
    summ = pd.DataFrame(summary).assign(n_boot=N_BOOT, interval="95 % percentile, 50 km block bootstrap, "
                                        "B = 10,000, seed bo.paths.SEED, each replicate averaging the runs",
                                        quantity_type=QT)
    cons = pd.DataFrame(contrasts).assign(n_boot=N_BOOT, interval=interval_txt, quantity_type=QT)
    sr = pd.DataFrame(srec).assign(size_source="registry size class (observed), evaluation stratifier only",
                                   interval="95 % percentile, 50 km block bootstrap, B = 2,000", quantity_type=QT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    summ.to_csv(OUT_DIR / "d8r_summary.csv", index=False)
    cons.to_csv(OUT_DIR / "d8r_contrasts.csv", index=False)
    sr.to_csv(OUT_DIR / "d8r_size_recall.csv", index=False)

    choice = {}
    for name, info in gb_infos.items():
        key = f"{info['arm']} f{info['fraction']}"
        choice.setdefault(key, {}).setdefault(str(info["chosen_grid_index"]), 0)
        choice[key][str(info["chosen_grid_index"])] += 1
    parts = []
    for p in sorted(PARTS.glob("*_split*.json")):
        v = json.loads(p.read_text())
        parts.append({"part": p.stem, "runtime_s": round(float(v.get("runtime_s", 0)), 1),
                      "best_epoch": v.get("best_epoch"), "max_rss_mb": v.get("max_rss_mb"),
                      "chosen_grid_index": v.get("chosen_grid_index")})
    prim_rows = cons[cons["role"] == "primary"]
    meta = {
        "task": "D8r confirmatory development comparison, folds 1 to 4, fold 0 never loaded",
        "status": "development evidence, pre-registered in docs/analysis_plan.md Section 16 before any D8r fit",
        "plan_freeze": rec, "quantity_type": QT, "seed_base": paths.SEED, "seed_offsets_r": list(SEEDS_R),
        "prior_seed_offsets": sorted(PRIOR_SEED_OFFSETS), "fractions": list(FRACTIONS), "n_boot": N_BOOT,
        "bootstrap_seed": paths.SEED, "mc_repeats": MC_REPEATS,
        "mc_seeds": [paths.SEED + MC_SEED_OFFSET + i for i in range(1, MC_REPEATS + 1)],
        "primary_cells": [f"{a}_minus_{b} at {f}" for a, b, f in PRIMARY],
        "decisions": dict(zip(prim_rows["fraction"].astype(str), prim_rows["decision"])),
        "overall": overall(decisions) if len(decisions) == 2 else "incomplete",
        "train_config_sc": asdict(TrainConfig()), "gbp_grid": grid(), "gbp_stats": list(PHYS_STATS),
        "gbp_feature_table": "data/processed/features/features_ee_r1.parquet (months 2017-01 to 2026-10)",
        "gbp_n_inputs": len(phys_columns()), "gbp_chosen_grid_index_counts": choice,
        "populations": {k: int(v.sum()) for k, v in pops.items()},
        "incomplete": incomplete, "parts": parts, "platform": platform.platform(),
        "processor": platform.machine(),
        "design_notes": [
            "subsamples stratified by class (bo.dl.d6.subsample), not by 2 km cluster (protocol 3.5); as D8",
            "secondary population scores co-located and 'In Planung' sites against their stratum class (as D8)",
            ("HistGradientBoosting without early stopping is deterministic given the data, so GB runs at 100 % "
             "differ only if tuning differs; at 25 % they differ through the subsample draw"),
            "the fold-0 configuration frozen in Section 16 is not run here",
        ],
    }
    (OUT_DIR / "d8r_meta.json").write_text(json.dumps(meta, indent=1, default=str))
    print(summ[["population", "arm", "fraction", "macro_f1", "macro_f1_sd_over_runs", "block_boot_lo",
                "block_boot_hi"]].to_string())
    cols = ["population", "contrast", "fraction", "role", "macro_f1_diff", "block_boot_lo_95", "block_boot_hi_95"]
    print(cons[cols].to_string())
    print(prim_rows[["fraction", "macro_f1_diff", "block_boot_lo_975", "block_boot_hi_975", "mcse_lo_975",
                     "mcse_hi_975", "decision", "protocol_6_3_reading"]].to_string())
    print("overall:", meta["overall"])
    return meta


# ------------------------------------------------------------------------------------------------ CLI


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("freeze")
    r = sub.add_parser("run")
    r.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS_R))
    r.add_argument("--fractions", type=float, nargs="+", default=list(FRACTIONS))
    r.add_argument("--splits", type=int, nargs="+", default=list(DEV_FOLDS))
    r.add_argument("--max-parts", type=int, default=None)
    g = sub.add_parser("gb")
    g.add_argument("--splits", type=int, nargs="+", default=list(DEV_FOLDS))
    sub.add_parser("status")
    sub.add_parser("summarise")
    a = ap.parse_args(argv)
    if getattr(a, "splits", None):
        assert_splits_dev(a.splits)
    if getattr(a, "seeds", None):
        assert_new_seeds(a.seeds)
    t0 = time.time()
    if a.cmd == "freeze":
        print(json.dumps(freeze(), indent=1))
    elif a.cmd == "run":
        left = run_tf(tuple(a.seeds), tuple(a.fractions), tuple(a.splits), a.max_parts)
        print(f"done in {time.time() - t0:.0f}s, {left} parts left", flush=True)
        sys.exit(3 if left else 0)
    elif a.cmd == "gb":
        run_gb(splits=tuple(a.splits))
    elif a.cmd == "status":
        print(f"{len(todo_tf())} transformer parts left")
        for job in todo_tf():
            print(*job)
    else:
        summarise()
    print(f"done in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()

