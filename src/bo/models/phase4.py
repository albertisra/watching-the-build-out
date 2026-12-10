"""Phase 4 end to end: labels to detectors, timelines, track comparison and the KICKOFF 6.0 decision table.

``make phase4`` (``uv run python -m bo.models.phase4``) runs it on the label store `data/labels/` and writes
`results/models/phase4_*.csv`. That is the single fold-0 run of plan 9, and `guard_output` makes it the only run
that can touch `results/`, `figures/` or the shared freeze:

* a dry run (synthetic inputs, or a label store other than `data/labels`) may not write the outputs or the freeze
  anywhere under `results/` or `figures/` (review B1);
* a run on the real label store must write to `results/models/` and the shared freeze, with the registered settings
  (`Phase4Settings()` unchanged: B = 2,000, every sensitivity), after the label gate of plan Section 13
  (2026-11-20, "Model-assisted labels ..."; `label_sources.check_gate`), with the author's self-relabel table and
  the model-versus-author table (at least 30 pairs) of the current store (`bo.models.label_quality`), no
  sensitivity pending and every Section 13 entry this code relies on logged (`bo.models.sensitivities`).

Labels (`bo.models.label_sources`): training and tuning targets on folds 1 to 4 are the model labeller's (`ai_v3`; `ai_v2` only in the train_ai_v2 sensitivity);
every fold-0 quantity uses the author's labels; the model's fold-0 labels are never loaded. Every table that names
an evaluation set carries ``truth_source``.

Order (plan 9): labels and targets (decided mapping; Track A from pass 1, Track B from pass 2 with fallback),
development on folds 1 to 4 and months up to DEV_END (tuning inside the training folds, out-of-fold scores, theta
under the precision floor), every sensitivity variant that needs a fitted component (refit with the frozen
hyperparameters, theta reselected on development folds), timeline tuning, one freeze for every component, then one
run on the locked fold 0 for all variants on identical targets, scored over the temporal hold-out H against the
primary evaluation truth (pass 2) and every registered sensitivity truth.

Circularity: model inputs are only `bo.features.allowlist.FEATURE_COLUMNS` (and trailing windows of them), the DOP
slot for Track B and `guards.DOP_IMAGE_FEATURES` for the DOP classifier; every fit passes `guards.assert_model_inputs`.
Registry capacity (`sizes`) is joined only to evaluated site tables; registry dates are never read here. The author's
pass-2 DOP answers (`dop_identity`) are evaluation metadata only.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import log_loss

from bo import paths
from bo.features.allowlist import EXPERIMENTAL, FEATURE_COLUMNS
from bo.labelling.labels import effective_rows, read_all_rows
from bo.timeline import variants as tlv
from bo.timeline.guard import CircularityError, assert_no_registry_inputs

from . import design, dopclf, freeze, label_quality, label_sources, sensitivities
from . import timeline_hook as th
from .assemble import usable_month
from .bootstrap import block_bootstrap, block_indices, replicate_draws
from .detector import (
    Detector,
    DetectorConfig,
    default_grid,
    one_class_condition,
    oof_predictions,
    tune,
)
from .floor import floor_check
from .guards import LeakageError, assert_model_inputs, assert_no_test_fold
from .metrics import brier, calibration_table, prf_table, region, season, size_class
from .recall_curve import recall_curve
from .splits import attach_folds, validate_splits
from .targets import (
    PRIMARY_MAPPING,
    SENSITIVITY_ONSET,
    TRACK_LABEL_PASS,
    monthly_targets,
    site_truth,
)
from .threshold import ThresholdResult, select_threshold, site_scores
from .trackb import attach_dop, author_contradicted, dop_contradicted, paired_difference

OUT_PREFIX = "phase4_"
TRACKS = ("A", "B")
SEP = design.SET_SEP
PRIMARY = "primary"


class InsufficientLabelsError(RuntimeError):
    """Fewer labelled items than the first round needs (plan 5, A12)."""


class OutputLocationError(RuntimeError):
    """A dry run (synthetic inputs or a label store other than data/labels) tried to write into results/ or figures/
    (outputs or the model freeze)."""


class RealRunSettingsError(OutputLocationError):
    """A run on the real label store with anything other than the registered location and settings."""


class CopiedLabelStoreError(RealRunSettingsError):
    """A dry run on a label store that shares labels with the real store would evaluate fold 0 on real labels."""


class FreezeExistsError(RuntimeError):
    """The write-once freeze exists before a run; only the logged recovery (`recover_freeze`) may move it."""


class LeakageAuditStop(RuntimeError):
    """Plan 3.5 stop rule fired: outputs are quarantined until a leakage audit clears them."""


# ---------------------------------------------------------------------------------------------------- inputs


@dataclass
class Phase4Inputs:
    features: pd.DataFrame  # ID_COLUMNS + FEATURE_COLUMNS, Sentinel monthly (Track A store)
    splits: pd.DataFrame  # queue_id, block_id, fold, cluster_id (opt.), open_dop
    meta: pd.DataFrame  # site_id, stratum, osm_category, bundesland (evaluation strata only)
    sizes: pd.DataFrame  # site_id, technology, mw, mwh: observed registry capacity, evaluation strata only
    dop_images: pd.DataFrame  # site_id, flight_month, flight_month_source, DOP_IMAGE_FEATURES (Track B inputs)
    labels_dir: Path
    labeller_id: str | None = None
    synthetic: bool = False
    quota: pd.DataFrame | None = None  # per platform use for the runtime and quota table (observed)
    rehearsal: bool = False  # real labels, primary fold 0 removed, dev fold 4 standing in (`rehearsal_inputs`)
    # shared definition of a usable DOP chip (`bo.labelling.chipview.dop_usable`); None: an item with a row in
    # `dop_images` (synthetic inputs)
    dop_usable: Callable[[str], bool] | None = None


@dataclass
class Phase4Settings:
    detector_features: tuple[str, ...] = FEATURE_COLUMNS
    variants: dict = field(default_factory=lambda: {"single_month": ((), ("mean",)),
                                                    "window_3_6": ((3, 6), ("mean",))})
    detector_grid: Callable[[DetectorConfig], list[DetectorConfig]] | None = default_grid
    detector_base: dict = field(default_factory=dict)  # DetectorConfig overrides (e.g. max_iter in tests)
    timeline_candidates: dict = field(default_factory=lambda: {
        "battery": ("s1_vv_c", "s1_vh_c", "s1_vv_c_yoy", "s2_vnir_c", "s2_b11_c", "s2_ndvi_c", "s1_vv_c_cv12"),
        "pv": ("s2_r1108_c", "s2_b11_c", "s2_ndpi_c", "s2_vnir_c", "s1_vv_c", "s2_ndvi_c", "s2_r1108_c_yoy")})
    timeline_max_features: int = 6
    bocpd_grid: list | None = None  # None: full plan 6.2 grid
    n_boot: int = design.N_BOOT
    freeze_path: Path | None = None  # None: the shared freeze results/timeline/model_freeze.json
    run_timeline: bool = True
    sensitivities: bool = True  # every in-run sensitivity of `bo.models.sensitivities` (required for the real run)
    relabel_agreement_path: Path | None = None  # dry runs only; the real run reads results/labels/
    model_agreement_path: Path | None = None  # dry runs only; the real run reads results/labels/


def count_labelled(labels_dir: Path, labeller_id: str | None = None) -> int:
    """Items with a first-pass label (not a blind relabel, class not ``unsure``)."""
    rows = effective_rows(read_all_rows(labels_dir))
    rows = rows[~rows["is_relabel"] & (rows["site_class"] != "unsure")]
    if labeller_id is not None:
        rows = rows[rows["labeller_id"] == labeller_id]
    return int(rows["queue_id"].nunique())


def dop_usability(inputs: Phase4Inputs) -> tuple[set[str], set[str]]:
    """(usable, unusable) DOP items among the fold-table items. Usable: `inputs.dop_usable` is true (the shared
    `bo.labelling.chipview.dop_usable` for real inputs) and the item has a row in `dop_images`. Unusable: every
    other item for which the predicate is false (no chip, a restricted state, or a blank or unreadable chip); their
    pass-2 rows are ignored. Without a predicate (synthetic inputs) nothing is unusable."""
    items = set(inputs.splits["queue_id"].astype(str))
    has_img = set(inputs.dop_images["site_id"].astype(str)) & items
    if inputs.dop_usable is None:
        return has_img, set()
    ok = {q for q in items if inputs.dop_usable(q)}
    return ok & has_img, items - ok


def trackb_fallback(lab_b: pd.DataFrame, unusable: set[str], labels_dir: Path, splits: pd.DataFrame
                    ) -> pd.DataFrame:
    """Track B label pass per item group (fold 0, development): pass 2 used, pass-1 fallback without a usable DOP,
    and of those the items whose pass-2 rows were ignored because the chip is unusable. Observed counts."""
    from bo.labelling.labels import effective_dop_rows

    dop_rows = effective_dop_rows(read_all_rows(labels_dir))
    ignored = set(dop_rows["queue_id"].astype(str)) & unusable
    f0 = set(splits.loc[splits["fold"].astype(int) == design.TEST_FOLD, "queue_id"].astype(str))
    rows = []
    for name, sel in (("fold0", lab_b["site_id"].astype(str).isin(f0)),
                      ("development", ~lab_b["site_id"].astype(str).isin(f0))):
        g = lab_b[sel]
        fb = g[g["label_pass_used"] == "pre_dop"]
        rows.append({"items": name, "label_source": "author" if name == "fold0" else "model",
                     "n_items": len(g), "n_pass2_used": int((g["label_pass_used"] == "post_dop").sum()),
                     "n_pass1_fallback": len(fb),
                     "n_pass1_fallback_no_usable_dop": int(fb["site_id"].astype(str).isin(unusable).sum()),
                     "n_pass2_rows_ignored_unusable_dop": int(fb["site_id"].astype(str).isin(ignored).sum()),
                     "quantity_type": "observed (label counts)"})
    return pd.DataFrame(rows)


def check_label_gate(labels_dir: Path, splits: pd.DataFrame, dop_items, labeller_id: str | None = None,
                     rehearsal: bool = False) -> dict:
    """Plan Section 13, 2026-11-20 ("Model-assisted labels ..."): every fold-0 item author-labelled (pass 1, and
    pass 2 where a DOP chip exists), every development item model-labelled likewise (`label_sources.check_gate`).
    Replaces the 300-label gate of plan 5."""
    try:
        return label_sources.check_gate(labels_dir, validate_splits(splits), dop_items, labeller_id, rehearsal)
    except label_sources.LabelGateError as e:
        raise InsufficientLabelsError(str(e)) from e


def _within(p: Path, root: Path) -> bool:
    try:
        Path(p).resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _protected(p: Path) -> bool:
    return any(_within(p, r) for r in (paths.RESULTS, paths.FIGURES))


def is_real_inputs(inputs: Phase4Inputs) -> bool:
    return (not inputs.synthetic) and Path(inputs.labels_dir).resolve() == paths.LABELS.resolve()


def freeze_path_of(settings: Phase4Settings) -> Path:
    return Path(settings.freeze_path) if settings.freeze_path is not None else freeze.FREEZE_PATH


def label_ids(labels_dir: Path) -> set[str]:
    """Every label id of a store (pass 1, blind relabels and DOP reviews); empty for a missing or empty store."""
    d = Path(labels_dir)
    if not d.exists():
        return set()
    rows = read_all_rows(d)
    return set(rows["label_id"].astype(str)) if len(rows) else set()


# Answer columns of a label row: a store rebuilt from the real answers with new ids has the same keys (r3 n15).
CONTENT_KEY_EXCLUDE = ("label_id", "pass1_label_id", "voids_label_id", "timestamp_utc", "app_version",
                       "schema_version", "chip_stores", "labeller_id", "pass_id")


def label_content_keys(labels_dir: Path) -> set[str]:
    """SHA-256 of each label row's answers (queue id, class, events, confidences, DOP answers), without ids and
    timestamps."""
    d = Path(labels_dir)
    if not d.exists():
        return set()
    rows = read_all_rows(d)
    if not len(rows):
        return set()
    cols = sorted(c for c in rows.columns if c not in CONTENT_KEY_EXCLUDE)
    txt = rows[cols].astype(str).agg("|".join, axis=1)
    return {hashlib.sha256(t.encode("utf-8")).hexdigest() for t in txt}


def _primary_fold0_or_empty() -> set[str]:
    from .splits import SplitsMissingError

    try:
        return primary_fold0_ids()
    except SplitsMissingError:
        return set()


REHEARSAL_DIR = ("models", "rehearsal")  # under data/processed/


def rehearsal_dir() -> Path:
    return paths.PROCESSED.joinpath(*REHEARSAL_DIR)


def primary_fold0_ids() -> set[str]:
    """Queue ids of the locked test fold of the primary fold file (blocks_v1)."""
    from .splits import load_splits

    sp = load_splits()
    return set(sp.loc[sp["fold"] == design.TEST_FOLD, "queue_id"].astype(str))


def rehearsal_inputs(inputs: Phase4Inputs, stand_in: int = max(design.DEV_FOLDS)) -> Phase4Inputs:
    """The real inputs without any site of the locked fold 0; development fold `stand_in` plays fold 0 (review r2
    n2). The whole code path, freeze and fold-0 scoring included, runs on real labels before the single run, so
    code errors surface before the real freeze. Outputs and its own freeze go to data/processed/models/rehearsal/."""
    f0 = set(inputs.splits.loc[inputs.splits["fold"].astype(int) == design.TEST_FOLD, "queue_id"].astype(str))
    sp = inputs.splits[~inputs.splits["queue_id"].astype(str).isin(f0)].copy()
    sp["fold"] = sp["fold"].astype(int).replace({stand_in: design.TEST_FOLD})

    def drop(df):
        return df[~df["site_id"].astype(str).isin(f0)].reset_index(drop=True)

    return dataclasses.replace(inputs, features=drop(inputs.features), splits=sp.reset_index(drop=True),
                               meta=drop(inputs.meta), sizes=drop(inputs.sizes), dop_images=drop(inputs.dop_images),
                               rehearsal=True)


def check_rehearsal(out_dir: Path, inputs: Phase4Inputs, fpath: Path) -> None:
    """A rehearsal writes under data/processed/models/rehearsal/ only and holds no site of the primary fold 0."""
    root = rehearsal_dir()
    bad = [str(p) for p in (out_dir, fpath) if not _within(p, root)]
    if bad:
        raise OutputLocationError(f"{bad}: a rehearsal writes under {root} only")
    f0 = primary_fold0_ids()
    for name in ("features", "meta", "sizes", "dop_images"):
        hit = set(getattr(inputs, name)["site_id"].astype(str)) & f0
        if hit:
            raise LeakageError(f"rehearsal {name} holds {len(hit)} sites of the locked fold 0")
    if set(inputs.splits["queue_id"].astype(str)) & f0:
        raise LeakageError("rehearsal fold table holds sites of the locked fold 0")


# ---------------------------------------------------------------------------------------------------- run log

RUN_LOG_COLUMNS = ("timestamp_utc", "attempt_id", "mode", "event", "labels_sha256", "freeze_config_hash", "detail")


def log_refusal(inputs: Phase4Inputs, out_dir: Path, e: BaseException) -> None:
    """A ``refused`` row for an attempt stopped before ``started``, if it concerns the real labels (the real store, a
    copy of it, a rehearsal); it goes to the shared log. A refused dry run on other labels writes nothing."""
    copied = isinstance(e, CopiedLabelStoreError)
    if not (is_real_inputs(inputs) or copied or inputs.rehearsal):
        return
    mode = "real" if is_real_inputs(inputs) else ("copied_store" if copied else "rehearsal")
    path = run_log_path("real", out_dir)
    RunLog(path, mode, label_quality.pass1_store_sha256(inputs.labels_dir)).event(
        "refused", detail=f"{type(e).__name__}: {str(e)[:300]}")


def run_log_path(mode: str, out_dir: Path) -> Path:
    """Real run and rehearsal: the shared append-only log results/timeline/fold0_runs.csv. Dry runs: their out_dir."""
    return paths.RESULTS / "timeline" / "fold0_runs.csv" if mode in ("real", "rehearsal") else \
        Path(out_dir) / "fold0_runs.csv"


class RunLog:
    """Append-only log of every attempt (review r2 n2): a row per event, never rewritten or truncated."""

    def __init__(self, path: Path, mode: str, labels_sha256: str):
        import uuid

        self.path, self.mode, self.sha = Path(path), mode, labels_sha256
        self.attempt = uuid.uuid4().hex[:12]

    def event(self, event: str, freeze_hash: str = "", detail: str = "") -> None:
        from datetime import UTC, datetime

        row = pd.DataFrame([{"timestamp_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                             "attempt_id": self.attempt, "mode": self.mode, "event": event,
                             "labels_sha256": self.sha, "freeze_config_hash": freeze_hash, "detail": detail}],
                           columns=list(RUN_LOG_COLUMNS))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        row.to_csv(self.path, mode="a", header=not self.path.exists(), index=False)


def read_run_log(path: Path) -> pd.DataFrame:
    p = Path(path)
    return pd.read_csv(p) if p.exists() else pd.DataFrame(columns=list(RUN_LOG_COLUMNS))


TERMINAL_EVENTS = ("completed", "stopped", "refused", "failed", "recovery")


def recover_freeze(reason: str, fpath: Path | None = None, log_path: Path | None = None,
                   unterminated: bool = False) -> Path:
    """Logged recovery after a crashed attempt (review r2 n2). The freeze is never deleted: it is renamed to
    ``<name>.failed_<attempt>.json`` and a ``recovery`` row with the reason is appended to the run log. Refused if
    the reason is empty, if no freeze exists, or if the last attempt ended in ``completed``, ``stopped`` or
    ``refused`` (a completed run cannot be repeated). An attempt without any terminal event (hard kill: SIGKILL, OOM,
    power loss) is recovered only with ``unterminated=True`` (CLI ``--unterminated``), after the operator has made
    sure no run is alive; the log row names it (review r3 n16). If that attempt had started fold-0 scoring, the next run is a disclosed second fold-0
    evaluation, and the log says so."""
    fpath = Path(fpath) if fpath is not None else freeze.FREEZE_PATH
    log_path = Path(log_path) if log_path is not None else run_log_path("real", paths.RESULTS)
    if not reason.strip():
        raise ValueError("recovery needs a reason (logged)")
    if not fpath.exists():
        raise FileNotFoundError(f"{fpath} does not exist; nothing to recover")
    log = read_run_log(log_path)
    log = log[log["mode"] != "rehearsal"]
    if log.empty:
        raise RuntimeError("no attempt in the run log; a freeze without a logged attempt is not recovered here")
    last = log[log["attempt_id"] == log["attempt_id"].iloc[-1]]
    end = str(last["event"].iloc[-1])
    if end in TERMINAL_EVENTS and end != "failed":
        raise RuntimeError(f"the last attempt ended in {end!r}, not 'failed'; no recovery")
    if end not in TERMINAL_EVENTS and not unterminated:
        raise RuntimeError(f"the last attempt has no terminal event (last {end!r}): a hard kill, or a run still "
                           "going. Make sure no run is alive, then recover with --unterminated (review r3 n16)")
    kind = "failed" if end == "failed" else f"unterminated after {end!r} (hard kill)"
    seen0 = bool((last["event"] == "fold0_scoring").any())
    target = fpath.with_name(f"{fpath.stem}.failed_{last['attempt_id'].iloc[-1]}.json")
    fh = json.loads(fpath.read_text()).get("config_hash", "")
    fpath.rename(target)
    rl = RunLog(log_path, "recovery", str(last["labels_sha256"].iloc[-1]))
    rl.attempt = str(last["attempt_id"].iloc[-1])
    rl.event("recovery", fh, f"{reason.strip()}; attempt {kind}; freeze moved to {target.name}; "
             + ("fold 0 had been scored: the next run is a second fold-0 evaluation (disclose in Section 13)"
                if seen0 else "fold 0 had not been scored"))
    return target


def guard_output(out_dir: Path, inputs: Phase4Inputs, settings: Phase4Settings | None = None) -> bool:
    """Refuse every write a run may not make; return True for the real (single fold-0) run. Called before any
    computation. Dry runs: neither `out_dir` nor the freeze path may lie under results/ or figures/ (the default
    freeze path does, so a dry run must pass its own). Real inputs: only the registered run is allowed, because
    fold 0 is evaluated on the real labels once (plan 9)."""
    s = settings or Phase4Settings()
    fpath = freeze_path_of(s)
    if inputs.rehearsal:
        check_rehearsal(out_dir, inputs, fpath)
        return False
    if not is_real_inputs(inputs):
        shared = label_ids(inputs.labels_dir) & label_ids(paths.LABELS)
        same = label_content_keys(inputs.labels_dir) & label_content_keys(paths.LABELS)
        if shared or same:  # content, not path (review r2 n2, r3 n15): a copy anywhere is the real store
            raise CopiedLabelStoreError(
                f"{inputs.labels_dir} shares {len(shared)} label ids and {len(same)} label answers with the real "
                f"store {paths.LABELS}; fold 0 is evaluated on the real labels only in the single registered run "
                "(plan 9). Use `rehearsal_inputs` for a run on the real labels without fold 0")
        if not inputs.synthetic:
            f0 = _primary_fold0_or_empty()
            hit = (set(inputs.features["site_id"].astype(str)) | set(inputs.splits["queue_id"].astype(str))) & f0
            if hit:
                raise CopiedLabelStoreError(f"a non-synthetic dry run holds {len(hit)} sites of the locked fold 0 "
                                            "(review r3 n15); only the registered run scores them")
        bad = [str(p) for p in (out_dir, fpath) if _protected(p)]
        if bad:
            raise OutputLocationError(f"{bad}: only the run on the real label store (data/labels) with real inputs "
                                      "may write to results/ or figures/ (outputs or the model freeze); dry runs "
                                      "pass a temporary out_dir and freeze_path")
        return False
    if Path(out_dir).resolve() != (paths.RESULTS / "models").resolve() or \
            fpath.resolve() != freeze.FREEZE_PATH.resolve():
        raise RealRunSettingsError("a run on the real labels writes results/models/ and the shared freeze only; "
                                   "fold 0 is never evaluated on the real labels anywhere else (plan 9)")
    ref = Phase4Settings()
    diff = [f.name for f in dataclasses.fields(Phase4Settings) if getattr(s, f.name) != getattr(ref, f.name)]
    if diff:
        raise RealRunSettingsError(f"the real run uses the registered settings; changed: {diff}")
    return True


# ---------------------------------------------------------------------------------------------------- helpers


def _fold_series(splits: pd.DataFrame) -> pd.Series:
    return splits.set_index("queue_id")["fold"].astype(int)


def _dev_rows(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["fold"].isin(design.DEV_FOLDS) & (df["month"] <= design.DEV_END)]


def usable_s2_only(df: pd.DataFrame) -> pd.Series:
    """Assumption M4 sensitivity: a month is usable only through Sentinel-2 (flags passed, valid centre pixels)."""
    s2 = (df["s2_qc_flag"].fillna(1) == 0) & (df["s2_valid_c"].fillna(0) > 0) if "s2_qc_flag" in df and \
        "s2_valid_c" in df else pd.Series(False, index=df.index)
    return s2.rename("usable_s2")


def _join(features: pd.DataFrame, targets: pd.DataFrame, splits: pd.DataFrame) -> pd.DataFrame:
    """Feature rows of every site in `splits` (and of every site with targets), one row per technology, with the
    target `y` where a label gives one and NaN elsewhere. Predictions therefore never depend on whether a site is
    labelled in this track (rehearsal 2026-12-03: an item "unsure" in pass 1 but labelled in pass 2 had Track B
    predictions and no Track A predictions). Training keeps `y.notna()` rows only (`training_rows`). A site with
    targets but no fold still raises in `attach_folds`."""
    keep = set(targets["site_id"]) | set(splits["queue_id"].astype(str))
    f = features[features["site_id"].isin(keep)].copy()
    f["usable"] = usable_month(f)
    f["usable_s2"] = usable_s2_only(f)
    f = attach_folds(f, splits)
    grid = f[["site_id", "month"]].merge(pd.DataFrame({"technology": list(design.TECHNOLOGIES)}), how="cross")
    t = grid.merge(targets[["site_id", "month", "technology", "y"]], on=["site_id", "month", "technology"],
                   how="left", validate="one_to_one")
    return t.merge(f, on=["site_id", "month"], how="inner", validate="many_to_one")


def _truth(targets: pd.DataFrame, splits: pd.DataFrame, start, end) -> pd.DataFrame:
    tr = site_truth(targets, start, end)
    blk = splits[["queue_id", "block_id", "fold", *[c for c in ("open_dop",) if c in splits]]].rename(
        columns={"queue_id": "site_id"})
    return tr.merge(blk, on="site_id", how="left")


def _site_info(labels: pd.DataFrame, inputs: Phase4Inputs) -> pd.DataFrame:
    return labels[["site_id", "site_class", "colocated", "confidence", "dop_identity"]].merge(
        inputs.meta, on="site_id", how="left")


def dop_flight_flags(dop_images: pd.DataFrame) -> pd.DataFrame:
    """Per site: a usable dated DOP flight up to D_END (review M4) and a published flight date (M15)."""
    d = dop_images[pd.to_datetime(dop_images["flight_month"]) <= design.D_END]
    src = d["flight_month_source"] if "flight_month_source" in d else pd.Series("", index=d.index)
    g = d.assign(_known=src.astype(str).eq("flight_date")).groupby("site_id")["_known"]
    return pd.DataFrame({"has_dop_flight": g.size() > 0, "flight_date_known": g.any()}).rename_axis(
        "site_id").reset_index()


def _attach_strata(st: pd.DataFrame, info: pd.DataFrame, inputs: Phase4Inputs) -> pd.DataFrame:
    s = st.merge(info, on="site_id", how="left")
    sz = inputs.sizes[["site_id", "technology", "mw", "mwh"]]
    s = s.merge(sz, on=["site_id", "technology"], how="left")
    m2 = inputs.dop_images.sort_values("flight_month").groupby("site_id")["dopx_area_m2"].last().rename("m2")
    s = s.merge(m2, left_on="site_id", right_index=True, how="left")
    s = s.merge(dop_flight_flags(inputs.dop_images), on="site_id", how="left")
    s[["has_dop_flight", "flight_date_known"]] = s[["has_dop_flight", "flight_date_known"]].fillna(False).astype(
        bool)
    s["size_class"] = size_class(s["mw"])
    s["region"] = region(s["bundesland"]) if "bundesland" in s else np.nan
    s["colocation"] = np.where(s["colocated"].fillna("none").eq("none") & ~s["site_class"].eq("battery+PV"),
                               "not_colocated", "colocated")
    return s


def _score_sites(pred: pd.DataFrame, truth: pd.DataFrame, theta: float, start, end,
                 k: int = design.MIN_DETECTED_MONTHS, usable_col: str = "usable") -> pd.DataFrame:
    sc = site_scores(pred, start, end, k=k, usable_col=usable_col)
    st = sc.merge(truth, on=["site_id", "technology"], how="inner")
    st = st[st["truth"].notna()].copy()
    st["detected"] = st["score"] >= theta
    first = pred[(pred["month"] >= start) & (pred["month"] <= end) & (pred["p"] >= theta)
                 & pred[usable_col].astype(bool)].groupby(["site_id", "technology"])["month"].min()
    st = st.merge(first.rename("first_detected_month"), left_on=["site_id", "technology"], right_index=True,
                  how="left")
    st["theta"] = theta
    return st


def _monthly_logloss(p: pd.DataFrame) -> float:
    q = p.dropna(subset=["y"])
    return float(log_loss(q["y"].astype(int), q["p"].clip(1e-6, 1 - 1e-6), labels=[0, 1]))


def _content_sha(df: pd.DataFrame) -> str:
    return hashlib.sha256(pd.util.hash_pandas_object(df, index=False).values.tobytes()).hexdigest()


def _cell_population(st: pd.DataFrame, track: str) -> pd.DataFrame:
    """The H1 primary-cell population of a track: Track A all of fold 0, Track B the open-DOP targets."""
    return st if design.H1_PRIMARY_SET[track] == "fold0_all" else st[st["open_dop"].astype(bool)]


def _largest(g: pd.DataFrame, tech: str) -> pd.DataFrame:
    big = g[(g["mw"] >= design.LARGEST_CLASS_MIN_MW[tech]) & (g["truth"] == 1)]
    return pd.concat([big, g[g["truth"] == 0]])  # negatives have no size: all enter precision


# ---------------------------------------------------------------------------------------------------- track frames


class TrackData:
    """Monthly rows for one track: targets of its training pass, Sentinel features, and (Track B) the DOP slot.

    Track B rows are built per fitting context so that a DOP slot value never comes from a classifier fitted on the
    labels of the sites it is used for (`frame`). `slot_targets` (default `targets`) are the targets the DOP
    classifier is fitted on; the clear-onset sensitivity keeps the primary classifier targets."""

    def __init__(self, track: str, inputs: Phase4Inputs, targets: pd.DataFrame, splits: pd.DataFrame,
                 dop_cfgs: dict[str, dopclf.DopClfConfig], slot_targets: pd.DataFrame | None = None):
        self.track, self.inputs, self.targets, self.splits = track, inputs, targets, splits
        self.slot_targets = targets if slot_targets is None else slot_targets
        self.folds = _fold_series(splits)
        self.dop_cfgs = dop_cfgs
        self._base = _join(inputs.features, targets, splits)

    def slot_for(self, fit_folds: Sequence[int], predict_folds: Sequence[int] = ()) -> pd.DataFrame:
        parts = [dopclf.cross_fit_slot(self.inputs.dop_images, self.slot_targets, self.folds, self.dop_cfgs,
                                       list(fit_folds))]
        pred = list(self.folds[self.folds.isin(list(predict_folds))].index)
        if pred:
            parts.append(dopclf.slot(self.inputs.dop_images, self.slot_targets, self.folds, self.dop_cfgs,
                                     list(fit_folds), pred))
        return pd.concat(parts, ignore_index=True)

    def frame(self, fit_folds: Sequence[int] | None = None, predict_folds: Sequence[int] = ()) -> pd.DataFrame:
        """Track A: all rows. Track B: slot cross-fitted among `fit_folds`, slot of `predict_folds` from classifiers
        fitted on all `fit_folds`."""
        if self.track == "A":
            return self._base
        fit_folds = list(fit_folds or design.DEV_FOLDS)
        slot = self.slot_for(fit_folds, predict_folds)
        sites = set(self.folds[self.folds.isin(fit_folds + list(predict_folds))].index)
        base = self._base[self._base["site_id"].isin(sites)]
        return attach_dop(base, slot)


def _features_for(track: str, settings: Phase4Settings, no_experimental: bool = False) -> tuple[str, ...]:
    f = tuple(c for c in settings.detector_features if not (no_experimental and c in EXPERIMENTAL))
    return f + (("dop_p_battery", "dop_p_pv", "dop_months_since_flight") if track == "B" else ())


def _oof(td: TrackData, cfg: DetectorConfig) -> pd.DataFrame:
    if td.track == "A":
        out = oof_predictions(td.frame(), cfg)
    else:
        parts = []
        for k in design.DEV_FOLDS:
            if not (td.folds == k).any():  # an empty development fold (the rehearsal moves fold 4 to 0)
                continue
            others = [f for f in design.DEV_FOLDS if f != k]
            fr = td.frame(fit_folds=others, predict_folds=[k])
            fr = fr[fr["month"] <= design.DEV_END]
            det = Detector(cfg).fit(fr[fr["fold"].isin(others)])
            parts.append(det.predict(fr[(fr["fold"] == k) & (fr["technology"] == cfg.technology)]))
        out = pd.concat(parts, ignore_index=True)
    out["technology"] = cfg.technology
    return out


def _theta(oof: pd.DataFrame, train_truth: pd.DataFrame, technology: str, k: int = design.MIN_DETECTED_MONTHS,
           min_precision: float | None = design.PRECISION_FLOOR) -> ThresholdResult:
    """theta on the development window from out-of-fold scores (plan 2.4, precision floor of Section 13)."""
    start, end = design.dev_window()
    sc = site_scores(oof, start, end, k=k).merge(train_truth[train_truth["technology"] == technology],
                                                 on=["site_id", "technology"], how="inner")
    sc = sc[sc["truth"].notna()]
    return select_threshold(sc["truth"].to_numpy(), sc["score"].to_numpy(), min_precision=min_precision,
                            min_detections=design.MIN_DETECTIONS_FOR_FLOOR if min_precision is not None else 1,
                            k=k)


@dataclass
class DevChoice:
    cfg: DetectorConfig
    variant: str
    theta: ThresholdResult
    oof: pd.DataFrame
    tuning: pd.DataFrame
    variants: pd.DataFrame
    candidates: dict = field(default_factory=dict)  # window variant -> (cfg, oof)

    def frozen_config(self) -> dict:
        return DetVariant(PRIMARY, self.cfg.track, self.cfg.technology, self.cfg, self.variant, self.theta,
                          self.cfg.track, "struct").frozen_config()


def develop_track(td: TrackData, technology: str, settings: Phase4Settings, train_truth: pd.DataFrame,
                  no_experimental: bool = False) -> DevChoice:
    """Tune (inner block CV on development folds), out-of-fold scores, variant choice by OOF log loss, theta under
    the precision floor on the development window with the track's own training truth."""
    feats = _features_for(td.track, settings, no_experimental)
    dev = _dev_rows(td.frame(fit_folds=design.DEV_FOLDS))
    assert_no_test_fold(dev["fold"], "development")
    rows, tunings, best, cands = [], [], None, {}
    for name, (windows, stats) in settings.variants.items():
        base = DetectorConfig(technology, feats, windows=tuple(windows), window_stats=tuple(stats), track=td.track,
                              **settings.detector_base)
        if settings.detector_grid is not None:
            grid = [replace(g, **settings.detector_base) for g in settings.detector_grid(base)] \
                if settings.detector_base else settings.detector_grid(base)
            cfg, table = tune(dev, base, grid)
            tunings.append(table.assign(variant=name, technology=technology, track=td.track))
        else:
            cfg = base
        oof = _oof(td, cfg)
        ll = _monthly_logloss(oof)
        rows.append({"technology": technology, "track": td.track, "variant": name, "oof_log_loss": ll,
                     "n_rows": int(oof["y"].notna().sum())})
        cands[name] = (cfg, oof)
        if best is None or ll < best[0]:
            best = (ll, name, cfg, oof)
    _, name, cfg, oof = best
    theta = _theta(oof, train_truth, technology)
    tun = pd.concat(tunings, ignore_index=True) if tunings else pd.DataFrame()
    return DevChoice(cfg, name, theta, oof, tun, pd.DataFrame(rows), cands)


