"""PV track: built ground-mounted PV from Sentinel time series, labelled by what is visible (docs/dl_plan.md, PV3).

Pre-registered in `docs/analysis_plan.md` Section 17 before any PV model was trained. `freeze` records the SHA-256
of that section and of the fold table; every stage that fits, scores or summarises refuses to start if either changed.
Development evidence on folds 1 to 4 only. Fold 0 is never loaded: queue rows come through `bo.dl.train.load_dev`
(which drops fold 0 and runs `bo.dl.guards.assert_dev_table`), pool and PV1 rows pass `bo.dl.d6b.pool_guard`
(no chip footprint in a fold-0 block, nothing within 2 km of a fold-0 or queue site), and every frame that reaches a
model or a part is checked again (`assert_dev_only`).

Target (Task A): built ground-mounted PV at the end of the series (2026-10) versus no PV, from visibility only
-------------------------------------------------------------------------------------------------------------
* queue sites (development folds): the registered development labeller ai_v3, pass 1 (Sentinel only).
  Positive if the label shows PV with structures visible in the last series month (state UC or Co) and the registry
  identity of the site does not contradict it; negative if the label shows no PV and the registry has no PV at the
  site; registry-planned sites ("In Planung"), "unsure" labels, conflicts and PV not yet built at series end are
  excluded (`queue_visibility_labels`). Registry identity and status enter as a consistency filter only.
* pool sites (D7b): operational registry PV sites matched to an OSM solar polygon (the PV1 class A rule) are
  positive; random and look-alike locations at least 1 km from any OSM solar polygon and any registry PV or battery
  site (the PV1 negative rule) are negative; everything else is unlabelled (pretraining imagery only).
* PV1 fetch list (`data/processed/dl/pv_fetch_list.parquet`, shards in `pv_ee/`): class A positive, N_lookalike and
  N_random negative.
No registry date enters labelling, a model, a threshold or the fold table (circularity guard). `MODEL_INPUT_ARRAYS`
and `SITE_FRAME_COLUMNS` are the allow-lists of what reaches a model; `REGISTRY_DATE_ALLOW` is the only registry
date columns this module may read (registration and commissioning), and only `read_registry_dates`, which refuses
to run before the Task B detections are frozen.

Folds
-----
Queue sites keep their `blocks_v1` fold. Every other site takes the fold of its 50 km block if that block holds a
queue site. Blocks without a fold are linked into components by sites closer than 2 km (single linkage) and the
components are assigned to folds 1 to 4 in a random order (seed `bo.paths.SEED`), each to the fold with the fewest
sites so far (`assign_folds`). Non-queue sites that still lie within 2 km of a site in another fold are dropped.

Arms (Task A): ``sc`` scratch SiteTransformer (D5 configuration, two classes); ``gbt`` HistGradientBoosting on the D5
same-cache yearly summaries, tuned inside each outer split; ``pt`` transformer fine-tuned (default schedule, clip 6)
from an encoder pretrained per split on the PV-track imagery of its training folds plus the pool; ``gb_mask``
shortcut probe (validity-mask features only). Task B decodes the month of first visible PV from per-month prefix
probabilities of the transformer arms (`prefix_pv_proba`, `decode_first_pv`).

Outputs: aggregates in results/dl/pv_*.csv and pv_meta.json; per-site parts, fold table, detections and manifests in
data/processed/dl/pv_parts/ and data/processed/dl/pv_*.parquet (private store); encoders in data/checkpoints/dl/.

CLI (resumable; `run` exits with code 3 while transformer parts remain, so a driver loop restarts the process):
    uv run python -m bo.dl.pv folds          # fold table (no imagery, no model)
    uv run python -m bo.dl.pv population     # label and fold counts (no imagery values, no model)
    uv run python -m bo.dl.pv freeze         # after Section 17 is final: target tables, checks, content hashes
    uv run python -m bo.dl.pv manifest       # after the PV2 fetch; written once and only if the floor is met
    uv run python -m bo.dl.pv gb             # gbt, gb_mask, gb_cues
    uv run python -m bo.dl.pv pretrain --splits 1 2 3 4
    until uv run python -m bo.dl.pv run --arms sc pt --max-parts 2; [ $? -ne 3 ]; do :; done
    uv run python -m bo.dl.pv probe          # source probe (review M3)
    uv run python -m bo.dl.pv summarise
    uv run python -m bo.dl.pv decode         # Task B detections, frozen by hash
    uv run python -m bo.dl.pv lead           # only now registry registration and commissioning dates are read
    uv run python -m bo.dl.pv readings       # Holm over the four confirmatory readings
    uv run python -m bo.dl.pv fold0-sample --author-go   # only under the author's fold-0 go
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
from collections.abc import Iterable
from dataclasses import asdict, replace

import numpy as np
import pandas as pd
import torch

from bo import paths
from bo.dl.data import CACHE_DIR, CHANNELS
from bo.dl.guards import assert_no_registry_columns
from bo.models.guards import LeakageError
from bo.timeline.guard import CircularityError

# ------------------------------------------------------------------------------------------- constants

DEV_FOLDS = (1, 2, 3, 4)
PLAN = paths.DOCS / "analysis_plan.md"
SECTION_START = "## 17. PV track"
SECTION_END = "End of the PV pre-registration."
PARTS = CACHE_DIR / "pv_parts"
FREEZE = PARTS / "plan_freeze.json"
MANIFEST = PARTS / "manifest.json"
FOLDS_FILE = CACHE_DIR / "pv_folds.parquet"  # ids and coordinates: private store
DETECTIONS = CACHE_DIR / "pv_taskb_detections.parquet"
DET_FREEZE = PARTS / "taskb_freeze.json"
TARGETS_FILE = CACHE_DIR / "pv_targets.parquet"  # Task A targets, evaluation strata, lead population (written at freeze)
TASKB_TARGETS_FILE = CACHE_DIR / "pv_taskb_targets.parquet"  # ai_v3 PV milestones (written at freeze)
MANIFEST_FREEZE = PARTS / "manifest_freeze.json"
FOLD0_SAMPLE = CACHE_DIR / "pv_fold0_sample.parquet"  # written only under the author's fold-0 go
TIMING_SAMPLE = CACHE_DIR / "pv1_timing_sample.parquet"  # optional author timing labels (M8)
OUT_DIR = paths.RESULTS / "dl"
SOURCES = ("queue", "pool", "pv_ee")

SERIES_START, SERIES_END = "2017-01", "2026-10"
T0 = "2017-12"  # first month decoded in Task B (12 months of series behind it)
H_START = "2025-11"  # first month of the temporal hold-out window H (plan 4.2: the most recent 12 months)
T_X_REGISTRY = "2026-11"  # registry export month (Gesamtdatenexport of 2026-11-16; bo.timeline.h3.T_X)
LEAD_V_MIN = 24  # primary lead cohort: detected month <= T_x - 24 months (plan 7.3, A79)
PRE_REGISTRY = "2019-01-31"  # A18: commissioned before this, the registration date is backfilled (no L_R)
LEAD_MATCH_M = 300.0  # plan 7.3: a registry match is any unit of the same technology within 300 m, any status
MIN_BUILT_STATE = 2  # label state in the last month: 2 = UC (structures visible), 3 = Co
LINK_M = 2000.0
MATCH_M = 200.0  # PV1 polygon match radius (bo.data.pv_labels.MATCH_M)
MAX_UNC_M = 50.0  # PV1 coordinate uncertainty limit
NEG_MIN_DIST_M = 1000.0  # PV1 negative rule

# Negative groups (evaluation strata only). The primary metric uses the confuser negatives (review pv-prereg M2).
NEG_RANDOM, NEG_LOOKALIKE, NEG_BATTERY, NEG_PILOT, NEG_OTHER = "random_land", "lookalike", "battery_site", "pilot", "other"
CONFUSER_GROUPS = (NEG_LOOKALIKE, NEG_BATTERY, NEG_PILOT)
CHIP_KM2 = (32 * 10.0 / 1000.0) ** 2  # one 32 px chip at 10 m: the scan cell of the FP per 1,000 km2 projection

# Manifest floor (review M6): PV1 classes fetched with a valid layout, and confuser negatives over all sources.
FLOOR_PV1_SHARE = 0.75  # of every listed PV1 label class (A 400, N_lookalike 100, N_random 100)
FLOOR_PV1_POS = 300
FLOOR_PV1_POS_PER_FOLD = 60
FLOOR_LOOKALIKE = 150  # OSM look-alike negatives with data, all sources, folds 1 to 4

# Fold-0 PV1 sample (review B2): fixed now, drawn only under the author's fold-0 go.
FOLD0_MIN_DIST_M = 5000.0
FOLD0_SIZES = {("A", "1-5 MW"): 40, ("A", "5-20 MW"): 40, ("A", "20-100 MW"): 40, ("A", ">=100 MW"): 40,
               ("N_lookalike", None): 50, ("N_random", None): 25}
TIMING_SAMPLE_N = 30

# Source and label-selection checks (review M1, M3).
SOURCE_AUC_FLAG, SOURCE_AUC_STOP = 0.70, 0.90
LABEL_SELECTION_GAP = 0.20

# Multiplicity (review M5): Holm over the confirmatory readings at family-wise 0.05 (two-sided scale).
HOLM_ALPHA = 0.05
PRIMARY_READINGS = ("taskA_sc_works", "taskA_sc_minus_gbt", "lead_L_R", "lead_L_C")
ADJ_LEVEL = 1 - HOLM_ALPHA / len(PRIMARY_READINGS)  # Bonferroni level for the "evidence against" bounds

FPR_TARGET = 0.05
WORKS_POINT, WORKS_LOWER = 0.80, 0.60  # PV-track bar adapted from the H1 bars of plan 7.1 (A82); see Section 17.3
MEANINGFUL = 0.05
TIE = 0.01
TAU = 0.5
TAU_SENS = (0.3, 0.7)
CAP_MONTHS = 12
MONTHS_INDEX_T0 = 11  # position of T0 (2017-12) on the 2017-01 .. 2026-10 axis; checked against the cache at run time
SEEDS_R = (20, 21, 22, 23, 24)  # sc, gbt, gb_mask
SEEDS_PT = (20, 21, 22)
PRIOR_SEED_OFFSETS = frozenset({0, 1, 2, 3, 10, 11, 12, 13, 14})
N_BOOT = 2000
N_BOOT_PRIMARY = 10_000
MC_REPEATS = 10
MC_SEED_OFFSET = 1000
DROP_MAX = 0.05
MIN_N, MIN_BLOCKS = 10, 5
STOP_AP_QUEUE = 0.99
STOP_DELTA = 0.25
CLIP_PT = 6.0
TF_ARMS = ("sc", "pt")
GB_ARMS = ("gbt", "gb_mask", "gb_cues")
ARMS = (*TF_ARMS, *GB_ARMS)
CUE_ARMS = ("gb_mask", "gb_cues")  # shortcut probes, never a detector

# Circularity guard: allow-lists.
MODEL_INPUT_ARRAYS = ("x", "mask")
SITE_FRAME_COLUMNS = ("pv_id", "source", "fold", "block_id", "target")
CUE_COLUMNS = ("acq_s1_relative_orbit", "acq_s1_ascending", "loc_x3035", "loc_y3035")  # probes only
REGISTRY_DATE_ALLOW = ("reg_registration_date_first", "reg_commissioning_date_first")
REGISTRY_ID_COLUMNS = ("site_id", "technology", "lat", "lon", "net_kw", "reg_status", "coord_unc_m")
QT = ("detected (model output from imagery); PV track, development folds 1 to 4, fold 0 never loaded; "
      "spatial guard only (DLA2: no 12-month temporal hold-out in fitting)")
CODE_FILES = {"pv_py": paths.REPO_ROOT / "src" / "bo" / "dl" / "pv.py",
              "pv_labels_py": paths.REPO_ROOT / "src" / "bo" / "data" / "pv_labels.py"}


# ---------------------------------------------------------------------------------------------- guards


def assert_new_seeds(seeds: Iterable[int]) -> None:
    clash = set(seeds) & PRIOR_SEED_OFFSETS
    if clash:
        raise ValueError(f"seed offsets {sorted(clash)} were used before the PV track")


def assert_splits_dev(splits: Iterable[int]) -> None:
    if any(int(k) not in DEV_FOLDS for k in splits):
        raise LeakageError("only development folds 1 to 4 are allowed; fold 0 is held out")


def assert_dev_only(frame: pd.DataFrame) -> None:
    """Every row of a frame that reaches a model, a part or a table has a development fold."""
    if "fold" in frame:
        f = pd.to_numeric(frame["fold"], errors="coerce")
        if f.isna().any() or (~f.isin(DEV_FOLDS)).any():
            raise LeakageError("PV track: a row without a development fold (fold 0 or missing)")
    if "role" in frame and (frame["role"] == "test").any():
        raise LeakageError("PV track: test-role rows")


def assert_model_inputs(names: Iterable[str]) -> list[str]:
    """Model inputs are the imagery arrays (and features computed from them) or the site frame keys; nothing else."""
    from bo.dl.train import gb_feature_names

    names = [str(c) for c in names]
    allowed = (set(MODEL_INPUT_ARRAYS) | set(SITE_FRAME_COLUMNS) | set(gb_feature_names()) | set(MASK_FEATURES)
               | set(CUE_COLUMNS))
    bad = [c for c in names if c not in allowed]
    if bad:
        raise CircularityError(f"PV model inputs not on the allow-list: {bad[:5]}")
    assert_no_registry_columns(names, "PV model input")
    return names


def site_frame(table: pd.DataFrame) -> pd.DataFrame:
    """The part of the site table that may reach a model (keys and target), checked against both lists."""
    out = table[list(SITE_FRAME_COLUMNS)]
    assert_model_inputs(out.columns)
    assert_dev_only(out)
    return out


def _mask_feature_names() -> tuple[str, ...]:
    base = ["s2_valid_months", "s1_valid_months", "s2_full_months", "s2_partial_month_share",
            "s1_partial_month_share", "s2_mean_valid_frac", "s1_mean_valid_frac", "s2_centre_minus_chip",
            "s1_centre_minus_chip", "s2_first_valid", "s1_first_valid"]
    for yr in range(2017, 2027):
        base += [f"s2_valid_share_{yr}", f"s1_valid_share_{yr}"]
    return tuple(base)


MASK_FEATURES = _mask_feature_names()


# -------------------------------------------------------------------------------------- freeze records


def section_text(text: str | None = None) -> str:
    text = PLAN.read_text() if text is None else text
    a = text.index(SECTION_START)
    b = text.index(SECTION_END, a) + len(SECTION_END)
    return text[a:b]


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def file_sha(path) -> str:
    return sha256_bytes(path.read_bytes())


def frozen_files() -> dict:
    """Every file whose content the PV-track results depend on (review pv-prereg M4): the fold table, the target
    tables written at the freeze, the two code files, and the upstream inputs (registry, OSM, fetch list, pool list,
    fold-0 candidates, block table). Content hashes; a change in any of them stops every later stage."""
    from bo.data import pv_labels
    from bo.dl import pv_ee
    from bo.dl.pool_ee import SITES as POOL_SITES

    return {"folds": FOLDS_FILE, "targets": TARGETS_FILE, "taskb_targets": TASKB_TARGETS_FILE, **CODE_FILES,
            "registry_sites": paths.PROCESSED / "registry" / "registry_sites.parquet",
            "osm_solar_farms": pv_labels.SOLAR_FARMS, "pv1_fetch_list": pv_ee.FETCH_LIST, "pool_sites": POOL_SITES,
            "fold0_candidates": pv_labels.HELD_OUT, "blocks_v1": paths.PROCESSED / "splits" / "blocks_v1.parquet"}


def hash_files(files: dict) -> dict:
    missing = [k for k, p in files.items() if not p.exists()]
    if missing:
        raise RuntimeError(f"files missing at the freeze: {missing}")
    return {k: file_sha(p) for k, p in files.items()}


def verify_hashes(expected: dict, files: dict) -> None:
    """Raise if any frozen file is missing, unlisted or changed (content hash)."""
    for name, sha in expected.items():
        p = files.get(name)
        if p is None or not p.exists():
            raise RuntimeError(f"frozen file '{name}' is missing; log a deviation first")
        if file_sha(p) != sha:
            raise RuntimeError(f"frozen file '{name}' ({p.name}) changed after the freeze; log a deviation first")


def freeze(write_tables: bool = True) -> dict:
    """Write the freeze record once (refuses if any PV part already exists). With `write_tables` the Task A and Task B
    target tables are written first (once) from the live label inputs; later stages read only these tables."""
    if FREEZE.exists():
        return json.loads(FREEZE.read_text())
    PARTS.mkdir(parents=True, exist_ok=True)
    if any(PARTS.glob("*_split*.csv")):
        raise RuntimeError("PV parts exist before the freeze record")
    if not FOLDS_FILE.exists():
        raise RuntimeError("no fold table: run `python -m bo.dl.pv folds` first")
    if write_tables:
        write_target_tables()
        write_freeze_checks()
    files = frozen_files()
    rec = {"section": "docs/analysis_plan.md Section 17", "section_sha256": sha256_bytes(section_text().encode()),
           "plan_mtime_utc": dt.datetime.fromtimestamp(PLAN.stat().st_mtime, dt.UTC).isoformat(),
           "files": hash_files(files), "frozen_at_utc": dt.datetime.now(dt.UTC).isoformat()}
    FREEZE.write_text(json.dumps(rec, indent=1))
    return rec


def check_freeze(require_manifest: bool = False) -> dict:
    """Refuse to continue if Section 17, any frozen file or (with `require_manifest`) the manifest changed, or if the
    manifest does not meet the floor."""
    if not FREEZE.exists():
        raise RuntimeError("no PV freeze record: run `python -m bo.dl.pv freeze` after Section 17 is final")
    rec = json.loads(FREEZE.read_text())
    if sha256_bytes(section_text().encode()) != rec["section_sha256"]:
        raise RuntimeError("docs/analysis_plan.md Section 17 changed after the freeze; log a deviation first")
    verify_hashes(rec["files"], frozen_files())
    if require_manifest:
        if not MANIFEST.exists() or not MANIFEST_FREEZE.exists():
            raise RuntimeError("no manifest: run `python -m bo.dl.pv manifest` (after the fetch) before any fit")
        m = json.loads(MANIFEST_FREEZE.read_text())
        if file_sha(MANIFEST) != m["manifest_sha256"] or m["freeze_sha256"] != file_sha(FREEZE):
            raise RuntimeError("the manifest changed or was written under another freeze record")
        unmet = manifest_floor(json.loads(MANIFEST.read_text())["completeness"])
        if unmet:
            raise RuntimeError("manifest below the pre-registered floor: " + "; ".join(unmet))
    return rec


# ------------------------------------------------------------------------------------------ labels


def registry_pv_identity(technology, reg_colocated) -> bool:
    """Registry says PV is at the queue site: a ground PV site, or a battery site co-located with PV."""
    return technology == "ground_pv" or (technology == "battery" and reg_colocated is True)


def label_pv_state(row: pd.Series | dict, months: np.ndarray) -> str:
    """Visibility answer of one pass-1 label for PV at the end of the series.

    ``unsure`` (no usable class), ``absent`` (no PV in the label), ``built`` (PV state at the last month is at least
    MIN_BUILT_STATE for certain), ``not_built_at_end`` (otherwise). Reads only class, co-location and PV events."""
    from bo.dl.d9 import state_bounds
    from bo.labelling.schema import active_techs

    row = pd.Series(row)
    sc = str(row.get("site_class", ""))
    if sc in ("unsure", "", "nan", "None"):
        return "unsure"
    if "pv" not in active_techs(sc, str(row.get("colocated", "") or "none")):
        return "absent"
    lo, _ = state_bounds(row, "pv", months)
    return "built" if int(lo[-1]) >= MIN_BUILT_STATE else "not_built_at_end"


def queue_visibility_labels(strata: pd.DataFrame, labels: pd.DataFrame, months: np.ndarray,
                            pure: bool = False, registry_decides: bool = False) -> pd.DataFrame:
    """Task A target per development queue site (1 PV, 0 no PV, NaN excluded) with the rule that decided it and the
    label's own answer (`label_state`: built, absent, unsure, not_built_at_end, no_label).

    `strata`: queue_id, technology, reg_status, reg_colocated (identity and status: filters only, never inputs).
    `labels`: ai_v3 pass-1 rows keyed by queue_id. Sensitivities (evaluation only): `pure=True`, the label alone
    decides (conflicts take the label's answer); `registry_decides=True`, conflicts take the registry's answer.
    Registry-planned sites stay excluded in every mode."""
    if pure and registry_decides:
        raise ValueError("pure and registry_decides are exclusive")
    lab = labels.set_index("queue_id") if len(labels) else pd.DataFrame()
    rows = []
    for _, s in strata.iterrows():
        q = s["queue_id"]
        reg_pv = registry_pv_identity(s.get("technology"), s.get("reg_colocated"))
        st = label_pv_state(lab.loc[q], months) if q in lab.index else "no_label"
        if s.get("reg_status") == "In Planung":
            rows.append((q, np.nan, "registry_planned", st))
            continue
        if st == "no_label":
            rows.append((q, np.nan, "no_label", st))
        elif st == "unsure":
            rows.append((q, np.nan, "label_unsure", st))
        elif st == "not_built_at_end":
            rows.append((q, np.nan, "pv_not_built_at_series_end", st))
        elif st == "built":
            if reg_pv or pure:
                rows.append((q, 1.0, "label_pv_built", st))
            else:
                rows.append((q, 0.0 if registry_decides else np.nan, "conflict_label_pv_registry_none", st))
        else:
            if not reg_pv or pure:
                rows.append((q, 0.0, "label_no_pv", st))
            else:
                rows.append((q, 1.0 if registry_decides else np.nan, "conflict_registry_pv_label_none", st))
    return pd.DataFrame(rows, columns=["pv_id", "target", "label_rule", "label_state"])


def neg_group(source: str, category) -> str:
    """Evaluation stratum of a negative (never a model input): random land, OSM look-alike, battery site, pilot."""
    c = str(category)
    if (source == "queue" and c.startswith("random_negative")) or (source == "pool" and c.startswith("random_land")) \
            or (source == "pv_ee" and c.startswith("N_random")):
        return NEG_RANDOM
    if (source == "queue" and c.startswith("hard_negative")) or (source == "pool" and c.startswith("osm_")) \
            or (source == "pv_ee" and c.startswith("N_lookalike")):
        return NEG_LOOKALIKE
    if source == "queue" and c.startswith("positive_battery"):
        return NEG_BATTERY
    if source == "queue" and c.startswith("pilot"):
        return NEG_PILOT
    return NEG_OTHER


def pv1_labels(fetch: pd.DataFrame) -> pd.DataFrame:
    """PV1 fetch list: class A positive, N_lookalike and N_random negative, anything else excluded."""
    m = {"A": (1.0, "pv1_class_A"), "N_lookalike": (0.0, "pv1_negative_lookalike"),
         "N_random": (0.0, "pv1_negative_random")}
    t = fetch["label_class"].map(lambda c: m.get(c, (np.nan, "pv1_other_class")))
    from bo.dl.pv_ee import pool_id

    return pd.DataFrame({"pv_id": fetch["site_id"].map(pool_id).to_numpy(), "target": [a for a, _ in t],
                         "label_rule": [b for _, b in t]})


def pool_visibility_labels(pool: pd.DataFrame, matched: np.ndarray, far: np.ndarray) -> pd.DataFrame:
    """Pool sites by the PV1 rules. `matched`: operational registry PV site with coordinate uncertainty <= 50 m within
    200 m of an OSM solar polygon; `far`: at least 1 km from every OSM solar polygon and registry PV or battery site."""
    rows = []
    for (_, r), m, f in zip(pool.iterrows(), matched, far, strict=True):
        kind = str(r["kind"])
        if r["stratum"] == "registry_ground_pv":
            if "In Planung" in kind:
                rows.append((r["pool_id"], np.nan, "registry_planned"))
            elif m:
                rows.append((r["pool_id"], 1.0, "pool_pv_osm_matched"))
            else:
                rows.append((r["pool_id"], np.nan, "pool_pv_not_osm_matched"))
        elif r["stratum"] in ("random_land", "osm_look_alike"):
            rows.append((r["pool_id"], 0.0, "pool_negative_far") if f else (r["pool_id"], np.nan, "pool_negative_near"))
        else:
            rows.append((r["pool_id"], np.nan, "pool_battery_no_pv_evidence"))
    return pd.DataFrame(rows, columns=["pv_id", "target", "label_rule"])


# -------------------------------------------------------------------------------------- site list, folds


def _cap_from_kind(kind: str) -> str | None:
    part = str(kind).split("|")
    if len(part) < 3:
        return None
    return {"1-5": "1-5 MW", "5-20": "5-20 MW", "20-100": "20-100 MW", ">=100": ">=100 MW"}.get(part[2])


def site_list() -> pd.DataFrame:
    """All listed PV-track sites (development queue, pool, PV1 fetch list) with source, block, fixed queue fold,
    EPSG:3035 coordinates, registry reference and evaluation strata. Fold-0 queue rows are dropped first; pool and
    PV1 lists must pass the pool exclusion guard."""
    from bo.dl import pv_ee
    from bo.dl.d6b import pool_guard
    from bo.dl.data import site_table
    from bo.dl.guards import assert_dev_table
    from bo.dl.pool_ee import SITES as POOL_SITES
    from bo.dl.pool_ee import block_ids, to_3035

    t = site_table()
    dev = t[t["fold"].isin(DEV_FOLDS)].reset_index(drop=True)
    assert_dev_table(dev)
    q = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1.parquet",
                        columns=["queue_id", "lon", "lat", "osm_category"])
    st = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1_strata.parquet",
                         columns=["queue_id", "site_id", "stratum"])
    dev = dev.merge(q, on="queue_id", how="left", validate="1:1").merge(st[["queue_id", "site_id"]], on="queue_id",
                                                                        how="left", validate="1:1")
    qrows = pd.DataFrame({"pv_id": dev.queue_id, "source": "queue", "lon": dev.lon, "lat": dev.lat,
                          "block_id": dev.block_id.astype(str), "fold": dev.fold.astype(float),
                          "registry_ref": dev.site_id, "cap_class": dev.reg_size_class,
                          "category": dev.stratum.where(dev.osm_category.isna(),
                                                        dev.stratum + "|" + dev.osm_category.astype(str))})
    pool = pd.read_parquet(POOL_SITES)
    pool_guard(pool)
    px, py = to_3035(pool.lon, pool.lat)
    prow = pd.DataFrame({"pv_id": pool.pool_id, "source": "pool", "lon": pool.lon, "lat": pool.lat,
                         "block_id": block_ids(px, py), "fold": np.nan,
                         "registry_ref": [p[4:] if p.startswith("reg_") else None for p in pool.pool_id],
                         "cap_class": pool.kind.map(_cap_from_kind), "category": pool.kind})
    fl = pd.read_parquet(pv_ee.FETCH_LIST)
    pv_ee.guard(fl)
    fx, fy = to_3035(fl.lon, fl.lat)
    cat = fl.label_class.astype(str).where(fl.osm_category.isna(), fl.label_class.astype(str) + "|" + fl.osm_category.astype(str))
    frow = pd.DataFrame({"pv_id": fl.site_id.map(pv_ee.pool_id), "source": "pv_ee", "lon": fl.lon, "lat": fl.lat,
                         "block_id": block_ids(fx, fy), "fold": np.nan, "registry_ref": fl.site_id,
                         "cap_class": fl.cap_class, "category": cat})
    out = pd.concat([qrows, prow, frow], ignore_index=True)
    if out.pv_id.duplicated().any():
        raise ValueError("duplicate PV-track ids across sources")
    x, y = to_3035(out.lon, out.lat)
    out["x"], out["y"] = x, y
    return out


def _block_fold_table() -> dict[str, int]:
    b = pd.read_parquet(paths.PROCESSED / "splits" / "blocks_v1.parquet", columns=["block_id", "fold"])
    n = b.groupby("block_id")["fold"].nunique()
    if (n > 1).any():
        raise LeakageError("a 50 km block holds two folds in blocks_v1")
    return {str(k): int(v) for k, v in b.drop_duplicates("block_id").set_index("block_id")["fold"].items()}


def assign_folds(sites: pd.DataFrame, block_fold: dict[str, int], seed: int = paths.SEED,
                 link_m: float = LINK_M) -> pd.DataFrame:
    """Fold per site (see module docstring). `sites`: pv_id, source, block_id, x, y (EPSG:3035 m), fold (queue rows:
    their fixed development fold; NaN otherwise). Adds fold, fold_source, dropped, drop_reason."""
    from scipy.spatial import cKDTree

    s = sites.reset_index(drop=True).copy()
    s["block_id"] = s["block_id"].astype(str)
    is_q = s["source"].eq("queue").to_numpy()
    if (is_q & ~pd.to_numeric(s["fold"], errors="coerce").isin(DEV_FOLDS)).any():
        raise LeakageError("queue rows must carry a development fold (fold 0 never enters the PV track)")
    f0 = {b for b, f in block_fold.items() if int(f) == 0}
    if (~is_q & s["block_id"].isin(f0)).any():
        raise LeakageError("a pool or PV1 site lies in a fold-0 block")
    for b, g in s[is_q].groupby("block_id"):
        if block_fold.get(b) is not None and (g["fold"].astype(int) != block_fold[b]).any():
            raise LeakageError(f"queue fold differs from the block table in block {b}")

    blocks = sorted(set(s["block_id"]))
    parent = {b: b for b in blocks}

    def find(b):
        while parent[b] != b:
            parent[b] = parent[parent[b]]
            b = parent[b]
        return b

    xy = s[["x", "y"]].to_numpy(float)
    pairs = cKDTree(xy).query_pairs(link_m, output_type="ndarray") if len(s) > 1 else np.zeros((0, 2), int)
    bid = s["block_id"].to_numpy()
    for i, j in pairs:
        a, b = find(bid[i]), find(bid[j])
        if a != b:
            parent[max(a, b)] = min(a, b)
    comps: dict[str, list[str]] = {}
    for b in blocks:
        comps.setdefault(find(b), []).append(b)

    fold_of = {b: block_fold[b] for b in blocks if b in block_fold}
    how = {b: "block_table" for b in fold_of}
    free = []
    for members in comps.values():
        ex = sorted({fold_of[b] for b in members if b in fold_of})
        if not ex:
            free.append(sorted(members))
        else:
            for b in members:
                if b not in fold_of:
                    fold_of[b], how[b] = ex[0], "linked_to_block_with_fold"
    n_in = s["block_id"].value_counts()
    counts = {k: 0 for k in DEV_FOLDS}
    for b, f in fold_of.items():
        counts[f] += int(n_in.get(b, 0))
    free = sorted(free)
    for ci in np.random.default_rng(seed).permutation(len(free)):
        members = free[ci]
        k = min(DEV_FOLDS, key=lambda f: (counts[f], f))
        for b in members:
            fold_of[b], how[b] = k, "assigned_by_seed"
        counts[k] += int(sum(n_in.get(b, 0) for b in members))
    s["fold"] = np.where(is_q, s["fold"], s["block_id"].map(fold_of)).astype(int)
    s["fold_source"] = np.where(is_q, "block_table", s["block_id"].map(how))
    drop = np.zeros(len(s), bool)
    f = s["fold"].to_numpy()
    for i, j in pairs:
        if f[i] != f[j]:
            if is_q[i] and is_q[j]:
                raise LeakageError("two queue sites within 2 km in different folds")
            drop[i] |= not is_q[i]
            drop[j] |= not is_q[j]
    s["dropped"] = drop
    s["drop_reason"] = np.where(drop, "within_2km_of_other_fold", "")
    keep = ~drop
    assert_no_cross_fold_neighbours(xy[keep], f[keep], link_m)
    return s


def assert_no_cross_fold_neighbours(xy: np.ndarray, folds: np.ndarray, link_m: float = LINK_M) -> None:
    from scipy.spatial import cKDTree

    if len(xy) < 2:
        return
    p = cKDTree(xy).query_pairs(link_m, output_type="ndarray")
    if len(p) and (folds[p[:, 0]] != folds[p[:, 1]]).any():
        raise LeakageError("sites within 2 km in different folds")


def build_folds(write: bool = True) -> pd.DataFrame:
    if write and FOLDS_FILE.exists():
        raise RuntimeError(f"{FOLDS_FILE.name} exists; the fold table is written once (delete only with a deviation)")
    s = assign_folds(site_list(), _block_fold_table())
    if write:
        FOLDS_FILE.parent.mkdir(parents=True, exist_ok=True)
        s.to_parquet(FOLDS_FILE, index=False)
        c = (s.groupby(["source", "fold", "fold_source", "dropped"]).size().rename("n_sites").reset_index())
        c["quantity_type"] = "observed (site list composition; no imagery, no model)"
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        c.to_csv(OUT_DIR / "pv_fold_counts.csv", index=False)
    return s


def load_folds() -> pd.DataFrame:
    s = pd.read_parquet(FOLDS_FILE)
    s = s[~s["dropped"]].reset_index(drop=True)
    assert_dev_only(s)
    assert_no_cross_fold_neighbours(s[["x", "y"]].to_numpy(float), s["fold"].to_numpy())
    return s


# --------------------------------------------------------------------------- evidence for pool labels


def osm_registry_matches() -> pd.DataFrame:
    """(site_id, osm_id, mw) of operational registry ground PV sites with coordinate uncertainty <= 50 m inside or
    within 200 m of an OSM solar polygon (the PV1 class A match). No registry date column is read."""
    import geopandas as gpd

    from bo.data.pv_labels import METRIC, SOLAR_FARMS, load_registry_pv, match_polygons

    reg = load_registry_pv()
    reg = reg[(reg.reg_status == "In Betrieb") & (reg.coord_unc_m <= MAX_UNC_M) & reg.lat.notna()
              & reg.lon.notna()].reset_index(drop=True)
    osm = gpd.read_parquet(SOLAR_FARMS)
    pts = gpd.GeoDataFrame(reg, geometry=gpd.points_from_xy(reg.lon, reg.lat), crs=4326).to_crs(METRIC)
    m = match_polygons(osm.to_crs(METRIC), pts, MATCH_M)
    return pd.DataFrame({"site_id": reg.site_id.to_numpy()[m.pt_idx.to_numpy()],
                         "osm_id": osm.osm_id.to_numpy()[m.poly_idx.to_numpy()],
                         "mw": reg.mw.to_numpy()[m.pt_idx.to_numpy()]})


def negative_forbid_xy() -> np.ndarray:
    """Points a negative must stay 1 km from (as `bo.data.pv_labels.make_candidates`): every registry site,
    every OSM solar centroid and every 5th polygon vertex, EPSG:3035."""
    import geopandas as gpd

    from bo.data.pv_labels import METRIC, SOLAR_FARMS, xy_3035

    reg = pd.read_parquet(paths.PROCESSED / "registry" / "registry_sites.parquet", columns=["lat", "lon"]).dropna()
    osm = gpd.read_parquet(SOLAR_FARMS)
    om = osm.to_crs(METRIC)
    verts = np.vstack([np.asarray(g.exterior.coords)[:, :2] for g in om.geometry.explode(index_parts=False)
                       if g.geom_type == "Polygon"])
    return np.vstack([xy_3035(reg.lon, reg.lat), xy_3035(osm.lon, osm.lat), verts[::5]])


def pool_evidence(pool: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    from bo.data.pv_labels import far_from, xy_3035

    ids = set(osm_registry_matches()["site_id"])
    matched = np.array([str(p)[4:] in ids if str(p).startswith("reg_") else False for p in pool.pool_id])
    far = far_from(xy_3035(pool.lon, pool.lat), negative_forbid_xy(), NEG_MIN_DIST_M)
    return matched, far


def task_a_labels(sites: pd.DataFrame, pure: bool = False, registry_decides: bool = False) -> pd.DataFrame:
    """Target and label rule for every site of the fold table (queue, pool, PV1). Live inputs: used before the
    freeze only (composition counts and the frozen target table); later stages read `TARGETS_FILE`."""
    from bo.dl import pv_ee
    from bo.dl.d9 import LABELLER, dev_labels, month_axis
    from bo.dl.pool_ee import SITES as POOL_SITES

    strata = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1_strata.parquet",
                             columns=["queue_id", "technology", "reg_status", "reg_colocated"])
    strata = strata[strata.queue_id.isin(sites.loc[sites.source == "queue", "pv_id"])]
    lab = dev_labels(LABELLER)
    q = queue_visibility_labels(strata, lab, month_axis(), pure=pure, registry_decides=registry_decides)
    pool = pd.read_parquet(POOL_SITES)
    pool = pool[pool.pool_id.isin(sites.pv_id)].reset_index(drop=True)
    matched, far = pool_evidence(pool)
    p = pool_visibility_labels(pool, matched, far)
    f = pv1_labels(pd.read_parquet(pv_ee.FETCH_LIST))
    out = pd.concat([q, p, f], ignore_index=True)
    out = sites[["pv_id"]].merge(out, on="pv_id", how="left", validate="1:1")
    out["label_rule"] = out["label_rule"].fillna("no_rule")
    assert_no_registry_columns(["pv_id", "target"], "Task A target frame")
    return out


def lead_population(t: pd.DataFrame) -> np.ndarray:
    """Sites with ground-mounted PV visible at series end, whatever the registry says (review B1): Task A positives,
    plus queue sites whose label shows built PV but which are registry-planned or have no registry PV."""
    vis_excluded = t["label_state"].eq("built") & t["label_rule"].isin(
        ["registry_planned", "conflict_label_pv_registry_none"])
    return (t["target"].eq(1) | vis_excluded).to_numpy()


def build_target_table(sites: pd.DataFrame) -> pd.DataFrame:
    """The frozen target table (review M4): Task A target and its sensitivities, negative group, the registry+OSM
    population (M1) and the lead population with its registry references and sampling flags (B1). Registry
    identity, status and position only; no registry date is read here."""
    from scipy.spatial import cKDTree

    from bo.data.pv_labels import load_registry_pv, xy_3035
    from bo.dl.pool_ee import to_3035

    t = sites[["pv_id", "source", "fold", "block_id", "registry_ref", "cap_class", "category", "lon", "lat"]].copy()
    t = t.merge(task_a_labels(sites), on="pv_id", validate="1:1")
    t["target_pure"] = t[["pv_id"]].merge(task_a_labels(sites, pure=True), on="pv_id")["target"].to_numpy()
    t["target_label_conflict_flip"] = t[["pv_id"]].merge(task_a_labels(sites, registry_decides=True), on="pv_id")["target"].to_numpy()
    t["neg_group"] = [neg_group(s, c) if y == 0 else "" for s, c, y in zip(t.source, t.category, t.target, strict=True)]
    strata = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1_strata.parquet",
                             columns=["queue_id", "technology"]).rename(columns={"queue_id": "pv_id"})
    t = t.merge(strata.rename(columns={"technology": "queue_technology"}), on="pv_id", how="left", validate="1:1")
    osm = osm_registry_matches()
    osm_ids = set(osm.site_id)
    is_q = t.source.eq("queue")
    t["reg_osm_positive"] = np.where(is_q, t.registry_ref.isin(osm_ids) & t.queue_technology.eq("ground_pv"),
                                     t.target.eq(1))
    t["lead_pop"] = lead_population(t)
    reg = load_registry_pv()  # ground PV, any status; no date column (assert_no_registry_dates)
    reg = reg[reg.lat.notna() & reg.lon.notna()].reset_index(drop=True)
    tree = cKDTree(xy_3035(reg.lon, reg.lat))
    by_poly = osm.groupby("osm_id")["site_id"].apply(list).to_dict()
    refs = []
    for _, r in t.iterrows():
        if not r.lead_pop:
            refs.append([])
        elif r.source == "pv_ee":
            refs.append(sorted(by_poly.get(r.registry_ref, [])))
        elif r.source == "pool":
            refs.append([r.registry_ref] if isinstance(r.registry_ref, str) else [])
        else:
            x, y = to_3035(np.array([r.lon]), np.array([r.lat]))
            near = reg.site_id.to_numpy()[tree.query_ball_point([float(x[0]), float(y[0])], LEAD_MATCH_M)].tolist()
            own = [r.registry_ref] if (isinstance(r.registry_ref, str) and r.queue_technology == "ground_pv") else []
            refs.append(sorted(set(own) | set(near)))
    t["lead_refs"] = [json.dumps(v) for v in refs]
    # sampling: rows drawn from the registry are right-truncated at the snapshot (plan 7.3)
    t["registry_sampled"] = np.where(is_q, t.queue_technology.eq("ground_pv") & t.registry_ref.notna(), True)
    t["selected_operational"] = ~is_q  # pool and PV1 positives require an operational registry site
    out = t.drop(columns=["lon", "lat"])
    assert_no_registry_columns(["pv_id", "target", "target_pure", "target_label_conflict_flip"], "frozen target table")
    return out


def write_target_tables() -> None:
    """Write the Task A and Task B target tables once (before the freeze record is written)."""
    if TARGETS_FILE.exists() or TASKB_TARGETS_FILE.exists():
        raise RuntimeError("target tables exist; they are written once at the freeze")
    t = build_target_table(load_folds())
    t.to_parquet(TARGETS_FILE, index=False)
    taskb_targets().to_parquet(TASKB_TARGETS_FILE, index=False)


def frozen_targets() -> pd.DataFrame:
    """The frozen target table (the caller has run `check_freeze`)."""
    return pd.read_parquet(TARGETS_FILE)


def cross_fold_pairs(xy: np.ndarray, folds: np.ndarray, d_m: float) -> int:
    from scipy.spatial import cKDTree

    if len(xy) < 2:
        return 0
    p = cKDTree(xy).query_pairs(d_m, output_type="ndarray")
    return int((folds[p[:, 0]] != folds[p[:, 1]]).sum()) if len(p) else 0


def write_freeze_checks() -> pd.DataFrame:
    """Composition checks written at the freeze (no imagery, no model): cross-fold pairs within 2, 5 and 10 km
    (review m1), share of PV1 chips whose centre lies inside their OSM polygon (m5), and the OSM ground-PV area share
    of German land used as scan prevalence for the reweighted precision (M2; modelled)."""
    import geopandas as gpd
    from shapely.geometry import Point

    from bo.data.pv_labels import METRIC, SOLAR_FARMS
    from bo.data.queue import german_states

    s = load_folds()
    xy, f = s[["x", "y"]].to_numpy(float), s["fold"].to_numpy()
    rows = [{"check": f"cross_fold_pairs_within_{int(d / 1000)}km", "value": cross_fold_pairs(xy, f, d),
             "quantity_type": "observed (site list geometry)"} for d in (2000.0, 5000.0, 10000.0)]
    osm = gpd.read_parquet(SOLAR_FARMS).to_crs(METRIC)
    a = s[(s.source == "pv_ee") & s.category.astype(str).eq("A")]
    poly = osm.set_index(osm.osm_id.astype(str)).geometry
    pts = gpd.GeoSeries([Point(lon, lat) for lon, lat in zip(a.lon, a.lat, strict=True)], crs=4326).to_crs(METRIC)
    inside = [bool(poly.loc[str(r)].contains(p)) if str(r) in poly.index else False
              for r, p in zip(a.registry_ref, pts, strict=True)]
    rows.append({"check": "pv1_class_A_chip_centre_inside_polygon_share", "value": float(np.mean(inside)) if inside
                 else float("nan"), "n": len(inside), "quantity_type": "observed (OSM geometry)"})
    land = german_states().to_crs(METRIC).geometry.union_all().area
    rows.append({"check": "scan_prevalence_osm_ground_pv_area_share", "value": float(osm.geometry.area.sum() / land),
                 "quantity_type": "modelled (OSM ground-PV polygon area over German land area; lower bound of the "
                                  "share of scan cells touching PV)"})
    out = pd.DataFrame(rows)
    out.to_csv(OUT_DIR / "pv_freeze_checks.csv", index=False)
    return out


def population(write: bool = True) -> pd.DataFrame:
    """Counts of the Task A population by source, fold and label rule, plus shard presence (no imagery values)."""
    s = load_folds()
    lab = task_a_labels(s)
    s = s.merge(lab, on="pv_id", validate="1:1")
    s["has_data"] = data_present(s)
    c = (s.groupby(["source", "fold", "label_rule"], dropna=False)
         .agg(n_sites=("pv_id", "size"), n_with_data=("has_data", "sum")).reset_index())
    tb = taskb_targets().merge(s[["pv_id", "block_id"]], on="pv_id")
    tbc = tb.groupby("event").agg(n_sites=("pv_id", "size"), n_blocks=("block_id", "nunique")).reset_index()
    tbc = tbc.assign(source="queue", fold="all", label_rule="task_b_target_" + tbc.event).drop(columns="event")
    c = pd.concat([c, tbc], ignore_index=True)
    c["quantity_type"] = "observed (label and fold composition: ai_v3 pass-1 reading, OSM and registry identity)"
    if write:
        c.to_csv(OUT_DIR / "pv_population_counts.csv", index=False)
    return c


def target_strata(write: bool = True) -> pd.DataFrame:
    """Composition of the revised Section 17 populations (no imagery, no model, no registry date): label state,
    negative group, registry+OSM population, lead population and its sampling flag, by source."""
    t = build_target_table(load_folds())
    t["n_refs"] = t.lead_refs.map(lambda v: len(json.loads(v)))
    cols = ["source", "label_rule", "label_state", "neg_group", "reg_osm_positive", "lead_pop", "registry_sampled"]
    c = (t.assign(lead_refs_empty=t.n_refs.eq(0) & t.lead_pop)
         .groupby(cols, dropna=False).agg(n_sites=("pv_id", "size"), n_lead_refs_empty=("lead_refs_empty", "sum"))
         .reset_index())
    c["quantity_type"] = "observed (label, OSM and registry identity composition; development folds 1 to 4)"
    if write:
        c.to_csv(OUT_DIR / "pv_population_strata.csv", index=False)
    return c


# -------------------------------------------------------------------------------------------- arrays


def shard_path(row) -> object:
    from bo.dl.pool_ee import POOL_DIR
    from bo.dl.pv_ee import OUT_DIR as PV_DIR

    if row["source"] == "pool":
        return POOL_DIR / f"{row['pv_id']}.npz"
    if row["source"] == "pv_ee":
        return PV_DIR / f"{row['pv_id']}.npz"
    return None


def data_present(sites: pd.DataFrame) -> np.ndarray:
    """Queue rows always have data (D4 cache); pool and PV1 rows if the shard file exists (existence only)."""
    out = []
    for _, r in sites.iterrows():
        p = shard_path(r)
        out.append(True if p is None else p.exists())
    return np.array(out, bool)


def check_shard(z, months_ref: np.ndarray, name: str) -> tuple[np.ndarray, np.ndarray]:
    """Layout check of one Earth Engine shard against the D4 cache (as `bo.dl.d6b.load_pool`)."""
    from bo.dl.pool_ee import SOURCE

    t = len(months_ref)
    shape_x, shape_m = (t, len(CHANNELS), 32, 32), (t, 2, 32, 32)
    if str(z["source"]) != SOURCE:
        raise ValueError(f"{name}: source {z['source']} is not {SOURCE}")
    if not np.array_equal(z["months"].astype(str), months_ref):
        raise ValueError(f"{name}: month axis differs from the labelled cache")
    xs, ms = z["x"], z["mask"]
    if xs.shape != shape_x or xs.dtype != np.float16 or ms.shape != shape_m or ms.dtype != np.uint8:
        raise ValueError(f"{name}: x {xs.shape} {xs.dtype}, mask {ms.shape} do not match the cache layout")
    if ((xs != 0) & ~np.repeat(ms, [6, 2], axis=1).astype(bool)).any():
        raise ValueError(f"{name}: values where the mask is 0")
    return xs, ms


PV1_CLASSES = ("pv1_class_A", "pv1_negative_lookalike", "pv1_negative_random")


def completeness(t: pd.DataFrame, has_data: np.ndarray) -> list[dict]:
    """Listed and with-data counts by source, label rule, negative group, capacity class and fold."""
    d = t.assign(has_data=np.asarray(has_data, bool), cap_class=t["cap_class"].fillna("none"),
                 neg_group=t["neg_group"].fillna(""))
    g = (d.groupby(["source", "label_rule", "neg_group", "cap_class", "fold"])
         .agg(n_listed=("pv_id", "size"), n_with_data=("has_data", "sum")).reset_index())
    g["fold"] = g["fold"].astype(int)
    g["n_with_data"] = g["n_with_data"].astype(int)
    return g.to_dict("records")


def manifest_floor(comp: list[dict]) -> list[str]:
    """Unmet floor conditions (empty list = floor met; review M6)."""
    c = pd.DataFrame(comp)
    unmet = []
    for rule in PV1_CLASSES:
        g = c[c.label_rule == rule]
        listed, got = int(g.n_listed.sum()), int(g.n_with_data.sum())
        if listed == 0 or got < FLOOR_PV1_SHARE * listed:
            unmet.append(f"{rule}: {got} of {listed} with data, below {FLOOR_PV1_SHARE:.0%}")
    a = c[c.label_rule == "pv1_class_A"]
    if int(a.n_with_data.sum()) < FLOOR_PV1_POS:
        unmet.append(f"PV1 class A with data {int(a.n_with_data.sum())} < {FLOOR_PV1_POS}")
    for k in DEV_FOLDS:
        n = int(a.loc[a.fold == k, "n_with_data"].sum())
        if n < FLOOR_PV1_POS_PER_FOLD:
            unmet.append(f"PV1 class A with data in fold {k}: {n} < {FLOOR_PV1_POS_PER_FOLD}")
    n_look = int(c.loc[c.neg_group == NEG_LOOKALIKE, "n_with_data"].sum())
    if n_look < FLOOR_LOOKALIKE:
        unmet.append(f"look-alike negatives with data {n_look} < {FLOOR_LOOKALIKE}")
    return unmet


def write_manifest() -> dict:
    """Ids whose data exist and pass the layout check, written once after the freeze and only if the floor is met.
    Its hash is recorded against the freeze record; fitting stages refuse to start without it."""
    check_freeze()
    if MANIFEST.exists():
        return json.loads(MANIFEST.read_text())
    from bo.dl.train import load_dev

    _, _, _, months = load_dev()
    s = load_folds()
    ids = []
    for _, r in s.iterrows():
        p = shard_path(r)
        if p is None:
            ids.append(r.pv_id)
        elif p.exists():
            with np.load(p) as z:
                check_shard(z, months, r.pv_id)
            ids.append(r.pv_id)
    t = s[["pv_id"]].merge(frozen_targets(), on="pv_id", validate="1:1")
    comp = completeness(t, t.pv_id.isin(set(ids)).to_numpy())
    cdf = pd.DataFrame(comp).assign(quantity_type="observed (fetch completeness; no imagery value, no model)")
    cdf.to_csv(OUT_DIR / "pv_manifest_completeness.csv", index=False)
    unmet = manifest_floor(comp)
    if unmet:
        raise RuntimeError("manifest not written, floor not met (training cannot start): " + "; ".join(unmet))
    rec = {"pv_ids": ids, "n": len(ids), "completeness": comp, "written_utc": dt.datetime.now(dt.UTC).isoformat()}
    MANIFEST.write_text(json.dumps(rec))
    MANIFEST_FREEZE.write_text(json.dumps({"manifest_sha256": file_sha(MANIFEST), "freeze_sha256": file_sha(FREEZE)}))
    return rec


def load_arrays(ids: list[str] | None = None):
    """x (N, T, 8, 32, 32) float16, mask, table (fold table rows plus target and label_rule, manifest order), months.
    Queue rows come from `load_dev` (fold 0 dropped there); pool and PV1 rows from their shards."""
    from bo.dl.train import load_dev

    if ids is None:
        ids = json.loads(MANIFEST.read_text())["pv_ids"]
    s = load_folds()
    s = s[s.pv_id.isin(ids)].set_index("pv_id").loc[[i for i in ids if i in set(s.pv_id)]].reset_index()
    s = s.merge(frozen_targets()[["pv_id", "target", "label_rule"]], on="pv_id", how="left", validate="1:1")
    assert_dev_only(s)
    xq, mq, tq, months = load_dev()
    qpos = {q: i for i, q in enumerate(tq.queue_id)}
    n = len(s)
    x = np.empty((n, *xq.shape[1:]), np.float16)
    mask = np.empty((n, *mq.shape[1:]), np.uint8)
    assert_model_inputs(MODEL_INPUT_ARRAYS)
    for i, r in s.iterrows():
        if r.source == "queue":
            x[i], mask[i] = xq[qpos[r.pv_id]], mq[qpos[r.pv_id]]
        else:
            with np.load(shard_path(r)) as z:
                x[i], mask[i] = check_shard(z, months, r.pv_id)
    del xq, mq
    return x, mask, s, months


def channel_stats_chunked(x: np.ndarray, mask: np.ndarray, idx: np.ndarray, chunk: int = 32):
    """Exact per-channel mean and std over valid pixels of rows `idx` (`bo.dl.data.channel_stats`), in chunks."""
    n = np.zeros(len(CHANNELS))
    s1 = np.zeros(len(CHANNELS))
    s2 = np.zeros(len(CHANNELS))
    idx = np.sort(np.asarray(idx))
    for a in range(0, len(idx), chunk):
        r = idx[a : a + chunk]
        xr, mr = x[r], mask[r].astype(bool)
        for c in range(len(CHANNELS)):
            v = xr[:, :, c][mr[:, :, 0 if c < 6 else 1]].astype(np.float64)
            n[c] += v.size
            s1[c] += v.sum()
            s2[c] += (v * v).sum()
    mean, std = np.zeros(len(CHANNELS)), np.ones(len(CHANNELS))
    ok = n > 0
    mean[ok] = s1[ok] / n[ok]
    std[ok] = np.maximum(np.sqrt(np.maximum(s2[ok] / n[ok] - mean[ok] ** 2, 0.0)), 1e-6)
    return mean.astype(np.float32), std.astype(np.float32)


# ------------------------------------------------------------------------------------------- metrics


def recall_at_fpr(y: np.ndarray, s: np.ndarray, fpr: float = FPR_TARGET) -> tuple[float, float]:
    """(recall, threshold): the threshold is the (k+1)-th highest negative score with k = floor(fpr * n_neg), so at
    most a share `fpr` of negatives scores strictly above it; recall is the share of positives strictly above."""
    y, s = np.asarray(y).astype(int), np.asarray(s, float)
    neg, pos = np.sort(s[y == 0])[::-1], s[y == 1]
    if not len(neg) or not len(pos):
        return float("nan"), float("nan")
    k = int(np.floor(fpr * len(neg)))
    thr = neg[min(k, len(neg) - 1)]
    return float((pos > thr).mean()), float(thr)


def binary_metrics(y: np.ndarray, s: np.ndarray, thr: float = 0.5) -> dict:
    from sklearn.metrics import average_precision_score, roc_auc_score

    y, s = np.asarray(y).astype(int), np.asarray(s, float)
    pred = s >= thr
    tp, fp = int((pred & (y == 1)).sum()), int((pred & (y == 0)).sum())
    fn, tn = int((~pred & (y == 1)).sum()), int((~pred & (y == 0)).sum())
    rec = tp / max(tp + fn, 1)
    prec = tp / max(tp + fp, 1)
    f1p = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    rn, pn = tn / max(tn + fp, 1), tn / max(tn + fn, 1)
    f1n = 2 * pn * rn / (pn + rn) if pn + rn else 0.0
    both = len(set(y)) == 2
    r05, _ = recall_at_fpr(y, s)
    bins = np.minimum((s * 10).astype(int), 9)
    ece = sum(abs(s[bins == b].mean() - y[bins == b].mean()) * (bins == b).mean() for b in range(10) if (bins == b).any())
    return {"n": len(y), "n_pos": int(y.sum()), "recall_at_fpr05": r05,
            "average_precision": float(average_precision_score(y, s)) if both else float("nan"),
            "roc_auc": float(roc_auc_score(y, s)) if both else float("nan"),
            "recall_pv": rec, "precision_pv": prec, "f1_pv": f1p, "fpr": fp / max(fp + tn, 1),
            "macro_f1": (f1p + f1n) / 2, "brier": float(((s - y) ** 2).mean()), "ece10": float(ece)}


def boot_draws(groups: np.ndarray, n_boot: int, seed: int) -> list[np.ndarray]:
    """Row indices of each replicate: whole groups (50 km blocks or sites) drawn with replacement."""
    rng = np.random.default_rng(seed)
    ug, inv = np.unique(np.asarray(groups).astype(str), return_inverse=True)
    members = [np.flatnonzero(inv == g) for g in range(len(ug))]
    return [np.concatenate([members[j] for j in rng.integers(len(ug), size=len(ug))]) for _ in range(n_boot)]


def run_mean(stat, y, scores: list[np.ndarray], idx=None) -> float:
    idx = np.arange(len(y)) if idx is None else idx
    return float(np.nanmean([stat(y[idx], s[idx]) for s in scores]))


def boot_values(stat, y, a: list[np.ndarray], b: list[np.ndarray], groups, n_boot: int, seed: int
                ) -> tuple[np.ndarray, int]:
    """Replicates of mean_runs(stat_a) minus mean_runs(stat_b) (b empty: stat_a alone) on whole-group draws, and the
    number of replicates dropped because they hold no positive or no negative."""
    d, dropped = [], 0
    for idx in boot_draws(groups, n_boot, seed):
        yy = y[idx]
        if yy.min() == yy.max():
            dropped += 1
            continue
        d.append(run_mean(stat, y, a, idx) - (run_mean(stat, y, b, idx) if b else 0.0))
    return np.asarray(d, float), dropped


def paired_interval(stat, y, a: list[np.ndarray], b: list[np.ndarray], groups, n_boot: int, seed: int,
                    level: float = 0.95, null: float | None = None) -> dict:
    """Percentile interval of mean_runs(stat_a) minus mean_runs(stat_b) on the same block draws. A replicate without a
    positive or a negative is dropped and counted; more than DROP_MAX dropped gives no interval. Also the bounds at
    the Bonferroni level `ADJ_LEVEL` and, with `null`, the bootstrap p-value of "value <= null" on the two-sided
    scale (`p_above`); without `null`, the two-sided p-value of "value = 0" (`p_two_sided`)."""
    d, dropped = boot_values(stat, y, a, b, groups, n_boot, seed)
    ok = dropped <= DROP_MAX * n_boot and len(d)
    out = {"n_dropped": dropped, "n_boot": n_boot}
    for name, lev in (("", level), ("_adj", ADJ_LEVEL)):
        q = (1 - lev) / 2
        out[f"lo{name}"] = float(np.quantile(d, q)) if ok else float("nan")
        out[f"hi{name}"] = float(np.quantile(d, 1 - q)) if ok else float("nan")
    if null is not None:
        out["p_above"] = p_above(d, null) if ok else float("nan")
    else:
        out["p_two_sided"] = p_two_sided(d) if ok else float("nan")
    return out


def p_above(values: np.ndarray, null: float) -> float:
    """Bootstrap p-value of H0 "theta <= null" against "theta > null", on the two-sided scale (2 x one-sided, capped
    at 1), so that p <= alpha matches a two-sided (1 - alpha) percentile lower bound above `null`."""
    v = np.asarray(values, float)
    return float(min(1.0, 2 * (1 + (v <= null).sum()) / (len(v) + 1)))


def p_two_sided(values: np.ndarray) -> float:
    v = np.asarray(values, float)
    return float(min(1.0, 2 * min((1 + (v <= 0).sum()) / (len(v) + 1), (1 + (v >= 0).sum()) / (len(v) + 1))))


def holm(p: dict) -> dict:
    """Holm step-down adjusted p-values (family = the keys of `p`; NaN p-values count as 1)."""
    keys = list(p)
    vals = np.array([1.0 if not np.isfinite(p[k]) else float(p[k]) for k in keys])
    order = np.argsort(vals, kind="stable")
    m, run, adj = len(vals), 0.0, np.empty(len(vals))
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * vals[i]))
        adj[i] = run
    return {k: float(a) for k, a in zip(keys, adj, strict=True)}


def reading_works(point: float, lo: float, hi: float) -> str:
    """Exploratory reading of the PV-track bar on unadjusted 95 % bounds."""
    if point >= WORKS_POINT and lo >= WORKS_LOWER:
        return "works"
    if hi < WORKS_POINT:
        return "does not reach the PV-track bar"
    return "inconclusive"


def reading_works_confirmatory(point: float, p_adj: float, hi_adj: float) -> str:
    """Confirmatory reading: Holm-adjusted p of "recall <= 0.60" and the Bonferroni upper bound."""
    if point >= WORKS_POINT and p_adj <= HOLM_ALPHA:
        return "works"
    if hi_adj < WORKS_POINT:
        return "does not reach the PV-track bar"
    return "inconclusive"


def reading_contrast(lo: float, hi: float, mcse_lo: float, mcse_hi: float) -> str:
    if lo > 0 and lo > 2 * mcse_lo:
        return "transformer better"
    if hi < 0 and -hi > 2 * mcse_hi:
        return "GB better"
    return "inconclusive"


def reading_contrast_confirmatory(delta: float, p_adj_conservative: float) -> str:
    """Confirmatory contrast reading: Holm-adjusted two-sided p computed from p + 2 MCSE(p)."""
    if p_adj_conservative <= HOLM_ALPHA:
        return "transformer better" if delta > 0 else "GB better"
    return "inconclusive"


def reading_lead(median: float, p_adj: float, median_hi_adj: float, p_le0_lo_adj: float, gate_ok: bool) -> str:
    """The H3 bars of plan 7.3 / A82 word for word, with Holm for the 'adjusted lower bound above 0' and Bonferroni
    bounds for the 'evidence against' rules; read only if the Task B timing gate holds (review M8)."""
    if not gate_ok:
        return "not read (timing gate failed)"
    if np.isfinite(median) and median >= 1.0 and p_adj <= HOLM_ALPHA:
        return "supported"
    if (np.isfinite(median_hi_adj) and median_hi_adj <= 0.0) or (np.isfinite(p_le0_lo_adj) and p_le0_lo_adj >= 0.5):
        return "evidence against"
    return "inconclusive"


# --------------------------------------------------------------------------------------- transformer


def model_config(months):
    from bo.dl.model import ModelConfig

    return ModelConfig(n_months=len(months), first_month_of_year=int(months[0][5:7]) - 1, n_classes=2)


@torch.no_grad()
def prefix_pv_proba(model, arr, valid, start: int, chunk: int = 32) -> np.ndarray:
    """P(PV) from the prefix ending at each valid month t >= `start` (months after t masked as missing; nothing filled).

    arr: (T, 10, H, W) normalised input of one site (`MonthStackDataset` item), valid: (T,) bool. Month tokens are
    encoded once; the transformer runs once per prefix. NaN where t < start or month t has no valid pixel."""
    model.eval()
    dev = next(model.parameters()).device
    arr, valid = arr.to(dev), valid.to(dev).bool()
    t = arr.shape[0]
    tokens = arr.new_zeros(1, t, model.cfg.d_model)
    if valid.any():
        tokens[0, valid] = model.month_encoder(arr[valid])
    tokens = tokens + model.pos[:, :t] + model.moy(model.month_of_year[:t])[None]
    out = np.full(t, np.nan)
    ends = [e for e in range(start, t) if bool(valid[e])]
    steps = torch.arange(t, device=dev)
    for a in range(0, len(ends), chunk):
        e = torch.tensor(ends[a : a + chunk], device=dev)
        p = len(e)
        v = valid[None].expand(p, t) & (steps[None] <= e[:, None])
        seq = torch.cat([model.cls.expand(p, -1, -1), tokens.expand(p, -1, -1)], dim=1)
        pad = torch.cat([v.new_zeros(p, 1), ~v], dim=1)
        h = model.norm(model.encoder(seq, src_key_padding_mask=pad))
        w = v.unsqueeze(-1).to(h.dtype)
        mean = (h[:, 1:] * w).sum(1) / w.sum(1).clamp(min=1.0)
        logits = model.head(torch.cat([h[:, 0], mean], dim=-1))
        out[e.cpu().numpy()] = torch.softmax(logits, -1)[:, 1].float().cpu().numpy()
    return out


def release_device_memory() -> None:
    import gc

    import torch

    gc.collect()
    if torch.backends.mps.is_available():
        torch.mps.empty_cache()


def fit_transformer(x, mask, y, folds, k, train_idx, score_idx, mcfg, tcfg, device, init_state=None, stats=None,
                    clip=None):
    """D5 procedure on Task A rows: early stopping on one training fold (fixed rotation), refit on all training folds
    for the best epoch. Normalisation from the fit's own training rows (chunked), or `stats` (pretrained arm: its
    corpus). Returns (site P(PV) for `score_idx`, per-month prefix P(PV) (len(score_idx), T), info)."""
    from torch.utils.data import DataLoader

    from bo.dl.train import MonthStackDataset, _fit, predict_proba

    train_idx = np.asarray(train_idx)
    if (folds[train_idx] == k).any() or (folds[score_idx] != k).any():
        raise LeakageError("training rows in the validation fold or scored rows outside it")
    if np.isin(folds[train_idx], [0]).any() or (y[train_idx] < 0).any():
        raise LeakageError("fold 0 or unlabelled rows in a Task A fit")
    tr_folds = sorted(set(folds[train_idx].tolist()))
    inner = tr_folds[(k - 1) % len(tr_folds)]
    in_tr, in_va = train_idx[folds[train_idx] != inner], train_idx[folds[train_idx] == inner]
    t0 = time.time()
    st_in = stats if stats is not None else channel_stats_chunked(x, mask, in_tr)
    _, _, _, best_ep, hist = _fit(x, mask, y, in_tr, in_va, mcfg, tcfg, device, init_state=init_state, stats=st_in,
                                  clip=clip)
    release_device_memory()
    st = stats if stats is not None else channel_stats_chunked(x, mask, train_idx)
    model, mean, std, _, _ = _fit(x, mask, y, train_idx, None, mcfg, tcfg, device, n_epochs=best_ep,
                                  init_state=init_state, stats=st, clip=clip)
    yy = np.where(y[score_idx] < 0, 0, y[score_idx])
    ds = MonthStackDataset(x, mask, score_idx, yy, mean, std, clip=clip)
    p_site = predict_proba(model, DataLoader(ds, batch_size=32), device)[:, 1]
    start = MONTHS_INDEX_T0
    monthly = np.full((len(score_idx), x.shape[1]), np.nan, np.float32)
    for i in range(len(score_idx)):
        arr, valid, _ = ds[i]
        monthly[i] = prefix_pv_proba(model, arr, valid, start)
    del model
    release_device_memory()
    info = {"fold": k, "inner_fold": int(inner), "best_epoch": int(best_ep), "inner_epochs_run": len(hist),
            "n_train": len(train_idx), "n_scored": len(score_idx), "runtime_s": time.time() - t0}
    return p_site, monthly, info


def part_name(arm: str, r: int, k: int) -> str:
    return f"{arm}_r{r}_split{k}"


def write_part(table, rows, arm, r, k, p, info, monthly=None) -> None:
    df = table.iloc[rows][["pv_id", "fold", "source"]].reset_index(drop=True)
    df["task_a"] = table.iloc[rows]["target"].notna().to_numpy()
    df["arm"], df["seed_r"], df["p_pv"] = arm, r, p
    assert_dev_only(df)
    if (df["fold"] != k).any():
        raise LeakageError("a part holds rows outside its validation fold")
    PARTS.mkdir(parents=True, exist_ok=True)
    name = part_name(arm, r, k)
    if monthly is not None:
        np.savez_compressed(PARTS / f"{name}_monthly.npz", pv_id=df["pv_id"].to_numpy().astype(str),
                            p=monthly.astype(np.float16))
    (PARTS / f"{name}.json").write_text(json.dumps(info, indent=1, default=str))
    df.to_csv(PARTS / f"{name}.csv", index=False)  # written last: its presence marks the part complete


def todo_tf(arms=TF_ARMS, splits=DEV_FOLDS) -> list[tuple[str, int, int]]:
    out = []
    for arm in arms:
        for r in (SEEDS_R if arm == "sc" else SEEDS_PT):
            for k in splits:
                if not (PARTS / f"{part_name(arm, r, k)}.csv").exists():
                    out.append((arm, r, k))
    return out


def _setup():
    check_freeze(require_manifest=True)
    x, mask, table, months = load_arrays()
    if str(months[MONTHS_INDEX_T0]) != T0 or str(months[0]) != SERIES_START or str(months[-1]) != SERIES_END:
        raise ValueError("month axis differs from the pre-registered series")
    site_frame(table.assign(target=table["target"].fillna(-1)))
    y = table["target"].fillna(-1).astype(int).to_numpy()
    folds = table["fold"].astype(int).to_numpy()
    return x, mask, table, months, y, folds


def splits_rows(y, folds, k):
    lab = y >= 0
    return np.flatnonzero(lab & (folds != k)), np.flatnonzero(folds == k)


def pt_ckpt(k: int):
    from bo.dl.pretrain import CKPT_DIR

    return CKPT_DIR / f"pv_pool_split{k}.pt"


def run_pretrain(splits=DEV_FOLDS) -> None:
    """Masked pretraining per split on every PV-track row outside validation fold k (no label used)."""
    import torch

    from bo.dl.d6b import POOL_PRETRAIN
    from bo.dl.pretrain import CKPT_DIR, encoder_state, pretrain
    from bo.dl.train import pick_device

    assert_splits_dev(splits)
    x, mask, _table, months, _y, folds = _setup()
    device = pick_device()
    mcfg = model_config(months)
    cfg = replace(POOL_PRETRAIN, clip=CLIP_PT)
    for k in splits:
        path = pt_ckpt(k)
        if path.exists():
            continue
        idx = np.flatnonzero(folds != k)
        stats = channel_stats_chunked(x, mask, idx)
        t0 = time.time()
        model, mean, std, hist = pretrain(x, mask, idx, mcfg, cfg, device, stats=stats)
        info = {"split": k, "train_folds": sorted({int(f) for f in folds[idx]}), "n_sites": len(idx),
                "runtime_s": time.time() - t0, "pretrain_config": asdict(cfg), "model_config": mcfg.to_dict()}
        CKPT_DIR.mkdir(parents=True, exist_ok=True)
        torch.save({"encoder": encoder_state(model), "mean": mean, "std": std, "info": info}, path)
        pd.DataFrame(hist).assign(split=k).to_csv(PARTS / f"pretrain_split{k}.csv", index=False)
        del model
        release_device_memory()


def load_pt(k: int):
    import torch

    ck = torch.load(pt_ckpt(k), map_location="cpu", weights_only=False)
    if ck["info"]["split"] != k or k in ck["info"]["train_folds"] or 0 in ck["info"]["train_folds"]:
        raise LeakageError(f"PV pretrained encoder of split {k} saw its validation fold or fold 0")
    state = {a: b for a, b in ck["encoder"].items() if not a.startswith("head.")}
    return state, (ck["mean"], ck["std"])


def run_tf(arms=TF_ARMS, splits=DEV_FOLDS, max_parts: int | None = None) -> int:
    """Write missing transformer parts; stop after `max_parts` (driver loop restarts the process). Returns the
    number of parts still missing."""
    from bo.dl.train import TrainConfig, pick_device

    assert_splits_dev(splits)
    assert_new_seeds(SEEDS_R + SEEDS_PT)
    jobs = todo_tf(arms, splits)
    if not jobs:
        return 0
    x, mask, table, months, y, folds = _setup()
    device = pick_device()
    mcfg = model_config(months)
    for n, (arm, r, k) in enumerate(jobs):
        if max_parts is not None and n >= max_parts:
            break
        tr, sc = splits_rows(y, folds, k)
        init_state, stats, clip = (None, None, None)
        if arm == "pt":
            init_state, stats = load_pt(k)
            clip = CLIP_PT
        tcfg = TrainConfig(seed=paths.SEED + r)
        p, monthly, info = fit_transformer(x, mask, y, folds, k, tr, sc, mcfg, tcfg, device, init_state, stats, clip)
        info.update({"arm": arm, "seed_r": r, "device": str(device), "train_config": asdict(tcfg),
                     "model_config": mcfg.to_dict(), "max_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20})
        write_part(table, sc, arm, r, k, p, info, monthly)
        print(f"== {part_name(arm, r, k)} written ({info['runtime_s']:.0f}s)", flush=True)
    return len(todo_tf(arms, splits))


# ------------------------------------------------------------------------------------------ GB arms


def tune_gb(feats: pd.DataFrame, y: np.ndarray, folds: np.ndarray, train_idx: np.ndarray, outer: int,
            seed: int) -> tuple[int, list[dict]]:
    """Leave-one-training-fold-out over the training folds of one outer split; criterion mean recall at FPR 0.05 on
    the held-out training fold; earliest grid entry within TIE of the best."""
    from bo.dl.d8r import grid, make_gbp

    tf = folds[train_idx]
    if (tf == outer).any() or (tf == 0).any():
        raise LeakageError("GB tuning rows include the outer fold or fold 0")
    recs = []
    for gi, params in enumerate(grid()):
        sc = []
        for j in sorted(set(tf.tolist())):
            fit, ev = train_idx[tf != j], train_idx[tf == j]
            if len(set(y[ev])) < 2 or len(set(y[fit])) < 2:
                continue
            clf = make_gbp(params, seed).fit(feats.iloc[fit], y[fit])
            sc.append(recall_at_fpr(y[ev], pv_col(clf, feats.iloc[ev]))[0])
        recs.append({"grid_index": gi, **params, "outer_fold": outer, "inner_recall_at_fpr05": float(np.mean(sc)),
                     "n_inner": len(sc)})
    vals = np.array([r["inner_recall_at_fpr05"] for r in recs])
    return int(np.flatnonzero(vals >= np.nanmax(vals) - TIE)[0]), recs


def pv_col(clf, xf) -> np.ndarray:
    return clf.predict_proba(xf)[:, list(clf.classes_).index(1)]


def run_gb(arms=GB_ARMS, splits=DEV_FOLDS) -> None:
    from bo.dl.d8r import grid, make_gbp
    from bo.dl.shortcut import mask_features
    from bo.dl.train import gb_features

    assert_splits_dev(splits)
    assert_new_seeds(SEEDS_R)
    x, mask, table, months, y, folds = _setup()
    feats = {"gbt": gb_features(x, mask, months), "gb_mask": mask_features(mask, months),
             "gb_cues": source_cues(table, mask, months)}
    for f in feats.values():
        assert_model_inputs(f.columns)
    del x, mask
    for arm in arms:
        for r in SEEDS_R:
            for k in splits:
                name = part_name(arm, r, k)
                if (PARTS / f"{name}.csv").exists():
                    continue
                t0 = time.time()
                tr, sc = splits_rows(y, folds, k)
                gi, recs = tune_gb(feats[arm], y, folds, tr, k, paths.SEED + r)
                clf = make_gbp(grid()[gi], paths.SEED + r).fit(feats[arm].iloc[tr], y[tr])
                info = {"arm": arm, "seed_r": r, "fold": k, "chosen_grid_index": gi, "chosen_params": grid()[gi],
                        "tuning": recs, "n_features": feats[arm].shape[1], "runtime_s": time.time() - t0}
                write_part(table, sc, arm, r, k, pv_col(clf, feats[arm].iloc[sc]), info)


# ------------------------------------------------------------------------------------- source probe (M3)


def acquisition_cues(table: pd.DataFrame) -> pd.DataFrame:
    """Sentinel-1 relative orbit and pass direction per site: queue rows from the chip store attributes, pool and PV1
    rows from the shard scalars. Acquisition metadata only (no pixel value, no label, no registry field)."""
    import xarray as xr

    rows = []
    for _, r in table.iterrows():
        p = shard_path(r)
        if p is None:
            with xr.open_zarr(paths.CHIPS / "ee_r1" / f"{r.pv_id}.zarr") as ds:
                orb, direction = ds.attrs["s1_relative_orbit"], ds.attrs["s1_pass_direction"]
        else:
            with np.load(p) as z:
                orb, direction = z["s1_relative_orbit"], z["s1_direction"]
        rows.append({"acq_s1_relative_orbit": float(orb),
                     "acq_s1_ascending": float(str(direction).lower().startswith("asc"))})
    return pd.DataFrame(rows)


def source_cues(table: pd.DataFrame, mask: np.ndarray, months: np.ndarray, acq: pd.DataFrame | None = None
                ) -> pd.DataFrame:
    """Cue features of the source probes: validity-mask pattern, acquisition metadata and chip location."""
    from bo.dl.shortcut import mask_features

    acq = acquisition_cues(table) if acq is None else acq
    out = pd.concat([mask_features(mask, months).reset_index(drop=True), acq.reset_index(drop=True),
                     pd.DataFrame({"loc_x3035": table["x"].to_numpy(float),
                                   "loc_y3035": table["y"].to_numpy(float)})], axis=1)
    assert_model_inputs(out.columns)
    return out


def source_probe_scores(feats: pd.DataFrame, is_ee: np.ndarray, folds: np.ndarray, rows: np.ndarray, seed: int
                        ) -> np.ndarray:
    """Out-of-fold P(row comes from the PV1 Earth Engine fetch) for `rows`: leave-one-development-fold-out, the first
    entry of the fixed D8r grid (no tuning). NaN outside `rows`."""
    from bo.dl.d8r import grid, make_gbp

    out = np.full(len(feats), np.nan)
    rows = np.asarray(rows)
    for k in DEV_FOLDS:
        tr, te = rows[folds[rows] != k], rows[folds[rows] == k]
        if not len(te) or len(set(is_ee[tr].tolist())) < 2:
            continue
        clf = make_gbp(grid()[0], seed).fit(feats.iloc[tr], is_ee[tr].astype(int))
        out[te] = clf.predict_proba(feats.iloc[te])[:, list(clf.classes_).index(1)]
    return out


def source_reading(auc_point: float) -> str:
    if not np.isfinite(auc_point):
        return "not estimable"
    if auc_point >= SOURCE_AUC_STOP:
        return "stop: sources separable"
    if auc_point >= SOURCE_AUC_FLAG:
        return "flag: within-source readings bind"
    return "no flag"


def run_source_probe() -> pd.DataFrame:
    """Can cues other than ground content tell PV1 Earth Engine sites from queue and pool sites? Primary: negatives
    only (no PV anywhere, so content cannot carry the source); descriptive: all Task A rows. Block bootstrap AUC."""
    from sklearn.metrics import roc_auc_score

    assert_new_seeds(SEEDS_R)
    x, mask, table, months, y, folds = _setup()
    del x
    feats = source_cues(table, mask, months)
    t = table.merge(frozen_targets()[["pv_id", "neg_group"]], on="pv_id", how="left", validate="1:1")
    is_ee = t.source.eq("pv_ee").to_numpy()
    out = []
    for name, sel in (("negatives_only", y == 0), ("all_task_a_rows", y >= 0)):
        rows = np.flatnonzero(sel)
        p = source_probe_scores(feats, is_ee, folds, rows, paths.SEED + SEEDS_R[0])
        ok = rows[np.isfinite(p[rows])]
        yy, pp, bl = is_ee[ok].astype(int), p[ok], t.block_id.to_numpy()[ok]
        auc = float(roc_auc_score(yy, pp)) if len(set(yy.tolist())) == 2 else float("nan")
        vals, dropped = boot_values(lambda a, b: roc_auc_score(a, b), yy, [pp], [], bl, N_BOOT, paths.SEED)
        row = {"population": name, "n": len(ok), "n_pv_ee": int(yy.sum()), "n_blocks": len(set(bl)), "auc": auc,
               "auc_lo": float(np.quantile(vals, 0.025)) if len(vals) else float("nan"),
               "auc_hi": float(np.quantile(vals, 0.975)) if len(vals) else float("nan"), "n_dropped": dropped,
               "reading": source_reading(auc) if name == "negatives_only" else "descriptive"}
        out.append(row)
    res = pd.DataFrame(out)
    res["quantity_type"] = QT + "; source probe (diagnostic, not a detector)"
    res.to_csv(OUT_DIR / "pv_source_probe.csv", index=False)
    return res


# ---------------------------------------------------------------------------------------- summaries


def load_parts(arm: str) -> pd.DataFrame:
    files = sorted(PARTS.glob(f"{arm}_r*_split*.csv"))
    if not files:
        return pd.DataFrame()
    d = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    assert_dev_only(d)
    if d.groupby("seed_r")["pv_id"].apply(lambda s: s.duplicated().any()).any():
        raise LeakageError(f"{arm}: a site scored twice within one run")
    return d


def _scores_by_run(arm: str) -> list[pd.Series]:
    """Per run: P(PV) of every scored site (pv_id index)."""
    d = load_parts(arm)
    return [g.set_index("pv_id")["p_pv"] for _, g in d.groupby("seed_r")]


def _pop(base: pd.DataFrame, sel, target_col: str = "target"):
    a = base[np.asarray(sel, bool) & base[target_col].notna().to_numpy()].reset_index(drop=True)
    return a, a[target_col].astype(int).to_numpy(), a.block_id.to_numpy()


def _scores_for(runs: list[pd.Series], ids) -> list[np.ndarray]:
    out = []
    for s in runs:
        if not set(ids) <= set(s.index):
            raise ValueError("run incomplete: a population site has no score")
        out.append(s.loc[list(ids)].to_numpy(float))
    return out


def population_masks(base: pd.DataFrame) -> dict:
    """Evaluation populations of 17.3 (boolean masks over `base`) and the target column each one uses."""
    pos = base.target.eq(1)
    conf = base.target.eq(0) & base.neg_group.isin(CONFUSER_GROUPS)
    src = base.source
    return {
        "primary_confuser_negatives": (pos | conf, "target"),
        "pooled_negatives": (base.target.notna(), "target"),
        "lookalike_negatives_only": (pos | (base.target.eq(0) & base.neg_group.eq(NEG_LOOKALIKE)), "target"),
        "within_pv_ee": ((pos | conf) & src.eq("pv_ee"), "target"),
        "within_queue_pool": ((pos | conf) & src.isin(["queue", "pool"]), "target"),
        "registry_osm": (base.reg_osm_positive.astype(bool) | conf, "reg_osm_target"),
        "sensitivity_registry_decides": (base.target_label_conflict_flip.notna(), "target_label_conflict_flip"),
        "sensitivity_pure_visibility": (base.target_pure.notna(), "target_pure"),
    }


def summarise() -> dict:
    """Task A tables (aggregates only). Applies the stop rules before writing. Exploratory readings on unadjusted 95 %
    bounds; the confirmatory readings come from `primary_readings` (Holm over PRIMARY_READINGS)."""
    rec = check_freeze(require_manifest=True)
    ids_all = set(json.loads(MANIFEST.read_text())["pv_ids"])
    tg = frozen_targets().drop(columns=["source", "fold", "block_id", "registry_ref", "cap_class", "category"])
    base = load_folds().merge(tg, on="pv_id", validate="1:1")
    base = base[base.pv_id.isin(ids_all)].reset_index(drop=True)
    base["reg_osm_target"] = np.where(base.reg_osm_positive.astype(bool), 1.0,
                                      np.where(base.target.eq(0), 0.0, np.nan))
    runs = {arm: _scores_by_run(arm) for arm in ARMS if len(load_parts(arm))}
    def r05(yy, ss):
        return recall_at_fpr(yy, ss)[0]

    def ap(yy, ss):
        return binary_metrics(yy, ss)["average_precision"]

    pops = population_masks(base)
    a, y, blocks = _pop(base, *pops["primary_confuser_negatives"])
    ids = a.pv_id.to_numpy()
    scores = {arm: _scores_for(r, ids) for arm, r in runs.items()}
    thr = {arm: [recall_at_fpr(y, v)[1] for v in sc] for arm, sc in scores.items()}  # primary thresholds per run
    prev = pd.read_csv(OUT_DIR / "pv_freeze_checks.csv").set_index("check")["value"]
    pi = float(prev.get("scan_prevalence_osm_ground_pv_area_share", np.nan))
    rows, by, stops, flags = [], [], [], []

    def above(arm, sites) -> np.ndarray:  # per site: share of runs scored above that run's primary threshold
        v = [s.reindex(sites).to_numpy(float) > t for s, t in zip(runs[arm], thr[arm], strict=True)]
        return np.mean(v, axis=0)

    def share_row(arm, grouping, level, statistic, g) -> dict:
        val = above(arm, g.pv_id.to_numpy())
        row = {"arm": arm, "grouping": grouping, "level": level, "statistic": statistic, "n": len(g),
               "n_blocks": int(g.block_id.nunique()), "value": float(val.mean()) if len(val) else float("nan")}
        if len(g) >= MIN_N and g.block_id.nunique() >= MIN_BLOCKS:
            bs = [val[j].mean() for j in boot_draws(g.block_id.to_numpy(), N_BOOT, paths.SEED)]
            row["block_lo"], row["block_hi"] = float(np.quantile(bs, 0.025)), float(np.quantile(bs, 0.975))
        return row

    for arm, arm_runs in runs.items():
        for name, (sel, col) in pops.items():
            pa, py, pb = _pop(base, sel, col)
            if not len(pa) or len(set(py.tolist())) < 2:
                continue
            ps = _scores_for(arm_runs, pa.pv_id.to_numpy())
            m = pd.DataFrame([binary_metrics(py, v) for v in ps]).mean().to_dict()
            row = {"arm": arm, "population": name, "target_column": col, "n_runs": len(ps), **m,
                   "n_blocks": len(set(pb))}
            if name in ("primary_confuser_negatives", "within_pv_ee", "within_queue_pool", "registry_osm"):
                ci = paired_interval(r05, py, ps, [], pb, N_BOOT, paths.SEED, null=WORKS_LOWER)
                row.update({"r05_block_lo": ci["lo"], "r05_block_hi": ci["hi"], "r05_block_lo_adj": ci["lo_adj"],
                            "r05_block_hi_adj": ci["hi_adj"], "p_recall_le_060": ci["p_above"],
                            "n_dropped": ci["n_dropped"],
                            "reading_exploratory": reading_works(m["recall_at_fpr05"], ci["lo"], ci["hi"])})
                if name in ("primary_confuser_negatives", "within_queue_pool") and \
                        run_mean(ap, py, ps) >= STOP_AP_QUEUE:
                    stops.append(f"{arm}: average precision >= {STOP_AP_QUEUE} in {name}")
            rows.append(row)
        q = np.flatnonzero(a.source.to_numpy() == "queue")
        if len(q) and len(set(y[q].tolist())) == 2 and run_mean(ap, y, scores[arm], q) >= STOP_AP_QUEUE:
            stops.append(f"{arm}: average precision >= {STOP_AP_QUEUE} on the queue rows")
        # random land at the primary threshold: FPR, FP per 1,000 km2 and precision at scan prevalence (modelled)
        rnd = base[base.target.eq(0) & base.neg_group.eq(NEG_RANDOM)]
        if len(rnd):
            fpr_r = float(above(arm, rnd.pv_id.to_numpy()).mean())
            rec_p = float(np.mean([r05(y, v) for v in scores[arm]]))
            prec = pi * rec_p / (pi * rec_p + (1 - pi) * fpr_r) if np.isfinite(pi) and (pi * rec_p + fpr_r) > 0 \
                else float("nan")
            rows.append({"arm": arm, "population": "random_land_at_primary_threshold", "n": len(rnd),
                         "n_blocks": int(rnd.block_id.nunique()), "fpr": fpr_r,
                         "fp_per_1000km2_modelled": fpr_r * 1000.0 / CHIP_KM2, "scan_prevalence_modelled": pi,
                         "precision_at_scan_prevalence_modelled": prec})
        # by group at the primary threshold (50 km block bootstrap, review m2)
        pos = base[base.target.eq(1)]
        neg = base[base.target.eq(0)]
        for lev, g in pos.groupby(pos.cap_class.fillna("none")):
            by.append(share_row(arm, "cap_class", lev, "recall_at_primary_threshold", g))
        for lev, g in pos.groupby("source"):
            by.append(share_row(arm, "positive_source", lev, "recall_at_primary_threshold", g))
        for col in ("neg_group", "category"):
            for lev, g in neg.groupby(neg[col].fillna("none")):
                by.append(share_row(arm, col, lev, "fpr_at_primary_threshold", g))
        for lev, g in base[base.target.isna()].groupby("label_rule"):  # descriptive, no truth
            by.append(share_row(arm, "excluded_from_task_a", lev, "share_above_primary_threshold", g))
        reg_osm = base[base.reg_osm_positive.astype(bool) & base.source.eq("queue")]
        if len(reg_osm):
            by.append(share_row(arm, "registry_osm_queue", "all", "recall_at_primary_threshold", reg_osm))
        onepv = pos[pos.cap_class.eq("1-5 MW")]
        if arm not in CUE_ARMS and len(onepv) >= MIN_N and above(arm, onepv.pv_id.to_numpy()).mean() >= 1.0:
            stops.append(f"{arm}: recall 1.0 in the 1-5 MW class")
    # label-selection flag (review M1): recall on registry-PV conflicts against recall on queue positives
    if "sc" in runs:
        qp = base[base.target.eq(1) & base.source.eq("queue")]
        cf = base[base.label_rule.eq("conflict_registry_pv_label_none")]
        if len(qp) and len(cf):
            gap = float(above("sc", qp.pv_id.to_numpy()).mean() - above("sc", cf.pv_id.to_numpy()).mean())
            if gap > LABEL_SELECTION_GAP:
                flags.append(f"label-selection dependent (queue-positive minus conflict recall {gap:.3f})")
        within = {r["population"]: r.get("reading_exploratory") for r in rows
                  if r["arm"] == "sc" and r["population"] in ("within_pv_ee", "within_queue_pool")}
        if {"works", "does not reach the PV-track bar"} <= set(within.values()):
            flags.append("source dependent (within-source readings disagree); pooled reading flagged")
    con = []
    if {"sc", "gbt"} <= set(scores):
        d = run_mean(r05, y, scores["sc"]) - run_mean(r05, y, scores["gbt"])
        main = paired_interval(r05, y, scores["sc"], scores["gbt"], blocks, N_BOOT_PRIMARY, paths.SEED)
        reps = [paired_interval(r05, y, scores["sc"], scores["gbt"], blocks, N_BOOT_PRIMARY,
                                paths.SEED + MC_SEED_OFFSET + i) for i in range(1, MC_REPEATS + 1)]
        mlo, mhi = float(np.std([q["lo"] for q in reps], ddof=1)), float(np.std([q["hi"] for q in reps], ddof=1))
        mp = float(np.std([q["p_two_sided"] for q in reps], ddof=1))
        con.append({"contrast": "sc_minus_gbt", "metric": "recall_at_fpr05", "population": "primary_confuser_negatives",
                    "role": "primary", "delta": d, **main, "mcse_lo": mlo, "mcse_hi": mhi, "mcse_p": mp, "level": 0.95,
                    "reading_exploratory": reading_contrast(main["lo"], main["hi"], mlo, mhi),
                    "meaningful": abs(d) >= MEANINGFUL})
        if abs(d) >= STOP_DELTA:
            stops.append("|delta| >= 0.25 in the primary contrast")
    for aa, bb in (("pt", "sc"), ("pt", "gbt"), ("sc", "gb_mask"), ("sc", "gb_cues")):
        if {aa, bb} <= set(scores):
            for name, stat in (("recall_at_fpr05", r05), ("average_precision", ap),
                               ("macro_f1", lambda yy, ss: binary_metrics(yy, ss)["macro_f1"])):
                d = run_mean(stat, y, scores[aa]) - run_mean(stat, y, scores[bb])
                ci = paired_interval(stat, y, scores[aa], scores[bb], blocks, N_BOOT, paths.SEED)
                con.append({"contrast": f"{aa}_minus_{bb}", "metric": name, "population": "primary_confuser_negatives",
                            "role": "secondary (exploratory)", "delta": d, **ci, "level": 0.95})
    # shortcut and source probes (review M3): a cue-only probe within the DLA10 margin of SC stops the reading
    for cue in CUE_ARMS:
        if cue in scores and "sc" in scores:
            gap = run_mean(r05, y, scores["sc"]) - run_mean(r05, y, scores[cue])
            if gap < MEANINGFUL:
                stops.append(f"{cue} within {MEANINGFUL} of sc in the primary metric (possibly a fetch artefact)")
    sp_file = OUT_DIR / "pv_source_probe.csv"
    if not sp_file.exists():
        raise RuntimeError("run `python -m bo.dl.pv probe` before the summary (review M3)")
    sp = pd.read_csv(sp_file).set_index("population")
    sread = str(sp.loc["negatives_only", "reading"])
    if sread.startswith("stop"):
        stops.append(f"source probe on negatives: AUC {sp.loc['negatives_only', 'auc']:.3f} >= {SOURCE_AUC_STOP}")
    elif sread.startswith("flag"):
        flags.append("source probe flag: the within-source readings bind; the pooled reading is flagged")
    meta = {"task": "PV track Task A (docs/analysis_plan.md Section 17)", "quantity_type": QT,
            "n_primary": len(a), "n_pos": int(y.sum()), "n_blocks": int(pd.Series(blocks).nunique()),
            "flags": flags, "stops": stops, "freeze": rec, "seed": paths.SEED, "platform": platform.platform()}
    if stops:
        (OUT_DIR / "pv_meta.json").write_text(json.dumps({**meta, "status": "stopped for a leakage audit"}, indent=1,
                                                         default=str))
        raise RuntimeError("stop rule hit, no table written: " + "; ".join(stops))
    for df, name in ((pd.DataFrame(rows), "pv_taskA_summary.csv"), (pd.DataFrame(by), "pv_taskA_by_group.csv"),
                     (pd.DataFrame(con), "pv_taskA_contrasts.csv")):
        df["quantity_type"] = QT
        df.to_csv(OUT_DIR / name, index=False)
    (OUT_DIR / "pv_meta.json").write_text(json.dumps(meta, indent=1, default=str))
    return meta


# ------------------------------------------------------------------------------------------ Task B


def two_state_logp(p: np.ndarray, tau: float = TAU) -> np.ndarray:
    """(T, 2) emission scores [no PV, PV]; with tau = 0.5 the plain log probabilities, otherwise shifted so that the
    two states tie at p = tau."""
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return np.column_stack([np.log1p(-p) - np.log1p(-tau), np.log(p) - np.log(tau)])


def decode_first_pv(p: np.ndarray, month_idx: np.ndarray, tau: float = TAU) -> tuple[str, float]:
    """Monotone (no PV, then PV; never back) most probable path over the months with a probability; returns
    (status, month index). ``detected``: first PV month; ``left_censored``: PV already in the first decoded month
    (its month is returned); ``not_detected``: never PV. Months without a probability are never filled."""
    from bo.dl.d9 import monotone_decode

    p = np.asarray(p, float)
    valid = np.isfinite(p)
    if not valid.any():
        return "no_data", float("nan")
    path = monotone_decode(two_state_logp(np.where(valid, p, 0.5), tau), valid)
    v = np.flatnonzero(valid)
    hit = v[path[v] == 1]
    if not hit.size:
        return "not_detected", float("nan")
    return ("left_censored" if hit[0] == v[0] else "detected"), float(month_idx[hit[0]])


def bracket_error(d: float, a: float, b: float) -> float:
    if not np.isfinite(d):
        return float("inf")
    return 0.0 if a <= d <= b else (d - a if d < a else d - b)


def monthly_mean(arm: str) -> tuple[np.ndarray, np.ndarray]:
    """(pv_ids, (N, T) mean over runs of the per-month prefix P(PV)); each site comes from its validation split."""
    acc: dict[str, list[np.ndarray]] = {}
    for f in sorted(PARTS.glob(f"{arm}_r*_split*_monthly.npz")):
        with np.load(f) as z:
            for i, p in zip(z["pv_id"].astype(str), z["p"].astype(np.float32), strict=True):
                acc.setdefault(i, []).append(p)
    ids = np.array(sorted(acc))
    return ids, np.stack([np.nanmean(np.stack(acc[i]), 0) for i in ids]) if len(ids) else np.zeros((0, 0))


def decode(arms=TF_ARMS) -> pd.DataFrame:
    """Task B detections for every scored development site, written and frozen (SHA-256) before any registry date
    is read; then the image-label evaluation on ai_v3 pass-1 PV milestones."""
    from bo.dl.d9 import month_axis

    check_freeze(require_manifest=True)
    s = load_folds().set_index("pv_id")
    m_idx = month_axis()
    rows = []
    for arm in arms:
        ids, P = monthly_mean(arm)
        for i, p in zip(ids, P, strict=True):
            for tau in (TAU, *TAU_SENS):
                st, mo = decode_first_pv(p, m_idx, tau)
                rows.append({"pv_id": i, "arm": arm, "tau": tau, "status": st, "month_index": mo,
                             "fold": int(s.loc[i, "fold"]), "block_id": s.loc[i, "block_id"],
                             "source": s.loc[i, "source"]})
    det = pd.DataFrame(rows)
    assert_dev_only(det)
    if DET_FREEZE.exists():
        raise RuntimeError("Task B detections are frozen; a new decode needs a deviation entry")
    det.to_parquet(DETECTIONS, index=False)
    DET_FREEZE.write_text(json.dumps({"sha256": file_sha(DETECTIONS), "written_utc": dt.datetime.now(dt.UTC).isoformat()}))
    ev = evaluate_image_labels(det)
    ev["quantity_type"] = "detected (Task B decoded month) against ai_v3 pass-1 model labels; development evidence"
    ev.to_csv(OUT_DIR / "pv_taskB_image.csv", index=False)
    return ev


def taskb_targets() -> pd.DataFrame:
    """ai_v3 pass-1 PV milestones of development queue items: PV present, not co-located, not excluded
    (registry_date_exposed, coord_coarse), event bracket after T0 and inside the series."""
    from bo.dl.d9 import LABELLER, dev_labels
    from bo.labelling.schema import active_techs, month_index
    from bo.models.targets import level_onsets

    lab = dev_labels(LABELLER)
    t0, end = month_index(T0), month_index(SERIES_END)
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


def _taskb_stats(e: np.ndarray) -> dict:
    ae = np.abs(e)
    return {"mdae": float(np.median(ae)), "share_within_2": float((ae <= 2).mean()),
            "capped_mean_abs": float(np.minimum(ae, CAP_MONTHS).mean())}


def event_period(a: float, b: float) -> str:
    """Event bracket relative to the hold-out window H (plan 4.3 item 4)."""
    from bo.labelling.schema import month_index

    h = month_index(H_START)
    return "before_H" if b < h else ("inside_H" if a >= h else "straddles_H")


def evaluate_image_labels(det: pd.DataFrame, tg: pd.DataFrame | None = None) -> pd.DataFrame:
    """Step 1 of 17.4: decoded month against the frozen ai_v3 pass-1 PV brackets, pooled and split by event before
    and inside H. The H2-type reading is made on the pooled primary cell only (exploratory)."""
    tg = pd.read_parquet(TASKB_TARGETS_FILE) if tg is None else tg
    tg = tg.assign(period=[event_period(a, b) for a, b in zip(tg.a, tg.b, strict=True)])
    out = []
    for (arm, tau), d in det.groupby(["arm", "tau"]):
        d = d.set_index("pv_id")
        for ev, gall in tg.groupby("event"):
            for period in ("all", "before_H", "inside_H", "straddles_H"):
                g = gall if period == "all" else gall[gall.period == period]
                g = g[g.pv_id.isin(d.index)]
                if g.empty:
                    continue
                mo = d.loc[g.pv_id, "month_index"].to_numpy(float)
                e = np.array([bracket_error(m, a, b) for m, a, b in zip(mo, g.a, g.b, strict=True)])
                blocks = d.loc[g.pv_id, "block_id"].to_numpy()
                row = {"arm": arm, "tau": tau, "event": ev, "period": period, "n": len(e),
                       "n_blocks": len(set(blocks)), "n_miss": int(np.isinf(e).sum()),
                       "signed_median_non_miss": float(np.median(e[np.isfinite(e)])) if np.isfinite(e).any()
                       else float("nan"), **_taskb_stats(e)}
                if len(e) >= MIN_N and len(set(blocks)) >= MIN_BLOCKS:
                    bs = [_taskb_stats(e[i]) for i in boot_draws(blocks, N_BOOT, paths.SEED)]
                    for k in ("mdae", "share_within_2", "capped_mean_abs"):
                        v = np.array([b[k] for b in bs])
                        row[f"{k}_lo"], row[f"{k}_hi"] = float(np.quantile(v, 0.025)), float(np.quantile(v, 0.975))
                    if ev == "struct" and arm == "sc" and tau == TAU and period == "all":
                        row["reading_h2"] = ("supported" if row["mdae"] <= 2 and row["share_within_2"] >= 0.6
                                             and row["share_within_2_lo"] >= 0.5 else
                                             "evidence against" if row["share_within_2_hi"] < 0.5 or row["mdae_lo"] > 3
                                             else "inconclusive")
                out.append(row)
    return pd.DataFrame(out)


def timing_gate(image_eval: pd.DataFrame) -> tuple[bool, str]:
    """Review M8: the lead is read only if step 1 (SC, tau 0.5, struct, pooled) is not 'evidence against' and the
    signed median error among detections lies within +-2 months."""
    r = image_eval[(image_eval.arm == "sc") & (image_eval.tau == TAU) & (image_eval.event == "struct")
                   & (image_eval.period == "all")]
    if r.empty:
        return False, "no step-1 result"
    r = r.iloc[0]
    if str(r.get("reading_h2", "")) == "evidence against":
        return False, "step 1 evidence against"
    sm = float(r["signed_median_non_miss"])
    if not np.isfinite(sm) or abs(sm) > 2:
        return False, f"signed median error {sm} outside +-2 months"
    return True, "gate met"


def read_registry_dates(site_ids: Iterable[str], columns=REGISTRY_DATE_ALLOW) -> pd.DataFrame:
    """The only registry date read of the PV track: allow-listed columns (registration and commissioning, plus the
    status), and only after the Task B detections are written and their hash matches the freeze record."""
    cols = list(columns)
    bad = [c for c in cols if c not in REGISTRY_DATE_ALLOW]
    if bad:
        raise CircularityError(f"registry date columns not on the lead-step allow-list: {bad}")
    if not DET_FREEZE.exists() or not DETECTIONS.exists():
        raise CircularityError("registry dates are read only after the Task B detections are frozen")
    if json.loads(DET_FREEZE.read_text())["sha256"] != file_sha(DETECTIONS):
        raise CircularityError("Task B detections changed after their freeze")
    r = pd.read_parquet(paths.PROCESSED / "registry" / "registry_sites.parquet",
                        columns=["site_id", "net_kw", "reg_status", *cols],
                        filters=[("site_id", "in", list(map(str, site_ids)))])
    return r


def frac_month(date) -> float:
    """A registry day as a fractional month index (plan 2.5, as `bo.timeline.h3`)."""
    from bo.labelling.schema import month_index

    if pd.isna(date):
        return float("nan")
    t = pd.Timestamp(date)
    return month_index(f"{t.year}-{t.month:02d}") + (t.day - 1) / pd.Period(t, "M").end_time.day


def site_registry_dates(refs: list[str], dates: pd.DataFrame) -> tuple[float, float, bool]:
    """(r, c, pre_registry) of one site from its registry references (A78: earliest over the references). r: earliest
    registration; c: earliest commissioning over references that are not 'In Planung' (NaN if none); pre_registry:
    c before PRE_REGISTRY."""
    if not refs:
        return float("nan"), float("nan"), False
    d = dates[dates.site_id.isin(refs)]
    if d.empty:
        return float("nan"), float("nan"), False
    r = pd.to_datetime(d["reg_registration_date_first"]).min()
    op = d[d.reg_status.fillna("") != "In Planung"]
    c = pd.to_datetime(op["reg_commissioning_date_first"]).min() if len(op) else pd.NaT
    pre = bool(pd.notna(c) and c < pd.Timestamp(PRE_REGISTRY))
    return frac_month(r), frac_month(c), pre


def lead_intervals(df: pd.DataFrame, which: str, t_x: float, t_end: float, include_left_censored: bool = False,
                   include_misses: bool = False) -> tuple[pd.DataFrame, dict]:
    """Censoring and truncation intervals of one lead (L_R = registration minus D, L_C = commissioning minus D) on
    the month scale of plan 2.5, for the truncation-aware NPMLE of `bo.timeline.npmle`.

    `df` columns: status (detected, left_censored, not_detected), d (decoded month index; first decoded month for
    left_censored), r and c (fractional registry months, NaN if not registered or not commissioned by the snapshot),
    pre_registry, registry_sampled (row drawn from the registry: truncated at v = t_x - d for L_R),
    selected_operational (row drawn because it is operational: truncated at v for L_C as well), block_id.

    * detected, date observed: (x - d - 1, x - d], clipped at v where truncated (`leadtime.lead_interval`).
    * detected, no date by the snapshot (registry-planned, no registry PV): right-censored (v, inf), untruncated.
    * left_censored (sensitivity): the lead is at least x - d - 1 (date observed) or t_x - d (no date): (lo, inf).
    * not_detected (sensitivity): with a date, (-inf, x - t_end - 1]; without, dropped and counted.
    L_R drops pre-registry sites (A18). Returns the intervals (lo, hi, trunc_hi, kind, v, block_id and the input
    columns) and the counts of dropped rows by reason."""
    from bo.timeline.leadtime import lead_interval

    if which not in ("L_R", "L_C"):
        raise ValueError("which must be L_R or L_C")
    x_col = "r" if which == "L_R" else "c"
    trunc_col = "registry_sampled" if which == "L_R" else "selected_operational"
    rows, dropped = [], {}

    def drop(reason):
        dropped[reason] = dropped.get(reason, 0) + 1

    for _, s in df.iterrows():
        st, d, x = s["status"], float(s["d"]), float(s[x_col])
        if which == "L_R" and bool(s["pre_registry"]):
            drop("pre_registry")
            continue
        if np.isfinite(x) and x >= t_x + 1:
            drop("date_after_snapshot")
            continue
        v = t_x - d if np.isfinite(d) else float("nan")
        trunc = bool(s[trunc_col])
        if st == "detected":
            if np.isfinite(x):
                lo, hi = lead_interval(np.array([d]), np.array([x]), np.array([v if trunc else np.inf]))
                rows.append((lo[0], hi[0], v if trunc else np.inf, "observed", v))
            elif trunc:
                drop("sampled_without_date")
            else:
                rows.append((v, np.inf, np.inf, "right_censored", v))
        elif st == "left_censored":
            if not include_left_censored:
                drop("left_censored_detection")
                continue
            rows.append(((x - d - 1) if np.isfinite(x) else (t_x - d), np.inf, np.inf, "left_censored_detection", v))
        elif st == "not_detected":
            if not include_misses:
                drop("not_detected")
                continue
            if not np.isfinite(x):
                drop("not_detected_without_date")
                continue
            rows.append((-np.inf, x - t_end - 1, np.inf, "miss", float("nan")))
        else:
            drop(f"status_{st}")
            continue
        rows[-1] = (*rows[-1], s["block_id"], s.get("pv_id", ""), s.get("source", ""), s.get("cap_class", ""), d)
    out = pd.DataFrame(rows, columns=["lo", "hi", "trunc_hi", "kind", "v", "block_id", "pv_id", "source",
                                      "cap_class", "d"])
    return out, dropped


def lead_outcomes(fit) -> dict:
    """Plan 7.3 outcomes from an NPMLE fit (month-scale shares as `bo.timeline.h3.cell_outcomes`):
    median, P(L < 0), P(L <= 0) = P(L < 0) + P(L = 0), P(L > 0), quartiles. Unidentified tails give inf."""
    eps = 1e-9

    def mid(t):
        lo, hi = fit.cdf_bounds(t)
        return (lo + hi) / 2.0

    f0, f1 = mid(-eps), mid(1.0 - eps)
    return {"median": float(fit.quantile(0.5)), "p_lead_lt_0": float(f0), "p_lead_le_0": float(f1),
            "p_lead_gt_0": float(1.0 - f1), "q25": float(fit.quantile(0.25)), "q75": float(fit.quantile(0.75))}


def fit_lead(iv: pd.DataFrame):
    from bo.timeline import npmle

    return npmle.fit(iv["lo"].to_numpy(float), iv["hi"].to_numpy(float), None, iv["trunc_hi"].to_numpy(float),
                     max_iter=200_000, method="squarem")


def lead_cell(iv: pd.DataFrame, n_boot: int, seed: int) -> dict:
    """Point outcomes and the 50 km block bootstrap (95 % and Bonferroni bounds, p of 'median <= 0')."""
    row = {"n": len(iv), "n_blocks": int(iv.block_id.nunique()), **{f"n_{k}": int(v) for k, v in
                                                                     iv.kind.value_counts().items()}}
    if len(iv) < MIN_N:
        return row
    row.update(lead_outcomes(fit_lead(iv)))
    if n_boot <= 0 or iv.block_id.nunique() < MIN_BLOCKS:
        return row
    med, ple, failed = [], [], 0
    for idx in boot_draws(iv.block_id.to_numpy(), n_boot, seed):
        try:
            o = lead_outcomes(fit_lead(iv.iloc[idx]))
        except (ValueError, FloatingPointError):
            failed += 1
            continue
        med.append(o["median"])
        ple.append(o["p_lead_le_0"])
    row["n_boot"], row["n_boot_failed"] = n_boot, failed
    if failed > DROP_MAX * n_boot:
        return row
    med, ple = np.array(med), np.array(ple)
    for name, lev in (("", 0.95), ("_adj", ADJ_LEVEL)):
        q = (1 - lev) / 2
        row[f"median_lo{name}"], row[f"median_hi{name}"] = float(np.quantile(med, q)), float(np.quantile(med, 1 - q))
        row[f"p_le0_lo{name}"], row[f"p_le0_hi{name}"] = float(np.quantile(ple, q)), float(np.quantile(ple, 1 - q))
    row["p_median_le_0"] = p_above(med, 0.0)
    return row


def lead_frame(arm: str, tau: float) -> pd.DataFrame:
    """Lead population with detections and registry dates (reads registry dates: only after the detection freeze)."""
    det = pd.read_parquet(DETECTIONS)
    det = det[(det.arm == arm) & (det.tau == tau)].set_index("pv_id")
    t = frozen_targets()
    t = t[t.lead_pop.astype(bool) & t.pv_id.isin(det.index)].reset_index(drop=True)
    refs = {p: json.loads(v) for p, v in zip(t.pv_id, t.lead_refs, strict=True)}
    dates = read_registry_dates(sorted({i for v in refs.values() for i in v}))
    rc = [site_registry_dates(refs[p], dates) for p in t.pv_id]
    t["r"], t["c"], t["pre_registry"] = [x[0] for x in rc], [x[1] for x in rc], [x[2] for x in rc]
    t["status"] = det.loc[t.pv_id, "status"].to_numpy()
    t["d"] = det.loc[t.pv_id, "month_index"].to_numpy(float)
    return t


def lead(arm: str = "sc", tau: float = TAU) -> pd.DataFrame:
    """Step 2 of 17.4 (both leads, NPMLE with censoring and truncation; after the detection freeze)."""
    from bo.labelling.schema import month_index

    check_freeze(require_manifest=True)
    t = lead_frame(arm, tau)
    t_x, t_end, h = float(month_index(T_X_REGISTRY)), float(month_index(SERIES_END)), month_index(H_START)
    img = OUT_DIR / "pv_taskB_image.csv"
    gate_ok, gate_why = timing_gate(pd.read_csv(img)) if img.exists() else (False, "no step-1 file")
    out = []
    for which in ("L_R", "L_C"):
        variants = (("primary_cohort", False, False, True), ("all_detections", False, False, False),
                    ("with_left_censored", True, False, True), ("with_misses", False, True, True))
        for name, lc, ms, cohort in variants:
            iv, dropped = lead_intervals(t, which, t_x, t_end, lc, ms)
            if cohort:
                iv = iv[~iv.kind.isin(["observed", "right_censored"]) | (iv.v >= LEAD_V_MIN)]
            boot = N_BOOT if name in ("primary_cohort", "all_detections") else 0
            row = {"arm": arm, "tau": tau, "lead": which, "population": name, **lead_cell(iv, boot, paths.SEED),
                   **{f"dropped_{k}": v for k, v in dropped.items()}}
            if name == "primary_cohort":
                row["role"] = "primary"
                row["timing_gate"] = gate_why
                row["reading_exploratory"] = reading_lead(row.get("median", np.nan), row.get("p_median_le_0", np.nan),
                                                          row.get("median_hi_adj", np.nan),
                                                          row.get("p_le0_lo_adj", np.nan), gate_ok)
            out.append(row)
            if name != "primary_cohort":
                continue
            strata = [("source", iv.source), ("cap_class", iv.cap_class.fillna("none")),
                      ("detection_year", (2017 + (iv.d - month_index("2017-01")) // 12).astype("Int64").astype(str))]
            for col, key in strata:
                for lev, g in iv.groupby(key.to_numpy()):
                    r = {"arm": arm, "tau": tau, "lead": which, "population": f"primary_cohort_by_{col}",
                         "level": lev, "role": "exploratory", **lead_cell(g, 0, paths.SEED)}
                    if col == "source":
                        r["timing_validated"] = "against 29 ai_v3 queue items only" if lev == "queue" else \
                            "timing not validated"
                    out.append(r)
        iv_all, _ = lead_intervals(t, which, t_x, t_end)
        for period, sel in (("detected_before_H", iv_all.d < h), ("detected_inside_H", iv_all.d >= h)):
            out.append({"arm": arm, "tau": tau, "lead": which, "population": f"all_detections_{period}",
                        "role": "exploratory", **lead_cell(iv_all[sel.to_numpy()], 0, paths.SEED)})
    res = pd.DataFrame(out)
    res["quantity_type"] = ("detected first PV month (imagery) against observed registry registration and "
                            "commissioning dates; NPMLE with right censoring at the snapshot and truncation; "
                            "development folds 1 to 4; spatial guard only (DLA2)")
    res.to_csv(OUT_DIR / "pv_taskB_lead.csv", index=False)
    return res


def primary_readings() -> pd.DataFrame:
    """Holm over the four confirmatory readings (review M5); everything else stays exploratory."""
    check_freeze(require_manifest=True)
    s = pd.read_csv(OUT_DIR / "pv_taskA_summary.csv")
    c = pd.read_csv(OUT_DIR / "pv_taskA_contrasts.csv")
    ld = pd.read_csv(OUT_DIR / "pv_taskB_lead.csv")
    meta = json.loads((OUT_DIR / "pv_meta.json").read_text())
    sa = s[(s.arm == "sc") & (s.population == "primary_confuser_negatives")].iloc[0]
    ca = c[(c.contrast == "sc_minus_gbt") & (c.role == "primary")].iloc[0]
    lr = ld[(ld.population == "primary_cohort") & (ld.lead == "L_R") & (ld.arm == "sc")].iloc[0]
    lc = ld[(ld.population == "primary_cohort") & (ld.lead == "L_C") & (ld.arm == "sc")].iloc[0]
    p = {"taskA_sc_works": float(sa.p_recall_le_060),
         "taskA_sc_minus_gbt": float(min(1.0, ca.p_two_sided + 2 * ca.mcse_p)),
         "lead_L_R": float(lr.get("p_median_le_0", np.nan)), "lead_L_C": float(lc.get("p_median_le_0", np.nan))}
    adj = holm(p)
    gate_ok = str(lr.get("timing_gate", "")) == "gate met"
    read = {"taskA_sc_works": reading_works_confirmatory(float(sa.recall_at_fpr05), adj["taskA_sc_works"],
                                                         float(sa.r05_block_hi_adj)),
            "taskA_sc_minus_gbt": reading_contrast_confirmatory(float(ca.delta), adj["taskA_sc_minus_gbt"])}
    for key, row in (("lead_L_R", lr), ("lead_L_C", lc)):
        read[key] = reading_lead(float(row.get("median", np.nan)), adj[key], float(row.get("median_hi_adj", np.nan)),
                                 float(row.get("p_le0_lo_adj", np.nan)), gate_ok)
    flags = "; ".join(meta.get("flags", []))
    out = pd.DataFrame([{"reading": k, "p_raw": p[k], "p_holm": adj[k], "result": read[k],
                         "task_a_flags": flags if k.startswith("taskA") else ""} for k in PRIMARY_READINGS])
    out["quantity_type"] = QT
    out.to_csv(OUT_DIR / "pv_primary_readings.csv", index=False)
    return out


# ------------------------------------------------------------------------------- fold-0 and timing samples


def draw_fold0_sample(cand: pd.DataFrame, block_fold: dict, dev_xy: np.ndarray, seed: int = paths.SEED,
                      sizes: dict | None = None, min_dist_m: float = FOLD0_MIN_DIST_M) -> pd.DataFrame:
    """Review B2: the fold-0 PV1 sample. `cand`: id, label_class, cap_class, x, y (EPSG:3035 m) and, if present,
    in_fold0_block. The block is recomputed from the coordinates and must be a fold-0 block of `blocks_v1`
    (`block_fold`); rows flagged outside a fold-0 block are dropped too; every row lies at least `min_dist_m` from
    every development site (`dev_xy`). Fixed numbers per class and capacity class, seeded draw."""
    from scipy.spatial import cKDTree

    from bo.dl.pool_ee import block_ids

    sizes = FOLD0_SIZES if sizes is None else sizes
    c = cand.copy()
    c["block_id"] = block_ids(c["x"].to_numpy(float), c["y"].to_numpy(float))
    keep = c["block_id"].map(lambda b: block_fold.get(str(b))).eq(0).to_numpy().copy()
    if "in_fold0_block" in c:
        keep &= c["in_fold0_block"].astype(bool).to_numpy()
    if len(dev_xy):
        keep &= cKDTree(np.asarray(dev_xy, float)).query(c[["x", "y"]].to_numpy(float))[0] >= min_dist_m
    c = c[keep].sort_values("id").reset_index(drop=True)
    rng = np.random.default_rng(seed)
    parts = []
    for (cls, cap), n in sorted(sizes.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
        g = c[(c.label_class == cls) & (c.cap_class.eq(cap) if cap is not None else True)]
        parts.append(g.iloc[np.sort(rng.permutation(len(g))[:n])])
    out = pd.concat(parts, ignore_index=True) if parts else c.iloc[:0]
    if out.id.duplicated().any():
        raise ValueError("a candidate drawn twice")
    return out


def fold0_sample(author_go: bool = False) -> pd.DataFrame:
    """Draw and write the fold-0 PV1 sample (ids and coordinates only, no imagery). Only under the author's fold-0
    go; fetched under the same go and counted against the Earth Engine quota."""
    if not author_go:
        raise RuntimeError("the fold-0 sample is drawn only under the author's explicit fold-0 go (--author-go)")
    from bo.data.pv_labels import HELD_OUT
    from bo.dl.pool_ee import to_3035

    check_freeze()
    if FOLD0_SAMPLE.exists():
        return pd.read_parquet(FOLD0_SAMPLE)
    cand = pd.read_parquet(HELD_OUT)
    x, y = to_3035(cand.lon, cand.lat)
    cand = cand.assign(x=x, y=y)
    s = pd.read_parquet(FOLDS_FILE)  # every listed development site, dropped ones included
    out = draw_fold0_sample(cand, _block_fold_table(), s[["x", "y"]].to_numpy(float))
    out.drop(columns=["x", "y"]).to_parquet(FOLD0_SAMPLE, index=False)
    return out


def timing_sample(n: int = TIMING_SAMPLE_N, seed: int = paths.SEED) -> pd.DataFrame:
    """Review M8 (optional author task): a seeded sample of PV1 class A sites for pass-1 timing labels, round robin
    over the development folds. Ids only; no model output is involved."""
    t = frozen_targets()
    a = t[(t.source == "pv_ee") & t.target.eq(1)].sort_values("pv_id").reset_index(drop=True)
    rng = np.random.default_rng(seed)
    by = {k: list(a[a.fold == k].pv_id.to_numpy()[rng.permutation(int((a.fold == k).sum()))]) for k in DEV_FOLDS}
    picked = []
    while len(picked) < n and any(by.values()):
        for k in DEV_FOLDS:
            if by[k] and len(picked) < n:
                picked.append(by[k].pop(0))
    out = a[a.pv_id.isin(picked)][["pv_id", "fold", "block_id", "cap_class"]].reset_index(drop=True)
    out.to_parquet(TIMING_SAMPLE, index=False)
    return out


# ---------------------------------------------------------------------------------------------- CLI


def prior() -> pd.DataFrame:
    """Prior knowledge quoted in Section 17: D5 share correct by queue stratum and registry status (3-class,
    registry-stratum targets), from the private D5 predictions. Aggregates only."""
    p = pd.read_csv(CACHE_DIR / "d5_cv_predictions.csv")
    s = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1_strata.parquet",
                        columns=["queue_id", "stratum", "technology", "reg_status"])
    d = p.merge(s, on="queue_id", validate="m:1")
    y = d.technology.map({"ground_pv": 1, "battery": 2}).fillna(0).astype(int).to_numpy()
    d["correct"] = d[["p_none", "p_pv", "p_battery"]].to_numpy().argmax(1) == y
    out = (d.groupby(["model", "stratum", d.reg_status.fillna("none")]).correct.agg(["mean", "size"]).reset_index()
           .rename(columns={"mean": "share_correct", "size": "n"}))
    out["quantity_type"] = "detected (D5 development predictions, registry-stratum targets); prior knowledge for PV3"
    out.to_csv(OUT_DIR / "pv_prior_d5_by_status.csv", index=False)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["folds", "population", "freeze", "manifest", "gb", "pretrain", "run", "probe",
                                    "summarise", "decode", "lead", "readings", "prior", "fold0-sample",
                                    "timing-sample", "strata"])
    ap.add_argument("--author-go", action="store_true", help="fold-0 sample: the author's explicit fold-0 go")
    ap.add_argument("--arms", nargs="+", default=None)
    ap.add_argument("--splits", type=int, nargs="+", default=list(DEV_FOLDS))
    ap.add_argument("--max-parts", type=int, default=None)
    a = ap.parse_args(argv)
    assert_splits_dev(a.splits)
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    if a.cmd == "folds":
        print(build_folds().groupby(["source", "fold"]).size().to_string())
    elif a.cmd == "population":
        print(population().to_string())
    elif a.cmd == "freeze":
        print(json.dumps(freeze(), indent=1))
    elif a.cmd == "manifest":
        print(write_manifest()["n"], "sites in the manifest")
    elif a.cmd == "gb":
        run_gb(tuple(a.arms or GB_ARMS), a.splits)
    elif a.cmd == "pretrain":
        run_pretrain(a.splits)
    elif a.cmd == "run":
        left = run_tf(tuple(a.arms or TF_ARMS), a.splits, a.max_parts)
        print(f"{left} transformer parts left", flush=True)
        return 3 if left else 0
    elif a.cmd == "strata":
        print(target_strata().to_string())
    elif a.cmd == "probe":
        print(run_source_probe().to_string())
    elif a.cmd == "readings":
        print(primary_readings().to_string())
    elif a.cmd == "fold0-sample":
        print(len(fold0_sample(a.author_go)), "fold-0 PV1 sites drawn")
    elif a.cmd == "timing-sample":
        print(timing_sample().to_string())
    elif a.cmd == "summarise":
        print(json.dumps(summarise(), indent=1, default=str))
    elif a.cmd == "decode":
        print(decode().to_string())
    elif a.cmd == "lead":
        print(lead().to_string())
    elif a.cmd == "prior":
        print(prior().to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
