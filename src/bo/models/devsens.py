"""Development-only sensitivities of the register (`bo.models.sensitivities`, handling ``development_only``).

Section 13 entry "Fold-0 sensitivity scope": S1, S2 with M3, S6, S7, S8, S18, F1/F2/F4 and S9/S10 need another fold
file, feature table or site table. They run on the development folds, out of fold, and never touch fold 0:

* `dev_only` drops every site of the locked test fold of the primary fold file (blocks_v1) from every input table
  (features, splits, meta, sizes, DOP images, coordinates, every alternative table) before anything else. Labels of
  fold-0 items are read from the same store but dropped before any target is built. Every fitted row, site table
  and timeline population is checked again (`assert_no_fold0`), and the alternative fold files are built from the
  development sites only, into folds 1 to 4.
* Protocol (assumption M23): the reference configuration per track and technology is the development choice of
  `phase4.develop_track` on the same development rows (the code path the single fold-0 run freezes). Each variant
  changes one factor and keeps those hyperparameters, window variant and timeline configuration (as M18). Every
  development fold is predicted by a model fitted on the other development folds; theta of fold k is selected under
  the precision floor on the out-of-fold scores of the other folds (cross-selected, so no fold is scored at a theta
  chosen on itself). Intervals: block bootstrap over the primary 50 km blocks for every variant, so that S1 changes
  the folds but not the resampling unit; deltas are paired on common targets.
* S2 with M3 (assumption M26): fit on months up to DEV_END minus h, score the h months ending DEV_END (theta on the
  same window), h in {6, 24}, against the same protocol at h = 12.
* Feature variants are feature tables in the allow-list schema, `features_<base>__<variant>.parquet`. S7, F1, F2
  and F4 are built here from the cached chip stores (`build_feature_variant`). S6, S8 and S18 need new composites or
  a second Sentinel-1 orbit in the chip store (producer: imagery engineer); until the file exists their status is
  ``input_missing`` and nothing is computed or invented.
* S9 and S10 rebuild the registry sites at 100 m and 1,000 m (`alt_registry_tables`). They change evaluation strata
  only (size class; registry co-location), so the reference models are re-scored, not refit. Registry capacity
  stays an evaluation stratum; no registry field becomes a model input (`guards.assert_model_inputs` on every fit).

Outputs: a run on the real label store writes `results/models/devsens_*.csv` and the S1 fold files to
`data/processed/splits/devsens_<scheme>.parquet`; a dry run may not write under results/ or figures/.
Run: ``uv run python -m bo.models.devsens [build-features]`` (``make dev-features``, ``make dev-sensitivities``).
"""

from __future__ import annotations

import dataclasses
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from bo import paths
from bo.features.allowlist import FEATURE_COLUMNS, ID_COLUMNS
from bo.features.site import FeatureConfig
from bo.timeline.guard import assert_no_registry_inputs

from . import design, dopclf, label_sources, phase4, sensitivities
from . import timeline_hook as th
from .bootstrap import block_indices, replicate_draws
from .detector import Detector, DetectorConfig, one_class_condition
from .floor import floor_check
from .guards import LeakageError, assert_model_inputs, assert_no_test_fold
from .metrics import _count_metric, _counts, prf_table
from .splits import validate_splits
from .targets import PRIMARY_MAPPING, TRACK_LABEL_PASS, monthly_targets, primary_labels
from .threshold import select_threshold, site_scores

OUT_PREFIX = "devsens_"
TRACKS = phase4.TRACKS
FEATURE_BASE = "ee_r1"
REF_SPATIAL, REF_HOLDOUT = "reference_spatial", "reference_holdout_12"

# Plan S1 / A9, A71; S2 / A10, M3; F1, F2, F4 (docs/assumptions.md); S9 / A3a, S10 / A3c.
BLOCK_SCHEMES: dict[str, float | str] = {"blocks_25km": 25_000.0, "blocks_100km": 100_000.0, "blocks_state": "state"}
HOLDOUT_MONTHS: tuple[int, ...] = (6, 24)
REGISTRY_DISTANCES_M: tuple[float, ...] = (100.0, 1000.0)
REGISTRY_REFERENCE_M = 300.0


