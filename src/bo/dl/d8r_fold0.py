"""D8r fold-0 run: the single fold-0 evaluation of the configuration frozen at the end of Section 16.

Specification: `docs/analysis_plan.md` Section 16, bullet "Frozen configuration for a single later fold-0 run",
with `docs/dl_eval_protocol.md` 2.3 (populations), 5.3 (one run and the run log) and 5.4.7 (stop rules). Author
go: Section 13 row "Author go for the single D8r fold-0 run" (2026-12-12).

* Training sites: all development sites (folds 1 to 4). Runs r = 10 to 14, seeds `SEED + r`. Fractions 100 % and
  25 % (`bo.dl.d6.subsample` over all development rows with draw r and split key 5).
* SC: D5 configuration. Per run, four early-stopping fits (train on three development folds, stop on the fourth,
  each fold once), then a refit on all four folds for the median of the four best epochs, rounded half up.
  Normalisation from the training sites of each fit.
* GBp: the Section 16 grid, settings and features, tuned by leave-one-development-fold-out over folds 1 to 4
  (`bo.dl.d8r.tune_gbp`, criterion and tie rule unchanged), refit on folds 1 to 4.
* Evaluation on the fold-0 primary population of protocol 2.3 and, secondary, all fold-0 sites (truth the stratum
  class, as Section 16); paired block bootstrap over fold-0 blocks, B = 10,000, seed `SEED`; primary cells SC minus
  GBp at 100 % and 25 %, 97.5 % intervals, MCSE from 10 repeats (seeds `SEED + 1000 + i`), the Section 16
  decision rule; stop rules of protocol 5.4.7.

Fold 0 is read only by `load_fold0`, called once by `run` after every model is trained and frozen. `check` counts
fold-0 ids and population membership only. `run --dry-run` exercises the same path with development fold 4
standing in for fold 0 (training on folds 1 to 3) and writes only to the directory given by `--out-dir`.

Outputs of the real run (detected; fold-0 test, one-shot; aggregates only): results/dl/d8r_fold0_summary.csv,
d8r_fold0_contrasts.csv, d8r_fold0_size_recall.csv, d8r_fold0_meta.json; per-site predictions in
data/processed/dl/d8r_fold0/ (private); checkpoints and the model freeze in data/checkpoints/d8r_fold0/; one
attempt logged in results/dl/fold0_runs.csv.

CLI:
    uv run python -m bo.dl.d8r_fold0 check
    uv run python -m bo.dl.d8r_fold0 run --dry-run --out-dir <scratch dir>
    uv run python -m bo.dl.d8r_fold0 run --author-go
    uv run python -m bo.dl.d8r_fold0 recover --reason "<text>"   (only before any fold-0 scoring)
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from bo import paths
from bo.dl import d8r
from bo.dl.d6 import fast_metrics, subsample
from bo.dl.data import CACHE_DIR, CLASSES

TRAIN_FOLDS = (1, 2, 3, 4)
TEST_FOLD = 0
DRY_TRAIN_FOLDS = (1, 2, 3)
DRY_STANDIN_FOLD = 4
SPLIT_KEY = 5  # subsample split key of the frozen configuration
ARMS = ("sc", "gbp")
SIZE_CLASSES = ("1-5 MW", "5-20 MW", "20-100 MW", ">=100 MW")
MIN_N_STOP = 10  # protocol 5.4.7: stop rules apply with n >= 10
MIN_N_CELL, MIN_BLOCKS_CELL = 10, 5  # protocol 6.1 "not estimable"

LOG = paths.RESULTS / "dl" / "fold0_runs.csv"
LOG_COLUMNS = ("timestamp_utc", "attempt_id", "event", "protocol_sha256", "freeze_sha256", "label_store_sha256",
               "code_commit", "note")
EVENTS = ("started", "freeze_written", "fold0_scoring", "completed", "stopped", "refused", "failed", "rehearsal",
          "recovery")
ATTEMPT_PREFIX = "d8r-"  # identifies D8r rows in the shared log
NON_BLOCKING = ("refused", "rehearsal")
PROTOCOL = paths.DOCS / "dl_eval_protocol.md"
LABEL_STORE = (paths.PROCESSED / "labels" / "queue_round1_strata.parquet",
               paths.PROCESSED / "splits" / "blocks_v1.parquet")
REAL_OUT = paths.RESULTS / "dl"
REAL_PRIVATE = CACHE_DIR / "d8r_fold0"
REAL_CKPT = paths.CHECKPOINTS / "d8r_fold0"

# Protocol 5.3: the scorer refuses to start if the protocol hash differs from the frozen one. No frozen protocol
# record exists (`results/dl/model_freeze.json` of protocol 5.2 was never written), so the SHA-256 of
# docs/dl_eval_protocol.md is pinned here, as read on 2026-12-12 before the fold-0 run (identical to the committed
# file; Section 13 row "Before the D8r fold-0 run", item c).
PROTOCOL_SHA_PINNED = "6cebbcceafeede9b21353536a6929cdb1f641dc9ce3dc0c26088a9c7a9e30fdd"
PROTOCOL_SHA_SOURCE = ("pinned in bo.dl.d8r_fold0.PROTOCOL_SHA_PINNED on 2026-12-12 from the current "
                       "docs/dl_eval_protocol.md, because no frozen protocol record exists")
PREDICTIONS = "d8r_fold0_predictions.csv"
OUT_PREFIX = "d8r_fold0"

QT_REAL = "detected; fold-0 test, one-shot"
QT_DRY = ("detected; DRY RUN (rehearsal): development fold 4 standing in for fold 0, models trained on folds 1 to 3; "
          "software check, not a result")


class Refused(RuntimeError):
    """The run refuses to start (logged as `refused`)."""


class StopRule(RuntimeError):
    """A protocol 5.4.7 stop rule fired (logged as `stopped`)."""


# --------------------------------------------------------------------------------------------- helpers


def round_half_up(v: float) -> int:
    return int(Decimal(repr(float(v))).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def median_epoch(epochs) -> int:
    """Median of the early-stopping best epochs, rounded half up (Section 16)."""
    e = [int(v) for v in epochs]
    if not e:
        raise ValueError("no early-stopping epochs")
    return round_half_up(float(np.median(e)))


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def label_store_sha() -> str:
    h = hashlib.sha256()
    for p in LABEL_STORE:
        h.update(p.name.encode())
        h.update(sha256_file(p).encode())
    return h.hexdigest()


def code_commit() -> str:
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=paths.REPO_ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=paths.REPO_ROOT, capture_output=True,
                               text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return head + ("+dirty" if dirty else "")


CODE_FILES = ("dl/d8r_fold0.py", "dl/d8r.py", "dl/train.py", "dl/model.py", "dl/data.py", "dl/d6.py", "dl/guards.py",
              "models/detector.py", "models/assemble.py", "models/guards.py", "features/allowlist.py",
              "timeline/guard.py")


def code_hashes() -> dict:
    src = paths.REPO_ROOT / "src" / "bo"
    return {f: sha256_file(src / f) for f in CODE_FILES}


def check_protocol(where: str = "start") -> str:
    """Protocol 5.3: refuse on a protocol hash that differs from the pinned one."""
    h = sha256_file(PROTOCOL)
    if h != PROTOCOL_SHA_PINNED:
        raise Refused(f"docs/dl_eval_protocol.md hash {h[:12]} differs from the pinned {PROTOCOL_SHA_PINNED[:12]} "
                      f"({where}); log a deviation and re-pin before any fold-0 run")
    return h


# ----------------------------------------------------------------------------------------------- run log


def read_log(log: Path = LOG) -> pd.DataFrame:
    if not log.exists():
        return pd.DataFrame(columns=list(LOG_COLUMNS))
    df = pd.read_csv(log, dtype=str).fillna("")
    if tuple(df.columns) != LOG_COLUMNS:
        raise ValueError(f"{log}: columns {list(df.columns)} differ from protocol 5.3 {list(LOG_COLUMNS)}")
    return df


def d8r_rows(log: Path = LOG) -> pd.DataFrame:
    df = read_log(log)
    return df[df["attempt_id"].str.startswith(ATTEMPT_PREFIX)]


def blocking_rows(log: Path = LOG) -> pd.DataFrame:
    """D8r rows that make a new real attempt a repeat. `refused` and `rehearsal` rows do not block. A `recovery`
    row (allowed only before any fold-0 scoring) releases the rows before it."""
    rows = d8r_rows(log)
    rows = rows[~rows["event"].isin(NON_BLOCKING)]
    if (rows["event"] == "fold0_scoring").any():
        return rows  # fold 0 was scored: every later attempt is a second evaluation, refused here
    rec = np.flatnonzero((rows["event"] == "recovery").to_numpy())
    if len(rec):
        rows = rows.iloc[rec[-1] + 1:]
    return rows


def append_log(event: str, attempt_id: str, note: str, log: Path = LOG, freeze_sha: str = "") -> None:
    if event not in EVENTS:
        raise ValueError(f"unknown log event {event!r}")
    df = read_log(log)
    row = {"timestamp_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "attempt_id": attempt_id,
           "event": event, "protocol_sha256": sha256_file(PROTOCOL), "freeze_sha256": freeze_sha,
           "label_store_sha256": label_store_sha(), "code_commit": code_commit(), "note": note}
    del df  # read only to validate the header
    log.parent.mkdir(parents=True, exist_ok=True)
    new = not log.exists()
    with open(log, "a", newline="") as fh:  # append-only (protocol 5.3): earlier rows are never rewritten
        w = csv.DictWriter(fh, fieldnames=list(LOG_COLUMNS))
        if new:
            w.writeheader()
        w.writerow(row)
        fh.flush()
        os.fsync(fh.fileno())


# ---------------------------------------------------------------------------------------------- data


@dataclass
class Bundle:
    """Arrays and site frame for one set of sites (training or evaluation)."""

    x: np.ndarray
    mask: np.ndarray
    table: pd.DataFrame  # queue_id, fold, block_id, role, target, reg_size_class
    phys: pd.DataFrame  # GBp inputs, rows aligned with table
    prim: np.ndarray  # protocol 2.3 primary population flag (evaluation filter only)
    months: np.ndarray
    extra: dict = field(default_factory=dict)


def load_dev_data() -> Bundle:
    """Development folds 1 to 4 (`bo.dl.train.load_dev`; fold 0 refused by its guards)."""
    from bo.dl.train import load_dev

    x, mask, table, months = load_dev()
    d8r.assert_dev_only(table)
    return Bundle(x, mask, table, d8r.load_phys(table), d8r.primary_flags(table), months)


def load_fold0(months_expected: np.ndarray, fold: int = TEST_FOLD) -> Bundle:
    """The only function that reads fold-0 imagery, features or targets. Called once by the real run, after the
    model freeze is written. `fold` exists for the stand-in test (a development fold through the same code)."""
    from bo.dl.data import CacheConfig, site_table
    from bo.models.assemble import check_feature_table

    sites = site_table()
    t0 = sites[sites["fold"] == fold].set_index("queue_id")
    if not (t0["role"] == ("test" if fold == TEST_FOLD else "development")).all():
        raise AssertionError(f"fold-{fold} rows with an unexpected role")
    with np.load(CACHE_DIR / f"{CacheConfig().name}.npz") as z:
        qid = z["queue_id"].astype(str)
        months = z["months"].astype(str)
        keep = np.flatnonzero(np.isin(qid, t0.index))
        x = z["x"][keep]
        mask = z["mask"][keep]
    if not np.array_equal(months, months_expected):
        raise AssertionError("fold-0 month axis differs from the training months")
    table = t0.loc[qid[keep]].reset_index()
    missing = sorted(set(t0.index) - set(table["queue_id"]))
    ids = list(table["queue_id"])
    feat = check_feature_table(pd.read_parquet(d8r.FEATURES_FILE, filters=[("site_id", "in", ids)]))
    if set(feat["site_id"]) != set(ids):
        raise ValueError("physics features missing for some fold-0 sites")
    phys = d8r.phys_features(feat, ids)
    return Bundle(x, mask, table, phys, d8r.primary_flags(table), months,
                  {"fold0_sites_without_cache": missing})


def load_eval_labels(ids, fold: int) -> tuple[pd.DataFrame, np.ndarray]:
    """Evaluation truth for `reeval`: site table rows (class target, block, size class, co-location) and primary
    flags of the given ids. No imagery and no feature value is read."""
    from bo.dl.data import site_table

    sites = site_table().set_index("queue_id")
    table = sites.loc[list(ids)].reset_index()
    if set(table["fold"].astype(int)) != {fold}:
        raise AssertionError(f"saved predictions hold sites outside fold {fold}")
    return table, d8r.primary_flags(table)


def subset(b: Bundle, idx: np.ndarray) -> Bundle:
    return Bundle(b.x[idx], b.mask[idx], b.table.iloc[idx].reset_index(drop=True),
                  b.phys.iloc[idx].reset_index(drop=True), b.prim[idx], b.months)


def assert_disjoint(train: pd.DataFrame, ev: pd.DataFrame, eval_fold: int) -> None:
    """Leakage checks (protocol 5.4.1, 5.4.4): no evaluation site, 50 km block or 2 km cluster in training; the
    evaluation set is exactly one fold, never a training fold."""
    if set(train["queue_id"]) & set(ev["queue_id"]):
        raise AssertionError("an evaluation site is in the training set")
    if set(train["block_id"]) & set(ev["block_id"]):
        raise AssertionError("an evaluation 50 km block is in the training set")
    if set(ev["fold"].astype(int)) != {eval_fold} or eval_fold in set(train["fold"].astype(int)):
        raise AssertionError("evaluation fold mixed with training folds")
    blocks = pd.read_parquet(paths.PROCESSED / "splits" / "blocks_v1.parquet").set_index("queue_id")
    if "cluster_id" in blocks:
        ct = set(blocks.reindex(train["queue_id"])["cluster_id"].dropna())
        ce = set(blocks.reindex(ev["queue_id"])["cluster_id"].dropna())
        if ct & ce:
            raise AssertionError("a 2 km cluster straddles training and evaluation")


# ------------------------------------------------------------------------------------------------ plan


def fold0_counts() -> dict:
    """Counts of fold-0 ids per population and block, for `check`. Reads ids, folds and blocks from the block table
    and, for fold-0 ids, only the two population filter columns (co-location, registry status). No imagery, no
    feature value and no class target of a fold-0 site is read; the cache and the feature table are opened for
    their id columns only."""
    from bo.dl.data import CacheConfig

    b = pd.read_parquet(LABEL_STORE[1], columns=["queue_id", "fold", "block_id", "role"])
    f0 = b[b["fold"].astype(int) == TEST_FOLD]
    ids = list(f0["queue_id"])
    st = pd.read_parquet(LABEL_STORE[0], columns=["queue_id", "reg_colocated", "reg_status"],
                         filters=[("queue_id", "in", ids)]).set_index("queue_id").reindex(ids)
    prim = ~(st["reg_colocated"].eq(True) | st["reg_status"].eq("In Planung")).to_numpy()
    with np.load(CACHE_DIR / f"{CacheConfig().name}.npz") as z:
        in_cache = int(np.isin(z["queue_id"].astype(str), ids).sum())
    feat_ids = set(pd.read_parquet(d8r.FEATURES_FILE, columns=["site_id"])["site_id"])
    return {"fold0_sites": len(ids), "fold0_blocks": int(f0["block_id"].nunique()),
            "fold0_primary_sites": int(prim.sum()), "fold0_primary_blocks": int(f0.loc[prim, "block_id"].nunique()),
            "fold0_secondary_sites": len(ids), "fold0_sites_in_cache": in_cache,
            "fold0_sites_with_features": int(sum(i in feat_ids for i in ids)),
            "fold0_role_test": bool((f0["role"] == "test").all())}


def dev_counts() -> dict:
    """Training plan from development rows only (targets read with a filter on development ids)."""
    b = pd.read_parquet(LABEL_STORE[1], columns=["queue_id", "fold", "role"])
    dev = b[b["fold"].astype(int).isin(TRAIN_FOLDS)]
    st = pd.read_parquet(LABEL_STORE[0], columns=["queue_id", "technology"],
                         filters=[("queue_id", "in", list(dev["queue_id"]))])
    y = st["technology"].map({"ground_pv": "pv", "battery": "battery"}).fillna("none")
    y = y.map({c: i for i, c in enumerate(CLASSES)}).to_numpy()
    idx = np.arange(len(y))
    sizes = {f"{round(f * 100)}%": {str(r): len(subsample(idx, y, f, r, SPLIT_KEY)) for r in d8r.SEEDS_R}
             for f in d8r.FRACTIONS}
    return {"training_sites": len(dev), "training_sites_per_fold": dev.groupby("fold").size().astype(int).to_dict(),
            "training_sites_per_class": {c: int((y == i).sum()) for i, c in enumerate(CLASSES)},
            "training_sites_per_run": sizes}


def plan_text() -> dict:
    from bo.dl.train import TrainConfig

    tc = TrainConfig()
    n_runs = len(d8r.SEEDS_R) * len(d8r.FRACTIONS)
    return {
        "runs_r": list(d8r.SEEDS_R), "seeds": [paths.SEED + r for r in d8r.SEEDS_R],
        "fractions": list(d8r.FRACTIONS), "subsample_split_key": SPLIT_KEY,
        "sc_plan": (f"per run: {len(TRAIN_FOLDS)} early-stopping fits (train on three development folds, stop on the "
                    f"fourth; max {tc.max_epochs} epochs, patience {tc.patience}, min {tc.min_epochs}), then one "
                    f"refit on folds 1 to 4 for the median best epoch rounded half up; {n_runs} runs, "
                    f"{n_runs * (len(TRAIN_FOLDS) + 1)} transformer fits"),
        "gbp_plan": (f"per run: {len(d8r.grid())} grid entries x {len(TRAIN_FOLDS)} leave-one-development-fold-out "
                     f"fits, then one refit on folds 1 to 4; {n_runs * (len(d8r.grid()) * len(TRAIN_FOLDS) + 1)} "
                     "gradient boosting fits"),
        "bootstrap": f"paired block bootstrap over fold-0 blocks, B = {d8r.N_BOOT}, seed {paths.SEED}; "
                     f"MCSE from {d8r.MC_REPEATS} repeats",
        "primary_cells": [f"{a}_minus_{b} at {f}" for a, b, f in d8r.PRIMARY],
    }


def check(log: Path = LOG) -> dict:
    """Freeze hash, one-shot state and the exact plan. Never calls `load_fold0`."""
    rec = d8r.check_freeze()
    d8r.assert_new_seeds()
    blocking = blocking_rows(log)
    out = {"section16_freeze": rec, "section16_hash_ok": True, "log": str(log),
           "d8r_rows_in_log": len(d8r_rows(log)), "blocking_d8r_rows": len(blocking),
           "one_shot_ok": blocking.empty, "protocol_sha256_ok": sha256_file(PROTOCOL) == PROTOCOL_SHA_PINNED,
           "protocol_sha256_source": PROTOCOL_SHA_SOURCE, "model_freeze_exists": (REAL_CKPT / "model_freeze.json").exists(),
           **dev_counts(), **fold0_counts(), **plan_text()}
    return out


# ------------------------------------------------------------------------------------------- training


def run_seed_config(r: int, overrides: dict | None = None):
    from bo.dl.train import TrainConfig

    return TrainConfig(seed=paths.SEED + r, **(overrides or {}))


def train_sc(dev: Bundle, train_idx: np.ndarray, train_folds, r: int, device, tcfg_overrides=None):
    """Early-stopping fits (each training fold once as the stopping fold), refit for the median best epoch."""
    from bo.dl.d6 import model_config
    from bo.dl.train import _fit

    y = dev.table["target"].to_numpy()
    f = dev.table["fold"].to_numpy()
    tcfg = run_seed_config(r, tcfg_overrides)
    mcfg = model_config(dev.months)
    best = []
    for j in train_folds:
        in_tr, in_va = train_idx[f[train_idx] != j], train_idx[f[train_idx] == j]
        _, _, _, ep, _ = _fit(dev.x, dev.mask, y, in_tr, in_va, mcfg, tcfg, device)
        best.append(int(ep))
    n_ep = median_epoch(best)
    model, mean, std, _, hist = _fit(dev.x, dev.mask, y, train_idx, None, mcfg, tcfg, device, n_epochs=n_ep)
    return model, mean, std, {"es_best_epochs": best, "refit_epochs": n_ep, "refit_n_epochs_run": len(hist),
                              "train_config": asdict(tcfg), "model_config": mcfg.to_dict()}


def train_gbp(dev: Bundle, train_idx: np.ndarray, eval_fold: int, r: int):
    y = dev.table["target"].to_numpy()
    folds = dev.table["fold"].to_numpy()
    d8r.assert_phys_inputs(dev.phys.columns)
    gi, recs = d8r.tune_gbp(dev.phys, y, dev.prim, folds, train_idx, eval_fold, paths.SEED + r, True)
    if any(int(t["outer_fold"]) in t["inner_folds"] or TEST_FOLD in t["inner_folds"] for t in recs):
        raise AssertionError("GBp tuning record names the evaluation fold or fold 0")
    params = d8r.grid()[gi]
    clf = d8r.make_gbp(params, paths.SEED + r, True).fit(dev.phys.iloc[train_idx], y[train_idx])
    return clf, {"chosen_grid_index": gi, "chosen_params": params, "inner_folds": recs[0]["inner_folds"],
                 "inner_macro_f1": [rr["inner_macro_f1"] for rr in recs]}


def score_sc(state_path: Path, mean, std, mcfg_dict: dict, ev: Bundle, device) -> np.ndarray:
    import torch
    from torch.utils.data import DataLoader

    from bo.dl.model import ModelConfig, SiteTransformer
    from bo.dl.train import MonthStackDataset, predict_proba

    cfg = dict(mcfg_dict)
    cfg["widths"] = tuple(cfg["widths"])
    model = SiteTransformer(ModelConfig(**cfg))
    model.load_state_dict(torch.load(state_path, map_location="cpu"))
    model = model.to(device)
    n = len(ev.table)
    ds = MonthStackDataset(ev.x, ev.mask, np.arange(n), np.zeros(n, int), np.asarray(mean), np.asarray(std))
    return predict_proba(model, DataLoader(ds, batch_size=32), device)


# ---------------------------------------------------------------------------------------------- scoring


POPULATIONS = (
    ("primary_protocol_2_3", "stratum class (protocol 2.3 primary population; co-located and 'In Planung' excluded)"),
    ("all_fold_sites", ("protocol 2.3(a): a co-located site counts as correct if the prediction is any technology "
                        "present at that chip (pv or battery); other sites against their stratum class")),
    ("all_fold_sites_stratum_truth", "stratum class (Section 16 development convention)"),
)
INERT_NOTE = ("inert: fewer than 10 sites in the cell (protocol 5.4.7 needs n >= 10; every fold-0 size cell is below "
              "10, protocol 6.1); no substitute rule (Section 13, 2026-12-12)")


def truth_23a(y: np.ndarray, coloc: np.ndarray, proba: np.ndarray) -> np.ndarray:
    """Protocol 2.3(a) truth for one run: a co-located site with a technology prediction (pv or battery, both present
    at a co-located chip) is scored correct; every other site keeps its stratum class."""
    pred = proba.argmax(1)
    tech = np.isin(pred, (CLASSES.index("pv"), CLASSES.index("battery")))
    return np.where(coloc & tech, pred, y)


def arm_boot_runs(w, ys: list, gidx, nb, ps: list) -> np.ndarray:
    """Per replicate, mean over runs of the run macro F1, with a truth vector per run."""
    return np.mean([d8r.macro_f1_cm(w @ d8r.block_confusion(y, p.argmax(1), gidx, nb)) for y, p in zip(ys, ps)],
                   axis=0)


def defined_runs(w, ys: list, gidx, nb) -> np.ndarray:
    ok = np.ones(w.shape[0], bool)
    for y in ys:
        ok &= d8r.defined(w, y, gidx, nb)
    return ok


def evaluate(y, blocks, prim, size, probas: dict, coloc=None, n_boot: int = d8r.N_BOOT,
             mc_repeats: int = d8r.MC_REPEATS, seed: int = paths.SEED) -> dict:
    """Section 16 statistics on one evaluation set. `probas[(arm, fraction)]` is the list of run probabilities in
    the order of `d8r.SEEDS_R`; `coloc` flags registry co-located sites (protocol 2.3(a) secondary scoring).
    Returns summary, contrast and size rows, stop messages, stop-rule status and decisions."""
    y, blocks, prim, size = map(np.asarray, (y, blocks, prim, size))
    coloc = np.zeros(len(y), bool) if coloc is None else np.asarray(coloc, bool)
    sels = {"primary_protocol_2_3": prim.astype(bool), "all_fold_sites": np.ones(len(y), bool),
            "all_fold_sites_stratum_truth": np.ones(len(y), bool)}
    truth_label = dict(POPULATIONS)
    summary, contrasts, srec, stops, decisions, stop_status = [], [], [], [], [], []

    def truths(pop, sel, ps):
        ys = y[sel]
        if pop == "all_fold_sites":
            return [truth_23a(ys, coloc[sel], p) for p in ps]
        return [ys] * len(ps)

    for pop, _ in POPULATIONS:
        sel = sels[pop]
        ys0, bs = y[sel], blocks[sel]
        w, gidx = d8r.block_weights(bs, n_boot, seed)
        nb = w.shape[1]
        for (arm, frac), ps_all in sorted(probas.items()):
            ps = [p[sel] for p in ps_all]
            yr = truths(pop, sel, ps)
            ok = defined_runs(w, yr, gidx, nb)
            estimable = sel.sum() >= MIN_N_CELL and nb >= MIN_BLOCKS_CELL and (~ok).mean() <= d8r.DROP_MAX
            runs = [fast_metrics(t, p) for t, p in zip(yr, ps)]
            f1s = np.array([m["macro_f1"] for m in runs])
            row = {"population": pop, "truth": truth_label[pop], "arm": arm, "fraction": frac, "n_runs": len(ps),
                   "n_sites": int(sel.sum()), "n_colocated": int(coloc[sel].sum()), "n_blocks": nb,
                   "macro_f1": float(f1s.mean()),
                   "macro_f1_sd_over_runs": float(f1s.std(ddof=1)) if len(f1s) > 1 else float("nan"),
                   "macro_f1_run_min": float(f1s.min()), "macro_f1_run_max": float(f1s.max()),
                   "n_dropped_replicates": int((~ok).sum())}
            for c in CLASSES:
                rec = np.array([m[f"recall_{c}"] for m in runs])
                pre = np.array([m[f"precision_{c}"] for m in runs])
                f1c = np.where(rec + pre > 0, 2 * rec * pre / np.where(rec + pre > 0, rec + pre, 1), 0.0)
                row[f"n_true_{c}"] = int((ys0 == CLASSES.index(c)).sum())
                row[f"recall_{c}"], row[f"precision_{c}"] = float(rec.mean()), float(pre.mean())
                row[f"f1_{c}"] = float(f1c.mean())
            if estimable:
                row["block_boot_lo_95"], row["block_boot_hi_95"] = d8r.interval(
                    arm_boot_runs(w, yr, gidx, nb, ps)[ok], 0.95)
            else:
                row["note"] = "not estimable (protocol 6.1 or more than 5 % dropped replicates): point only"
            summary.append(row)
            f1_active = sel.sum() >= MIN_N_STOP
            stop_status.append({"rule": "macro F1 >= 0.95 (highest single run)", "population": pop, "arm": arm,
                                "fraction": frac, "n": int(sel.sum()),
                                "status": "active" if f1_active else "inert (n < 10)"})
            if f1_active and f1s.max() >= d8r.STOP_F1:
                stops.append(f"{arm} {frac} {pop}: run macro F1 {f1s.max():.3f} >= {d8r.STOP_F1} (protocol 5.4.7)")
            if pop == "all_fold_sites":
                continue  # size recall and its stop rule use the stratum class (primary and stratum-truth rows)
            for ci, c in ((1, "pv"), (2, "battery")):
                for sc in SIZE_CLASSES:
                    idx = np.flatnonzero((ys0 == ci) & (size[sel] == sc))
                    if sc == "1-5 MW":
                        stop_status.append({"rule": "recall 1.0 in the 1-5 MW class", "population": pop,
                                            "arm": arm, "fraction": frac, "class": c, "n": len(idx),
                                            "status": "active" if len(idx) >= MIN_N_STOP else INERT_NOTE})
                    if not len(idx):
                        continue
                    hits = np.mean([p[idx].argmax(1) == ci for p in ps], axis=0)
                    nbl = len(np.unique(bs[idx]))
                    srow = {"population": pop, "arm": arm, "fraction": frac, "class": c, "size_class": sc,
                            "n_sites": len(idx), "n_blocks": nbl, "recall": float(hits.mean()), "n_runs": len(ps)}
                    if len(idx) >= MIN_N_CELL and nbl >= MIN_BLOCKS_CELL:
                        ws, gs = d8r.block_weights(bs[idx], 2000, seed)
                        num = ws @ np.bincount(gs, weights=hits, minlength=ws.shape[1])
                        den = ws @ np.bincount(gs, minlength=ws.shape[1])
                        srow["block_boot_lo_95"], srow["block_boot_hi_95"] = d8r.interval(num / den, 0.95)
                    else:
                        srow["note"] = "fewer than 10 sites or 5 blocks: point only"
                    if sc == "1-5 MW":
                        srow["stop_rule_status"] = "active" if len(idx) >= MIN_N_STOP else INERT_NOTE
                    srec.append(srow)
                    if sc == "1-5 MW" and len(idx) >= MIN_N_STOP and hits.mean() == 1.0:
                        stops.append(f"{arm} {frac} {pop}: recall 1.0 among {len(idx)} {c} sites of 1-5 MW "
                                     "(protocol 5.4.7)")
        for a, b, frac in d8r.PRIMARY:
            if (a, frac) not in probas or (b, frac) not in probas:
                continue
            primary = pop == "primary_protocol_2_3"
            pa = [p[sel] for p in probas[(a, frac)]]
            pb = [p[sel] for p in probas[(b, frac)]]
            ya, yb = truths(pop, sel, pa), truths(pop, sel, pb)
            ok = defined_runs(w, ya + yb, gidx, nb)
            estimable = sel.sum() >= MIN_N_CELL and nb >= MIN_BLOCKS_CELL and (~ok).mean() <= d8r.DROP_MAX
            fa = np.array([fast_metrics(t, p)["macro_f1"] for t, p in zip(ya, pa)])
            fb = np.array([fast_metrics(t, p)["macro_f1"] for t, p in zip(yb, pb)])
            delta = float(fa.mean() - fb.mean())
            row = {"population": pop, "truth": truth_label[pop], "contrast": f"{a}_minus_{b}", "arm_a": a,
                   "arm_b": b, "fraction": frac, "role": "primary" if primary else "secondary",
                   "n_runs_a": len(pa), "n_runs_b": len(pb), "n_sites": int(sel.sum()), "n_blocks": nb,
                   "macro_f1_a": float(fa.mean()), "macro_f1_b": float(fb.mean()), "macro_f1_diff": delta,
                   "n_dropped_replicates": int((~ok).sum()),
                   "interval_level": "97.5 % and 95 %" if primary else "95 %"}
            if len(pa) == len(pb):
                row["macro_f1_diff_per_run"] = ";".join(f"{v:.4f}" for v in fa - fb)
            if not estimable:
                row["note"] = "not estimable (protocol 6.1 or more than 5 % dropped replicates): point only"
                if primary:
                    row["decision"] = "not estimable"
                    decisions.append("not estimable")
                contrasts.append(row)
                continue
            diff = (arm_boot_runs(w, ya, gidx, nb, pa) - arm_boot_runs(w, yb, gidx, nb, pb))[ok]
            row["block_boot_lo_95"], row["block_boot_hi_95"] = d8r.interval(diff, 0.95)
            if primary:
                lo, hi = d8r.interval(diff, d8r.LEVEL_PRIMARY)
                los, his, drops = [], [], []
                for i in range(1, mc_repeats + 1):
                    wi, gi = d8r.block_weights(bs, n_boot, seed + d8r.MC_SEED_OFFSET + i)
                    oki = defined_runs(wi, ya + yb, gi, nb)
                    drops.append(int((~oki).sum()))
                    di = (arm_boot_runs(wi, ya, gi, nb, pa) - arm_boot_runs(wi, yb, gi, nb, pb))[oki]
                    li, hii = d8r.interval(di, d8r.LEVEL_PRIMARY)
                    los.append(li)
                    his.append(hii)
                mc_lo = float(np.std(los, ddof=1)) if len(los) > 1 else float("nan")
                mc_hi = float(np.std(his, ddof=1)) if len(his) > 1 else float("nan")
                dec = d8r.decide(lo, hi, mc_lo, mc_hi)
                decisions.append(dec)
                row.update({"block_boot_lo_975": lo, "block_boot_hi_975": hi, "mcse_lo_975": mc_lo,
                            "mcse_hi_975": mc_hi, "mc_lo_975_range": f"{min(los):.4f};{max(los):.4f}",
                            "mc_hi_975_range": f"{min(his):.4f};{max(his):.4f}",
                            "mc_dropped_replicates_per_repeat": ";".join(map(str, drops)), "decision": dec,
                            "protocol_6_3_reading": d8r.protocol_reading(lo, hi, delta)})
            contrasts.append(row)
    ovr = d8r.overall(decisions) if len(decisions) == len(d8r.PRIMARY) else "incomplete"
    return {"summary": summary, "contrasts": contrasts, "size": srec, "stops": stops, "stop_status": stop_status,
            "decisions": decisions, "overall": ovr, "populations": {k: int(v.sum()) for k, v in sels.items()}}


# ---------------------------------------------------------------------------------------------- driver


@dataclass
class Mode:
    dry: bool
    out: Path  # aggregate tables
    private: Path  # per-site predictions, STOP file
    ckpt: Path  # checkpoints and model freeze
    log: Path
    train_folds: tuple
    eval_fold: int
    qt: str


def real_mode() -> Mode:
    return Mode(False, REAL_OUT, REAL_PRIVATE, REAL_CKPT, LOG, TRAIN_FOLDS, TEST_FOLD, QT_REAL)


def dry_mode(out_dir: Path) -> Mode:
    out_dir = Path(out_dir)
    return Mode(True, out_dir, out_dir / "private", out_dir / "checkpoints", out_dir / "fold0_runs.csv",
                DRY_TRAIN_FOLDS, DRY_STANDIN_FOLD, QT_DRY)


def _event(mode: Mode, event: str, attempt: str, note: str, freeze_sha: str = "") -> None:
    if mode.dry:  # protocol 5.3 rehearsal: only `rehearsal` rows, stage in the note
        append_log("rehearsal", attempt, f"{event}: {note}", mode.log, freeze_sha)
    else:
        append_log(event, attempt, note, mode.log, freeze_sha)


def stages(mode: Mode) -> pd.DataFrame:
    """D8r rows of the mode's log with their stage (the event; for rehearsal rows the stage written in the note)."""
    rows = d8r_rows(mode.log).copy()
    if mode.dry:
        rows = rows[rows["event"] == "rehearsal"]
        rows["stage"] = rows["note"].str.split(":").str[0]
    else:
        rows["stage"] = rows["event"]
    return rows


