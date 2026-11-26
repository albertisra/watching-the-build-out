"""Checks for review phase-4-prep M1 and M2 (2026-11-19). Synthetic data only; no label, chip or registry
file is read.

M1 (P1 tolerance). ``p1_paired`` compares the HMM (supervised MAP, 200 training series, forward-backward
marginals, as in ``simulation_checks.csv``) with the Bayes-optimal posterior median of the true generator on
the **same** test series, so the gap has a paired Monte Carlo SE. Two replications:

* ``registered``: the streams of ``simulation_checks.csv`` (200 test series); reproduces 0.790 against 0.885.
* ``fresh``: new streams (keys 21 and 22), 2,000 test series per scenario, HMM again trained on 200 series.
  These series were never used to choose the 0.10 tolerance.

Paired SE of the gap d = share_Bayes - share_HMM: sqrt((p10 + p01 - d^2) / n), with p10 the share where only
Bayes succeeds and p01 the share where only the HMM succeeds. One-sided 95 % upper bound d + 1.645 SE.

M2 (L_C under registry selection). ``lc_selection`` extends the ``registry_mix`` design of
``simulate._registry_mix_sample`` to a joint (L_R, L_C) generator: (L_R, L_C) bivariate normal with
L_R ~ N(3, 4^2) (as ``registry_mix``), L_C ~ N(6, 5^2), correlation rho in {0, 0.5, 0.9}; bound
v = T_x - S ~ U{0, ..., 16} months (integer, because S and T_x are month indices); 30 % imagery-discovered
sites (not truncated; each lead right-censored at v if above it); registry-sampled sites enter only if
L_R <= v and their L_C is right-censored at v if above it. Month intervals (ceil(x) - 1, ceil(x)].
Estimators of F_C:

* ``naive_pc7c``: the P7(c) rule, a univariate NPMLE of the L_C intervals with no truncation;
* ``joint``: the L_C margin of the bivariate NPMLE with truncation L_R <= v on the L_R axis
  (`bo.timeline.npmle.fit_bivariate`).

The P4 (a) bias rule is applied over 20 seeds at n = 2,000 (|bias| > max(3 MC SE, 0.005) fails a point).

Run: ``uv run python -m bo.timeline.review_checks`` writes ``results/timeline/review_p1_paired.csv``,
``review_lc_selection.csv`` and ``review_lc_selection_summary.csv``.
Quantity type: synthetic (simulation diagnostic), not a result about sites.
"""

from __future__ import annotations

import math
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy import stats

from bo.paths import RESULTS, SEED
from bo.timeline import diagnose as dg
from bo.timeline import hmm, npmle
from bo.timeline import simulate as sim

OUT = RESULTS / "timeline"
QT = "synthetic (simulation diagnostic)"
P1_TOL = 0.10  # registered P1 (a) margin, chosen after the gaps 0.095, 0.050, 0.075 were seen
Z95_ONE_SIDED = float(stats.norm.ppf(0.95))

# ------------------------------------------------------------------ M1: paired P1 comparison


def p1c_companion(ok_bayes, ok_hmm, margin: float = P1_TOL) -> dict:
    """P1 (c) companion criterion on paired per-series outcomes (True = joint S and E within 1 month).
    Gap d = share_Bayes - share_HMM, paired SE sqrt((p10 + p01 - d^2) / n), passes iff the one-sided 95 %
    upper bound d + 1.645 SE is at most ``margin``."""
    ok_b = np.asarray(ok_bayes, bool)
    ok_h = np.asarray(ok_hmm, bool)
    if ok_b.shape != ok_h.shape or ok_b.ndim != 1 or ok_b.size == 0:
        raise ValueError("paired outcome vectors of equal, non-zero length required")
    n = ok_b.size
    p10 = float(np.mean(ok_b & ~ok_h))
    p01 = float(np.mean(ok_h & ~ok_b))
    d = p10 - p01
    se = math.sqrt(max(p10 + p01 - d * d, 0.0) / n)
    upper = d + Z95_ONE_SIDED * se
    return {"p_only_bayes": p10, "p_only_hmm": p01, "gap": d, "se": se, "upper95": upper,
            "pass": bool(upper <= margin)}


def _hmm_ok(x, p, s, e) -> bool:
    a, b = dg._hmm_points(x, p)
    return a is not None and b is not None and abs(a - s) <= 1 and abs(b - e) <= 1


