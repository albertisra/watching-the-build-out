"""PV track fold-0 one-shot scoring (docs/analysis_plan.md 17.5), built before any fold-0 PV data exist.

Specification: `docs/analysis_plan.md` Section 17 (17.1 targets, 17.3 metrics, readings, Holm and stop rules, 17.4
Task B and the lead step, 17.5 the fold-0 rule) and the Section 13 rows DV-PV1b (part (d) of DV-PV1 withdrawn: the
17.5 stop rules stand word for word, AP >= 0.99 per 17.5 population, mandatory leakage audit if a stop fires, Task A
then exploratory, Task B not affected), DV-PV1e (tail-identification rule of the lead fits) and DV-PV1f (registry
reference of PV at battery sites); protocol `docs/dl_eval_protocol.md` 5.3 (one run, run log, rehearsal, recovery) and
5.4.7 (too-good-to-be-true stops). Pattern: `bo.dl.d8r_fold0`.

`bo.dl.pv` and every file of the Section 17 freeze stay unchanged; their functions are imported. Every command starts
with `pv.check_freeze(require_manifest=True)`, the pinned protocol hash and the pinned hash of the DV-PV1 rows.

Training (folds 1 to 4, every Task A site of the PV manifest; nothing of fold 0)
* SC: runs r = 20 to 24 (seed SEED + r), D5 configuration with two classes. Per run four early-stopping fits (train
  on three development folds, stop on the fourth, each fold once), then a refit on all four folds for the median of
  the four best epochs, rounded half up. Normalisation from each fit's own training rows.
* PT: one encoder pretrained by masked reconstruction (`bo.dl.d6b.POOL_PRETRAIN`, clip 6) on all PV-track imagery
  of folds 1 to 4 (labelled and unlabelled manifest rows), normalisation from that corpus; runs r = 20 to 22,
  epochs as SC.
* GBt: `bo.dl.pv.tune_gb` (leave-one-development-fold-out, criterion mean recall at FPR 0.05, earliest grid entry
  within 0.01 of the best), refit on folds 1 to 4; runs r = 20 to 24. GB-mask and GB-cues (shortcut probes, needed
  by the 17.3 stop rule) by the same procedure. The source probe of 17.2 (first D8r grid entry, target "row comes
  from the PV1 fetch") is fitted on the development negatives.
* Thresholds: none carried over; every metric is computed on fold 0.

Evaluation (fold 0, loaded once after the model freeze is written)
* Primary population: fold-0 queue sites, the author's pass-1 labels (Sentinel only) under the 17.1 rules
  (`pv.queue_visibility_labels` with the author's labels in place of ai_v3).
* Secondary population: the fold-0 PV1 sample drawn by `python -m bo.dl.pv fold0-sample --author-go`
  (`data/processed/dl/pv_fold0_sample.parquet`); class A positive, N_lookalike confuser negative, N_random random land.
* Task A: the 17.3 metrics per population, 50 km block bootstrap over fold-0 blocks, exploratory bar readings, the
  primary contrast SC minus GBt (B = 10,000, MCSE from 10 repeats), secondary contrasts, flags and stop rules
  (17.3 plus protocol 5.4.7), applied per population.
* Task B: monthly prefix P(PV) of the SC (and PT) seed ensemble, monotone decoding (`pv.decode_first_pv`), step 1
  against the author's pass-1 PV events (`pv.evaluate_image_labels`), the timing gate, the detections frozen by hash,
  and only then the registry dates (`pv.read_registry_dates`, allow-list) for the lead step of 17.4 with DV-PV1f
  references and the DV-PV1e tail flag.
* Holm over the four confirmatory readings (`pv.holm`); if a Task A stop fired, both Task A p-values are 1
  ("not read (stop rule fired)"), as in DV-PV1 (c).
* A stop rule withholds every fold-0 table (private store, `withheld/`) until the leakage audit; the public meta
  names the rule, never a fold-0 value. `release` publishes the withheld tables after the audit.

Outputs of the real run (detected; fold-0 test, one-shot; aggregates only): results/dl/pv_fold0_*.csv and
pv_fold0_meta.json; per-site predictions, detections and lead rows in data/processed/dl/pv_fold0/ (private);
checkpoints and the model freeze in data/checkpoints/pv_fold0/; one attempt in results/dl/fold0_runs.csv (prefix
"pv-"). `requirements` writes results/dl/pv_fold0_requirements.csv (counts only, no label content, no imagery).

CLI:
    uv run python -m bo.dl.pv_fold0 check
    uv run python -m bo.dl.pv_fold0 requirements
    uv run python -m bo.dl.pv_fold0 manifest --author-go     (after the fold-0 sample is drawn and fetched)
    uv run python -m bo.dl.pv_fold0 run --dry-run --out-dir <scratch dir> [--quick]
    uv run python -m bo.dl.pv_fold0 run --author-go
    uv run python -m bo.dl.pv_fold0 recover --reason "<text>"   (only before any fold-0 scoring)
    uv run python -m bo.dl.pv_fold0 release --author-go --audit <docs/reviews/...md>   (after a stop and its audit)
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gc
import hashlib
import json
import os
import pickle
import platform
import re
import sys
import time
import uuid
import warnings
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import numpy as np
import pandas as pd

from bo import paths
from bo.dl import d8r_fold0 as d8f
from bo.dl import pv
from bo.models.guards import LeakageError

# ------------------------------------------------------------------------------------------- constants

TRAIN_FOLDS = pv.DEV_FOLDS
TEST_FOLD = 0
DRY_TRAIN_FOLDS = (1, 2, 3)
DRY_STANDIN_FOLD = 4
SEEDS_SC = pv.SEEDS_R
SEEDS_PT = pv.SEEDS_PT
SEEDS_GB = pv.SEEDS_R
DETECTOR_ARMS = ("sc", "pt", "gbt")
POP_PRIMARY, POP_SECONDARY = "primary_fold0_queue", "secondary_fold0_pv1_sample"
POPULATIONS = (POP_PRIMARY, POP_SECONDARY)
INTERVAL_POPS = ("primary_confuser_negatives", "within_pv_ee", "within_queue_pool", "registry_osm")
STOP_F1 = 0.95  # protocol 5.4.7
STOP_EXACT_SHARE = 0.90  # protocol 5.4.7 (DL5-type timing rule), applied to Task B step 1
MIN_N_STOP = 10  # protocol 5.4.7: n >= 10

LOG = d8f.LOG  # shared fold-0 run log (protocol 5.3)
LOG_COLUMNS, EVENTS = d8f.LOG_COLUMNS, d8f.EVENTS
ATTEMPT_PREFIX = "pv-"
NON_BLOCKING = ("refused", "rehearsal")
PROTOCOL = d8f.PROTOCOL
PROTOCOL_SHA_PINNED = d8f.PROTOCOL_SHA_PINNED
PROTOCOL_SHA_SOURCE = "pinned in bo.dl.d8r_fold0.PROTOCOL_SHA_PINNED (2026-12-12), reused for the PV fold-0 run"
# Section 13 rows that govern the PV fold-0 run lie outside the Section 17 freeze hash: DV-PV1 and DV-PV1b to DV-PV1f
# and every row whose section column names "(PV fold-0 run)" (review pv-fold0-code F-B1). Each row is pinned by the
# SHA-256 of its content (pinned 2026-12-13, before any fold-0 PV data exist; row (6) re-pinned the same day after review F-m2, wording only; reading (14) added 2026-12-15, before any fold-0 PV data). A changed, removed or added governing
# row refuses every command until a deviation entry re-pins it; rows about other tracks do not match the pattern.
GOVERNING_ROWS = re.compile(r"^\| \d{4}-\d{2}-\d{2} \|(?:[^|\n]*\(PV fold-0 run\)[^|\n]*\|[^\n]*|[^\n]*\*\*DV-PV1[^\n]*)$",
                            re.MULTILINE)
GOVERNING_ROWS_PINNED = (
    "0f0aa4da96c38b711bedd6156e96647996412a3939a2734140acd008ea164d86",
    "23d7a3d7bf7b0b8aa56c9cd7701cd43d4897ab4be44fac278bcd7f2a1678554e",
    "eab188d6528c98762556273ba6a62f716a514300cd42149c899194e1561293fc",
    "2e0062f79ba3ff99cfce79986147f0540075a4ce55d8d92ef73747cbea4be146",
    "dd755e3f44fdd01e231fa697c34d6647bb0f9ef60045826fca67bba7b1296167",
    "ef096388e52758f5f095179c8df680fca22abe4d78ed834f36f61038b0798008",
    "94aa1ef7f813471d85cd843c1c496d552a9b1e29c1a9ac14e23c713c660d1bad",
    "ab34b1b89c64d056a605d96bbc10960eca577520ebc5e0454b4b89e8a73b5af6",
    "a891b3b0fb28b66ada6c9c7fb8848225b33f01bde141a6bfe5bfa010c5f864e0",  # added 2026-12-13 (readings (12), (13)), before any fold-0 PV data
    "1fd0dc555c365ed61ad2041b0641d9255ffda7879c7a0a3d0e4ea8a101fa0a51",  # added 2026-12-15 (reading (14), re-review R2-m4), before any fold-0 PV data
)

REAL_OUT = paths.RESULTS / "dl"
REAL_PRIVATE = pv.CACHE_DIR / "pv_fold0"
REAL_CKPT = paths.CHECKPOINTS / "pv_fold0"
SAMPLE_MANIFEST = pv.CACHE_DIR / "pv_fold0_sample_manifest.json"
OUT_PREFIX = "pv_fold0"
REQUIREMENTS_FILE = "pv_fold0_requirements.csv"  # not a fold-0 result: never counts as a run artefact
PREDICTIONS = "pv_fold0_predictions.csv"
DETECTIONS = "pv_fold0_detections.parquet"
DET_FREEZE = "pv_fold0_taskb_freeze.json"
WITHHELD = "withheld"
EVAL_TABLE = "pv_fold0_eval_table.parquet"  # written right after load_eval (reading (10))
TASKB_TARGETS = "pv_fold0_taskb_targets.parquet"
EVAL_CUES = "pv_fold0_eval_cues.parquet"
MONTHLY = "pv_fold0_monthly.npz"
SCORED_ARTEFACTS = (EVAL_TABLE, TASKB_TARGETS, PREDICTIONS, MONTHLY, EVAL_CUES)

QT_REAL = ("detected (model output from imagery); PV track fold-0 test, one-shot (17.5); spatial guard only (DLA2)")
QT_DRY = ("detected; DRY RUN (rehearsal): development fold 4 standing in for fold 0, models trained on folds 1 to 3, "
          "ai_v3 labels standing in for the author's; software check, not a result")


class Refused(RuntimeError):
    """The run refuses to start (logged as `refused`)."""


class StopRule(RuntimeError):
    """An integrity stop rule fired during the run (logged as `stopped`)."""


# --------------------------------------------------------------------------------------------- helpers

round_half_up, median_epoch, sha256_file, code_commit = (d8f.round_half_up, d8f.median_epoch, d8f.sha256_file,
                                                         d8f.code_commit)
CODE_FILES = ("dl/pv_fold0.py", "dl/pv.py", "dl/pv_lead_diag.py", "dl/d8r_fold0.py", "dl/d8r.py", "dl/train.py",
              "dl/model.py", "dl/data.py", "dl/pretrain.py", "dl/d6b.py", "dl/d9.py", "dl/shortcut.py",
              "dl/guards.py", "data/pv_labels.py", "models/targets.py", "models/label_sources.py",
              "timeline/npmle.py", "timeline/leadtime.py")


def code_hashes() -> dict:
    src = paths.REPO_ROOT / "src" / "bo"
    return {f: sha256_file(src / f) for f in CODE_FILES if (src / f).exists()}


def governing_rows(text: str | None = None) -> list[str]:
    text = pv.PLAN.read_text() if text is None else text
    return [m.group(0) for m in GOVERNING_ROWS.finditer(text)]


def governing_shas(text: str | None = None) -> list[str]:
    return [hashlib.sha256(r.encode()).hexdigest() for r in governing_rows(text)]


def governing_sha(text: str | None = None) -> str:
    """One hash over the pinned governing rows (recorded in the model freeze and the meta)."""
    return hashlib.sha256("\n".join(governing_shas(text)).encode()).hexdigest()


def check_pins(where: str = "start", text: str | None = None) -> dict:
    """Protocol 5.3 and the governing Section 13 rows: refuse on any hash that differs from the pinned ones."""
    h = sha256_file(PROTOCOL)
    if h != PROTOCOL_SHA_PINNED:
        raise Refused(f"docs/dl_eval_protocol.md hash {h[:12]} differs from the pinned {PROTOCOL_SHA_PINNED[:12]} "
                      f"({where}); log a deviation and re-pin before any fold-0 run")
    got = governing_shas(text)
    if got != list(GOVERNING_ROWS_PINNED):
        changed = len(set(got) ^ set(GOVERNING_ROWS_PINNED))
        raise Refused(f"the Section 13 rows that govern the PV fold-0 run changed ({len(got)} rows found, "
                      f"{len(GOVERNING_ROWS_PINNED)} pinned, {changed} hashes differ; {where}); log a deviation and "
                      "re-pin before any fold-0 run")
    return {"protocol_sha256": h, "governing_rows_sha256": governing_sha(text), "governing_rows_n": len(got)}


def label_store_sha(sample: bool = True) -> str:
    """Hash of the label inputs of the PV fold-0 run: the label store, the frozen target tables, the block table and
    (if drawn) the fold-0 sample."""
    files = [paths.LABELS / "labels.csv", pv.TARGETS_FILE, pv.TASKB_TARGETS_FILE,
             paths.PROCESSED / "splits" / "blocks_v1.parquet"] + ([pv.FOLD0_SAMPLE] if sample else [])
    h = hashlib.sha256()
    for p in files:
        h.update(p.name.encode())
        h.update((sha256_file(p) if p.exists() else "missing").encode())
    return h.hexdigest()


# ----------------------------------------------------------------------------------------------- run log


def read_log(log: Path = LOG) -> pd.DataFrame:
    return d8f.read_log(log)


def pv_rows(log: Path = LOG) -> pd.DataFrame:
    df = read_log(log)
    return df[df["attempt_id"].str.startswith(ATTEMPT_PREFIX)]


def blocking_rows(log: Path = LOG) -> pd.DataFrame:
    """PV rows that make a new real attempt a repeat. `refused` and `rehearsal` rows do not block; a `recovery` row
    (allowed only before any fold-0 scoring) releases the rows before it (protocol 5.3, as D8r)."""
    rows = pv_rows(log)
    rows = rows[~rows["event"].isin(NON_BLOCKING)]
    if (rows["event"] == "fold0_scoring").any():
        return rows
    rec = np.flatnonzero((rows["event"] == "recovery").to_numpy())
    if len(rec):
        rows = rows.iloc[rec[-1] + 1:]
    return rows


def append_log(event: str, attempt_id: str, note: str, log: Path = LOG, freeze_sha: str = "") -> None:
    if event not in EVENTS:
        raise ValueError(f"unknown log event {event!r}")
    read_log(log)  # validates the header
    row = {"timestamp_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "attempt_id": attempt_id,
           "event": event, "protocol_sha256": sha256_file(PROTOCOL), "freeze_sha256": freeze_sha,
           "label_store_sha256": label_store_sha(), "code_commit": code_commit(), "note": note}
    log.parent.mkdir(parents=True, exist_ok=True)
    new = not log.exists()
    with open(log, "a", newline="") as fh:  # append-only (protocol 5.3)
        w = csv.DictWriter(fh, fieldnames=list(LOG_COLUMNS))
        if new:
            w.writeheader()
        w.writerow(row)
        fh.flush()
        os.fsync(fh.fileno())


# --------------------------------------------------------------------------------------------- modes


@dataclass
class RunConfig:
    """Frozen 17.5 configuration. Only the dry run may reduce it (`quick_config`)."""

    seeds_sc: tuple = SEEDS_SC
    seeds_pt: tuple = SEEDS_PT
    seeds_gb: tuple = SEEDS_GB
    tcfg_overrides: dict = field(default_factory=dict)
    pretrain_epochs: int | None = None  # None: POOL_PRETRAIN.epochs (20)
    n_boot: int = pv.N_BOOT
    n_boot_primary: int = pv.N_BOOT_PRIMARY
    mc_repeats: int = pv.MC_REPEATS
    n_boot_lead: int = pv.N_BOOT

    def is_frozen(self) -> bool:
        return self == RunConfig()


def quick_config() -> RunConfig:
    """Reduced dry-run configuration (software check and timing only)."""
    return RunConfig(seeds_sc=(20,), seeds_pt=(20,), seeds_gb=(20,),
                     tcfg_overrides={"max_epochs": 3, "min_epochs": 1, "patience": 1}, pretrain_epochs=2,
                     n_boot=200, n_boot_primary=400, mc_repeats=2, n_boot_lead=100)


@dataclass
class Mode:
    dry: bool
    out: Path
    private: Path
    ckpt: Path
    log: Path
    train_folds: tuple
    eval_fold: int
    qt: str
    shared_log: Path | None = None  # dry run: rehearsal rows also go to the shared log (protocol 5.3, review F-m6)


def real_mode() -> Mode:
    return Mode(False, REAL_OUT, REAL_PRIVATE, REAL_CKPT, LOG, TRAIN_FOLDS, TEST_FOLD, QT_REAL)


def dry_mode(out_dir: Path, shared_log: Path | None = None) -> Mode:
    out_dir = Path(out_dir)
    return Mode(True, out_dir, out_dir / "private", out_dir / "checkpoints", out_dir / "fold0_runs.csv",
                DRY_TRAIN_FOLDS, DRY_STANDIN_FOLD, QT_DRY, shared_log)


def assert_may_read(mode: Mode, fold: int) -> None:
    """Fold-0 guard: the dry run never reads fold 0; the real run reads only fold 0 as its evaluation fold."""
    if mode.dry and int(fold) == TEST_FOLD:
        raise LeakageError("dry run: fold 0 must never be read")
    if int(fold) != mode.eval_fold:
        raise LeakageError(f"evaluation reads fold {mode.eval_fold} only, not fold {fold}")


def _event(mode: Mode, event: str, attempt: str, note: str, freeze_sha: str = "") -> None:
    if mode.dry:
        append_log("rehearsal", attempt, f"{event}: {note}", mode.log, freeze_sha)
        if mode.shared_log is not None and event in ("started", "completed", "stopped", "failed", "refused"):
            append_log("rehearsal", attempt, f"dry run on stand-in fold {mode.eval_fold}, {event}: {note}"[:500],
                       mode.shared_log, freeze_sha)
    else:
        append_log(event, attempt, note, mode.log, freeze_sha)


def stages(mode: Mode) -> pd.DataFrame:
    rows = pv_rows(mode.log).copy()
    if mode.dry:
        rows = rows[rows["event"] == "rehearsal"]
        rows["stage"] = rows["note"].str.split(":").str[0]
    else:
        rows["stage"] = rows["event"]
    return rows


def real_artefacts(mode: Mode) -> list[str]:
    """Outputs that exist only after a fold-0 run started (the requirements table is not one)."""
    found = [p for p in sorted(mode.out.glob(f"{OUT_PREFIX}_*")) if p.name != REQUIREMENTS_FILE]
    found += [p for p in (mode.private / PREDICTIONS, mode.private / DETECTIONS) if p.exists()]
    freezes = sorted(mode.ckpt.glob("model_freeze*.json"))
    if freezes and not (stages(mode)["stage"] == "recovery").any():
        found += freezes
    return [str(p) for p in found]


# ------------------------------------------------------------------------------------- fold-0 sample manifest


def write_sample_manifest(author_go: bool = False) -> dict:
    """Record the drawn fold-0 PV1 sample and its fetched shards (file existence and content hashes; no imagery
    value is interpreted). Needs the author's go; written once."""
    if not author_go:
        raise Refused("the fold-0 sample manifest is written only under the author's fold-0 go (--author-go)")
    pv.check_freeze(require_manifest=True)
    if SAMPLE_MANIFEST.exists():
        return json.loads(SAMPLE_MANIFEST.read_text())
    if not pv.FOLD0_SAMPLE.exists():
        raise Refused("no fold-0 sample: `python -m bo.dl.pv fold0-sample --author-go` first, then the fetch")
    s = pd.read_parquet(pv.FOLD0_SAMPLE, columns=["id"])
    shards = {}
    for i in s["id"].astype(str):
        p = pv.shard_path({"source": "pv_ee", "pv_id": pv_pool_id(i)})
        shards[i] = sha256_file(p) if p.exists() else None
    missing = sorted(k for k, v in shards.items() if v is None)
    rec = {"sample_sha256": sha256_file(pv.FOLD0_SAMPLE), "n_sites": len(shards), "n_missing": len(missing),
           "missing": missing, "shards_sha256": shards, "freeze_sha256": pv.file_sha(pv.FREEZE),
           "written_utc": dt.datetime.now(dt.UTC).isoformat()}
    if missing:
        raise Refused(f"{len(missing)} of {len(shards)} fold-0 sample sites have no shard; fetch them first "
                      "(no manifest written)")
    SAMPLE_MANIFEST.write_text(json.dumps(rec, indent=1))
    return rec


