"""D6: masked pretraining then fine-tuning versus training from scratch, 4-fold spatial CV over folds 1 to 4.

Exploratory development evidence for hypothesis DL1 (and a small DL3 label-efficiency curve) of the draft
protocol `docs/dl_eval_protocol.md`. Not a registered result: the protocol is not frozen and fold 0 is never
loaded (data come from `bo.dl.train.load_dev`).

Arms, on the same splits, seeds and fine-tuning protocol as D5 (`bo.dl.train.run_transformer_fold`: epochs
chosen by early stopping on an inner fold among the training folds, then a refit on all training folds):

* ``scratch``: SiteTransformer initialised at random (the D5 arm), normalisation from its training sites.
* ``pretrained``: the encoder of `bo.dl.pretrain` for that split (pretrained, without labels, on the imagery of
  the split's training folds only), classification head initialised at random, then fine-tuned end to end;
  normalisation statistics of the pretraining sites.

Seeds r = 0, 1, 2 set the fine-tuning seed `SEED + r` and, below 100 %, the subsample draw r. Pretraining runs
once per split with `SEED` (a compute saving; pretraining seed variance is not sampled, see d6_meta.json).
Label fractions subsample the training sites of a split, stratified by class, nested (25 % within 100 %).

Outputs (detected quantities): results/dl/d6_cv_metrics.csv, d6_cv_summary.csv, d6_label_efficiency.csv,
d6_cv_confusion.csv, d6_meta.json; parts and pretraining loss curves in data/processed/dl/d6_parts/.

CLI:
    uv run python -m bo.dl.d6 pretrain --splits 1 2 3 4
    uv run python -m bo.dl.d6 run --arms scratch pretrained --seeds 0 1 2 --fractions 1.0 0.25
    uv run python -m bo.dl.d6 summarise
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from dataclasses import asdict

import numpy as np
import pandas as pd
import torch

from bo import paths
from bo.dl.data import CLASSES, CacheConfig, site_table
from bo.dl.model import ModelConfig, SiteTransformer, count_parameters
from bo.dl.pretrain import (
    PARTS_DIR,
    PretrainConfig,
    checkpoint_path,
    load_checkpoint,
    pretrain_split,
)
from bo.dl.train import (
    DEV_FOLDS,
    OUT_DIR,
    TrainConfig,
    cv_splits,
    load_dev,
    pick_device,
    run_transformer_fold,
)

ARMS = ("scratch", "pretrained")
N_BOOT = 2000
PCOLS = [f"p_{c}" for c in CLASSES]


def model_config(months) -> ModelConfig:
    return ModelConfig(n_months=len(months), first_month_of_year=int(months[0][5:7]) - 1)


def subsample(train_idx: np.ndarray, y: np.ndarray, fraction: float, draw: int, split: int) -> np.ndarray:
    """Stratified by class, nested over fractions for a fixed (draw, split): each class keeps the first
    round(fraction * n_c) rows (at least 2) of a fixed permutation. Returns sorted row indices."""
    if fraction >= 1.0:
        return np.sort(train_idx)
    rng = np.random.default_rng((paths.SEED, draw, split))
    keep = []
    for c in range(len(CLASSES)):
        rows = train_idx[y[train_idx] == c]
        perm = rows[rng.permutation(len(rows))]
        keep.append(perm[: max(2, round(fraction * len(rows)))])
    return np.sort(np.concatenate(keep))


def part_name(arm: str, fraction: float, seed_r: int, k: int) -> str:
    return f"{arm}_f{round(fraction * 100):03d}_r{seed_r}_split{k}"


# ----------------------------------------------------------------------------------------------- run


def run_pretrain(splits, pcfg: PretrainConfig | None = None) -> None:
    pcfg = pcfg or PretrainConfig()
    x, mask, table, months = load_dev()
    device = pick_device()
    mcfg = model_config(months)
    for k, tr, _ in cv_splits(table, splits):
        if checkpoint_path(k).exists():
            print(f"split {k}: checkpoint exists, skipped", flush=True)
            continue
        info = pretrain_split(x, mask, table, k, tr, mcfg, pcfg, device)
        print(f"split {k}: pretrained in {info['runtime_s']:.0f}s", flush=True)


def run(arms, seeds, fractions, splits) -> None:
    x, mask, table, months = load_dev()
    y = table["target"].to_numpy()
    device = pick_device()
    mcfg = model_config(months)
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    for fraction in fractions:
        for r in seeds:
            tcfg = TrainConfig(seed=paths.SEED + r)
            for k, tr, va in cv_splits(table, splits):
                tr_sub = subsample(tr, y, fraction, r, k)
                for arm in arms:
                    name = part_name(arm, fraction, r, k)
                    if (PARTS_DIR / f"{name}.csv").exists():
                        continue
                    init_state = stats = None
                    if arm == "pretrained":
                        ck = load_checkpoint(k)
                        if ck["info"]["split"] != k or k in ck["info"]["train_folds"]:
                            raise ValueError(f"checkpoint of split {k} saw its validation fold")
                        init_state, stats = ck["encoder"], (ck["mean"], ck["std"])
                    print(f"== {name}: {len(tr_sub)} training sites", flush=True)
                    proba, info = run_transformer_fold(x, mask, table, k, tr_sub, va, mcfg, tcfg, device,
                                                       init_state=init_state, stats=stats)
                    info.update({"arm": arm, "fraction": fraction, "seed_r": r, "device": str(device),
                                 "train_config": asdict(tcfg)})
                    df = table.iloc[va][["queue_id", "fold"]].reset_index(drop=True)
                    df["arm"], df["fraction"], df["seed_r"] = arm, fraction, r
                    for i, c in enumerate(CLASSES):
                        df[f"p_{c}"] = proba[:, i]
                    df.to_csv(PARTS_DIR / f"{name}.csv", index=False)
                    (PARTS_DIR / f"{name}.json").write_text(json.dumps(info, indent=1, default=float))
                    print(f"== {name}: macro F1 {fast_metrics(y[va], proba)['macro_f1']:.3f} "
                          f"best epoch {info['best_epoch']} {info['runtime_s']:.0f}s", flush=True)


def import_d5() -> int:
    """Copy the D5 transformer out-of-fold predictions as the scratch arm, fraction 1.0, seed r = 0.

    D5 ran `run_transformer_fold` with `TrainConfig()` (seed SEED, i.e. r = 0), `ModelConfig` of the cache and
    no init state, which is exactly the scratch arm here; reusing it saves one full CV run. The configs are
    checked before copying."""
    from bo.dl.train import PARTS_DIR as D5_PARTS

    n = 0
    for k in DEV_FOLDS:
        info = json.loads((D5_PARTS / f"fold{k}_transformer.json").read_text())
        if info["train_config"] != asdict(TrainConfig()):
            raise ValueError(f"D5 fold {k} train config differs from the D6 scratch arm")
        df = pd.read_csv(D5_PARTS / f"fold{k}_transformer.csv")
        if (df["fold"] != k).any():
            raise ValueError("unexpected fold in D5 part")
        out = df[["queue_id", "fold"]].copy()
        out["arm"], out["fraction"], out["seed_r"] = "scratch", 1.0, 0
        for c in PCOLS:
            out[c] = df[c]
        name = part_name("scratch", 1.0, 0, k)
        out.to_csv(PARTS_DIR / f"{name}.csv", index=False)
        info.update({"arm": "scratch", "fraction": 1.0, "seed_r": 0, "source": "D5 part, imported"})
        (PARTS_DIR / f"{name}.json").write_text(json.dumps(info, indent=1, default=float))
        n += 1
    return n


@torch.no_grad()
def frozen_features(model: SiteTransformer, x, mask, idx, mean, std, device) -> np.ndarray:
    """The classifier head input (CLS output concatenated with the mean of valid month outputs), no masking,
    no augmentation, encoder frozen. (N, 2 * d_model)."""
    from torch.utils.data import DataLoader

    from bo.dl.train import MonthStackDataset

    feats = []
    model.eval().to(device)
    cap = {}
    hook = model.head.register_forward_hook(lambda m, i, o: cap.__setitem__("z", i[0]))
    ds = MonthStackDataset(x, mask, idx, np.zeros(len(idx), int), mean, std)
    for xb, vb, _ in DataLoader(ds, batch_size=32):
        model(xb.to(device), vb.to(device))
        feats.append(cap["z"].float().cpu().numpy())
    hook.remove()
    return np.concatenate(feats)


def probe() -> pd.DataFrame:
    """Diagnostic: logistic regression on frozen encoder features, pretrained versus random initialisation,
    per split; fitted on the split's training sites, scored on its validation fold. Fixed C = 1, no tuning."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    from bo.dl.data import channel_stats
    from bo.dl.pretrain import load_pretrained
    from bo.dl.train import seed_everything

    x, mask, table, months = load_dev()
    y = table["target"].to_numpy()
    device = pick_device()
    mcfg = model_config(months)
    rows = []
    for k, tr, va in cv_splits(table):
        ck = load_checkpoint(k)
        for enc in ("pretrained", "random_init"):
            seed_everything(paths.SEED)
            model = SiteTransformer(mcfg)
            if enc == "pretrained":
                load_pretrained(model, ck["encoder"])
                mean, std = ck["mean"], ck["std"]
            else:
                mean, std = channel_stats(x[tr], mask[tr])
            ftr = frozen_features(model, x, mask, tr, mean, std, device)
            fva = frozen_features(model, x, mask, va, mean, std, device)
            clf = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=5000, class_weight="balanced"))
            clf.fit(ftr, y[tr])
            rows.append({"split": k, "encoder": enc, **fast_metrics(y[va], clf.predict_proba(fva))})
            print(rows[-1], flush=True)
    df = pd.DataFrame(rows)
    pooled = df.groupby("encoder")[["accuracy", "macro_f1"]].mean().reset_index().assign(split="mean_over_splits")
    df = pd.concat([df, pooled], ignore_index=True)
    df["quantity_type"] = "detected (model output from imagery); development folds 1 to 4; diagnostic"
    df.to_csv(OUT_DIR / "d6_probe.csv", index=False)
    return df


