"""Track B DOP classifier: chip pixel statistics to the slot ``dop_p_battery``, ``dop_p_pv`` (plan 6.0, M8, M11).

Image features (`chip_features`, CPU only, no training data). The chip is block-averaged to 0.4 m and split into
the colour classes of `bo.imagery.footprint.class_masks` (panel-like, container-like, pad-like, vegetation). The
features are the class fractions inside disks of 40 m and 100 m radius around the chip centre, mean value and
saturation and the grey-level texture inside 40 m, and the summed area of the footprint proposals of
`bo.imagery.footprint.propose` (``dopx_area_m2``, detected m2; also the Track B size for the recall curve). These are
the only inputs of the classifier (`guards.DOP_IMAGE_FEATURES`, track ``"DOP"``). Fences, gates and other thin
features are removed by the footprint method's morphology and are never measured.

Flight month: the flight date where the state publishes it; otherwise the production date, which is an upper bound
of the flight date (a month then sees the chip no earlier than the true flight, so nothing is revealed early); a chip
with neither is dropped. Chips from use-restricted states (`bo.imagery.dop.drop_restricted`) are dropped.

Classifier: one standardised logistic regression per technology (about 300 flights do not support more), target
"technology visible at the flight month" from the Track B targets. Fits use development folds and flights up to
DEV_END only. `cross_fit_slot` gives every development site a slot value from a model that did not see its fold, so
the monthly detector never trains on DOP outputs fitted to its own labels.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from bo import paths

from . import design
from .guards import (
    DOP_IMAGE_FEATURES,
    LeakageError,
    assert_dev_months,
    assert_model_inputs,
    assert_no_test_fold,
)

DOP_IMAGE_TABLE = paths.PROCESSED / "features" / "dop_image_features.parquet"
DOP_VIEW = paths.PROCESSED / "labels" / "dop_chips_queue_round1_view.parquet"
SLOT_COLUMNS = ("site_id", "flight_month", "dop_p_battery", "dop_p_pv")


# ---------------------------------------------------------------------------------------------------- features


def _disk(h: int, w: int, res: float, r_m: float) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    return ((yy + 0.5 - h / 2) ** 2 + (xx + 0.5 - w / 2) ** 2) * res**2 <= r_m**2


def chip_features(array: np.ndarray, transform, epsg: int, site_id: str = "chip") -> dict[str, float]:
    """`DOP_IMAGE_FEATURES` of one (3, H, W) uint8 chip."""
    from bo.imagery import footprint as fp

    p = fp.Params()
    res0 = abs(transform.a)
    factor = max(1, round(fp.WORK_RES_M / res0))
    small = fp.block_mean(array[:3], factor) / 255.0
    res = res0 * factor
    masks = fp.class_masks(small, p)
    r, g, b = small
    veg = (2 * g - r - b) > p.exg_veg
    v = small.max(axis=0)
    mn = small.min(axis=0)
    s = np.where(v > 0, (v - mn) / np.maximum(v, 1e-6), 0.0)
    gray = small.mean(axis=0)
    h, w = gray.shape
    out: dict[str, float] = {}
    for kind, m in (("panel", masks["panel_array"]), ("container", masks["container_row"]),
                    ("pad", masks["site_pad"]), ("veg", veg)):
        for rad in (40, 100):
            d = _disk(h, w, res, rad)
            out[f"dopx_{kind}_f{rad}"] = float(m[d].mean())
    d40 = _disk(h, w, res, 40)
    out["dopx_v_mean40"] = float(v[d40].mean())
    out["dopx_s_mean40"] = float(s[d40].mean())
    out["dopx_tex40"] = float(gray[d40].std())
    poly = fp.propose(array, transform, epsg, site_id)
    out["dopx_area_m2"] = float(poly["area_m2"].sum()) if len(poly) else 0.0
    return out


def flight_month(row: pd.Series) -> pd.Timestamp | None:
    for c in ("flight_date", "production_date"):
        v = row.get(c)
        if v is not None and not (isinstance(v, float) and np.isnan(v)) and str(v) not in ("", "NaT", "None"):
            return pd.Timestamp(str(v)[:7] + "-01")
    return None


def build_image_table(view: pd.DataFrame | None = None, out=DOP_IMAGE_TABLE) -> pd.DataFrame:
    """Image features for every usable chip of the queue DOP view (one flight per item). Cached parquet."""
    import rasterio

    from bo.imagery.dop import drop_restricted

    v = view if view is not None else pd.read_parquet(DOP_VIEW)
    v = drop_restricted(v[v["chip_ok"].astype(bool)], state_col="state")
    rows = []
    for r in v.itertuples(index=False):
        fm = flight_month(pd.Series(r._asdict()))
        if fm is None:
            continue
        with rasterio.open(paths.REPO_ROOT / r.chip_path) as src:
            arr, tr = src.read(), src.transform
        rows.append({"site_id": r.queue_id, "flight_month": fm,
                     "flight_month_source": "flight_date" if r.date_known else "production_date (upper bound)",
                     **chip_features(arr, tr, int(r.epsg), r.queue_id)})
    df = pd.DataFrame(rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out)
    return df


def load_image_table(path=DOP_IMAGE_TABLE) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"{path}: run `uv run python -m bo.models.dopclf build` first")
    df = pd.read_parquet(path)
    check_image_table(df)
    return df


def check_image_table(df: pd.DataFrame) -> None:
    missing = [c for c in ("site_id", "flight_month", *DOP_IMAGE_FEATURES) if c not in df.columns]
    if missing:
        raise ValueError(f"DOP image table lacks {missing}")
    assert_model_inputs(list(DOP_IMAGE_FEATURES), track="DOP")
    frac = [c for c in DOP_IMAGE_FEATURES if c.startswith("dopx_") and "_f" in c]
    if ((df[frac] < 0) | (df[frac] > 1)).any().any():
        raise ValueError("DOP class fractions outside [0, 1]")


# ---------------------------------------------------------------------------------------------------- classifier


@dataclass(frozen=True)
class DopClfConfig:
    technology: str
    features: tuple[str, ...] = DOP_IMAGE_FEATURES
    c: float = 1.0
    seed: int = paths.SEED

    def as_dict(self) -> dict:
        return asdict(self)

    def component(self) -> str:
        return f"dop_classifier_{self.technology}"


def flight_targets(img: pd.DataFrame, targets: pd.DataFrame, technology: str) -> pd.DataFrame:
    """Image rows joined with the target y of `technology` at the flight month (NaN if not fixed)."""
    t = targets.loc[targets["technology"] == technology, ["site_id", "month", "y"]]
    return img.merge(t, left_on=["site_id", "flight_month"], right_on=["site_id", "month"], how="left").drop(
        columns="month")


def fit(img: pd.DataFrame, targets: pd.DataFrame, folds: pd.Series, cfg: DopClfConfig, fit_folds: Sequence[int]):
    """Logistic DOP classifier for one technology on flights of `fit_folds`, flight month up to DEV_END."""
    assert_no_test_fold(fit_folds, "DOP classifier fit")
    cols = assert_model_inputs(list(cfg.features), track="DOP")
    d = flight_targets(img, targets, cfg.technology)
    d = d[d["site_id"].map(folds).isin(list(fit_folds)) & (d["flight_month"] <= design.DEV_END) & d["y"].notna()]
    assert_no_test_fold(d["site_id"].map(folds), "DOP classifier fit")
    assert_dev_months(d["flight_month"], "DOP classifier fit")
    y = d["y"].astype(int).to_numpy()
    if len(np.unique(y)) < 2:
        return _Constant(float(y.mean()) if len(y) else 0.5)
    m = make_pipeline(StandardScaler(), LogisticRegression(C=cfg.c, max_iter=1000, random_state=cfg.seed))
    m.fit(d[cols].to_numpy(float), y)
    return m


class _Constant:
    def __init__(self, p: float):
        self.p = p

    def predict_proba(self, x):
        return np.column_stack([np.full(len(x), 1 - self.p), np.full(len(x), self.p)])


def predict(model, img: pd.DataFrame, cfg: DopClfConfig) -> np.ndarray:
    x = img[list(cfg.features)].to_numpy(float)
    x = np.nan_to_num(x, nan=0.0)
    return model.predict_proba(x)[:, 1]


def slot(img: pd.DataFrame, targets: pd.DataFrame, folds: pd.Series, cfgs: dict[str, DopClfConfig],
         fit_folds: Sequence[int], predict_sites: Sequence[str]) -> pd.DataFrame:
    """Slot rows (`SLOT_COLUMNS`) for `predict_sites` from classifiers fitted on `fit_folds`."""
    sites = set(predict_sites)
    if sites & set(folds[folds.isin(list(fit_folds))].index):
        raise LeakageError("DOP slot predicted for sites the classifier was fitted on")
    rows = img[img["site_id"].isin(sites)].copy()
    out = rows[["site_id", "flight_month"]].copy()
    for tech in design.TECHNOLOGIES:
        out[f"dop_p_{tech}"] = predict(fit(img, targets, folds, cfgs[tech], fit_folds), rows, cfgs[tech]) \
            if len(rows) else []
    return out.reset_index(drop=True)


def cross_fit_slot(img: pd.DataFrame, targets: pd.DataFrame, folds: pd.Series, cfgs: dict[str, DopClfConfig],
                   among: Sequence[int]) -> pd.DataFrame:
    """Every site in folds `among` gets its slot from classifiers fitted on the other folds of `among`."""
    parts = []
    for k in among:
        others = [f for f in among if f != k]
        if not others:
            continue
        parts.append(slot(img, targets, folds, cfgs, others, list(folds[folds == k].index)))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=list(SLOT_COLUMNS))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["build"])
    ap.parse_args(argv)
    df = build_image_table()
    print(json.dumps({"rows": len(df), "file": str(DOP_IMAGE_TABLE.relative_to(paths.REPO_ROOT))}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
