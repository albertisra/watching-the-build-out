"""Supervised site-class baselines on the tensor cache, 4-fold spatial CV over folds 1 to 4 (task D5).

Two models on the same cache, the same folds and the same targets:

* ``transformer``: `bo.dl.model.SiteTransformer` trained with AdamW and class-weighted cross entropy.
  The number of epochs is chosen by early stopping on an inner fold (one of the three training folds),
  then the model is refit on all three training folds for that many epochs. The outer validation fold is
  only scored, never used for early stopping, so its scores are not tuned on.
* ``gb``: sklearn HistGradientBoosting on per-site yearly summaries (medians of chip medians and chip
  standard deviations of the 8 channels and 3 indices), fixed hyperparameters, no tuning.

Fold 0 (role "test") is never loaded into any array used here. Normalisation statistics come from the
training sites of each split only. Targets are the registry stratum identity (none, pv, battery); no registry
date, status or capacity is an input (circularity guard, asserted by `assert_inputs_allowed`).

Outputs (detected quantities, i.e. model outputs from imagery):
    results/dl/d5_cv_metrics.csv, d5_cv_summary.csv, d5_cv_by_stratum.csv, d5_cv_confusion.csv, d5_meta.json
    (aggregates); per-site predictions in data/processed/dl/d5_cv_predictions.csv (private store, review D8 M4)

CLI:
    uv run python -m bo.dl.train run --folds 1 2 3 4 --models transformer gb
    uv run python -m bo.dl.train summarise
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
import torch
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import f1_score, precision_recall_fscore_support
from torch import nn
from torch.utils.data import DataLoader, Dataset

from bo import paths
from bo.dl.data import CACHE_DIR, CHANNELS, CLASSES, CacheConfig, channel_stats, site_table
from bo.dl.guards import assert_dev_table, assert_no_registry_columns, model_frame
from bo.dl.model import ModelConfig, SiteTransformer, count_parameters

DEV_FOLDS = (1, 2, 3, 4)
OUT_DIR = paths.RESULTS / "dl"
PARTS_DIR = CACHE_DIR / "d5_parts"
PREDICTIONS = CACHE_DIR / "d5_cv_predictions.csv"  # per-site rows stay out of results/ (protocol 8, review M4)

# Circularity guard: the only arrays any model sees are the imagery cache arrays.
ALLOWED_INPUT_ARRAYS = ("x", "mask")
INDEX_NAMES = ("NDVI", "NDBI", "VHminusVV")
GB_VARIABLES = tuple(CHANNELS) + INDEX_NAMES
FORBIDDEN_TOKENS = ("date", "status", "capacity", "mw", "mwh", "commission", "reg_", "size", "stratum")
# Input views of MonthStackDataset: "full" (D5 to D8), and the two shortcut-probe views of protocol 5.4.6 and
# review D5-3 ("mask_only": values 0, masks kept; "values_only": mask channels 1, all months valid).
INPUT_VIEWS = ("full", "mask_only", "values_only")


@dataclass(frozen=True)
class TrainConfig:
    batch_size: int = 16
    lr: float = 1e-3
    weight_decay: float = 0.05
    max_epochs: int = 40
    min_epochs: int = 5
    patience: int = 8
    month_dropout: float = 0.15
    grad_clip: float = 1.0
    seed: int = paths.SEED


# ----------------------------------------------------------------------------------------------- data


def assert_inputs_allowed(columns) -> None:
    """Raise if any model input is not on the allow-list or looks like a registry field."""
    allowed = set(ALLOWED_INPUT_ARRAYS) | set(gb_feature_names())
    for c in columns:
        if c not in allowed:
            raise AssertionError(f"input {c!r} is not on the allow-list")
        if any(tok in c.lower() for tok in FORBIDDEN_TOKENS):
            raise AssertionError(f"input {c!r} looks like a registry field")


def load_dev(cfg: CacheConfig | None = None) -> tuple[np.ndarray, np.ndarray, pd.DataFrame, np.ndarray]:
    """Development sites (folds 1 to 4) only: x, mask, aligned site table, months. Fold 0 rows are dropped
    before the arrays are subset, so no fold-0 value is held in memory after this returns."""
    cfg = cfg or CacheConfig()
    sites = site_table()
    path = CACHE_DIR / f"{cfg.name}.npz"
    with np.load(path) as z:
        qid = z["queue_id"].astype(str)
        months = z["months"].astype(str)
        dev = sites[sites["fold"].isin(DEV_FOLDS)].set_index("queue_id")
        keep = np.flatnonzero(np.isin(qid, dev.index))
        assert_dev_table(dev.reset_index())  # fold 0 and fold-0-adjacent sites refused before any array is read
        read = ("x", "mask")
        assert_inputs_allowed(read)
        assert_no_registry_columns(read, "cache arrays")
        x = z["x"][keep]
        mask = z["mask"][keep]
    table = dev.loc[qid[keep]].reset_index()
    assert set(table["fold"]) <= set(DEV_FOLDS) and (table["role"] != "test").all()
    assert_dev_table(table)
    model_frame(table)  # the part of the table that reaches a model passes the shared deny-list
    return x, mask, table, months


def cv_splits(table: pd.DataFrame, folds=DEV_FOLDS) -> Iterator[tuple[int, np.ndarray, np.ndarray]]:
    """Yield (validation fold, train row indices, validation row indices) for each validation fold in
    `folds`; training rows are the other development folds. Refuses fold 0 or test rows."""
    if (table["fold"] == 0).any() or (table["role"] == "test").any():
        raise ValueError("fold 0 / test rows must not reach the CV split helper")
    f = table["fold"].to_numpy()
    for k in folds:
        if k not in DEV_FOLDS:
            raise ValueError(f"fold {k} is not a development fold (fold 0 is held out)")
        yield k, np.flatnonzero((f != k) & np.isin(f, DEV_FOLDS)), np.flatnonzero(f == k)


class MonthStackDataset(Dataset):
    """float16 cache rows to normalised float32 tensors (T, 10, H, W) plus month validity (T,)."""

    def __init__(self, x, mask, idx, targets, mean, std, augment=False, month_dropout=0.0, seed=paths.SEED,
                 clip: float | None = None, view: str = "full"):
        self.x, self.mask, self.idx, self.targets = x, mask, np.asarray(idx), np.asarray(targets)
        self.clip = clip  # D6b: clip normalised values to +-clip sd; None (D5, D6) leaves them unclipped
        if view not in INPUT_VIEWS:
            raise ValueError(f"unknown input view {view!r}")
        self.view = view  # shortcut probe (protocol 5.4.6); "full" is D5 to D8
        self.mean = mean.astype(np.float32)[:, None, None]
        self.std = std.astype(np.float32)[:, None, None]
        self.augment, self.month_dropout, self.seed = augment, month_dropout, seed
        self.epoch = 0

    def __len__(self) -> int:
        return len(self.idx)

    def __getitem__(self, i):
        r = self.idx[i]
        xi = (self.x[r].astype(np.float32) - self.mean) / self.std
        if self.clip is not None:
            np.clip(xi, -self.clip, self.clip, out=xi)
        m = self.mask[r].astype(np.float32)
        xi[:, :6] *= m[:, 0:1]
        xi[:, 6:] *= m[:, 1:2]
        valid = m.reshape(m.shape[0], -1).max(axis=1) > 0
        if self.view == "mask_only":  # values set to 0, masks and month validity kept
            xi[:] = 0.0
        elif self.view == "values_only":  # mask channels set to 1 and every month marked valid
            m = np.ones_like(m)
            valid = np.ones_like(valid)
        arr = np.concatenate([xi, m], axis=1)
        if self.augment:
            rng = np.random.default_rng((self.seed, self.epoch, int(r)))
            arr = np.rot90(arr, k=int(rng.integers(4)), axes=(-2, -1))
            if rng.random() < 0.5:
                arr = arr[..., ::-1]
            if self.month_dropout > 0:
                drop = rng.random(arr.shape[0]) < self.month_dropout
                valid = valid & ~drop
                arr = arr.copy()
                arr[~valid] = 0.0
        return (
            torch.from_numpy(np.ascontiguousarray(arr)),
            torch.from_numpy(valid),
            torch.tensor(int(self.targets[i])),
        )


# ---------------------------------------------------------------------------------------- transformer


def pick_device() -> torch.device:
    return torch.device("mps") if torch.backends.mps.is_available() else torch.device("cpu")


def seed_everything(seed: int) -> None:
    np.random.seed(seed % 2**32)
    torch.manual_seed(seed)


def class_weights(y: np.ndarray, n_classes: int = len(CLASSES)) -> torch.Tensor:
    counts = np.bincount(y, minlength=n_classes).astype(np.float64)
    w = counts.sum() / (n_classes * np.maximum(counts, 1))
    return torch.tensor(w, dtype=torch.float32)


@torch.no_grad()
def predict_proba(model, loader, device) -> np.ndarray:
    model.eval()
    out = []
    for xb, vb, _ in loader:
        out.append(torch.softmax(model(xb.to(device), vb.to(device)), -1).float().cpu().numpy())
    return np.concatenate(out)


SCHEDULES = ("default", "low_encoder_lr", "head_then_unfreeze")
ENCODER_LR_FACTOR = 0.1  # D6b schedules (b) and (c): encoder learning rate = head learning rate x this
HEAD_ONLY_EPOCHS = 5  # D6b schedule (c): epochs with a frozen encoder before unfreezing


def make_optimizer(model: nn.Module, tcfg, schedule: str = "default") -> torch.optim.Optimizer:
    """AdamW. ``default`` is the D5 optimiser (one group, all parameters). The D6b schedules put the
    classification head (``head.*``) in its own group at ``tcfg.lr`` and every other weight at
    ``tcfg.lr * ENCODER_LR_FACTOR``."""
    if schedule == "default":
        return torch.optim.AdamW(model.parameters(), lr=tcfg.lr, weight_decay=tcfg.weight_decay)
    if schedule not in SCHEDULES:
        raise ValueError(f"unknown schedule {schedule!r}")
    head = [p for n, p in model.named_parameters() if n.startswith("head.")]
    enc = [p for n, p in model.named_parameters() if not n.startswith("head.")]
    return torch.optim.AdamW([{"params": enc, "lr": tcfg.lr * ENCODER_LR_FACTOR, "name": "encoder"},
                              {"params": head, "lr": tcfg.lr, "name": "head"}], weight_decay=tcfg.weight_decay)


def drop_encoder_grads(model: nn.Module) -> None:
    """Frozen-encoder step: discard encoder gradients so AdamW skips those weights (no update, no optimiser
    state). Used instead of requires_grad=False, which sends MPS attention down a path without dropout support."""
    for n, p in model.named_parameters():
        if not n.startswith("head."):
            p.grad = None


def _fit(x, mask, y, train_idx, val_idx, mcfg, tcfg, device, n_epochs=None, log=None, init_state=None,
         stats=None, schedule: str = "default", clip: float | None = None, view: str = "full"):
    """Train on train_idx. If n_epochs is None, early-stop on val_idx (an inner fold) and return the best
    epoch; otherwise train exactly n_epochs. Normalisation from train_idx only, unless `stats` (mean, std)
    is given (D6: the statistics of the pretraining sites, i.e. the training folds of the outer split).
    `init_state` (D6) is a pretrained encoder state loaded into every non-head weight; None keeps D5.
    `schedule` and `clip` (D6b): see `make_optimizer`; with ``head_then_unfreeze`` the encoder is frozen for the
    first HEAD_ONLY_EPOCHS epochs and early stopping may not stop before HEAD_ONLY_EPOCHS + min_epochs. The
    defaults reproduce D5 exactly. `view` (shortcut probe) selects the input view of `MonthStackDataset`."""
    seed_everything(tcfg.seed)
    mean, std = channel_stats(x[train_idx], mask[train_idx]) if stats is None else stats
    ds_tr = MonthStackDataset(x, mask, train_idx, y[train_idx], mean, std, True, tcfg.month_dropout, tcfg.seed,
                              clip=clip, view=view)
    g = torch.Generator().manual_seed(tcfg.seed)
    dl_tr = DataLoader(ds_tr, batch_size=tcfg.batch_size, shuffle=True, generator=g)
    model = SiteTransformer(mcfg)
    if init_state is not None:
        from bo.dl.pretrain import load_pretrained

        load_pretrained(model, init_state)
    model = model.to(device)
    opt = make_optimizer(model, tcfg, schedule)
    head_only = HEAD_ONLY_EPOCHS if schedule == "head_then_unfreeze" else 0
    min_epochs = tcfg.min_epochs + head_only
    loss_fn = nn.CrossEntropyLoss(weight=class_weights(y[train_idx], mcfg.n_classes).to(device))
    dl_va = None
    if n_epochs is None:
        ds_va = MonthStackDataset(x, mask, val_idx, y[val_idx], mean, std, clip=clip, view=view)
        dl_va = DataLoader(ds_va, batch_size=32)
    best = (np.inf, 0, None)
    history = []
    epochs = tcfg.max_epochs if n_epochs is None else n_epochs
    for ep in range(1, epochs + 1):
        model.train()
        ds_tr.epoch = ep
        tot, nb = 0.0, 0
        for xb, vb, yb in dl_tr:
            xb, vb, yb = xb.to(device), vb.to(device), yb.to(device)
            loss = loss_fn(model(xb, vb), yb)
            opt.zero_grad()
            loss.backward()
            if ep <= head_only:
                drop_encoder_grads(model)
            nn.utils.clip_grad_norm_(model.parameters(), tcfg.grad_clip)
            opt.step()
            tot, nb = tot + loss.item(), nb + 1
        rec = {"epoch": ep, "train_loss": tot / nb}
        if dl_va is not None:
            p = predict_proba(model, dl_va, device)
            yv = y[val_idx]
            w = class_weights(y[train_idx], mcfg.n_classes).numpy()
            nll = -np.log(np.clip(p[np.arange(len(yv)), yv], 1e-7, 1))
            rec["val_loss"] = float((w[yv] * nll).sum() / w[yv].sum())
            rec["val_macro_f1"] = float(f1_score(yv, p.argmax(1), average="macro"))
            if rec["val_loss"] < best[0]:
                best = (rec["val_loss"], ep, None)
            elif ep >= min_epochs and ep - best[1] >= tcfg.patience:
                history.append(rec)
                if log:
                    log(rec)
                break
        history.append(rec)
        if log:
            log(rec)
    return model, mean, std, max(best[1], min_epochs) if n_epochs is None else n_epochs, history


def run_transformer_fold(x, mask, table, k, train_idx, val_idx, mcfg, tcfg, device, init_state=None, stats=None,
                         view: str = "full"):
    y = table["target"].to_numpy()
    tr_folds = sorted(set(table["fold"].to_numpy()[train_idx]))
    inner = tr_folds[(k - 1) % len(tr_folds)]  # fixed rotation, one inner fold per split
    f = table["fold"].to_numpy()
    in_tr = train_idx[f[train_idx] != inner]
    in_va = train_idx[f[train_idx] == inner]
    t0 = time.time()

    def log(r):
        print(f"  fold {k} " + " ".join(f"{a}={b:.4g}" if isinstance(b, float) else f"{a}={b}" for a, b in r.items()),
              flush=True)

    print(f"fold {k}: inner early stopping on fold {inner}", flush=True)
    _, _, _, best_ep, hist_inner = _fit(x, mask, y, in_tr, in_va, mcfg, tcfg, device, log=log,
                                        init_state=init_state, stats=stats, view=view)
    print(f"fold {k}: refit on folds {tr_folds} for {best_ep} epochs", flush=True)
    model, mean, std, _, hist_refit = _fit(x, mask, y, train_idx, None, mcfg, tcfg, device, n_epochs=best_ep,
                                           log=log, init_state=init_state, stats=stats, view=view)
    ds_va = MonthStackDataset(x, mask, val_idx, y[val_idx], mean, std, view=view)
    proba = predict_proba(model, DataLoader(ds_va, batch_size=32), device)
    info = {"fold": k, "inner_fold": int(inner), "best_epoch": int(best_ep), "runtime_s": time.time() - t0,
            "history_inner": hist_inner, "history_refit": hist_refit,
            "n_train": len(train_idx), "n_val": len(val_idx)}
    return proba, info


# ----------------------------------------------------------------------------------- gradient boosting


def gb_feature_names(years=range(2017, 2027)) -> list[str]:
    return [f"{stat}_{v}_{yr}" for yr in years for stat in ("med", "sd") for v in GB_VARIABLES]


def monthly_chip_summaries(x: np.ndarray, mask: np.ndarray, chunk: int = 16) -> np.ndarray:
    """(N, T, 2, V): per month, median and standard deviation over valid pixels of each channel and index.
    NaN where the month has no valid pixel (kept missing, not filled)."""
    n, t = x.shape[:2]
    out = np.full((n, t, 2, len(GB_VARIABLES)), np.nan, dtype=np.float32)
    for s in range(0, n, chunk):
        xi = x[s : s + chunk].astype(np.float32)
        m = mask[s : s + chunk].astype(bool)
        xi[:, :, :6][~np.broadcast_to(m[:, :, 0:1], xi[:, :, :6].shape)] = np.nan
        xi[:, :, 6:][~np.broadcast_to(m[:, :, 1:2], xi[:, :, 6:].shape)] = np.nan
        b04, b08, b11 = xi[:, :, 2], xi[:, :, 3], xi[:, :, 4]
        with np.errstate(divide="ignore", invalid="ignore"):
            ndvi = (b08 - b04) / (b08 + b04)
            ndbi = (b11 - b08) / (b11 + b08)
        ndvi[~np.isfinite(ndvi)] = np.nan
        ndbi[~np.isfinite(ndbi)] = np.nan
        allv = np.concatenate([xi, ndvi[:, :, None], ndbi[:, :, None], (xi[:, :, 7] - xi[:, :, 6])[:, :, None]], 2)
        flat = allv.reshape(*allv.shape[:3], -1)
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            out[s : s + chunk, :, 0] = np.nanmedian(flat, axis=-1)
            out[s : s + chunk, :, 1] = np.nanstd(flat, axis=-1)
    return out


def gb_features(x: np.ndarray, mask: np.ndarray, months: np.ndarray) -> pd.DataFrame:
    """Per-site yearly medians of the monthly chip summaries; columns follow `gb_feature_names`."""
    import warnings

    summ = monthly_chip_summaries(x, mask)
    years = np.array([int(m[:4]) for m in months])
    cols = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        for yr in range(2017, 2027):
            sel = years == yr
            agg = np.nanmedian(summ[:, sel], axis=1)  # (N, 2, V)
            for si, stat in enumerate(("med", "sd")):
                for vi, v in enumerate(GB_VARIABLES):
                    cols[f"{stat}_{v}_{yr}"] = agg[:, si, vi]
    df = pd.DataFrame(cols)[gb_feature_names()]
    assert_inputs_allowed(df.columns)
    assert_no_registry_columns(df, "GB feature frame")
    return df


def make_gb(seed: int = paths.SEED) -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(
        max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=10, l2_regularization=1.0,
        class_weight="balanced", early_stopping=False, random_state=seed % 2**32,
    )


# ----------------------------------------------------------------------------------------------- metrics


def metric_row(y: np.ndarray, proba: np.ndarray) -> dict:
    pred = proba.argmax(1)
    p, r, _, _ = precision_recall_fscore_support(y, pred, labels=range(len(CLASSES)), zero_division=0)
    row = {"n": len(y), "accuracy": float((pred == y).mean()),
           "macro_f1": float(f1_score(y, pred, labels=range(len(CLASSES)), average="macro", zero_division=0))}
    for i, c in enumerate(CLASSES):
        row[f"recall_{c}"] = float(r[i])
        row[f"precision_{c}"] = float(p[i])
    return row


def bootstrap_ci(y, proba, groups, n_boot=2000, seed=paths.SEED, stats=("accuracy", "macro_f1")):
    """Percentile 95 % intervals by resampling groups (sites or spatial blocks) with replacement."""
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    members = [np.flatnonzero(groups == g) for g in ug]
    draws = {s: [] for s in stats}
    for _ in range(n_boot):
        idx = np.concatenate([members[j] for j in rng.integers(len(ug), size=len(ug))])
        m = metric_row(y[idx], proba[idx])
        for s in stats:
            draws[s].append(m[s])
    return {s: (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))) for s, v in draws.items()}


def paired_diff_ci(y, pa, pb, groups, n_boot=2000, seed=paths.SEED, stat="macro_f1"):
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    members = [np.flatnonzero(groups == g) for g in ug]
    d = []
    for _ in range(n_boot):
        idx = np.concatenate([members[j] for j in rng.integers(len(ug), size=len(ug))])
        d.append(metric_row(y[idx], pa[idx])[stat] - metric_row(y[idx], pb[idx])[stat])
    return float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


# ---------------------------------------------------------------------------------------------- driver


def run(folds, models, tcfg: TrainConfig = TrainConfig()) -> None:
    t_load = time.time()
    x, mask, table, months = load_dev()
    print(f"loaded {len(table)} development sites in {time.time() - t_load:.1f}s", flush=True)
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    y = table["target"].to_numpy()
    device = pick_device()
    mcfg = ModelConfig(n_months=len(months), first_month_of_year=int(months[0][5:7]) - 1)
    feats = None
    if "gb" in models:
        t0 = time.time()
        feats = gb_features(x, mask, months)
        feat_s = time.time() - t0
    for k, tr, va in cv_splits(table, folds):
        base = table.iloc[va][["queue_id", "fold"]].reset_index(drop=True)
        if "gb" in models:
            t0 = time.time()
            clf = make_gb(tcfg.seed).fit(feats.iloc[tr], y[tr])
            proba = clf.predict_proba(feats.iloc[va])
            _write_part(base, proba, "gb", k, {"fold": k, "runtime_s": time.time() - t0 + feat_s / len(folds),
                                               "n_features": feats.shape[1], "n_train": len(tr), "n_val": len(va)})
        if "transformer" in models:
            proba, info = run_transformer_fold(x, mask, table, k, tr, va, mcfg, tcfg, device)
            info.update({"device": str(device), "n_parameters": count_parameters(SiteTransformer(mcfg)),
                         "model_config": mcfg.to_dict(), "train_config": asdict(tcfg)})
            _write_part(base, proba, "transformer", k, info)


def _write_part(base, proba, model, k, info):
    df = base.copy()
    df["model"] = model
    for i, c in enumerate(CLASSES):
        df[f"p_{c}"] = proba[:, i]
    df.to_csv(PARTS_DIR / f"fold{k}_{model}.csv", index=False)
    (PARTS_DIR / f"fold{k}_{model}.json").write_text(json.dumps(info, indent=1, default=float))
    print(f"fold {k} {model}: " + json.dumps(metric_row(_targets(df), proba)), flush=True)


def _targets(df: pd.DataFrame) -> np.ndarray:
    t = site_table().set_index("queue_id")
    return t.loc[df["queue_id"], "target"].to_numpy()


def summarise() -> None:
    parts = sorted(PARTS_DIR.glob("fold*_*.csv"))
    pred = pd.concat([pd.read_csv(p) for p in parts], ignore_index=True)
    sites = site_table().set_index("queue_id")
    assert (sites.loc[pred["queue_id"], "fold"] != 0).all(), "fold 0 predictions must not exist"
    pred = pred.sort_values(["model", "fold", "queue_id"]).reset_index(drop=True)
    pcols = [f"p_{c}" for c in CLASSES]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PREDICTIONS.parent.mkdir(parents=True, exist_ok=True)
    pred[["queue_id", "fold", "model", *pcols]].to_csv(PREDICTIONS, index=False)

    rows, summary, strat = [], [], []
    probas = {}
    for model, g in pred.groupby("model"):
        y_all = sites.loc[g["queue_id"], "target"].to_numpy()
        for k, gk in g.groupby("fold"):
            yk = sites.loc[gk["queue_id"], "target"].to_numpy()
            rows.append({"model": model, "fold": str(k), **metric_row(yk, gk[pcols].to_numpy())})
        pooled = metric_row(y_all, g[pcols].to_numpy())
        rows.append({"model": model, "fold": "pooled", **pooled})
        fold_rows = pd.DataFrame([r for r in rows if r["model"] == model and r["fold"] != "pooled"])
        ci_site = bootstrap_ci(y_all, g[pcols].to_numpy(), g["queue_id"].to_numpy())
        ci_block = bootstrap_ci(y_all, g[pcols].to_numpy(), sites.loc[g["queue_id"], "block_id"].to_numpy())
        for s in ("accuracy", "macro_f1"):
            summary.append({"model": model, "metric": s, "mean_over_folds": fold_rows[s].mean(),
                            "sd_over_folds": fold_rows[s].std(ddof=1), "pooled": pooled[s],
                            "site_boot_lo": ci_site[s][0], "site_boot_hi": ci_site[s][1],
                            "block_boot_lo": ci_block[s][0], "block_boot_hi": ci_block[s][1],
                            "n_sites": len(g), "n_boot": 2000})
        probas[model] = g.set_index("queue_id")[pcols]
        st = sites.loc[g["queue_id"]]
        hit = g[pcols].to_numpy().argmax(1) == y_all
        for col in ("stratum", "reg_size_class"):
            for lev, idx in st.reset_index().groupby(st[col].fillna("none").to_numpy()).indices.items():
                strat.append({"model": model, "grouping": col, "level": lev, "n": len(idx),
                              "share_correct": float(hit[idx].mean())})
    if {"transformer", "gb"} <= set(probas):
        common = probas["transformer"].index.intersection(probas["gb"].index)
        yc = sites.loc[common, "target"].to_numpy()
        pa, pb = probas["transformer"].loc[common].to_numpy(), probas["gb"].loc[common].to_numpy()
        for s in ("macro_f1", "accuracy"):
            d = metric_row(yc, pa)[s] - metric_row(yc, pb)[s]
            lo_s, hi_s = paired_diff_ci(yc, pa, pb, common.to_numpy(), stat=s)
            lo_b, hi_b = paired_diff_ci(yc, pa, pb, sites.loc[common, "block_id"].to_numpy(), stat=s)
            summary.append({"model": "transformer_minus_gb", "metric": s, "pooled": d,
                            "site_boot_lo": lo_s, "site_boot_hi": hi_s, "block_boot_lo": lo_b,
                            "block_boot_hi": hi_b, "n_sites": len(common), "n_boot": 2000})
    pd.DataFrame(rows).to_csv(OUT_DIR / "d5_cv_metrics.csv", index=False)
    pd.DataFrame(summary).to_csv(OUT_DIR / "d5_cv_summary.csv", index=False)
    pd.DataFrame(strat).to_csv(OUT_DIR / "d5_cv_by_stratum.csv", index=False)
    conf = []
    for model, g in pred.groupby("model"):
        yt = sites.loc[g["queue_id"], "target"].to_numpy()
        yp = g[pcols].to_numpy().argmax(1)
        for i, ct in enumerate(CLASSES):
            for j, cp in enumerate(CLASSES):
                conf.append({"model": model, "true": ct, "pred": cp, "n": int(((yt == i) & (yp == j)).sum())})
    pd.DataFrame(conf).to_csv(OUT_DIR / "d5_cv_confusion.csv", index=False)

    infos = {p.stem: json.loads(p.read_text()) for p in sorted(PARTS_DIR.glob("fold*_*.json"))}
    for v in infos.values():  # keep meta small: drop per-epoch histories except summaries
        for h in ("history_inner", "history_refit"):
            if h in v:
                v[h + "_n_epochs"] = len(v[h])
                v[h + "_last"] = v[h][-1] if v[h] else None
                del v[h]
    meta = {
        "task": "D5 supervised site-class baselines, 4-fold spatial CV over folds 1 to 4 (fold 0 unused)",
        "quantity_type": "detected (model output from imagery); targets are registry identity only",
        "cache": CacheConfig().name, "classes": CLASSES, "seed": paths.SEED,
        "early_stopping": "inner fold among the three training folds, then refit on all three",
        "gb_hyperparameters": make_gb().get_params(), "gb_features": "yearly medians 2017 to 2026 of monthly "
        "chip median and chip sd of 8 channels and NDVI, NDBI, VH minus VV; NaN kept",
        "folds": infos, "torch": torch.__version__, "platform": platform.platform(),
        "processor": platform.machine(),
    }
    (OUT_DIR / "d5_meta.json").write_text(json.dumps(meta, indent=1, default=str))
    print(pd.DataFrame(summary).to_string())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--folds", type=int, nargs="+", default=list(DEV_FOLDS))
    r.add_argument("--models", nargs="+", default=["gb", "transformer"], choices=["gb", "transformer"])
    r.add_argument("--max-epochs", type=int, default=TrainConfig.max_epochs)
    sub.add_parser("summarise")
    a = ap.parse_args()
    if a.cmd == "run":
        if 0 in a.folds:
            raise SystemExit("fold 0 is held out")
        run(a.folds, a.models, TrainConfig(max_epochs=a.max_epochs))
    else:
        summarise()


if __name__ == "__main__":
    main()