def real_artefacts(mode: Mode) -> list[str]:
    """Second repeat-run guard (review M2): outputs that exist only after fold 0 was scored, or a model freeze."""
    found = [p for p in [mode.private / PREDICTIONS, *sorted(mode.out.glob(f"{OUT_PREFIX}_*"))] if p.exists()]
    freezes = sorted(mode.ckpt.glob("model_freeze*.json"))
    if freezes and not (stages(mode)["stage"] == "recovery").any():
        found += freezes
    return [str(p) for p in found]


def preflight(mode: Mode, author_go: bool) -> None:
    check_protocol("start")
    if mode.dry:
        if author_go:
            raise Refused("--dry-run and --author-go are exclusive")
        real = [paths.RESULTS.resolve(), REAL_OUT.resolve(), REAL_CKPT.resolve(), REAL_PRIVATE.resolve()]
        for p in (mode.out, mode.log, mode.ckpt, mode.private):
            if any(p.resolve().is_relative_to(q) for q in real):
                raise Refused(f"the dry run must not write to results/ or the real run locations ({p})")
    if (mode.ckpt / "model_freeze.json").exists():
        raise Refused(f"{mode.ckpt / 'model_freeze.json'} exists: a recovery row must rename it first")
    if mode.dry:
        return
    if not author_go:
        raise Refused("the fold-0 run needs --author-go (the author's explicit go, protocol 5.3)")
    blocking = blocking_rows(mode.log)
    if not blocking.empty:
        raise Refused(f"one-shot: {len(blocking)} D8r row(s) already in {mode.log.name} "
                      f"(first attempt {blocking['attempt_id'].iloc[0]}, events {sorted(set(blocking['event']))})")
    art = real_artefacts(mode)
    if art:
        raise Refused(f"one-shot: D8r fold-0 artefacts exist without a matching recovery row: {art[:3]}")


