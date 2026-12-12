"""D6b: masked pretraining on a larger unlabelled pool and three fine-tuning schedules (docs/dl_plan.md).

Exploratory development evidence for DL1 and DL3 of the draft protocol `docs/dl_eval_protocol.md`, in the same
4-fold spatial CV over folds 1 to 4 as D5 and D6. Fold 0 is never loaded (`bo.dl.train.load_dev`).

Arms (same splits, seeds, label fractions and subsamples as D6, `bo.dl.d6.subsample`):

* ``scratch``: the D6 scratch parts (D5 code path, defaults), reused unchanged from `d6_parts`.
* ``d6_pretrained``: the D6 encoder of the split (pretrained on the imagery of its three training folds).
* ``pool_pretrained``: an encoder pretrained on the Earth Engine pool (`data/processed/dl/pool_ee/`) plus the
  three training folds of the split. Normalisation statistics come from those same rows. Inputs are clipped to
  +-CLIP sd after normalisation, in pretraining and fine-tuning, because pool Sentinel-1 VH has outliers.

Fine-tuning schedules for the pretrained arms (`bo.dl.train.SCHEDULES`): ``default`` (D5), ``low_encoder_lr``
(encoder learning rate 0.1 x head), ``head_then_unfreeze`` (encoder frozen for HEAD_ONLY_EPOCHS epochs, then
the low encoder learning rate). The schedule is chosen per run on the inner fold only: each schedule is
early-stopped on the inner fold, the one with the lowest class-weighted inner validation loss at its selected
epoch is refit on all training folds of the split. The outer validation fold is only scored.

Pool guards (`pool_guard`, `split_pool_rows`): every pool site must lie outside fold-0 blocks and more than 2 km
from any fold-0 or queue site (recomputed here, raises otherwise); per split, pool sites whose chip footprint
touches a 50 km block that holds a validation-fold site are dropped from that split's corpus (stricter than
the pool rule; no unlabelled imagery from the validation region enters pretraining).

Outputs (detected quantities, model outputs from imagery): results/dl/d6b_*.csv, d6b_meta.json; per-site
predictions in data/processed/dl/d6b_parts/; encoders in data/checkpoints/dl/d6b_pool_split{k}.pt.

CLI:
    uv run python -m bo.dl.d6b check
    uv run python -m bo.dl.d6b pretrain --splits 1 2 3 4
    uv run python -m bo.dl.d6b run --arms pool_pretrained d6_pretrained --fractions 0.25 1.0 --seeds 0 1 2
    uv run python -m bo.dl.d6b probe
    uv run python -m bo.dl.d6b summarise
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from dataclasses import asdict, replace

import numpy as np
import pandas as pd
import torch

from bo import paths
from bo.dl.d6 import (
    N_BOOT,
    PCOLS,
    fast_metrics,
    model_config,
    paired_seed_mean_diff_ci,
    part_name,
    seed_mean_ci,
    subsample,
)
from bo.dl.d6 import PARTS_DIR as D6_PARTS
from bo.dl.data import CACHE_DIR, CHANNELS, CLASSES, channel_stats, site_table
from bo.dl.pretrain import CKPT_DIR, PretrainConfig, encoder_state, load_checkpoint, pretrain
from bo.dl.train import (
    DEV_FOLDS,
    HEAD_ONLY_EPOCHS,
    OUT_DIR,
    SCHEDULES,
    TrainConfig,
    _fit,
    cv_splits,
    load_dev,
    pick_device,
    predict_proba,
)

PARTS = CACHE_DIR / "d6b_parts"
ARMS = ("scratch", "d6_pretrained", "pool_pretrained")
PRETRAINED_ARMS = ("d6_pretrained", "pool_pretrained")
CLIP = 6.0
POOL_PRETRAIN = PretrainConfig(epochs=20, clip=CLIP)
QT = "detected (model output from imagery); development folds 1 to 4, fold 0 unused; exploratory"


# ------------------------------------------------------------------------------------------- pool


def footprint_blocks_all(sites: pd.DataFrame) -> list[set[str]]:
    from bo.dl.pool_ee import footprint_blocks

    return [footprint_blocks(a, b) for a, b in zip(sites.lon, sites.lat, strict=True)]


def pool_guard(sites: pd.DataFrame, exclusion=None) -> pd.DataFrame:
    """Recompute the pool exclusion rule; raise if any pool site is in a fold-0 block or within 2 km of a
    fold-0 or queue site, or carries a queue id. Returns the per-site reason table (all False)."""
    from bo.dl.pool_ee import exclusion_reasons, load_exclusion

    f0_blocks, f0_xy, q_xy = exclusion or load_exclusion()
    r = exclusion_reasons(sites.lon, sites.lat, f0_blocks, f0_xy, q_xy)
    bad = r.any(axis=1).to_numpy()
    if bad.any():
        raise AssertionError(f"{int(bad.sum())} pool sites violate the fold-0 / 2 km exclusion: "
                             + ", ".join(sites.pool_id.to_numpy()[bad][:10]))
    if sites.pool_id.astype(str).str.match(r"^L\d").any():
        raise AssertionError("queue ids found in the pool list")
    return r


def split_pool_rows(pool_blocks: list[set[str]], table: pd.DataFrame, k: int,
                    blocks: pd.DataFrame | None = None) -> np.ndarray:
    """Boolean keep mask over pool sites for split k: drop sites whose footprint touches a block of validation
    fold k or of fold 0 (the latter is already excluded by the pool rule; checked again). `blocks` (block_id,
    fold) defaults to the project block table."""
    if blocks is None:
        blocks = pd.read_parquet(paths.PROCESSED / "splits" / "blocks_v1.parquet")
    banned = set(blocks.loc[blocks.fold.isin([0, k]), "block_id"].astype(str))
    return np.array([not (b & banned) for b in pool_blocks], dtype=bool)


def load_pool(sites: pd.DataFrame, months_ref: np.ndarray, out_x: np.ndarray | None = None,
              out_mask: np.ndarray | None = None, offset: int = 0) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Shards of the listed pool sites that exist. Checks the ee_r1 cache layout per shard: x float16
    (118, 8, 32, 32), mask uint8 (118, 2, 32, 32), months equal to the cache months, source earthengine, no value
    where the mask is 0. Writes into `out_x[offset:]` / `out_mask[offset:]` if given (no extra copy), else into
    new arrays. Returns the subset table in shard order, x and mask."""
    from bo.dl.pool_ee import POOL_DIR, SOURCE

    have = sites[[(POOL_DIR / f"{p}.npz").exists() for p in sites.pool_id]].reset_index(drop=True)
    t = len(months_ref)
    shape_x, shape_m = (t, len(CHANNELS), 32, 32), (t, 2, 32, 32)
    if out_x is None:
        out_x, out_mask = np.empty((len(have), *shape_x), np.float16), np.empty((len(have), *shape_m), np.uint8)
    if out_x.shape[0] - offset < len(have):
        raise ValueError("output array too small for the pool")
    for i, pid in enumerate(have.pool_id):
        with np.load(POOL_DIR / f"{pid}.npz") as z:
            if str(z["source"]) != SOURCE:
                raise ValueError(f"{pid}: source {z['source']} is not {SOURCE}")
            if not np.array_equal(z["months"].astype(str), months_ref):
                raise ValueError(f"{pid}: month axis differs from the labelled cache")
            xs, ms = z["x"], z["mask"]
        if xs.shape != shape_x or xs.dtype != np.float16 or ms.shape != shape_m or ms.dtype != np.uint8:
            raise ValueError(f"{pid}: x {xs.shape} {xs.dtype}, mask {ms.shape} do not match the cache layout")
        if ((xs != 0) & ~np.repeat(ms, [6, 2], axis=1).astype(bool)).any():
            raise ValueError(f"{pid}: values where the mask is 0")
        out_x[offset + i], out_mask[offset + i] = xs, ms
    return have, out_x[offset : offset + len(have)], out_mask[offset : offset + len(have)]