# ---------------------------------------------------------------------------------------------------- variants


@dataclass
class DetVariant:
    """One frozen detector operating point: the primary or a pre-registered sensitivity (`bo.models.sensitivities`).
    ``data`` names the TrackData it is fitted on, ``truth`` the fold-0 evaluation truth, ``model_of`` the variant
    whose fitted model it reuses (only theta or k differ)."""
    name: str
    track: str
    technology: str
    cfg: DetectorConfig
    window_variant: str
    theta: ThresholdResult
    data: str
    truth: str
    model_of: str = ""

    def component(self) -> str:
        base = self.cfg.component()
        return base if self.name == PRIMARY else f"{base}{SEP}{self.name}"

    def frozen_config(self) -> dict:
        return {**self.cfg.as_dict(), "theta": self.theta.theta, "theta_valid": self.theta.valid,
                "k": self.theta.k, "min_precision": self.theta.min_precision, "variant": self.window_variant,
                "sensitivity": self.name, "track_data": self.data}


def sensitivity_variants(t: str, tech: str, d: DevChoice, s: Phase4Settings, tds: dict[str, TrackData],
                         truth_dev: dict[str, pd.DataFrame], not_estimable: list | None = None) -> list[DetVariant]:
    """Every detector sensitivity of the register that needs a fitted or selected component, built on development
    folds only, before the freeze. Refits keep the frozen hyperparameters and window variant of the primary (one
    factor changed at a time); theta is reselected on the development out-of-fold scores of the refit."""
    out = [DetVariant("plain_f1", t, tech, d.cfg, d.variant, _theta(d.oof, truth_dev[t], tech, min_precision=None),
                      t, "struct", model_of=PRIMARY)]
    for k in design.DETECTION_RULE_MONTHS_SENSITIVITY:
        out.append(DetVariant(f"detection_rule_k{k}", t, tech, d.cfg, d.variant,
                              _theta(d.oof, truth_dev[t], tech, k=k), t, "struct", model_of=PRIMARY))
    for name, (cfg, oof) in d.candidates.items():
        if name != d.variant:
            out.append(DetVariant("variant_other", t, tech, cfg, name, _theta(oof, truth_dev[t], tech), t,
                                  "struct"))
    refits = [("no_experimental", replace(d.cfg, features=_features_for(t, s, no_experimental=True)), t, t,
               "struct"),
              ("isotonic", replace(d.cfg, calibration="isotonic"), t, t, "struct"),
              ("onset_clear", d.cfg, f"{t}_clear", f"{t}_clear", "clear"),
              ("train_high_confidence", d.cfg, f"{t}_hc", f"{t}_hc", "struct")]
    if t == "B":
        refits.append(("dop_area_only", d.cfg, "B_area", t, "struct"))
    prev = label_sources.SENSITIVITY_MODEL_LABELLER
    if prev != label_sources.MODEL_LABELLER:  # Section 13, 2026-12-03 (c)
        if f"{t}_prev" in tds:
            refits.append((f"train_{prev}", d.cfg, f"{t}_prev", f"{t}_prev", "struct"))
        elif not_estimable is not None:
            not_estimable.append({"sensitivity": f"train_{prev}", "track": t, "technology": tech,
                                  "status": "not_estimable", "reason": f"no complete {prev} development labels"})
    for name, cfg, key, tkey, truth in refits:
        try:
            oof = _oof(tds[key], cfg)
        except ValueError as e:
            if not one_class_condition(str(e)):
                raise
            # A refit whose development training rows hold one class cannot be fitted (rehearsal 2026-12-03: no
            # high-confidence model label of a battery in Track A). Recorded, never filled in (plan Section 13).
            if not_estimable is not None:
                not_estimable.append({"sensitivity": name, "track": t, "technology": tech, "status": "not_estimable",
                                      "reason": str(e)})
            continue
        out.append(DetVariant(name, t, tech, cfg, d.variant, _theta(oof, truth_dev[tkey], tech), key, truth))
    return out


