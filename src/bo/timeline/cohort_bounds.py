"""P7 (d) rerun: ``registry_mix`` and the joint (L_R, L_C) check with the cohort's real bounds.

Before H3 (plan Section 13, 2026-11-19, P7 (d), extended by the ``L_C under registry selection`` row of the
same day): the ``registry_mix`` scenario and the joint generator of ``bo.timeline.review_checks`` are rerun
with the empirical distribution of the lead bound v = T_x - S over the H3 cohort, and with the cohort's
discovered share (0 in Phase 4: every cohort site is registry-sampled). Bounds and counts only enter the
simulation; no site date is a model input, and no fold-0 metric is computed. Everything here is synthetic.

The cohort's S values are the author's labelled starts, the H3 population's pre-run proxy (the analysis
itself uses detected starts after the model freeze): the dated ``clear`` month, or the next visible event
when clearing is ``not_visible``, exactly the ``start_label`` mapping of the analysis plan (Section 13,
2026-11-19). Excluded as H3 excludes: ``registry_date_exposed``, ``coord_coarse``, co-located items,
starts before the series and items without a dated start. The primary cohort keeps S <= 2024-11
(A79: T_x minus 24 months, T_x = 2026-11, the export month). Brackets are not used: the bound input needs
one month per cohort site and takes the labeller's dated month.

The per-item bound values never leave this module in an output file; the CLI writes aggregate histograms
(counts per v) and the simulation tables.
"""

from __future__ import annotations

import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from bo import paths
from bo.labelling.schema import AFTER_SERIES, BEFORE_SERIES, NOT_VISIBLE, active_techs, month_index
from bo.timeline import npmle

T_X = month_index("2026-11")  # registry snapshot month (Gesamtdatenexport of 2026-11-16, docs/data_card_registry.md)
PRIMARY_MIN_V = 24  # A79: the primary cohort keeps S <= T_x - 24 months
SEED = paths.SEED
NPMLE_MU, NPMLE_SD = 3.0, 4.0  # as bo.timeline.simulate (A90); the generator truth of the check
P4_SEEDS = 20  # P4 (a): 20 seeds
P4_GRID = np.arange(-3, 10)  # the NPMLE grid of the diagnosis (results/timeline/simulation_diagnosis.md)
N_PRIMARY, N_4X = 2000, 8000  # P4 (b): mean sup error at 4n against n
MAX_ITER = 400_000
LC_MU, LC_SD = 6.0, 5.0  # A91: the joint generator truth
RHOS = (0.0, 0.5, 0.9)
LC_GRID = np.arange(math.ceil(stats.norm.ppf(0.05, LC_MU, LC_SD)),
                    math.floor(stats.norm.ppf(0.95, LC_MU, LC_SD)) + 1)
QT = "observed"  # bounds are labelled starts; the simulation itself is synthetic
OUT = paths.RESULTS / "timeline"


# --------------------------------------------------------------------------- the cohort's bounds

def start_index(row: pd.Series, tech: str) -> int | None:
    """The labelled start of `tech` in month index, or None when excluded.

    The dated ``clear`` month; the next visible event when clearing is ``not_visible`` (or after the series);
    None when the start lies before the series (left-censored, outside the H3 population) or no event of the
    technology is dated. Brackets are not used (module docstring).
    """
    clear = str(row.get(f"{tech}_clear_month", "") or "")
    if clear == BEFORE_SERIES:
        return None
    for event in ("clear", "struct", "complete"):
        m = str(row.get(f"{tech}_{event}_month", "") or "")
        if m == BEFORE_SERIES:
            return None
        if m and m not in (NOT_VISIBLE, AFTER_SERIES):
            return month_index(m)
    return None


def _eligible_bounds(lab: pd.DataFrame) -> pd.DataFrame:
    """Per-item bounds from the author's fold-0 label rows (already pass-2 preferred with pass-1 fallback).
    Applies the H2/H3 exclusions of the label mapping and returns one row per eligible item."""
    rows = []
    for _, r in lab.iterrows():
        act = active_techs(str(r["site_class"]), str(r["colocated"]))
        if len(act) != 1:
            continue  # negatives (no technology) and co-located items: outside the primary H2/H3 population
        tech = act[0]
        if bool(r["registry_date_exposed"]) or bool(r["coord_coarse"]):
            continue
        s = start_index(r, tech)
        if s is None:
            continue
        v = T_X - s
        if v < 0:
            raise ValueError(f"a labelled start lies after T_x (v = {v})")
        rows.append({"queue_id": str(r["site_id"]), "technology": tech, "v_months": int(v)})
    out = pd.DataFrame(rows)
    if not len(out):
        raise ValueError("no H3-eligible fold-0 item with a labelled start")
    out["cohort"] = np.where(out["v_months"] >= PRIMARY_MIN_V, "primary", "secondary")
    return out.sort_values("v_months").reset_index(drop=True)


