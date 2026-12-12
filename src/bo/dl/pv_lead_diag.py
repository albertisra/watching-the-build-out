"""Exploratory diagnosis of the PV-track registration lead L_R (added 2026-12-12, after the lead output was seen).

EXPLORATORY. Nothing here changes the pre-registered 17.4 reading in `results/dl/pv_taskB_lead.csv`; this module
explains it. `bo.dl.pv` and every file hashed in `pv_parts/plan_freeze.json` stay unchanged and every run starts
with `bo.dl.pv.check_freeze(require_manifest=True)`.

Question: why is the primary-cohort L_R NPMLE median of arm SC, tau 0.5 about 22 months when the three source
strata (pool, pv_ee, queue in the `level` column, the alphabetical order of `iv.groupby(source)` in `pv.lead`)
give much smaller values for two of them?

For each population (pooled primary cohort, each source, and two diagnostic subsets) this module writes:

* the NPMLE median with the truncation correction (the pre-registered estimator `pv.fit_lead`) and without it
  (same censoring intervals, no truncation bound),
* the naive median of observed leads (interval midpoints, censored rows dropped) and the naive median with
  right-censored rows placed at +inf,
* the NPMLE mass above 24 months and the mass beyond the largest finite truncation bound (the region no
  registry-sampled row can inform),
* the NPMLE median conditional on the lead lying at or below the largest finite truncation bound,
* effective site weights: each support interval's mass is split over the rows whose censoring interval contains
  it, in proportion to their self-consistency responsibility alpha_ij p_j / A_i(p); a row's weight is the sum of
  what it receives. The weights sum to 1 and equal 1/n without truncation and censoring. Reported aggregated only
  (effective n, top-1/3/5 shares, and the top-5 share carried by right-censored and by untruncated rows),
* a block bootstrap (50 km blocks, `pv.boot_draws`, seed `SEED`) of the pre-registered median (share of replicates
  with an infinite median) and of the conditional median.

Registry dates are read only through `pv.lead_frame`, which calls `pv.read_registry_dates` after the detection
freeze. Only development folds 1 to 4 are present (`pv.assert_dev_only`). No site id leaves this module.

Post-review (docs/reviews/pv-results.md B2): `sensitivity_b2` refits L_R and L_C without rows that have no matched
ground-PV registry reference, and without the untruncated rows; rows appended with population "b2_*".

CLI:
    uv run python -m bo.dl.pv_lead_diag        # results/dl/pv_lead_diagnostics.csv (all rows, B2 rows appended)
    uv run python -m bo.dl.pv_lead_diag b2     # only the B2 rows (replaces earlier B2 rows)
    uv run python -m bo.dl.pv_lead_diag flag   # apply the `tail_not_identified` rule (review pv-final O1)
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings

import numpy as np
import pandas as pd

from bo import paths
from bo.dl import pv
from bo.timeline import npmle

OUT = pv.OUT_DIR / "pv_lead_diagnostics.csv"
N_BOOT = pv.N_BOOT
THRESHOLD_MONTHS = 24.0
# Review pv-final O1 (Section 13 row DV-PV1e, 2026-12-12): the tail-identification rule, fixed before any fold-0 lead
# run and after the development leads were seen.
TAIL_MASS_MAX = 0.05  # NPMLE mass beyond the largest finite truncation bound
N_EFF_MIN_SHARE = 0.2  # effective n (truncation-corrected weights) as a share of n
QT_DIAG = ("EXPLORATORY diagnosis added 2026-12-12 after the lead output was seen; not a pre-registered reading. "
           "Detected first PV month (imagery) against observed registry registration and commissioning dates; "
           "development folds 1 to 4; aggregates only")


def tail_not_identified(mass_beyond: float, n_eff: float, n: float) -> bool | float:
    """True when the truncation-corrected NPMLE leans on a tail the truncated rows cannot inform: mass beyond the
    largest truncation bound above TAIL_MASS_MAX, or effective n below N_EFF_MIN_SHARE * n. NaN if not computed."""
    if not (np.isfinite(mass_beyond) and np.isfinite(n_eff) and np.isfinite(n) and n > 0):
        return float("nan")
    return bool(mass_beyond > TAIL_MASS_MAX or n_eff < N_EFF_MIN_SHARE * n)


def apply_tail_flag(res: pd.DataFrame) -> pd.DataFrame:
    """Add the `tail_not_identified` column to a diagnostics table (rows without a fit get NaN)."""
    res = res.copy()
    res["tail_not_identified"] = [tail_not_identified(float(m), float(e), float(n)) for m, e, n in
                                  zip(res["mass_beyond_max_trunc_bound_trunc"], res["trunc_n_eff"], res["n"],
                                      strict=True)]
    return res


def fit_no_trunc(iv: pd.DataFrame) -> npmle.Npmle:
    """The same censoring intervals as `pv.fit_lead`, without the truncation bound."""
    return npmle.fit(iv["lo"].to_numpy(float), iv["hi"].to_numpy(float), max_iter=200_000, method="squarem")


def site_weights(fit: npmle.Npmle, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    """Effective weight of each row in a fitted NPMLE: the mass of support interval j is split over the rows whose
    censoring interval contains it, in proportion to alpha_ij p_j / A_i(p). Ghost mass added by the truncation
    correction lands on the rows whose intervals cover it. Weights sum to 1 over rows."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    alpha = ((lo[:, None] <= fit.left[None, :]) & (fit.right[None, :] <= hi[:, None])).astype(float)
    a = alpha @ fit.p
    resp = alpha * fit.p[None, :] / np.where(a > 0, a, np.inf)[:, None]
    col = resp.sum(axis=0)
    share = np.divide(resp, col[None, :], out=np.zeros_like(resp), where=col[None, :] > 0)
    return share @ fit.p