# ------------------------------------------------------------------------------------------- metrics


def fast_metrics(y: np.ndarray, proba: np.ndarray) -> dict:
    """Accuracy, macro F1 and per-class recall and precision from the confusion matrix (zero division -> 0)."""
    n_c = len(CLASSES)
    pred = proba.argmax(1)
    cm = np.bincount(y * n_c + pred, minlength=n_c * n_c).reshape(n_c, n_c).astype(float)
    tp = np.diag(cm)
    rec = np.divide(tp, cm.sum(1), out=np.zeros(n_c), where=cm.sum(1) > 0)
    prec = np.divide(tp, cm.sum(0), out=np.zeros(n_c), where=cm.sum(0) > 0)
    f1 = np.divide(2 * prec * rec, prec + rec, out=np.zeros(n_c), where=(prec + rec) > 0)
    out = {"n": len(y), "accuracy": float(tp.sum() / max(len(y), 1)), "macro_f1": float(f1.mean())}
    for i, c in enumerate(CLASSES):
        out[f"recall_{c}"], out[f"precision_{c}"] = float(rec[i]), float(prec[i])
    return out


def _boot_index(groups: np.ndarray, n_boot: int, seed: int):
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    members = [np.flatnonzero(groups == g) for g in ug]
    for _ in range(n_boot):
        yield np.concatenate([members[j] for j in rng.integers(len(ug), size=len(ug))])


