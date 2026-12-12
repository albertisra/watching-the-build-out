"""Shortcut probe for the site classifier (protocol 5.4.6, review D5-3, review D8 M5).

Question: can the three-class site classifier (none, pv, battery) win from trivial cues instead of what is on the
ground? Every arm uses the D5 development sites, the same four spatial folds (validation fold k, training folds the
other three; fold 0 never loaded) and the seed `bo.paths.SEED`, and is compared with the D5 scratch transformer.

Cue-only gradient boosting (`make_gb` of D5, fixed hyperparameters, no tuning), one model per cue family:

* ``gb_mask``: data availability and mask pattern from the cached validity masks (valid-month counts per sensor,
  full and partial Sentinel-2 months, mean valid pixel fractions, centre-minus-chip validity, yearly valid-month
  shares, first valid month). No pixel value enters.
* ``gb_acquisition``: chip acquisition metadata from the chip store attributes and per-month counters (Sentinel-1
  relative orbit id and pass direction, UTM zone of the chip, mean Sentinel-1 scenes and Sentinel-2 clear passes
  per month, overall and per year).
* ``gb_qc``: quality-control flags of the chip store (months flagged bright or out of range, A42 Sentinel-1
  pixels masked below floor or above ceiling). These depend on surface brightness, so they are partly content and
  are kept out of the trivial-cue union.
* ``gb_location``: chip centre in EPSG:3035 (spatial autocorrelation cue; in memory only, never written).
* ``gb_all_trivial``: mask + acquisition + location. ``gb_all_cues``: all of the above.

Transformer views of the D5 configuration (`run_transformer_fold` with `TrainConfig()`):

* ``tf_mask_only``: values set to 0, validity masks and month validity kept (protocol 5.4.6).
* ``tf_values_only``: mask channels set to 1 and every month marked valid (review D5-3). Missing pixels still enter as
  value 0 after normalisation, so missingness is not fully hidden; this arm bounds how much the explicit mask
  channels add, not how much the values alone carry.

Flag rule (protocol 5.4.6, assumption DLA10): an arm whose development macro F1 lies within 0.05 of the reference
(here the D5 scratch transformer, as the brief asks; the PT reference of the protocol does not exist yet) flags the
reference as "possibly a fetch artefact". That is a stop condition. The flag applies to cue-only arms (`CUE_ONLY_ARMS`);
the values-only view still carries every pixel value, so it is reported but never flagged.

Outputs: `results/dl/shortcut_probe.csv` (aggregates, detected development evidence); per-site parts in
`data/processed/dl/shortcut_parts/` (private store). Registry fields enter only as the target (identity) and, for
the primary population of protocol 2.3, as an evaluation filter (`reg_colocated`, `reg_status`); never as inputs.

CLI:
    uv run python -m bo.dl.shortcut gb
    uv run python -m bo.dl.shortcut transformer --views mask_only values_only
    uv run python -m bo.dl.shortcut summarise
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict

import numpy as np
import pandas as pd

from bo import paths
from bo.dl.data import CACHE_DIR, CLASSES
from bo.dl.guards import assert_dev_table, assert_no_registry_columns
from bo.dl.train import (
    DEV_FOLDS,
    TrainConfig,
    cv_splits,
    load_dev,
    make_gb,
    metric_row,
)

OUT = paths.RESULTS / "dl" / "shortcut_probe.csv"
PARTS = CACHE_DIR / "shortcut_parts"
D5_PARTS = CACHE_DIR / "d5_parts"
PCOLS = [f"p_{c}" for c in CLASSES]
FLAG_MARGIN = 0.05  # protocol 5.4.6, DLA10
N_BOOT = 2000
YEARS = range(2017, 2027)
QT = "detected (model output from imagery); development folds 1 to 4, fold 0 never loaded; shortcut diagnostic"

GB_ARMS = {
    "gb_mask": ("mask",),
    "gb_acquisition": ("acquisition",),
    "gb_qc": ("qc",),
    "gb_location": ("location",),
    "gb_all_trivial": ("mask", "acquisition", "location"),
    "gb_all_cues": ("mask", "acquisition", "location", "qc"),
}
VIEWS = ("mask_only", "values_only")
CUE_ONLY_ARMS = (*GB_ARMS, "tf_mask_only")  # the shortcut flag applies to these only


def arm_role(arm: str) -> str:
    if arm == "d5_transformer":
        return "reference"
    if arm == "d5_gb":
        return "comparator (same-cache GB on pixel values)"
    if arm in CUE_ONLY_ARMS:
        return "cue_only"
    return "content_view (pixel values present; not a shortcut test)"


# ------------------------------------------------------------------------------------------ cue features


def mask_features(mask: np.ndarray, months: np.ndarray, centre: int = 8) -> pd.DataFrame:
    """Per-site availability and mask-pattern cues from (N, T, 2, H, W) validity masks only."""
    m = mask.astype(bool)
    n, t, _, h, w = m.shape
    frac = m.reshape(n, t, 2, -1).mean(-1)  # (N, T, 2) valid pixel fraction per month and sensor
    y0, x0 = (h - centre) // 2, (w - centre) // 2
    cfrac = m[..., y0 : y0 + centre, x0 : x0 + centre].reshape(n, t, 2, -1).mean(-1)
    any_v = frac > 0
    cols = {
        "s2_valid_months": any_v[:, :, 0].sum(1), "s1_valid_months": any_v[:, :, 1].sum(1),
        "s2_full_months": (frac[:, :, 0] == 1).sum(1),
        "s2_partial_month_share": ((frac[:, :, 0] > 0) & (frac[:, :, 0] < 1)).mean(1),
        "s1_partial_month_share": ((frac[:, :, 1] > 0) & (frac[:, :, 1] < 1)).mean(1),
        "s2_mean_valid_frac": frac[:, :, 0].mean(1), "s1_mean_valid_frac": frac[:, :, 1].mean(1),
        "s2_centre_minus_chip": (cfrac[:, :, 0] - frac[:, :, 0]).mean(1),
        "s1_centre_minus_chip": (cfrac[:, :, 1] - frac[:, :, 1]).mean(1),
        "s2_first_valid": np.where(any_v[:, :, 0].any(1), any_v[:, :, 0].argmax(1), t),
        "s1_first_valid": np.where(any_v[:, :, 1].any(1), any_v[:, :, 1].argmax(1), t),
    }
    years = np.array([int(s[:4]) for s in months])
    for yr in YEARS:
        sel = years == yr
        cols[f"s2_valid_share_{yr}"] = any_v[:, sel, 0].mean(1)
        cols[f"s1_valid_share_{yr}"] = any_v[:, sel, 1].mean(1)
    return pd.DataFrame(cols).astype(float)


def store_features(queue_ids, months: np.ndarray) -> pd.DataFrame:
    """Acquisition, QC and location cues from the chip store attributes and per-month counters of the listed
    (development) sites. Opens only the stores of `queue_ids`."""
    import xarray as xr
    from pyproj import Transformer

    years = np.array([int(s[:4]) for s in months])
    rows = []
    for q in queue_ids:
        with xr.open_zarr(paths.CHIPS / "ee_r1" / f"{q}.zarr") as ds:
            a = ds.attrs
            d = ds.sel(month=slice(f"{months[0]}-01", f"{months[-1]}-01"))
            if len(d["month"]) != len(months):
                raise ValueError(f"{q}: month axis differs from the cache")
            sc = d["s1_n_scenes"].values.astype(float)
            pu = d["s2_n_passes_used"].values.astype(float)
            fb = d["s2_flag_bright"].values.astype(bool)
            fr = d["s2_flag_range"].values.astype(bool)
        bx = a["bounds_xy"]
        cx, cy = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
        ex, ey = Transformer.from_crs(int(a["crs_epsg"]), 3035, always_xy=True).transform(cx, cy)
        v = json.loads(a["s1_validity_mask"]) if isinstance(a.get("s1_validity_mask"), str) else {}
        r = {
            "queue_id": q,
            "acq_s1_relative_orbit": float(a["s1_relative_orbit"]),
            "acq_s1_ascending": float(str(a["s1_pass_direction"]).lower().startswith("asc")),
            "acq_utm_zone": float(int(a["crs_epsg"]) % 100),
            "acq_s1_scenes_mean": float(np.nanmean(sc)), "acq_s2_passes_used_mean": float(np.nanmean(pu)),
            "qc_s2_bright_months": float(fb.sum()), "qc_s2_range_months": float(fr.sum()),
            "qc_s1_vv_below_floor": float(v.get("masked_vv_pixels_below_floor", np.nan)),
            "qc_s1_vh_below_floor": float(v.get("masked_vh_pixels_below_floor", np.nan)),
            "qc_s1_vv_above_ceiling": float(v.get("masked_vv_pixels_above_ceiling", np.nan)),
            "qc_s1_vh_above_ceiling": float(v.get("masked_vh_pixels_above_ceiling", np.nan)),
            "loc_x3035": float(ex), "loc_y3035": float(ey),
        }
        for yr in YEARS:
            sel = years == yr
            r[f"acq_s1_scenes_{yr}"] = float(np.nanmean(sc[sel]))
            r[f"acq_s2_passes_used_{yr}"] = float(np.nanmean(pu[sel]))
        rows.append(r)
    return pd.DataFrame(rows)


def cue_frame(mask, months, table) -> pd.DataFrame:
    """All cue columns, one row per development site in `table` order, prefixed by family."""
    mf = mask_features(mask, months).add_prefix("mask_")
    sf = store_features(table["queue_id"].tolist(), months).drop(columns="queue_id")
    out = pd.concat([mf, sf], axis=1)
    assert_no_registry_columns(out, "shortcut cue frame")
    return out


def family_columns(frame: pd.DataFrame, families) -> list[str]:
    pre = {"mask": "mask_", "acquisition": "acq_", "qc": "qc_", "location": "loc_"}
    return [c for c in frame.columns if any(c.startswith(pre[f]) for f in families)]


# ----------------------------------------------------------------------------------------------- runs


def _write(table, va, proba, arm, k, info):
    PARTS.mkdir(parents=True, exist_ok=True)
    df = table.iloc[va][["queue_id", "fold"]].reset_index(drop=True)
    df["arm"] = arm
    for i, c in enumerate(CLASSES):
        df[f"p_{c}"] = proba[:, i]
    df.to_csv(PARTS / f"{arm}_fold{k}.csv", index=False)
    (PARTS / f"{arm}_fold{k}.json").write_text(json.dumps(info, indent=1, default=float))
    y = table["target"].to_numpy()[va]
    print(f"{arm} fold {k}: macro F1 {metric_row(y, proba)['macro_f1']:.3f}", flush=True)


def run_gb(arms=tuple(GB_ARMS)) -> None:
    x, mask, table, months = load_dev()
    del x  # cue-only: no pixel value is used
    assert_dev_table(table)
    feats = cue_frame(mask, months, table)
    y = table["target"].to_numpy()
    for arm in arms:
        cols = family_columns(feats, GB_ARMS[arm])
        for k, tr, va in cv_splits(table, DEV_FOLDS):
            t0 = time.time()
            clf = make_gb(paths.SEED).fit(feats.iloc[tr][cols], y[tr])
            _write(table, va, clf.predict_proba(feats.iloc[va][cols]), arm, k,
                   {"arm": arm, "fold": k, "features": cols, "n_features": len(cols), "seed": paths.SEED,
                    "runtime_s": time.time() - t0, "gb_hyperparameters": make_gb().get_params()})


def run_transformer(views=VIEWS, folds=DEV_FOLDS) -> None:
    from bo.dl.model import ModelConfig
    from bo.dl.train import pick_device, run_transformer_fold

    x, mask, table, months = load_dev()
    assert_dev_table(table)
    device = pick_device()
    tcfg = TrainConfig()
    mcfg = ModelConfig(n_months=len(months), first_month_of_year=int(months[0][5:7]) - 1)
    for view in views:
        for k, tr, va in cv_splits(table, folds):
            if (PARTS / f"tf_{view}_fold{k}.csv").exists():
                continue
            proba, info = run_transformer_fold(x, mask, table, k, tr, va, mcfg, tcfg, device, view=view)
            info.update({"view": view, "device": str(device), "model_config": mcfg.to_dict(),
                         "train_config": asdict(tcfg)})
            _write(table, va, proba, f"tf_{view}", k, info)
            if device.type == "mps":
                import torch

                torch.mps.empty_cache()


# ------------------------------------------------------------------------------------------- summary


def load_reference() -> pd.DataFrame:
    """D5 parts (transformer and same-cache GB) as arms ``d5_transformer`` and ``d5_gb``."""
    frames = []
    for model in ("transformer", "gb"):
        for k in DEV_FOLDS:
            df = pd.read_csv(D5_PARTS / f"fold{k}_{model}.csv")
            frames.append(df.assign(arm=f"d5_{model}")[["queue_id", "fold", "arm", *PCOLS]])
    return pd.concat(frames, ignore_index=True)


def primary_mask(sites: pd.DataFrame) -> pd.Series:
    """Protocol 2.3 primary population (evaluation filter only): not co-located and not "In Planung"."""
    strata = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1_strata.parquet").set_index("queue_id")
    st = strata.reindex(sites.index)
    return ~(st["reg_colocated"].eq(True) | st["reg_status"].eq("In Planung"))


def draws(groups: np.ndarray, n_boot: int = N_BOOT, seed: int = paths.SEED) -> list[np.ndarray]:
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    members = [np.flatnonzero(groups == g) for g in ug]
    return [np.concatenate([members[j] for j in rng.integers(len(ug), size=len(ug))]) for _ in range(n_boot)]


def summarise() -> pd.DataFrame:
    from bo.dl.data import site_table

    probe = pd.concat([pd.read_csv(p) for p in sorted(PARTS.glob("*_fold*.csv"))], ignore_index=True)
    pred = pd.concat([load_reference(), probe], ignore_index=True)
    sites = site_table().set_index("queue_id")
    if (sites.loc[pred["queue_id"], "fold"].astype(int) == 0).any():
        raise AssertionError("fold 0 predictions must not exist")
    dev = sites[sites["fold"].isin(DEV_FOLDS)]
    assert_dev_table(dev.reset_index())
    prim = primary_mask(dev)
    ref = "d5_transformer"
    rows = []
    for pop in ("all_development", "primary_protocol_2_3"):
        ids = dev.index if pop == "all_development" else dev.index[prim.to_numpy()]
        wide = {a: g.set_index("queue_id").loc[ids, PCOLS].to_numpy() for a, g in pred.groupby("arm")
                if set(ids) <= set(g["queue_id"])}
        y = dev.loc[ids, "target"].to_numpy()
        blocks = dev.loc[ids, "block_id"].to_numpy()
        bd = draws(blocks)
        f_ref = metric_row(y, wide[ref])["macro_f1"]
        boot_ref = np.array([metric_row(y[i], wide[ref][i])["macro_f1"] for i in bd])
        for arm, p in wide.items():
            m = metric_row(y, p)
            folds = dev.loc[ids, "fold"].to_numpy()
            per_fold = [metric_row(y[folds == k], p[folds == k])["macro_f1"] for k in DEV_FOLDS]
            boot = np.array([metric_row(y[i], p[i])["macro_f1"] for i in bd])
            diff = boot - boot_ref
            gap = f_ref - m["macro_f1"]
            rows.append({
                "population": pop, "arm": arm, "role": arm_role(arm), "reference": ref, "n_sites": len(ids),
                "n_blocks": len(np.unique(blocks)), "macro_f1": m["macro_f1"], "accuracy": m["accuracy"],
                "macro_f1_fold_min": min(per_fold), "macro_f1_fold_max": max(per_fold),
                "block_boot_lo": float(np.percentile(boot, 2.5)), "block_boot_hi": float(np.percentile(boot, 97.5)),
                "minus_reference": m["macro_f1"] - f_ref,
                "minus_reference_block_lo": float(np.percentile(diff, 2.5)),
                "minus_reference_block_hi": float(np.percentile(diff, 97.5)),
                "recall_none": m["recall_none"], "recall_pv": m["recall_pv"], "recall_battery": m["recall_battery"],
                "within_flag_margin": bool(gap <= FLAG_MARGIN) if arm in CUE_ONLY_ARMS else None,
                "flag_margin": FLAG_MARGIN, "n_seeds": 1, "seed": paths.SEED, "n_boot": N_BOOT,
                "interval": "95 % percentile, resampling 50 km blocks; paired with the reference on the same draws",
                "quantity_type": QT,
            })
    out = pd.DataFrame(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT, index=False)
    print(out[["population", "arm", "macro_f1", "block_boot_lo", "block_boot_hi", "minus_reference",
               "within_flag_margin"]].to_string())
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gb")
    g.add_argument("--arms", nargs="+", default=list(GB_ARMS), choices=list(GB_ARMS))
    t = sub.add_parser("transformer")
    t.add_argument("--views", nargs="+", default=list(VIEWS), choices=list(VIEWS))
    t.add_argument("--folds", type=int, nargs="+", default=list(DEV_FOLDS))
    sub.add_parser("summarise")
    a = ap.parse_args(argv)
    if a.cmd == "gb":
        run_gb(a.arms)
    elif a.cmd == "transformer":
        if 0 in a.folds:
            raise SystemExit("fold 0 is held out")
        run_transformer(a.views, a.folds)
    else:
        summarise()


if __name__ == "__main__":
    main()
