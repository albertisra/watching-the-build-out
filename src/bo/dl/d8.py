"""D8: label efficiency, clip control, sensor ablation and gradient boosting on the same splits (docs/dl_plan.md).

Exploratory development evidence, written in `docs/analysis_plan.md` Section 14 before any D8 part ran; not a
pre-registered test (review dl-d8 M1 and M3, `D8_QUALIFICATIONS`).
Same 4-fold spatial CV over folds 1 to 4 as D5, D6 and D6b; fold 0 is never loaded (`bo.dl.train.load_dev`, and
`assert_dev_only` on every table and prediction frame here). Seeds r = 0, 1, 2 (fine-tuning seed `SEED + r`, and the
subsample draw r below 100 %), subsamples from `bo.dl.d6.subsample`.

Arms (all predict the site class none, pv, battery from imagery only; no registry field is an input):

* ``scratch``: SiteTransformer from random initialisation, D5 configuration (`run_transformer_fold`), no clip.
  Fractions 0.25 and 1.0 are the D6 scratch parts (reused, configuration checked); 0.10 and 0.50 run here.
* ``pool_default``: the D6b pool encoder of the split, default (D5) schedule, inputs clipped to +-6 sd
  (`bo.dl.d6b.run_fold_select` with the single schedule ``default``). Fraction 1.0 is the D6b check arm
  ``pool_pretrained_sdefault`` (reused, configuration checked); 0.10, 0.25 and 0.50 run here.
* ``scratch_clip``: ``scratch`` with the same +-6 sd clip of normalised inputs as the pool arm (assumption DL1 control).
* ``scratch_s2only`` / ``scratch_s1only``: ``scratch`` at 1.0 with the other sensor's validity mask set to 0 for every
  site and month (`ablate_mask`). The model, the dataset and the mask logic are unchanged: the dropped sensor's values
  are zeroed by the existing mask multiplication, its mask channel is 0, and a month with no valid pixel of the kept
  sensor is a missing month (key-padding mask), never interpolated.
* ``gb``: the D5 same-cache gradient boosting (`bo.dl.train.make_gb`, `gb_features`: yearly medians of monthly chip
  median and sd of 8 channels and NDVI, NDBI, VH minus VV; fixed hyperparameters, no tuning) on the same subsamples.
  Not the Phase 4 physics-feature detector (which predicts monthly presence on model labels, a different target).

Outputs (detected quantities, model outputs from imagery; development folds 1 to 4, exploratory):
results/dl/d8_metrics.csv, d8_summary.csv, d8_contrasts.csv, d8_confusion.csv, d8_size_recall.csv, d8_meta.json;
per-site predictions in data/processed/dl/d8_parts/.

CLI (resumable; `run` exits with code 3 while parts remain so a shell loop can restart the process):
    uv run python -m bo.dl.d8 gb
    uv run python -m bo.dl.d8 run --max-parts 6
    uv run python -m bo.dl.d8 status
    uv run python -m bo.dl.d8 summarise
"""

from __future__ import annotations

import argparse
import json
import platform
import resource
import sys
import time
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from bo import paths
from bo.dl.d6 import PARTS_DIR as D6_PARTS
from bo.dl.d6 import PCOLS, fast_metrics, model_config, part_name, subsample
from bo.dl.data import CACHE_DIR, CLASSES, site_table
from bo.dl.train import DEV_FOLDS, OUT_DIR, TrainConfig, cv_splits

PARTS = CACHE_DIR / "d8_parts"
D6B_PARTS = CACHE_DIR / "d6b_parts"
SEEDS = (0, 1, 2)
FRACTIONS = (0.10, 0.25, 0.50, 1.0)
CLIP = 6.0  # same value as bo.dl.d6b.CLIP (assumption DL1); checked against it at run time
N_BOOT = 2000
QT = "detected (model output from imagery); development folds 1 to 4, fold 0 never loaded; exploratory"
SENSOR_ABLATIONS = {"scratch_s2only": "s2", "scratch_s1only": "s1"}  # arm -> sensor kept