def load_combined():
    """Development sites (folds 1 to 4) followed by the pool, in one preallocated array.

    Returns x, mask, table (development rows), months, pool table (with footprint blocks), n_dev."""
    x_dev, m_dev, table, months = load_dev()
    sites = pd.read_parquet(paths.PROCESSED / "dl" / "pool_ee_sites.parquet")
    pool_guard(sites)
    from bo.dl.pool_ee import POOL_DIR

    n_pool = sum((POOL_DIR / f"{p}.npz").exists() for p in sites.pool_id)
    n_dev = len(table)
    x = np.empty((n_dev + n_pool, *x_dev.shape[1:]), np.float16)
    mask = np.empty((n_dev + n_pool, *m_dev.shape[1:]), np.uint8)
    x[:n_dev], mask[:n_dev] = x_dev, m_dev
    del x_dev, m_dev
    pool, _, _ = load_pool(sites, months, x, mask, offset=n_dev)
    pool["blocks"] = [";".join(sorted(b)) for b in footprint_blocks_all(pool)]
    return x, mask, table, months, pool, n_dev


def corpus_rows(table: pd.DataFrame, pool: pd.DataFrame, n_dev: int, k: int, train_idx: np.ndarray,
                blocks: pd.DataFrame | None = None) -> np.ndarray:
    """Rows of the combined array used to pretrain split k: its training-fold rows plus the kept pool rows.
    Raises if a fold-0 row, a validation-fold row or an index outside the development block would enter."""
    if (train_idx >= n_dev).any():
        raise ValueError("training indices must point into the development rows")
    f = table["fold"].to_numpy()
    if (f[train_idx] == 0).any() or (table["role"].to_numpy()[train_idx] == "test").any():
        raise ValueError("fold 0 rows must never reach pretraining")
    if (f[train_idx] == k).any():
        raise ValueError(f"pretraining for split {k} must not see validation fold {k}")
    keep = split_pool_rows([set(s.split(";")) for s in pool["blocks"]], table, k, blocks)
    return np.concatenate([np.sort(train_idx), n_dev + np.flatnonzero(keep)])