def p1_paired(gaps: str, replication: str, snr: float = 2.0, seed: int = SEED,
              n_test: int | None = None) -> dict:
    gi = sim.GAP_SCENARIOS.index(gaps)
    tag = int(snr * 10)
    if replication == "registered":
        k_tr, k_te = ([seed, 1, gi], [seed, 2, gi]) if snr == 2 else ([seed, 1, gi, tag], [seed, 2, gi, tag])
        n_test = n_test or sim.N_SERIES
    elif replication == "fresh":
        k_tr, k_te = [seed, 21, gi, tag], [seed, 22, gi, tag]
        n_test = n_test or 2000
    else:
        raise ValueError(replication)
    rtr, rte = np.random.default_rng(k_tr), np.random.default_rng(k_te)
    train = [sim.simulate_series(rtr, gaps, snr=snr) for _ in range(sim.N_SERIES)]
    p = hmm.fit_supervised([s.x for s in train], [s.z for s in train])
    ok_h, ok_b = np.zeros(n_test, bool), np.zeros(n_test, bool)
    for i in range(n_test):
        s = sim.simulate_series(rte, gaps, snr=snr)
        ok_h[i] = _hmm_ok(s.x, p, s.start, s.complete)
        bs, be = dg.bayes_median(s.x, snr)
        ok_b[i] = abs(bs - s.start) <= 1 and abs(be - s.complete) <= 1
    c = p1c_companion(ok_b, ok_h)
    p10, p01, d, se = c["p_only_bayes"], c["p_only_hmm"], c["gap"], c["se"]
    h_lo, h_hi = sim.clopper_pearson(int(ok_h.sum()), n_test)
    return {"replication": replication, "gaps": gaps, "snr": snr, "n_test": n_test, "n_train": sim.N_SERIES,
            "share_hmm": float(ok_h.mean()), "share_hmm_cp95_lo": h_lo, "share_hmm_cp95_hi": h_hi,
            "share_bayes_median": float(ok_b.mean()), "gap_bayes_minus_hmm": d,
            "p_only_bayes": p10, "p_only_hmm": p01, "gap_paired_se": se,
            "gap_ci95_lo": d - 1.96 * se, "gap_ci95_hi": d + 1.96 * se,
            "gap_upper95_one_sided": d + Z95_ONE_SIDED * se,
            "p1a_registered_rule_gap_le_0.10": d <= P1_TOL,
            "p1a_companion_upper95_le_0.10": c["pass"],
            "zero_margin_ci95_includes_0": d - 1.96 * se <= 0.0,
            "p1b_share_ge_0.90": float(ok_h.mean()) >= 0.90, "p1b_companion_cp95_lo_ge_0.90": h_lo >= 0.90,
            "seed_keys": f"train {k_tr}; test {k_te}"}


def p1_table(seed: int = SEED) -> pd.DataFrame:
    rows = []
    for rep in ("registered", "fresh"):
        for gaps in sim.GAP_SCENARIOS:
            rows.append(p1_paired(gaps, rep, 2.0, seed))
        rows.append(p1_paired("none", rep, 3.0, seed))
    df = pd.DataFrame(rows)
    df["criterion_scope"] = np.where(df["snr"] == 2.0, "P1 (a): all gap scenarios at SNR 2",
                                     "P1 (b): SNR 3 without gaps")
    return df


# ------------------------------------------------------------------ M2: L_C under R <= T_x selection

LR_MU, LR_SD = sim.NPMLE_MU, sim.NPMLE_SD
LC_MU, LC_SD = 6.0, 5.0
V_MAX = 16
RHOS = (0.0, 0.5, 0.9)
LC_GRID = np.arange(math.ceil(stats.norm.ppf(0.05, LC_MU, LC_SD)),
                    math.floor(stats.norm.ppf(0.95, LC_MU, LC_SD)) + 1)
LC_N, LC_SEEDS = 2000, 20


def _month_interval(x: float, v: float) -> tuple[float, float]:
    if x > v:
        return float(v), math.inf
    return math.ceil(x) - 1.0, min(float(math.ceil(x)), float(v))


def registry_joint_sample(rng: np.random.Generator, n: int, rho: float,
                          discovered_share: float = sim.DISCOVERED_SHARE) -> dict[str, np.ndarray]:
    """Joint (L_R, L_C) version of ``registry_mix``: selection acts on L_R only (R <= T_x)."""
    cols = {k: [] for k in ("r_lo", "r_hi", "c_lo", "c_hi", "r_trunc", "discovered", "x_r", "x_c")}
    while len(cols["r_lo"]) < n:
        z1, z2 = rng.standard_normal(2)
        x_r = LR_MU + LR_SD * z1
        x_c = LC_MU + LC_SD * (rho * z1 + math.sqrt(1 - rho * rho) * z2)
        v = int(rng.integers(0, V_MAX + 1))
        disc = bool(rng.random() < discovered_share)
        if not disc and x_r > v:
            continue  # started, not registered by T_x: never enters the registry sample
        r_lo, r_hi = _month_interval(x_r, v)
        c_lo, c_hi = _month_interval(x_c, v)
        for k, val in (("r_lo", r_lo), ("r_hi", r_hi), ("c_lo", c_lo), ("c_hi", c_hi),
                       ("r_trunc", math.inf if disc else float(v)), ("discovered", disc), ("x_r", x_r),
                       ("x_c", x_c)):
            cols[k].append(val)
    return {k: np.array(v) for k, v in cols.items()}