def cohort_bounds(labels_dir: Path | None = None, split_file: Path | None = None) -> pd.DataFrame:
    """Per-item bound v = T_x - S over the H3-eligible fold-0 positives (internal; aggregates only leave the CLI).

    Reads the author's fold-0 labels exactly as the Phase 4 truth does: pass 2 where the DOP chip is usable,
    pass 1 otherwise, ``unsure`` dropped, ``registry_date_exposed`` and ``coord_coarse`` flagged; the flags and
    co-location then exclude an item as the H2/H3 mapping registers. One row per item with `queue_id`,
    `technology`, `v_months` and `cohort` ("primary" for v >= 24, "secondary" otherwise).
    """
    # deferred imports: bo.models imports bo.timeline, so a top-level import would be circular
    from bo.labelling.chipview import dop_usable
    from bo.models.label_sources import author_id
    from bo.models.targets import primary_labels
    from bo.timeline.splits import SPLIT_FILE

    labels_dir = labels_dir or paths.LABELS
    split = pd.read_parquet(split_file or SPLIT_FILE)
    fold0 = split.loc[split["fold"].astype(int) == 0, "queue_id"].astype(str)
    # Section 13, 2026-11-24: a pass-2 row on an unusable (blank or restricted) chip is ignored, so the item
    # falls back to its pass-1 answer; the unusable set is computed before the single label read
    unusable = frozenset(q for q in fold0 if not dop_usable(q))
    labels = primary_labels(
        labels_dir, author_id(labels_dir), track="B", label_pass="post_dop", missing_post_dop="use_pre_dop",
        unusable_dop=unusable,
    )
    lab = labels[labels["site_id"].astype(str).isin(set(fold0))].reset_index(drop=True)
    return _eligible_bounds(lab)


def bounds_histogram(bounds: pd.DataFrame) -> pd.DataFrame:
    """Counts per bound value and cohort. No site identity, no dates: the aggregate that may leave the module."""
    g = bounds.groupby(["v_months", "cohort"], as_index=False).size().rename(columns={"size": "n_items"})
    g["quantity_type"] = QT
    return g.sort_values("v_months").reset_index(drop=True)


# --------------------------------------------------------------------------- univariate registry_mix