def run(mode: Mode, author_go: bool = False, seeds=d8r.SEEDS_R, fractions=d8r.FRACTIONS, device=None,
        n_boot: int = d8r.N_BOOT, mc_repeats: int = d8r.MC_REPEATS, tcfg_overrides: dict | None = None) -> dict:
    attempt = ATTEMPT_PREFIX + uuid.uuid4().hex[:10]
    try:
        d8r.check_freeze()
        d8r.assert_new_seeds(seeds)
        preflight(mode, author_go)
    except (Refused, RuntimeError, ValueError) as e:
        _event(mode, "refused", attempt, f"{type(e).__name__}: {e}")
        raise Refused(str(e)) from e
    freeze_rec = d8r.check_freeze()
    _event(mode, "started", attempt, f"section16 {freeze_rec['section_sha256'][:12]}; dry_run={mode.dry}")
    try:
        return _run(mode, attempt, seeds, fractions, device, n_boot, mc_repeats, tcfg_overrides)
    except StopRule as e:
        _event(mode, "stopped", attempt, str(e)[:500])
        raise
    except Exception as e:
        _event(mode, "failed", attempt, f"{type(e).__name__}: {e}"[:500])
        raise


def _run(mode, attempt, seeds, fractions, device, n_boot, mc_repeats, tcfg_overrides) -> dict:
    import pickle

    import torch

    from bo.dl.train import pick_device

    t_start = time.time()
    device = device or pick_device()
    for p in (mode.out, mode.private, mode.ckpt):
        p.mkdir(parents=True, exist_ok=True)

    # ---- training: development folds only
    dev = load_dev_data()
    d8r.assert_dev_only(dev.table)
    folds = dev.table["fold"].to_numpy()
    y = dev.table["target"].to_numpy()
    standin = None
    if mode.dry:
        standin = subset(dev, np.flatnonzero(folds == mode.eval_fold))
    train_all = np.flatnonzero(np.isin(folds, mode.train_folds))
    if set(folds[train_all].tolist()) != set(mode.train_folds):
        raise AssertionError("training rows do not cover the training folds")
    models, runtimes = [], {}
    for frac in fractions:
        for r in seeds:
            tr = subsample(train_all, y, frac, r, SPLIT_KEY)
            t0 = time.time()
            model, mean, std, info = train_sc(dev, tr, mode.train_folds, r, device, tcfg_overrides)
            sc_path = mode.ckpt / f"sc_f{round(frac * 100):03d}_r{r}.pt"
            torch.save({k: v.detach().cpu() for k, v in model.state_dict().items()}, sc_path)
            del model
            d8r.release_device_memory()
            t1 = time.time()
            clf, ginfo = train_gbp(dev, tr, mode.eval_fold, r)
            gb_path = mode.ckpt / f"gbp_f{round(frac * 100):03d}_r{r}.pkl"
            gb_path.write_bytes(pickle.dumps(clf))
            models.append({"fraction": frac, "seed_r": r, "seed": paths.SEED + r, "n_train": len(tr),
                           "n_train_per_class": np.bincount(y[tr], minlength=3).tolist(),
                           "sc_checkpoint": sc_path.name, "sc_sha256": sha256_file(sc_path),
                           "norm_mean": np.asarray(mean).tolist(), "norm_std": np.asarray(std).tolist(), **info,
                           "gbp_checkpoint": gb_path.name, "gbp_sha256": sha256_file(gb_path), **ginfo,
                           "sc_runtime_s": t1 - t0, "gbp_runtime_s": time.time() - t1})
            print(f"f{frac} r{r}: SC epochs {info['es_best_epochs']} -> {info['refit_epochs']} "
                  f"({t1 - t0:.0f}s); GBp grid {ginfo['chosen_grid_index']} ({time.time() - t1:.0f}s)", flush=True)
    runtimes["training_s"] = time.time() - t_start
    train_table = dev.table.iloc[train_all][["queue_id", "fold", "block_id"]].copy()
    freeze = {"attempt_id": attempt, "dry_run": mode.dry, "written_utc": dt.datetime.now(dt.UTC).isoformat(),
              "section16_sha256": d8r.check_freeze()["section_sha256"],
              "protocol_sha256": check_protocol("freeze_written"), "protocol_sha256_source": PROTOCOL_SHA_SOURCE,
              "label_store_sha256": label_store_sha(), "code_commit": code_commit(), "code_sha256": code_hashes(),
              "features_sha256": sha256_file(d8r.FEATURES_FILE), "train_folds": list(mode.train_folds),
              "eval_fold": mode.eval_fold, "seeds_r": list(seeds), "fractions": list(fractions),
              "n_training_sites": len(train_all), "models": models}
    freeze_path = mode.ckpt / "model_freeze.json"
    freeze_path.write_text(json.dumps(freeze, indent=1, default=str))
    freeze_sha = sha256_file(freeze_path)
    _event(mode, "freeze_written", attempt, f"{len(models)} runs frozen", freeze_sha)
    months = dev.months
    del dev
    import gc

    gc.collect()

    # ---- evaluation set: loaded once, after the freeze
    _event(mode, "fold0_scoring", attempt, "dry run: stand-in fold 4" if mode.dry else "fold 0 loaded once",
           freeze_sha)
    t_ev = time.time()
    ev = standin if mode.dry else load_fold0(months)
    assert_disjoint(train_table, ev.table, mode.eval_fold)
    probas: dict = {}
    pred_rows = []
    for m in models:
        mean, std = np.asarray(m["norm_mean"], np.float32), np.asarray(m["norm_std"], np.float32)
        p_sc = score_sc(mode.ckpt / m["sc_checkpoint"], mean, std, m["model_config"], ev, device)
        clf = pickle.loads((mode.ckpt / m["gbp_checkpoint"]).read_bytes())
        d8r.assert_phys_inputs(ev.phys.columns)
        p_gb = d8r.proba3(clf, ev.phys)
        for arm, p in (("sc", p_sc), ("gbp", p_gb)):
            probas.setdefault((arm, m["fraction"]), []).append(p)
            df = ev.table[["queue_id", "fold"]].copy()
            df["arm"], df["fraction"], df["seed_r"] = arm, m["fraction"], m["seed_r"]
            for i, c in enumerate(CLASSES):
                df[f"p_{c}"] = p[:, i]
            pred_rows.append(df)
    pd.concat(pred_rows, ignore_index=True).to_csv(mode.private / PREDICTIONS, index=False)
    runtimes["scoring_s"] = time.time() - t_ev
    extra = ev.extra if not mode.dry else {}
    return _finish(mode, attempt, ev.table, ev.prim, probas, freeze, freeze_sha, runtimes, t_start, n_boot,
                   mc_repeats, str(device), extra, reeval_note=None)