def _cdf_err(fit: npmle.Npmle, mu: float, sd: float, grid: np.ndarray) -> np.ndarray:
    est = np.array([np.mean(fit.cdf_bounds(t)) for t in grid])
    return est - stats.norm.cdf(grid, mu, sd)


def _lc_job(job) -> list[dict]:
    rho, k, n, seed = job
    rng = np.random.default_rng([seed, 31, round(rho * 100), n, k])
    d = registry_joint_sample(rng, n, rho)
    out = []
    naive = npmle.fit(d["c_lo"], d["c_hi"], max_iter=400_000, method="squarem")
    joint = npmle.fit_bivariate(d["r_lo"], d["r_hi"], d["c_lo"], d["c_hi"], trunc_hi1=d["r_trunc"],
                                max_iter=400_000, method="squarem")
    lr_1d = npmle.fit(d["r_lo"], d["r_hi"], None, d["r_trunc"], max_iter=400_000, method="squarem")
    for name, f, conv in (("naive_p7c", naive, naive.converged), ("joint", joint.marginal(1), joint.converged)):
        err = _cdf_err(f, LC_MU, LC_SD, LC_GRID)
        out.append({"rho": rho, "seed": k, "n": n, "lead": "L_C", "estimator": name, "converged": conv,
                    "median_hat": f.quantile(0.5), "sup_abs_err": float(np.abs(err).max()),
                    "share_registry": float(1 - d["discovered"].mean()),
                    **{f"err_t{t}": float(e) for t, e in zip(LC_GRID, err, strict=True)}})
    lr_grid = np.arange(-3, 10)
    for name, f, conv in (("univariate_truncation_aware", lr_1d, lr_1d.converged),
                          ("joint", joint.marginal(0), joint.converged)):
        err = _cdf_err(f, LR_MU, LR_SD, lr_grid)
        out.append({"rho": rho, "seed": k, "n": n, "lead": "L_R", "estimator": name, "converged": conv,
                    "median_hat": f.quantile(0.5), "sup_abs_err": float(np.abs(err).max()),
                    "share_registry": float(1 - d["discovered"].mean()),
                    **{f"err_t{t}": float(e) for t, e in zip(lr_grid, err, strict=True)}})
    return out


def lc_selection(seed: int = SEED, n: int = LC_N, n_seeds: int = LC_SEEDS, workers: int = 6
                 ) -> tuple[pd.DataFrame, pd.DataFrame]:
    jobs = [(rho, k, n, seed) for rho in RHOS for k in range(n_seeds)]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        per = pd.DataFrame([r for part in ex.map(_lc_job, jobs) for r in part])
    summ = []
    for (rho, lead, est), g in per.groupby(["rho", "lead", "estimator"], sort=False):
        errc = sorted((c for c in g.columns if c.startswith("err_t") and g[c].notna().all()),
                      key=lambda c: int(c.removeprefix("err_t")))
        mean = g[errc].mean()
        se = g[errc].std(ddof=1) / math.sqrt(len(g))
        worst = mean.abs().idxmax()
        true_med = LC_MU if lead == "L_C" else LR_MU
        row = {"rho": rho, "lead": lead, "estimator": est, "n": n, "n_seeds": len(g),
               "n_converged": int(g["converged"].sum()), "grid": f"{errc[0][5:]}..{errc[-1][5:]}",
               "worst_grid_t": int(worst.removeprefix("err_t")), "bias_at_worst": float(mean[worst]),
               "mc_se_at_worst": float(se[worst]), "bias_over_se_at_worst": float(mean[worst] / se[worst]),
               "n_grid_points_failing_p4a": int((mean.abs() > np.maximum(3 * se, 0.005)).sum()),
               "sup_abs_err_mean": float(g["sup_abs_err"].mean()),
               "median_hat_mean": float(g["median_hat"].mean()), "true_median": true_med}
        if lead == "L_C":
            row["bias_F_at_0"] = float(mean["err_t0"])
            row["mc_se_F_at_0"] = float(se["err_t0"])
            row["true_F_at_0"] = float(stats.norm.cdf(0, LC_MU, LC_SD))
        summ.append(row)
    return per, pd.DataFrame(summ)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    p1 = p1_table()
    per, summ = lc_selection()
    for df, name in ((p1, "review_p1_paired"), (per, "review_lc_selection"),
                     (summ, "review_lc_selection_summary")):
        df["quantity_type"] = QT
        df["seed_base"] = SEED
        df.to_csv(OUT / f"{name}.csv", index=False)
        print(name, len(df))
    print(p1.drop(columns=["seed_keys"]).T.to_string())
    print(summ.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
