"""Chip stores to compact tensors for the deep learning track (docs/dl_plan.md, task D4).

The cache holds observed values only (monthly Sentinel-2 reflectance, Sentinel-1 backscatter in dB) as
float16, a centre crop of every chip, and per-pixel validity masks. Missing months stay missing: values are
set to 0 and the mask is 0; nothing is interpolated (CLAUDE.md, method guards). Normalisation statistics are
computed later from training sites only (`channel_stats`), never stored in the cache.

Targets come from the registry stratum (site identity), never from registry dates (circularity guard).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

from bo import paths

S2_BANDS = ("B02", "B03", "B04", "B08", "B11", "B12")
S1_VARS = ("s1_vv_db", "s1_vh_db")
CHANNELS = S2_BANDS + ("VV", "VH")
CLASSES = ("none", "pv", "battery")

DEFAULT_STORE = "ee_r1"
DEFAULT_START = "2017-01-01"
DEFAULT_END = "2026-10-01"
DEFAULT_CROP = 32

CACHE_DIR = paths.PROCESSED / "dl"


@dataclass(frozen=True)
class CacheConfig:
    store: str = DEFAULT_STORE
    start: str = DEFAULT_START
    end: str = DEFAULT_END
    crop: int = DEFAULT_CROP

    @property
    def name(self) -> str:
        return f"{self.store}_c{self.crop}_{self.start[:7]}_{self.end[:7]}"


def center_crop(arr: np.ndarray, crop: int) -> np.ndarray:
    """Centre crop over the last two axes; raises if the chip is smaller than the crop."""
    h, w = arr.shape[-2:]
    if crop > h or crop > w:
        raise ValueError(f"crop {crop} larger than chip {h}x{w}")
    y0, x0 = (h - crop) // 2, (w - crop) // 2
    return arr[..., y0 : y0 + crop, x0 : x0 + crop]


def chip_to_arrays(ds: xr.Dataset, cfg: CacheConfig) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One chip store to (x, mask, months).

    x: float16 (T, 8, crop, crop), channels in CHANNELS order, 0 where missing.
    mask: uint8 (T, 2, crop, crop), 1 where the Sentinel-2 (index 0) or Sentinel-1 (index 1) value is valid.
    A Sentinel-2 pixel is valid only if all six bands are finite; a Sentinel-1 pixel only if VV and VH are.
    """
    ds = ds.sel(month=slice(cfg.start, cfg.end))
    s2 = ds["s2_refl"].sel(band=list(S2_BANDS)).values.astype(np.float32)  # T, 6, H, W
    s1 = np.stack([ds[v].values.astype(np.float32) for v in S1_VARS], axis=1)  # T, 2, H, W
    s2, s1 = center_crop(s2, cfg.crop), center_crop(s1, cfg.crop)
    m2 = np.isfinite(s2).all(axis=1)
    m1 = np.isfinite(s1).all(axis=1)
    x = np.concatenate([s2, s1], axis=1)
    x[:, :6][~np.broadcast_to(m2[:, None], s2.shape)] = 0.0
    x[:, 6:][~np.broadcast_to(m1[:, None], s1.shape)] = 0.0
    mask = np.stack([m2, m1], axis=1).astype(np.uint8)
    months = np.asarray(pd.DatetimeIndex(ds["month"].values).strftime("%Y-%m"), dtype="U7")
    return x.astype(np.float16), mask, months


def site_table() -> pd.DataFrame:
    """Queue sites with fold, role and class target (registry identity only, no dates)."""
    strata = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1_strata.parquet")
    blocks = pd.read_parquet(paths.PROCESSED / "splits" / "blocks_v1.parquet")
    t = strata[["queue_id", "stratum", "technology", "reg_size_class", "reg_colocated"]].merge(
        blocks[["queue_id", "block_id", "fold", "role"]], on="queue_id", how="left", validate="1:1"
    )
    if t["fold"].isna().any():
        raise ValueError("sites without a fold: " + ", ".join(t.loc[t.fold.isna(), "queue_id"]))
    cls = t["technology"].map({"ground_pv": "pv", "battery": "battery"}).fillna("none")
    t["target"] = cls.map({c: i for i, c in enumerate(CLASSES)}).astype(int)
    t["fold"] = t["fold"].astype(int)
    return t


def build_cache(cfg: CacheConfig = CacheConfig(), out_dir: Path = CACHE_DIR) -> Path:
    """Read every chip store of the site table into one .npz cache; returns its path."""
    sites = site_table()
    store_dir = paths.CHIPS / cfg.store
    xs, ms, kept, missing = [], [], [], []
    months_ref = None
    for qid in sites["queue_id"]:
        p = store_dir / f"{qid}.zarr"
        if not p.exists():
            missing.append(qid)
            continue
        with xr.open_zarr(p) as ds:
            x, m, months = chip_to_arrays(ds, cfg)
        if months_ref is None:
            months_ref = months
        elif not np.array_equal(months, months_ref):
            raise ValueError(f"{qid}: month axis differs from the first store")
        xs.append(x)
        ms.append(m)
        kept.append(qid)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{cfg.name}.npz"
    np.savez(out, x=np.stack(xs), mask=np.stack(ms), queue_id=np.array(kept), months=months_ref)
    meta = {"config": cfg.__dict__, "n_sites": len(kept), "missing_stores": missing,
            "channels": CHANNELS, "classes": CLASSES, "quantity_type": "observed"}
    (out_dir / f"{cfg.name}.json").write_text(json.dumps(meta, indent=2))
    return out


def channel_stats(x: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-channel mean and std over valid pixels only. Call on training sites only.

    x: (N, T, 8, H, W); mask: (N, T, 2, H, W).
    """
    mean, std = np.zeros(len(CHANNELS)), np.ones(len(CHANNELS))
    for c in range(len(CHANNELS)):
        valid = mask[:, :, 0 if c < 6 else 1].astype(bool)
        v = x[:, :, c][valid].astype(np.float64)
        if v.size:
            mean[c], std[c] = v.mean(), max(v.std(), 1e-6)
    return mean.astype(np.float32), std.astype(np.float32)


if __name__ == "__main__":
    print(build_cache())