def pv_pool_id(site_id: str) -> str:
    from bo.dl.pv_ee import pool_id

    return pool_id(site_id)


def check_sample_manifest() -> dict:
    """Refuse unless the fold-0 sample is drawn, its manifest matches it, and every shard is present unchanged."""
    if not pv.FOLD0_SAMPLE.exists():
        raise Refused("the secondary fold-0 PV1 sample is not drawn (python -m bo.dl.pv fold0-sample --author-go)")
    if not SAMPLE_MANIFEST.exists():
        raise Refused("no fold-0 sample manifest: run `python -m bo.dl.pv_fold0 manifest --author-go` after the fetch")
    m = json.loads(SAMPLE_MANIFEST.read_text())
    if m["sample_sha256"] != sha256_file(pv.FOLD0_SAMPLE):
        raise Refused("the fold-0 sample changed after its manifest was written")
    if m["freeze_sha256"] != pv.file_sha(pv.FREEZE):
        raise Refused("the fold-0 sample manifest was written under another PV freeze record")
    bad = []
    for i, sha in m["shards_sha256"].items():
        p = pv.shard_path({"source": "pv_ee", "pv_id": pv_pool_id(i)})
        if sha is None or not p.exists() or sha256_file(p) != sha:
            bad.append(i)
    if bad:
        raise Refused(f"{len(bad)} fold-0 sample shards missing or changed since the manifest")
    return {"n_sites": m["n_sites"], "sample_sha256": m["sample_sha256"]}


# ------------------------------------------------------------------------------------------ id-only counts


def fold0_queue_ids() -> list[str]:
    b = pd.read_parquet(paths.PROCESSED / "splits" / "blocks_v1.parquet", columns=["queue_id", "fold"])
    return sorted(b.loc[b["fold"].astype(int) == TEST_FOLD, "queue_id"].astype(str))


def author_pass1_ids(directory: Path | None = None) -> tuple[set[str], list[str]]:
    """Queue ids with a first pass-1 author label, and the author ids. Reads only key columns of the label store
    (record type, item, labeller, relabel flag, source); no answer column is read."""
    from bo.labelling.labels import read_aliases

    directory = directory or paths.LABELS
    p = directory / "labels.csv"
    if not p.exists():
        return set(), []
    cols = ["record_type", "queue_id", "labeller_id", "is_relabel", "label_source"]
    head = pd.read_csv(p, nrows=0).columns
    df = pd.read_csv(p, usecols=[c for c in cols if c in head], dtype=str, keep_default_na=False)
    src = df["label_source"].replace("", "author") if "label_source" in df else pd.Series("author", index=df.index)
    lab = df["labeller_id"].replace(read_aliases(directory))
    rel = df["is_relabel"].str.lower().eq("true") if "is_relabel" in df else pd.Series(False, index=df.index)
    keep = df["record_type"].eq("label") & ~rel & src.eq("author")
    return set(df.loc[keep, "queue_id"].astype(str)), sorted(set(lab[keep]))


def draw_cell_counts(cand: pd.DataFrame, block_fold: dict, dev_xy: np.ndarray,
                     min_dist_m: float = pv.FOLD0_MIN_DIST_M, sizes: dict | None = None) -> pd.DataFrame:
    """Per draw cell of `pv.draw_fold0_sample`: eligible candidates and min(eligible, quota), with the same
    eligibility rules (block recomputed from x, y must be a fold-0 block; `in_fold0_block`; `min_dist_m` from every
    development site). Counts only; nothing is drawn."""
    from scipy.spatial import cKDTree

    from bo.dl.pool_ee import block_ids

    sizes = pv.FOLD0_SIZES if sizes is None else sizes
    xy = cand[["x", "y"]].to_numpy(float)
    keep = pd.Series(block_ids(xy[:, 0], xy[:, 1])).map(lambda b: block_fold.get(str(b))).eq(0).to_numpy().copy()
    if "in_fold0_block" in cand:
        keep &= cand["in_fold0_block"].astype(bool).to_numpy()
    if len(dev_xy):
        keep &= cKDTree(np.asarray(dev_xy, float)).query(xy)[0] >= min_dist_m
    c = cand[keep]
    rows = []
    for (cls, cap), n in sizes.items():
        g = c[(c.label_class == cls) & (c.cap_class.eq(cap) if cap is not None else True)]
        rows.append({"label_class": cls, "cap_class": cap or "any", "quota": n, "n_eligible": len(g),
                     "n_to_draw": min(n, len(g))})
    return pd.DataFrame(rows)


def secondary_draw_counts() -> pd.DataFrame:
    """Size of the 17.5 secondary sample per draw cell from the frozen candidate list (sampling frame: class,
    capacity class, coordinates and the block flag only), without drawing it."""
    from bo.data.pv_labels import HELD_OUT
    from bo.dl.pool_ee import to_3035

    c = pd.read_parquet(HELD_OUT, columns=["id", "label_class", "cap_class", "lon", "lat", "in_fold0_block"])
    x, y = to_3035(c.lon, c.lat)
    s = pd.read_parquet(pv.FOLDS_FILE, columns=["x", "y"])  # every listed development site, as `pv.fold0_sample`
    return draw_cell_counts(c.assign(x=x, y=y), pv._block_fold_table(), s[["x", "y"]].to_numpy(float))


def eecu_rates() -> dict:
    """EECU-h per fetched site: from results/dl/pv2_fetch_summary.csv (task-logged EECU-h over sites fetched) and
    from the quota log by stage (logged estimates over distinct sites), both observed."""
    s = pd.read_csv(pv.OUT_DIR / "pv2_fetch_summary.csv")
    tot = s[s.dimension == "total"].iloc[0]
    out = {"summary_eecu_h": float(tot.eecu_h_task_logged), "summary_n_fetched": int(tot.n_fetched),
           "summary_n_left_for_january": int(tot.n_left_for_january)}
    q = paths.RESULTS / "imagery" / "quota_log.csv"
    if q.exists():
        d = pd.read_csv(q, usecols=["stage", "note", "eecu_seconds"])
        d = d[d.stage.astype(str).str.startswith("dl_pv_ee")]
        site = d.note.astype(str).str.extract(r"(pv_\S+)")[0]
        n = int(site.groupby(d.stage).nunique().sum())
        h = float(d.eecu_seconds.sum()) / 3600.0
        out.update({"rate_quota_log": h / n if n else float("nan"), "quota_log_eecu_h": h, "quota_log_sites": n})
    return out


def requirements(write: bool = True) -> pd.DataFrame:
    """What the real run needs, without reading fold-0 label contents or imagery values: author pass-1 label
    coverage of the fold-0 queue items (id join only), fold-0 queue sites with imagery (id columns of the D4 cache and
    the PV manifest), and the fold-0 PV1 sample still to fetch with an EECU-h estimate."""
    from bo.dl.data import CACHE_DIR, CacheConfig

    ids = fold0_queue_ids()
    lab_ids, authors = author_pass1_ids()
    with np.load(CACHE_DIR / f"{CacheConfig().name}.npz") as z:
        cache_ids = set(z["queue_id"].astype(str))
    man_ids = set(json.loads(pv.MANIFEST.read_text())["pv_ids"])
    zarr_dir = paths.CHIPS / "ee_r1"
    q = "observed (ids and file existence only; no label answer, no imagery value)"
    rows = [
        {"item": "fold0_queue_sites", "value": len(ids), "quantity_type": q},
        {"item": "fold0_queue_sites_with_author_pass1_label", "value": len(set(ids) & lab_ids), "quantity_type": q,
         "note": f"author labeller ids: {';'.join(authors)}; first pass-1 rows, relabels excluded"},
        {"item": "fold0_queue_sites_without_author_pass1_label", "value": len(set(ids) - lab_ids), "quantity_type": q},
        {"item": "fold0_queue_sites_in_d4_cache", "value": len(set(ids) & cache_ids), "quantity_type": q,
         "note": "PV-track queue imagery is the D4 cache (bo.dl.pv.load_arrays); the cache is read by id only"},
        {"item": "fold0_queue_sites_in_pv_manifest", "value": len(set(ids) & man_ids), "quantity_type": q,
         "note": "the PV manifest holds development sites only, by construction"},
        {"item": "fold0_queue_sites_with_chip_store", "value": sum((zarr_dir / f"{i}.zarr").exists() for i in ids),
         "quantity_type": q, "note": "acquisition cues of GB-cues come from the chip store attributes"},
    ]
    sample_drawn = pv.FOLD0_SAMPLE.exists()
    if sample_drawn:
        s = pd.read_parquet(pv.FOLD0_SAMPLE, columns=["id"])["id"].astype(str)
        have = sum(pv.shard_path({"source": "pv_ee", "pv_id": pv_pool_id(i)}).exists() for i in s)
        n_need, n_total = len(s) - have, len(s)
        rows.append({"item": "secondary_sample_drawn_sites", "value": n_total, "quantity_type": q})
        rows.append({"item": "secondary_sample_sites_with_shard", "value": have, "quantity_type": q})
    else:
        cells = secondary_draw_counts()
        for _, r in cells.iterrows():
            rows.append({"item": f"secondary_sample_cell_{r.label_class}_{r.cap_class}", "value": int(r.n_to_draw),
                         "quantity_type": "observed (sampling-frame composition of the frozen candidate list: "
                                          "class, capacity class, position; sample not drawn)",
                         "note": f"quota {r.quota}, eligible {r.n_eligible}"})
        n_total = int(cells.n_to_draw.sum())
        n_need = n_total
        rows.append({"item": "secondary_sample_sites_to_draw", "value": n_total, "quantity_type": q,
                     "note": "not drawn yet (needs fold0-sample --author-go); counted with the 17.5 rules"})
    rows.append({"item": "secondary_sample_sites_to_fetch", "value": n_need, "quantity_type": q})
    rate = eecu_rates()
    r_site = rate.get("rate_quota_log", float("nan"))
    n_jan = rate["summary_n_left_for_january"]
    rows += [
        {"item": "eecu_h_per_site_quota_log", "value": round(r_site, 4),
         "quantity_type": "observed (results/imagery/quota_log.csv, stages dl_pv_ee*, logged estimates)",
         "note": (f"{rate.get('quota_log_eecu_h', float('nan')):.2f} EECU-h over {rate.get('quota_log_sites', 0)} "
                  f"distinct sites; the {rate['summary_eecu_h']} EECU-h of pv2_fetch_summary.csv cover the main "
                  "stage only, so dividing them by all fetched sites is not a rate (review F-m7)")},
        {"item": "eecu_h_estimate_secondary_fetch", "value": round(n_need * r_site, 2),
         "quantity_type": "modelled (sites to fetch x the per-site rate)",
         "note": "Earth Engine free quota; fetch only under the author's fold-0 go (17.5)"},
        {"item": "pv2_sites_left_for_january", "value": n_jan,
         "quantity_type": "observed (results/dl/pv2_fetch_summary.csv, n_left_for_january)",
         "note": "competing January demand (PV2 development fetch)"},
        {"item": "eecu_h_estimate_pv2_left_for_january", "value": round(n_jan * r_site, 2),
         "quantity_type": "modelled (sites left x the per-site rate)"},
        {"item": "eecu_h_estimate_january_total", "value": round((n_need + n_jan) * r_site, 2),
         "quantity_type": "modelled (secondary fetch plus PV2 sites left)",
         "note": "before the planned context-matched negatives (DV-PV1 (e)), which are not counted"},
    ]
    out = pd.DataFrame(rows)
    if write:
        out.to_csv(REAL_OUT / REQUIREMENTS_FILE, index=False)
    return out


# ------------------------------------------------------------------------------------------------ check