def mass_above(fit: npmle.Npmle, t: float) -> float:
    """NPMLE mass in support intervals that lie entirely above t (lower bound of P(L > t))."""
    return float(fit.p[fit.left >= t].sum())


def conditional_median(fit: npmle.Npmle, t_max: float) -> float:
    """Median of the fitted distribution conditional on L <= t_max (mass of intervals ending at or below t_max)."""
    keep = fit.right <= t_max
    if not keep.any() or fit.p[keep].sum() <= 0:
        return float("nan")
    p = fit.p[keep] / fit.p[keep].sum()
    idx = np.flatnonzero(np.cumsum(p) >= 0.5 - 1e-12)
    return float(fit.right[keep][idx[0]])


def naive_medians(iv: pd.DataFrame) -> tuple[float, float]:
    """(median of observed-lead midpoints, censored rows dropped; the same with right-censored rows at +inf)."""
    obs = iv[iv.kind == "observed"]
    mid = ((obs.lo + obs.hi) / 2.0).to_numpy(float)
    with_rc = np.r_[mid, np.full(int((iv.kind == "right_censored").sum()), np.inf)]
    m1 = float(np.median(mid)) if mid.size else float("nan")
    m2 = float(np.sort(with_rc)[(with_rc.size - 1) // 2]) if with_rc.size else float("nan")  # lower median, inf-safe
    return m1, m2


def weight_summary(w: np.ndarray, iv: pd.DataFrame, prefix: str) -> dict:
    """Aggregated weight diagnostics (no row identity)."""
    order = np.argsort(-w)
    top5 = order[:5]
    rc = (iv.kind.to_numpy() == "right_censored")
    untr = ~np.isfinite(iv.trunc_hi.to_numpy(float))
    return {f"{prefix}n_eff": float(1.0 / np.sum(w ** 2)), f"{prefix}w_uniform": 1.0 / len(w),
            f"{prefix}w_top1": float(w[order[0]]), f"{prefix}w_top3": float(w[order[:3]].sum()),
            f"{prefix}w_top5": float(w[top5].sum()),
            f"{prefix}w_top5_right_censored": float(w[top5][rc[top5]].sum()),
            f"{prefix}w_top5_untruncated": float(w[top5][untr[top5]].sum()),
            f"{prefix}w_untruncated_total": float(w[untr].sum())}


def diag_cell(iv: pd.DataFrame, n_boot: int = 0, seed: int = paths.SEED) -> dict:
    """All diagnostics for one population of lead intervals (columns lo, hi, trunc_hi, kind, block_id)."""
    tr = iv.trunc_hi.to_numpy(float)
    fin = tr[np.isfinite(tr)]
    v_max = float(fin.max()) if fin.size else float("inf")
    row = {"n": len(iv), "n_blocks": int(iv.block_id.nunique()), "n_observed": int((iv.kind == "observed").sum()),
           "n_right_censored": int((iv.kind == "right_censored").sum()),
           "n_untruncated": int((~np.isfinite(tr)).sum()),
           "n_untruncated_right_censored": int(((~np.isfinite(tr)) & (iv.kind == "right_censored")).sum()),
           "max_truncation_bound": v_max}
    row["naive_median_observed"], row["naive_median_censored_at_inf"] = naive_medians(iv)
    if len(iv) < pv.MIN_N:
        return row
    f_t = pv.fit_lead(iv)
    f_n = fit_no_trunc(iv)
    lo, hi = iv.lo.to_numpy(float), iv.hi.to_numpy(float)
    row.update({"median_trunc": f_t.quantile(0.5), "q75_trunc": f_t.quantile(0.75),
                "median_no_trunc": f_n.quantile(0.5), "q75_no_trunc": f_n.quantile(0.75),
                "mass_above_24_trunc": mass_above(f_t, THRESHOLD_MONTHS),
                "mass_above_24_no_trunc": mass_above(f_n, THRESHOLD_MONTHS),
                "mass_beyond_max_trunc_bound_trunc": mass_above(f_t, v_max) if np.isfinite(v_max) else 0.0,
                "median_trunc_given_le_max_bound": conditional_median(f_t, v_max),
                "tail_beyond_max_bound_flagged_identified": bool(f_t.identified[f_t.left >= v_max].any())
                if np.isfinite(v_max) else False,
                "converged_trunc": bool(f_t.converged), "converged_no_trunc": bool(f_n.converged)})
    row.update(weight_summary(site_weights(f_t, lo, hi), iv, "trunc_"))
    row.update(weight_summary(site_weights(f_n, lo, hi), iv, "no_trunc_"))
    if n_boot <= 0 or iv.block_id.nunique() < pv.MIN_BLOCKS:
        return row
    med, cond, failed = [], [], 0
    for idx in pv.boot_draws(iv.block_id.to_numpy(), n_boot, seed):
        g = iv.iloc[idx]
        try:
            f = pv.fit_lead(g)
        except (ValueError, FloatingPointError):
            failed += 1
            continue
        gt = g.trunc_hi.to_numpy(float)
        gv = gt[np.isfinite(gt)].max() if np.isfinite(gt).any() else np.inf
        med.append(f.quantile(0.5))
        cond.append(conditional_median(f, gv))
    med, cond = np.array(med), np.array(cond)
    row.update({"n_boot": n_boot, "n_boot_failed": failed,
                "boot_share_median_trunc_inf": float(np.mean(~np.isfinite(med))),
                "boot_share_median_trunc_above_12": float(np.mean(med > 12.0))})
    if failed > pv.DROP_MAX * n_boot:
        return row
    for sfx, lev in (("", 0.95), ("_adj", pv.ADJ_LEVEL)):  # 95 % and the 17.3/17.4 adjusted level (98.75 %)
        q = (1 - lev) / 2
        # inverted_cdf: order statistics, so infinite draws give inf, not NaN
        row[f"median_trunc_lo{sfx}"] = float(np.quantile(med, q, method="inverted_cdf"))
        row[f"median_trunc_hi{sfx}"] = float(np.quantile(med, 1 - q, method="inverted_cdf"))
        if np.isfinite(cond).all():
            row[f"median_trunc_given_le_max_bound_lo{sfx}"] = float(np.quantile(cond, q))
            row[f"median_trunc_given_le_max_bound_hi{sfx}"] = float(np.quantile(cond, 1 - q))
    return row


def cohort_intervals(t: pd.DataFrame, which: str) -> pd.DataFrame:
    """Primary-cohort intervals exactly as `pv.lead` builds them (D <= T_x - 24 months)."""
    from bo.labelling.schema import month_index

    t_x, t_end = float(month_index(pv.T_X_REGISTRY)), float(month_index(pv.SERIES_END))
    iv, _ = pv.lead_intervals(t, which, t_x, t_end, False, False)
    return iv[~iv.kind.isin(["observed", "right_censored"]) | (iv.v >= pv.LEAD_V_MIN)].reset_index(drop=True)


def populations(iv: pd.DataFrame) -> list[tuple[str, pd.DataFrame]]:
    """Pooled, by source, and two diagnostic subsets of the pooled cohort."""
    out = [("pooled", iv)]
    out += [(f"source_{s}", g) for s, g in iv.groupby("source")]
    untr = ~np.isfinite(iv.trunc_hi.to_numpy(float))
    out.append(("pooled_truncated_rows_only", iv[~untr]))
    out.append(("pooled_without_right_censored", iv[iv.kind != "right_censored"]))
    return out


def run(arm: str = "sc", tau: float = pv.TAU, n_boot: int = N_BOOT) -> pd.DataFrame:
    pv.check_freeze(require_manifest=True)
    t = pv.lead_frame(arm, tau)  # registry dates via pv.read_registry_dates, after the detection freeze
    pv.assert_dev_only(t)
    rows = []
    for which in ("L_R", "L_C"):
        iv = cohort_intervals(t, which)
        for name, g in populations(iv):
            rows.append({"arm": arm, "tau": tau, "lead": which, "cohort": "primary_cohort", "population": name,
                         **diag_cell(g.reset_index(drop=True), n_boot, paths.SEED)})
    res = pd.DataFrame(rows)
    res["role"] = "exploratory"
    res["quantity_type"] = QT_DIAG
    res.to_csv(OUT, index=False)
    return sensitivity_b2(arm, tau, n_boot, t)


def reporting_row(res: pd.DataFrame, arm: str = "sc", tau: float = pv.TAU) -> dict:
    """Review dl-writeup B1 / pv-results B1 (2): the L_R statement used for reporting. For any value of the
    unidentified tail mass, the unconditional CDF lies at or below the CDF conditional on L <= the largest
    truncation bound, so the unconditional median is at least the conditional median (pooled primary cohort)."""
    r = res[(res.lead == "L_R") & (res.population == "pooled")].iloc[0]
    med, lo, v = (float(r["median_trunc_given_le_max_bound"]), float(r["median_trunc_given_le_max_bound_lo_adj"]),
                  float(r["max_truncation_bound"]))
    return {"arm": arm, "tau": tau, "lead": "L_R", "cohort": "primary_cohort", "population": "reporting_bound_L_R",
            "n": int(r["n"]), "max_truncation_bound": v, "median_trunc_given_le_max_bound": med,
            "median_trunc_given_le_max_bound_lo": float(r["median_trunc_given_le_max_bound_lo"]),
            "median_trunc_given_le_max_bound_lo_adj": lo,
            "reported_statement": f"median at least {med:.2f} months; lower 98.75 % bound {lo:.2f} months; "
                                  f"not identified above {v:.0f} months",
            "role": "exploratory, post-review (dl-writeup B1, pv-results B1): reporting bound",
            "quantity_type": QT_DIAG + "; reporting bound derived from the pooled conditional-median row"}


def has_ground_pv_reference(t: pd.DataFrame) -> np.ndarray:
    """True where the frozen lead references list at least one registry ground-PV site (`lead_refs`, frozen at the
    PV freeze; no registry date involved)."""
    return t["lead_refs"].map(lambda v: len(json.loads(v)) > 0).to_numpy(bool)


def sensitivity_b2(arm: str = "sc", tau: float = pv.TAU, n_boot: int = N_BOOT, t: pd.DataFrame | None = None
                   ) -> pd.DataFrame:
    """Review `docs/reviews/pv-results.md` finding B2 (post-review, exploratory): L_R and L_C refitted (a) without
    rows that have no matched ground-PV registry reference and (b) without the untruncated rows. Appended to OUT
    (earlier B2 rows are replaced, so the function is rerunnable)."""
    pv.check_freeze(require_manifest=True)
    if t is None:
        t = pv.lead_frame(arm, tau)
    pv.assert_dev_only(t)
    t_ref = t[has_ground_pv_reference(t)].reset_index(drop=True)
    rows = []
    for which in ("L_R", "L_C"):
        iv_a = cohort_intervals(t_ref, which)
        iv = cohort_intervals(t, which)
        iv_b = iv[np.isfinite(iv.trunc_hi.to_numpy(float))].reset_index(drop=True)
        for name, g, reason in (("b2_excl_no_ground_pv_reference", iv_a, "no matched ground-PV registry reference"),
                                ("b2_excl_untruncated", iv_b, "untruncated row (not drawn from the registry)")):
            rows.append({"arm": arm, "tau": tau, "lead": which, "cohort": "primary_cohort", "population": name,
                         "n_cohort_before_drop": len(iv), "n_rows_excluded": len(iv) - len(g),
                         "n_dropped_no_ground_pv_reference": len(iv) - len(iv_a),
                         "n_dropped_untruncated": len(iv) - len(iv_b), "drop_reason": reason,
                         **diag_cell(g, n_boot, paths.SEED)})
    new = pd.DataFrame(rows)
    new["role"] = "exploratory, post-review (pv-results B2)"
    new["quantity_type"] = QT_DIAG + "; post-review sensitivity (docs/reviews/pv-results.md B2)"
    old = pd.read_csv(OUT) if OUT.exists() else pd.DataFrame()
    if len(old):
        old = old[~old.population.astype(str).str.startswith(("b2_", "reporting_"))]
    res = pd.concat([old, new], ignore_index=True)
    res = pd.concat([res, pd.DataFrame([reporting_row(res, arm, tau)])], ignore_index=True)
    res = apply_tail_flag(res)
    res.to_csv(OUT, index=False)
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", nargs="?", choices=["all", "b2", "flag"], default="all")
    ap.add_argument("--n-boot", type=int, default=N_BOOT)
    a = ap.parse_args(argv)
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    if a.cmd == "flag":  # apply the tail rule to the written table (no refit, no registry read)
        pv.check_freeze(require_manifest=True)
        res = apply_tail_flag(pd.read_csv(OUT))
        res.to_csv(OUT, index=False)
    else:
        res = run(n_boot=a.n_boot) if a.cmd == "all" else sensitivity_b2(n_boot=a.n_boot)
    print(res.to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