# ---------------------------------------------------------------------------------------------------- evaluation


def timeline_variants(features: pd.DataFrame, targets: pd.DataFrame, brackets: pd.DataFrame, folds: dict,
                      sites: Sequence[str], dev_sites: Sequence[str], cfg: th.TimelineConfig, track: str, tech: str,
                      slot: pd.DataFrame | None, spatial_only: bool) -> dict[tuple[str, str, str], tlv.VariantFit]:
    """Every timeline sensitivity of `bo.timeline.variants` (S3, S15, S16, S17) for one track and technology, fitted
    on development folds before the freeze (one-factor refits of the tuned primary, assumption M18). S16 retunes
    beta0, lag and tau with lambda fixed on the development folds (plan 4.4 J for BOCPD)."""
    assert_no_test_fold([folds[x] for x in sites], "timeline variants")
    cfg16, _ = tlv.tune_s16(lambda bc: th._inner_j(features, targets, brackets, folds, sites,
                                                   replace(cfg, bocpd=bc), slot, spatial_only, method="bocpd"),
                            frozen=cfg.bocpd)
    pooled = {k: [x for x in dev_sites if x in th.date_population(targets, k)] for k in design.TECHNOLOGIES}
    out = {}
    for name in tlv.VARIANTS:
        out[(track, tech, name)] = tlv.fit_variant(
            name, features, targets, folds, sites, tech, cfg.features, cfg.bocpd, track=track,
            end=None if spatial_only else th.DEV_LAST, std_last_month=f"{design.D_END:%Y-%m}",
            pooled_sites=pooled, bocpd_cfg=cfg16)
    return out


PASS1_SUFFIX = "_pass1truth"
IDENTICAL_BY_CONSTRUCTION = {
    "contradiction_author": ("identical to the primary by construction: an author-contradicted target already has "
                             "pass-2 truth 0, so this row cannot show a change (see contradiction_author"
                             f"{PASS1_SUFFIX})")}


def robustness_flags(sh: pd.DataFrame) -> pd.DataFrame:
    """Reference of each sensitivity row (plan 11): the primary, or the pass-1-truth row for variants scored on the
    pass-1 truth (review r2 n5), so that like is compared with like; ``note`` marks rows that cannot differ."""
    sh = sh.copy()
    sh["reference"] = np.where(sh["sensitivity"].astype(str).str.endswith(PASS1_SUFFIX), "pass1_truth", PRIMARY)
    ref = sh[sh["sensitivity"].isin([PRIMARY, "pass1_truth"])].set_index(["sensitivity", "track", "technology"])
    key = list(zip(sh["reference"], sh["track"], sh["technology"], strict=True))
    sh["primary_h1_decision"] = [ref["h1_decision"].get(k, "") for k in key]
    sh["primary_reportable"] = [ref["reportable"].get(k, np.nan) for k in key]
    sh["decision_unchanged"] = (sh["h1_decision"] == sh["primary_h1_decision"]) & (
        sh["reportable"] == sh["primary_reportable"])
    sh["note"] = sh["sensitivity"].map(IDENTICAL_BY_CONSTRUCTION).fillna("")
    return sh


