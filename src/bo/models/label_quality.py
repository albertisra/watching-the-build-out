"""Phase 4 prerequisite on label quality (plan 5; KICKOFF Section 7, Phase 3 acceptance).

The real Phase 4 run refuses to start unless the blind-relabel agreement has been computed on the current label
store and written to `results/labels/relabel_agreement.csv`. This module defines the minimum contract of that file
and reads the plan 5 noise floor from it. The agreement itself is computed by the labelling code (owner of
`bo.labelling.agreement`); nothing here computes or changes a label.

Contract of `relabel_agreement.csv` (one row per technology, event and metric; extra columns are allowed):

* ``labels_sha256``: `pass1_store_sha256` of the label store the agreement was computed on. A pass-1 label or a
  blind relabel added later changes the hash, so the agreement must be recomputed before Phase 4.
* ``technology`` (``battery``, ``pv`` or ``all``), ``event`` (``start_label`` is required; plan terms as mapped in
  plan Section 13, entry of 2026-11-19), ``metric`` (``share_within_1_month`` is required for ``start_label``),
  ``estimate``, ``n_pairs``, ``n_blind_pairs`` (blind relabel pairs behind the table) and ``min_pairs`` (the
  minimum it was built with).
* Minimums (plan Section 13, row of 2026-11-20 "Model-assisted labels ...", part (d); supersedes the 30-pair
  self-relabel minimum of the earlier 2026-11-20 row): the author's self-relabel table (`agreement_path`) must exist
  on the current store, with no minimum (its n is reported). The model-versus-author table on fold 0
  (`model_agreement_path`, same columns) needs at least `bo.labelling.relabel_agreement.MIN_BLIND_PAIRS` (30)
  pairs on its pooled ``all`` rows (``n_blind_pairs``). That constant is the only source of the value.

Noise floor (plan 5): if the share within 1 month on ``start_label`` is below
``design.NOISE_FLOOR_START_WITHIN_1`` (0.7), H2 decisions of that technology are marked "limited by label noise".
The technology's own row is used if present, else the ``all`` row. Quantity type: observed (author labels).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

from bo import paths
from bo.labelling.labels import read_all_rows
from bo.labelling.relabel_agreement import MIN_BLIND_PAIRS

from . import design

AGREEMENT_COLUMNS = ("labels_sha256", "technology", "event", "metric", "estimate", "n_pairs", "n_blind_pairs")
START_EVENT = "start_label"
START_METRIC = "share_within_1_month"


class RelabelAgreementError(RuntimeError):
    """The blind-relabel agreement is missing, malformed or computed on another label store."""


def agreement_path() -> Path:
    return paths.RESULTS.joinpath(*design.RELABEL_AGREEMENT_FILE)


def model_agreement_path() -> Path:
    return paths.RESULTS.joinpath(*design.MODEL_AGREEMENT_FILE)


def pass1_store_sha256(labels_dir: Path | None = None) -> str:
    """SHA-256 of the sorted label ids of every pass-1 row (first labels and blind relabels) of the store."""
    rows = read_all_rows(labels_dir)
    ids = sorted(rows.loc[rows["record_type"] == "label", "label_id"].astype(str)) if len(rows) else []
    return hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()


def load_agreement(path: Path, labels_dir: Path | None = None, min_pairs: int = 1) -> pd.DataFrame:
    """Read and check an agreement table against the label store in `labels_dir`. `min_pairs`: minimum
    ``n_blind_pairs`` on the pooled rows (1 for the author's self-relabel table, `MIN_BLIND_PAIRS` for the
    model-versus-author table)."""
    p = Path(path)
    if not p.is_file():
        raise RelabelAgreementError(
            f"{p.name} not found: compute the blind-relabel agreement (plan 5) before Phase 4")
    df = pd.read_csv(p)
    missing = [c for c in AGREEMENT_COLUMNS if c not in df.columns]
    if missing:
        raise RelabelAgreementError(f"{p.name} lacks columns {missing}")
    want = pass1_store_sha256(labels_dir)
    if set(df["labels_sha256"].astype(str)) != {want}:
        raise RelabelAgreementError(f"{p.name} was computed on another label store (hash mismatch); recompute it")
    start = df[(df["event"] == START_EVENT) & (df["metric"] == START_METRIC)]
    if start.empty or not (pd.to_numeric(start["n_pairs"], errors="coerce") > 0).any():
        raise RelabelAgreementError(f"{p.name} has no {START_EVENT} {START_METRIC} row with relabel pairs")
    pooled = df[df["technology"] == "all"]
    if "pair_set" in pooled:
        pooled = pooled[pooled["pair_set"].fillna("all") == "all"]
    n_blind = pd.to_numeric(pooled["n_blind_pairs"], errors="coerce")
    if pooled.empty or not (n_blind >= min_pairs).all():
        raise RelabelAgreementError(
            f"{p.name} rests on fewer than {min_pairs} pairs (plan Section 13, 2026-11-20, part (d)); label more "
            "items and recompute it")
    return df


def load_model_agreement(path: Path | None = None, labels_dir: Path | None = None) -> pd.DataFrame:
    """The model-versus-author agreement on fold 0, at least `MIN_BLIND_PAIRS` pairs, on the current store."""
    return load_agreement(path or model_agreement_path(), labels_dir, min_pairs=MIN_BLIND_PAIRS)


def noise_floor(agreement: pd.DataFrame | None) -> pd.DataFrame:
    """Per technology: start_label share within 1 month and the plan 5 flag. ``agreement`` None (dry run without an
    agreement table) gives NaN shares and the flag value "not computed"."""
    rows = []
    for tech in design.TECHNOLOGIES:
        v = float("nan")
        if agreement is not None:
            a = agreement[(agreement["event"] == START_EVENT) & (agreement["metric"] == START_METRIC)]
            own = a[a["technology"] == tech]
            use = own if len(own) else a[a["technology"] == "all"]
            if len(use):
                v = float(pd.to_numeric(use["estimate"], errors="coerce").iloc[0])
        if agreement is None or not np.isfinite(v):
            flag = "not computed"
        else:
            flag = "limited by label noise" if v < design.NOISE_FLOOR_START_WITHIN_1 else "above noise floor"
        rows.append({"technology": tech, "relabel_start_within_1": v,
                     "noise_floor": design.NOISE_FLOOR_START_WITHIN_1, "label_noise": flag})
    return pd.DataFrame(rows)