def trail_min_valid(window: int) -> int:
    """F4 (assumption M24): minimum valid months scale with the window (6 of 12), clamped to the F4 range 4 to 9."""
    return int(min(9, max(4, window // 2)))


FEATURE_VARIANTS: dict[str, FeatureConfig] = {
    "keep_bright": FeatureConfig(keep_bright=True),  # S7
    "centre_20m": FeatureConfig(r_centre=20.0), "centre_80m": FeatureConfig(r_centre=80.0),  # F1
    "valid_0.3": FeatureConfig(min_valid_frac=0.3), "valid_0.8": FeatureConfig(min_valid_frac=0.8),  # F2
    "trail_6": FeatureConfig(trail_window=6, trail_min_valid=trail_min_valid(6)),  # F4
    "trail_24": FeatureConfig(trail_window=24, trail_min_valid=trail_min_valid(24)),
}
IMAGERY_PRODUCER = "imagery-engineer: alternative composites or second orbit in the chip store (not cached)"


@dataclass(frozen=True)
class DevSpec:
    register_id: str  # id in sensitivities.REGISTER
    name: str
    kind: str  # folds | holdout | features | sizes | colocation
    value: object
    affects: tuple[str, ...]
    producer: str = "bo.models.devsens"


SPECS: tuple[DevSpec, ...] = (
    *[DevSpec("S1", k, "folds", v, ("H1", "H2")) for k, v in BLOCK_SCHEMES.items()],
    *[DevSpec("S2, M3", f"holdout_{h}", "holdout", h, ("H1", "H2")) for h in HOLDOUT_MONTHS],
    *[DevSpec("S6", n, "features", n, ("H1", "H2"), IMAGERY_PRODUCER)
      for n in ("scl_blacklist", "cld_10", "cld_30", "cld_50")],
    DevSpec("S7", "keep_bright", "features", "keep_bright", ("H1", "H2")),
    DevSpec("S8", "two_month", "features", "two_month", ("H1", "H2"), IMAGERY_PRODUCER),
    DevSpec("S18", "orbit_second", "features", "orbit_second", ("H1", "H2"), IMAGERY_PRODUCER),
    *[DevSpec("F1, F2, F4", n, "features", n, ("H1", "H2"))
      for n in ("centre_20m", "centre_80m", "valid_0.3", "valid_0.8", "trail_6", "trail_24")],
    *[DevSpec("S9, S10", f"grouping_{d:g}m", "sizes", d, ("H1",)) for d in REGISTRY_DISTANCES_M],
    *[DevSpec("S9, S10", f"coloc_{d:g}m", "colocation", d, ("H1", "H2")) for d in REGISTRY_DISTANCES_M],
)


def spec_register_ids() -> set[str]:
    return {s.register_id for s in SPECS}


def feature_table_path(variant: str, base: str = FEATURE_BASE) -> Path:
    return paths.PROCESSED / "features" / f"features_{base}__{variant}.parquet"


# ---------------------------------------------------------------------------------------------------- fold-0 guard


def fold0_ids(splits: pd.DataFrame) -> set[str]:
    s = splits[splits["fold"].astype(int) == design.TEST_FOLD]
    ids = set(s["queue_id"].astype(str))
    if "site_id" in s:
        ids |= set(s["site_id"].dropna().astype(str))
    return ids


def assert_no_fold0(df: pd.DataFrame | Sequence[str], fold0: set[str], what: str, col: str = "site_id") -> None:
    ids = df[col] if isinstance(df, pd.DataFrame) else pd.Series(list(df), dtype=object)
    hit = sorted(set(ids.astype(str)) & fold0)
    if hit:
        raise LeakageError(f"{what}: {len(hit)} sites of the locked test fold (first: {hit[:3]})")


def _drop(df: pd.DataFrame | None, fold0: set[str], col: str = "site_id") -> pd.DataFrame | None:
    if df is None:
        return None
    return df[~df[col].astype(str).isin(fold0)].reset_index(drop=True)


@dataclass
class DevInputs:
    base: phase4.Phase4Inputs
    coords: pd.DataFrame | None = None  # queue_id, lat, lon, bundesland (S1 blocks only)
    alt_features: dict[str, pd.DataFrame] = field(default_factory=dict)  # variant -> allow-list feature table
    alt_sizes: dict[str, pd.DataFrame] = field(default_factory=dict)  # grouping_<d>m -> site_id, technology, mw, mwh
    alt_coloc: dict[str, pd.DataFrame] = field(default_factory=dict)  # coloc_<d>m (and the 300 m reference)


def dev_only(di: DevInputs) -> tuple[DevInputs, dict]:
    """Every table without the sites of the locked test fold of the primary fold file. First step of `run`."""
    sp = validate_splits(di.base.splits)
    f0 = fold0_ids(sp)
    b = di.base
    feats = _drop(b.features, f0)
    base = dataclasses.replace(
        b, features=feats, splits=sp[sp["fold"] != design.TEST_FOLD].reset_index(drop=True),
        meta=_drop(b.meta, f0), sizes=_drop(b.sizes, f0), dop_images=_drop(b.dop_images, f0))
    audit = {"n_fold0_sites_dropped": len(set(sp.loc[sp["fold"] == design.TEST_FOLD, "queue_id"])),
             "n_dev_sites": int((sp["fold"] != design.TEST_FOLD).sum()),
             "n_fold0_feature_rows_dropped": len(b.features) - len(feats)}
    alt_f = {}
    for k, v in di.alt_features.items():
        alt_f[k] = _drop(v, f0)
        audit[f"n_fold0_rows_dropped_{k}"] = len(v) - len(alt_f[k])
    out = DevInputs(base, _drop(di.coords, f0, "queue_id"), alt_f,
                    {k: _drop(v, f0) for k, v in di.alt_sizes.items()},
                    {k: _drop(v, f0) for k, v in di.alt_coloc.items()})
    for name, df in [("features", out.base.features), ("splits", out.base.splits.rename(columns={"site_id": "_r"})
                                                        .rename(columns={"queue_id": "site_id"})),
                     ("dop_images", out.base.dop_images), ("sizes", out.base.sizes), *out.alt_features.items(),
                     *out.alt_sizes.items(), *out.alt_coloc.items()]:
        assert_no_fold0(df, f0, f"dev_only {name}")
    return out, {**audit, "fold0": f0}


# ---------------------------------------------------------------------------------------------------- S1 folds


def dev_block_folds(splits: pd.DataFrame, coords: pd.DataFrame, composition: pd.Series, scheme: float | str,
                    seed: int = paths.SEED) -> pd.DataFrame:
    """S1: the development sites re-blocked (cells of `scheme` metres in EPSG:3035, or federal state) and balanced
    over folds 1 to 4 with the primary balancing rule (`bo.timeline.splits.balance_folds`, queue composition and
    open-DOP counts only; no label, date or capacity). The primary 2 km clusters stay atomic: a cluster goes to the
    block of its medoid. `composition`: queue_id -> "battery", "pv" or missing (registry technology of the queued
    site, as for the primary folds)."""
    from bo.timeline import splits as tsp

    s = splits[splits["fold"] != design.TEST_FOLD].copy()
    if (splits["fold"] == design.TEST_FOLD).any():
        raise LeakageError("dev_block_folds takes development sites only")
    c = s.merge(coords[["queue_id", "lat", "lon", "bundesland"]], on="queue_id", how="left", validate="one_to_one")
    if c[["lat", "lon"]].isna().any().any():
        raise ValueError("development sites without coordinates")
    x, y = tsp.project_3035(c["lat"], c["lon"])
    xy = np.column_stack([x, y])
    cl = c["cluster_id"] if "cluster_id" in c else c["queue_id"]
    block = np.empty(len(c), object)
    for idx in c.groupby(cl).indices.values():
        med = idx[tsp.medoid_index(xy[idx])]
        if scheme == "state":
            block[idx] = str(c["bundesland"].iloc[med])
        else:
            bx, by = tsp.block_of(xy[med, 0], xy[med, 1], float(scheme))
            block[idx] = f"E{bx}N{by}"
    tech = c["queue_id"].map(composition)
    cnt = pd.DataFrame({"block_id": block, "n_battery": (tech == "battery").astype(int),
                        "n_pv": (tech == "pv").astype(int), "n_negative": tech.isna().astype(int),
                        "n_open_dop": c["open_dop"].astype(bool).astype(int) if "open_dop" in c else 0})
    blocks = cnt.groupby("block_id")[list(tsp.COUNT_COLS)].sum().sort_index()
    fold = tsp.balance_folds(blocks, n_folds=len(design.DEV_FOLDS), seed=seed) + min(design.DEV_FOLDS)
    out = pd.DataFrame({"queue_id": c["queue_id"], "site_id": c.get("site_id", c["queue_id"]),
                        "cluster_id": cl.to_numpy(), "block_id": block, "fold": cnt["block_id"].map(fold).to_numpy(),
                        "primary_block_id": c["block_id"], "primary_fold": c["fold"]})
    for col in ("open_dop",):
        if col in c:
            out[col] = c[col].to_numpy()
    return validate_splits(out)


def fold_summary(alt: pd.DataFrame, scheme: str, composition: pd.Series) -> pd.DataFrame:
    tech = alt["queue_id"].map(composition)
    g = alt.assign(b=(tech == "battery"), p=(tech == "pv"), n=tech.isna()).groupby("fold")
    return pd.DataFrame({"scheme": scheme, "fold": g.size().index, "n_sites": g.size().to_numpy(),
                         "n_blocks": g["block_id"].nunique().to_numpy(), "n_battery": g["b"].sum().to_numpy(),
                         "n_pv": g["p"].sum().to_numpy(), "n_negative": g["n"].sum().to_numpy(),
                         "quantity_type": "observed (queue composition counts)"})


# ---------------------------------------------------------------------------------------------------- S9, S10 inputs


def alt_registry_tables(units: pd.DataFrame, strata: pd.DataFrame, distance_m: float,
                        coloc_m: float | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Sizes and registry co-location per queue item with registry sites rebuilt at `distance_m` (S9) and
    co-location at `coloc_m` (S10; default `distance_m`). The queue item takes the rebuilt site that holds the
    largest share of the power of its primary site's units (assumption M25). Only capacity columns and the
    co-location flag leave this function; observed registry quantities, evaluation strata only."""
    from bo.data import registry_sites as rsi

    u = units.rename(columns={"site_id": "primary_site_id"})
    u2, sites = rsi.build_sites(u, distance_m, coloc_m, 2000.0)
    share = u2.groupby(["primary_site_id", "site_id"])["power_kw"].sum().reset_index()
    best = share.sort_values(["primary_site_id", "power_kw", "site_id"], ascending=[True, False, True]) \
        .drop_duplicates("primary_site_id").set_index("primary_site_id")["site_id"]
    q = strata[["queue_id", "site_id", "technology"]].dropna(subset=["site_id"]).copy()
    q["alt_site"] = q["site_id"].map(best)
    s = sites.set_index("site_id")
    q = q[q["alt_site"].notna()]
    tech = q["technology"].map({"battery": "battery", "ground_pv": "pv"})
    kw = np.where(tech == "battery", q["alt_site"].map(s["gross_kw"]), q["alt_site"].map(s["net_kw"]))
    sizes = pd.DataFrame({"site_id": q["queue_id"].to_numpy(), "technology": tech.to_numpy(),
                          "mw": np.asarray(kw, float) / 1000.0,
                          "mwh": np.where(tech == "battery", q["alt_site"].map(s["usable_kwh"]) / 1000.0, np.nan)})
    flag = np.where(tech == "battery", q["alt_site"].map(s["colocated_pv"]), q["alt_site"].map(s["colocated_bess"]))
    coloc = pd.DataFrame({"site_id": q["queue_id"].to_numpy(), "technology": tech.to_numpy(),
                          "reg_colocated": pd.Series(flag).fillna(False).astype(bool).to_numpy()})
    return sizes, coloc


def registry_grouping_summary(units: pd.DataFrame, strata: pd.DataFrame, primary_sizes: pd.DataFrame,
                              distances: Sequence[float] = (*REGISTRY_DISTANCES_M, REGISTRY_REFERENCE_M)
                              ) -> pd.DataFrame:
    """S9/S10 table check (no label, no model): per grouping distance and technology the number of rebuilt registry
    sites, units per site, co-located share, and for the queue items the share whose size changed against the
    primary 300 m sizes. Aggregates only, no coordinates. Observed registry quantities."""
    from bo.data import registry_sites as rsi

    rows = []
    prim = primary_sizes.set_index(["site_id", "technology"])["mw"]
    for d in distances:
        _, sites = rsi.build_sites(units.rename(columns={"site_id": "primary_site_id"}), d, d, 2000.0)
        sz, co = alt_registry_tables(units, strata, d, d)
        szi = sz.set_index(["site_id", "technology"])["mw"]
        common = prim.index.intersection(szi.index)
        for tech, g in sites.groupby("technology"):
            t = {"battery": "battery", "ground_pv": "pv"}[tech]
            q = sz[sz["technology"] == t]
            qc = [i for i in common if i[1] == t]
            flag = "colocated_pv" if tech == "battery" else "colocated_bess"
            rows.append({
                "distance_m": d, "technology": t, "n_sites": len(g), "n_units": int(g["n_units"].sum()),
                "max_units_per_site": int(g["n_units"].max()), "share_sites_colocated": float(g[flag].mean()),
                "n_queue_items_mapped": len(q),
                "n_queue_items_size_changed_vs_primary": int((~np.isclose(prim.loc[qc], szi.loc[qc],
                                                                           equal_nan=True)).sum()) if qc else 0,
                "share_queue_items_colocated": float(co.loc[co["technology"] == t, "reg_colocated"].mean())
                if len(q) else float("nan"),
                "quantity_type": "observed (registry)"})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------------------------------- feature tables


def build_feature_variant(variant: str, roots: Sequence[Path], splits: pd.DataFrame, out: Path | None = None
                          ) -> Path:
    """Alternative feature table of `FEATURE_VARIANTS` from cached chip stores, development sites only."""
    from bo.features.build import site_ids
    from bo.features.site import site_features
    from bo.imagery import store

    cfg = FEATURE_VARIANTS[variant]
    f0 = fold0_ids(validate_splits(splits))
    dev = set(splits.loc[splits["fold"] != design.TEST_FOLD, "queue_id"].astype(str))
    ids = [s for s in site_ids(list(roots)) if s in dev and s not in f0]
    df = pd.concat([site_features(store.read_series(s, list(roots)), cfg, site_id=s) for s in ids],
                   ignore_index=True)
    assert tuple(df.columns) == ID_COLUMNS + FEATURE_COLUMNS
    assert_no_fold0(df, f0, f"feature variant {variant}")
    p = out or feature_table_path(variant)
    p.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(p, index=False)
    return p


def check_alt_features(df: pd.DataFrame, name: str) -> pd.DataFrame:
    if tuple(df.columns) != ID_COLUMNS + FEATURE_COLUMNS:
        raise ValueError(f"{name}: feature table must have the allow-list schema ID_COLUMNS + FEATURE_COLUMNS")
    assert_no_registry_inputs(df)
    return df


# ---------------------------------------------------------------------------------------------------- settings


@dataclass
class DevSettings:
    p4: phase4.Phase4Settings = field(default_factory=phase4.Phase4Settings)
    specs: tuple[str, ...] | None = None  # spec names; None: every spec
    run_timeline: bool = True
    splits_dir: Path | None = None  # dry runs: where the S1 fold files go (default: out_dir)


def guard_output(out_dir: Path, inputs: phase4.Phase4Inputs, s: DevSettings) -> bool:
    """Real label store: results/models/ and the registered settings only. Dry runs: nowhere under results/ or
    figures/ (outputs and fold files)."""
    real = phase4.is_real_inputs(inputs)
    if not real:
        bad = [str(p) for p in (out_dir, s.splits_dir or out_dir) if phase4._protected(p)]
        if bad:
            raise phase4.OutputLocationError(f"{bad}: a dry run may not write under results/ or figures/")
        return False
    if Path(out_dir).resolve() != (paths.RESULTS / "models").resolve():
        raise phase4.RealRunSettingsError("the development sensitivities on the real labels write results/models/")
    ref = DevSettings()
    diff = [f.name for f in dataclasses.fields(DevSettings) if getattr(s, f.name) != getattr(ref, f.name)]
    if diff:
        raise phase4.RealRunSettingsError(f"the real run uses the registered settings; changed: {diff}")
    return True


# ---------------------------------------------------------------------------------------------------- evaluation


@dataclass
class _Ctx:
    di: DevInputs
    s: DevSettings
    fold0: set[str]
    lab: dict
    tgt: dict
    info: pd.DataFrame
    blocks50: pd.Series  # site -> primary 50 km block (bootstrap unit)
    dop_cfgs: dict
    choice: dict = field(default_factory=dict)  # (track, tech) -> DevChoice
    tl: dict = field(default_factory=dict)  # (track, tech) -> (TimelineConfig, spatial_only)


@dataclass
class Arm:
    name: str
    features: pd.DataFrame
    splits: pd.DataFrame
    fit_end: pd.Timestamp = design.DEV_END
    window: tuple[pd.Timestamp, pd.Timestamp] = field(default_factory=design.dev_window)


def _oof_detector(td: phase4.TrackData, cfg: DetectorConfig, folds: Sequence[int], fit_end, fold0: set[str]
                  ) -> pd.DataFrame:
    parts = []
    for k in folds:
        others = [f for f in folds if f != k]
        fr = td.frame() if td.track == "A" else td.frame(fit_folds=others, predict_folds=[k])
        fr = fr[(fr["month"] <= design.DEV_END) & (fr["technology"] == cfg.technology)]
        assert_no_test_fold(fr["fold"], "development sensitivity")
        assert_no_fold0(fr, fold0, "development sensitivity rows")
        train = fr[fr["fold"].isin(others) & (fr["month"] <= fit_end)]
        test = fr[fr["fold"] == k]
        if test.empty:
            continue
        parts.append(Detector(cfg).fit(train).predict(test))
    out = pd.concat(parts, ignore_index=True)
    out["technology"] = cfg.technology
    return out


def _cross_theta_sites(pred: pd.DataFrame, track_truth: pd.DataFrame, eval_truth: pd.DataFrame, window,
                       folds: Sequence[int]) -> pd.DataFrame:
    """Score each fold at the theta selected (precision floor) on the out-of-fold scores of the other folds."""
    sc = site_scores(pred, *window).merge(track_truth, on=["site_id", "technology"], how="inner")
    sc = sc[sc["truth"].notna()]
    out = []
    for k in folds:
        o = sc[sc["fold"] != k]
        try:
            thr = select_threshold(o["truth"].to_numpy(), o["score"].to_numpy(),
                                   min_precision=design.PRECISION_FLOOR,
                                   min_detections=design.MIN_DETECTIONS_FOR_FLOOR)
            theta, valid = thr.theta, thr.valid
        except ValueError:
            theta, valid = float("inf"), False
        pk = pred[pred["fold"] == k]
        if pk.empty:
            continue
        st = phase4._score_sites(pk, eval_truth, theta, *window)
        st["theta_valid"] = valid
        out.append(st)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def _arm_inputs(ctx: _Ctx, arm: Arm) -> phase4.Phase4Inputs:
    return dataclasses.replace(ctx.di.base, features=arm.features, splits=arm.splits)


def detector_arm(ctx: _Ctx, arm: Arm) -> tuple[pd.DataFrame, list[dict]]:
    """Out-of-fold site tables of both tracks and technologies for one arm (reference configuration refit).

    Returns the site table and the not-estimable records. A technology whose development training rows
    hold one class cannot be fitted: per plan Section 13 (f) of 2026-12-03 (the same rule the single run
    applies to its sensitivity refits) the piece is recorded with its reason and never filled in, and the
    arm continues with the other technologies; an arm whose every piece is not estimable returns an empty
    table with its records.
    """
    inp = _arm_inputs(ctx, arm)
    folds = tuple(sorted(int(f) for f in arm.splits["fold"].unique()))
    assert_no_test_fold(folds, "development sensitivity folds")
    tds = {t: phase4.TrackData(t, inp, ctx.tgt[t], arm.splits, ctx.dop_cfgs) for t in TRACKS}
    eval_truth = phase4._truth(ctx.tgt["B"], arm.splits, *arm.window)
    out, not_estimable = [], []
    for t in TRACKS:
        track_truth = phase4._truth(ctx.tgt[t], arm.splits, *arm.window)
        for tech in design.TECHNOLOGIES:
            if (t, tech) not in ctx.choice:
                not_estimable.append({"arm": arm.name, "track": t, "technology": tech,
                                      "reason": "primary choice not estimable (one-class development labels)"})
                continue
            cfg = ctx.choice[(t, tech)].cfg
            assert_model_inputs(phase4._input_cols(cfg), track=t)
            try:
                pred = _oof_detector(tds[t], cfg, folds, arm.fit_end, ctx.fold0)
            except ValueError as e:
                if not one_class_condition(str(e)):
                    raise
                not_estimable.append({"arm": arm.name, "track": t, "technology": tech,
                                      "reason": "development training rows hold one class only"})
                continue
            st = _cross_theta_sites(pred, track_truth, eval_truth, arm.window, folds)
            if st.empty:
                continue
            st = phase4._attach_strata(st, ctx.info, inp)
            st["cv_block_id"] = st["block_id"]
            st["block_id"] = st["site_id"].map(ctx.blocks50)
            out.append(st.assign(track=t, arm=arm.name))
    if not out:
        return pd.DataFrame(), not_estimable
    res = pd.concat(out, ignore_index=True)
    assert_no_fold0(res, ctx.fold0, f"site table {arm.name}")
    return res, not_estimable


def timeline_arm(ctx: _Ctx, arm: Arm) -> pd.DataFrame:
    """Out-of-fold bracket errors with the reference timeline configuration (evaluation brackets: pass 2)."""
    folds = tuple(sorted(int(f) for f in arm.splits["fold"].unique()))
    fmap = arm.splits.set_index("queue_id")["fold"].astype(int).to_dict()
    inp = _arm_inputs(ctx, arm)
    slot = phase4.TrackData("B", inp, ctx.tgt["B"], arm.splits, ctx.dop_cfgs).slot_for(folds)
    eval_br = {tech: th.label_brackets(ctx.lab["B"], tech) for tech in design.TECHNOLOGIES}
    temporal = arm.fit_end < design.DEV_END
    lo_idx = th.month_index(f"{arm.window[0]:%Y-%m}")
    errs = []
    for t in TRACKS:
        for tech in design.TECHNOLOGIES:
            if (t, tech) not in ctx.tl:
                continue  # the reference timeline is not estimable (Section 13 (e) handling of the choice loop)
            cfg, spatial_only = ctx.tl[(t, tech)]
            if spatial_only and temporal:
                continue  # plan 4.3 branch 3 has no temporal guard, so there is no hold-out analogue
            fit_pop = th.date_population(ctx.tgt[t], tech)
            ev_pop = th.date_population(ctx.tgt["B"], tech)
            feats = arm.features if spatial_only else arm.features[arm.features["month"] <= design.DEV_END]
            for k in folds:
                tr = [x for x in fmap if fmap[x] != k and x in fit_pop]
                te = [x for x in fmap if fmap[x] == k and x in ev_pop]
                if not tr or not te:
                    continue
                assert_no_fold0(tr + te, ctx.fold0, "timeline population")
                ff = feats[feats["month"] <= arm.fit_end] if temporal else feats
                try:
                    ft = th.fit_timeline(ff, ctx.tgt[t], fmap, tr, cfg, slot if t == "B" else None, spatial_only)
                except ValueError:
                    continue
                det = th.decode(ft, feats, te, slot if t == "B" else None, event_names=("S", "S_prime", "E"))
                e = th.bracket_errors(det, eval_br[tech])
                if temporal and len(e):
                    br = eval_br[tech].set_index("site_id")
                    hi = [br.loc[s_, f"{ev}_hi"] for s_, ev in zip(e["site_id"], e["event"], strict=True)]
                    e = e[np.asarray(hi, float) >= lo_idx]
                errs.append(e)
    cols = ["site_id", "technology", "track", "method", "event", "error", "capped_abs_error", "detected",
            "event_in_holdout"]
    err = pd.concat(errs, ignore_index=True) if errs else pd.DataFrame(columns=cols)
    assert_no_fold0(err, ctx.fold0, f"timeline errors {arm.name}")
    return err.assign(arm=arm.name)


def paired_delta(ref: pd.DataFrame, var: pd.DataFrame, n_boot: int, seed: int = paths.SEED) -> list[dict]:
    """Variant minus reference of precision, recall and F1 on common targets; paired block bootstrap over the
    primary 50 km blocks (95 %)."""
    rows = []
    key = ["site_id", "technology"]
    for (t, tech), a in ref.groupby(["track", "technology"]):
        b = var[(var["track"] == t) & (var["technology"] == tech)]
        common = a[key].merge(b[key], on=key)
        a2 = a.merge(common, on=key).sort_values(key).reset_index(drop=True)
        b2 = b.merge(common, on=key).sort_values(key).reset_index(drop=True)
        base = {"track": t, "technology": tech, "n_common": len(common), "n_only_reference": len(a) - len(common),
                "n_only_variant": len(b) - len(common)}
        if common.empty:
            rows.append({**base, "metric": "f1", "delta": np.nan, "lo": np.nan, "hi": np.nan})
            continue
        groups = block_indices(a2["block_id"])
        ca = np.array([_counts(a2.iloc[g]) for g in groups], float)
        cb = np.array([_counts(b2.iloc[g]) for g in groups], float)
        draws = replicate_draws(len(groups), n_boot, seed) if len(a2) >= design.MIN_N_INTERVAL and \
            len(groups) >= 2 else None
        for m in ("precision", "recall", "f1"):
            sa, sb = ca.sum(0), cb.sum(0)
            est = float(_count_metric(m, *sb[:3]) - _count_metric(m, *sa[:3]))
            lo = hi = np.nan
            if draws is not None:
                ra, rb = ca[draws].sum(1), cb[draws].sum(1)
                d = _count_metric(m, rb[:, 0], rb[:, 1], rb[:, 2]) - _count_metric(m, ra[:, 0], ra[:, 1], ra[:, 2])
                d = d[np.isfinite(d)]
                if len(d):
                    lo, hi = (float(x) for x in np.quantile(d, [0.025, 0.975]))
            rows.append({**base, "metric": m, "delta": est, "lo": lo, "hi": hi})
    return [{**r, "level": 0.95, "interval": "paired spatial block bootstrap (primary 50 km blocks), percentile",
             "quantity_type": "detected"} for r in rows]


def _h1_rows(st: pd.DataFrame, spec: str, n_boot: int) -> tuple[list, list]:
    met, size = [], []
    for (t, tech), g in st.groupby(["track", "technology"]):
        fl = floor_check(g, n_boot=n_boot, level=0.95)
        m = prf_table(g, by=["technology"], n_boot=n_boot).assign(track=t, spec=spec, floor_status=fl["status"])
        m["share_theta_valid"] = float(g["theta_valid"].mean())
        met.append(m)
        pos = g[(g["truth"] == 1) & g["size_class"].notna()]
        if len(pos):
            r = prf_table(pos, by=["technology", "size_class"], n_boot=n_boot)
            size.append(r[r["metric"] == "recall"].assign(track=t, spec=spec, floor_status=fl["status"]))
    return met, size


# ---------------------------------------------------------------------------------------------------- run


def selected(s: DevSettings) -> list[DevSpec]:
    return [x for x in SPECS if s.specs is None or x.name in s.specs]


def run(di: DevInputs, out_dir: Path, settings: DevSettings | None = None) -> dict[str, pd.DataFrame]:
    s = settings or DevSettings()
    out_dir = Path(out_dir)
    real = guard_output(out_dir, di.base, s)
    p4 = s.p4
    di, audit = dev_only(di)  # before any target, fit or table
    # Section 13, 2026-11-20: development targets are model labels; every development item needs one
    usable, unusable = phase4.dop_usability(di.base)
    di = dataclasses.replace(di, base=dataclasses.replace(
        di.base, dop_images=di.base.dop_images[di.base.dop_images["site_id"].astype(str).isin(usable)]))
    phase4.check_label_gate(di.base.labels_dir, di.base.splits, usable)
    f0 = audit.pop("fold0")
    b = di.base
    assert_no_registry_inputs(b.features)
    dev_ids = set(b.splits["queue_id"].astype(str))
    lab = {t: primary_labels(b.labels_dir, label_sources.MODEL_LABELLER, track=t, **TRACK_LABEL_PASS[t],
                             unusable_dop=frozenset(unusable)) for t in TRACKS}
    lab = {t: v[v["site_id"].astype(str).isin(dev_ids)].reset_index(drop=True) for t, v in lab.items()}
    keys = b.features[["site_id", "month"]]
    tgt = {t: monthly_targets(lab[t], keys, **PRIMARY_MAPPING) for t in TRACKS}
    for t in TRACKS:
        assert_no_fold0(tgt[t], f0, f"targets {t}")
    splits = b.splits[b.splits["queue_id"].isin(set(tgt["A"]["site_id"]) | set(tgt["B"]["site_id"]))]
    splits = splits.reset_index(drop=True)
    b = dataclasses.replace(b, splits=splits)
    di = dataclasses.replace(di, base=b)
    ctx = _Ctx(di, s, f0, lab, tgt, phase4._site_info(lab["B"], b),
               splits.set_index("queue_id")["block_id"], {t: dopclf.DopClfConfig(t) for t in design.TECHNOLOGIES})

    # reference choice: the development code path of the single run, on the same development rows
    not_estimable: list[dict] = []
    truth_dev = {t: phase4._truth(tgt[t], splits, *design.dev_window()) for t in TRACKS}
    tds = {t: phase4.TrackData(t, b, tgt[t], splits, ctx.dop_cfgs) for t in TRACKS}
    for t in TRACKS:
        for tech in design.TECHNOLOGIES:
            try:
                ctx.choice[(t, tech)] = phase4.develop_track(tds[t], tech, p4, truth_dev[t])
            except ValueError as e:
                if not one_class_condition(str(e)):
                    raise
                # Plan Section 13, 2026-12-09: the reference choice of a technology the labels cannot
                # support is recorded, never filled in; the arms record the missing piece per arm.
                not_estimable.append({"arm": "primary_choice", "track": t, "technology": tech,
                                      "reason": str(e)})
    specs = selected(s)
    need_tl = s.run_timeline and any("H2" in x.affects for x in specs)
    if need_tl:
        folds = splits.set_index("queue_id")["fold"].astype(int)
        dev_slot = tds["B"].slot_for(design.DEV_FOLDS)
        for t in TRACKS:
            for tech in design.TECHNOLOGIES:
                br = th.label_brackets(lab[t], tech)
                sites = [x for x in folds.index if x in th.date_population(tgt[t], tech)]
                ok = th.training_base(tgt[t], br, sites, tech)
                try:
                    cfg, _ = th.tune(b.features, tgt[t], br, folds.to_dict(), sites,
                                     th.TimelineConfig(tech, (p4.timeline_candidates[tech][0],), t),
                                     p4.timeline_candidates[tech], slot=dev_slot if t == "B" else None,
                                     spatial_only=not ok["met"], max_features=p4.timeline_max_features,
                                     bocpd_grid=p4.bocpd_grid)
                except ValueError as e:
                    if "no feature set gives a finite J" not in str(e):
                        raise
                    # Section 13, 2026-12-03 (e), the same handling as the single run: the reference
                    # timeline of a technology the labels cannot support is recorded, never filled in.
                    not_estimable.append({"arm": "primary_timeline", "track": t, "technology": tech,
                                          "reason": str(e)})
                    continue
                ctx.tl[(t, tech)] = (cfg, not ok["met"])

    status, h1, size, delta, h2, h2d, fsum = [], [], [], [], [], [], []
    st_cache: dict[str, pd.DataFrame] = {}
    tl_cache: dict[str, pd.DataFrame] = {}

    def arm_results(arm: Arm, with_tl: bool):
        if arm.name not in st_cache:
            st_cache[arm.name], ne = detector_arm(ctx, arm)
            not_estimable.extend(ne)
            a, z = _h1_rows(st_cache[arm.name], arm.name, p4.n_boot)
            h1.extend(a)
            size.extend(z)
        if with_tl and arm.name not in tl_cache:
            tl_cache[arm.name] = timeline_arm(ctx, arm)
            e = tl_cache[arm.name]
            if len(e):
                h2.append(th.summarise_errors(e).assign(spec=arm.name))
        return st_cache[arm.name], tl_cache.get(arm.name)

    def compare(name: str, ref_name: str, st, err, ref_st, ref_err):
        delta.extend({**r, "spec": name, "reference": ref_name} for r in paired_delta(ref_st, st, p4.n_boot))
        if err is not None and ref_err is not None and len(err) and len(ref_err):
            for t in TRACKS:
                for m in ("hmm", "bocpd"):
                    a = ref_err[(ref_err["track"] == t) & (ref_err["method"] == m)]
                    v = err[(err["track"] == t) & (err["method"] == m)]
                    try:
                        rows = phase4._paired_timeline(a, v, ctx.blocks50, p4.n_boot, f"{name}_minus_{ref_name}")
                    except LeakageError as ex:
                        rows = [{"comparison": f"{name}_minus_{ref_name}", "note": f"not paired: {ex}"}]
                    h2d.extend({**r, "track": t, "method": m, "spec": name} for r in rows)

    ref = Arm(REF_SPATIAL, b.features, splits)
    tl_on = s.run_timeline
    ref_st, ref_err = arm_results(ref, need_tl)
    comp = b.sizes.drop_duplicates("site_id").set_index("site_id")["technology"]
    sdir = Path(s.splits_dir) if s.splits_dir else (paths.PROCESSED / "splits" if real else out_dir)
    for spec in specs:
        row = {"register_id": spec.register_id, "spec": spec.name, "kind": spec.kind, "value": str(spec.value),
               "affects": "+".join(spec.affects), "producer": spec.producer}
        with_tl = tl_on and "H2" in spec.affects
        if spec.kind == "folds":
            if di.coords is None:
                status.append({**row, "status": "input_missing", "detail": "queue coordinates"})
                continue
            alt = dev_block_folds(splits, di.coords, comp, spec.value)
            assert_no_fold0(alt.rename(columns={"site_id": "_r", "queue_id": "site_id"}), f0, "S1 fold file")
            sdir.mkdir(parents=True, exist_ok=True)
            alt.to_parquet(sdir / f"devsens_{spec.name}.parquet", index=False)
            fsum.append(fold_summary(alt, spec.name, comp))
            st, err = arm_results(Arm(spec.name, b.features, alt), with_tl)
            compare(spec.name, REF_SPATIAL, st, err, ref_st, ref_err)
        elif spec.kind == "holdout":
            h = int(spec.value)
            for hh, nm in ((12, REF_HOLDOUT), (h, spec.name)):
                fe = design.DEV_END - pd.DateOffset(months=hh)
                arm_results(Arm(nm, b.features, splits, fe, design.dev_window(hh)), with_tl)
            compare(spec.name, REF_HOLDOUT, st_cache[spec.name], tl_cache.get(spec.name), st_cache[REF_HOLDOUT],
                    tl_cache.get(REF_HOLDOUT))
        elif spec.kind == "features":
            f = di.alt_features.get(spec.name)
            if f is None:
                status.append({**row, "status": "input_missing",
                               "detail": f"{feature_table_path(spec.name).name} does not exist"})
                continue
            f = check_alt_features(f, spec.name)
            f = f[f["site_id"].astype(str).isin(set(splits["queue_id"].astype(str)))]
            st, err = arm_results(Arm(spec.name, f, splits), with_tl)
            compare(spec.name, REF_SPATIAL, st, err, ref_st, ref_err)
        elif spec.kind == "sizes":
            z = di.alt_sizes.get(spec.name)
            if z is None:
                status.append({**row, "status": "input_missing", "detail": "registry units table"})
                continue
            st = phase4._attach_strata(ref_st.drop(columns=["mw", "mwh", "size_class", "m2", "has_dop_flight",
                                                            "flight_date_known", "site_class", "colocated",
                                                            "confidence", "dop_identity", "stratum",
                                                            "osm_category", "bundesland", "region",
                                                            "colocation"], errors="ignore"),
                                       ctx.info, dataclasses.replace(b, sizes=z))
            a, zz = _h1_rows(st, spec.name, p4.n_boot)
            h1.extend(a)
            size.extend(zz)
        elif spec.kind == "colocation":
            ref_c = di.alt_coloc.get(f"coloc_{REGISTRY_REFERENCE_M:g}m")
            c = di.alt_coloc.get(spec.name)
            if c is None or ref_c is None:
                status.append({**row, "status": "input_missing", "detail": "registry units table"})
                continue
            for nm, cc in ((f"coloc_{REGISTRY_REFERENCE_M:g}m", ref_c), (spec.name, c)):
                if nm in st_cache:
                    continue
                co = set(map(tuple, cc.loc[cc["reg_colocated"], ["site_id", "technology"]].to_numpy()))
                keep = [(x, y) not in co for x, y in zip(ref_st["site_id"], ref_st["technology"], strict=True)]
                st_cache[nm] = ref_st[keep].assign(arm=nm)
                a, zz = _h1_rows(st_cache[nm], nm, p4.n_boot)
                h1.extend(a)
                size.extend(zz)
                if ref_err is not None and len(ref_err):
                    ke = [(x, y) not in co for x, y in zip(ref_err["site_id"], ref_err["technology"], strict=True)]
                    tl_cache[nm] = ref_err[ke].assign(arm=nm)
                    h2.append(th.summarise_errors(tl_cache[nm]).assign(spec=nm))
            ref_n = f"coloc_{REGISTRY_REFERENCE_M:g}m"
            compare(spec.name, ref_n, st_cache[spec.name], tl_cache.get(spec.name), st_cache[ref_n],
                    tl_cache.get(ref_n))
        status.append({**row, "status": "run", "detail": ""})

    res = {
        "status": pd.DataFrame(status),
        "h1": pd.concat(h1, ignore_index=True) if h1 else pd.DataFrame(),
        "h1_size": pd.concat(size, ignore_index=True) if size else pd.DataFrame(),
        "h1_delta": pd.DataFrame(delta),
        "h2": pd.concat(h2, ignore_index=True) if h2 else pd.DataFrame(),
        "h2_delta": pd.DataFrame(h2d),
        "fold_summary": pd.concat(fsum, ignore_index=True) if fsum else pd.DataFrame(),
        "not_estimable": pd.DataFrame(not_estimable),
        "reference_config": pd.DataFrame(
            [{"track": t, "technology": tech, "variant": d.variant, **d.cfg.hyperparameters(),
              "features": "+".join(phase4._input_cols(d.cfg))} for (t, tech), d in ctx.choice.items()]
            + [{"track": t, "technology": tech, "timeline_features": "+".join(c.features), "spatial_only": so}
               for (t, tech), (c, so) in ctx.tl.items()]),
    }
    for k in ("h1", "h1_size", "h1_delta", "h2", "h2_delta"):
        if len(res[k]):
            res[k]["evaluation"] = "development folds 1 to 4, out of fold; fold 0 never read (dev_only)"
            res[k]["truth_source"] = label_sources.TRUTH_SOURCE_DEV
    ref_sz = di.alt_sizes.get(f"grouping_{REGISTRY_REFERENCE_M:g}m")
    if ref_sz is not None:  # M25: the 300 m rebuild must reproduce the primary sizes
        m = b.sizes.merge(ref_sz, on=["site_id", "technology"], how="outer", suffixes=("", "_rebuilt"))
        audit["n_size_mismatch_rebuilt_300m"] = int((~np.isclose(m["mw"], m["mw_rebuilt"], equal_nan=True)).sum())
    meta = {**audit, "real_run": real, "synthetic": b.synthetic, "n_boot": p4.n_boot, "seed": paths.SEED,
            "specs": [x.name for x in specs], "timeline": s.run_timeline,
            "register_ids_covered": sorted(spec_register_ids()),
            "register_ids_development_only": sorted(r[0] for r in sensitivities.REGISTER
                                                    if r[3] == sensitivities.DEV_ONLY)}
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in res.items():
        df.to_csv(out_dir / f"{OUT_PREFIX}{name}.csv", index=False)
    (out_dir / f"{OUT_PREFIX}meta.json").write_text(json.dumps(meta, indent=2, default=str))
    return res


# ---------------------------------------------------------------------------------------------------- real inputs


def load_real_dev_inputs() -> DevInputs:
    base = phase4.load_real_inputs()
    queue = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1.parquet",
                            columns=["queue_id", "lat", "lon", "bundesland"])
    alt_f = {x.name: pd.read_parquet(feature_table_path(x.name)) for x in SPECS
             if x.kind == "features" and feature_table_path(x.name).exists()}
    sizes, coloc = {}, {}
    up = paths.PROCESSED / "registry" / "registry_units.parquet"
    if up.exists():
        units = pd.read_parquet(up)
        strata = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1_strata.parquet",
                                 columns=["queue_id", "site_id", "technology"])
        for d in (*REGISTRY_DISTANCES_M, REGISTRY_REFERENCE_M):
            z, c = alt_registry_tables(units, strata, d, d)
            sizes[f"grouping_{d:g}m"] = z
            coloc[f"coloc_{d:g}m"] = c
    return DevInputs(base, queue, alt_f, sizes, coloc)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["registry-check"]:  # S9/S10 tables only: no label is read, no model is fitted
        units = pd.read_parquet(paths.PROCESSED / "registry" / "registry_units.parquet")
        strata = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1_strata.parquet",
                                 columns=["queue_id", "site_id", "technology"])
        reg = pd.read_parquet(paths.PROCESSED / "registry" / "registry_sites.parquet",
                              columns=["site_id", "gross_kw", "net_kw"])
        prim = strata.dropna(subset=["site_id"]).merge(reg, on="site_id")
        prim["technology"] = prim["technology"].map({"battery": "battery", "ground_pv": "pv"})
        prim["mw"] = np.where(prim["technology"] == "battery", prim["gross_kw"], prim["net_kw"]) / 1000.0
        out = registry_grouping_summary(units, strata, prim.rename(columns={"site_id": "_r", "queue_id": "site_id"}))
        p = paths.RESULTS / "registry" / "devsens_registry_grouping.csv"
        p.parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(p, index=False)
        print(out.to_string())
        return 0
    if argv[:1] == ["build-features"]:
        from .splits import load_splits

        sp = load_splits()
        for v in (argv[1:] or list(FEATURE_VARIANTS)):
            print(build_feature_variant(v, [paths.REPO_ROOT / "data" / "chips" / FEATURE_BASE], sp))
        return 0
    try:
        res = run(load_real_dev_inputs(), paths.RESULTS / "models")
    except phase4.InsufficientLabelsError as e:
        print(f"devsens refused: {e}")
        return 2
    print(res["status"].to_string())
    return 0


__all__ = ["SPECS", "DevInputs", "DevSettings", "DevSpec", "dev_block_folds", "dev_only", "run"]

if __name__ == "__main__":
    raise SystemExit(main())