def h1_rule(t: pd.DataFrame | None) -> str:
    """Plan 7.1 on the largest-class rows of `prf_table` (index ``metric``): supported if recall and precision are
    >= 0.8 with lower bounds >= 0.6, evidence against if either upper bound is below 0.8, otherwise inconclusive.
    A missing interval (n < 10, A84) gives "inconclusive (no interval)" unless an existing upper bound is below 0.8
    (review m5: never "not supported" by default)."""
    if t is None or not {"recall", "precision"} <= set(t.index):
        return "no data"
    r, p = t.loc["recall"], t.loc["precision"]
    his = [x for x in (r["hi"], p["hi"]) if np.isfinite(x)]
    if any(h < 0.8 for h in his):
        return "evidence against"
    vals = [r["estimate"], p["estimate"], r["lo"], p["lo"], r["hi"], p["hi"]]
    if not all(np.isfinite(v) for v in vals):
        return "inconclusive (no interval)"
    if r["estimate"] >= 0.8 and p["estimate"] >= 0.8 and r["lo"] >= 0.6 and p["lo"] >= 0.6:
        return "supported"
    return "inconclusive"


def _paired_timeline(err_a: pd.DataFrame, err_b: pd.DataFrame, blocks: pd.Series, n_boot: int, label: str
                     ) -> list[dict]:
    """Paired difference of the capped error, second minus first, on the targets both sides hold. Targets that
    only one side holds (plan 7.2's registered series-bounds rule can drop a bracket from one side's series)
    are counted in ``n_only_first`` and ``n_only_second`` and enter no pair, exactly like the detector's paired
    comparison; the leakage guard of the L.9 fix applies to the decoded population, which this function cannot
    see. An event inside one side's series but outside the other's is counted in ``n_unmatched_events``."""
    rows = []
    key = ["site_id", "technology", "event"]
    ta = set(map(tuple, err_a[["site_id", "technology"]].drop_duplicates().to_numpy()))
    tb = set(map(tuple, err_b[["site_id", "technology"]].drop_duplicates().to_numpy()))
    only_first, only_second = len(ta - tb), len(tb - ta)
    m = err_a[key + ["capped_abs_error"]].merge(err_b[key + ["capped_abs_error"]], on=key, suffixes=("_a", "_b"),
                                                how="outer", indicator=True)
    for (tech, ev), g0 in m.groupby(["technology", "event"]):
        g = g0[g0["_merge"] == "both"].assign(block_id=lambda x: x["site_id"].map(blocks))
        diff = (g["capped_abs_error_b"] - g["capped_abs_error_a"]).to_numpy()
        est = float(diff.mean()) if len(diff) else float("nan")
        groups = block_indices(g["block_id"]) if len(g) else []
        vals = []
        if len(g) >= design.MIN_N_INTERVAL and len(groups) >= 2:
            for draw in replicate_draws(len(groups), n_boot, paths.SEED):
                vals.append(diff[np.concatenate([groups[j] for j in draw])].mean())
        lo, hi = (np.quantile(vals, [0.025, 0.975]) if vals else (float("nan"), float("nan")))
        rows.append({"comparison": label, "technology": tech, "event": ev, "n_targets": len(g),
                     "n_only_first": only_first, "n_only_second": only_second,
                     "n_unmatched_events": int((g0["_merge"] != "both").sum()),
                     "mean_capped_abs_error_diff_second_minus_first": est, "lo": float(lo), "hi": float(hi),
                     "level": 0.95, "interval": "paired spatial block bootstrap, percentile",
                     "quantity_type": "detected"})
    return rows


def _recall_curves(st: pd.DataFrame, floor: dict, n_boot: int, set_name: str, track: str) -> tuple[list, list]:
    curves, sums = [], []
    pos = st[st["truth"] == 1]
    tech = st["technology"].iloc[0] if len(st) else ""
    for col in ("mw", "mwh", "m2"):
        if col == "mwh" and tech != "battery":
            continue
        p = pos[pos[col].notna() & (pos[col] > 0)]
        if len(p) < 3 or p["detected"].nunique() < 2:
            sums.append({"set": set_name, "track": track, "technology": tech, "size_col": col, "n": len(p),
                         "status": "not_estimable", "floor_status": floor["status"]})
            continue
        c, s = recall_curve(p, col, n_boot=n_boot)
        status = "reported" if floor["reportable"] else "below_precision_floor"
        if not floor["reportable"]:
            s = {**s, "min_detectable_size": float("nan"), "mds_lo": float("nan"), "mds_hi": float("nan")}
        s.update({"set": set_name, "track": track, "technology": tech, "status": status,
                  "floor_status": floor["status"],
                  "size_type": "observed (registry)" if col in ("mw", "mwh") else "detected (DOP outline)"})
        sums.append(s)
        curves.append(c.assign(set=set_name, track=track, technology=tech, status=status))
    return curves, sums


def evaluate_sets(sets: dict[str, dict[str, pd.DataFrame]], n_boot: int) -> dict[str, pd.DataFrame]:
    """`sets`: set name -> track -> site table (one row per target, all technologies). Returns metric tables. The
    floor lift test and the largest-class intervals use the level of the cell, `design.cell_level` (review B2)."""
    prf, strat, floors, curves, sums, hard = [], [], [], [], [], []
    for sname, by_track in sets.items():
        for track, st in by_track.items():
            lvl = design.cell_level(sname, track)
            for tech, g in st.groupby("technology"):
                fl = floor_check(g, n_boot=n_boot, level=lvl, valid_threshold=bool(np.isfinite(g["theta"].iloc[0])))
                floors.append({"set": sname, "track": track, "technology": tech, **fl})
                c, s = _recall_curves(g, fl, n_boot, sname, track)
                curves += c
                sums += s
                largest = _largest(g, tech)
                if len(largest):
                    t = prf_table(largest, by=["technology"], n_boot=n_boot, level=lvl)
                    strat.append(t.assign(set=sname, track=track, stratum="largest_class_primary",
                                          value=f">={design.LARGEST_CLASS_MIN_MW[tech]:g} MW",
                                          floor_status=fl["status"]))
            t = prf_table(st, by=["technology"], n_boot=n_boot)
            prf.append(t.assign(set=sname, track=track))
            for col in ("size_class", "region", "colocation", "stratum"):
                if col not in st or st[col].isna().all():
                    continue
                sub = st[st[col].notna()]
                if col == "size_class":  # recall by size class: positives of the class only
                    sub = sub[sub["truth"] == 1]
                t = prf_table(sub, by=["technology", col], n_boot=n_boot)
                strat.append(t.rename(columns={col: "value"}).assign(set=sname, track=track, stratum=col))
            neg = st[(st["truth"] == 0) & st["stratum"].isin(["hard_negative", "random_negative"])]
            neg = neg.assign(confuser=neg["osm_category"].fillna("random"))
            for (tech, stratum, cat), g in neg.groupby(["technology", "stratum", "confuser"]):
                r = block_bootstrap(g, lambda x: float(x["detected"].mean()), "block_id", n_boot)
                hard.append({"set": sname, "track": track, "technology": tech, "stratum": stratum,
                             "confuser_class": cat, "n": len(g), "fp": int(g["detected"].sum()),
                             "fp_rate": r.estimate, "lo": r.lo, "hi": r.hi, "level": 0.95,
                             "n_unscorable": int((~np.isfinite(g["score"])).sum()),
                             "interval": "spatial block bootstrap, percentile", "quantity_type": "detected"})
    return {"metrics": pd.concat(prf, ignore_index=True) if prf else pd.DataFrame(),
            "metrics_strata": pd.concat(strat, ignore_index=True) if strat else pd.DataFrame(),
            "precision_floor": pd.DataFrame(floors),
            "recall_curve": pd.concat(curves, ignore_index=True) if curves else pd.DataFrame(),
            "recall_curve_summary": pd.DataFrame(sums), "hard_negatives": pd.DataFrame(hard)}


def h1_cells(st: pd.DataFrame, set_name: str, track: str, n_boot: int, sensitivity: str,
             floor: float = design.PRECISION_FLOOR, seed: int = paths.SEED) -> list[dict]:
    """Compact H1 evaluation of one sensitivity: per technology the floor status, all-size metrics and the
    largest-class rule at the level of the cell (`design.cell_level`)."""
    lvl = design.cell_level(set_name, track)
    rows = []
    for tech, g in st.groupby("technology"):
        fl = floor_check(g, n_boot=n_boot, level=lvl, seed=seed, floor=floor,
                         valid_threshold=bool(np.isfinite(g["theta"].iloc[0])))
        big = _largest(g, tech)
        t = prf_table(big, by=["technology"], n_boot=n_boot, level=lvl, seed=seed).set_index("metric") \
            if len(big) else None
        a = prf_table(g, by=["technology"], n_boot=n_boot, seed=seed).set_index("metric")
        row = {"sensitivity": sensitivity, "set": set_name, "track": track, "technology": tech, "level": lvl,
               "n": len(g), "n_pos": int((g["truth"] == 1).sum()), "theta": float(g["theta"].iloc[0]),
               "floor": floor, "floor_status": fl["status"], "reportable": fl["reportable"],
               "h1_decision": h1_rule(t), "seed": seed}
        for m in ("recall", "precision", "f1"):
            row[f"{m}_all"] = a.loc[m, "estimate"]
        if t is not None:
            row["n_largest_pos"] = int(t.loc["recall", "n_pos"])
            for m in ("recall", "precision"):
                row[f"{m}_largest"], row[f"{m}_largest_lo"], row[f"{m}_largest_hi"] = (
                    t.loc[m, "estimate"], t.loc[m, "lo"], t.loc[m, "hi"])
        row["quantity_type"] = "detected"
        rows.append(row)
    return rows


def fp_per_area(hard: pd.DataFrame) -> pd.DataFrame:
    """Modelled false positives per 1,000 km2 from the random negatives: rate per chip cell / cell area. The 80 m
    cell is primary; 40 m and 160 m are the M12 sensitivity."""
    r = hard[hard["stratum"] == "random_negative"]
    rows = []
    for (s, tr, tech), g in r.groupby(["set", "track", "technology"]):
        n, fp = int(g["n"].sum()), int(g["fp"].sum())
        rate = fp / n if n else float("nan")
        lo, hi = g["lo"].iloc[0], g["hi"].iloc[0]
        for side in design.SCAN_CELL_SIDES_M:
            km2 = (side / 1000.0) ** 2
            k = 1000.0 / km2
            rows.append({"set": s, "track": tr, "technology": tech, "n_random_negatives": n, "fp": fp,
                         "fp_rate_per_cell": rate, "cell_side_m": side, "cell_km2": km2,
                         "primary": bool(np.isclose(km2, design.SCAN_CELL_KM2)), "fp_per_1000km2": rate * k,
                         "lo": lo * k if len(g) == 1 else float("nan"), "hi": hi * k if len(g) == 1 else float("nan"),
                         "quantity_type": "modelled (random-negative rate scaled by cell area; Phase 5 scan "
                                          "replaces it)"})
    return pd.DataFrame(rows)


def _paired(a_: pd.DataFrame, b_: pd.DataFrame, population: str, truth: str, n_boot: int) -> list[dict]:
    out = []
    for tech in design.TECHNOLOGIES:
        aa, bb = a_[a_["technology"] == tech], b_[b_["technology"] == tech]
        if set(aa["site_id"]) != set(bb["site_id"]):
            raise LeakageError(f"{tech}, {population}: the tracks were scored on different fold-0 targets")
        if aa.empty:
            continue
        tag = {"technology": tech, "population": population, "truth": truth}
        for metric in ("recall", "precision", "f1"):
            out.append({**paired_difference(aa, bb, metric, n_boot=n_boot), **tag, "stratum": "all",
                        "value": "all"})
        for cls in design.SIZE_CLASS_LABELS:
            ia = aa[(aa["size_class"] == cls) & (aa["truth"] == 1)]
            ib = bb[bb["site_id"].isin(ia["site_id"])]
            if len(ia):
                out.append({**paired_difference(ia, ib, "recall", n_boot=n_boot), **tag, "stratum": "size_class",
                            "value": cls})
    return out


def _small_sites_rule(p: pd.DataFrame, a_ok: bool, b_ok: bool) -> tuple[str, str]:
    """Registered small-sites rule (plan Section 13, decision-table entry) plus the two branches logged in the
    'Decision-table branches outside the registered rule' entry (review m5)."""
    if p.empty or not np.isfinite(p["lo"].iloc[0]):
        return "inconclusive (paired interval not estimable)", ""
    lo, hi, est = p["lo"].iloc[0], p["hi"].iloc[0], p["difference_b_minus_a"].iloc[0]
    ev = f"recall B minus A {est:.2f} [{lo:.2f}, {hi:.2f}], n {int(p['n_targets'].iloc[0])}"
    if not (a_ok or b_ok):
        return "neither (both below the precision floor)", ev
    if lo > 0 and b_ok:
        return "Track B", ev
    if hi < 0 and a_ok:
        return "Track A", ev
    return ("no difference shown: Track A (no DOP needed)" if a_ok else "Track B (Track A below floor)"), ev