def _finish(mode, attempt, table, prim, probas, freeze, freeze_sha, runtimes, t_start, n_boot, mc_repeats,
            device, extra, reeval_note) -> dict:
    """Statistics, stop rules, tables and meta from evaluation-set predictions (shared by `run` and `reeval`)."""
    t_b = time.time()
    coloc = table["reg_colocated"].eq(True).to_numpy() if "reg_colocated" in table else None
    res = evaluate(table["target"].to_numpy(), table["block_id"].to_numpy(), prim,
                   table["reg_size_class"].to_numpy(), probas, coloc, n_boot, mc_repeats)
    runtimes["bootstrap_s"] = time.time() - t_b
    inert = [s for s in res["stop_status"] if s["status"] != "active"]
    (mode.private / "stop_rule_status.json").write_text(json.dumps(res["stop_status"], indent=1, default=str))
    print(f"stop rules: {len(res['stop_status']) - len(inert)} active checks, {len(inert)} inert "
          f"(1-5 MW cells with n < 10: {INERT_NOTE})", flush=True)
    if res["stops"]:
        (mode.private / "STOP.txt").write_text("\n".join(
            res["stops"] + ["", "inert checks:"] + [json.dumps(s, default=str) for s in inert]))
        raise StopRule("protocol 5.4.7 stop rule, leakage audit before any report: " + " | ".join(res["stops"])
                       + f" (inert: {len(inert)} 1-5 MW checks with n < 10)")
    check_protocol("completed")

    summary_interval = (f"95 % percentile interval of the run-mean macro F1, 50 km block bootstrap over the "
                        f"evaluation blocks, B = {n_boot}, seed bo.paths.SEED, each replicate averaging the runs")
    contrast_interval = (f"paired percentile intervals from a 50 km block bootstrap over the evaluation blocks, "
                         f"B = {n_boot}, seed bo.paths.SEED, same block draws for both arms and all runs, each "
                         "replicate averaging the runs; 97.5 % (block_boot_*_975) only for the two primary cells, "
                         "95 % (block_boot_*_95) for every row")
    size_interval = ("95 % percentile interval, 50 km block bootstrap over the cell's blocks, B = 2,000, seed "
                     "bo.paths.SEED; only cells with >= 10 sites and >= 5 blocks, otherwise point only")
    pd.DataFrame(res["summary"]).assign(n_boot=n_boot, interval=summary_interval, quantity_type=mode.qt).to_csv(
        mode.out / f"{OUT_PREFIX}_summary.csv", index=False)
    pd.DataFrame(res["contrasts"]).assign(n_boot=n_boot, interval=contrast_interval, quantity_type=mode.qt).to_csv(
        mode.out / f"{OUT_PREFIX}_contrasts.csv", index=False)
    pd.DataFrame(res["size"]).assign(size_source="registry size class (observed), evaluation stratifier only",
                                     interval=size_interval, quantity_type=mode.qt).to_csv(
        mode.out / f"{OUT_PREFIX}_size_recall.csv", index=False)
    runtimes["total_s"] = time.time() - t_start
    models = freeze["models"]
    choice: dict = {}
    for m in models:
        k = f"f{m['fraction']}"
        choice.setdefault(k, {}).setdefault(str(m["chosen_grid_index"]), 0)
        choice[k][str(m["chosen_grid_index"])] += 1
    meta = {
        "task": "D8r fold-0 run of the configuration frozen at the end of docs/analysis_plan.md Section 16",
        "quantity_type": mode.qt, "dry_run": mode.dry, "attempt_id": attempt, "reeval": reeval_note,
        "evaluation_fold": mode.eval_fold, "train_folds": freeze["train_folds"],
        "n_training_sites": freeze["n_training_sites"], "populations": res["populations"],
        "population_truth": dict(POPULATIONS),
        "n_evaluation_blocks": int(table["block_id"].nunique()),
        "decisions": {str(f): d for (_, _, f), d in zip(d8r.PRIMARY, res["decisions"])},
        "overall": res["overall"], "seed_base": paths.SEED, "seed_offsets_r": freeze.get("seeds_r"),
        "fractions": freeze.get("fractions"), "n_boot": n_boot, "bootstrap_seed": paths.SEED,
        "mc_repeats": mc_repeats, "mc_seeds": [paths.SEED + d8r.MC_SEED_OFFSET + i for i in range(1, mc_repeats + 1)],
        "sc_epochs": {f"f{m['fraction']} r{m['seed_r']}": {"es_best": m["es_best_epochs"],
                                                            "refit": m["refit_epochs"]} for m in models},
        "gbp_chosen_grid_index_counts": choice, "model_freeze_sha256": freeze_sha,
        "section16_sha256": freeze["section16_sha256"], "protocol_sha256": freeze["protocol_sha256"],
        "protocol_sha256_source": PROTOCOL_SHA_SOURCE, "label_store_sha256": freeze["label_store_sha256"],
        "code_commit": freeze["code_commit"], "code_sha256": freeze["code_sha256"],
        "stop_rules": {"fired": res["stops"], "inert": inert, "n_checks": len(res["stop_status"]),
                       "note": INERT_NOTE},
        "runtimes_s": {k: round(v, 1) for k, v in runtimes.items()}, "device": device,
        "platform": platform.platform(), "processor": platform.machine(), "extra": extra,
        "design_notes": [
            ("secondary population all_fold_sites scored by protocol 2.3(a): a co-located site counts as correct if "
             "the prediction is pv or battery (both present at a co-located chip); all_fold_sites_stratum_truth is "
             "the extra row 'stratum class (Section 16 development convention)'; Section 13, 2026-12-12"),
            ("stop rules: protocol 5.4.7 only (Section 16 frozen bullet). Macro F1 >= 0.95 uses the highest single "
             "run, deliberately stricter than the arm metric (mean over runs, protocol 3.3), as in the development "
             "code. Recall 1.0 in the 1-5 MW class needs n >= 10 in the cell; with fewer sites the check is "
             "recorded as inert and no substitute rule is applied (Section 13, 2026-12-12)"),
            "protocol hash: " + PROTOCOL_SHA_SOURCE + "; checked at start, at freeze_written and before the tables",
            "subsamples stratified by class (bo.dl.d6.subsample, split key 5), as Section 16",
        ],
    }
    (mode.out / f"{OUT_PREFIX}_meta.json").write_text(json.dumps(meta, indent=1, default=str))
    note = f"overall: {res['overall']}" + (f"; {reeval_note}" if reeval_note else "")
    _event(mode, "completed", attempt, note, freeze_sha)
    cols = ["population", "fraction", "macro_f1_diff", "block_boot_lo_975", "block_boot_hi_975", "decision"]
    cons = pd.DataFrame(res["contrasts"])
    print(cons[[c for c in cols if c in cons]].to_string())
    print(f"overall: {res['overall']}; total {runtimes['total_s']:.0f}s", flush=True)
    return meta


