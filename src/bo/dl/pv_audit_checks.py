"""PV track audit follow-ups in repository code (reviews pv-leakage-audit M2, M3, I2; pv-dv1 m1, m4; dl-pv-closure).

Development folds 1 to 4 only. Every stage that reads PV data starts with `bo.dl.pv.check_freeze(require_manifest=True)`
and reads through the frozen `bo.dl.pv` loaders (`load_arrays`, `load_folds`, `frozen_targets`, `load_parts`), which
refuse fold-0 rows. `bo.dl.pv` and every frozen file stay unchanged; nothing here reads a registry date, and no new
model input is defined: the site-context check reuses the D5 yearly features (`bo.dl.train.gb_features`, allow-listed)
and the D8r gradient boosting (`bo.dl.d8r.make_gbp`, first grid entry).

CLI:
    uv run python -m bo.dl.pv_audit_checks scl           # results/dl/pv_audit_scl_by_category.csv (audit M2)
    uv run python -m bo.dl.pv_audit_checks integrity     # results/dl/pv_parts_integrity.csv (audit M3)
    uv run python -m bo.dl.pv_audit_checks stopfreeze    # results/dl/pv_stop_outputs_freeze.json (pv-dv1 m1 item 4)
    uv run python -m bo.dl.pv_audit_checks sitecontext   # results/dl/pv_site_context_auc.csv (audit I2)

SCL scope: the chip shards of the pool and PV1 fetches keep only a per-pixel validity mask (SCL 4/5/6), so the SCL
class of a rejected pixel is not stored for them. The queue chip stores keep three per-pixel clear counts per month
(SCL 4/5/6; the alternative rule SCL 2/4/5/6/7; Cloud Score+ cs_cdf >= 0.60), from which two class proxies follow
(queue rows only). A per-class SCL histogram for pool and PV1 rows would need a new Earth Engine fetch.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess

import numpy as np
import pandas as pd

from bo import paths
from bo.dl import pv
from bo.models.guards import LeakageError

OUT_DIR = paths.RESULTS / "dl"
SCL_FILE = OUT_DIR / "pv_audit_scl_by_category.csv"
INTEGRITY_FILE = OUT_DIR / "pv_parts_integrity.csv"
STOP_FREEZE_FILE = OUT_DIR / "pv_stop_outputs_freeze.json"
SITE_CONTEXT_FILE = OUT_DIR / "pv_site_context_auc.csv"

STOP_COMMIT = "efdb95e"
STOP_OUTPUTS = ("results/dl/pv_meta.json", "results/dl/pv_taskB_lead.csv", "results/dl/pv_primary_readings.csv")

PART_COLUMNS = ("pv_id", "fold", "source", "task_a", "arm", "seed_r", "p_pv")
MONTHLY_ARMS = ("sc", "pt")
CONTROL_FILES = ("manifest.json", "plan_freeze.json", "manifest_freeze.json", "taskb_freeze.json")
N_BOOT = 2000
MIN_CELL_BOOT = 10  # sites; below this a cell carries a point value only
MIN_BLOCKS_BOOT = 5

QT_QC = ("observed (imagery quality statistics: chip validity masks and Sentinel-2 SCL / Cloud Score+ clear counts); "
         "not a model output; development folds 1 to 4")
QT_DET = ("detected (model output from imagery); exploratory check after the PV stop, development folds 1 to 4, "
          "fold 0 never loaded")


def sha256_file(p) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def subcategory(category: str, neg_group: str, target: float) -> str:
    """Negative category without the source prefix (car_park, quarry, ...); positives and other groups keep a group
    name. Evaluation stratifier only."""
    if target == 1:
        return "pv_positive"
    if neg_group == pv.NEG_LOOKALIKE:
        c = str(category)
        for pre in ("N_lookalike|", "hard_negative|", "osm_"):
            if c.startswith(pre):
                return c[len(pre):]
        return c
    return str(neg_group)


def dev_base() -> pd.DataFrame:
    """Fold table joined to the frozen targets, manifest sites, development folds only (as `pv_dev.build_base`)."""
    from bo.dl.pv_dev import build_base

    pv.check_freeze(require_manifest=True)
    ids = json.loads(pv.MANIFEST.read_text())["pv_ids"]
    base = build_base(pv.load_folds(), pv.frozen_targets(), ids)
    base["subcategory"] = [subcategory(c, g, t) for c, g, t in zip(base.category, base.neg_group, base.target)]
    return base


# ------------------------------------------------------------------------------------------- SCL (M2)


def queue_scl_proxies(queue_ids, store: str | None = None) -> pd.DataFrame:
    """Per queue site over the 32 px centre crop and the series months: pixel-month sums of the three clear counts.

    scl27_share = (n_alt - n_456) / n_alt: share of alternative-rule clear pixel-days that are SCL 2 or 7 (dark or
    unclassified) rather than 4/5/6. csp_not_scl456_share = sum(max(n_csp - n_456, 0)) / n_csp: lower bound on the share
    of Cloud Score+ clear pixel-days that the SCL 4/5/6 rule rejects (bright surfaces classed as cloud, snow or other).
    bright_flag_month_share: months whose store flag s2_flag_bright is set."""
    import xarray as xr

    from bo.dl.data import CacheConfig, center_crop

    cfg = CacheConfig()
    root = paths.CHIPS / (store or cfg.store)
    rows = []
    for q in queue_ids:
        with xr.open_zarr(root / f"{q}.zarr") as ds:
            ds = ds.sel(month=slice(cfg.start, cfg.end))
            c = {v: center_crop(ds[v].values.astype(np.float64), cfg.crop)
                 for v in ("s2_clear_count", "s2_clear_count_alt", "s2_clear_count_csp060")}
            bright = ds["s2_flag_bright"].values.astype(bool)
        n456, nalt, ncsp = (float(c[v].sum()) for v in c)
        rows.append({"pv_id": q, "n456": n456, "nalt": nalt, "ncsp": ncsp,
                     "scl27_share": (nalt - n456) / nalt if nalt > 0 else np.nan,
                     "csp_not_scl456_share": float(np.maximum(c["s2_clear_count_csp060"] - c["s2_clear_count"], 0)
                                                   .sum()) / ncsp if ncsp > 0 else np.nan,
                     "bright_flag_month_share": float(bright.mean()) if bright.size else np.nan})
    return pd.DataFrame(rows)


def block_boot_mean(v: np.ndarray, blocks: np.ndarray, n_boot: int = N_BOOT, seed: int = paths.SEED):
    """Percentile 95 % interval of the mean, resampling 50 km blocks with replacement."""
    ok = np.isfinite(v)
    v, blocks = v[ok], blocks[ok]
    ub = np.unique(blocks)
    if len(v) < MIN_CELL_BOOT or len(ub) < MIN_BLOCKS_BOOT:
        return np.nan, np.nan
    idx = [np.flatnonzero(blocks == u) for u in ub]
    rng = np.random.default_rng(seed)
    draws = [v[np.concatenate([idx[j] for j in rng.integers(len(ub), size=len(ub))])].mean() for _ in range(n_boot)]
    return float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


MASK_METRICS = ("s2_partial_month_share", "s2_full_months", "s2_valid_months", "s2_mean_valid_frac",
                "s2_centre_minus_chip", "s1_partial_month_share")
SCL_METRICS = ("scl27_share", "csp_not_scl456_share", "bright_flag_month_share")


def scl_table(site: pd.DataFrame) -> pd.DataFrame:
    """Per (source, group, subcategory) cell plus source-pooled cells: n sites, n blocks, mean of every metric and a
    block bootstrap interval of the mean partial-month share and of the SCL proxies."""
    pv.assert_dev_only(site)
    site = site[site.target.notna()].copy()
    site["group"] = np.where(site.target.eq(1), "positive", site.neg_group)
    out = []
    frames = (("by_source", site), ("all_sources", site.assign(source="all")),
              ("all_sources_group", site.assign(source="all", subcategory="all")))
    for src_label, frame in frames:
        for key, g in frame.groupby(["source", "group", "subcategory"], dropna=False):
            row = {"pooling": src_label, "source": key[0], "group": key[1], "subcategory": key[2],
                   "n_sites": len(g), "n_blocks": g.block_id.nunique()}
            b = g.block_id.to_numpy()
            for m in MASK_METRICS + SCL_METRICS:
                v = g[m].to_numpy(float) if m in g else np.full(len(g), np.nan)
                row[f"{m}_n"] = int(np.isfinite(v).sum())
                row[f"{m}_mean"] = float(np.nanmean(v)) if np.isfinite(v).any() else np.nan
            for m in ("s2_partial_month_share", *SCL_METRICS):
                v = g[m].to_numpy(float) if m in g else np.full(len(g), np.nan)
                row[f"{m}_lo"], row[f"{m}_hi"] = block_boot_mean(v, b)
            out.append(row)
    t = pd.DataFrame(out)
    t["interval_method"] = (f"percentile 95 % block bootstrap of the mean (50 km blocks, B = {N_BOOT}, seed "
                            f"bo.paths.SEED); point only below {MIN_CELL_BOOT} sites or {MIN_BLOCKS_BOOT} blocks")
    t["scl_scope"] = ("SCL proxies from queue chip stores only (pool and PV1 shards keep the SCL 4/5/6 mask only); "
                      "mask metrics over all rows; s2_partial_month_share = months with some but not all S2 pixels "
                      "valid over all series months")
    t["quantity_type"] = QT_QC
    return t


def run_scl() -> pd.DataFrame:
    from bo.dl.shortcut import mask_features

    base = dev_base()
    x, mask, table, months = pv.load_arrays()
    pv.assert_dev_only(table)
    del x
    mf = mask_features(mask, months)
    del mask
    mf.insert(0, "pv_id", table.pv_id.to_numpy())
    site = base.merge(mf, on="pv_id", how="inner", validate="1:1")
    q = site.loc[site.source.eq("queue"), "pv_id"].tolist()
    site = site.merge(queue_scl_proxies(q), on="pv_id", how="left", validate="1:1")
    t = scl_table(site)
    t.to_csv(SCL_FILE, index=False)
    return t


# ------------------------------------------------------------------------------------- integrity (M3)


def expected_seeds(arm: str) -> tuple[int, ...]:
    return pv.SEEDS_PT if arm == "pt" else pv.SEEDS_R


def check_part(arm: str, r: int, k: int, base: pd.DataFrame) -> dict:
    """One part: presence, SHA-256 of its files, schema and fold checks (the M3 items re-checked from the files)."""
    name = pv.part_name(arm, r, k)
    csv_p, js_p, mo_p = pv.PARTS / f"{name}.csv", pv.PARTS / f"{name}.json", pv.PARTS / f"{name}_monthly.npz"
    row = {"level": "part", "arm": arm, "seed_r": r, "split": k, "csv_present": csv_p.exists(),
           "json_present": js_p.exists(), "monthly_expected": arm in MONTHLY_ARMS, "monthly_present": mo_p.exists()}
    row["csv_sha256"] = sha256_file(csv_p) if csv_p.exists() else ""
    row["json_sha256"] = sha256_file(js_p) if js_p.exists() else ""
    row["monthly_sha256"] = sha256_file(mo_p) if mo_p.exists() else ""
    if not csv_p.exists():
        row["ok"] = False
        return row
    d = pd.read_csv(csv_p)
    fold_of = base.set_index("pv_id")["fold"]
    row["schema_ok"] = (tuple(d.columns) == PART_COLUMNS and pd.api.types.is_integer_dtype(d["fold"])
                        and pd.api.types.is_float_dtype(d["p_pv"]) and bool(d["p_pv"].between(0, 1).all())
                        and bool((d["arm"] == arm).all()) and bool((d["seed_r"] == r).all()))
    row["n_rows"] = len(d)
    row["n_dup_pv_id"] = int(d["pv_id"].duplicated().sum())
    row["n_fold_ne_split"] = int((d["fold"] != k).sum())
    row["n_not_dev_base"] = int((~d["pv_id"].isin(fold_of.index)).sum())
    known = d[d["pv_id"].isin(fold_of.index)]
    row["n_fold_ne_fold_table"] = int((known["fold"].to_numpy() != fold_of.loc[known["pv_id"]].to_numpy()).sum())
    row["n_fold_table_sites_missing"] = int((~fold_of[fold_of == k].index.isin(d["pv_id"])).sum())
    info = json.loads(js_p.read_text()) if js_p.exists() else {}
    row["json_ids_ok"] = (int(info.get("fold", -1)) == k and int(info.get("seed_r", -1)) == r
                          and info.get("arm", arm) == arm)
    if "n_scored" in info:
        row["json_n_scored_ok"] = int(info["n_scored"]) == len(d)
    if arm in pv.GB_ARMS:
        tun = info.get("tuning", [])
        row["n_tuning_records"] = len(tun)
        row["n_tuning_outer_fold_ne_split"] = int(sum(int(t.get("outer_fold", -1)) != k for t in tun))
    if row["monthly_expected"] and mo_p.exists():
        with np.load(mo_p) as z:
            row["monthly_ids_match"] = bool(np.array_equal(z["pv_id"].astype(str), d["pv_id"].astype(str).to_numpy()))
    checks = [row["json_present"], row["schema_ok"], row["n_dup_pv_id"] == 0, row["n_fold_ne_split"] == 0,
              row["n_not_dev_base"] == 0, row["n_fold_ne_fold_table"] == 0, row["n_fold_table_sites_missing"] == 0,
              row["json_ids_ok"], row.get("json_n_scored_ok", True), row.get("n_tuning_outer_fold_ne_split", 0) == 0,
              (not row["monthly_expected"]) or (row["monthly_present"] and row.get("monthly_ids_match", False))]
    row["ok"] = bool(all(checks))
    return row


def integrity_table() -> pd.DataFrame:
    base = dev_base()
    rows = []
    for arm in pv.ARMS:
        for r in expected_seeds(arm):
            for k in pv.DEV_FOLDS:
                rows.append(check_part(arm, r, k, base))
        d = pv.load_parts(arm)  # the frozen loader: fold guard and duplicate check within a run
        for r, g in d.groupby("seed_r"):
            dev_ids = set(base.pv_id)
            rows.append({"level": "run", "arm": arm, "seed_r": int(r), "n_rows": len(g),
                         "n_dup_pv_id": int(g.pv_id.duplicated().sum()),
                         "n_not_dev_base": int((~g.pv_id.isin(dev_ids)).sum()),
                         "n_fold_table_sites_missing": len(dev_ids - set(g.pv_id)),
                         "ok": bool(not g.pv_id.duplicated().any() and set(g.pv_id) == dev_ids)})
        extra = sorted({int(s) for s in d.seed_r.unique()} - set(expected_seeds(arm)))
        if extra:
            rows.append({"level": "run", "arm": arm, "seed_r": extra[0], "ok": False,
                         "note": f"unexpected seeds {extra}"})
    for f in CONTROL_FILES:
        p = pv.PARTS / f
        rows.append({"level": "control", "arm": f, "csv_present": p.exists(),
                     "csv_sha256": sha256_file(p) if p.exists() else "", "ok": p.exists()})
    t = pd.DataFrame(rows)
    t["note"] = t.get("note", pd.Series(index=t.index, dtype=object)).fillna("")
    t["population"] = "manifest sites of development folds 1 to 4; parts under data/processed/dl/pv_parts"
    t["quantity_type"] = "observed (file integrity of model output parts); no metric"
    return t


def run_integrity() -> pd.DataFrame:
    t = integrity_table()
    t.to_csv(INTEGRITY_FILE, index=False)
    if not t["ok"].all():
        raise LeakageError(f"PV parts integrity: {int((~t['ok']).sum())} failing rows, see {INTEGRITY_FILE.name}")
    return t


# -------------------------------------------------------------------------------- stop-output freeze (m5)


def git_sha256(commit: str, rel: str) -> str:
    b = subprocess.run(["git", "show", f"{commit}:{rel}"], cwd=paths.REPO_ROOT, capture_output=True, check=True).stdout
    return hashlib.sha256(b).hexdigest()


def stop_freeze(commit: str = STOP_COMMIT, files=STOP_OUTPUTS) -> dict:
    """SHA-256 of the PV stop outputs now and at `commit`; raises if they differ (file times are not provenance)."""
    full = subprocess.run(["git", "rev-parse", commit], cwd=paths.REPO_ROOT, capture_output=True, check=True,
                          text=True).stdout.strip()
    recs = []
    for rel in files:
        now, then = sha256_file(paths.REPO_ROOT / rel), git_sha256(commit, rel)
        recs.append({"path": rel, "sha256": now, "sha256_at_commit": then, "equal": now == then})
    rec = {"purpose": "hash record of the PV stop outputs (review pv-dv1 m1 item 4, dl-pv-closure m5); file mtimes "
                      "were reset by a bulk copy, so the commit is the provenance",
           "commit": commit, "commit_full": full, "files": recs, "all_equal": all(r["equal"] for r in recs),
           "quantity_type": "observed (file hashes); no metric"}
    return rec


def run_stop_freeze() -> dict:
    rec = stop_freeze()
    STOP_FREEZE_FILE.write_text(json.dumps(rec, indent=1) + "\n")
    if not rec["all_equal"]:
        raise ValueError("PV stop outputs differ from the committed versions")
    return rec


# ------------------------------------------------------------------------------ site context (I2, m13)


def block_boot_auc(y: np.ndarray, p: np.ndarray, blocks: np.ndarray, n_boot: int = N_BOOT, seed: int = paths.SEED):
    """Percentile 95 % interval of ROC AUC over 50 km blocks drawn with replacement (`rng.choice`, as the audit);
    replicates with one class only are skipped and counted."""
    from sklearn.metrics import roc_auc_score

    rng = np.random.default_rng(seed)
    ub = np.unique(blocks)
    idx = {u: np.flatnonzero(blocks == u) for u in ub}
    v, dropped = [], 0
    for _ in range(n_boot):
        j = np.concatenate([idx[u] for u in rng.choice(ub, len(ub))])
        if len(set(y[j])) == 2:
            v.append(roc_auc_score(y[j], p[j]))
        else:
            dropped += 1
    lo, hi = np.quantile(v, [0.025, 0.975])
    return float(lo), float(hi), dropped


def lofo_scores(feats: pd.DataFrame, y: np.ndarray, folds: np.ndarray, rows: np.ndarray, seed: int) -> np.ndarray:
    """Leave-one-development-fold-out P(PV): fit on `rows` outside fold k, score `rows` inside it."""
    from bo.dl.d8r import grid, make_gbp

    pv.assert_splits_dev(np.unique(folds[rows]))
    p = np.full(len(y), np.nan)
    for k in pv.DEV_FOLDS:
        tr, te = rows[folds[rows] != k], rows[folds[rows] == k]
        if not len(te):
            continue
        if (folds[tr] == k).any():
            raise LeakageError("site context: a training row in the held-out fold")
        p[te] = make_gbp(grid()[0], seed).fit(feats.iloc[tr], y[tr]).predict_proba(feats.iloc[te])[:, 1]
    return p


def site_context_table(F: pd.DataFrame, feats: pd.DataFrame, seed: int = paths.SEED + 20,
                       n_boot: int = N_BOOT) -> pd.DataFrame:
    """The audit's I2 check: 2017-only features, LOFO gradient boosting, AUC of late queue positives (ai_v3 first
    structures after 2017, so nothing is built in 2017) against confuser negatives; random-land control; all primary
    rows. `F` rows align with `feats` rows; F carries target, neg_group, source, fold, block_id, struct_a."""
    from sklearn.metrics import average_precision_score, roc_auc_score

    pv.assert_dev_only(F)
    y = F.target.fillna(-1).astype(int).to_numpy()
    folds = F.fold.astype(int).to_numpy()
    blocks = F.block_id.to_numpy()
    pos, late = F.target.eq(1), F.target.eq(1) & (F.struct_a > 2018 * 12)
    conf = F.target.eq(0) & F.neg_group.isin(pv.CONFUSER_GROUPS)
    rnd = F.target.eq(0) & F.neg_group.eq(pv.NEG_RANDOM)
    prim = np.flatnonzero((pos | conf).to_numpy())
    p_prim = lofo_scores(feats, y, folds, prim, seed)
    rows_r = np.flatnonzero((pos | rnd).to_numpy())
    p_rnd = lofo_scores(feats, y, folds, rows_r, seed)
    cells = [
        ("late_queue_positives_vs_confusers", "primary (positives plus confuser negatives)", p_prim,
         np.flatnonzero((late | conf).to_numpy())),
        ("late_queue_positives_vs_random_land", "positives plus random-land negatives", p_rnd,
         np.flatnonzero((late | rnd).to_numpy())),
        ("all_primary_rows", "primary (positives plus confuser negatives)", p_prim, prim),
    ]
    out = []
    for name, fit_pop, p, sel in cells:
        yy, pp, bb = y[sel], p[sel], blocks[sel]
        lo, hi, dropped = block_boot_auc(yy, pp, bb, n_boot)
        out.append({"cell": name, "fit_population": fit_pop, "n": len(sel), "n_pos": int((yy == 1).sum()),
                    "n_neg": int((yy == 0).sum()), "n_blocks": len(np.unique(bb)),
                    "n_pos_blocks": len(np.unique(bb[yy == 1])), "auc": float(roc_auc_score(yy, pp)),
                    "ap": float(average_precision_score(yy, pp)), "positive_share": float((yy == 1).mean()),
                    "auc_block_lo": lo, "auc_block_hi": hi, "n_boot": n_boot, "boot_dropped_one_class": dropped})
    t = pd.DataFrame(out)
    t["features"] = f"{feats.shape[1]} D5 yearly features of 2017 only (bo.dl.train.gb_features, columns *_2017)"
    t["model"] = "bo.dl.d8r.make_gbp(grid()[0], SEED + 20), leave one development fold out"
    t["late_rule"] = "ai_v3 image-label first-structure bracket start a > 2018 * 12 (pv_taskb_targets; no registry date)"
    t["interval_method"] = ("percentile 95 % block bootstrap of AUC (50 km blocks with replacement, rng.choice, "
                            "seed bo.paths.SEED); one-class replicates skipped")
    t["source"] = "docs/reviews/pv-leakage-audit.md I2 (audit scratch scripts a10 to a12), moved into the repository"
    t["quantity_type"] = QT_DET
    return t


def run_site_context() -> pd.DataFrame:
    from bo.dl.train import gb_features

    base = dev_base()
    x, mask, table, months = pv.load_arrays()
    pv.assert_dev_only(table)
    gf = gb_features(x, mask, months)
    del x, mask
    gf.insert(0, "pv_id", table.pv_id.to_numpy())
    F = base.merge(gf, on="pv_id", validate="1:1").reset_index(drop=True)
    tb = pd.read_parquet(pv.TASKB_TARGETS_FILE)
    if any("date" in c.lower() for c in tb.columns):
        raise ValueError("Task B target table holds a date column")
    F["struct_a"] = F.pv_id.map(tb[tb.event == "struct"].set_index("pv_id").a)
    cols = [c for c in gf.columns if c.endswith("_2017")]
    t = site_context_table(F, F[cols])
    t.to_csv(SITE_CONTEXT_FILE, index=False)
    return t


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["scl", "integrity", "stopfreeze", "sitecontext"])
    a = ap.parse_args(argv)
    pd.set_option("display.width", 200)
    if a.cmd == "scl":
        print(run_scl().to_string())
    elif a.cmd == "integrity":
        t = run_integrity()
        print(t.groupby("level")["ok"].agg(["size", "sum"]))
    elif a.cmd == "stopfreeze":
        print(json.dumps(run_stop_freeze(), indent=1))
    else:
        print(run_site_context().drop(columns=["features", "model", "late_rule", "interval_method", "source",
                                               "quantity_type"]).to_string())


if __name__ == "__main__":
    main()