def decision_table(metrics_strata: pd.DataFrame, floors: pd.DataFrame, paired: pd.DataFrame,
                   tl_paired: pd.DataFrame, curves: pd.DataFrame, cost: pd.DataFrame,
                   noise: pd.DataFrame | None = None) -> pd.DataFrame:
    """KICKOFF 6.0 decision table. Rules: plan Section 13 (decision-table entry of 2026-11-19, and the entries of
    `docs/research/phase4_review_fixes.md`). Primary columns use the pass-2 truth; the ``*_pass1_truth`` columns
    repeat the rule on the pass-1 truth, which does not share the DOP chip with the Track B input (review M3)."""
    rows = []

    def floor_of(sset, track, tech):
        fl = floors[(floors["set"] == sset) & (floors["track"] == track) & (floors["technology"] == tech)]
        return (bool(len(fl) and fl["reportable"].iloc[0]), fl["status"].iloc[0] if len(fl) else "n/a",
                fl["level"].iloc[0] if len(fl) else float("nan"))

    def h1(track, tech, sset):
        m = metrics_strata[(metrics_strata["set"] == sset) & (metrics_strata["track"] == track)
                           & (metrics_strata["technology"] == tech)
                           & (metrics_strata["stratum"] == "largest_class_primary")]
        if m.empty:
            return "no data", "", False
        r = m.set_index("metric")
        dec = h1_rule(r)
        fl_ok, fl_status, _ = floor_of(sset, track, tech)
        lvl = r.loc["recall", "level"]
        txt = (f"{dec}: recall {r.loc['recall', 'estimate']:.2f} [{r.loc['recall', 'lo']:.2f}, "
               f"{r.loc['recall', 'hi']:.2f}], precision {r.loc['precision', 'estimate']:.2f} "
               f"[{r.loc['precision', 'lo']:.2f}, {r.loc['precision', 'hi']:.2f}] at {lvl:.4f}; floor {fl_status}")
        return dec, txt, dec == "supported" and fl_ok

    def national(sfx):
        _a, ta, a_ok = h1("A", tech, design.H1_PRIMARY_SET["A"] + sfx)
        _b, tb, b_ok = h1("B", tech, design.H1_PRIMARY_SET["B"] + sfx)
        rec = ("Track A (Sentinel only suffices)" if a_ok else
               "Track B in open-DOP states; Track A not sufficient" if b_ok else
               "neither track meets the H1 rule")
        return ta, tb, rec

    for tech in design.TECHNOLOGIES:
        ta, tb, rec = national("")
        ta1, tb1, rec1 = national(f"{SEP}pass1_truth")
        rows.append({"purpose": "national monitoring", "technology": tech,
                     "criterion": "H1 rule in the largest class (plan 7.1) and precision floor",
                     "track_a": ta, "track_b": tb, "recommendation": rec, "track_a_pass1_truth": ta1,
                     "track_b_pass1_truth": tb1, "recommendation_pass1_truth": rec1})
        row = {"purpose": "small sites", "technology": tech,
               "criterion": f"paired recall difference in the {design.SIZE_CLASS_LABELS[0]} MW class, "
                            "fold 0 open-DOP targets, both operating points above the precision floor"}
        for col, pop, truth, sset in (("", "open_dop", "pass2", "fold0_open_dop"),
                                      ("_pass1_truth", "open_dop", "pass1", f"fold0_open_dop{SEP}pass1_truth"),
                                      ("_with_dop_flight", "with_dop_flight", "pass2",
                                       f"fold0_open_dop{SEP}with_dop_flight")):
            p = paired[(paired["technology"] == tech) & (paired["stratum"] == "size_class")
                       & (paired["value"] == design.SIZE_CLASS_LABELS[0]) & (paired["metric"] == "recall")
                       & (paired["population"] == pop) & (paired["truth"] == truth)] if len(paired) else paired
            a_ok, a_st, _ = floor_of(sset, "A", tech)
            b_ok, b_st, _ = floor_of(sset, "B", tech)
            r, ev = _small_sites_rule(p, a_ok, b_ok)
            row.update({f"track_a{col}": f"floor {a_st}", f"track_b{col}": f"floor {b_st}",
                        f"evidence{col}": ev, f"recommendation{col}": r})
        rows.append(row)
        t = tl_paired[(tl_paired["comparison"] == "track_B_minus_A_hmm") & (tl_paired["technology"] == tech)
                      & (tl_paired["event"] == "S")] if len(tl_paired) else pd.DataFrame()
        if t.empty or not np.isfinite(t["lo"].iloc[0]):
            rec, ev = "inconclusive (paired interval not estimable)", ""
        else:
            lo, hi, est = t["lo"].iloc[0], t["hi"].iloc[0], t["mean_capped_abs_error_diff_second_minus_first"].iloc[0]
            ev = f"capped |e_S| B minus A {est:.2f} months [{lo:.2f}, {hi:.2f}], n {int(t['n_targets'].iloc[0])}"
            rec = "Track B" if hi < 0 else "Track A" if lo > 0 else "no difference shown: Track A (no DOP needed)"
        nz = noise[noise["technology"] == tech]["label_noise"].iloc[0] if noise is not None and len(noise) else ""
        rows.append({"purpose": "timing", "technology": tech,
                     "criterion": "paired difference of the capped start error (HMM), fold 0 open-DOP targets",
                     "evidence": ev, "recommendation": rec, "label_noise": nz})
        has_m2 = bool(len(curves) and ((curves.get("size_col", pd.Series(dtype=str)) == "m2")
                                       & (curves.get("track", pd.Series(dtype=str)) == "B")).any())
        rows.append({"purpose": "capacity estimates", "technology": tech,
                     "criterion": "footprint-to-capacity calibration (A14) is a Phase 5 task",
                     "evidence": f"Track B DOP outline areas available: {has_m2}; Track A footprint calibration "
                                 "not yet fitted",
                     "recommendation": "pending Phase 5 (A14); Track B measures footprints directly"})
    for _, c in cost.iterrows():
        rows.append({"purpose": "runtime and quota", "technology": "both", "criterion": c["item"],
                     "track_a": c.get("track_a", ""), "track_b": c.get("track_b", ""),
                     "recommendation": "descriptive"})
    out = pd.DataFrame(rows)
    # Section 13 row of 2026-11-19 (shared DOP): a decision is robust only if both truths give it (review r2 n11)
    both = out["recommendation_pass1_truth"].notna()
    out["robust_to_shared_dop"] = pd.Series(pd.NA, index=out.index, dtype="boolean")
    out.loc[both, "robust_to_shared_dop"] = (out.loc[both, "recommendation"]
                                             == out.loc[both, "recommendation_pass1_truth"]).to_numpy()
    out["quantity_type"] = "detected (model output scored against author labels)"
    out["note"] = ("pass-2 truth was made with the DOP chip that the Track B classifier reads; the pass-1 columns "
                   "do not share it (review M3)")
    return out


def stop_rule(timeline_summary: pd.DataFrame, metrics_strata: pd.DataFrame) -> list[str]:
    """Plan 3.5 on every fold-0 summary set, track and method (review M5). Every set needs n >= MIN_N_INTERVAL
    (Section 13, 2026-12-04): a perfect score on fewer targets is reported by `stop_rule_small_n`, not stopped."""
    stop = []
    ts = timeline_summary
    if len(ts):
        ts = ts[ts["set"].astype(str).str.startswith("fold0") & (ts["event"] == "S")
                & (ts.get("sensitivity", PRIMARY) == PRIMARY)]
        hit = ts[(ts["n"] >= design.MIN_N_INTERVAL) & (ts["mdae"] == 0) & (ts["share_within_0"] >= 0.9)]
        if len(hit):
            where = sorted({f"{r['set']} track {r['track']} {r['method']} {r['technology']}"
                            for _, r in hit.iterrows()})
            stop.append(f"start MdAE 0 with at least 90 % exact on fold 0 ({'; '.join(where)})")
    ms = metrics_strata
    if len(ms):
        m = ms[ms["set"].astype(str).str.startswith("fold0") & (ms["stratum"] == "size_class")
               & (ms["value"] == design.SIZE_CLASS_LABELS[0]) & (ms["metric"] == "recall")
               & (ms["estimate"] == 1.0)]
        m = m[m["n"] >= design.MIN_N_INTERVAL]
        if len(m):
            where = sorted({f"{r['set']} track {r['track']} {r['technology']}" for _, r in m.iterrows()})
            stop.append(f"recall 1.0 in the 1 to 5 MW class on fold 0 ({'; '.join(where)})")
    return stop


def stop_rule_small_n(timeline_summary: pd.DataFrame, metrics_strata: pd.DataFrame) -> list[str]:
    """Perfect plan 3.5 scores on fewer than MIN_N_INTERVAL targets: reported as small-sample, never a stop."""
    flags = []
    ts = timeline_summary
    if len(ts):
        ts = ts[ts["set"].astype(str).str.startswith("fold0") & (ts["event"] == "S")
                & (ts.get("sensitivity", PRIMARY) == PRIMARY)]
        for _, r in ts[(ts["n"] < design.MIN_N_INTERVAL) & (ts["mdae"] == 0)
                       & (ts["share_within_0"] >= 0.9)].iterrows():
            flags.append(f"start MdAE 0 on n={int(r['n'])}: {r['set']} track {r['track']} {r['method']} "
                         f"{r['technology']}")
    ms = metrics_strata
    if len(ms):
        m = ms[ms["set"].astype(str).str.startswith("fold0") & (ms["stratum"] == "size_class")
               & (ms["value"] == design.SIZE_CLASS_LABELS[0]) & (ms["metric"] == "recall")
               & (ms["estimate"] == 1.0) & (ms["n"] < design.MIN_N_INTERVAL)]
        for _, r in m.iterrows():
            flags.append(f"recall 1.0 in 1 to 5 MW on n={int(r['n'])}: {r['set']} track {r['track']} "
                         f"{r['technology']}")
    return sorted(set(flags))


def quarantine_dir(out_dir: Path) -> Path:
    """Where outputs go when the stop rule fires: never under results/ or figures/ (review m9)."""
    out_dir = Path(out_dir)
    if _protected(out_dir):
        return paths.PROCESSED / "models" / "quarantine_leakage_audit"
    return out_dir / "quarantine_leakage_audit"


# ---------------------------------------------------------------------------------------------------- run


def run(inputs: Phase4Inputs, out_dir: Path, settings: Phase4Settings | None = None) -> dict[str, pd.DataFrame]:
    """Guard, then the logged attempt: every attempt appends ``started`` and then ``freeze_written``,
    ``fold0_scoring`` and one of ``completed``, ``stopped``, ``refused`` or ``failed`` to the run log (review r2 n2).
    A freeze that already exists stops the run before any computation (`FreezeExistsError`; `recover_freeze`)."""
    s = settings or Phase4Settings()
    out_dir = Path(out_dir)
    fpath = freeze_path_of(s)
    try:
        real = guard_output(out_dir, inputs, s)  # before anything is computed or written (B1, M6, r2 n2)
        if fpath.exists():
            raise FreezeExistsError(f"{fpath} exists: the freeze is written once. After a failed or killed attempt "
                                    "use the logged recovery (`python -m bo.models.phase4 --recover --reason ...`)")
    except (OutputLocationError, FreezeExistsError, LeakageError) as e:
        log_refusal(inputs, out_dir, e)  # review r3 n14: refusals before `started` are attempts too
        raise
    mode = "real" if real else ("rehearsal" if inputs.rehearsal else "dry")
    log = RunLog(run_log_path(mode, out_dir), mode, label_quality.pass1_store_sha256(inputs.labels_dir))
    log.event("started", detail=f"out_dir={out_dir.name}")
    try:
        res = _run(inputs, out_dir, s, real, log)
    except LeakageAuditStop as e:
        log.event("stopped", detail=str(e)[:300])
        raise
    except (InsufficientLabelsError, label_quality.RelabelAgreementError,
            sensitivities.SensitivityNotReadyError) as e:
        log.event("refused", detail=f"{type(e).__name__}: {str(e)[:300]}")
        raise
    except BaseException as e:
        log.event("failed", detail=f"{type(e).__name__}: {str(e)[:300]}")
        raise
    log.event("completed")
    return res