def check(log: Path = LOG) -> dict:
    """Freeze, pins, one-shot state and the plan. Reads no fold-0 label, imagery or registry date."""
    rec = pv.check_freeze(require_manifest=True)
    pins = check_pins("check")
    blocking = blocking_rows(log)
    try:
        sm = check_sample_manifest()
        sample_ok, sample_note = True, sm
    except Refused as e:
        sample_ok, sample_note = False, str(e)
    man = json.loads(pv.MANIFEST.read_text())["pv_ids"]
    t = pv.frozen_targets()
    t = t[t.pv_id.isin(set(man))]
    lab_ids, _ = author_pass1_ids()
    ids = fold0_queue_ids()
    cfg = RunConfig()
    return {"section17_sha256": rec["section_sha256"], "freeze_ok": True, **pins,
            "pv_rows_in_log": len(pv_rows(log)), "blocking_pv_rows": len(blocking), "one_shot_ok": blocking.empty,
            "secondary_sample_ready": sample_ok, "secondary_sample_note": sample_note,
            "fold0_queue_sites": len(ids), "fold0_queue_sites_with_author_label": len(set(ids) & lab_ids),
            "training_task_a_sites": int(t.target.notna().sum()), "training_manifest_sites": len(t),
            "training_sites_per_fold": t[t.target.notna()].groupby("fold").size().astype(int).to_dict(),
            "plan": {"sc_runs": list(cfg.seeds_sc), "pt_runs": list(cfg.seeds_pt), "gb_runs": list(cfg.seeds_gb),
                     "transformer_fits": (len(cfg.seeds_sc) + len(cfg.seeds_pt)) * (len(TRAIN_FOLDS) + 1),
                     "pretraining": "one encoder, all PV-track imagery of folds 1 to 4, 20 epochs, clip 6",
                     "bootstrap": f"50 km fold-0 blocks, B = {cfg.n_boot}; primary contrast B = {cfg.n_boot_primary}"
                                  f", MCSE from {cfg.mc_repeats} repeats; lead B = {cfg.n_boot_lead}"}}


# ------------------------------------------------------------------------------------------- training data


def load_training(mode: Mode):
    """x, mask, table (manifest rows of the training folds: pv_id, source, fold, block_id, x, y, target, label_rule),
    months. Development folds only (`pv.load_arrays`)."""
    man = json.loads(pv.MANIFEST.read_text())["pv_ids"]
    s = pv.load_folds().set_index("pv_id")
    ids = [i for i in man if i in s.index and int(s.at[i, "fold"]) in mode.train_folds]
    x, mask, table, months = pv.load_arrays(ids)
    if str(months[pv.MONTHS_INDEX_T0]) != pv.T0 or str(months[0]) != pv.SERIES_START \
            or str(months[-1]) != pv.SERIES_END:
        raise ValueError("month axis differs from the pre-registered series")
    return x, mask, table, months


def training_frames(table: pd.DataFrame, mode: Mode) -> tuple[np.ndarray, np.ndarray]:
    pv.assert_dev_only(table)
    if set(table["fold"].astype(int)) - set(mode.train_folds) or mode.eval_fold in set(table["fold"].astype(int)):
        raise LeakageError("training rows outside the training folds")
    pv.site_frame(table.assign(target=table["target"].fillna(-1)))
    return table["target"].fillna(-1).astype(int).to_numpy(), table["fold"].astype(int).to_numpy()


# ------------------------------------------------------------------------------------------- training


def _tcfg(r: int, cfg: RunConfig):
    from bo.dl.train import TrainConfig

    return TrainConfig(seed=paths.SEED + r, **cfg.tcfg_overrides)


def train_transformer(x, mask, y, folds, train_idx, train_folds, r, cfg: RunConfig, mcfg, device, init_state=None,
                      stats=None, clip=None):
    """17.5: one early-stopping fit per training fold (stopping fold j, training the others), then a refit on all
    training folds for the median of the best epochs, rounded half up."""
    from bo.dl.train import _fit

    train_idx = np.asarray(train_idx)
    if (y[train_idx] < 0).any() or np.isin(folds[train_idx], [TEST_FOLD]).any():
        raise LeakageError("unlabelled or fold-0 rows in a transformer fit")
    tcfg = _tcfg(r, cfg)
    best, ran, rows = [], [], []
    for j in train_folds:
        in_tr, in_va = train_idx[folds[train_idx] != j], train_idx[folds[train_idx] == j]
        st = stats if stats is not None else pv.channel_stats_chunked(x, mask, in_tr)
        _, _, _, ep, h = _fit(x, mask, y, in_tr, in_va, mcfg, tcfg, device, init_state=init_state, stats=st,
                              clip=clip)
        best.append(int(ep))
        ran.append(len(h))
        rows.append(len(in_tr))
        pv.release_device_memory()
    n_ep = median_epoch(best)
    st = stats if stats is not None else pv.channel_stats_chunked(x, mask, train_idx)
    model, mean, std, _, hist = _fit(x, mask, y, train_idx, None, mcfg, tcfg, device, n_epochs=n_ep,
                                     init_state=init_state, stats=st, clip=clip)
    return model, mean, std, {"es_best_epochs": best, "es_epochs_run": ran, "es_train_rows": rows,
                              "refit_epochs": n_ep, "refit_n_epochs_run": len(hist), "train_config": asdict(tcfg)}


def pretrain_encoder(x, mask, idx, mcfg, cfg: RunConfig, device):
    from bo.dl.d6b import POOL_PRETRAIN
    from bo.dl.pretrain import encoder_state, pretrain

    pcfg = replace(POOL_PRETRAIN, clip=pv.CLIP_PT)
    if cfg.pretrain_epochs is not None:
        pcfg = replace(pcfg, epochs=cfg.pretrain_epochs)
    stats = pv.channel_stats_chunked(x, mask, idx)
    model, mean, std, hist = pretrain(x, mask, idx, mcfg, pcfg, device, stats=stats)
    state = {a: b for a, b in encoder_state(model).items() if not a.startswith("head.")}
    del model
    pv.release_device_memory()
    return state, (mean, std), {"pretrain_config": asdict(pcfg), "n_sites": len(idx), "history": hist}


def gb_feature_sets(x, mask, table, months) -> dict:
    from bo.dl.shortcut import mask_features
    from bo.dl.train import gb_features

    feats = {"gbt": gb_features(x, mask, months), "gb_mask": mask_features(mask, months),
             "gb_cues": pv.source_cues(table, mask, months, acquisition_cues(table))}
    for f in feats.values():
        pv.assert_model_inputs(f.columns)
    return feats


def acquisition_cues(table: pd.DataFrame) -> pd.DataFrame:
    return pv.acquisition_cues(table)


def train_gb(feats: pd.DataFrame, y, folds, train_idx, eval_fold: int, r: int):
    from bo.dl import d8r

    gi, recs = pv.tune_gb(feats, y, folds, train_idx, eval_fold, paths.SEED + r)
    params = d8r.grid()[gi]
    if any(int(t["outer_fold"]) != eval_fold for t in recs):
        raise LeakageError("a GB tuning record names another outer fold")
    tuned_folds = sorted(set(folds[train_idx].tolist()))
    if eval_fold in tuned_folds or TEST_FOLD in tuned_folds:
        raise LeakageError("a GB tuning record names the evaluation fold or fold 0")
    clf = d8r.make_gbp(params, paths.SEED + r).fit(feats.iloc[train_idx], y[train_idx])
    return clf, {"chosen_grid_index": gi, "chosen_params": params, "inner_folds": tuned_folds,
                 "tuning": recs}


def train_source_probe(cues: pd.DataFrame, is_ee: np.ndarray, rows: np.ndarray, seed: int):
    from bo.dl.d8r import grid, make_gbp

    if len(set(is_ee[rows].tolist())) < 2:
        return None
    return make_gbp(grid()[0], seed).fit(cues.iloc[rows], is_ee[rows].astype(int))


# --------------------------------------------------------------------------------------------- evaluation data


@dataclass
class EvalSet:
    x: np.ndarray
    mask: np.ndarray
    table: pd.DataFrame  # one row per evaluation site (see `build_eval_table`)
    taskb_targets: pd.DataFrame  # pv_id, event, a, b (pass-1 PV events of the evaluation labeller)
    extra: dict = field(default_factory=dict)


def eval_queue_frame(mode: Mode) -> pd.DataFrame:
    """Identity rows of the evaluation fold's queue sites (no imagery, no label answer, no registry date)."""
    from bo.dl.data import site_table

    assert_may_read(mode, mode.eval_fold)
    t = site_table()
    t = t[t["fold"] == mode.eval_fold].reset_index(drop=True)
    want = "test" if mode.eval_fold == TEST_FOLD else "development"
    if not (t["role"] == want).all():
        raise LeakageError(f"evaluation fold rows with a role other than {want!r}")
    q = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1.parquet",
                        columns=["queue_id", "lon", "lat", "osm_category"])
    st = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1_strata.parquet",
                         columns=["queue_id", "site_id", "reg_status"])
    return t.merge(q, on="queue_id", how="left", validate="1:1").merge(st, on="queue_id", how="left", validate="1:1")


def load_queue_arrays(mode: Mode, ids: list[str], months_expected: np.ndarray):
    """The evaluation fold's queue imagery from the D4 cache (as `bo.dl.d8r_fold0.load_fold0`)."""
    from bo.dl.data import CACHE_DIR, CacheConfig

    assert_may_read(mode, mode.eval_fold)
    with np.load(CACHE_DIR / f"{CacheConfig().name}.npz") as z:
        qid = z["queue_id"].astype(str)
        months = z["months"].astype(str)
        keep = np.flatnonzero(np.isin(qid, list(ids)))
        x, m = z["x"][keep], z["mask"][keep]
    if not np.array_equal(months, months_expected):
        raise AssertionError("evaluation month axis differs from the training months")
    return x, m, list(qid[keep])


def read_fold0_sample(mode: Mode) -> pd.DataFrame:
    """The drawn fold-0 PV1 sample (real run only)."""
    if mode.dry:
        raise LeakageError("dry run: the fold-0 sample must never be read")
    return pd.read_parquet(pv.FOLD0_SAMPLE)


def standin_sample(mode: Mode) -> pd.DataFrame:
    """Dry run: the stand-in fold's PV1 manifest rows in the layout of the fold-0 sample."""
    from bo.dl import pv_ee

    fl = pd.read_parquet(pv_ee.FETCH_LIST)
    s = pv.load_folds().set_index("pv_id")
    man = set(json.loads(pv.MANIFEST.read_text())["pv_ids"])
    fl["pv_id"] = fl.site_id.map(pv_pool_id)
    fl = fl[fl.pv_id.isin(man) & fl.pv_id.isin(s.index)]
    fl = fl[fl.pv_id.map(lambda i: int(s.at[i, "fold"])) == mode.eval_fold]
    return fl.rename(columns={"site_id": "id"}).drop(columns=["pv_id"]).reset_index(drop=True)


def load_sample_arrays(mode: Mode, sample: pd.DataFrame, months: np.ndarray):
    assert_may_read(mode, mode.eval_fold)
    n = len(sample)
    x = np.empty((n, len(months), len(pv.CHANNELS), 32, 32), np.float16)
    m = np.empty((n, len(months), 2, 32, 32), np.uint8)
    for i, sid in enumerate(sample["id"].astype(str)):
        pid = pv_pool_id(sid)
        with np.load(pv.shard_path({"source": "pv_ee", "pv_id": pid})) as z:
            x[i], m[i] = pv.check_shard(z, months, pid)
    return x, m


def author_labels(ids: list[str], directory: Path | None = None) -> pd.DataFrame:
    """The author's first pass-1 labels (Sentinel only) of the given fold-0 queue items (real run only)."""
    from bo.dl.d9 import exposed_ids
    from bo.models.label_sources import author_id
    from bo.models.targets import primary_labels

    directory = directory or paths.LABELS
    aid = author_id(directory)
    lab = primary_labels(directory, aid, track="A", label_pass="pre_dop")
    lab = lab[lab["site_id"].astype(str).isin(set(ids))].rename(columns={"site_id": "queue_id"}).reset_index(drop=True)
    exp = lab["registry_date_exposed"].eq(True) | lab["queue_id"].astype(str).isin(exposed_ids())
    lab["excluded"] = exp | lab["coord_coarse"].eq(True)
    return lab


def eval_labels(mode: Mode, ids: list[str]) -> pd.DataFrame:
    """Evaluation labels: the author's pass 1 on fold 0; in the dry run ai_v3 on the stand-in fold (the
    `bo.models.label_sources.assemble(rehearsal=True)` convention)."""
    if mode.dry:
        from bo.dl.d9 import LABELLER, dev_labels

        lab = dev_labels(LABELLER)
        return lab[lab["queue_id"].astype(str).isin(set(ids))].reset_index(drop=True)
    return author_labels(ids)


def taskb_targets_from(lab: pd.DataFrame) -> pd.DataFrame:
    """17.4 step-1 targets from pass-1 labels: PV present, not co-located, not excluded, bracket after T0 and inside
    the series (the rule of `pv.taskb_targets`, with the labels passed in)."""
    from bo.labelling.schema import active_techs, month_index
    from bo.models.targets import level_onsets

    t0, end = month_index(pv.T0), month_index(pv.SERIES_END)
    rows = []
    for _, r in lab[~lab["excluded"].astype(bool)].iterrows():
        act = active_techs(str(r["site_class"]), str(r.get("colocated", "") or "none"))
        if "pv" not in act or len(act) > 1:
            continue
        on = level_onsets(r, "pv", "unknown")
        for ev, (a, b) in (("struct", on[1]), ("complete", on[2])):
            if np.isfinite(a) and np.isfinite(b) and a > t0 and b <= end:
                rows.append({"pv_id": r["queue_id"], "event": ev, "a": float(a), "b": float(b)})
    return pd.DataFrame(rows, columns=["pv_id", "event", "a", "b"])


def queue_targets(frame: pd.DataFrame, lab: pd.DataFrame, months_axis: np.ndarray) -> pd.DataFrame:
    """17.1 Task A target and sensitivities of queue rows from the given labels (`pv.queue_visibility_labels`)."""
    strata = frame[["queue_id", "technology", "reg_status", "reg_colocated"]]
    a = pv.queue_visibility_labels(strata, lab, months_axis)
    b = pv.queue_visibility_labels(strata, lab, months_axis, pure=True)
    c = pv.queue_visibility_labels(strata, lab, months_axis, registry_decides=True)
    return a.assign(target_pure=b["target"].to_numpy(), target_label_conflict_flip=c["target"].to_numpy())


def build_eval_table(qframe: pd.DataFrame, qtargets: pd.DataFrame, sample: pd.DataFrame,
                     osm_ids: set, eval_fold: int) -> pd.DataFrame:
    """One row per evaluation site: keys, population, coordinates, strata, targets and lead flags. Registry identity
    and status enter as filters and strata only (17.1); no registry date."""
    from bo.dl.pool_ee import block_ids, to_3035

    qx, qy = to_3035(qframe.lon, qframe.lat)
    cat = qframe.stratum.where(qframe.osm_category.isna(), qframe.stratum + "|" + qframe.osm_category.astype(str))
    q = pd.DataFrame({"pv_id": qframe.queue_id.astype(str), "population": POP_PRIMARY, "source": "queue",
                      "fold": qframe.fold.astype(int), "block_id": qframe.block_id.astype(str), "x": qx, "y": qy,
                      "lon": qframe.lon, "lat": qframe.lat, "cap_class": qframe.reg_size_class,
                      "category": cat, "registry_ref": qframe.site_id, "queue_technology": qframe.technology})
    q = q.merge(qtargets, on="pv_id", how="left", validate="1:1")
    q["reg_osm_positive"] = q.registry_ref.isin(osm_ids) & q.queue_technology.eq("ground_pv")
    q["registry_sampled"] = q.queue_technology.eq("ground_pv") & q.registry_ref.notna()
    q["selected_operational"] = False
    sx, sy = to_3035(sample.lon, sample.lat)
    lab = pv.pv1_labels(sample.rename(columns={"id": "site_id"}))
    scat = sample.label_class.astype(str).where(sample.osm_category.isna(),
                                                sample.label_class.astype(str) + "|" + sample.osm_category.astype(str))
    s = pd.DataFrame({"pv_id": lab.pv_id, "population": POP_SECONDARY, "source": "pv_ee", "fold": eval_fold,
                      "block_id": block_ids(sx, sy), "x": sx, "y": sy, "lon": sample.lon.to_numpy(),
                      "lat": sample.lat.to_numpy(), "cap_class": sample.cap_class.to_numpy(),
                      "category": scat.to_numpy(), "registry_ref": sample.id.astype(str).to_numpy(),
                      "queue_technology": None, "target": lab.target.to_numpy(), "label_rule": lab.label_rule.to_numpy(),
                      "label_state": ""})
    s["target_pure"] = s["target"]
    s["target_label_conflict_flip"] = s["target"]
    s["reg_osm_positive"] = s.target.eq(1)
    s["registry_sampled"] = True
    s["selected_operational"] = True
    t = pd.concat([q, s], ignore_index=True)
    t["neg_group"] = [pv.neg_group(a, c) if y == 0 else "" for a, c, y in zip(t.source, t.category, t.target,
                                                                              strict=True)]
    t["reg_osm_target"] = np.where(t.reg_osm_positive.astype(bool), 1.0, np.where(t.target.eq(0), 0.0, np.nan))
    t["lead_pop"] = pv.lead_population(t)
    if t.pv_id.duplicated().any():
        raise ValueError("an evaluation site listed twice")
    return t