def registry_mix_sample(rng: np.random.Generator, n: int, bound_values: np.ndarray,
                        discovered_share: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """``registry_mix`` (A90) with v drawn from the cohort's empirical bounds instead of U(0, 16).

    Registry-sampled sites (share 1 - discovered_share) enter only if x <= v (right truncation) and give the
    month interval clipped at v; discovered sites are not truncated and are right-censored at v when x > v.
    As in ``bo.timeline.simulate._registry_mix_sample``, x and v are drawn fresh per attempt and rejected
    pairs never enter the sample.
    """
    lo = np.empty(n)
    hi = np.empty(n)
    tl = np.full(n, -np.inf)
    th = np.empty(n)
    k = 0
    while k < n:
        x = rng.normal(NPMLE_MU, NPMLE_SD)
        vv = float(rng.choice(bound_values))
        discovered = rng.random() < discovered_share
        if not discovered and x > vv:
            continue
        a, b = math.ceil(x) - 1.0, float(math.ceil(x))
        if x > vv:
            a, b = vv, np.inf
        else:
            b = min(b, vv)
        lo[k], hi[k] = a, b
        th[k] = np.inf if discovered else vv
        k += 1
    return lo, hi, tl, th


def _cdf_err(fit: npmle.Npmle, mu: float, sd: float, grid: np.ndarray) -> np.ndarray:
    est = np.array([np.mean(fit.cdf_bounds(t)) for t in grid])
    return est - stats.norm.cdf(grid, mu, sd)


def _mix_job(job) -> dict:
    cohort, k, n, seed, bound_values, discovered_share = job
    rng = np.random.default_rng([seed, 41, n, k])
    lo, hi, tl, th = registry_mix_sample(rng, n, bound_values, discovered_share)
    fit = npmle.fit(lo, hi, tl, th, max_iter=MAX_ITER, method="squarem")
    err = _cdf_err(fit, NPMLE_MU, NPMLE_SD, P4_GRID)
    return {"cohort": cohort, "seed": k, "n": n, "discovered_share": discovered_share,
            "converged": fit.converged, "n_iter": fit.n_iter, "median_hat": fit.quantile(0.5),
            "sup_abs_err": float(np.abs(err).max()),
            **{f"err_t{t}": float(e) for t, e in zip(P4_GRID, err, strict=True)}}


def p4_summary(per: pd.DataFrame) -> pd.DataFrame:
    """P4 (a) bias rule per configuration: |mean error| beyond max(3 MC SE, 0.005) fails a grid point; P4 (b):
    the mean sup error at 4n at most 0.6 times the one at n, evaluated per cohort."""
    rows = []
    errc = [c for c in per.columns if c.startswith("err_t")]
    for (cohort, share, nn), g in per.groupby(["cohort", "discovered_share", "n"], sort=False):
        mean = g[errc].mean()
        se = g[errc].std(ddof=1) / math.sqrt(len(g))
        worst = mean.abs().idxmax()
        rows.append({
            "cohort": cohort, "discovered_share": share, "n": nn, "n_seeds": len(g),
            "n_converged": int(g["converged"].sum()),
            "sup_abs_err_mean": float(g["sup_abs_err"].mean()),
            "sup_abs_err_mc_se": float(g["sup_abs_err"].std(ddof=1) / math.sqrt(len(g))),
            "bias_max_abs_grid_t": int(worst.removeprefix("err_t")),
            "bias_at_worst": float(mean[worst]), "mc_se_at_worst": float(se[worst]),
            "bias_over_se_at_worst": float(mean[worst] / se[worst]) if se[worst] > 0 else float("nan"),
            "n_grid_points_failing_p4a": int((mean.abs() > np.maximum(3 * se, 0.005)).sum()),
        })
    summ = pd.DataFrame(rows)
    p4b = []
    for (cohort, share), g in summ.groupby(["cohort", "discovered_share"], sort=False):
        s_n = g.loc[g["n"] == N_PRIMARY, "sup_abs_err_mean"]
        s_4n = g.loc[g["n"] == N_4X, "sup_abs_err_mean"]
        p4b.append({"cohort": cohort, "discovered_share": share,
                    "sup_mean_at_n": float(s_n.iloc[0]) if len(s_n) else float("nan"),
                    "sup_mean_at_4n": float(s_4n.iloc[0]) if len(s_4n) else float("nan"),
                    "ratio_4n_over_n": float(s_4n.iloc[0] / s_n.iloc[0]) if len(s_n) and len(s_4n) else float("nan"),
                    "p4b_pass_4n_le_0p6_times_n": bool(len(s_n) and len(s_4n) and s_4n.iloc[0] <= 0.6 * s_n.iloc[0])})
    return summ.merge(pd.DataFrame(p4b), on=["cohort", "discovered_share"], how="left")


# --------------------------------------------------------------------------- joint (L_R, L_C), A91

def joint_sample(rng: np.random.Generator, n: int, rho: float, bound_values: np.ndarray,
                 discovered_share: float) -> dict[str, np.ndarray]:
    """The A91 joint generator with the cohort's empirical bounds: selection acts on L_R only (R <= T_x),
    L_C is right-censored at v for registry sites not commissioned by T_x."""
    cols = {k: [] for k in ("r_lo", "r_hi", "c_lo", "c_hi", "r_trunc", "discovered")}
    while len(cols["r_lo"]) < n:
        z1, z2 = rng.standard_normal(2)
        x_r = NPMLE_MU + NPMLE_SD * z1
        x_c = LC_MU + LC_SD * (rho * z1 + math.sqrt(1 - rho * rho) * z2)
        v = float(rng.choice(bound_values))
        disc = bool(rng.random() < discovered_share)
        if not disc and x_r > v:
            continue  # started, not registered by T_x: never enters the registry sample
        r = (v, math.inf) if x_r > v else (math.ceil(x_r) - 1.0, min(float(math.ceil(x_r)), v))
        c = (v, math.inf) if x_c > v else (math.ceil(x_c) - 1.0, min(float(math.ceil(x_c)), v))
        cols["r_lo"].append(r[0]); cols["r_hi"].append(r[1])
        cols["c_lo"].append(c[0]); cols["c_hi"].append(c[1])
        cols["r_trunc"].append(math.inf if disc else v)
        cols["discovered"].append(disc)
    return {k: np.array(v) for k, v in cols.items()}


def _joint_job(job) -> list[dict]:
    cohort, rho, k, n, seed, bound_values, discovered_share = job
    rng = np.random.default_rng([seed, 42, round(rho * 100), n, k])
    d = joint_sample(rng, n, rho, bound_values, discovered_share)
    out = []
    naive = npmle.fit(d["c_lo"], d["c_hi"], max_iter=MAX_ITER, method="squarem")
    joint = npmle.fit_bivariate(d["r_lo"], d["r_hi"], d["c_lo"], d["c_hi"], trunc_hi1=d["r_trunc"],
                                max_iter=MAX_ITER, method="squarem")
    lr_1d = npmle.fit(d["r_lo"], d["r_hi"], None, d["r_trunc"], max_iter=MAX_ITER, method="squarem")
    for name, f, conv in (("naive_ignores_selection", naive, naive.converged),
                          ("joint_bivariate", joint.marginal(1), joint.converged)):
        err = _cdf_err(f, LC_MU, LC_SD, LC_GRID)
        out.append({"cohort": cohort, "rho": rho, "seed": k, "n": n, "lead": "L_C", "estimator": name,
                    "converged": conv, "median_hat": f.quantile(0.5),
                    "sup_abs_err": float(np.abs(err).max()),
                    "share_registry": float(1 - d["discovered"].mean()),
                    **{f"err_t{t}": float(e) for t, e in zip(LC_GRID, err, strict=True)}})
    for name, f, conv in (("univariate_truncation_aware", lr_1d, lr_1d.converged),
                          ("joint_bivariate", joint.marginal(0), joint.converged)):
        err = _cdf_err(f, NPMLE_MU, NPMLE_SD, P4_GRID)
        out.append({"cohort": cohort, "rho": rho, "seed": k, "n": n, "lead": "L_R", "estimator": name,
                    "converged": conv, "median_hat": f.quantile(0.5),
                    "sup_abs_err": float(np.abs(err).max()),
                    "share_registry": float(1 - d["discovered"].mean()),
                    **{f"err_t{t}": float(e) for t, e in zip(P4_GRID, err, strict=True)}})
    return out


def joint_summary(per: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (cohort, rho, lead, est), g in per.groupby(["cohort", "rho", "lead", "estimator"], sort=False):
        errc = sorted((c for c in g.columns if c.startswith("err_t") and g[c].notna().all()),
                      key=lambda c: int(c.removeprefix("err_t")))
        mean = g[errc].mean()
        se = g[errc].std(ddof=1) / math.sqrt(len(g))
        worst = mean.abs().idxmax()
        rows.append({
            "cohort": cohort, "rho": rho, "lead": lead, "estimator": est, "n": int(g["n"].iloc[0]),
            "n_seeds": len(g), "n_converged": int(g["converged"].sum()),
            "grid": f"{errc[0][5:]}..{errc[-1][5:]}", "worst_grid_t": int(worst.removeprefix("err_t")),
            "bias_at_worst": float(mean[worst]), "mc_se_at_worst": float(se[worst]),
            "bias_over_se_at_worst": float(mean[worst] / se[worst]) if se[worst] > 0 else float("nan"),
            "n_grid_points_failing_p4a": int((mean.abs() > np.maximum(3 * se, 0.005)).sum()),
            "sup_abs_err_mean": float(g["sup_abs_err"].mean()),
        })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="P7 (d): registry_mix and the joint check with the cohort's real bounds")
    ap.add_argument("--seeds", type=int, default=P4_SEEDS)
    ap.add_argument("--n", type=int, default=N_PRIMARY)
    ap.add_argument("--quick", action="store_true", help="small smoke run (2 seeds, n = 200)")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)
    seeds, n = (2, 200) if args.quick else (args.seeds, args.n)

    bounds = cohort_bounds()
    hist = bounds_histogram(bounds)
    OUT.mkdir(parents=True, exist_ok=True)
    hist.to_csv(OUT / "cohort_bounds_fold0.csv", index=False)
    print(hist.to_string(index=False))

    discovered_share = 0.0  # every Phase 4 cohort site is registry-sampled; the 0.3 stress stays in review_checks
    jobs, joint_jobs = [], []
    for cohort in ("primary", "all_eligible"):
        vals = bounds.loc[bounds["v_months"] >= PRIMARY_MIN_V, "v_months"].to_numpy() if cohort == "primary" \
            else bounds["v_months"].to_numpy()
        if not len(vals):
            print(f"cohort {cohort}: no eligible bound; skipped")
            continue
        jobs += [(cohort, k, nn, SEED, vals, discovered_share)
                 for nn in ({n, N_4X} if not args.quick else {n}) for k in range(seeds)]
        joint_jobs += [(cohort, rho, k, n, SEED, vals, discovered_share)
                       for rho in RHOS for k in range(seeds)]
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        mix_per = pd.DataFrame(list(ex.map(_mix_job, jobs)))
        joint_per = pd.DataFrame([r for part in ex.map(_joint_job, joint_jobs) for r in part])
    mix_summ = p4_summary(mix_per)
    joint_summ = joint_summary(joint_per)
    for df, name in ((mix_per, "diag_registry_mix_real_bounds"), (mix_summ, "diag_registry_mix_real_bounds_summary"),
                     (joint_per, "review_lc_selection_real_bounds"),
                     (joint_summ, "review_lc_selection_real_bounds_summary")):
        df.to_csv(OUT / f"{name}.csv", index=False)
    print(mix_summ.to_string(index=False))
    print(joint_summ.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