def _run(inputs: Phase4Inputs, out_dir: Path, s: Phase4Settings, real: bool, runlog: RunLog
         ) -> dict[str, pd.DataFrame]:
    fpath = freeze_path_of(s)
    usable, unusable = dop_usability(inputs)
    inputs = dataclasses.replace(  # a blank chip counts as no DOP: never a Track B input
        inputs, dop_images=inputs.dop_images[inputs.dop_images["site_id"].astype(str).isin(usable)])
    gate = check_label_gate(inputs.labels_dir, inputs.splits, usable,
                            inputs.labeller_id, rehearsal=inputs.rehearsal)
    n_labels = gate["n_fold0"] + gate["n_dev"]
    if real:
        agreement = label_quality.load_agreement(label_quality.agreement_path(), inputs.labels_dir)
        model_agreement = label_quality.load_model_agreement(label_quality.model_agreement_path(), inputs.labels_dir)
        sensitivities.check_ready()
    else:
        agreement = label_quality.load_agreement(s.relabel_agreement_path, inputs.labels_dir) \
            if s.relabel_agreement_path is not None else None
        model_agreement = label_quality.load_model_agreement(s.model_agreement_path, inputs.labels_dir) \
            if s.model_agreement_path is not None else None
    noise = label_quality.noise_floor(agreement)
    sens = s.sensitivities
    t0 = time.perf_counter()
    timing: dict[str, float] = {}

    # --- labels and targets (decision items 3 and 4; Section 13 2026-11-20: model labels on folds 1 to 4, author
    # labels on fold 0, the model's fold-0 labels never loaded)
    splits_all = validate_splits(inputs.splits)
    lab = {t: label_sources.assemble(inputs.labels_dir, splits_all, t, inputs.labeller_id, inputs.rehearsal,
                                     unusable_dop=unusable) for t in TRACKS}
    author = gate["author_labeller"]
    keys = inputs.features[["site_id", "month"]]
    tgt = {t: monthly_targets(lab[t], keys, **PRIMARY_MAPPING) for t in TRACKS}
    # entry part (e): training labels restricted to high model confidence (fold-0 author rows unchanged)
    tgt_hc = {t: monthly_targets(label_sources.high_confidence(lab[t]), keys, **PRIMARY_MAPPING)
              for t in TRACKS} if sens else {}
    tgt_clear = {t: monthly_targets(lab[t], keys, onset=SENSITIVITY_ONSET, brackets=PRIMARY_MAPPING["brackets"])
                 for t in TRACKS} if sens else {}
    tgt_mid = monthly_targets(lab["B"], keys, onset=PRIMARY_MAPPING["onset"], brackets="midpoint") if sens else None
    # Section 13, 2026-12-03 (c): development training labels from the earlier model labeller, fold-0 truth unchanged
    prev = label_sources.SENSITIVITY_MODEL_LABELLER
    tgt_prev: dict[str, pd.DataFrame] = {}
    if sens and prev != label_sources.MODEL_LABELLER:
        for t in TRACKS:
            try:
                lab_prev = label_sources.assemble(inputs.labels_dir, splits_all, t, inputs.labeller_id,
                                                  inputs.rehearsal, unusable_dop=unusable, model_labeller=prev)
            except (LeakageError, ValueError):
                continue  # the earlier labeller's rows are missing: recorded as not estimable below
            tgt_prev[t] = monthly_targets(lab_prev, keys, **PRIMARY_MAPPING)
    eval_truth_targets = tgt["B"]  # pass 2 (fallback pass 1, flagged) is the primary truth for both tracks
    splits = validate_splits(inputs.splits)
    splits = splits[splits["queue_id"].isin(set(tgt["A"]["site_id"]) | set(tgt["B"]["site_id"]))]
    folds = _fold_series(splits)
    # circularity guard: the whole feature table, not only the chosen columns, must be allow-listed imagery
    assert_no_registry_inputs(inputs.features)
    assert_model_inputs(list(s.detector_features), track="A")
    dopclf.check_image_table(inputs.dop_images)
    extra = sorted(set(inputs.dop_images.columns) - {"site_id", "flight_month", "flight_month_source",
                                                     *dopclf.DOP_IMAGE_FEATURES})
    if extra:
        raise CircularityError(f"DOP image table carries columns outside the DOP allow-list: {extra}")

    dop_cfgs = {t: dopclf.DopClfConfig(t) for t in design.TECHNOLOGIES}
    dop_area = {t: dopclf.DopClfConfig(t, features=("dopx_area_m2",)) for t in design.TECHNOLOGIES}
    tds = {t: TrackData(t, inputs, tgt[t], splits, dop_cfgs) for t in TRACKS}
    if sens:
        tds["A_clear"] = TrackData("A", inputs, tgt_clear["A"], splits, dop_cfgs)
        tds["B_clear"] = TrackData("B", inputs, tgt_clear["B"], splits, dop_cfgs, slot_targets=tgt["B"])
        tds["B_area"] = TrackData("B", inputs, tgt["B"], splits, dop_area)
        for t in TRACKS:
            tds[f"{t}_hc"] = TrackData(t, inputs, tgt_hc[t], splits, dop_cfgs)
        for t, tp in tgt_prev.items():  # restricted to the sites of the primary population (identical folds)
            tgt_prev[t] = tp[tp["site_id"].isin(set(splits["queue_id"]))].reset_index(drop=True)
            tds[f"{t}_prev"] = TrackData(t, inputs, tgt_prev[t], splits, dop_cfgs)
    dstart, dend = design.dev_window()
    hstart, hend = design.holdout_window()
    truth_dev = {t: _truth(tgt[t], splits, dstart, dend) for t in TRACKS}
    if sens:
        truth_dev.update({f"{t}_clear": _truth(tgt_clear[t], splits, dstart, dend) for t in TRACKS})
        truth_dev.update({f"{t}_hc": _truth(tgt_hc[t], splits, dstart, dend) for t in TRACKS})
        truth_dev.update({f"{t}_prev": _truth(tgt_prev[t], splits, dstart, dend) for t in tgt_prev})

    # --- development: detectors, primary and every sensitivity variant (before the freeze)
    dev: dict[tuple[str, str], DevChoice] = {}
    variants: list[DetVariant] = []
    not_estimable: list[dict] = []
    det_not_estimable: list[dict] = []
    for t in TRACKS:
        tt = time.perf_counter()
        for tech in design.TECHNOLOGIES:
            try:
                d = develop_track(tds[t], tech, s, truth_dev[t])
            except ValueError as e:
                # Plan Section 13, 2026-12-09 (extends (f) of 2026-12-03 to the primary choice): a detector
                # component that cannot be fitted on the development labels is recorded, never filled in,
                # and the run continues with the other technologies.
                if not one_class_condition(str(e)):
                    raise
                det_not_estimable.append({"component": PRIMARY, "track": t, "technology": tech,
                                           "status": "not_estimable", "reason": str(e)})
                continue
            dev[(t, tech)] = d
            variants.append(DetVariant(PRIMARY, t, tech, d.cfg, d.variant, d.theta, t, "struct"))
        timing[f"develop_track{t}"] = time.perf_counter() - tt
        if sens:
            tt = time.perf_counter()
            for tech in design.TECHNOLOGIES:
                if (t, tech) not in dev:  # the primary choice is not estimable; its refits cannot exist either
                    continue
                variants += sensitivity_variants(t, tech, dev[(t, tech)], s, tds, truth_dev, not_estimable)
            timing[f"develop_sensitivities_track{t}"] = time.perf_counter() - tt

    # --- development: timelines (plan 4.4, 4.3)
    dev_sites = list(folds[folds.isin(design.DEV_FOLDS)].index)
    tl_cfg: dict[tuple[str, str], th.TimelineConfig] = {}
    tl_meta, tl_tuning = [], []
    tl_not_estimable: list[dict] = []
    tl_var: dict[tuple[str, str, str], tlv.VariantFit] = {}
    brackets = {t: {tech: th.label_brackets(lab[t], tech) for tech in design.TECHNOLOGIES} for t in TRACKS}
    eval_brackets = {tech: th.label_brackets(lab["B"], tech) for tech in design.TECHNOLOGIES}
    mid_brackets = {tech: th.label_brackets(lab["B"], tech, brackets="midpoint") for tech in design.TECHNOLOGIES}
    dev_slot = tds["B"].slot_for(design.DEV_FOLDS)
    if s.run_timeline:
        for t in TRACKS:
            tt = time.perf_counter()
            for tech in design.TECHNOLOGIES:
                pop = th.date_population(tgt[t], tech)
                sites = [x for x in dev_sites if x in pop]
                base_ok = th.training_base(tgt[t], brackets[t][tech], sites, tech)
                cfg0 = th.TimelineConfig(tech, (s.timeline_candidates[tech][0],), t)
                try:
                    cfg, log = th.tune(inputs.features, tgt[t], brackets[t][tech], folds.to_dict(), sites, cfg0,
                                       s.timeline_candidates[tech], slot=dev_slot if t == "B" else None,
                                       spatial_only=not base_ok["met"], max_features=s.timeline_max_features,
                                       bocpd_grid=s.bocpd_grid)
                except ValueError as e:
                    if "no feature set gives a finite J" not in str(e):
                        raise
                    # Section 13, 2026-12-03 (e), after plan 4.3 branch 3: no timeline can be fitted on the
                    # development labels; recorded as not estimable, never filled in. The run continues.
                    tl_not_estimable.append({**base_ok, "track": t, "n_dev_targets": len(sites),
                                             "status": "not_estimable", "reason": str(e)})
                    tl_meta.append({**base_ok, "track": t, "n_dev_targets": len(sites),
                                    "guard": "not estimable", "features": ""})
                    continue
                tl_cfg[(t, tech)] = cfg
                if sens:  # S3, S15, S16, S17 (docs/research/timeline_sensitivities.md Section 3): fitted before
                    tl_var.update(timeline_variants(inputs.features, tgt[t], brackets[t][tech], folds.to_dict(),
                                                    sites, dev_sites, cfg, t, tech,
                                                    dev_slot if t == "B" else None, not base_ok["met"]))
                tl_tuning.append(log.assign(track=t, technology=tech))
                tl_meta.append({**base_ok, "track": t, "n_dev_targets": len(sites),
                                "guard": "temporal and spatial" if base_ok["met"]
                                else "spatial only (plan 4.3 branch 3)", "features": "+".join(cfg.features)})
            timing[f"timeline_track{t}"] = time.perf_counter() - tt

    # --- freeze (plan 3.3): every component once, before fold 0
    comps = {}
    for v in variants:
        comps[v.component()] = {"config": v.frozen_config(), "track": v.track,
                                "features": _input_cols(v.cfg), "hyperparameters": v.cfg.hyperparameters()}
    dop_components = {PRIMARY: dop_cfgs, "dop_area_only": dop_area} if sens else {PRIMARY: dop_cfgs}
    for vname, cfgs in dop_components.items():
        for c in cfgs.values():
            name = c.component() if vname == PRIMARY else f"{c.component()}{SEP}{vname}"
            comps[name] = {"config": c.as_dict(), "track": "DOP", "features": list(c.features),
                           "hyperparameters": {"c": c.c}}
    for (t, tech), c in tl_cfg.items():
        comps[c.component()] = {"config": c.as_dict(), "track": t, "features": list(c.features),
                                "hyperparameters": c.as_dict()["bocpd"]}  # Track B fusion: config "track" B
    for vf in tl_var.values():
        comps[vf.component()] = {"config": vf.as_dict(), "track": vf.track, "features": list(vf.features),
                                 "hyperparameters": vf.as_dict()["bocpd"]}
    freeze.write_freeze(comps, path=fpath)
    runlog.event("freeze_written", json.loads(Path(fpath).read_text()).get("config_hash", ""))

    # --- fold 0, once (plan 9 step 5)
    runlog.event("fold0_scoring", detail="rehearsal: development fold standing in" if inputs.rehearsal else "")
    info = _site_info(lab["B"], inputs)
    truths = {"struct": _truth(eval_truth_targets, splits, hstart, hend),
              "pass1": _truth(tgt["A"], splits, hstart, hend)}
    if sens:
        truths["clear"] = _truth(tgt_clear["B"], splits, hstart, hend)
        truths["midpoint"] = _truth(tgt_mid, splits, hstart, hend)
    eval_truth_dev = _truth(eval_truth_targets, splits, dstart, dend)
    test_slot = tds["B"].slot_for(design.DEV_FOLDS, [design.TEST_FOLD])

    def score(pred, truth, theta, start, end, k=design.MIN_DETECTED_MONTHS, usable_col="usable"):
        out = [_score_sites(g, truth, theta[tech], start, end, k=k, usable_col=usable_col)
               for tech, g in pred.groupby("technology")]
        return _attach_strata(pd.concat(out, ignore_index=True), info, inputs)

    frames: dict[str, pd.DataFrame] = {}
    preds: dict[tuple[str, str, str], pd.DataFrame] = {}
    tt0 = {t: 0.0 for t in TRACKS}
    for v in sorted(variants, key=lambda x: bool(x.model_of)):  # own models first
        tt = time.perf_counter()
        freeze.guard_test_fold([design.TEST_FOLD], v.component(), v.frozen_config(), fpath)
        if v.track == "B":
            vname = "dop_area_only" if v.data == "B_area" else PRIMARY
            for c in dop_components[vname].values():
                name = c.component() if vname == PRIMARY else f"{c.component()}{SEP}{vname}"
                freeze.guard_test_fold([design.TEST_FOLD], name, c.as_dict(), fpath)
        if v.model_of:
            p = preds[(v.model_of, v.track, v.technology)]
        else:
            if v.data not in frames:
                frames[v.data] = tds[v.data].frame(fit_folds=design.DEV_FOLDS, predict_folds=[design.TEST_FOLD])
            tf = frames[v.data][frames[v.data]["technology"] == v.technology]
            det = Detector(v.cfg).fit(tf[tf["fold"].isin(design.DEV_FOLDS) & (tf["month"] <= design.DEV_END)])
            p = det.predict(tf)
            p["technology"] = v.technology
        preds[(v.name, v.track, v.technology)] = p
        tt0[v.track] += time.perf_counter() - tt
    for t in TRACKS:
        timing[f"fold0_track{t}"] = tt0[t]

    def fold0_pred(name, t):
        return pd.concat([preds[(name, t, tech)][preds[(name, t, tech)]["fold"] == design.TEST_FOLD]
                          for tech in design.TECHNOLOGIES if (name, t, tech) in preds], ignore_index=True)

    def thetas(name, t):
        vs = {v.technology: v for v in variants if v.name == name and v.track == t}
        return {tech: vs[tech].theta.theta for tech in vs}, next(iter(vs.values())).theta.k

    sets: dict[str, dict[str, pd.DataFrame]] = {
        k: {} for k in ("fold0_all", "fold0_open_dop", f"fold0_all{SEP}pass1_truth",
                        f"fold0_open_dop{SEP}pass1_truth", f"fold0_open_dop{SEP}with_dop_flight",
                        "dev_oof_spatial", "dev_sites_temporal_holdout")}
    season_rows: dict[str, pd.DataFrame] = {}
    cal_rows = []
    sens_tables: dict[str, dict[str, pd.DataFrame]] = {}
    for t in TRACKS:
        theta, _ = thetas(PRIMARY, t)
        p0 = fold0_pred(PRIMARY, t)
        st0 = score(p0, truths["struct"], theta, hstart, hend)
        sets["fold0_all"][t] = st0
        sets["fold0_open_dop"][t] = st0[st0["open_dop"].astype(bool)]
        sets[f"fold0_open_dop{SEP}with_dop_flight"][t] = st0[st0["open_dop"].astype(bool) & st0["has_dop_flight"]]
        st0s = score(p0, truths["pass1"], theta, hstart, hend)
        sets[f"fold0_all{SEP}pass1_truth"][t] = st0s
        sets[f"fold0_open_dop{SEP}pass1_truth"][t] = st0s[st0s["open_dop"].astype(bool)]
        sets["dev_oof_spatial"][t] = score(pd.concat(
            [dev[(t, tech)].oof for tech in design.TECHNOLOGIES if (t, tech) in dev], ignore_index=True),
            eval_truth_dev, theta, dstart, dend)
        pdev = pd.concat([preds[(PRIMARY, t, tech)][preds[(PRIMARY, t, tech)]["fold"].isin(design.DEV_FOLDS)]
                          for tech in design.TECHNOLOGIES if (PRIMARY, t, tech) in preds], ignore_index=True)
        sets["dev_sites_temporal_holdout"][t] = score(pdev, truths["struct"], theta, hstart, hend)
        # calibration (primary and the M6 isotonic variant) and monthly (season) classification on fold 0 over H
        for name in (PRIMARY, "isotonic") if sens else (PRIMARY,):
            pp = fold0_pred(name, t)
            m0 = pp[(pp["month"] >= hstart) & (pp["month"] <= hend)].drop(columns=["y"], errors="ignore").merge(
                eval_truth_targets[["site_id", "month", "technology", "y"]], on=["site_id", "month", "technology"])
            for tech, g in m0.groupby("technology"):
                cal = calibration_table(g["y"], g["p"]).assign(technology=tech, track=t, set="fold0_all",
                                                               sensitivity=name)
                cal["brier"] = brier(g["y"], g["p"])
                cal_rows.append(cal)
            if name == PRIMARY:
                sm = m0[m0["y"].notna() & m0["usable"].astype(bool)].copy()
                sm["truth"] = sm["y"]
                sm["detected"] = sm["p"] >= sm["technology"].map(theta)
                sm["season"] = season(sm["month"]).to_numpy()
                season_rows[t] = sm
        if not sens:
            continue
        # sensitivity site tables on the track's H1 primary-cell population
        for v in {x.name for x in variants if x.track == t and x.name != PRIMARY}:
            th_v, k_v = thetas(v, t)
            tv = truths["clear"] if v == "onset_clear" else truths["struct"]
            sens_tables.setdefault(v, {})[t] = _cell_population(score(fold0_pred(v, t), tv, th_v, hstart, hend,
                                                                      k=k_v), t)
        cell = _cell_population(st0, t)
        sens_tables.setdefault("bracket_midpoint", {})[t] = _cell_population(
            score(p0, truths["midpoint"], theta, hstart, hend), t)
        sens_tables.setdefault("s2_only_usable", {})[t] = _cell_population(
            score(p0, truths["struct"], theta, hstart, hend, usable_col="usable_s2"), t)
        sens_tables.setdefault("low_confidence_dropped", {})[t] = cell[cell["confidence"] != design.LOW_CONFIDENCE]
        for thr in design.SIZE_THRESHOLDS_SENSITIVITY_MW:
            keep = ~((cell["truth"] == 1) & (cell["mw"] < thr))
            sens_tables.setdefault(f"size_threshold_{thr:g}mw", {})[t] = cell[keep]
        od = st0[st0["open_dop"].astype(bool)]
        sens_tables.setdefault("flight_date_known", {})[t] = od[od["flight_date_known"]]

    res = evaluate_sets(sets, s.n_boot)
    season_tables = [prf_table(sm, by=["technology", "season"], n_boot=s.n_boot).assign(
        track=t, set="fold0_all", unit="target-month") for t, sm in season_rows.items() if len(sm)]
    res["metrics_season"] = pd.concat(season_tables, ignore_index=True) if season_tables else pd.DataFrame()
    res["calibration"] = pd.concat(cal_rows, ignore_index=True) if cal_rows else pd.DataFrame()

    # paired Track B minus Track A on identical fold-0 targets: primary (open-DOP, pass 2), pass-1 truth (M3),
    # targets with a usable DOP flight (M4) and with a published flight date (M15)
    paired = _paired(sets["fold0_open_dop"]["A"], sets["fold0_open_dop"]["B"], "open_dop", "pass2", s.n_boot)
    paired += _paired(sets[f"fold0_open_dop{SEP}pass1_truth"]["A"], sets[f"fold0_open_dop{SEP}pass1_truth"]["B"],
                      "open_dop", "pass1", s.n_boot)
    paired += _paired(sets[f"fold0_open_dop{SEP}with_dop_flight"]["A"],
                      sets[f"fold0_open_dop{SEP}with_dop_flight"]["B"], "with_dop_flight", "pass2", s.n_boot)
    if sens:
        paired += _paired(sens_tables["flight_date_known"]["A"], sens_tables["flight_date_known"]["B"],
                          "flight_date_known", "pass2", s.n_boot)
    res["paired_track_difference"] = pd.DataFrame(paired)

    # DOP coverage of the Track B targets (review M4): how many targets the DOP slot can reach at all
    cov = []
    for sname in ("fold0_all", "fold0_open_dop", "dev_sites_temporal_holdout"):
        for tech, g in sets[sname]["B"].groupby("technology"):
            cov.append({"set": sname, "technology": tech, "by": "all", "value": "all", "n_targets": len(g),
                        "n_with_dop_flight": int(g["has_dop_flight"].sum()),
                        "n_flight_date_known": int(g["flight_date_known"].sum()),
                        "n_open_dop": int(g["open_dop"].astype(bool).sum())})
    od = sets["fold0_open_dop"]["B"]
    for (tech, st_), g in od.groupby(["technology", "bundesland"]):
        cov.append({"set": "fold0_open_dop", "technology": tech, "by": "bundesland", "value": st_,
                    "n_targets": len(g), "n_with_dop_flight": int(g["has_dop_flight"].sum()),
                    "n_flight_date_known": int(g["flight_date_known"].sum()), "n_open_dop": len(g)})
    res["dop_coverage"] = pd.DataFrame(cov).assign(quantity_type="observed (target and flight counts)")

    # DOP contradiction of Track A detections (M9): author pass-2 answer (primary source, review M8) and the
    # Track B classifier at the M9 thresholds; on the pass-2 and the pass-1 truth. One error per contradiction.
    contra, sens_rows = [], []
    for truth_name, sset in (("pass2", "fold0_all"), ("pass1", f"fold0_all{SEP}pass1_truth")):
        base = sets[sset]["A"]
        sources = [("author", author_contradicted(base, lab["B"], truths["struct"]))]
        sources += [(f"classifier_{x:g}", dop_contradicted(base, test_slot, threshold=x))
                    for x in design.CONTRADICTION_THRESHOLDS]
        for src, flags in sources:
            ta = base.assign(dop_contradicted=flags.to_numpy())
            mc = prf_table(ta, by=["technology"], n_boot=s.n_boot).assign(
                set="fold0_all", track="A", truth=truth_name, contradiction_source=src,
                variant="dop_contradicted_as_error (M9)")
            n_c = (ta["dop_contradicted"] & ta["detected"]).groupby(ta["technology"]).sum()
            mc["n_detections_contradicted"] = mc["technology"].map(n_c)
            contra.append(mc)
            if sens:  # review r2 n5: on pass-1 truth the contradiction can change a decision
                name = f"contradiction_{src}" + ("" if truth_name == "pass2" else PASS1_SUFFIX)
                sens_tables.setdefault(name, {})["A"] = ta
    res["metrics_dop_contradiction"] = pd.concat(contra, ignore_index=True)

    # --- compact H1 table of every sensitivity, with the primary and the robustness flag (plan 11)
    if sens:
        for t in TRACKS:
            cell_set = design.H1_PRIMARY_SET[t]
            st_cell = sets[cell_set][t]
            sens_rows += h1_cells(st_cell, cell_set, t, s.n_boot, PRIMARY)
            for fl in design.FLOOR_SENSITIVITY:
                sens_rows += h1_cells(st_cell, f"{cell_set}{SEP}floor_{fl:g}", t, s.n_boot, f"floor_{fl:g}",
                                      floor=fl)
            for i in range(1, design.N_FURTHER_SEEDS + 1):
                sens_rows += h1_cells(st_cell, f"{cell_set}{SEP}seed", t, s.n_boot, f"seed_{paths.SEED + i}",
                                      seed=paths.SEED + i)
            sens_rows += h1_cells(sets[f"{cell_set}{SEP}pass1_truth"][t], f"{cell_set}{SEP}pass1_truth", t,
                                  s.n_boot, "pass1_truth")
            for name, by_track in sorted(sens_tables.items()):
                if t in by_track and len(by_track[t]):
                    sens_rows += h1_cells(by_track[t], f"{cell_set}{SEP}{name}", t, s.n_boot, name)
        sh = robustness_flags(pd.DataFrame(sens_rows))
        res["sensitivity_h1"] = sh
    res["sensitivity_register"] = sensitivities.register_table()

    # --- timelines on fold 0
    tl_err, tl_sum, tl_pair, tl_excl = [], [], [], []
    blocks = splits.set_index("queue_id")["block_id"]
    conf = info.set_index("site_id")["confidence"]
    if s.run_timeline:
        fold0 = list(folds[folds == design.TEST_FOLD].index)
        open0 = set(splits.loc[splits["fold"] == design.TEST_FOLD].loc[
            splits["open_dop"].astype(bool), "queue_id"]) if "open_dop" in splits else set(fold0)
        evs = ("S", "S_prime", "E")
        for t in TRACKS:
            for tech in design.TECHNOLOGIES:
                if (t, tech) not in tl_cfg:  # not estimable on the development labels (Section 13 (e))
                    continue
                cfg = tl_cfg[(t, tech)]
                freeze.guard_test_fold([design.TEST_FOLD], cfg.component(), cfg.as_dict(), fpath)
                in_track = [x for x in fold0 if t == "A" or x in open0]
                tl_excl.append({**th.date_exclusions(eval_truth_targets, tech, in_track), "track": t,
                                "set": "fold0_all" if t == "A" else "fold0_open_dop"})
                pop = th.date_population(eval_truth_targets, tech)
                pop_co = th.date_population(eval_truth_targets, tech, colocated=True)
                sites_fit = [x for x in dev_sites if x in th.date_population(tgt[t], tech)]
                meta_t = next(m for m in tl_meta if m["track"] == t and m["technology"] == tech)
                ft = th.fit_timeline(inputs.features, tgt[t], folds.to_dict(), sites_fit, cfg,
                                     slot=dev_slot if t == "B" else None,
                                     spatial_only=meta_t["guard"].startswith("spatial only"))
                slot0 = test_slot if t == "B" else None
                runs = [(PRIMARY, [x for x in in_track if x in pop], slot0)]
                if sens:
                    runs.append(("colocated", [x for x in in_track if x in pop_co], slot0))
                    if t == "B":
                        runs.append(("no_dop_emission", [x for x in in_track if x in pop], None))
                for (vt, vtech, vname), vf in tl_var.items():  # frozen timeline variants, fold 0 once
                    ev_sites = [x for x in in_track if x in pop]
                    if vt != t or vtech != tech or not ev_sites:
                        continue
                    freeze.guard_test_fold([design.TEST_FOLD], vf.component(), vf.as_dict(), fpath)
                    extra = (lambda sid, ax, _ft=ft, _sl=slot0: th._extra_emission(_ft, _sl, sid, ax)) \
                        if t == "B" else None
                    dv = tlv.decode_variant(vf, inputs.features, ev_sites, extra_of=extra, event_names=evs)
                    e = th.bracket_errors(dv, eval_brackets[tech])
                    e["open_dop"] = e["site_id"].isin(open0)
                    e["guard"] = meta_t["guard"]
                    e["sensitivity"] = vname
                    tl_err.append(e)
                for name, ev_sites, sl in runs:
                    if not ev_sites:
                        continue
                    det = th.decode(ft, inputs.features, ev_sites, slot=sl, event_names=evs)
                    variants_e = [(name, th.bracket_errors(det, eval_brackets[tech]))]
                    if name == PRIMARY and sens:
                        variants_e.append(("bracket_midpoint", th.bracket_errors(det, mid_brackets[tech])))
                        e0 = variants_e[0][1]
                        variants_e.append(("low_confidence_dropped",
                                           e0[e0["site_id"].map(conf) != design.LOW_CONFIDENCE]))
                    for vname, e in variants_e:
                        e = e.copy()
                        e["open_dop"] = e["site_id"].isin(open0)
                        e["guard"] = meta_t["guard"]
                        e["sensitivity"] = vname
                        tl_err.append(e)
                if sens:  # entry part (e): the frozen configuration refitted on high-confidence model labels
                    sites_hc = [x for x in dev_sites if x in th.date_population(tgt_hc[t], tech)]
                    ev_sites = [x for x in in_track if x in pop]
                    if sites_hc and ev_sites:
                        try:
                            ft_hc = th.fit_timeline(inputs.features, tgt_hc[t], folds.to_dict(), sites_hc, cfg,
                                                    slot=dev_slot if t == "B" else None,
                                                    spatial_only=meta_t["guard"].startswith("spatial only"))
                        except ValueError:
                            ft_hc = None
                        if ft_hc is not None:
                            e = th.bracket_errors(th.decode(ft_hc, inputs.features, ev_sites, slot=slot0,
                                                            event_names=evs), eval_brackets[tech])
                            e["open_dop"] = e["site_id"].isin(open0)
                            e["guard"] = meta_t["guard"]
                            e["sensitivity"] = "train_high_confidence"
                            tl_err.append(e)
        err = pd.concat(tl_err, ignore_index=True) if tl_err else pd.DataFrame(
            columns=["site_id", "technology", "track", "method", "event", "error", "capped_abs_error", "detected",
                     "event_in_holdout", "open_dop", "guard", "sensitivity"])
        by = ("technology", "track", "method", "event")
        for vname, ev in err.groupby("sensitivity"):
            sfx = "" if vname == PRIMARY else f"{SEP}{vname}"
            tl_sum.append(th.summarise_errors(ev, by=by).assign(set=f"fold0_all (Track B: open-DOP){sfx}",
                                                                sensitivity=vname))
            tl_sum.append(th.summarise_errors(ev[ev["open_dop"]], by=by).assign(set=f"fold0_open_dop{sfx}",
                                                                                sensitivity=vname))
            if vname == PRIMARY:
                tl_sum.append(th.summarise_errors(ev, by=(*by, "event_in_holdout")).assign(
                    set="fold0_all, split by event inside H", sensitivity=vname))
        prim_err = err[err["sensitivity"] == PRIMARY]
        for t in TRACKS:
            e = prim_err[prim_err["track"] == t]
            tl_pair += _paired_timeline(e[e["method"] == "hmm"], e[e["method"] == "bocpd"], blocks, s.n_boot,
                                        f"track{t}_bocpd_minus_hmm")
        ea = prim_err[(prim_err["track"] == "A") & (prim_err["method"] == "hmm") & prim_err["open_dop"]]
        eb = prim_err[(prim_err["track"] == "B") & (prim_err["method"] == "hmm")]
        tl_pair += _paired_timeline(ea, eb, blocks, s.n_boot, "track_B_minus_A_hmm")
    ts = pd.concat(tl_sum, ignore_index=True) if tl_sum else pd.DataFrame()
    if len(ts):  # plan 5 noise floor carried into every H2 table (review M6)
        ts = ts.merge(noise[["technology", "relabel_start_within_1", "label_noise"]], on="technology", how="left")
    res["timeline_errors_summary"] = ts
    res["timeline_paired"] = pd.DataFrame(tl_pair)
    res["timeline_exclusions"] = pd.DataFrame(tl_excl).assign(quantity_type="observed (label counts)") \
        if tl_excl else pd.DataFrame()
    res["timeline_config"] = pd.DataFrame(tl_meta)
    res["timeline_not_estimable"] = pd.DataFrame(
        tl_not_estimable, columns=["technology", "track", "n_starts", "n_completions", "required", "met",
                                   "n_dev_targets", "status", "reason"])
    res["timeline_tuning"] = pd.concat(tl_tuning, ignore_index=True) if tl_tuning else pd.DataFrame()
    res["label_noise_floor"] = noise.assign(quantity_type="observed (author labels)")

    # --- development tables, fold audit, cost
    res["detector_variants"] = pd.concat([d.variants for d in dev.values()], ignore_index=True)
    res["sensitivity_not_estimable"] = pd.DataFrame(
        not_estimable, columns=["sensitivity", "track", "technology", "status", "reason"])
    res["detector_not_estimable"] = pd.DataFrame(
        det_not_estimable, columns=["component", "track", "technology", "status", "reason"])
    res["detector_tuning"] = pd.concat([d.tuning for d in dev.values() if len(d.tuning)], ignore_index=True) \
        if any(len(d.tuning) for d in dev.values()) else pd.DataFrame()
    res["thresholds"] = pd.DataFrame([{"technology": v.technology, "track": v.track, "sensitivity": v.name,
                                       "variant": v.window_variant, "component": v.component(), **vars(v.theta)}
                                      for v in variants])
    res["sensitivity_no_experimental"] = res["thresholds"][res["thresholds"]["sensitivity"] == "no_experimental"]
    audit = []
    for name, tr in (("primary_truth_H", truths["struct"]), ("pass1_truth_H", truths["pass1"])):
        for (fold, tech), g in tr[tr["truth"].notna()].groupby(["fold", "technology"]):
            audit.append({"truth": name, "fold": int(fold), "technology": tech, "n_targets": len(g),
                          "n_pos": int((g["truth"] == 1).sum()), "n_neg": int((g["truth"] == 0).sum()),
                          "n_blocks": g["block_id"].nunique(),
                          "n_open_dop": int(g["open_dop"].astype(bool).sum()) if "open_dop" in g else np.nan})
    fa = pd.DataFrame(audit)
    fa["split_content_sha256"] = _content_sha(splits[["queue_id", "block_id", "fold"]].sort_values("queue_id"))
    fa["quantity_type"] = "observed (label counts)"
    res["fold_audit"] = fa
    n_post = int((lab["B"]["label_pass_used"] == "post_dop").sum())
    timing["total"] = time.perf_counter() - t0
    cost = [{"item": "wall-clock seconds, development", "track_a": round(timing.get("develop_trackA", 0), 1),
             "track_b": round(timing.get("develop_trackB", 0), 1)},
            {"item": "wall-clock seconds, sensitivity development",
             "track_a": round(timing.get("develop_sensitivities_trackA", 0), 1),
             "track_b": round(timing.get("develop_sensitivities_trackB", 0), 1)},
            {"item": "wall-clock seconds, timeline tuning", "track_a": round(timing.get("timeline_trackA", 0), 1),
             "track_b": round(timing.get("timeline_trackB", 0), 1)},
            {"item": "wall-clock seconds, fold 0", "track_a": round(timing.get("fold0_trackA", 0), 1),
             "track_b": round(timing.get("fold0_trackB", 0), 1)},
            {"item": "DOP flights used (classifier inputs)", "track_a": 0, "track_b": len(inputs.dop_images)}]
    if inputs.quota is not None:
        for _, q in inputs.quota.iterrows():
            cost.append({"item": f"imagery quota: {q['platform']} {q['unit']}", "track_a": q["value"],
                         "track_b": q["value"] if q.get("shared", True) else 0})
    res["runtime_quota"] = pd.DataFrame(cost).assign(quantity_type="observed (this run and the quota log)")
    res["fp_per_1000km2"] = fp_per_area(res["hard_negatives"]) if len(res["hard_negatives"]) else pd.DataFrame()
    res["decision_table"] = decision_table(res["metrics_strata"], res["precision_floor"],
                                           res["paired_track_difference"], res["timeline_paired"],
                                           res["recall_curve_summary"], res["runtime_quota"], noise)
    # every table that names an evaluation set says whose labels its truth is (Section 13, 2026-11-20)
    for name, df in res.items():
        if isinstance(df, pd.DataFrame) and "set" in df.columns and len(df):
            fold0_src = label_sources.TRUTH_SOURCE_DEV + " (rehearsal stand-in)" if inputs.rehearsal \
                else label_sources.TRUTH_SOURCE_FOLD0
            df["truth_source"] = np.where(df["set"].astype(str).str.startswith("fold0"), fold0_src,
                                          label_sources.TRUTH_SOURCE_DEV)
    res["trackb_label_pass"] = trackb_fallback(lab["B"], unusable, inputs.labels_dir, splits_all)
    if model_agreement is not None:
        res["label_agreement_model_author"] = model_agreement.assign(
            quantity_type="observed (model and author labels, fold 0)")
    meta = {"n_labelled_items": n_labels, "author_labeller": author,
            "model_labeller": label_sources.MODEL_LABELLER,
            "label_sources": {t: lab[t]["label_source"].value_counts().to_dict() for t in TRACKS},
            "n_track_b_items_with_pass2": n_post,
            "n_track_b_items_pass1_fallback": int((lab["B"]["label_pass_used"] == "pre_dop").sum()),
            "n_dop_chips_unusable": len(unusable),
            **PRIMARY_MAPPING, "train_pass": TRACK_LABEL_PASS,
            "eval_truth_pass": design.EVAL_TRUTH_PASS, "precision_floor": design.PRECISION_FLOOR,
            "min_detections_for_floor": design.MIN_DETECTIONS_FOR_FLOOR, "seed": paths.SEED,
            "h1_cell_level": design.bonferroni_level(design.H1_PRIMARY_CELLS), "h1_primary_sets":
                design.H1_PRIMARY_SET, "n_boot": s.n_boot, "freeze_file": str(fpath.name),
            "synthetic": inputs.synthetic, "real_run": real, "sensitivities": sens,
            "label_noise": noise.set_index("technology")["label_noise"].to_dict()}

    # --- plan 3.5 stop rule (every fold-0 set, track and method)
    stop = stop_rule(res["timeline_errors_summary"], res["metrics_strata"])
    meta["stop_rule"] = stop
    meta["stop_rule_small_n"] = stop_rule_small_n(res["timeline_errors_summary"], res["metrics_strata"])
    target = quarantine_dir(out_dir) if stop else out_dir
    target.mkdir(parents=True, exist_ok=True)
    for name, df in res.items():
        df.to_csv(target / f"{OUT_PREFIX}{name}.csv", index=False)
    (target / f"{OUT_PREFIX}meta.json").write_text(json.dumps(meta, indent=2, default=str))
    if stop:
        raise LeakageAuditStop(f"plan 3.5 stop rule: {stop}; outputs quarantined in {target}")
    return res