def lead_references(t: pd.DataFrame, reg: pd.DataFrame, osm: pd.DataFrame) -> pd.DataFrame:
    """Registry references of the lead population (17.4, DV-PV1f): PV1 polygons, every operational registry PV site
    matched within 200 m; queue ground-PV sites, their own site plus every registry ground-PV site of any status
    within 300 m; queue sites whose PV is co-located with a battery (registry technology battery), the nearest
    registry ground-PV unit within 300 m, or no reference (flag `no_ground_pv_reference`). Identity only."""
    from scipy.spatial import cKDTree

    from bo.data.pv_labels import xy_3035

    reg = reg[reg.lat.notna() & reg.lon.notna()].reset_index(drop=True)
    xy = xy_3035(reg.lon, reg.lat)
    tree = cKDTree(xy) if len(xy) else None
    by_poly = osm.groupby("osm_id")["site_id"].apply(list).to_dict()
    refs, noref = [], []
    for _, r in t.iterrows():
        ref, nr = [], False
        if not r.lead_pop:
            pass
        elif r.source == "pv_ee":
            ref = sorted(by_poly.get(r.registry_ref, []))
        else:
            p = [float(r.x), float(r.y)]
            if r.queue_technology == "battery":
                if tree is not None:
                    d, i = tree.query(p)
                    if np.isfinite(d) and d <= pv.LEAD_MATCH_M:
                        ref = [str(reg.site_id.iloc[int(i)])]
                nr = not ref
            else:
                near = reg.site_id.to_numpy()[tree.query_ball_point(p, pv.LEAD_MATCH_M)].tolist() if tree else []
                own = [r.registry_ref] if (isinstance(r.registry_ref, str) and r.queue_technology == "ground_pv") \
                    else []
                ref = sorted(set(own) | set(map(str, near)))
        refs.append(json.dumps(ref))
        noref.append(nr)
    return t.assign(lead_refs=refs, no_ground_pv_reference=noref)


def osm_matches() -> pd.DataFrame:
    return pv.osm_registry_matches()


def registry_pv() -> pd.DataFrame:
    from bo.data.pv_labels import load_registry_pv

    return load_registry_pv()


def load_eval(mode: Mode, months: np.ndarray) -> EvalSet:
    """The only path that reads evaluation imagery, labels and registry identity. Called once by `run`, after the
    model freeze. Real run: fold 0. Dry run: the stand-in fold, through the same code (fold 0 refused)."""
    from bo.dl.d9 import month_axis

    assert_may_read(mode, mode.eval_fold)
    qf = eval_queue_frame(mode)
    n_listed = len(qf)
    xq, mq, kept = load_queue_arrays(mode, list(qf.queue_id), months)
    qf = qf.set_index("queue_id").loc[kept].reset_index()
    lab = eval_labels(mode, kept)
    qt = queue_targets(qf, lab, month_axis())
    sample = standin_sample(mode) if mode.dry else read_fold0_sample(mode)
    xs, ms = load_sample_arrays(mode, sample, months)
    osm = osm_matches()
    t = build_eval_table(qf, qt, sample, set(osm.site_id), mode.eval_fold)
    t = lead_references(t, registry_pv(), osm)
    tg = taskb_targets_from(lab)
    x = np.concatenate([xq, xs])
    del xq, xs
    m = np.concatenate([mq, ms])
    return EvalSet(x, m, t, tg, {"eval_queue_sites_without_cache": n_listed - len(kept), "n_labels": len(lab)})


def assert_disjoint(train: pd.DataFrame, ev: pd.DataFrame, eval_fold: int) -> None:
    """Protocol 5.4.1 and 5.4.4: no evaluation site, 50 km block or site within 2 km in training; evaluation rows
    in the evaluation fold only."""
    from scipy.spatial import cKDTree

    if set(train.pv_id) & set(ev.pv_id):
        raise LeakageError("an evaluation site is in the training set")
    if set(train.block_id.astype(str)) & set(ev.block_id.astype(str)):
        raise LeakageError("an evaluation 50 km block is in the training set")
    if set(ev.fold.astype(int)) != {eval_fold} or eval_fold in set(train.fold.astype(int)):
        raise LeakageError("evaluation fold mixed with training folds")
    d, _ = cKDTree(train[["x", "y"]].to_numpy(float)).query(ev[["x", "y"]].to_numpy(float))
    if (d < pv.LINK_M).any():
        raise LeakageError("an evaluation site lies within 2 km of a training site")


# ---------------------------------------------------------------------------------------------- scoring


def score_transformer(model, mean, std, x, mask, clip, device, monthly: bool = True):
    from torch.utils.data import DataLoader

    from bo.dl.train import MonthStackDataset, predict_proba

    n = len(x)
    ds = MonthStackDataset(x, mask, np.arange(n), np.zeros(n, int), np.asarray(mean), np.asarray(std), clip=clip)
    p = predict_proba(model, DataLoader(ds, batch_size=32), device)[:, 1]
    mon = np.full((n, x.shape[1]), np.nan, np.float32)
    if monthly:
        for i in range(n):
            arr, valid, _ = ds[i]
            mon[i] = pv.prefix_pv_proba(model, arr, valid, pv.MONTHS_INDEX_T0)
    return p, mon


def load_sc_model(path: Path, mcfg):
    import torch

    from bo.dl.model import SiteTransformer

    model = SiteTransformer(mcfg)
    model.load_state_dict(torch.load(path, map_location="cpu"))
    return model


# --------------------------------------------------------------------------------------------- Task A


def _r05(yy, ss):
    return pv.recall_at_fpr(yy, ss)[0]


def _ap(yy, ss):
    return pv.binary_metrics(yy, ss)["average_precision"]


def _mf1(yy, ss):
    return pv.binary_metrics(yy, ss)["macro_f1"]


def interval_ok(n: int, n_blocks: int) -> bool:
    return n >= pv.MIN_N and n_blocks >= pv.MIN_BLOCKS


def stop_record(rule: str, population: str, arm: str, n: int, active: bool, fired: bool, value: float,
                task_a_set: str = "") -> dict:
    return {"rule": rule, "population": population, "arm": arm, "task_a_set": task_a_set, "n": int(n),
            "status": "active" if active else "inert (n < 10)", "fired": bool(fired), "value": float(value)}


def evaluate_population(name: str, base: pd.DataFrame, runs: dict, pi: float, cfg: RunConfig) -> dict:
    """17.3 on one 17.5 population (Task A). `runs[arm]` is a list of per-run P(PV) series indexed by pv_id."""
    out = {"rows": [], "by": [], "con": [], "stops": [], "flags": []}
    masks = pv.population_masks(base)
    a, y, blocks = pv._pop(base, *masks["primary_confuser_negatives"])
    if not len(a) or len(set(y.tolist())) < 2:
        out["rows"].append({"population_17_5": name, "population": "primary_confuser_negatives", "n": len(a),
                            "note": "no positive or no confuser negative: not estimable"})
        rec = stop_record("17.3 and protocol 5.4.7 stop rules", name, "all", len(a), False, False, float("nan"),
                          "primary_confuser_negatives")
        rec["status"] = "not evaluable (confuser set has one class; review R2-m3)"
        out["stops"].append(rec)
        out["flags"].append("stop rules not evaluable: the confuser set has one class")
        return out
    ids = a.pv_id.to_numpy()
    scores = {arm: pv._scores_for(r, ids) for arm, r in runs.items()}
    thr = {arm: [pv.recall_at_fpr(y, v)[1] for v in sc] for arm, sc in scores.items()}
    nb = int(pd.Series(blocks).nunique())

    def above(arm, sites) -> np.ndarray:
        v = [s.reindex(sites).to_numpy(float) > t for s, t in zip(runs[arm], thr[arm], strict=True)]
        return np.mean(v, axis=0)

    def share_row(arm, grouping, level, statistic, g) -> dict:
        val = above(arm, g.pv_id.to_numpy())
        row = {"population_17_5": name, "arm": arm, "grouping": grouping, "level": level, "statistic": statistic,
               "n": len(g), "n_blocks": int(g.block_id.nunique()),
               "value": float(val.mean()) if len(val) else float("nan")}
        if interval_ok(len(g), g.block_id.nunique()):
            bs = [val[j].mean() for j in pv.boot_draws(g.block_id.to_numpy(), cfg.n_boot, paths.SEED)]
            row["block_lo"], row["block_hi"] = float(np.quantile(bs, 0.025)), float(np.quantile(bs, 0.975))
        else:
            row["note"] = "fewer than 10 sites or 5 blocks: point only"
        return row

    for arm, arm_runs in runs.items():
        for pname, (sel, col) in masks.items():
            pa, py, pb = pv._pop(base, sel, col)
            if not len(pa) or len(set(py.tolist())) < 2:
                continue
            ps = pv._scores_for(arm_runs, pa.pv_id.to_numpy())
            ms = [pv.binary_metrics(py, v) for v in ps]
            m = pd.DataFrame(ms).mean().to_dict()
            row = {"population_17_5": name, "arm": arm, "population": pname, "target_column": col,
                   "n_runs": len(ps), **m, "n_blocks": len(set(pb)),
                   "macro_f1_run_max": float(max(v["macro_f1"] for v in ms))}
            if pname in INTERVAL_POPS:
                if interval_ok(len(pa), len(set(pb))):
                    ci = pv.paired_interval(_r05, py, ps, [], pb, cfg.n_boot, paths.SEED, null=pv.WORKS_LOWER)
                    row.update({"r05_block_lo": ci["lo"], "r05_block_hi": ci["hi"], "r05_block_lo_adj": ci["lo_adj"],
                                "r05_block_hi_adj": ci["hi_adj"], "p_recall_le_060": ci["p_above"],
                                "n_dropped": ci["n_dropped"],
                                "reading_exploratory": pv.reading_works(m["recall_at_fpr05"], ci["lo"], ci["hi"])})
                else:
                    row.update({"p_recall_le_060": float("nan"), "reading_exploratory": "not estimable (point only)",
                                "note": "fewer than 10 sites or 5 blocks: point only (17.3, DLA9)"})
            if pname == "primary_confuser_negatives":  # reading (9): AP on the 17.3 confuser set of each population
                ap_mean = pv.run_mean(_ap, py, ps)
                out["stops"].append(stop_record(f"run-mean average precision >= {pv.STOP_AP_QUEUE} (17.3, DV-PV1b)",
                                                name, arm, len(pa), True, ap_mean >= pv.STOP_AP_QUEUE, ap_mean, pname))
            act = len(pa) >= MIN_N_STOP  # reading (9): macro F1 on every Task A set, highest single run
            out["stops"].append(stop_record(f"macro F1 >= {STOP_F1} at 0.5, highest single run (protocol 5.4.7)",
                                            name, arm, len(pa), act, act and row["macro_f1_run_max"] >= STOP_F1,
                                            row["macro_f1_run_max"], pname))
            out["rows"].append(row)
        rnd = base[base.target.eq(0) & base.neg_group.eq(pv.NEG_RANDOM)]
        if len(rnd):
            fpr_r = float(above(arm, rnd.pv_id.to_numpy()).mean())
            rec_p = float(np.mean([_r05(y, v) for v in scores[arm]]))
            prec = pi * rec_p / (pi * rec_p + (1 - pi) * fpr_r) if np.isfinite(pi) and (pi * rec_p + fpr_r) > 0 \
                else float("nan")
            out["rows"].append({"population_17_5": name, "arm": arm, "population": "random_land_at_primary_threshold",
                                "n": len(rnd), "n_blocks": int(rnd.block_id.nunique()), "fpr": fpr_r,
                                "fp_per_1000km2_modelled": fpr_r * 1000.0 / pv.CHIP_KM2,
                                "scan_prevalence_modelled": pi, "precision_at_scan_prevalence_modelled": prec})
        pos, neg = base[base.target.eq(1)], base[base.target.eq(0)]
        for lev, g in pos.groupby(pos.cap_class.fillna("none")):
            out["by"].append(share_row(arm, "cap_class", lev, "recall_at_primary_threshold", g))
        for lev, g in pos.groupby("source"):
            out["by"].append(share_row(arm, "positive_source", lev, "recall_at_primary_threshold", g))
        for col in ("neg_group", "category"):
            for lev, g in neg.groupby(neg[col].fillna("none")):
                out["by"].append(share_row(arm, col, lev, "fpr_at_primary_threshold", g))
        for lev, g in base[base.target.isna()].groupby("label_rule"):
            out["by"].append(share_row(arm, "excluded_from_task_a", lev, "share_above_primary_threshold", g))
        reg_osm = base[base.reg_osm_positive.astype(bool) & base.source.eq("queue")]
        if len(reg_osm):
            out["by"].append(share_row(arm, "registry_osm_queue", "all", "recall_at_primary_threshold", reg_osm))
        if arm in DETECTOR_ARMS:
            one = pos[pos.cap_class.eq("1-5 MW")]
            r1 = float(above(arm, one.pv_id.to_numpy()).mean()) if len(one) else float("nan")
            act = len(one) >= MIN_N_STOP
            out["stops"].append(stop_record("recall 1.0 in the 1-5 MW class (17.3, protocol 5.4.7)", name, arm,
                                            len(one), act, act and r1 >= 1.0, r1))
    if "sc" in runs:
        qp = base[base.target.eq(1) & base.source.eq("queue")]
        cf = base[base.label_rule.eq("conflict_registry_pv_label_none")]
        if len(qp) and len(cf):
            gap = float(above("sc", qp.pv_id.to_numpy()).mean() - above("sc", cf.pv_id.to_numpy()).mean())
            if gap > pv.LABEL_SELECTION_GAP:
                out["flags"].append("label-selection dependent (queue-positive minus conflict recall above 0.20)")
    if {"sc", "gbt"} <= set(scores):
        d = pv.run_mean(_r05, y, scores["sc"]) - pv.run_mean(_r05, y, scores["gbt"])
        primary = name == POP_PRIMARY
        row = {"population_17_5": name, "contrast": "sc_minus_gbt", "metric": "recall_at_fpr05",
               "population": "primary_confuser_negatives",
               "role": "primary (confirmatory)" if primary else "secondary population (exploratory)", "delta": d,
               "meaningful": abs(d) >= pv.MEANINGFUL, "level": 0.95}
        if interval_ok(len(y), nb):
            b = cfg.n_boot_primary
            main = pv.paired_interval(_r05, y, scores["sc"], scores["gbt"], blocks, b, paths.SEED)
            reps = [pv.paired_interval(_r05, y, scores["sc"], scores["gbt"], blocks, b,
                                       paths.SEED + pv.MC_SEED_OFFSET + i) for i in range(1, cfg.mc_repeats + 1)]
            mlo = float(np.std([q["lo"] for q in reps], ddof=1)) if len(reps) > 1 else float("nan")
            mhi = float(np.std([q["hi"] for q in reps], ddof=1)) if len(reps) > 1 else float("nan")
            mp = float(np.std([q["p_two_sided"] for q in reps], ddof=1)) if len(reps) > 1 else float("nan")
            row.update({**main, "mcse_lo": mlo, "mcse_hi": mhi, "mcse_p": mp,
                        "reading_exploratory": pv.reading_contrast(main["lo"], main["hi"], mlo, mhi)})
        else:
            row.update({"p_two_sided": float("nan"), "mcse_p": float("nan"), "reading_exploratory": "not estimable",
                        "note": "fewer than 10 sites or 5 blocks: point only"})
        out["con"].append(row)
        out["stops"].append(stop_record("|SC minus GBt| >= 0.25 in the primary metric (17.3)", name, "sc-gbt", len(y),
                                        True, abs(d) >= pv.STOP_DELTA, d))
    for aa, bb in (("pt", "sc"), ("pt", "gbt"), ("sc", "gb_mask"), ("sc", "gb_cues")):
        if {aa, bb} <= set(scores):
            for mname, stat in (("recall_at_fpr05", _r05), ("average_precision", _ap), ("macro_f1", _mf1)):
                d = pv.run_mean(stat, y, scores[aa]) - pv.run_mean(stat, y, scores[bb])
                row = {"population_17_5": name, "contrast": f"{aa}_minus_{bb}", "metric": mname,
                       "population": "primary_confuser_negatives", "role": "secondary (exploratory)", "delta": d,
                       "level": 0.95}
                if interval_ok(len(y), nb):
                    row.update(pv.paired_interval(stat, y, scores[aa], scores[bb], blocks, cfg.n_boot, paths.SEED))
                out["con"].append(row)
    for cue in pv.CUE_ARMS:
        if cue in scores and "sc" in scores:
            gap = pv.run_mean(_r05, y, scores["sc"]) - pv.run_mean(_r05, y, scores[cue])
            out["stops"].append(stop_record(f"{cue} within {pv.MEANINGFUL} of SC in the primary metric (17.3, DLA10)",
                                            name, cue, len(y), True, gap < pv.MEANINGFUL, gap))
    return out