def clip_share(x, mask, rows, mean, std, clip=CLIP, chunk=32) -> np.ndarray:
    """Per channel, share of valid normalised values with |z| > clip over `rows`."""
    n_out = np.zeros(len(CHANNELS))
    n_all = np.zeros(len(CHANNELS))
    for s in range(0, len(rows), chunk):
        r = rows[s : s + chunk]
        xi = (x[r].astype(np.float32) - mean[:, None, None]) / std[:, None, None]
        m = mask[r].astype(bool)
        for c in range(len(CHANNELS)):
            v = m[:, :, 0 if c < 6 else 1]
            n_all[c] += v.sum()
            n_out[c] += (np.abs(xi[:, :, c]) > clip)[v].sum()
    return n_out / np.maximum(n_all, 1)


def pool_ckpt(k: int, tag: str = "") -> object:
    return CKPT_DIR / f"d6b_pool_split{k}{tag}.pt"


# ------------------------------------------------------------------------------------------- stages


def check() -> pd.DataFrame:
    """Guard and format check of the pool, per-split corpus composition and clipped shares."""
    x, mask, table, _months, pool, n_dev = load_combined()
    rows = []
    for k, tr, _ in cv_splits(table):
        idx = corpus_rows(table, pool, n_dev, k, tr)
        mean, std = channel_stats(x[idx], mask[idx])
        pool_rows = idx[idx >= n_dev]
        cs_dev = clip_share(x, mask, np.arange(n_dev), mean, std)
        cs_pool = clip_share(x, mask, pool_rows, mean, std)
        row = {"split": k, "n_pool_listed": 300, "n_pool_fetched": len(pool), "n_pool_used": len(pool_rows),
               "n_pool_dropped_val_block": len(pool) - len(pool_rows), "n_train_sites": len(tr),
               "n_corpus": len(idx)}
        for c, ch in enumerate(CHANNELS):
            row[f"clip_share_dev_{ch}"] = cs_dev[c]
            row[f"clip_share_pool_{ch}"] = cs_pool[c]
        rows.append(row)
        print(row, flush=True)
    df = pd.DataFrame(rows)
    df["guard"] = "passed: no pool site in a fold-0 block or within 2 km of a fold-0 or queue site"
    df["quantity_type"] = "observed imagery statistics (pool composition)"
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_DIR / "d6b_pool_check.csv", index=False)
    pool.groupby("stratum").size().rename("n_fetched").reset_index().to_csv(OUT_DIR / "d6b_pool_strata.csv",
                                                                             index=False)
    return df