def _input_cols(cfg: DetectorConfig) -> list[str]:
    from .assemble import input_columns

    return input_columns(cfg.features, cfg.windows, cfg.window_stats)


# ---------------------------------------------------------------------------------------------------- real inputs


def quota_summary() -> pd.DataFrame:
    p = paths.RESULTS / "imagery" / "quota_log.csv"
    if not p.exists():
        return pd.DataFrame(columns=["platform", "unit", "value", "shared"])
    q = pd.read_csv(p)
    rows = []
    for plat, g in q.groupby("platform"):
        for col, unit in (("sentinel_hub_pu", "PU"), ("eecu_seconds", "EECU-s"), ("net_bytes_gdal", "bytes")):
            if col in g and pd.to_numeric(g[col], errors="coerce").fillna(0).sum() > 0:
                rows.append({"platform": plat, "unit": unit,
                             "value": float(pd.to_numeric(g[col], errors="coerce").fillna(0).sum()), "shared": True})
    return pd.DataFrame(rows)


def load_real_inputs() -> Phase4Inputs:
    from .assemble import load_features
    from .splits import load_splits
    from .trackb import open_dop_flags

    queue = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1.parquet")
    strata = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1_strata.parquet")
    splits = load_splits().merge(open_dop_flags(queue), on="queue_id", how="left")
    meta = queue[["queue_id", "bundesland", "osm_category"]].merge(strata[["queue_id", "stratum"]], on="queue_id")
    meta = meta.rename(columns={"queue_id": "site_id"})
    reg = pd.read_parquet(paths.PROCESSED / "registry" / "registry_sites.parquet",
                          columns=["site_id", "gross_kw", "net_kw", "usable_kwh"])  # capacity only, no date
    sz = strata[["queue_id", "site_id", "technology"]].dropna(subset=["site_id"]).merge(reg, on="site_id")
    sz["technology"] = sz["technology"].map({"battery": "battery", "ground_pv": "pv"})
    sz["mw"] = np.where(sz["technology"] == "battery", sz["gross_kw"], sz["net_kw"]) / 1000.0
    sz["mwh"] = np.where(sz["technology"] == "battery", sz["usable_kwh"] / 1000.0, np.nan)
    sizes = sz[["queue_id", "technology", "mw", "mwh"]].rename(columns={"queue_id": "site_id"})
    img = dopclf.load_image_table() if dopclf.DOP_IMAGE_TABLE.exists() else dopclf.build_image_table()
    from bo.labelling.chipview import dop_usable

    return Phase4Inputs(features=load_features("ee_r1"), splits=splits, meta=meta, sizes=sizes, dop_images=img,
                        labels_dir=paths.LABELS, quota=quota_summary(), dop_usable=dop_usable)