@dataclass(frozen=True)
class ArmSpec:
    name: str
    fractions: tuple[float, ...]
    clip: float | None = None
    keep_sensor: str | None = None  # "s2", "s1" or None (both)
    pretrained: bool = False


ARMS: dict[str, ArmSpec] = {
    "scratch": ArmSpec("scratch", FRACTIONS),
    "pool_default": ArmSpec("pool_default", FRACTIONS, clip=CLIP, pretrained=True),
    "scratch_clip": ArmSpec("scratch_clip", (0.25, 1.0), clip=CLIP),
    "scratch_s2only": ArmSpec("scratch_s2only", (1.0,), keep_sensor="s2"),
    "scratch_s1only": ArmSpec("scratch_s1only", (1.0,), keep_sensor="s1"),
}

# Work order. If the wall-time budget runs out, the brief keeps items 1 (10/25/100 %), 2 and 4 first.
PRIORITY = [
    ("scratch", 0.10), ("pool_default", 0.10), ("pool_default", 0.25),
    ("scratch_clip", 0.25), ("scratch_clip", 1.0),
    ("scratch", 0.50), ("pool_default", 0.50),
    ("scratch_s2only", 1.0), ("scratch_s1only", 1.0),
]


# ------------------------------------------------------------------------------------------- guards


def assert_dev_only(frame: pd.DataFrame, sites: pd.DataFrame | None = None) -> None:
    """Raise if any row belongs to fold 0 (or the test role). `frame` holds either a `fold` column or queue ids
    that are looked up in `sites` (the site table indexed by queue_id)."""
    if "fold" in frame and (frame["fold"].astype(int) == 0).any():
        raise AssertionError("fold 0 rows must never enter D8")
    if "role" in frame and (frame["role"] == "test").any():
        raise AssertionError("test-role rows must never enter D8")
    if sites is not None and "queue_id" in frame and (sites.loc[frame["queue_id"], "fold"].astype(int) == 0).any():
        raise AssertionError("fold 0 sites found in D8 predictions")


def assert_splits_dev(splits) -> None:
    if any(int(k) not in DEV_FOLDS for k in splits):
        raise ValueError("only development folds 1 to 4 are allowed; fold 0 is held out")


def ablate_mask(mask: np.ndarray, keep: str | None) -> np.ndarray:
    """Copy of the validity mask (N, T, 2, H, W) with the dropped sensor marked missing everywhere.

    keep="s2" zeroes the Sentinel-1 mask channel (index 1), keep="s1" the Sentinel-2 channel (index 0), None returns
    the input unchanged. The input array is never modified."""
    if keep is None:
        return mask
    if keep not in ("s1", "s2"):
        raise ValueError(f"unknown sensor {keep!r}")
    out = mask.copy()
    out[:, :, 1 if keep == "s2" else 0] = 0
    return out


# ------------------------------------------------------------------------------------------- parts


def new_part_path(arm: str, fraction: float, r: int, k: int):
    return PARTS / f"{part_name(arm, fraction, r, k)}.csv"


STATUS = ("exploratory development evidence; analysis written in docs/analysis_plan.md Section 14 before any D8 part "
          "ran, with two qualifications (review dl-d8 M1, M3, see design_notes): neither the 100 % nor the 25 % cell "
          "is a pre-registered test")
D8_QUALIFICATIONS = (
    ("qualification M1 (review dl-d8): the 100 % primary cell re-analyses predictions already seen before Section 14 "
     "was written (scratch = the D6 parts, d6_label_efficiency.csv; GB = the deterministic D5 GB, d5_cv_summary.csv), "
     "so its point estimate was fixed by seen files and only its interval was new; at 25 % the scratch side was "
     "also known and only the GB side was new"),
    ("qualification M3 (review dl-d8): the pretrained arm's schedule (pool_pretrained_sdefault, 'default') was chosen "
     "after outer-fold scores of the low_encoder_lr runs were seen (d6b_meta.json); the selection favours the "
     "pretrained arm, so pretrained minus GB cells are optimistic and are quoted only with this disclosure"),
)