def reeval(mode: Mode, author_go: bool = False, n_boot: int = d8r.N_BOOT,
           mc_repeats: int = d8r.MC_REPEATS) -> dict:
    """Recompute the tables from the saved evaluation-set predictions after a crash between `fold0_scoring` and
    `completed` (review M3). No retraining and no imagery or feature read: only the frozen predictions and the
    evaluation truth (class, block, size class, co-location). Allowed once, only if no table was written."""
    check_protocol("reeval")
    d8r.check_freeze()
    if not mode.dry and not author_go:
        raise Refused("reeval of the fold-0 run needs --author-go")
    st = stages(mode)
    scored = st[st["stage"] == "fold0_scoring"]
    if scored.empty:
        raise Refused("no fold0_scoring row: nothing to re-evaluate")
    attempt = scored["attempt_id"].iloc[-1]
    mine = st[st["attempt_id"] == attempt]
    if (mine["stage"] == "completed").any():
        raise Refused(f"attempt {attempt} already completed")
    if any(mode.out.glob(f"{OUT_PREFIX}_*")):
        raise Refused("result tables exist; reeval only runs when no table was written")
    pred_path = mode.private / PREDICTIONS
    freeze_path = mode.ckpt / "model_freeze.json"
    if not pred_path.exists() or not freeze_path.exists():
        raise Refused("saved predictions or the model freeze are missing")
    freeze_sha = sha256_file(freeze_path)
    if freeze_sha != scored["freeze_sha256"].iloc[-1]:
        raise Refused("model freeze differs from the one logged at fold0_scoring")
    freeze = json.loads(freeze_path.read_text())
    if freeze["attempt_id"] != attempt:
        raise Refused("model freeze belongs to another attempt")
    t_start = time.time()
    pred = pd.read_csv(pred_path)
    ids = list(dict.fromkeys(pred["queue_id"]))
    table, prim = load_eval_labels(ids, mode.eval_fold)
    probas: dict = {}
    for m in freeze["models"]:
        for arm in ARMS:
            g = pred[(pred["arm"] == arm) & np.isclose(pred["fraction"], m["fraction"])
                     & (pred["seed_r"] == m["seed_r"])].set_index("queue_id")
            if len(g) != len(ids):
                raise Refused(f"saved predictions incomplete for {arm} f{m['fraction']} r{m['seed_r']}")
            probas.setdefault((arm, m["fraction"]), []).append(g.loc[ids, [f"p_{c}" for c in CLASSES]].to_numpy())
    note = f"reeval from saved predictions of attempt {attempt} (no retraining, no imagery read)"
    _event(mode, "recovery", attempt, note, freeze_sha)
    try:
        return _finish(mode, attempt, table, prim, probas, freeze, freeze_sha, {}, t_start, n_boot, mc_repeats,
                       "none (reeval)", {}, reeval_note=note)
    except StopRule as e:
        _event(mode, "stopped", attempt, str(e)[:500], freeze_sha)
        raise
    except Exception as e:
        _event(mode, "failed", attempt, f"{type(e).__name__}: {e}"[:500], freeze_sha)
        raise


