"""D9: monthly construction-state head, targets, decoding and the feasibility gate (docs/dl_plan.md).

Pre-registered in `docs/analysis_plan.md` Section 15 before any D9 model existed. Exploratory development evidence
on folds 1 to 4; fold 0 is never used: its label rows are dropped right after the label store is read
(`dev_labels`) and every frame is checked (`assert_dev_only`).

Targets (imagery labels only, never registry dates)
---------------------------------------------------
Per technology, the four states U, Cl, UC, Co (plan 2.3) come from the registered development labeller
(`bo.models.label_sources.MODEL_LABELLER`, ai_v3), pass 1 (Sentinel only, like the inputs), through the schema v3
mapping of plan Section 13 (`bo.models.targets.level_onsets`, brackets ``"unknown"``). `state_bounds` turns the three
level onsets into an admissible state interval [lo, hi] per month: lo = hi where the label fixes the state, lo < hi
inside an event's [earliest, latest] bracket (interval-censored). `censored_nll` is the matching loss: minus the log of
the summed probability of the admissible states; months with no valid pixel or no constraint give no loss. Items
flagged ``registry_date_exposed`` (row flag or the exposure list) or ``coord_coarse`` are excluded from every target.
`TARGET_FRAME_COLUMNS` is the allow-list of the target frame and `assert_target_columns` also applies the deny-list
part of the timeline guard (`bo.timeline.guard.forbidden_columns`). Model inputs are the D4 imagery arrays only.

Decoding
--------
`monotone_decode` finds the most probable non-decreasing state path over the valid months only (dynamic
programming); missing months stay -1 and are never filled. `events_from_path` gives S (first valid month with state
>= 1) and E (first valid month with state 3), with ``before_series`` and ``not_detected`` as in plan 2.3.

Feasibility gate
----------------
Protocol 3.6 / assumption DLA11: at least `MIN_STARTS` dated starts and `MIN_COMPLETIONS` dated completions pooled
over technologies on the development targets. `feasibility` counts them by code and writes
results/dl/d9_feasibility.csv, d9_feasibility_by_fold.csv and d9_meta.json (label counts only, no site rows).
`run` refuses to train while the gate is not met.

Model
-----
`StateSiteTransformer` is the multi-task form of the D5 SiteTransformer: the D5 modules and site-class head
unchanged, plus a per-month state head (4 states x 2 technologies) on the month tokens. It is defined and tested
but trained only if the gate is met.

CLI:
    uv run python -m bo.dl.d9 feasibility
    uv run python -m bo.dl.d9 run          # exits with code 2 while the gate is not met
"""

from __future__ import annotations

import argparse
import json
import math
import platform
import sys
from collections.abc import Iterable

import numpy as np
import pandas as pd
import torch
from torch import nn

from bo import paths
from bo.dl.data import site_table
from bo.dl.model import ModelConfig, SiteTransformer
from bo.labelling.schema import active_techs, month_index
from bo.models import label_sources
from bo.models.targets import TECH_CODE, _levels, level_onsets, primary_labels
from bo.timeline.guard import forbidden_columns

DEV_FOLDS = (1, 2, 3, 4)
OUT_DIR = paths.RESULTS / "dl"
PARTS = paths.PROCESSED / "dl" / "d9_parts"
SERIES_START, SERIES_END = "2017-01", "2026-10"  # the D4 cache window
DEV_END = "2025-10"  # bo.models.design.DEV_END, for the plan 4.3 count variant
LABELLER = label_sources.MODEL_LABELLER  # ai_v3: the registered development labeller
INFO_LABELLERS = ("ai_v2", "ai_v1")  # retired model labellers: counted for information, never used
MIN_STARTS = 40  # protocol 3.6, assumption DLA11 (pooled over technologies)
MIN_COMPLETIONS = 40
TECHNOLOGIES = ("battery", "pv")
STATES = ("U", "Cl", "UC", "Co")
N_STATES = len(STATES)
EXPOSURE_LIST = paths.RESULTS / "labels" / "registry_date_exposed_queue_ids.csv"
TARGET_FRAME_COLUMNS = ("queue_id", "fold", "technology", "month", "state_lo", "state_hi")
QT = ("detected (model-labeller reading of Sentinel panels, {lid} pass 1); development folds 1 to 4, fold 0 never "
      "used; label counts only, no D9 model output")