def run_pretrain(splits, cfg: PretrainConfig = POOL_PRETRAIN, tag: str = "") -> None:
    x, mask, table, months, pool, n_dev = load_combined()
    device = pick_device()
    mcfg = model_config(months)
    for k, tr, _ in cv_splits(table, splits):
        path = pool_ckpt(k, tag)
        if path.exists():
            print(f"split {k}: checkpoint exists, skipped", flush=True)
            continue
        idx = corpus_rows(table, pool, n_dev, k, tr)
        t0 = time.time()

        def log(r, k=k):
            print(f"  pool pretrain split {k} " + " ".join(f"{a}={b:.4g}" if isinstance(b, float) else f"{a}={b}"
                                                          for a, b in r.items()), flush=True)

        model, mean, std, hist = pretrain(x, mask, idx, mcfg, cfg, device, log=log)
        info = {"split": k, "train_folds": sorted({int(f) for f in table["fold"].to_numpy()[tr]}),
                "n_train_sites": len(tr), "n_pool_sites": int((idx >= n_dev).sum()), "n_sites": len(idx),
                "runtime_s": time.time() - t0, "pretrain_config": asdict(cfg), "model_config": mcfg.to_dict(),
                "device": str(device)}
        CKPT_DIR.mkdir(parents=True, exist_ok=True)
        PARTS.mkdir(parents=True, exist_ok=True)
        torch.save({"encoder": encoder_state(model), "mean": mean, "std": std, "info": info}, path)
        pd.DataFrame(hist).assign(split=k).to_csv(PARTS / f"pretrain_pool_split{k}{tag}.csv", index=False)
        print(f"split {k}: pool pretraining {info['runtime_s']:.0f}s on {len(idx)} sites", flush=True)


def load_arm(arm: str, k: int, tag: str = "") -> tuple[dict, tuple, float | None]:
    """(encoder state, (mean, std), clip) of a pretrained arm for split k, with the validation-fold check."""
    ck = load_checkpoint(k) if arm == "d6_pretrained" else torch.load(pool_ckpt(k, tag), map_location="cpu",
                                                                        weights_only=False)
    if ck["info"]["split"] != k or k in ck["info"]["train_folds"] or 0 in ck["info"]["train_folds"]:
        raise ValueError(f"{arm} checkpoint of split {k} saw its validation fold or fold 0")
    return ck["encoder"], (ck["mean"], ck["std"]), (CLIP if arm == "pool_pretrained" else None)


def run_fold_select(x, mask, table, k, train_idx, val_idx, mcfg, tcfg, device, init_state, stats, clip,
                    schedules=SCHEDULES):
    """Inner-fold schedule selection, then refit on all training rows and score the outer validation fold."""
    from torch.utils.data import DataLoader

    from bo.dl.train import MonthStackDataset

    y = table["target"].to_numpy()
    f = table["fold"].to_numpy()
    tr_folds = sorted(set(f[train_idx]))
    inner = tr_folds[(k - 1) % len(tr_folds)]  # same rotation as bo.dl.train.run_transformer_fold
    in_tr, in_va = train_idx[f[train_idx] != inner], train_idx[f[train_idx] == inner]
    if np.isin(val_idx, train_idx).any():
        raise ValueError("validation rows inside the training rows")
    t0 = time.time()
    cand = {}
    for s in schedules:
        _, _, _, best_ep, hist = _fit(x, mask, y, in_tr, in_va, mcfg, tcfg, device, init_state=init_state,
                                      stats=stats, schedule=s, clip=clip)
        h = {r["epoch"]: r for r in hist}
        rec = h.get(best_ep, hist[-1])
        cand[s] = {"best_epoch": int(best_ep), "inner_val_loss": rec["val_loss"],
                   "inner_val_macro_f1": rec["val_macro_f1"], "epochs_run": len(hist)}
        print(f"  split {k} inner {s}: " + json.dumps(cand[s]), flush=True)
        release_device_memory()
    chosen = min(schedules, key=lambda s: cand[s]["inner_val_loss"])
    model, mean, std, _, _ = _fit(x, mask, y, train_idx, None, mcfg, tcfg, device,
                                  n_epochs=cand[chosen]["best_epoch"], init_state=init_state, stats=stats,
                                  schedule=chosen, clip=clip)
    ds_va = MonthStackDataset(x, mask, val_idx, y[val_idx], mean, std, clip=clip)
    proba = predict_proba(model, DataLoader(ds_va, batch_size=32), device)
    del model
    release_device_memory()
    info = {"fold": k, "inner_fold": int(inner), "schedule": chosen, "best_epoch": cand[chosen]["best_epoch"],
            "candidates": cand, "runtime_s": time.time() - t0, "n_train": len(train_idx), "n_val": len(val_idx)}
    return proba, info