def recover(reason: str, log: Path = LOG, ckpt: Path = REAL_CKPT) -> None:
    """Protocol 5.3 recovery after a failure before any fold-0 scoring: rename the freeze, log `recovery`."""
    rows = d8r_rows(log)
    if (rows["event"] == "fold0_scoring").any():
        raise Refused("fold 0 was already scored: a new run is a second evaluation (log it in protocol Section 11)")
    if not reason.strip():
        raise Refused("recovery needs a reason")
    f = ckpt / "model_freeze.json"
    if f.exists():
        f.rename(ckpt / f"model_freeze.{dt.datetime.now(dt.UTC):%Y%m%dT%H%M%S}.json")
    append_log("recovery", ATTEMPT_PREFIX + uuid.uuid4().hex[:10], reason, log)


# ------------------------------------------------------------------------------------------------- CLI


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    for name in ("run", "reeval"):
        r = sub.add_parser(name)
        r.add_argument("--author-go", action="store_true")
        r.add_argument("--dry-run", action="store_true")
        r.add_argument("--out-dir", type=Path, default=None, help="required with --dry-run (outside results/)")
    rc = sub.add_parser("recover")
    rc.add_argument("--reason", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "check":
        print(json.dumps(check(), indent=1, default=str))
        return
    if a.cmd == "recover":
        recover(a.reason)
        return
    if a.dry_run:
        if a.out_dir is None:
            raise SystemExit("--dry-run needs --out-dir")
        mode = dry_mode(a.out_dir)
    else:
        mode = real_mode()
    try:
        if a.cmd == "run":
            run(mode, author_go=a.author_go)
        else:
            reeval(mode, author_go=a.author_go)
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        sys.exit(2)
    except StopRule as e:
        print(f"STOP: {e}", file=sys.stderr)
        sys.exit(4)


if __name__ == "__main__":
    main()