# ------------------------------------------------------------------------------------------------ guards


def assert_dev_only(frame: pd.DataFrame, sites: pd.DataFrame | None = None, col: str = "queue_id") -> None:
    """Raise if a frame holds a fold-0 row (by its ``fold`` column or by looking up `col` in `sites`)."""
    if "fold" in frame and (frame["fold"].astype(int) == 0).any():
        raise AssertionError("fold 0 rows reached D9")
    if "role" in frame and (frame["role"] == "test").any():
        raise AssertionError("test-role rows reached D9")
    if sites is not None and col in frame:
        f = sites.reindex(frame[col].astype(str))["fold"]
        if f.isna().any() or (f.astype(int) == 0).any():
            raise AssertionError("fold 0 (or unknown) sites reached D9")


def assert_target_columns(columns: Iterable[str]) -> None:
    """Target frames carry only the allow-listed columns and nothing that looks like a registry field."""
    cols = list(columns)
    extra = [c for c in cols if c not in TARGET_FRAME_COLUMNS]
    if extra:
        raise AssertionError(f"target frame columns not on the allow-list: {extra}")
    # the deny-list part of the timeline guard (its feature allow-list is for inputs, replaced here by ours)
    bad = {c: r for c, r in forbidden_columns(cols).items() if "feature allow-list" not in r}
    if bad:
        raise AssertionError(f"registry-like target columns: {bad}")


def dev_sites() -> pd.DataFrame:
    """Development queue sites (folds 1 to 4) with fold and block; fold 0 rows dropped here."""
    t = site_table()
    t = t[t["fold"].isin(DEV_FOLDS)][["queue_id", "fold", "block_id", "role"]].set_index("queue_id")
    assert_dev_only(t)
    return t


# ------------------------------------------------------------------------------------------------ labels


def exposed_ids() -> set[str]:
    if not EXPOSURE_LIST.exists():
        return set()
    return set(pd.read_csv(EXPOSURE_LIST, usecols=["queue_id"])["queue_id"].astype(str))


def dev_labels(labeller: str, sites: pd.DataFrame | None = None) -> pd.DataFrame:
    """Pass-1 (Sentinel-only) labels of one labeller on the development sites. Fold-0 rows are dropped right after
    the store is read, before any mapping. Adds ``excluded`` (registry_date_exposed by row flag or exposure list, or
    coord_coarse)."""
    sites = dev_sites() if sites is None else sites
    try:
        lab = primary_labels(paths.LABELS, labeller, track="A", label_pass="pre_dop")
    except ValueError as e:  # a labeller without rows
        if "empty" not in str(e) and "not unique" not in str(e):
            raise
        lab = pd.DataFrame(columns=["site_id"])
    lab = lab[lab["site_id"].astype(str).isin(sites.index)].reset_index(drop=True)
    lab = lab.rename(columns={"site_id": "queue_id"})
    lab["fold"] = sites.reindex(lab["queue_id"].astype(str))["fold"].to_numpy()
    assert_dev_only(lab, sites)
    if len(lab):
        exp = lab["registry_date_exposed"].eq(True) | lab["queue_id"].astype(str).isin(exposed_ids())
        lab["excluded"] = exp | lab["coord_coarse"].eq(True)
    else:
        lab["excluded"] = pd.Series(dtype=bool)
    return lab


# ----------------------------------------------------------------------------------------------- targets


def month_axis(start: str = SERIES_START, end: str = SERIES_END) -> np.ndarray:
    return np.arange(month_index(start), month_index(end) + 1)