def release_device_memory() -> None:
    """Free cached accelerator memory between fits (the MPS allocator otherwise keeps growing across fits)."""
    import gc

    gc.collect()
    if torch.backends.mps.is_available():
        torch.mps.empty_cache()


def run(arms, seeds, fractions, splits, tag: str = "", schedules=SCHEDULES, max_parts: int | None = None) -> int:
    """Write missing parts; stops after `max_parts` new parts (so a driver loop can bound process memory by
    restarting). Returns the number of parts written."""
    written = 0
    x, mask, table, months = load_dev()
    y = table["target"].to_numpy()
    device = pick_device()
    mcfg = model_config(months)
    PARTS.mkdir(parents=True, exist_ok=True)
    for fraction in fractions:
        for r in seeds:
            tcfg = TrainConfig(seed=paths.SEED + r)
            for k, tr, va in cv_splits(table, splits):
                tr_sub = subsample(tr, y, fraction, r, k)
                for arm in arms:
                    name = part_name(arm, fraction, r, k) + tag
                    if (PARTS / f"{name}.csv").exists():
                        continue
                    if max_parts is not None and written >= max_parts:
                        return written
                    init_state, stats, clip = load_arm(arm, k)
                    print(f"== {name}: {len(tr_sub)} training sites", flush=True)
                    proba, info = run_fold_select(x, mask, table, k, tr_sub, va, mcfg, tcfg, device, init_state,
                                                  stats, clip, schedules)
                    info.update({"arm": arm + tag, "fraction": fraction, "seed_r": r, "device": str(device),
                                 "schedule_candidates": list(schedules),
                                 "clip": clip, "train_config": asdict(tcfg)})
                    df = table.iloc[va][["queue_id", "fold"]].reset_index(drop=True)
                    df["arm"], df["fraction"], df["seed_r"] = arm + tag, fraction, r  # tag = a variant arm
                    for i, c in enumerate(CLASSES):
                        df[f"p_{c}"] = proba[:, i]
                    df.to_csv(PARTS / f"{name}.csv", index=False)
                    (PARTS / f"{name}.json").write_text(json.dumps(info, indent=1, default=float))
                    print(f"== {name}: macro F1 {fast_metrics(y[va], proba)['macro_f1']:.3f} schedule "
                          f"{info['schedule']} epoch {info['best_epoch']} {info['runtime_s']:.0f}s", flush=True)
                    written += 1
    return written


def schedule_from_inner(arm: str, fraction: float, tag: str = "") -> str:
    """Schedule with the lowest mean inner-fold validation loss over the existing runs of `arm` at `fraction`
    (all their candidate fits). Uses inner validation folds only; the outer validation folds play no part."""
    rows = []
    for p in sorted(PARTS.glob(f"{part_name(arm, fraction, 0, 1)[:-len('_r0_split1')]}_r*_split*{tag}.json")):
        v = json.loads(p.read_text())
        rows += [{"schedule": s, "loss": c["inner_val_loss"]} for s, c in v["candidates"].items()]
    if not rows:
        raise FileNotFoundError(f"no {arm} parts at fraction {fraction} to choose a schedule from")
    return str(pd.DataFrame(rows).groupby("schedule")["loss"].mean().idxmin())


@torch.no_grad()
def frozen_features(model, x, mask, idx, mean, std, device, clip=None) -> np.ndarray:
    from torch.utils.data import DataLoader

    from bo.dl.train import MonthStackDataset

    model.eval().to(device)
    cap, feats = {}, []
    hook = model.head.register_forward_hook(lambda m, i, o: cap.__setitem__("z", i[0]))
    ds = MonthStackDataset(x, mask, idx, np.zeros(len(idx), int), mean, std, clip=clip)
    for xb, vb, _ in DataLoader(ds, batch_size=32):
        model(xb.to(device), vb.to(device))
        feats.append(cap["z"].float().cpu().numpy())
    hook.remove()
    return np.concatenate(feats)