def reused_part(arm: str, fraction: float, r: int, k: int):
    """Path of an existing part with an identical configuration, or None."""
    if arm == "scratch" and fraction in (0.25, 1.0):
        return D6_PARTS / f"{part_name('scratch', fraction, r, k)}.csv"
    if arm == "pool_default" and fraction == 1.0:
        return D6B_PARTS / f"{part_name('pool_pretrained', fraction, r, k)}_sdefault.csv"
    return None


def check_reused(arm: str, fraction: float, r: int, k: int) -> dict:
    """Load the json of a reused part and check that its configuration equals the D8 arm."""
    p = reused_part(arm, fraction, r, k)
    info = json.loads(p.with_suffix(".json").read_text())
    tc = asdict(TrainConfig(seed=paths.SEED + r))
    if "train_config" not in info:  # mandatory (review dl-d8 m9): a part without its config cannot be checked
        raise ValueError(f"{p.name}: reused part carries no train_config")
    if info["train_config"] != tc:
        raise ValueError(f"{p.name}: train config differs from the D8 arm")
    if int(info["fold"]) != k or float(info["fraction"]) != fraction or int(info["seed_r"]) != r:
        raise ValueError(f"{p.name}: fold, fraction or seed differ")
    if arm == "pool_default" and (info.get("schedule") != "default" or info.get("clip") != CLIP):
        raise ValueError(f"{p.name}: not the default schedule with clip {CLIP}")
    if arm == "scratch" and info.get("clip") is not None:
        raise ValueError(f"{p.name}: scratch part with a clip")
    return info


def todo(arms=None, fractions=None, seeds=SEEDS, splits=DEV_FOLDS) -> list[tuple[str, float, int, int]]:
    """Missing new parts in priority order: (arm, fraction, seed r, split)."""
    out = []
    for arm, frac in PRIORITY:
        if (arms and arm not in arms) or (fractions and frac not in fractions):
            continue
        for r in seeds:
            for k in splits:
                if reused_part(arm, frac, r, k) is not None:
                    continue
                if not new_part_path(arm, frac, r, k).exists():
                    out.append((arm, frac, r, k))
    return out


def release_device_memory() -> None:
    import gc

    import torch

    gc.collect()
    if torch.backends.mps.is_available():
        torch.mps.empty_cache()