def main(argv: list[str] | None = None) -> int:
    """``make phase4``: the single run. ``--rehearse``: the whole path on the real labels without fold 0 (outputs
    under data/processed/models/rehearsal/). ``--recover --reason TEXT``: logged recovery after a failed attempt."""
    import argparse

    ap = argparse.ArgumentParser(description="Phase 4 single fold-0 run")
    ap.add_argument("--rehearse", action="store_true")
    ap.add_argument("--recover", action="store_true")
    ap.add_argument("--reason", default="")
    ap.add_argument("--unterminated", action="store_true", help="recover after a hard kill (no terminal event)")
    a = ap.parse_args(argv)
    if a.recover:
        print(f"freeze moved to {recover_freeze(a.reason, unterminated=a.unterminated)} (logged in the run log)")
        return 0
    if a.rehearse:
        out = rehearsal_dir() / f"run_{pd.Timestamp.now('UTC'):%Y%m%dT%H%M%S}"
        agr = label_quality.agreement_path()
        run(rehearsal_inputs(load_real_inputs()), out,
            replace(Phase4Settings(), freeze_path=out / "model_freeze.json",
                    relabel_agreement_path=agr if agr.exists() else None))
        print(f"rehearsal written to {out}")
        return 0
    def refuse(msg: str) -> int:
        RunLog(run_log_path("real", paths.RESULTS), "real", label_quality.pass1_store_sha256(paths.LABELS)).event(
            "refused", detail=f"main: {msg[:300]}")  # review r3 n14
        print(f"phase4 refused: {msg}")
        return 2

    if freeze.FREEZE_PATH.exists():
        return refuse(f"{freeze.FREEZE_PATH.name} exists (see the run log; --recover after a failed attempt)")
    try:
        from .splits import SplitsMissingError, load_splits

        try:
            sp = load_splits()
        except SplitsMissingError as e:
            raise InsufficientLabelsError(str(e)) from e
        from bo.labelling.chipview import dop_usable

        g = check_label_gate(paths.LABELS, sp, {q for q in sp["queue_id"].astype(str) if dop_usable(q)})
        label_quality.load_agreement(label_quality.agreement_path(), paths.LABELS)
        label_quality.load_model_agreement(label_quality.model_agreement_path(), paths.LABELS)
        sensitivities.check_ready()
    except (InsufficientLabelsError, label_quality.RelabelAgreementError,
            sensitivities.SensitivityNotReadyError) as e:
        return refuse(str(e))
    print(f"{g['n_fold0']} fold-0 items author-labelled, {g['n_dev']} development items model-labelled; running")
    try:
        run(load_real_inputs(), paths.RESULTS / "models")
    except LeakageAuditStop as e:
        print(f"phase4 stopped: {e}")
        return 3
    print(json.dumps(sorted(p.name for p in (paths.RESULTS / "models").glob(f"{OUT_PREFIX}*"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