def seed_mean_ci(y, probas: list[np.ndarray], groups, stat="macro_f1", n_boot=N_BOOT, seed=paths.SEED):
    """95 % percentile interval of the mean over seeds of `stat`, resampling groups (sites or blocks)."""
    d = [np.mean([fast_metrics(y[i], p[i])[stat] for p in probas]) for i in _boot_index(groups, n_boot, seed)]
    return float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def paired_seed_mean_diff_ci(y, pa: list, pb: list, groups, stat="macro_f1", n_boot=N_BOOT, seed=paths.SEED):
    """Interval of mean_seeds(stat_a) minus mean_seeds(stat_b), the same resampled groups for both arms."""
    d = [np.mean([fast_metrics(y[i], p[i])[stat] for p in pa]) - np.mean([fast_metrics(y[i], p[i])[stat] for p in pb])
         for i in _boot_index(groups, n_boot, seed)]
    return float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def summarise() -> None:
    parts = sorted(PARTS_DIR.glob("*_split*.csv"))
    parts = [p for p in parts if not p.name.startswith("pretrain_")]
    pred = pd.concat([pd.read_csv(p) for p in parts], ignore_index=True)
    sites = site_table().set_index("queue_id")
    if (sites.loc[pred["queue_id"], "fold"] == 0).any():
        raise AssertionError("fold 0 predictions must not exist")
    pred["target"] = sites.loc[pred["queue_id"], "target"].to_numpy()
    pred["block_id"] = sites.loc[pred["queue_id"], "block_id"].to_numpy()
    qt = "detected (model output from imagery); development folds 1 to 4, fold 0 unused; exploratory"

    rows, conf = [], []
    for (arm, frac, r), g in pred.groupby(["arm", "fraction", "seed_r"]):
        for k, gk in g.groupby("fold"):
            rows.append({"arm": arm, "fraction": frac, "seed_r": r, "fold": str(k),
                         **fast_metrics(gk["target"].to_numpy(), gk[PCOLS].to_numpy())})
        rows.append({"arm": arm, "fraction": frac, "seed_r": r, "fold": "pooled",
                     **fast_metrics(g["target"].to_numpy(), g[PCOLS].to_numpy())})
        yp = g[PCOLS].to_numpy().argmax(1)
        for i, ct in enumerate(CLASSES):
            for j, cp in enumerate(CLASSES):
                conf.append({"arm": arm, "fraction": frac, "seed_r": r, "true": ct, "pred": cp,
                             "n": int(((g["target"].to_numpy() == i) & (yp == j)).sum())})
    metrics = pd.DataFrame(rows)
    metrics["quantity_type"] = qt
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(OUT_DIR / "d6_cv_metrics.csv", index=False)
    pd.DataFrame(conf).assign(quantity_type=qt).to_csv(OUT_DIR / "d6_cv_confusion.csv", index=False)

    # aligned per-seed probability arrays per (arm, fraction), on the common site order
    order = sorted(set(pred["queue_id"]))
    y = sites.loc[order, "target"].to_numpy()
    site_g = np.asarray(order)
    block_g = sites.loc[order, "block_id"].to_numpy()
    arrays: dict[tuple, dict[int, np.ndarray]] = {}
    for (arm, frac, r), g in pred.groupby(["arm", "fraction", "seed_r"]):
        g = g.set_index("queue_id")
        if set(g.index) != set(order):
            continue  # incomplete run (not all four splits): left out of the summary
        arrays.setdefault((arm, frac), {})[int(r)] = g.loc[order, PCOLS].to_numpy()

    summary = []
    pooled = metrics[metrics["fold"] == "pooled"]
    for (arm, frac), by_seed in sorted(arrays.items()):
        ps = [by_seed[r] for r in sorted(by_seed)]
        pm = pooled[(pooled.arm == arm) & (pooled.fraction == frac) & pooled.seed_r.isin(list(by_seed))]
        fm = metrics[(metrics.arm == arm) & (metrics.fraction == frac) & (metrics.fold != "pooled")
                     & metrics.seed_r.isin(list(by_seed))]
        for s in ("macro_f1", "accuracy", "recall_none", "recall_pv", "recall_battery"):
            row = {"arm": arm, "fraction": frac, "metric": s, "n_seeds": len(ps),
                   "mean_over_seeds": pm[s].mean(), "sd_over_seeds": pm[s].std(ddof=1) if len(ps) > 1 else np.nan,
                   "sd_over_folds_and_seeds": fm[s].std(ddof=1), "n_sites": len(order)}
            if s in ("macro_f1", "accuracy"):
                row["site_boot_lo"], row["site_boot_hi"] = seed_mean_ci(y, ps, site_g, s)
                row["block_boot_lo"], row["block_boot_hi"] = seed_mean_ci(y, ps, block_g, s)
            summary.append(row)
    diffs = []
    for frac in sorted({f for _, f in arrays}):
        a, b = arrays.get(("pretrained", frac)), arrays.get(("scratch", frac))
        if not a or not b:
            continue
        common = sorted(set(a) & set(b))
        pa, pb = [a[r] for r in common], [b[r] for r in common]
        for s in ("macro_f1", "accuracy"):
            per_seed = [fast_metrics(y, pa[i])[s] - fast_metrics(y, pb[i])[s] for i in range(len(common))]
            lo_s, hi_s = paired_seed_mean_diff_ci(y, pa, pb, site_g, s)
            lo_b, hi_b = paired_seed_mean_diff_ci(y, pa, pb, block_g, s)
            diffs.append({"arm": "pretrained_minus_scratch", "fraction": frac, "metric": s,
                          "n_seeds": len(common), "mean_over_seeds": float(np.mean(per_seed)),
                          "sd_over_seeds": float(np.std(per_seed, ddof=1)) if len(common) > 1 else np.nan,
                          "per_seed": ";".join(f"{v:.4f}" for v in per_seed),
                          "site_boot_lo": lo_s, "site_boot_hi": hi_s, "block_boot_lo": lo_b, "block_boot_hi": hi_b,
                          "n_sites": len(order)})
    summ = pd.DataFrame(summary + diffs)
    summ["n_boot"] = N_BOOT
    summ["n_blocks"] = len(np.unique(block_g))
    summ["interval"] = "95 % percentile, resampling sites or 50 km blocks; each replicate averages the seeds"
    summ["quantity_type"] = qt
    summ.to_csv(OUT_DIR / "d6_cv_summary.csv", index=False)
    le = summ[summ.metric == "macro_f1"][["arm", "fraction", "n_seeds", "mean_over_seeds", "sd_over_seeds",
                                          "site_boot_lo", "site_boot_hi", "block_boot_lo", "block_boot_hi",
                                          "n_sites", "quantity_type"]]
    le.sort_values(["fraction", "arm"]).to_csv(OUT_DIR / "d6_label_efficiency.csv", index=False)

    infos = {p.stem: json.loads(p.read_text()) for p in sorted(PARTS_DIR.glob("*_split*.json"))}
    runs = []
    for name, v in infos.items():
        runs.append({"part": name, "arm": v["arm"], "fraction": v["fraction"], "seed_r": v["seed_r"],
                     "split": v["fold"], "inner_fold": v["inner_fold"], "best_epoch": v["best_epoch"],
                     "n_train": v["n_train"], "runtime_s": round(v["runtime_s"], 1),
                     "inner_val_loss_min": min((h["val_loss"] for h in v["history_inner"]), default=None)})
    pre = {}
    for p in sorted(PARTS_DIR.glob("pretrain_split*.csv")):
        h = pd.read_csv(p)
        pre[p.stem] = {"epochs": len(h), "runtime_s": float(h["seconds"].sum()),
                       "train_loss_first": float(h["train_loss"].iloc[0]),
                       "train_loss_last": float(h["train_loss"].iloc[-1]),
                       "monitor_loss_first": float(h["monitor_loss_fixed_mask"].iloc[0]),
                       "monitor_loss_last": float(h["monitor_loss_fixed_mask"].iloc[-1])}
    meta = {
        "task": "D6 masked pretraining versus scratch, 4-fold spatial CV over folds 1 to 4, fold 0 never loaded",
        "status": "exploratory development evidence for DL1 and DL3; protocol docs/dl_eval_protocol.md not frozen",
        "quantity_type": qt, "cache": CacheConfig().name, "classes": CLASSES, "seed_base": paths.SEED,
        "seeds": "fine-tuning seed SEED + r; subsample draw r below 100 %",
        "pretrain_config": asdict(PretrainConfig()), "train_config": asdict(TrainConfig()),
        "model_config": model_config(np.array(["2017-01"] * 118)).to_dict(),
        "n_parameters_classifier": count_parameters(SiteTransformer(model_config(np.array(["2017-01"] * 118)))),
        "pretraining": pre, "runs": runs,
        "design_notes": [
            "pretraining once per split with seed SEED; its seed variance is not sampled",
            "scratch arm, fraction 1.0, r = 0 is the D5 transformer run (same code path, configs and seed), imported",
            ("pretraining sees the imagery (no labels) of the three training folds of the split, which include the "
             "inner fold used for epoch selection; the outer validation fold is never seen"),
            "pretrained arm normalises with the statistics of the pretraining sites (training folds of the split)",
            "fine-tuning hyperparameters identical to D5 for both arms (no separate tuning of the pretrained arm)",
            "label fractions subsample sites stratified by class (protocol 3.5 asks for 2 km clusters; deviation)",
            "intervals: percentile bootstrap over sites or 50 km blocks of the pooled out-of-fold predictions",
        ],
        "torch": torch.__version__, "platform": platform.platform(), "processor": platform.machine(),
    }
    (OUT_DIR / "d6_meta.json").write_text(json.dumps(meta, indent=1, default=str))
    print(summ.drop(columns=["interval", "quantity_type"]).to_string())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pretrain")
    p.add_argument("--splits", type=int, nargs="+", default=list(DEV_FOLDS))
    p.add_argument("--epochs", type=int, default=PretrainConfig.epochs)
    r = sub.add_parser("run")
    r.add_argument("--arms", nargs="+", default=list(ARMS), choices=ARMS)
    r.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    r.add_argument("--fractions", type=float, nargs="+", default=[1.0, 0.25])
    r.add_argument("--splits", type=int, nargs="+", default=list(DEV_FOLDS))
    sub.add_parser("summarise")
    sub.add_parser("import-d5")
    sub.add_parser("probe")
    a = ap.parse_args()
    if getattr(a, "splits", None) and 0 in a.splits:
        raise SystemExit("fold 0 is held out")
    t0 = time.time()
    if a.cmd == "pretrain":
        run_pretrain(a.splits, PretrainConfig(epochs=a.epochs))
    elif a.cmd == "probe":
        probe()
    elif a.cmd == "import-d5":
        print(f"imported {import_d5()} D5 parts as scratch r0")
    elif a.cmd == "run":
        run(a.arms, a.seeds, a.fractions, a.splits)
    else:
        summarise()
    print(f"done in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