def run(arms=None, fractions=None, seeds=SEEDS, splits=DEV_FOLDS, max_parts: int | None = None) -> int:
    """Train missing parts in priority order; stop after `max_parts`. Returns the number of parts still missing."""
    from bo.dl import d6b
    from bo.dl.train import load_dev, pick_device, run_transformer_fold

    assert_splits_dev(splits)
    if d6b.CLIP != CLIP:
        raise ValueError("D8 clip differs from the D6b pool arm clip")
    jobs = todo(arms, fractions, seeds, splits)
    if not jobs:
        return 0
    x, mask_full, table, months = load_dev()
    assert_dev_only(table)
    y = table["target"].to_numpy()
    device = pick_device()
    mcfg = model_config(months)
    splits_by_k = {k: (tr, va) for k, tr, va in cv_splits(table, splits)}
    PARTS.mkdir(parents=True, exist_ok=True)
    masks: dict[str | None, np.ndarray] = {None: mask_full}
    for written, (arm, frac, r, k) in enumerate(jobs):
        if max_parts is not None and written >= max_parts:
            break
        spec = ARMS[arm]
        tr, va = splits_by_k[k]
        tr_sub = subsample(tr, y, frac, r, k)
        if spec.keep_sensor not in masks:
            masks[spec.keep_sensor] = ablate_mask(mask_full, spec.keep_sensor)
        mask = masks[spec.keep_sensor]
        tcfg = TrainConfig(seed=paths.SEED + r)
        name = part_name(arm, frac, r, k)
        print(f"== {name}: {len(tr_sub)} training sites", flush=True)
        t0 = time.time()
        if spec.pretrained:
            init_state, stats, clip = d6b.load_arm("pool_pretrained", k)
            proba, info = d6b.run_fold_select(x, mask, table, k, tr_sub, va, mcfg, tcfg, device, init_state, stats,
                                              clip, ("default",))
        elif spec.clip is not None:
            proba, info = d6b.run_fold_select(x, mask, table, k, tr_sub, va, mcfg, tcfg, device, None, None,
                                              spec.clip, ("default",))
        else:
            proba, info = run_transformer_fold(x, mask, table, k, tr_sub, va, mcfg, tcfg, device)
            for h in ("history_inner", "history_refit"):
                info[h + "_n_epochs"] = len(info.pop(h))
        release_device_memory()
        info.update({"arm": arm, "fraction": frac, "seed_r": r, "device": str(device), "clip": spec.clip,
                     "keep_sensor": spec.keep_sensor or "both", "train_config": asdict(tcfg),
                     "runtime_s": time.time() - t0,
                     "max_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20})
        df = table.iloc[va][["queue_id", "fold"]].reset_index(drop=True)
        df["arm"], df["fraction"], df["seed_r"] = arm, frac, r
        for i, c in enumerate(CLASSES):
            df[f"p_{c}"] = proba[:, i]
        df.to_csv(PARTS / f"{name}.csv", index=False)
        (PARTS / f"{name}.json").write_text(json.dumps(info, indent=1, default=float))
        print(f"== {name}: macro F1 {fast_metrics(y[va], proba)['macro_f1']:.3f} epoch {info['best_epoch']} "
              f"{info['runtime_s']:.0f}s rss {info['max_rss_mb']:.0f} MB", flush=True)
    return len(todo(arms, fractions, seeds, splits))


def run_gb(seeds=SEEDS, fractions=FRACTIONS, splits=DEV_FOLDS) -> None:
    """Gradient boosting (D5 same-cache features and hyperparameters) on the same subsamples; CPU only."""
    from bo.dl.train import PARTS_DIR as D5_PARTS
    from bo.dl.train import assert_inputs_allowed, gb_features, load_dev, make_gb

    assert_splits_dev(splits)
    x, mask, table, months = load_dev()
    assert_dev_only(table)
    y = table["target"].to_numpy()
    t0 = time.time()
    feats = gb_features(x, mask, months)
    assert_inputs_allowed(feats.columns)
    feat_s = time.time() - t0
    del x, mask
    PARTS.mkdir(parents=True, exist_ok=True)
    for frac in fractions:
        for r in seeds:
            for k, tr, va in cv_splits(table, splits):
                name = part_name("gb", frac, r, k)
                if (PARTS / f"{name}.csv").exists():
                    continue
                tr_sub = subsample(tr, y, frac, r, k)
                t1 = time.time()
                clf = make_gb(paths.SEED + r).fit(feats.iloc[tr_sub], y[tr_sub])
                proba = clf.predict_proba(feats.iloc[va])
                if proba.shape[1] != len(CLASSES):
                    raise ValueError("a class is missing from the training subsample")
                df = table.iloc[va][["queue_id", "fold"]].reset_index(drop=True)
                df["arm"], df["fraction"], df["seed_r"] = "gb", frac, r
                for i, c in enumerate(CLASSES):
                    df[f"p_{c}"] = proba[:, i]
                info = {"fold": k, "arm": "gb", "fraction": frac, "seed_r": r, "n_train": len(tr_sub),
                        "n_val": len(va), "n_features": feats.shape[1], "runtime_s": time.time() - t1,
                        "feature_runtime_s_total": feat_s, "gb_params": make_gb(paths.SEED + r).get_params()}
                if frac == 1.0 and r == 0:  # reproduction check against the D5 part (same config and seed)
                    d5 = pd.read_csv(D5_PARTS / f"fold{k}_gb.csv").set_index("queue_id").loc[df["queue_id"], PCOLS]
                    info["max_abs_diff_vs_d5"] = float(np.abs(d5.to_numpy() - df[PCOLS].to_numpy()).max())
                df.to_csv(PARTS / f"{name}.csv", index=False)
                (PARTS / f"{name}.json").write_text(json.dumps(info, indent=1, default=str))
                print(f"{name}: macro F1 {fast_metrics(y[va], proba)['macro_f1']:.3f}", flush=True)


# ------------------------------------------------------------------------------------------- summary


def class_f1(m: dict) -> dict:
    out = {}
    for c in CLASSES:
        p, r = m[f"precision_{c}"], m[f"recall_{c}"]
        out[f"f1_{c}"] = 2 * p * r / (p + r) if p + r > 0 else 0.0
    return out


def load_predictions() -> tuple[pd.DataFrame, list[dict]]:
    """All parts (new and reused) with arm names of D8. Returns predictions and a provenance list."""
    frames, prov = [], []
    for arm, spec in ARMS.items():
        for frac in spec.fractions:
            for r in SEEDS:
                for k in DEV_FOLDS:
                    src = reused_part(arm, frac, r, k)
                    if src is not None:
                        check_reused(arm, frac, r, k)
                        origin = "reused"
                    else:
                        src, origin = new_part_path(arm, frac, r, k), "d8"
                    if not src.exists():
                        continue
                    df = pd.read_csv(src)
                    df["arm"], df["fraction"], df["seed_r"] = arm, frac, r
                    frames.append(df)
                    prov.append({"arm": arm, "fraction": frac, "seed_r": r, "split": k, "origin": origin,
                                 "part": src.name})
    for frac in FRACTIONS:
        for r in SEEDS:
            for k in DEV_FOLDS:
                p = PARTS / f"{part_name('gb', frac, r, k)}.csv"
                if p.exists():
                    frames.append(pd.read_csv(p))
                    prov.append({"arm": "gb", "fraction": frac, "seed_r": r, "split": k, "origin": "d8",
                                 "part": p.name})
    return pd.concat(frames, ignore_index=True), prov


def boot_draws(groups: np.ndarray, n_boot: int = N_BOOT, seed: int = paths.SEED) -> list[np.ndarray]:
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    members = [np.flatnonzero(groups == g) for g in ug]
    return [np.concatenate([members[j] for j in rng.integers(len(ug), size=len(ug))]) for _ in range(n_boot)]


def _seed_mean(y, probas, idx, stat):
    return float(np.mean([fast_metrics(y[idx], p[idx])[stat] for p in probas]))


def interval(values, level=0.95) -> tuple[float, float]:
    a = (1 - level) / 2 * 100
    return float(np.percentile(values, a)), float(np.percentile(values, 100 - a))


def summarise() -> None:
    pred, prov = load_predictions()
    sites = site_table().set_index("queue_id")
    assert_dev_only(pred, sites)
    pred["target"] = sites.loc[pred["queue_id"], "target"].to_numpy()

    rows, conf = [], []
    for (arm, frac, r), g in pred.groupby(["arm", "fraction", "seed_r"]):
        for k, gk in [*g.groupby("fold"), ("pooled", g)]:
            m = fast_metrics(gk["target"].to_numpy(), gk[PCOLS].to_numpy())
            rows.append({"arm": arm, "fraction": frac, "seed_r": r, "fold": str(k), **m, **class_f1(m)})
        yt, yp = g["target"].to_numpy(), g[PCOLS].to_numpy().argmax(1)
        for i, ct in enumerate(CLASSES):
            for j, cp in enumerate(CLASSES):
                conf.append({"arm": arm, "fraction": frac, "seed_r": r, "true": ct, "pred": cp,
                             "n": int(((yt == i) & (yp == j)).sum())})
    metrics = pd.DataFrame(rows).assign(quantity_type=QT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(OUT_DIR / "d8_metrics.csv", index=False)
    conf = pd.DataFrame(conf).assign(quantity_type=QT)
    conf.to_csv(OUT_DIR / "d8_confusion.csv", index=False)

    order = sorted(set(pred["queue_id"]))
    y = sites.loc[order, "target"].to_numpy()
    site_g, block_g = np.asarray(order), sites.loc[order, "block_id"].to_numpy()
    draws = {"site": boot_draws(site_g), "block": boot_draws(block_g)}
    arrays: dict[tuple, dict[int, np.ndarray]] = {}
    incomplete = []
    for (arm, frac, r), g in pred.groupby(["arm", "fraction", "seed_r"]):
        g = g.set_index("queue_id")
        if set(g.index) == set(order) and len(g) == len(order):
            arrays.setdefault((arm, frac), {})[int(r)] = g.loc[order, PCOLS].to_numpy()
        else:
            incomplete.append(f"{arm} f{frac} r{r}")

    pooled = metrics[metrics.fold == "pooled"]
    summary = []
    for (arm, frac), by_seed in sorted(arrays.items()):
        ps = [by_seed[r] for r in sorted(by_seed)]
        pm = pooled[(pooled.arm == arm) & (pooled.fraction == frac) & pooled.seed_r.isin(list(by_seed))]
        cf = conf[(conf.arm == arm) & (conf.fraction == frac) & conf.seed_r.isin(list(by_seed))]
        nb = cf[(cf.true == "none") & (cf.pred == "battery")].sort_values("seed_r").n
        row = {"arm": arm, "fraction": frac, "n_seeds": len(ps), "n_sites": len(order),
               "macro_f1": pm["macro_f1"].mean(), "macro_f1_sd_over_seeds": pm["macro_f1"].std(ddof=1),
               **{f"f1_{c}": pm[f"f1_{c}"].mean() for c in CLASSES},
               **{f"recall_{c}": pm[f"recall_{c}"].mean() for c in CLASSES},
               "none_to_battery_mean": nb.mean(), "none_to_battery_per_seed": ";".join(map(str, nb)),
               "n_true_none": int((y == 0).sum())}
        for gname, d in draws.items():
            row[f"{gname}_boot_lo"], row[f"{gname}_boot_hi"] = interval([_seed_mean(y, ps, i, "macro_f1") for i in d])
        summary.append(row)
        if row["macro_f1"] >= 0.95:
            raise SystemExit(f"STOP: {arm} at {frac} reaches macro F1 {row['macro_f1']:.3f}; leakage audit first")
    summ = pd.DataFrame(summary)
    summ["n_boot"], summ["n_blocks"] = N_BOOT, len(np.unique(block_g))
    summ["interval"] = "95 % percentile, resampling sites or 50 km blocks; each replicate averages the seeds"
    summ["quantity_type"] = QT
    summ.to_csv(OUT_DIR / "d8_summary.csv", index=False)

    # contrasts: every arm against scratch at the same fraction, plus the pre-registered extra pairs
    pairs = []
    for arm in sorted({a for a, _ in arrays}):
        if arm != "scratch":
            pairs += [(arm, "scratch", f, "secondary") for f in FRACTIONS]
    pairs += [("scratch", "gb", f, "primary" if f in (0.25, 1.0) else "secondary") for f in FRACTIONS]
    pairs += [("pool_default", "gb", f, "secondary") for f in FRACTIONS]
    pairs += [("pool_default", "scratch_clip", f, "secondary") for f in (0.25, 1.0)]
    cons = []
    for a_arm, b_arm, frac, role in pairs:
        a, b = arrays.get((a_arm, frac)), arrays.get((b_arm, frac))
        if not a or not b:
            continue
        common = sorted(set(a) & set(b))
        pa, pb = [a[r] for r in common], [b[r] for r in common]
        row = {"contrast": f"{a_arm}_minus_{b_arm}", "arm_a": a_arm, "arm_b": b_arm, "fraction": frac, "role": role,
               "n_seeds": len(common), "n_sites": len(order), "n_blocks": len(np.unique(block_g))}
        for stat in ("macro_f1", "recall_none", "recall_pv", "recall_battery"):
            per_seed = [fast_metrics(y, pa[i])[stat] - fast_metrics(y, pb[i])[stat] for i in range(len(common))]
            row[f"{stat}_diff"] = float(np.mean(per_seed))
            if stat == "macro_f1":
                row["macro_f1_diff_per_seed"] = ";".join(f"{v:.4f}" for v in per_seed)
                for gname, d in draws.items():
                    vals = [_seed_mean(y, pa, i, stat) - _seed_mean(y, pb, i, stat) for i in d]
                    row[f"{gname}_boot_lo"], row[f"{gname}_boot_hi"] = interval(vals)
                    if role == "primary":
                        row[f"{gname}_boot_lo_975"], row[f"{gname}_boot_hi_975"] = interval(vals, 0.975)
        for c in CLASSES:
            fa = np.mean([class_f1(fast_metrics(y, p))[f"f1_{c}"] for p in pa])
            fb = np.mean([class_f1(fast_metrics(y, p))[f"f1_{c}"] for p in pb])
            row[f"f1_{c}_diff"] = float(fa - fb)
        nba = np.mean([((y == 0) & (p.argmax(1) == 2)).sum() for p in pa])
        nbb = np.mean([((y == 0) & (p.argmax(1) == 2)).sum() for p in pb])
        row["none_to_battery_diff"] = float(nba - nbb)
        cons.append(row)
    cons = pd.DataFrame(cons)
    cons["n_boot"] = N_BOOT
    cons["interval"] = ("paired 95 % percentile (97.5 % columns for the two primary cells, Bonferroni), resampling "
                        "sites or 50 km blocks, same draws for both arms; each replicate averages the seeds")
    cons["quantity_type"] = QT
    cons.to_csv(OUT_DIR / "d8_contrasts.csv", index=False)

    # recall by registry size class (evaluation stratifier only, never an input)
    size = sites.loc[order, "reg_size_class"].to_numpy()
    srows = []
    for (arm, frac), by_seed in sorted(arrays.items()):
        ps = [by_seed[r] for r in sorted(by_seed)]
        for ci, c in ((1, "pv"), (2, "battery")):
            for sc in ("1-5 MW", "5-20 MW", "20-100 MW", ">=100 MW"):
                idx = np.flatnonzero((y == ci) & (size == sc))
                if not len(idx):
                    continue
                hits = np.mean([p[idx].argmax(1) == ci for p in ps], axis=0)  # per site, share of seeds correct
                row = {"arm": arm, "fraction": frac, "class": c, "size_class": sc, "n_sites": len(idx),
                       "n_blocks": len(np.unique(block_g[idx])), "recall": float(hits.mean()), "n_seeds": len(ps)}
                if len(idx) >= 10:
                    rng = np.random.default_rng(paths.SEED)
                    bs = [hits[rng.integers(len(idx), size=len(idx))].mean() for _ in range(N_BOOT)]
                    row["site_boot_lo"], row["site_boot_hi"] = interval(bs)
                else:
                    row["note"] = "fewer than 10 sites: point only"
                srows.append(row)
    srec = pd.DataFrame(srows)
    srec["size_source"] = "registry size class (observed), evaluation stratifier only; not a model input"
    srec["quantity_type"] = QT
    srec.to_csv(OUT_DIR / "d8_size_recall.csv", index=False)

    infos = []
    for p in sorted(PARTS.glob("*_split*.json")):
        v = json.loads(p.read_text())
        infos.append({"part": p.stem, "runtime_s": round(float(v.get("runtime_s", 0)), 1),
                      "best_epoch": v.get("best_epoch"), "max_rss_mb": v.get("max_rss_mb"),
                      "max_abs_diff_vs_d5": v.get("max_abs_diff_vs_d5")})
    meta = {
        "task": "D8 label efficiency, clip control, sensor ablation, gradient boosting; folds 1 to 4, fold 0 unused",
        "status": STATUS,
        "quantity_type": QT, "seed_base": paths.SEED, "seeds": list(SEEDS), "fractions": list(FRACTIONS),
        "clip_sd": CLIP, "arms": {k: asdict(v) for k, v in ARMS.items()}, "train_config": asdict(TrainConfig()),
        "gb": "D5 same-cache HistGradientBoosting (bo.dl.train.make_gb, gb_features), fixed hyperparameters, seed "
              "SEED + r; not the Phase 4 physics-feature detector",
        "reused_parts": [p for p in prov if p["origin"] == "reused"],
        "n_new_parts": sum(p["origin"] == "d8" for p in prov), "incomplete_runs": incomplete,
        "missing_parts": [f"{a} f{f} r{r} split{k}" for a, f, r, k in todo()],
        "design_notes": [
            ("scratch at 0.25 and 1.0 are the D6 parts (scratch r0 at 1.0 is the D5 run); pool_default at 1.0 is the "
            "D6b check arm pool_pretrained_sdefault; configurations checked on load"),
            ("pool_default and scratch_clip use d6b.run_fold_select with the single schedule 'default': inner-fold "
            "early stopping, refit for the best epoch, same rotation of the inner fold as run_transformer_fold"),
            ("sensor ablation: the other sensor's validity mask set to 0 for all sites and months (training and "
            "validation); normalisation statistics over valid pixels only, so the dropped channels get mean 0, sd 1"),
            "label fractions subsample sites stratified by class (protocol 3.5 asks for 2 km clusters; as D6)",
            "gb at 1.0: HistGradientBoosting without early stopping is deterministic, so its three seeds coincide",
            "pretraining seed variance not sampled (one pool encoder per split, from D6b)",
            *D8_QUALIFICATIONS,
        ],
        "parts": infos, "platform": platform.platform(), "processor": platform.machine(),
    }
    (OUT_DIR / "d8_meta.json").write_text(json.dumps(meta, indent=1, default=str))
    print(summ.drop(columns=["interval", "quantity_type"]).to_string())
    print(cons[["contrast", "fraction", "role", "macro_f1_diff", "site_boot_lo", "site_boot_hi", "block_boot_lo",
                "block_boot_hi"]].to_string())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--arms", nargs="+", default=None, choices=list(ARMS))
    r.add_argument("--fractions", type=float, nargs="+", default=None)
    r.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS))
    r.add_argument("--splits", type=int, nargs="+", default=list(DEV_FOLDS))
    r.add_argument("--max-parts", type=int, default=None, help="exit after this many new parts (code 3 if more)")
    g = sub.add_parser("gb")
    g.add_argument("--splits", type=int, nargs="+", default=list(DEV_FOLDS))
    sub.add_parser("status")
    sub.add_parser("summarise")
    a = ap.parse_args()
    if getattr(a, "splits", None):
        assert_splits_dev(a.splits)
    t0 = time.time()
    if a.cmd == "run":
        left = run(a.arms, a.fractions, a.seeds, a.splits, a.max_parts)
        print(f"done in {time.time() - t0:.0f}s, {left} parts left", flush=True)
        sys.exit(3 if left else 0)
    elif a.cmd == "gb":
        run_gb(splits=a.splits)
    elif a.cmd == "status":
        for job in todo():
            print(*job)
    else:
        summarise()
    print(f"done in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