def source_probe_eval(clf, cues_eval: pd.DataFrame, base: pd.DataFrame, n_boot: int) -> dict:
    """17.2 source probe applied to the fold-0 negatives of both populations (trained on development negatives)."""
    from sklearn.metrics import roc_auc_score

    neg = np.flatnonzero(base.target.eq(0).to_numpy())
    is_ee = base.source.eq("pv_ee").to_numpy()[neg].astype(int)
    row = {"population": "fold0_negatives_both_populations", "n": len(neg), "n_pv_ee": int(is_ee.sum())}
    if clf is None or len(set(is_ee.tolist())) < 2:
        return {**row, "auc": float("nan"), "reading": "not estimable"}
    p = clf.predict_proba(cues_eval.iloc[neg])[:, list(clf.classes_).index(1)]
    auc = float(roc_auc_score(is_ee, p))
    bl = base.block_id.to_numpy()[neg]
    vals, dropped = pv.boot_values(lambda a, b: roc_auc_score(a, b), is_ee, [p], [], bl, n_boot, paths.SEED)
    row.update({"n_blocks": len(set(bl)), "auc": auc, "n_dropped": dropped,
                "auc_lo": float(np.quantile(vals, 0.025)) if len(vals) else float("nan"),
                "auc_hi": float(np.quantile(vals, 0.975)) if len(vals) else float("nan"),
                "reading": pv.source_reading(auc)})
    return row


# --------------------------------------------------------------------------------------------- Task B


def decode_detections(monthly: dict, table: pd.DataFrame, months: np.ndarray) -> pd.DataFrame:
    """Seed-ensemble mean of the per-month prefix P(PV) per arm, decoded at tau 0.5 (primary), 0.3 and 0.7."""
    from bo.labelling.schema import month_index

    m_idx = np.array([month_index(str(m)) for m in months], float)
    rows = []
    t = table.set_index("pv_id")
    for arm, mats in monthly.items():
        p_mean = np.nanmean(np.stack(mats), axis=0)
        for pid, p in zip(table.pv_id, p_mean, strict=True):
            for tau in (pv.TAU, *pv.TAU_SENS):
                st, mo = pv.decode_first_pv(p, m_idx, tau)
                rows.append({"pv_id": pid, "arm": arm, "tau": tau, "status": st, "month_index": mo,
                             "fold": int(t.at[pid, "fold"]), "block_id": t.at[pid, "block_id"],
                             "source": t.at[pid, "source"], "population_17_5": t.at[pid, "population"]})
    return pd.DataFrame(rows)


def taskb_exact_stop(det: pd.DataFrame, tg: pd.DataFrame, arm: str = "sc") -> dict:
    """Protocol 5.4.7 (DL5-type rule) on step 1: one arm (SC and PT, reading (9)), tau 0.5, first visible
    structures; n >= 10."""
    d = det[(det.arm == arm) & (det.tau == pv.TAU)].set_index("pv_id")
    g = tg[(tg.event == "struct") & tg.pv_id.isin(d.index)]
    e = np.array([pv.bracket_error(float(d.at[p, "month_index"]), a, b) for p, a, b in zip(g.pv_id, g.a, g.b,
                                                                                           strict=True)])
    n = len(e)
    mdae = float(np.median(np.abs(e))) if n else float("nan")
    exact = float((e == 0).mean()) if n else float("nan")
    fired = n >= MIN_N_STOP and mdae == 0 and exact >= STOP_EXACT_SHARE
    return stop_record("Task B step 1 MdAE 0 with at least 90 % exact (protocol 5.4.7)", POP_PRIMARY, arm, n,
                       n >= MIN_N_STOP, fired, exact, "task_b_step1_struct")


def registry_dates(site_ids, det_path: Path, det_sha: str) -> pd.DataFrame:
    """Registry dates of the lead step: only after the fold-0 detections are written and their hash matches; the
    read itself is `pv.read_registry_dates` (allow-list of registration and commissioning dates)."""
    from bo.timeline.guard import CircularityError

    if not det_path.exists() or sha256_file(det_path) != det_sha:
        raise CircularityError("registry dates are read only after the fold-0 detections are frozen unchanged")
    return pv.read_registry_dates(site_ids)


def collapse_parks(t: pd.DataFrame, link_m: float = pv.LEAD_MATCH_M) -> tuple[pd.DataFrame, int]:
    """Reading (7) (review F-B2): lead rows that share a registry reference or lie within 300 m of each other are one
    park. Each connected group keeps one row: the queue row if there is one (its timing is validated by the author's
    labels), else the lowest pv_id. Returns the kept rows and the number of rows collapsed away."""
    from scipy.spatial import cKDTree

    t = t.reset_index(drop=True)
    n = len(t)
    if n < 2:
        return t, 0
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        a, b = find(i), find(j)
        if a != b:
            parent[max(a, b)] = min(a, b)

    for i, j in cKDTree(t[["x", "y"]].to_numpy(float)).query_pairs(link_m):
        union(int(i), int(j))
    owner: dict[str, int] = {}
    for i, v in enumerate(t["lead_refs"]):
        for ref in json.loads(v):
            if ref in owner:
                union(owner[ref], i)
            else:
                owner[ref] = i
    t = t.assign(_grp=[find(i) for i in range(n)], _q=t["source"].ne("queue"))
    keep = t.sort_values(["_grp", "_q", "pv_id"]).groupby("_grp", sort=False).head(1).index
    kept = t.loc[sorted(keep)].drop(columns=["_grp", "_q"]).reset_index(drop=True)
    return kept, n - len(kept)


def lead_frame(base: pd.DataFrame, det: pd.DataFrame, dates: pd.DataFrame, arm: str, tau: float,
               collapse: bool = True) -> tuple:
    """Lead population of one arm and tau (both 17.5 populations pooled, reading (7)): DV-PV1f exclusions counted,
    duplicate parks collapsed, registry dates attached. Returns (frame, n_no_ground_pv_reference, n_collapsed)."""
    d = det[(det.arm == arm) & (det.tau == tau)].set_index("pv_id")
    t = base[base.lead_pop.astype(bool) & base.pv_id.isin(d.index)].reset_index(drop=True)
    n_noref = int(t.no_ground_pv_reference.astype(bool).sum())
    t = t[~t.no_ground_pv_reference.astype(bool)].reset_index(drop=True)
    n_coll = 0
    if collapse:
        t, n_coll = collapse_parks(t)
    refs = {p: json.loads(v) for p, v in zip(t.pv_id, t.lead_refs, strict=True)}
    rc = [pv.site_registry_dates(refs[p], dates) for p in t.pv_id]
    t["r"], t["c"], t["pre_registry"] = [x[0] for x in rc], [x[1] for x in rc], [x[2] for x in rc]
    t["status"] = d.loc[t.pv_id, "status"].to_numpy()
    t["d"] = d.loc[t.pv_id, "month_index"].to_numpy(float)
    return t, n_noref, n_coll


TAIL_NOT_IDENTIFIED = "inconclusive (tail not identified)"


def bound_median_p(iv: pd.DataFrame, n_boot: int, seed: int = paths.SEED) -> dict:
    """Reading (8): block bootstrap of the median conditional on the lead lying at or below the largest finite
    truncation bound (the DV-PV1e bound); p of "bound median <= 0" on the two-sided scale (`pv.p_above`)."""
    from bo.dl.pv_lead_diag import conditional_median

    if n_boot <= 0 or iv.block_id.nunique() < pv.MIN_BLOCKS:
        return {"p_bound_le_0": float("nan")}
    vals, failed = [], 0
    for idx in pv.boot_draws(iv.block_id.to_numpy(), n_boot, seed):
        g = iv.iloc[idx]
        try:
            f = pv.fit_lead(g)
        except (ValueError, FloatingPointError):
            failed += 1
            continue
        gt = g.trunc_hi.to_numpy(float)
        vals.append(conditional_median(f, gt[np.isfinite(gt)].max() if np.isfinite(gt).any() else np.inf))
    v = np.asarray(vals, float)
    if failed > pv.DROP_MAX * n_boot or not np.isfinite(v).all() or not len(v):
        return {"p_bound_le_0": float("nan"), "n_boot_bound_failed": failed}
    return {"p_bound_le_0": pv.p_above(v, 0.0), "n_boot_bound_failed": failed}


def reading_lead_tail(bound: float, p_bound_adj: float, p_le0_lo_adj: float, gate_ok: bool) -> str:
    """Reading (8): the DV-PV1e flag fired. "supported" needs the bound median >= 1 month and its adjusted lower
    bound above 0 (adjusted p of "bound <= 0" at most 0.05); "evidence against" uses the identified P(L <= 0) only;
    otherwise "inconclusive (tail not identified)"."""
    if not gate_ok:
        return "not read (timing gate failed)"
    if np.isfinite(bound) and bound >= 1.0 and np.isfinite(p_bound_adj) and p_bound_adj <= pv.HOLM_ALPHA:
        return "supported (bound, tail not identified)"
    if np.isfinite(p_le0_lo_adj) and p_le0_lo_adj >= 0.5:
        return "evidence against"
    return TAIL_NOT_IDENTIFIED


def _cohort(iv: pd.DataFrame) -> pd.DataFrame:
    return iv[~iv.kind.isin(["observed", "right_censored"]) | (iv.v >= pv.LEAD_V_MIN)].reset_index(drop=True)


def influence(iv: pd.DataFrame) -> dict:
    """Reading (12): the largest change of the NPMLE median from dropping any single row (leave-one-out); point
    estimates only. Identifies no site in the output (the dropped row's kind and source only)."""
    if len(iv) < pv.MIN_N + 1:
        return {"note": "fewer than 11 rows: not computed"}
    full = pv.lead_cell(iv, 0, paths.SEED).get("median", np.nan)
    best = (-1.0, None, np.nan)
    for i in range(len(iv)):
        m = pv.lead_cell(iv.drop(index=iv.index[i]), 0, paths.SEED).get("median", np.nan)
        ch = abs(m - full) if np.isfinite(m) and np.isfinite(full) else (np.inf if np.isfinite(m) != np.isfinite(
            full) else 0.0)
        if ch > best[0]:
            best = (ch, i, m)
    r = iv.iloc[best[1]]
    return {"median": full, "max_abs_median_change_drop_one": best[0], "median_after_drop": best[2],
            "dropped_row_kind": r.kind, "dropped_row_source": r.source,
            "dropped_row_untruncated": bool(~np.isfinite(float(r.trunc_hi)))}


def dv_pv1f_ids(t: pd.DataFrame) -> set:
    """Rows whose registry reference comes from the DV-PV1f nearest-unit rule (queue site, registry battery)."""
    if "queue_technology" not in t:
        return set()
    sel = t["queue_technology"].astype(str).eq("battery") & t["source"].ne("pv_ee")
    return set(t.loc[sel, "pv_id"].astype(str))