def state_bounds(row: pd.Series | dict, tech: str, months: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Admissible state interval per month for one technology (``battery`` or ``pv``) from the label events.

    lo = number of levels (state >= 1, >= 2, = 3) the label fixes as reached; hi = 3 minus the number it fixes as
    not reached. lo = hi where the state is fixed; lo < hi inside an event bracket (interval-censored). An inactive
    technology is U (0) in every month. Only the event columns are read; no registry field."""
    row = pd.Series(row)
    code = TECH_CODE[tech]
    if code not in active_techs(str(row["site_class"]), str(row.get("colocated", "") or "none")):
        z = np.zeros(len(months), dtype=np.int8)
        return z, z.copy()
    lv = _levels(np.asarray(months, float), level_onsets(row, code, "unknown"))
    lo = (lv == 1).sum(axis=0).astype(np.int8)
    hi = (3 - (lv == 0).sum(axis=0)).astype(np.int8)
    if (lo > hi).any():
        raise ValueError("inconsistent label levels")
    return lo, hi


def target_frame(labels: pd.DataFrame, months: np.ndarray | None = None) -> pd.DataFrame:
    """Long frame (TARGET_FRAME_COLUMNS) of admissible state intervals for non-excluded labelled items."""
    months = month_axis() if months is None else months
    rows = []
    for _, r in labels[~labels["excluded"].astype(bool)].iterrows():
        for tech in TECHNOLOGIES:
            lo, hi = state_bounds(r, tech, months)
            rows.append(pd.DataFrame({"queue_id": r["queue_id"], "fold": int(r["fold"]), "technology": tech,
                                      "month": months, "state_lo": lo, "state_hi": hi}))
    out = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=list(TARGET_FRAME_COLUMNS))
    assert_target_columns(out.columns)
    return out


def censored_nll(logits: torch.Tensor, lo: torch.Tensor, hi: torch.Tensor, valid: torch.Tensor) -> torch.Tensor:
    """Mean over constrained valid months of -log sum_{s in [lo, hi]} p(s).

    logits (..., T, 4); lo, hi (..., T) integer state bounds; valid (..., T) bool (month has a valid pixel). Months
    with lo = 0 and hi = 3 (no constraint) or not valid give no loss."""
    s = torch.arange(N_STATES, device=logits.device)
    adm = (s >= lo.unsqueeze(-1)) & (s <= hi.unsqueeze(-1))
    logp = torch.log_softmax(logits, dim=-1)
    num = torch.logsumexp(logp.masked_fill(~adm, -torch.inf), dim=-1)
    use = valid.bool() & ~((lo == 0) & (hi == N_STATES - 1))
    if not use.any():
        return logits.sum() * 0.0
    return -(num[use]).mean()


# ---------------------------------------------------------------------------------------------- decoding


def monotone_decode(logp: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Most probable non-decreasing state path over the valid months (dynamic programming over log probabilities
    (T, K)). Invalid months contribute nothing and get -1 in the output: they are never filled."""
    logp = np.asarray(logp, float)
    valid = np.asarray(valid, bool)
    out = np.full(len(valid), -1, dtype=int)
    idx = np.flatnonzero(valid)
    if idx.size == 0:
        return out
    k = logp.shape[1]
    score = logp[idx[0]].copy()
    back = np.zeros((idx.size, k), dtype=int)
    for j, t in enumerate(idx[1:], start=1):
        best_prev = np.maximum.accumulate(score)  # best score over states <= s
        arg_prev = np.array([int(np.argmax(score[: s + 1])) for s in range(k)])
        score = best_prev + logp[t]
        back[j] = arg_prev
    path = np.empty(idx.size, dtype=int)
    path[-1] = int(np.argmax(score))
    for j in range(idx.size - 1, 0, -1):
        path[j - 1] = back[j, path[j]]
    out[idx] = path
    return out


def events_from_path(path: np.ndarray, months: np.ndarray) -> dict[str, tuple[str, float]]:
    """S (state >= 1) and E (state 3) from a decoded path (-1 = missing month): (status, month index or NaN)."""
    path = np.asarray(path)
    valid = np.flatnonzero(path >= 0)
    out = {}
    for name, k in (("S", 1), ("E", 3)):
        hit = valid[path[valid] >= k]
        if valid.size == 0 or hit.size == 0:
            out[name] = ("not_detected", math.nan)
        elif hit[0] == valid[0]:
            out[name] = ("before_series", math.nan)
        else:
            out[name] = ("detected", float(months[hit[0]]))
    return out


# ------------------------------------------------------------------------------------------------- model


class StateSiteTransformer(SiteTransformer):
    """D5 SiteTransformer plus a per-month state head (multi-task). forward returns (class logits (B, n_classes),
    state logits (B, T, 2, 4)); the state head reads each month token (missing months are padding and their state
    logits are never used in the loss or the decoding)."""

    def __init__(self, cfg: ModelConfig | None = None):
        cfg = cfg or ModelConfig()
        super().__init__(cfg)
        self.state_head = nn.Sequential(nn.Dropout(cfg.dropout), nn.Linear(cfg.d_model, len(TECHNOLOGIES) * N_STATES))

    def forward(self, x: torch.Tensor, valid: torch.Tensor):  # type: ignore[override]
        b, t = x.shape[:2]
        d = self.cfg.d_model
        valid = valid.bool()
        tokens = x.new_zeros(b, t, d)
        if valid.any():
            tokens[valid] = self.month_encoder(x[valid])
        tokens = tokens + self.pos[:, :t] + self.moy(self.month_of_year[:t])[None]
        seq = torch.cat([self.cls.expand(b, -1, -1), tokens], dim=1)
        pad = torch.cat([valid.new_zeros(b, 1), ~valid], dim=1)
        h = self.norm(self.encoder(seq, src_key_padding_mask=pad))
        w = valid.unsqueeze(-1).to(h.dtype)
        mean = (h[:, 1:] * w).sum(1) / w.sum(1).clamp(min=1.0)
        cls_logits = self.head(torch.cat([h[:, 0], mean], dim=-1))
        state_logits = self.state_head(h[:, 1:]).view(b, t, len(TECHNOLOGIES), N_STATES)
        return cls_logits, state_logits


# ------------------------------------------------------------------------------------------- feasibility


def count_events(labels: pd.DataFrame, months: np.ndarray | None = None) -> pd.DataFrame:
    """Per technology and population: targets and dated events (bracket inside the series; and up to DEV_END).

    Populations: ``all_present`` (present targets, exclusions applied, co-located included; the gate population) and
    ``not_colocated`` (the evaluation population of plan 7.2). Counts only."""
    months = month_axis() if months is None else months
    first, last, dev_end = float(months[0]), float(months[-1]), float(month_index(DEV_END))
    rows = []
    for tech in TECHNOLOGIES:
        code = TECH_CODE[tech]
        recs = []
        for _, r in labels.iterrows():
            act = active_techs(str(r["site_class"]), str(r.get("colocated", "") or "none"))
            if code not in act:
                continue
            on = level_onsets(r, code, "unknown")
            recs.append({"excluded": bool(r["excluded"]), "colocated": len(act) > 1,
                         "s_lo": on[0][0], "s_hi": on[0][1], "e_lo": on[2][0], "e_hi": on[2][1]})
        df = pd.DataFrame(recs, columns=["excluded", "colocated", "s_lo", "s_hi", "e_lo", "e_hi"])
        for pop in ("all_present", "not_colocated"):
            d = df[~df["excluded"].astype(bool)]
            if pop == "not_colocated":
                d = d[~d["colocated"].astype(bool)]

            def inside(lo, hi, end, d=d):
                lo, hi = d[lo].astype(float), d[hi].astype(float)
                return int((np.isfinite(lo) & np.isfinite(hi) & (lo >= first) & (hi <= end)).sum())

            rows.append({"technology": tech, "population": pop, "n_present_targets": len(df),
                         "n_excluded": int(df["excluded"].astype(bool).sum()), "n_targets": len(d),
                         "n_starts_in_series": inside("s_lo", "s_hi", last),
                         "n_completions_in_series": inside("e_lo", "e_hi", last),
                         "n_starts_to_dev_end": inside("s_lo", "s_hi", dev_end),
                         "n_completions_to_dev_end": inside("e_lo", "e_hi", dev_end)})
    return pd.DataFrame(rows)


def gate(counts: pd.DataFrame) -> dict:
    """Protocol 3.6 gate on the pooled ``all_present`` counts with the event inside the series (the most permissive
    reading; the plan 4.3 count up to DEV_END is lower)."""
    c = counts[counts["population"] == "all_present"]
    n_s, n_e = int(c["n_starts_in_series"].sum()), int(c["n_completions_in_series"].sum())
    return {"n_starts_pooled": n_s, "n_completions_pooled": n_e, "min_starts": MIN_STARTS,
            "min_completions": MIN_COMPLETIONS, "met": n_s >= MIN_STARTS and n_e >= MIN_COMPLETIONS,
            "shortfall_starts": max(0, MIN_STARTS - n_s), "shortfall_completions": max(0, MIN_COMPLETIONS - n_e)}


def feasibility(write: bool = True) -> dict:
    sites = dev_sites()
    tables, by_fold = [], []
    for lid, role in ((LABELLER, "registered development labeller (used)"),
                      *((x, "retired model labeller (counted only, never used)") for x in INFO_LABELLERS)):
        lab = dev_labels(lid, sites)
        if lab.empty:
            continue
        t = count_events(lab)
        t.insert(0, "labeller_role", role)
        t.insert(0, "labeller_id", lid)
        t.insert(2, "n_dev_items_labelled", len(lab))
        tables.append(t)
        if lid == LABELLER:
            for k, g in lab.groupby("fold"):
                f = count_events(g)
                f.insert(0, "fold", int(k))
                by_fold.append(f)
    feas = pd.concat(tables, ignore_index=True)
    feas["quantity_type"] = [QT.format(lid=x) for x in feas["labeller_id"]]
    fold_t = pd.concat(by_fold, ignore_index=True)
    fold_t["quantity_type"] = QT.format(lid=LABELLER)
    g = gate(feas[feas["labeller_id"] == LABELLER])
    human = _human_dev_items(sites)
    meta = {
        "task": "D9 monthly construction-state head: feasibility gate (docs/analysis_plan.md Section 15)",
        "quantity_type": QT.format(lid=LABELLER), "labeller_used": LABELLER, "label_pass": "pre_dop (pass 1, Sentinel only)",
        "labellers_counted_not_used": list(INFO_LABELLERS), "human_labelled_dev_items": human,
        "disagreements": "one labeller per target, none to resolve; labellers are never merged",
        "exclusions": "registry_date_exposed (row flag or results/labels/registry_date_exposed_queue_ids.csv), "
                      "coord_coarse; voided rows never enter (pass 1 cannot be voided, pass 2 unused)",
        "series": [SERIES_START, SERIES_END], "gate": g,
        "decision": ("gate met: training may start" if g["met"] else
                     "not estimable: below the protocol 3.6 minimum (DLA11); no D9 model trained, nothing filled in"),
        "hmm_comparator": ("reproducible out of fold on folds 1 to 4 from data/processed/features/features_ee_r1"
                           ".parquet through the bo.models.devsens.timeline_arm path, without new imagery and "
                           "without fold 0; not run because the gate is not met"),
        "seed": paths.SEED, "torch": torch.__version__, "platform": platform.platform(),
    }
    if write:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        feas.to_csv(OUT_DIR / "d9_feasibility.csv", index=False)
        fold_t.to_csv(OUT_DIR / "d9_feasibility_by_fold.csv", index=False)
        (OUT_DIR / "d9_meta.json").write_text(json.dumps(meta, indent=1, default=str))
    return meta


def _human_dev_items(sites: pd.DataFrame) -> int:
    """Development items with a pass-1 label of source author (human); counted, never used without a plan entry."""
    from bo.labelling.labels import effective_rows, read_all_rows

    rows = effective_rows(read_all_rows(paths.LABELS))
    rows = rows[rows["queue_id"].astype(str).isin(sites.index)]  # fold-0 rows dropped before anything else
    src = label_sources.source_of(rows)
    return int(rows.loc[src == "author", "queue_id"].nunique())


def run() -> int:
    """Train the state head only if the gate is met. Returns 2 (not estimable) otherwise."""
    meta = feasibility(write=True)
    if not meta["gate"]["met"]:
        print("D9 not estimable: " + json.dumps(meta["gate"]), flush=True)
        return 2
    raise NotImplementedError("gate met: the training loop is to be written under Section 15 before any fit")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["feasibility", "run"])
    ap.add_argument("--folds", type=int, nargs="+", default=list(DEV_FOLDS))
    a = ap.parse_args(argv)
    if any(k not in DEV_FOLDS for k in a.folds):
        raise ValueError("fold 0 is held out; D9 uses folds 1 to 4 only")
    if a.cmd == "feasibility":
        print(json.dumps(feasibility()["gate"]))
        return 0
    return run()


if __name__ == "__main__":
    sys.exit(main())