def probe(tag: str = "") -> pd.DataFrame:
    """Logistic regression (C = 1, no tuning) on frozen encoder features, per split, fitted on the training
    sites and scored on the validation fold: pool encoder, D6 encoder, random initialisation."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    from bo.dl.model import SiteTransformer
    from bo.dl.pretrain import load_pretrained
    from bo.dl.train import seed_everything

    x, mask, table, months = load_dev()
    y = table["target"].to_numpy()
    device = pick_device()
    mcfg = model_config(months)
    rows = []
    for k, tr, va in cv_splits(table):
        for enc in ("pool_pretrained", "d6_pretrained", "random_init"):
            seed_everything(paths.SEED)
            model = SiteTransformer(mcfg)
            if enc == "random_init":
                (mean, std), clip = channel_stats(x[tr], mask[tr]), None
            else:
                state, (mean, std), clip = load_arm(enc, k, tag)
                load_pretrained(model, state)
            ftr = frozen_features(model, x, mask, tr, mean, std, device, clip)
            fva = frozen_features(model, x, mask, va, mean, std, device, clip)
            clf = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=5000, class_weight="balanced"))
            clf.fit(ftr, y[tr])
            rows.append({"split": k, "encoder": enc, **fast_metrics(y[va], clf.predict_proba(fva))})
            print(rows[-1], flush=True)
    df = pd.DataFrame(rows)
    pooled = df.groupby("encoder")[["accuracy", "macro_f1"]].mean().reset_index().assign(split="mean_over_splits")
    df = pd.concat([df, pooled], ignore_index=True)
    df["quantity_type"] = "detected (model output from imagery); development folds 1 to 4; diagnostic"
    df.to_csv(OUT_DIR / f"d6b_probe{tag}.csv", index=False)
    return df


# ------------------------------------------------------------------------------------------- summary


def class_f1(m: dict) -> dict:
    out = {}
    for c in CLASSES:
        p, r = m[f"precision_{c}"], m[f"recall_{c}"]
        out[f"f1_{c}"] = 2 * p * r / (p + r) if p + r > 0 else 0.0
    return out


def load_parts() -> pd.DataFrame:
    scratch = sorted(D6_PARTS.glob("scratch_*_split*.csv"))
    new = [p for p in sorted(PARTS.glob("*_split*.csv")) if not p.name.startswith("pretrain_")]
    pred = pd.concat([pd.read_csv(p) for p in scratch + new], ignore_index=True)
    return pred


def summarise() -> None:
    pred = load_parts()
    sites = site_table().set_index("queue_id")
    if (sites.loc[pred["queue_id"], "fold"] == 0).any():
        raise AssertionError("fold 0 predictions must not exist")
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
    metrics.to_csv(OUT_DIR / "d6b_cv_metrics.csv", index=False)
    conf = pd.DataFrame(conf).assign(quantity_type=QT)
    conf.to_csv(OUT_DIR / "d6b_cv_confusion.csv", index=False)

    order = sorted(set(pred["queue_id"]))
    y = sites.loc[order, "target"].to_numpy()
    site_g, block_g = np.asarray(order), sites.loc[order, "block_id"].to_numpy()
    arrays: dict[tuple, dict[int, np.ndarray]] = {}
    for (arm, frac, r), g in pred.groupby(["arm", "fraction", "seed_r"]):
        g = g.set_index("queue_id")
        if set(g.index) == set(order):  # complete runs (all four splits) only
            arrays.setdefault((arm, frac), {})[int(r)] = g.loc[order, PCOLS].to_numpy()
    pooled = metrics[metrics.fold == "pooled"]
    summary = []
    for (arm, frac), by_seed in sorted(arrays.items()):
        ps = [by_seed[r] for r in sorted(by_seed)]
        pm = pooled[(pooled.arm == arm) & (pooled.fraction == frac) & pooled.seed_r.isin(list(by_seed))]
        cf = conf[(conf.arm == arm) & (conf.fraction == frac) & conf.seed_r.isin(list(by_seed))]
        nb = cf[(cf.true == "none") & (cf.pred == "battery")].n
        row = {"arm": arm, "fraction": frac, "n_seeds": len(ps), "n_sites": len(order),
               "macro_f1": pm["macro_f1"].mean(), "macro_f1_sd_over_seeds": pm["macro_f1"].std(ddof=1),
               **{f"f1_{c}": pm[f"f1_{c}"].mean() for c in CLASSES},
               "none_to_battery_mean": nb.mean(), "none_to_battery_per_seed": ";".join(map(str, nb)),
               "n_true_none": int(cf[(cf.true == "none")].groupby("seed_r").n.sum().iloc[0])}
        row["site_boot_lo"], row["site_boot_hi"] = seed_mean_ci(y, ps, site_g)
        row["block_boot_lo"], row["block_boot_hi"] = seed_mean_ci(y, ps, block_g)
        summary.append(row)
    diffs = []
    arm_names = sorted({a for a, _ in arrays})
    pairs = [(a, "scratch") for a in arm_names if a != "scratch"] + [("pool_pretrained", "d6_pretrained")]
    for a_arm, b_arm in pairs:
        for frac in sorted({f for _, f in arrays}):
            a, b = arrays.get((a_arm, frac)), arrays.get((b_arm, frac))
            if not a or not b:
                continue
            common = sorted(set(a) & set(b))
            pa, pb = [a[r] for r in common], [b[r] for r in common]
            per_seed = [fast_metrics(y, pa[i])["macro_f1"] - fast_metrics(y, pb[i])["macro_f1"]
                        for i in range(len(common))]
            lo_s, hi_s = paired_seed_mean_diff_ci(y, pa, pb, site_g)
            lo_b, hi_b = paired_seed_mean_diff_ci(y, pa, pb, block_g)
            diffs.append({"arm": f"{a_arm}_minus_{b_arm}", "fraction": frac, "n_seeds": len(common),
                          "n_sites": len(order), "macro_f1": float(np.mean(per_seed)),
                          "macro_f1_sd_over_seeds": float(np.std(per_seed, ddof=1)) if len(common) > 1 else np.nan,
                          "per_seed": ";".join(f"{v:.4f}" for v in per_seed), "site_boot_lo": lo_s,
                          "site_boot_hi": hi_s, "block_boot_lo": lo_b, "block_boot_hi": hi_b})
    summ = pd.DataFrame(summary + diffs)
    summ["n_boot"], summ["n_blocks"] = N_BOOT, len(np.unique(block_g))
    summ["interval"] = "95 % percentile, resampling sites or 50 km blocks; each replicate averages the seeds"
    summ["quantity_type"] = QT
    summ.to_csv(OUT_DIR / "d6b_cv_summary.csv", index=False)

    infos = {p.stem: json.loads(p.read_text()) for p in sorted(PARTS.glob("*_split*.json"))}
    sched = []
    for name, v in infos.items():
        for s, c in v["candidates"].items():
            sched.append({"part": name, "arm": v["arm"], "fraction": v["fraction"], "seed_r": v["seed_r"],
                          "split": v["fold"], "schedule": s, "chosen": s == v["schedule"], **c,
                          "runtime_s_run": round(v["runtime_s"], 1)})
    sched = pd.DataFrame(sched)
    if len(sched):
        sched.assign(quantity_type="inner-fold validation (training folds only); exploratory").to_csv(
            OUT_DIR / "d6b_schedule_choice.csv", index=False)
    pre = []
    for p in sorted(PARTS.glob("pretrain_pool_split*.csv")):
        h = pd.read_csv(p)
        pre.append({"run": p.stem, "epochs": len(h), "runtime_s": float(h["seconds"].sum()),
                    "train_loss_first": float(h.train_loss.iloc[0]), "train_loss_last": float(h.train_loss.iloc[-1]),
                    "monitor_loss_first": float(h.monitor_loss_fixed_mask.iloc[0]),
                    "monitor_loss_last": float(h.monitor_loss_fixed_mask.iloc[-1])})
    if pre:
        pd.DataFrame(pre).to_csv(OUT_DIR / "d6b_pretrain.csv", index=False)
    meta = {
        "task": "D6b pool pretraining and fine-tuning schedules, 4-fold spatial CV over folds 1 to 4, fold 0 unused",
        "status": "exploratory development evidence for DL1 and DL3; protocol not frozen",
        "quantity_type": QT, "seed_base": paths.SEED, "clip_sd": CLIP, "schedules": SCHEDULES,
        "head_only_epochs": HEAD_ONLY_EPOCHS, "pool_pretrain_config": asdict(POOL_PRETRAIN),
        "train_config": asdict(TrainConfig()),
        "design_notes": [
            "scratch arm = D6 scratch parts (D5 code path), reused unchanged",
            "pretrained arms: schedule chosen per run by inner-fold class-weighted validation loss among three",
            "scratch arm had no schedule choice (default only); the pretrained arms had three candidates",
            "pool arm clips normalised inputs to +-6 sd in pretraining and fine-tuning; scratch and D6 arms do not",
            "pool corpus per split drops pool sites in blocks of the validation fold (and fold 0)",
            "pool pretraining 20 epochs (D6: 30) on a corpus about twice as large; one pretraining seed",
            ("head_then_unfreeze freezes the encoder for a fixed 5 epochs, not one third of a run whose length "
             "early stopping decides"),
            ("runtime cut: at 100 % labels each run uses one fixed schedule, the one with the lowest mean inner-fold "
             "validation loss over all candidate fits of the 25 % runs of the same arm (inner folds only); at 25 % "
             "the schedule is selected per run among three"),
            ("runtime cut: the d6_pretrained arm runs at 25 % only, if at all (see n_seeds); its 100 % result with "
             "the default schedule is in results/dl/d6_cv_summary.csv"),
            "Sentinel-1 loss ablation (--no-s1-loss) not run",
            ("pool_pretrained_sdefault: check arm, pool encoder at 100 % with the fixed default (D5) schedule "
             "(run --tag _sdefault --schedules default), added after the fixed low_encoder_lr runs scored below "
             "scratch; it separates the schedule from the encoder and is not a selected configuration"),
        ],
        "schedule_candidates_by_part": {k: v.get("schedule_candidates") for k, v in sorted(
            {p.stem: json.loads(p.read_text()) for p in PARTS.glob("*_split*.json")}.items())},
        "torch": torch.__version__, "platform": platform.platform(), "processor": platform.machine(),
    }
    (OUT_DIR / "d6b_meta.json").write_text(json.dumps(meta, indent=1, default=str))
    print(summ.drop(columns=["interval", "quantity_type"]).to_string())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    p = sub.add_parser("pretrain")
    p.add_argument("--splits", type=int, nargs="+", default=list(DEV_FOLDS))
    p.add_argument("--epochs", type=int, default=POOL_PRETRAIN.epochs)
    p.add_argument("--no-s1-loss", action="store_true", help="ablation: Sentinel-2 pixels only in the loss")
    r = sub.add_parser("run")
    r.add_argument("--arms", nargs="+", default=list(PRETRAINED_ARMS), choices=PRETRAINED_ARMS)
    r.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    r.add_argument("--fractions", type=float, nargs="+", default=[0.25, 1.0])
    r.add_argument("--splits", type=int, nargs="+", default=list(DEV_FOLDS))
    r.add_argument("--schedules", nargs="+", default=list(SCHEDULES), choices=SCHEDULES,
                   help="candidate schedules (selection on the inner fold); one value fixes the schedule")
    r.add_argument("--max-parts", type=int, default=None, help="exit after this many new parts")
    r.add_argument("--schedule-from", type=float, default=None,
                   help="fix the schedule to the one with the lowest mean inner-fold validation loss over the "
                        "existing parts of this label fraction (same arm); inner folds only")
    sub.add_parser("probe")
    sub.add_parser("summarise")
    for q in (p, r):
        q.add_argument("--tag", default="")
    a = ap.parse_args()
    if getattr(a, "splits", None) and 0 in a.splits:
        raise SystemExit("fold 0 is held out")
    t0 = time.time()
    if a.cmd == "check":
        check()
    elif a.cmd == "pretrain":
        cfg = replace(POOL_PRETRAIN, epochs=a.epochs, s1_in_loss=not a.no_s1_loss)
        run_pretrain(a.splits, cfg, a.tag)
    elif a.cmd == "run":
        for arm in a.arms:
            sch = a.schedules
            if a.schedule_from is not None:
                sch = [schedule_from_inner(arm, a.schedule_from, a.tag)]
                print(f"{arm}: schedule fixed to {sch[0]} from inner-fold losses at fraction {a.schedule_from}",
                      flush=True)
            run([arm], a.seeds, a.fractions, a.splits, a.tag, tuple(sch), a.max_parts)
    elif a.cmd == "probe":
        probe()
    else:
        summarise()
    print(f"done in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