def lead_tables(t: pd.DataFrame, n_noref: int, gate_ok: bool, gate_why: str, arm: str, tau: float,
                n_boot: int, n_collapsed: int = 0, pop_frames: dict | None = None) -> pd.DataFrame:
    """17.4 step 2 on fold 0 (variants and strata as `pv.lead`) on the pooled, collapsed lead frame `t` (reading
    (7)), with the DV-PV1e flag and the reading (8) rule on the primary cohort; `pop_frames` (each 17.5 population
    collapsed within itself) give the exploratory population strata."""
    from bo.dl import pv_lead_diag
    from bo.labelling.schema import month_index

    t_x, t_end, h = float(month_index(pv.T_X_REGISTRY)), float(month_index(pv.SERIES_END)), month_index(pv.H_START)
    out = []
    for which in ("L_R", "L_C"):
        for name, lc, ms, cohort in (("primary_cohort", False, False, True), ("all_detections", False, False, False),
                                     ("with_left_censored", True, False, True), ("with_misses", False, True, True)):
            iv, dropped = pv.lead_intervals(t, which, t_x, t_end, lc, ms)
            iv = _cohort(iv) if cohort else iv.reset_index(drop=True)
            boot = n_boot if name in ("primary_cohort", "all_detections") else 0
            row = {"arm": arm, "tau": tau, "lead": which, "population": name,
                   **pv.lead_cell(iv, boot, paths.SEED), **{f"dropped_{k}": v for k, v in dropped.items()},
                   "n_dropped_no_ground_pv_reference": n_noref, "n_collapsed_duplicate_parks": n_collapsed}
            if name == "primary_cohort":
                row["role"] = "primary (both 17.5 populations pooled, reading (7))"
                row["timing_gate"] = gate_why
                row["reading_exploratory"] = pv.reading_lead(row.get("median", np.nan),
                                                             row.get("p_median_le_0", np.nan),
                                                             row.get("median_hi_adj", np.nan),
                                                             row.get("p_le0_lo_adj", np.nan), gate_ok)
                if len(iv) >= pv.MIN_N:
                    dg = pv_lead_diag.diag_cell(iv, n_boot, paths.SEED)
                    flag = pv_lead_diag.tail_not_identified(float(dg.get("mass_beyond_max_trunc_bound_trunc", np.nan)),
                                                            float(dg.get("trunc_n_eff", np.nan)), float(dg["n"]))
                    bound = float(dg.get("median_trunc_given_le_max_bound", np.nan))
                    row.update({"mass_beyond_max_trunc_bound": dg.get("mass_beyond_max_trunc_bound_trunc"),
                                "trunc_n_eff": dg.get("trunc_n_eff"), "max_truncation_bound": dg.get(
                                    "max_truncation_bound"), "tail_not_identified": flag,
                                "median_given_le_max_bound": bound,
                                "median_given_le_max_bound_lo_adj": dg.get(
                                    "median_trunc_given_le_max_bound_lo_adj", np.nan)})
                    if flag is True:
                        row.update(bound_median_p(iv, n_boot))
                        row["reported_as"] = (f"bound (DV-PV1e): median at least {bound:.2f} months; not identified "
                                              f"above {float(dg['max_truncation_bound']):.0f}")
                        row["reading_exploratory"] = reading_lead_tail(bound, row.get("p_bound_le_0", np.nan),
                                                                       row.get("p_le0_lo_adj", np.nan), gate_ok)
                    else:
                        row["reported_as"] = "point (DV-PV1e rule not fired)"
            if name == "primary_cohort":
                row["n_untruncated"] = int((~np.isfinite(iv.trunc_hi.to_numpy(float))).sum()) if len(iv) else 0
            out.append(row)
            if name != "primary_cohort":
                continue
            # reading (12): exploratory sensitivity rows next to every confirmatory cell
            f_ids = dv_pv1f_ids(t)
            g = iv[~iv.pv_id.astype(str).isin(f_ids)].reset_index(drop=True)
            out.append({"arm": arm, "tau": tau, "lead": which, "population": "primary_cohort_without_dv_pv1f",
                        "role": "exploratory (reading (12))", "n_dv_pv1f_rows_removed": len(iv) - len(g),
                        "n_untruncated": int((~np.isfinite(g.trunc_hi.to_numpy(float))).sum()) if len(g) else 0,
                        **pv.lead_cell(g, 0, paths.SEED)})
            out.append({"arm": arm, "tau": tau, "lead": which, "population": "primary_cohort_influence_drop_one",
                        "role": "exploratory (reading (12))", "n": len(iv), **influence(iv)})
            yrs = (2017 + (iv.d - month_index("2017-01")) // 12).astype("Int64").astype(str)
            for col, key in (("source", iv.source), ("cap_class", iv.cap_class.fillna("none")),
                             ("detection_year", yrs)):
                for lev, g in iv.groupby(key.to_numpy()):
                    r = {"arm": arm, "tau": tau, "lead": which, "population": f"primary_cohort_by_{col}",
                         "level": lev, "role": "exploratory", **pv.lead_cell(g, 0, paths.SEED)}
                    if col == "source":
                        r["timing_validated"] = ("against the author's fold-0 pass-1 events" if lev == "queue"
                                                 else "timing not validated")
                    out.append(r)
            for pop, (tp, n_c) in (pop_frames or {}).items():
                ivp, _ = pv.lead_intervals(tp, which, t_x, t_end)
                out.append({"arm": arm, "tau": tau, "lead": which, "population": "primary_cohort_by_population_17_5",
                            "level": pop, "role": "exploratory (reading (7) stratum, collapsed within population)",
                            "n_collapsed_duplicate_parks": n_c, **pv.lead_cell(_cohort(ivp), 0, paths.SEED)})
        iv_all, _ = pv.lead_intervals(t, which, t_x, t_end)
        for period, sel in (("detected_before_H", iv_all.d < h), ("detected_inside_H", iv_all.d >= h)):
            out.append({"arm": arm, "tau": tau, "lead": which, "population": f"all_detections_{period}",
                        "role": "exploratory", **pv.lead_cell(iv_all[sel.to_numpy()], 0, paths.SEED)})
    return pd.DataFrame(out)


# ------------------------------------------------------------------------------------------ readings


TASKA_NOT_READ = "not read (stop rule fired)"
LEAD_NOT_READ = "not read (timing stop fired)"  # reading (14), third amendment 2026-12-15 (re-review R2-m4)
TIMING_STOP_SET = "task_b_step1_struct"


def timing_stop_fired(stop_list: list[dict]) -> bool:
    """Reading (14): the Task B step-1 timing stop of reading (9) fired on SC or PT."""
    return any(s["fired"] and s.get("task_a_set") == TIMING_STOP_SET for s in stop_list)


def primary_readings(summary: pd.DataFrame, contrasts: pd.DataFrame, lead: pd.DataFrame, taska_stopped: bool,
                     flags: list[str], timing_stopped: bool = False) -> pd.DataFrame:
    """Holm over the four confirmatory readings of 17.3 on fold 0 (primary population for Task A). A Task A stop sets
    both Task A p-values to 1 (DV-PV1 (c), DV-PV1b): at least as conservative as pre-registered. A Task B timing stop
    (reading (14)) sets both lead p-values to 1 and reads them as "not read (timing stop fired)"; their values stay in
    the lead table; Task A is not affected by it."""
    def first(df, **kw):
        sel = np.ones(len(df), bool)
        for k, v in kw.items():
            sel &= df[k].astype(str).eq(str(v)).to_numpy() if k in df else False
        return df[sel].iloc[0] if sel.any() else pd.Series(dtype=object)

    sa = first(summary, population_17_5=POP_PRIMARY, arm="sc", population="primary_confuser_negatives")
    ca = first(contrasts, population_17_5=POP_PRIMARY, contrast="sc_minus_gbt", metric="recall_at_fpr05")
    lr = first(lead, population="primary_cohort", lead="L_R", arm="sc")
    lc = first(lead, population="primary_cohort", lead="L_C", arm="sc")

    def g(s, k):
        v = s.get(k, np.nan)
        try:
            return float(v)
        except (TypeError, ValueError):
            return float("nan")

    def tail(row) -> bool:
        return str(row.get("tail_not_identified", "")) == "True"

    # reading (8): a lead cell whose DV-PV1e flag fired enters the family with the p of "bound median <= 0"
    p = {"taskA_sc_works": g(sa, "p_recall_le_060"),
         "taskA_sc_minus_gbt": min(1.0, g(ca, "p_two_sided") + 2 * np.nan_to_num(g(ca, "mcse_p"))),
         "lead_L_R": g(lr, "p_bound_le_0" if tail(lr) else "p_median_le_0"),
         "lead_L_C": g(lc, "p_bound_le_0" if tail(lc) else "p_median_le_0")}
    if taska_stopped:
        p["taskA_sc_works"] = p["taskA_sc_minus_gbt"] = 1.0
    if timing_stopped:
        p["lead_L_R"] = p["lead_L_C"] = 1.0
    adj = pv.holm(p)
    gate_ok = str(lr.get("timing_gate", "")) == "gate met"
    if taska_stopped:
        read = {"taskA_sc_works": TASKA_NOT_READ, "taskA_sc_minus_gbt": TASKA_NOT_READ}
    else:
        read = {"taskA_sc_works": pv.reading_works_confirmatory(g(sa, "recall_at_fpr05"), adj["taskA_sc_works"],
                                                                g(sa, "r05_block_hi_adj")),
                "taskA_sc_minus_gbt": pv.reading_contrast_confirmatory(g(ca, "delta"), adj["taskA_sc_minus_gbt"])}
    for key, row in (("lead_L_R", lr), ("lead_L_C", lc)):
        if timing_stopped:
            read[key] = LEAD_NOT_READ
        elif tail(row):
            read[key] = reading_lead_tail(g(row, "median_given_le_max_bound"), adj[key], g(row, "p_le0_lo_adj"),
                                          gate_ok)
        else:
            read[key] = pv.reading_lead(g(row, "median"), adj[key], g(row, "median_hi_adj"), g(row, "p_le0_lo_adj"),
                                        gate_ok)
    fl = "; ".join(flags)
    return pd.DataFrame([{"reading": k, "p_raw": p[k], "p_holm": adj[k], "result": read[k],
                          "task_a_flags": fl if k.startswith("taskA") else ""} for k in pv.PRIMARY_READINGS])


# ---------------------------------------------------------------------------------------------- driver


LABEL_KEY_COLUMNS = ("label_id", "record_type", "schema_version", "queue_id", "labeller_id", "is_relabel",
                     "label_source")
CUE_ATTRS = ("s1_relative_orbit", "s1_pass_direction")


def label_structure(ids: list[str], directory: Path | None = None) -> dict:
    """Review F-M1 (a): the structural checks of `targets.primary_labels` on key columns only (no answer column).
    One author labeller, every pass-1 row of the given items on the current schema version, non-empty label ids,
    and every item with a first author pass-1 label."""
    from bo.labelling.schema import SCHEMA_VERSION
    from bo.models.label_sources import author_id

    directory = directory or paths.LABELS
    p = directory / "labels.csv"
    if not p.exists():
        raise Refused(f"label store {p} missing")
    head = set(pd.read_csv(p, nrows=0).columns)
    from bo.models.targets import EVENT_FIELDS

    need = {*LABEL_KEY_COLUMNS, "site_class", "colocated", "registry_date_exposed", "coord_coarse", *EVENT_FIELDS}
    if need - head:
        raise Refused(f"label store lacks columns {sorted(need - head)}")
    aid = author_id(directory)
    df = pd.read_csv(p, usecols=list(LABEL_KEY_COLUMNS), dtype=str, keep_default_na=False)
    lab_ids, authors = author_pass1_ids(directory)
    if authors != [aid]:
        raise Refused(f"author pass-1 rows from labeller ids {authors}, expected one author ({aid})")
    rows = df[df["record_type"].eq("label") & df["queue_id"].isin(set(map(str, ids)))]
    src = df["label_source"].replace("", "author")
    bad = sorted(set(df.loc[df["record_type"].eq("label") & src.eq("author"), "schema_version"])
                 - {str(SCHEMA_VERSION)})
    if bad:  # as `targets.primary_labels`, over every author label row (review R2-M2)
        raise Refused(f"author label rows with schema_version {bad}")
    if rows["label_id"].eq("").any() or df["label_id"].duplicated().any():
        raise Refused("label ids empty or not unique")
    missing = sorted(set(map(str, ids)) - lab_ids)
    if missing:
        raise Refused(f"{len(missing)} evaluation queue item(s) without a first author pass-1 label")
    return {"author_labelled_items": len(set(map(str, ids)) & lab_ids), "schema_version": SCHEMA_VERSION}


def npz_header(path: Path) -> dict:
    """Shape and dtype of every member of an .npz from its .npy headers only (no array data is read)."""
    import zipfile

    from numpy.lib import format as npf

    out = {}
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            with zf.open(name) as fh:
                version = npf.read_magic(fh)
                read = npf.read_array_header_1_0 if version == (1, 0) else npf.read_array_header_2_0
                shape, _, dtype = read(fh)
            out[name.removesuffix(".npy")] = (tuple(shape), np.dtype(dtype))
    return out


def check_shard_header(path: Path, months_ref: np.ndarray, name: str) -> dict:
    """Reading (13) (review R2-M2): the layout of one sample shard from headers and metadata members only: source,
    month axis, `x` and `mask` shape and dtype, and the two Sentinel-1 orbit fields `pv.acquisition_cues` reads.
    No pixel value is read (the `x` and `mask` members are never loaded)."""
    from bo.dl.pool_ee import SOURCE

    if not Path(path).exists():
        raise Refused(f"{name}: shard missing")
    h = npz_header(path)
    t = len(months_ref)
    want = {"x": ((t, len(pv.CHANNELS), 32, 32), np.dtype(np.float16)), "mask": ((t, 2, 32, 32), np.dtype(np.uint8))}
    for k, v in want.items():
        if h.get(k) != v:
            raise Refused(f"{name}: member {k} header {h.get(k)} is not {v}")
    missing = [k for k in ("source", "months", "s1_relative_orbit", "s1_direction") if k not in h]
    if missing:
        raise Refused(f"{name}: members missing {missing}")
    with np.load(path) as z:  # metadata members only
        if str(z["source"]) != SOURCE:
            raise Refused(f"{name}: source {z['source']} is not {SOURCE}")
        if not np.array_equal(z["months"].astype(str), np.asarray(months_ref).astype(str)):
            raise Refused(f"{name}: month axis differs from the labelled cache")
        try:
            orb = float(z["s1_relative_orbit"])
        except (TypeError, ValueError) as e:
            raise Refused(f"{name}: s1_relative_orbit not a number") from e
        if not np.isfinite(orb) or not str(z["s1_direction"]).lower().startswith(("asc", "desc")):
            raise Refused(f"{name}: Sentinel-1 orbit fields not usable")
    return h


def sample_shard_ids(mode: Mode) -> list[str]:
    """Pool ids of the evaluation sample: the drawn fold-0 sample (ids only) or the stand-in fold's PV1 rows."""
    if mode.dry:
        ids = standin_sample(mode)["id"].astype(str)
    else:
        if not pv.FOLD0_SAMPLE.exists():
            raise Refused("fold-0 PV1 sample not drawn")
        ids = pd.read_parquet(pv.FOLD0_SAMPLE, columns=["id"])["id"].astype(str)
    return [pv_pool_id(i) for i in ids]


def check_sample_shards(mode: Mode) -> int:
    from bo.dl.data import CACHE_DIR, CacheConfig

    with np.load(CACHE_DIR / f"{CacheConfig().name}.npz") as z:
        months = z["months"].astype(str)
    ids = sample_shard_ids(mode)
    for pid in ids:
        check_shard_header(pv.shard_path({"source": "pv_ee", "pv_id": pid}), months, pid)
    return len(ids)


def preflight_inputs(mode: Mode) -> dict:
    """Review F-M1 (a): every input that could fail after `fold0_scoring`, checked first without reading a label
    answer, a pixel value or a registry date: the development detection freeze that `pv.read_registry_dates`
    checks, the required files, the chip-store attribute keys of the acquisition cues, and the label-store
    structure (real run) or the stand-in label source (dry run)."""
    import zarr

    from bo.data.pv_labels import SOLAR_FARMS
    from bo.dl.d9 import EXPOSURE_LIST

    if not pv.DET_FREEZE.exists() or not pv.DETECTIONS.exists():
        raise Refused("development Task B detection freeze missing (pv.read_registry_dates would refuse)")
    if json.loads(pv.DET_FREEZE.read_text())["sha256"] != pv.file_sha(pv.DETECTIONS):
        raise Refused("development Task B detections differ from their freeze (pv.read_registry_dates would refuse)")
    need = {"pv_freeze_checks.csv": pv.OUT_DIR / "pv_freeze_checks.csv", "OSM solar farms": SOLAR_FARMS,
            "exposure list": EXPOSURE_LIST,
            "registry sites": paths.PROCESSED / "registry" / "registry_sites.parquet",
            "queue": paths.PROCESSED / "labels" / "queue_round1.parquet",
            "queue strata": paths.PROCESSED / "labels" / "queue_round1_strata.parquet"}
    gone = [k for k, v in need.items() if not Path(v).exists()]
    if gone:
        raise Refused(f"required input files missing: {gone}")
    ids = list(eval_queue_frame(mode)["queue_id"].astype(str))
    no_attr = []
    for i in ids:  # attribute keys only: the zarr group metadata, no array is opened
        zp = paths.CHIPS / "ee_r1" / f"{i}.zarr"
        try:
            keys = set(zarr.open_group(str(zp), mode="r").attrs.keys())
        except Exception:  # noqa: BLE001 - any open failure counts as missing
            keys = set()
        if not set(CUE_ATTRS) <= keys:
            no_attr.append(i)
    out = {"eval_queue_items": len(ids), "chip_stores_without_cue_attrs": len(no_attr)}
    if no_attr:
        raise Refused(f"{len(no_attr)} evaluation chip store(s) lack the acquisition-cue attributes {CUE_ATTRS}")
    out["sample_shards_header_checked"] = check_sample_shards(mode)  # reading (13)
    if not mode.dry:
        out.update(label_structure(ids))
    return out


def check_dry_location(mode: Mode) -> None:
    """The dry run writes per-site files: never into results/, the real run locations or a tracked repository path
    (review F-m5). Checked before anything is written, so a refusal here is not logged into the bad location."""
    if not mode.dry:
        return
    real = [paths.RESULTS.resolve(), REAL_OUT.resolve(), REAL_CKPT.resolve(), REAL_PRIVATE.resolve()]
    for p in (mode.out, mode.log, mode.ckpt, mode.private):
        if any(p.resolve().is_relative_to(q) for q in real):
            raise Refused(f"the dry run must not write to results/ or the real run locations ({p})")
        if p.resolve().is_relative_to(paths.REPO_ROOT.resolve()) and not any(
                p.resolve().is_relative_to(d.resolve()) for d in (paths.PROCESSED, paths.CHECKPOINTS)):
            raise Refused(f"the dry run writes per-site files: --out-dir must lie outside the repository or "
                          f"under the data symlinks ({p}; review F-m5)")


def preflight(mode: Mode, author_go: bool, cfg: RunConfig) -> None:
    check_pins("start")
    pv.check_freeze(require_manifest=True)
    pv.assert_new_seeds(cfg.seeds_sc + cfg.seeds_pt + cfg.seeds_gb)
    if mode.dry and author_go:
        raise Refused("--dry-run and --author-go are exclusive")
    if (mode.ckpt / "model_freeze.json").exists():
        raise Refused(f"{mode.ckpt / 'model_freeze.json'} exists: a recovery row must rename it first")
    if mode.dry:
        preflight_inputs(mode)
        return
    if not author_go:
        raise Refused("the fold-0 run needs --author-go (the author's explicit go, 17.5 and protocol 5.3)")
    if not cfg.is_frozen():
        raise Refused("the fold-0 run uses the frozen 17.5 configuration only")
    blocking = blocking_rows(mode.log)
    if not blocking.empty:
        raise Refused(f"one-shot: {len(blocking)} PV row(s) already in {mode.log.name} "
                      f"(first attempt {blocking['attempt_id'].iloc[0]}, events {sorted(set(blocking['event']))})")
    art = real_artefacts(mode)
    if art:
        raise Refused(f"one-shot: PV fold-0 artefacts exist without a matching recovery row: {art[:3]}")
    check_sample_manifest()
    lab_ids, _ = author_pass1_ids()
    if not set(fold0_queue_ids()) & lab_ids:
        raise Refused("no author pass-1 label for any fold-0 queue item: the primary population is empty")
    preflight_inputs(mode)


def run(mode: Mode, author_go: bool = False, cfg: RunConfig | None = None, device=None) -> dict:
    cfg = cfg or RunConfig()
    attempt = ATTEMPT_PREFIX + uuid.uuid4().hex[:10]
    check_dry_location(mode)
    try:
        preflight(mode, author_go, cfg)
    except (Refused, RuntimeError, ValueError) as e:
        _event(mode, "refused", attempt, f"{type(e).__name__}: {e}"[:500])
        raise Refused(str(e)) from e
    rec = pv.check_freeze(require_manifest=True)
    _event(mode, "started", attempt, f"section17 {rec['section_sha256'][:12]}; dry_run={mode.dry}")
    try:
        return _run(mode, attempt, cfg, device)
    except StopRule as e:
        _event(mode, "stopped", attempt, safe_note(mode, attempt, e))
        raise
    except Exception as e:
        _event(mode, "failed", attempt, safe_note(mode, attempt, e))
        raise


def safe_note(mode: Mode, attempt: str, e: Exception) -> str:
    """Review F-m8: after fold 0 was scored, the tracked log gets the exception type only; the message goes to the
    private store (it could carry a fold-0 id or value)."""
    if (stages(mode).query("attempt_id == @attempt")["stage"] == "fold0_scoring").any():
        mode.private.mkdir(parents=True, exist_ok=True)
        with open(mode.private / f"failure_{attempt}.txt", "a") as fh:
            fh.write(f"{dt.datetime.now(dt.UTC).isoformat()} {type(e).__name__}: {e}\n")
        return f"{type(e).__name__} after fold0_scoring (message in the private store)"
    return f"{type(e).__name__}: {e}"[:500]


def _run(mode: Mode, attempt: str, cfg: RunConfig, device) -> dict:
    import torch

    from bo.dl.train import pick_device

    t_start = time.time()
    rt: dict = {}
    device = device or pick_device()
    for p in (mode.out, mode.private, mode.ckpt):
        p.mkdir(parents=True, exist_ok=True)

    # ---- training: development folds only
    t0 = time.time()
    x, mask, table, months = load_training(mode)
    y, folds = training_frames(table, mode)
    lab_idx = np.flatnonzero(y >= 0)
    all_idx = np.arange(len(y))
    mcfg = pv.model_config(months)
    rt["load_training_s"] = time.time() - t0
    models: list[dict] = []
    row_epochs = 0

    def save_tf(model, mean, std, arm, r, info, clip):
        nonlocal row_epochs
        path = mode.ckpt / f"{arm}_r{r}.pt"
        torch.save({k: v.detach().cpu() for k, v in model.state_dict().items()}, path)
        n_tr = len(lab_idx)
        info["row_epochs"] = int(sum(e * n for e, n in zip(info["es_epochs_run"], info["es_train_rows"],
                                                           strict=True)) + info["refit_epochs"] * n_tr)
        row_epochs += info["row_epochs"]
        models.append({"arm": arm, "seed_r": r, "seed": paths.SEED + r, "checkpoint": path.name,
                       "sha256": sha256_file(path), "norm_mean": np.asarray(mean).tolist(),
                       "norm_std": np.asarray(std).tolist(), "clip": clip, "n_train": n_tr, **info})

    t0 = time.time()
    for r in cfg.seeds_sc:
        t1 = time.time()
        model, mean, std, info = train_transformer(x, mask, y, folds, lab_idx, mode.train_folds, r, cfg, mcfg, device)
        info["runtime_s"] = time.time() - t1
        save_tf(model, mean, std, "sc", r, info, None)
        del model
        pv.release_device_memory()
        print(f"sc r{r}: epochs {info['es_best_epochs']} -> {info['refit_epochs']} ({info['runtime_s']:.0f}s)",
              flush=True)
    rt["sc_s"] = time.time() - t0
    t0 = time.time()
    enc, pt_stats, pinfo = pretrain_encoder(x, mask, all_idx, mcfg, cfg, device)
    enc_path = mode.ckpt / "pt_encoder.pt"
    torch.save({"encoder": enc, "mean": pt_stats[0], "std": pt_stats[1],
                "info": {k: v for k, v in pinfo.items() if k != "history"}}, enc_path)
    rt["pretrain_s"] = time.time() - t0
    print(f"pretrain: {pinfo['n_sites']} sites ({rt['pretrain_s']:.0f}s)", flush=True)
    t0 = time.time()
    for r in cfg.seeds_pt:
        t1 = time.time()
        model, mean, std, info = train_transformer(x, mask, y, folds, lab_idx, mode.train_folds, r, cfg, mcfg, device,
                                                   init_state=enc, stats=pt_stats, clip=pv.CLIP_PT)
        info["runtime_s"] = time.time() - t1
        save_tf(model, mean, std, "pt", r, info, pv.CLIP_PT)
        del model
        pv.release_device_memory()
        print(f"pt r{r}: epochs {info['es_best_epochs']} -> {info['refit_epochs']} ({info['runtime_s']:.0f}s)",
              flush=True)
    rt["pt_s"] = time.time() - t0
    t0 = time.time()
    feats = gb_feature_sets(x, mask, table, months)
    rt["gb_features_s"] = time.time() - t0
    t0 = time.time()
    gb_models = []
    for arm in pv.GB_ARMS:
        for r in cfg.seeds_gb:
            t1 = time.time()
            clf, ginfo = train_gb(feats[arm], y, folds, lab_idx, mode.eval_fold, r)
            path = mode.ckpt / f"{arm}_r{r}.pkl"
            path.write_bytes(pickle.dumps(clf))
            gb_models.append({"arm": arm, "seed_r": r, "checkpoint": path.name, "sha256": sha256_file(path),
                              "runtime_s": time.time() - t1, **{k: v for k, v in ginfo.items() if k != "tuning"}})
            print(f"{arm} r{r}: grid {ginfo['chosen_grid_index']} ({time.time() - t1:.0f}s)", flush=True)
    rt["gb_s"] = time.time() - t0
    probe = train_source_probe(feats["gb_cues"], table.source.eq("pv_ee").to_numpy(), np.flatnonzero(y == 0),
                               paths.SEED + pv.SEEDS_R[0])
    probe_path = mode.ckpt / "source_probe.pkl"
    probe_path.write_bytes(pickle.dumps(probe))
    train_table = table[["pv_id", "fold", "block_id", "x", "y", "source"]].copy()
    rt["training_s"] = time.time() - t_start
    freeze = {"attempt_id": attempt, "dry_run": mode.dry, "written_utc": dt.datetime.now(dt.UTC).isoformat(),
              "section17_sha256": pv.check_freeze(require_manifest=True)["section_sha256"],
              **check_pins("freeze_written"), "protocol_sha256_source": PROTOCOL_SHA_SOURCE,
              "label_store_sha256": label_store_sha(), "code_commit": code_commit(), "code_sha256": code_hashes(),
              "pv_manifest_sha256": pv.file_sha(pv.MANIFEST), "train_folds": list(mode.train_folds),
              "eval_fold": mode.eval_fold, "config": asdict(cfg), "n_training_sites": len(lab_idx),
              "n_pretraining_sites": len(all_idx), "transformers": models, "gb": gb_models,
              "pt_encoder_sha256": sha256_file(enc_path), "source_probe_sha256": sha256_file(probe_path),
              "model_config": mcfg.to_dict(), "transformer_row_epochs": row_epochs}
    freeze_path = mode.ckpt / "model_freeze.json"
    freeze_path.write_text(json.dumps(freeze, indent=1, default=str))
    freeze_sha = sha256_file(freeze_path)
    _event(mode, "freeze_written", attempt, f"{len(models)} transformer and {len(gb_models)} GB runs frozen",
           freeze_sha)
    del x, mask, feats
    gc.collect()

    # ---- evaluation set: loaded once, after the freeze
    _event(mode, "fold0_scoring", attempt, f"dry run: stand-in fold {mode.eval_fold}" if mode.dry
           else "fold 0 loaded once", freeze_sha)
    t0 = time.time()
    ev = load_eval(mode, months)
    assert_disjoint(train_table, ev.table, mode.eval_fold)
    if mode.dry:
        pv.assert_dev_only(ev.table)
    # reading (10): the evaluation table and the Task B targets are frozen in the private store at once
    ev.table.to_parquet(mode.private / EVAL_TABLE, index=False)
    ev.taskb_targets.to_parquet(mode.private / TASKB_TARGETS, index=False)
    (mode.private / "pv_fold0_eval_extra.json").write_text(json.dumps(ev.extra, default=str))
    rt["load_eval_s"] = time.time() - t0
    t0 = time.time()
    monthly: dict = {}
    pred_rows = []
    ids = ev.table.pv_id.to_numpy()
    for m in models:
        model = load_sc_model(mode.ckpt / m["checkpoint"], mcfg).to(device)
        p, mon = score_transformer(model, np.asarray(m["norm_mean"], np.float32), np.asarray(m["norm_std"], np.float32),
                                   ev.x, ev.mask, m["clip"], device)
        del model
        pv.release_device_memory()
        monthly.setdefault(m["arm"], []).append(mon)
        pred_rows.append(pd.DataFrame({"pv_id": ids, "arm": m["arm"], "seed_r": m["seed_r"], "p_pv": p}))
    rt["score_transformers_s"] = time.time() - t0
    # review R2-M2: transformer outputs are frozen before the GB features read the shard scalars
    pd.concat(pred_rows, ignore_index=True).to_csv(mode.private / "pv_fold0_predictions_transformers.csv",
                                                   index=False)
    np.savez_compressed(mode.private / MONTHLY, pv_id=ids.astype(str), months=np.asarray(months).astype(str),
                        **{f"{a}__{i}": v.astype(np.float32) for a, mats in monthly.items() for i, v in enumerate(mats)})
    t0 = time.time()
    feats_ev = gb_feature_sets(ev.x, ev.mask, ev.table, months)
    for g in gb_models:
        clf = pickle.loads((mode.ckpt / g["checkpoint"]).read_bytes())
        p = pv.pv_col(clf, feats_ev[g["arm"]])
        pred_rows.append(pd.DataFrame({"pv_id": ids, "arm": g["arm"], "seed_r": g["seed_r"], "p_pv": p}))
    rt["score_gb_s"] = time.time() - t0
    pred = pd.concat(pred_rows, ignore_index=True)
    if pred.duplicated(["pv_id", "arm", "seed_r"]).any():
        raise StopRule("integrity stop (17.3): a site scored twice in one run")
    pred.to_csv(mode.private / PREDICTIONS, index=False)
    feats_ev["gb_cues"].to_parquet(mode.private / EVAL_CUES, index=False)
    art_sha = write_artefact_hashes(mode, attempt)
    _event(mode, "fold0_scoring", attempt, f"scored; frozen artefacts {art_sha[:12]} (reading (10))", freeze_sha)
    del ev, feats_ev, monthly
    gc.collect()
    return _finish(mode, attempt, freeze, freeze_sha, rt, t_start, str(device))


ARTEFACT_HASHES = "pv_fold0_artefact_hashes.json"


def write_artefact_hashes(mode: Mode, attempt: str) -> str:
    """Review R2-m2: hashes of the frozen evaluation artefacts, written once right after scoring."""
    rec = {"attempt_id": attempt, "written_utc": dt.datetime.now(dt.UTC).isoformat(),
           "sha256": {n: sha256_file(mode.private / n) for n in SCORED_ARTEFACTS}}
    p = mode.private / ARTEFACT_HASHES
    p.write_text(json.dumps(rec, indent=1))
    return sha256_file(p)


def verify_artefacts(mode: Mode, attempt: str, freeze: dict) -> None:
    """`finish` uses the artefacts only if they are the ones hashed at scoring and logged (review R2-m2)."""
    p = mode.private / ARTEFACT_HASHES
    if not p.exists():
        raise Refused("artefact hash record missing: the scoring did not finish writing its artefacts")
    rec = json.loads(p.read_text())
    if rec.get("attempt_id") != attempt:
        raise Refused("artefact hash record belongs to another attempt")
    st = stages(mode)
    notes = st[(st["attempt_id"] == attempt) & (st["stage"] == "fold0_scoring")]["note"].astype(str)
    if not notes.str.contains(sha256_file(p)[:12], regex=False).any():
        raise Refused("the artefact hash record differs from the one logged after scoring")
    bad = [n for n, h in rec["sha256"].items() if not (mode.private / n).exists()
           or sha256_file(mode.private / n) != h]
    if bad:
        raise Refused(f"frozen artefacts changed after scoring: {bad}")
    if sha256_file(mode.ckpt / "source_probe.pkl") != freeze.get("source_probe_sha256"):
        raise Refused("source probe checkpoint differs from the model freeze")


def load_scored(mode: Mode, freeze: dict) -> dict:
    """The frozen evaluation artefacts of the private store (reading (10)): no imagery, no label store, no model."""
    missing = [n for n in SCORED_ARTEFACTS if not (mode.private / n).exists()]
    if missing:
        raise Refused(f"frozen evaluation artefacts missing: {missing}")
    table = pd.read_parquet(mode.private / EVAL_TABLE)
    pred = pd.read_csv(mode.private / PREDICTIONS)
    ids = list(table.pv_id)
    runs: dict = {}
    for (arm, r), g in pred.groupby(["arm", "seed_r"], sort=True):
        g = g.set_index("pv_id")
        if set(g.index) != set(ids):
            raise Refused(f"saved predictions incomplete for {arm} r{r}")
        runs.setdefault(arm, []).append(g.loc[ids, "p_pv"].astype(float))
    want = {(m["arm"], m["seed_r"]) for m in freeze["transformers"]} | {(g["arm"], g["seed_r"]) for g in freeze["gb"]}
    if set(pred.groupby(["arm", "seed_r"]).groups) != want:
        raise Refused("saved predictions do not match the model freeze")
    with np.load(mode.private / MONTHLY) as z:
        if list(z["pv_id"].astype(str)) != ids:
            raise Refused("monthly probabilities and the evaluation table differ in site order")
        months = z["months"].astype(str)
        monthly: dict = {}
        for k in sorted((k for k in z.files if "__" in k), key=lambda k: (k.split("__")[0], int(k.split("__")[1]))):
            monthly.setdefault(k.split("__")[0], []).append(z[k])
    probe = pickle.loads((mode.ckpt / "source_probe.pkl").read_bytes())
    return {"table": table, "tg": pd.read_parquet(mode.private / TASKB_TARGETS), "runs": runs, "monthly": monthly,
            "months": months, "cues": pd.read_parquet(mode.private / EVAL_CUES), "probe": probe,
            "extra": json.loads((mode.private / "pv_fold0_eval_extra.json").read_text())
            if (mode.private / "pv_fold0_eval_extra.json").exists() else {}}


def scan_prevalence() -> float:
    prev = pd.read_csv(pv.OUT_DIR / "pv_freeze_checks.csv").set_index("check")["value"]
    return float(prev.get("scan_prevalence_osm_ground_pv_area_share", np.nan))


def _finish(mode, attempt, freeze, freeze_sha, rt, t_start, device, note: str = "",
            partial_detections: Path | None = None) -> dict:
    """Every table, stop rule and reading from the frozen private artefacts only (shared by `run` and `finish`)."""
    cfg = RunConfig(**{k: (tuple(v) if isinstance(v, list) else v) for k, v in freeze["config"].items()})
    sc = load_scored(mode, freeze)
    base, runs, monthly, months, tg = sc["table"], sc["runs"], sc["monthly"], sc["months"], sc["tg"]
    cues_ev, probe = sc["cues"], sc["probe"]
    pi = scan_prevalence()
    t0 = time.time()
    res = {p: evaluate_population(p, base[base.population == p].reset_index(drop=True), runs, pi, cfg)
           for p in POPULATIONS}
    rt["task_a_s"] = time.time() - t0
    summary = pd.DataFrame([r for v in res.values() for r in v["rows"]])
    by = pd.DataFrame([r for v in res.values() for r in v["by"]])
    con = pd.DataFrame([r for v in res.values() for r in v["con"]])
    stop_list = [s for v in res.values() for s in v["stops"]]
    flags = [f"{p}: {f}" for p, v in res.items() for f in v["flags"]]
    within = {}
    if len(summary) and "reading_exploratory" in summary:
        sel = summary[(summary.arm == "sc") & (summary.population == "primary_confuser_negatives")]
        within = dict(zip(sel.population_17_5, sel.reading_exploratory, strict=True))
    if {"works", "does not reach the PV-track bar"} <= set(within.values()):
        flags.append("source dependent (the two 17.5 populations' SC readings disagree)")
    sp = source_probe_eval(probe, cues_ev, base, cfg.n_boot)
    stop_list.append(stop_record("source probe on negatives AUC >= 0.90 (17.3)", "both", "source_probe",
                                 sp["n"], np.isfinite(sp.get("auc", np.nan)),
                                 str(sp.get("reading", "")).startswith("stop"), sp.get("auc", np.nan)))
    if str(sp.get("reading", "")).startswith("flag"):
        flags.append("source probe flag: the per-population readings bind")
    taska_stopped = any(s["fired"] for s in stop_list)

    # ---- Task B: decode, freeze detections, step 1, gate
    t0 = time.time()
    det = decode_detections(monthly, base, months)
    det_path = mode.private / DETECTIONS
    det.to_parquet(det_path, index=False)
    det_sha = sha256_file(det_path)
    (mode.private / DET_FREEZE).write_text(json.dumps({"sha256": det_sha, "attempt_id": attempt,
                                                       "written_utc": dt.datetime.now(dt.UTC).isoformat()}))
    det = pd.read_parquet(det_path)  # review F-m3: everything after the freeze uses the hashed file
    if partial_detections is not None and not det.equals(pd.read_parquet(partial_detections)):
        raise Refused("re-decoded detections differ from those of the interrupted run (review R2-m2)")
    img = pv.evaluate_image_labels(det[det.population_17_5 == POP_PRIMARY], tg) if len(tg) else pd.DataFrame()
    gate_ok, gate_why = pv.timing_gate(img) if len(img) else (False, "no step-1 target")
    for arm in ("sc", "pt"):
        if arm in monthly:
            stop_list.append(taskb_exact_stop(det, tg, arm))
    rt["task_b_s"] = time.time() - t0

    # ---- lead: registry dates only now
    t0 = time.time()
    refs = sorted({i for v in base.lead_refs[base.lead_pop.astype(bool)] for i in json.loads(v)})
    # review F-m3: the detection hash reaches the run log before any registry date is read
    _event(mode, "fold0_scoring", attempt, f"Task B detections frozen {det_sha}; registry dates read next",
           freeze_sha)
    dates = registry_dates(refs, det_path, det_sha)
    lead_rows = []
    for arm in ("sc", "pt"):
        if arm not in monthly:
            continue
        for tau in ((pv.TAU, *pv.TAU_SENS) if arm == "sc" else (pv.TAU,)):
            t, n_noref, n_coll = lead_frame(base, det, dates, arm, tau)
            pops = {}
            for pop in POPULATIONS:
                tp, _, nc = lead_frame(base[base.population == pop], det, dates, arm, tau)
                pops[pop] = (tp, nc)
            nb = cfg.n_boot_lead if (arm == "sc" and tau == pv.TAU) else 0
            lead_rows.append(lead_tables(t, n_noref, gate_ok, gate_why, arm, tau, nb, n_coll, pops))
    lead = pd.concat(lead_rows, ignore_index=True)
    rt["lead_s"] = time.time() - t0
    # reading (14): taska_stopped is fixed before the Task B stops are appended (re-review R2-m4); a timing stop
    # makes the lead readings exploratory and leaves Task A as it is
    timing_stopped = timing_stop_fired(stop_list)
    readings = primary_readings(summary, con, lead, taska_stopped, flags, timing_stopped)
    any_stop = any(s["fired"] for s in stop_list)
    check_pins("completed")

    # ---- tables
    tables = {"taskA_summary": summary, "taskA_by_group": by, "taskA_contrasts": con,
              "source_probe": pd.DataFrame([sp]), "taskB_image": img, "taskB_lead": lead,
              "primary_readings": readings, "stop_rules": pd.DataFrame(stop_list)}
    qt = mode.qt + ("; Task A exploratory (a fold-0 stop rule fired, DV-PV1b)" if taska_stopped else "") + (
        "; lead readings exploratory (Task B timing stop fired, reading (14))" if timing_stopped else "")
    dest = (mode.private / WITHHELD) if any_stop else mode.out
    dest.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df = df.copy()
        df["quantity_type"] = qt
        df.to_csv(dest / f"{OUT_PREFIX}_{name}.csv", index=False)
    rt["total_s"] = time.time() - t_start
    fired = [{k: s[k] for k in ("rule", "population", "arm", "task_a_set")} for s in stop_list if s["fired"]]
    meta = {"task": "PV track fold-0 one-shot scoring, docs/analysis_plan.md 17.5", "quantity_type": qt,
            "dry_run": mode.dry, "attempt_id": attempt, "evaluation_fold": mode.eval_fold,
            "train_folds": list(mode.train_folds), "status": ("stopped: leakage audit required before any fold-0 "
                                                             "number is reported (DV-PV1b); tables withheld in the "
                                                             "private store") if any_stop else "completed",
            "stop_rules_fired": fired, "config": asdict(cfg), "config_frozen": cfg.is_frozen(),
            "model_freeze_sha256": freeze_sha, "section17_sha256": freeze["section17_sha256"],
            "protocol_sha256": freeze["protocol_sha256"], "governing_rows_sha256": freeze["governing_rows_sha256"],
            "label_store_sha256": freeze["label_store_sha256"], "code_commit": freeze["code_commit"],
            "detections_sha256": det_sha, "runtimes_s": {k: round(v, 1) for k, v in rt.items()},
            "transformer_row_epochs": freeze["transformer_row_epochs"], "device": device,
            "platform": platform.platform(), "seed_base": paths.SEED,
            "design_notes": DESIGN_NOTES}
    if not any_stop:
        meta.update({"n_sites": base.groupby("population").size().astype(int).to_dict(),
                     "n_blocks": base.groupby("population").block_id.nunique().astype(int).to_dict(),
                     "flags": flags, "timing_gate": gate_why,
                     "readings": dict(zip(readings.reading, readings.result, strict=True))})
    private_meta = {**meta, "n_sites": base.groupby("population").size().astype(int).to_dict(),
                    "n_blocks": base.groupby("population").block_id.nunique().astype(int).to_dict(), "flags": flags, "stop_rules": stop_list, "timing_gate": gate_why, "extra": sc["extra"],
                    "finish_note": note}
    (mode.private / f"{OUT_PREFIX}_meta_full.json").write_text(json.dumps(private_meta, indent=1, default=str))
    (mode.out / f"{OUT_PREFIX}_meta.json").write_text(json.dumps(meta, indent=1, default=str))
    if any_stop:
        _event(mode, "stopped", attempt, (f"detections {det_sha[:12]}; {note}stop rule(s): " + " | ".join(
            f"{s['rule']} [{s['population']}, {s['arm']}, {s['task_a_set']}]" for s in fired))[:480], freeze_sha)
    else:
        _event(mode, "completed", attempt, (f"detections {det_sha[:12]}; {note}readings: " + "; ".join(
            f"{a}={b}" for a, b in zip(readings.reading, readings.result, strict=True)))[:480], freeze_sha)
    print(f"{meta['status']}; total {rt['total_s']:.0f}s", flush=True)
    return meta


DESIGN_NOTES = [
    ("17.5 populations kept apart for Task A: metrics, readings and stop rules per population; the Task A Holm "
     "readings use the primary population"),
    ("17.3 stop rules applied per 17.5 population (DV-PV1b, reading (1)); AP >= 0.99 on the confuser set of each "
     "population; protocol 5.4.7 macro F1 >= 0.95 (n >= 10, highest single run) on every Task A set (reading (9)); "
     "recall 1.0 in 1-5 MW (n >= 10); Task B step-1 MdAE 0 with >= 90 % exact for SC and PT (n >= 10)"),
    ("GB-mask and GB-cues trained as in 17.2 (reading (2)); source probe fitted on development negatives and applied "
     "to fold-0 negatives of both populations (reading (3))"),
    "a stop withholds every fold-0 table (private store) until the leakage audit; Task B and the lead still run",
    ("lead cohort: both 17.5 populations pooled, duplicate parks (shared registry reference or within 300 m) "
     "collapsed onto the queue row, collapsed count reported; populations as exploratory strata (reading (7))"),
    "lead references: 17.4 rules with DV-PV1f for queue sites whose PV is co-located with a battery",
    ("DV-PV1e tail rule on the lead cohort; if it fires the reading follows reading (8): bound median >= 1 with "
     "adjusted p of bound <= 0 at most 0.05 for supported, else evidence against on P(L <= 0), else inconclusive"),
    ("evaluation table, Task B targets, predictions and monthly probabilities frozen in the private store before "
     "any table is computed; `finish` completes tables from them without new scoring (reading (10))"),
    ("readings (7) to (11) were written after the D8r fold-0 one-shot on the same queue sites (reading (11)); "
     "the one-shot rule of protocol 5.3 is read per track"),
    ("author step-1 targets exclude items with the author's registry_date_exposed flag and items on the ai_v3 "
     "exposure list (conservative, review F-m9)"),
]


# ------------------------------------------------------------------------------------------ recovery, release


def recover(reason: str, log: Path = LOG, ckpt: Path = REAL_CKPT) -> None:
    """Protocol 5.3 recovery after a failure before any fold-0 scoring: rename the freeze, log `recovery`."""
    if (pv_rows(log)["event"] == "fold0_scoring").any():
        raise Refused("fold 0 was already scored: a new run is a second evaluation (protocol Section 11)")
    if not reason.strip():
        raise Refused("recovery needs a reason")
    f = ckpt / "model_freeze.json"
    if f.exists():
        f.rename(ckpt / f"model_freeze.{dt.datetime.now(dt.UTC):%Y%m%dT%H%M%S}.json")
    append_log("recovery", ATTEMPT_PREFIX + uuid.uuid4().hex[:10], reason, log)


def finish(mode: Mode | None = None, author_go: bool = False) -> dict:
    """Reading (10) (review F-M1 b): complete the tables of an attempt that failed after `fold0_scoring`, from the
    frozen private artefacts only (evaluation table, Task B targets, saved predictions and monthly probabilities,
    model freeze). No imagery, label store or model is read and nothing is scored again; this is not a second
    evaluation. The attempt must have a `fold0_scoring` row and no `completed` or `stopped` row."""
    mode = mode or real_mode()
    if not mode.dry and not author_go:
        raise Refused("finish needs --author-go")
    check_pins("finish")
    st = stages(mode)
    scored = st[st["stage"] == "fold0_scoring"]["attempt_id"].unique()
    if len(scored) != 1:
        raise Refused(f"finish needs exactly one scored attempt, found {len(scored)}")
    attempt = str(scored[0])
    done = st[(st["attempt_id"] == attempt) & st["stage"].isin(["completed", "stopped"])]
    if len(done):
        raise Refused(f"attempt {attempt} has a {done['stage'].iloc[0]} row already")
    freeze_path = mode.ckpt / "model_freeze.json"
    if not freeze_path.exists():
        raise Refused("model freeze missing")
    freeze_sha = sha256_file(freeze_path)
    logged = st[(st["attempt_id"] == attempt) & (st["stage"] == "freeze_written")]["freeze_sha256"].astype(str)
    if not logged.eq(freeze_sha).any():
        raise Refused("the model freeze differs from the one logged at freeze_written")
    freeze = json.loads(freeze_path.read_text())
    verify_artefacts(mode, attempt, freeze)
    partial = None
    for name in (DETECTIONS, DET_FREEZE):  # a partial Task B run is redone from the same frozen inputs
        if (mode.private / name).exists():
            dst = mode.private / f"partial_{dt.datetime.now(dt.UTC):%Y%m%dT%H%M%S}_{name}"
            (mode.private / name).rename(dst)
            partial = dst if name == DETECTIONS else partial
    try:
        return _finish(mode, attempt, freeze, freeze_sha, {}, time.time(), "n/a (no scoring)",
                       note="finished from frozen artefacts, reading (10); ", partial_detections=partial)
    except Exception as e:
        _event(mode, "failed", attempt, "finish: " + safe_note(mode, attempt, e), freeze_sha)
        raise


def release(audit: Path, author_go: bool = False, mode: Mode | None = None) -> list[str]:
    """After a stop and its leakage audit: publish the withheld tables with Task A labelled exploratory. The audit
    must be a review under docs/reviews/ that names the attempt id (review F-m4); a log row records the release."""
    mode = mode or real_mode()
    if not author_go:
        raise Refused("release needs --author-go")
    audit = Path(audit)
    if not audit.exists() or not audit.read_text().strip():
        raise Refused(f"no leakage audit at {audit}")
    meta_p = mode.out / f"{OUT_PREFIX}_meta.json"
    meta = json.loads(meta_p.read_text())
    attempt = str(meta["attempt_id"])
    if not mode.dry and not audit.resolve().is_relative_to((paths.DOCS / "reviews").resolve()):
        raise Refused("the leakage audit must be a review under docs/reviews/")
    if attempt not in audit.read_text():
        raise Refused(f"the leakage audit does not name the attempt {attempt}")
    src = mode.private / WITHHELD
    files = sorted(src.glob(f"{OUT_PREFIX}_*.csv"))
    if not files:
        raise Refused("no withheld tables")
    out = []
    for f in files:
        dst = mode.out / f.name
        if dst.exists():
            raise Refused(f"{dst.name} exists already")
        df = pd.read_csv(f)
        df["quantity_type"] = df["quantity_type"].astype(str) + f"; released after the leakage audit {audit.name}"
        df.to_csv(dst, index=False)
        out.append(str(dst))
    full = json.loads((mode.private / f"{OUT_PREFIX}_meta_full.json").read_text())
    rd = pd.read_csv(src / f"{OUT_PREFIX}_primary_readings.csv")
    meta.update({"released_after_audit": str(audit), "released_utc": dt.datetime.now(dt.UTC).isoformat(),
                 "readings": dict(zip(rd.reading, rd.result, strict=True)), "flags": full.get("flags", []),
                 "timing_gate": full.get("timing_gate", ""), "n_sites": full.get("n_sites", {}),
                 "n_blocks": full.get("n_blocks", {})})
    meta_p.write_text(json.dumps(meta, indent=1, default=str))
    _event(mode, "completed", attempt, f"release after the leakage audit {audit.name}: withheld tables published, "
                                       "Task A exploratory")
    return out


# ------------------------------------------------------------------------------------------------- CLI


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("requirements")
    mf = sub.add_parser("manifest")
    mf.add_argument("--author-go", action="store_true")
    r = sub.add_parser("run")
    r.add_argument("--author-go", action="store_true")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--out-dir", type=Path, default=None, help="required with --dry-run (outside results/)")
    r.add_argument("--quick", action="store_true", help="dry run only: one run per arm, 3 epochs, small bootstraps")
    rc = sub.add_parser("recover")
    rc.add_argument("--reason", required=True)
    fn = sub.add_parser("finish", help="complete the tables from frozen private artefacts (reading (10))")
    fn.add_argument("--author-go", action="store_true")
    fn.add_argument("--dry-run-dir", type=Path, default=None, help="finish a dry run in this --out-dir instead")
    rl = sub.add_parser("release")
    rl.add_argument("--author-go", action="store_true")
    rl.add_argument("--audit", type=Path, required=True)
    a = ap.parse_args(argv)
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    try:
        if a.cmd == "check":
            print(json.dumps(check(), indent=1, default=str))
        elif a.cmd == "requirements":
            print(requirements().to_string())
        elif a.cmd == "manifest":
            print(json.dumps({k: v for k, v in write_sample_manifest(a.author_go).items() if k != "shards_sha256"},
                             indent=1))
        elif a.cmd == "recover":
            recover(a.reason)
        elif a.cmd == "finish":
            m = dry_mode(a.dry_run_dir, shared_log=LOG) if a.dry_run_dir is not None else real_mode()
            print(json.dumps(finish(m, a.author_go)["status"]))
        elif a.cmd == "release":
            print("\n".join(release(a.audit, a.author_go)))
        else:
            if a.dry_run:
                if a.out_dir is None:
                    raise SystemExit("--dry-run needs --out-dir")
                mode, cfg = dry_mode(a.out_dir, shared_log=LOG), (quick_config() if a.quick else RunConfig())
            else:
                if a.quick:
                    raise Refused("--quick applies to the dry run only")
                mode, cfg = real_mode(), RunConfig()
            run(mode, author_go=a.author_go, cfg=cfg)
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        sys.exit(2)
    except StopRule as e:
        print(f"STOP: {e}", file=sys.stderr)
        sys.exit(4)


if __name__ == "__main__":
    main()
