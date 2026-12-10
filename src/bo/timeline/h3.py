"""Plan step 6 (Section 9): the registry join and H3, plus the plan 7.4 duration outputs and the SC9 tables.

Everything here runs only after the model freeze exists (`bo.timeline.guard.require_model_freeze`): the
registry dates may meet detected starts only once the models are frozen (plan 3.3). The primary detected
start is the Track A HMM posterior median of the frozen primary timeline (Section 13, 2026-12-10); the
bootstrap draws every start from its smoothed event CDF and resamples the queue's 50 km blocks
(B = 2,000, seed `bo.paths.SEED`). Leads are registry date minus detected start on the monthly grid of
plan 2.5; L_R uses the univariate truncation-aware NPMLE, L_C the bivariate NPMLE with truncation on the
L_R axis (Section 13, 2026-11-19). Durations D = E - S and the SC9 tables feed the scenario machinery.

Quantity types: the detected starts, leads, durations and the posterior table are detected; the registry
dates and capacities are observed. Per-site tables stay in `data/processed/` (the data folder); only
aggregate tables are written to `results/`.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import optimize, stats

from bo import paths
from bo.labelling.schema import month_index
from bo.models import design, dopclf, label_sources, phase4
from bo.models import timeline_hook as th
from bo.timeline import events as ev
from bo.timeline import guard, leadtime, npmle
from bo.timeline.bocpd import BocpdConfig

T_X = month_index("2026-11")  # the export month (Section 13, 2026-12-10 (e))
V_MIN = 24  # A79: the primary cohort keeps S <= T_x - 24 months
PRIMARY_STRATA = ("positive_battery", "positive_pv", "pilot")  # the queue's registry-site items
B_BOOT = 2_000
LEVELS = (0.95, 0.9875)  # plain and the plan 10 Bonferroni level of the four primary cells
EPS = 1e-9
CONSTRUCTION_STATES = (1, 2)  # Cl, UC of the four-state model (plan 2.3: z >= 1 is construction)
PRE_REGISTRY = pd.Timestamp("2019-01-31")  # A18: sites commissioned before this carry backfilled R
K_MONTHS = (12, 18, 24, 36)
N_MIN_CELL = 5  # below this a cell is not fitted (count reported)
OUT = paths.RESULTS / "timeline"
SC9_DIR = paths.PROCESSED / "timeline"


# --------------------------------------------------------------------------- frozen timelines and the frame


def frozen_timeline_configs(freeze_path: Path | None = None) -> dict[tuple[str, str], th.TimelineConfig]:
    """The frozen primary timeline configurations, keyed (technology, track), from the model freeze."""
    doc = guard.load_model_freeze(freeze_path)
    comps = doc.get("components", doc)
    out: dict[tuple[str, str], th.TimelineConfig] = {}
    for tech in design.TECHNOLOGIES:
        for track in ("A", "B"):
            key = f"timeline_{tech}_track{track}"
            if key not in comps:
                continue
            cfg = comps[key]["config"]
            out[(tech, track)] = th.TimelineConfig(
                technology=cfg["technology"], features=tuple(cfg["features"]), track=cfg["track"],
                bocpd=BocpdConfig(**cfg["bocpd"]))
    return out


def h3_frame(registry: pd.DataFrame, queue_strata: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """The H3 frame (Section 13 (b)): the queue's registry sites with technology, registry dates and the
    exclusion flags. Negatives carry no registry dates and never enter. The frame's ``site_id`` is the
    queue_id (the key of the feature, label and split tables); the registry site key from the strata file
    joins the registry fields, so the queue's site_id column is never confused with the registry key."""
    strata = queue_strata[["queue_id", "site_id", "stratum"]].rename(
        columns={"site_id": "site_id_reg"}).copy()
    frame = strata[strata["stratum"].isin(PRIMARY_STRATA)].rename(
        columns={"queue_id": "site_id"}).copy()
    frame = frame.merge(
        registry.rename(columns={"site_id": "site_id_reg"})[
            ["site_id_reg", "technology", "reg_status", "bundesland", "power_kw", "gross_kw",
             "usable_kwh", "reg_registration_date_first", "reg_commissioning_date_first"]],
        on="site_id_reg", how="left", validate="many_to_one")
    lab = labels.drop_duplicates("site_id").set_index("site_id")
    for col in ("colocated", "registry_date_exposed", "coord_coarse"):
        frame[col] = frame["site_id"].map(lab[col].astype(bool)).fillna(False).astype(bool)
    return frame


def _events_posterior(ft: th.FittedTimeline, features: pd.DataFrame, site: str, slot: pd.DataFrame | None):
    """The S and E estimates plus the S posterior CDF and the construction shares for one site, from the
    same objects `decode` uses (smoothed marginals, `events.estimate_event`)."""
    ser = th._series(features, [site], ft.cfg, ft.standardiser, None)
    if site not in ser:
        return None
    s = ser[site]
    extra = th._extra_emission(ft, slot, site, s.months)
    le = th.hmm.log_emission(s.x, ft.params) + extra
    gamma = th._forward_backward(le, ft.params)
    base = np.array([month_index(f"{m:%Y-%m}") for m in s.months])
    return {
        "s_status": ev.estimate_event(gamma, "S").status,
        "s_month": base[ev.estimate_event(gamma, "S").median] if ev.estimate_event(gamma, "S").median is not None else np.nan,
        "e_status": ev.estimate_event(gamma, "E").status,
        "e_month": base[ev.estimate_event(gamma, "E").median] if ev.estimate_event(gamma, "E").median is not None else np.nan,
        "s_cdf": ev.event_cdf(gamma, "S"),
        "p_construction": np.asarray(gamma)[:, CONSTRUCTION_STATES].sum(axis=1),
        "months": list(s.months),
        "first": float(base[0]),
        "last": float(base[-1]),
    }


def fit_and_decode(inp, tgt, folds: pd.Series, cfgs, tech_map: dict[str, str],
                   spatial_only_of: dict[tuple[str, str], bool]) -> dict[str, pd.DataFrame]:
    """Refit the frozen timelines on the development folds (deterministic, as the single run fitted them)
    and decode every frame site of its technology. Returns {track: per-site S and E estimates with the
    S posterior CDF and the construction shares}."""
    dev_folds = list(design.DEV_FOLDS)
    dev_sites = [s for s in folds.index if folds[s] in dev_folds]
    dop_cfgs = {t: dopclf.DopClfConfig(t) for t in design.TECHNOLOGIES}
    tds = {t: phase4.TrackData(t, inp, tgt[t], inp.splits, dop_cfgs) for t in ("A", "B")}
    dev_slot = tds["B"].slot_for(dev_folds)
    det = {}
    for track in ("A", "B"):
        if not any((t, track) in cfgs for t in design.TECHNOLOGIES):
            continue
        rows = []
        for tech in design.TECHNOLOGIES:
            if (tech, track) not in cfgs:
                continue
            cfg = cfgs[(tech, track)]
            sites_all = [s for s in folds.index if tech_map.get(s) == tech]
            fit_sites = [s for s in dev_sites if tech_map.get(s) == tech
                         and s in th.date_population(tgt[track], tech)]
            if not fit_sites:
                continue
            ft = th.fit_timeline(inp.features, tgt[track], dict(folds), fit_sites, cfg,
                                 slot=dev_slot if track == "B" else None,
                                 spatial_only=spatial_only_of[(tech, track)])
            for site in sites_all:
                r = _events_posterior(ft, inp.features, site, slot=dev_slot if track == "B" else None)
                if r is None:
                    continue
                rows.append({"site_id": site, "technology": tech, "track": track, **r})
        det[track] = pd.DataFrame(rows)
    return det


# --------------------------------------------------------------------------- leads


def _frac_month(date) -> float:
    """A registry day as a fractional month index: the day-precise r of plan 2.5."""
    if pd.isna(date):
        return np.nan
    t = pd.Timestamp(date)
    return month_index(f"{t.year}-{t.month:02d}") + (t.day - 1) / pd.Period(t, "M").end_time.day


def assemble_leads(frame: pd.DataFrame, det: pd.DataFrame, blocks: pd.Series) -> pd.DataFrame:
    """One row per frame site with a detected start: registry dates, bound, lead intervals and flags.

    Exclusions per plan 7.3 and the registered mapping are applied by the caller; this function keeps
    every decoded site so the exclusion counts can be reported. Lead intervals follow plan 2.5 with the
    P5 clip at the bound; the primary cohort flag keeps v >= 24 (A79)."""
    d = frame.merge(det, on=["site_id", "technology"], how="inner", validate="one_to_one")
    d["block_id"] = d["site_id"].map(blocks)
    d = d[d["s_status"] == "detected"].copy()
    d["s_month"] = d["s_month"].astype(float)
    d["v"] = T_X - d["s_month"]
    d["r_frac"] = d["reg_registration_date_first"].map(_frac_month)
    d["c_frac"] = d["reg_commissioning_date_first"].map(_frac_month)
    d["planned"] = d["reg_status"].fillna("").eq("In Planung")
    d["pre_registry"] = d["reg_commissioning_date_first"] < PRE_REGISTRY
    d["primary_cohort"] = d["v"] >= V_MIN
    d["lr_ok"] = d["r_frac"].notna() & ~d["pre_registry"]
    lo_r, hi_r = leadtime.lead_interval(
        d["s_month"].to_numpy(), d["r_frac"].fillna(0.0).to_numpy(), d["v"].to_numpy())
    d["lr_lo"], d["lr_hi"] = lo_r, hi_r
    obs_c = d["c_frac"].notna() & ~d["planned"]
    lo_c, hi_c = leadtime.lead_interval(
        d["s_month"].to_numpy(), d["c_frac"].fillna(0.0).to_numpy(), d["v"].to_numpy())
    d["lc_lo"] = np.where(obs_c, lo_c, d["v"])
    d["lc_hi"] = np.where(obs_c, np.minimum(hi_c, d["v"]), np.inf)
    d["lc_observed"] = obs_c
    return d


def _cdf_mid(fit, t: float) -> float:
    lo, hi = fit.cdf_bounds(t)
    return float((lo + hi) / 2.0)


def cell_outcomes(fit) -> dict:
    """The plan 7.3 primary outcomes from a fitted NPMLE: median, month-scale shares (Section 13 (d)),
    IQR."""
    f0 = _cdf_mid(fit, 0.0 - EPS)
    f1 = _cdf_mid(fit, 1.0 - EPS)
    med = fit.quantile(0.5)
    q25, q75 = fit.quantile(0.25), fit.quantile(0.75)
    return {
        "median": float(med) if med is not None else np.nan,
        "p_lead_lt_0": f0,
        "p_lead_eq_0": f1 - f0,
        "p_lead_gt_0": 1.0 - f1,
        "iqr_lo": float(q25) if q25 is not None else np.nan,
        "iqr_hi": float(q75) if q75 is not None else np.nan,
    }


def fit_lr_cell(leads: pd.DataFrame) -> npmle.Npmle:
    """L_R of one technology, primary cohort: the univariate truncation-aware NPMLE."""
    ok = leads[leads["lr_ok"] & leads["primary_cohort"] & ~leads["colocated"]
               & ~leads["registry_date_exposed"] & ~leads["coord_coarse"]]
    if len(ok) < N_MIN_CELL:
        raise ValueError(f"L_R: {len(ok)} eligible sites, at least {N_MIN_CELL} needed")
    return npmle.fit(ok["lr_lo"].to_numpy(), ok["lr_hi"].to_numpy(), None, ok["v"].to_numpy(),
                     max_iter=200_000, method="squarem")


def fit_lc_cell(leads: pd.DataFrame) -> npmle.Npmle2:
    """L_C: the bivariate NPMLE of (L_R, L_C) with truncation on the L_R axis. Pre-registry sites enter
    with the L_R interval (-inf, v], their truncation set; In Planung sites are right-censored at v."""
    ok = leads[leads["primary_cohort"] & ~leads["colocated"]
               & ~leads["registry_date_exposed"] & ~leads["coord_coarse"]]
    if len(ok) < N_MIN_CELL:
        raise ValueError(f"L_C: {len(ok)} eligible sites, at least {N_MIN_CELL} needed")
    lr_ok = ok["lr_ok"].to_numpy()
    r_lo = np.where(lr_ok, ok["lr_lo"].to_numpy(), -np.inf)
    r_hi = np.where(lr_ok, ok["lr_hi"].to_numpy(), ok["v"].to_numpy())
    return npmle.fit_bivariate(r_lo, r_hi, ok["lc_lo"].to_numpy(), ok["lc_hi"].to_numpy(),
                               trunc_hi1=ok["v"].to_numpy(), max_iter=200_000)


def _decision(out: dict) -> str:
    """The plan 7.3 rule on the adjusted (98.75 % Bonferroni) bounds."""
    med = out.get("median", np.nan)
    med_lo = out.get("median_lo_0.9875", np.nan)
    med_hi = out.get("median_hi_0.9875", np.nan)
    p0_lo = out.get("p_lead_lt_0_lo_0.9875", np.nan)
    if np.isfinite(med) and med >= 1.0 and np.isfinite(med_lo) and med_lo > 0.0:
        return "supported"
    if (np.isfinite(med_hi) and med_hi <= 0.0) or (np.isfinite(p0_lo) and p0_lo >= 0.5):
        return "evidence against"
    return "inconclusive"


# --------------------------------------------------------------------------- the mixture SD (plan 7.3)


def _trunc_moments(a: np.ndarray, b: np.ndarray, mu: float, sd: float) -> tuple[np.ndarray, np.ndarray]:
    """Mean and variance of N(mu, sd) restricted to (a, b] (standard truncated-normal formulas)."""
    al = (a - mu) / sd
    be = (b - mu) / sd
    pa, pb = stats.norm.pdf(al), stats.norm.pdf(be)
    za, zb = stats.norm.cdf(al), stats.norm.cdf(be)
    z = np.maximum(zb - za, 1e-300)
    m = mu + sd * (pa - pb) / z
    var = sd ** 2 * (1.0 + (al * pa - be * pb) / z - ((pa - pb) / z) ** 2)
    return m, np.maximum(var, 0.0)


def mixture_sd(lo: np.ndarray, hi: np.ndarray, v: np.ndarray, trunc: bool,
               seed: int = paths.SEED) -> float:
    """The plan 7.3 SD: a two-component normal mixture fitted by EM on the interval-censored likelihood.

    ``trunc=True`` (L_R): every likelihood term is the interval probability divided by P(x <= v_i), the
    truncation-conditional likelihood. ``trunc=False`` (L_C): observed intervals untruncated,
    right-censored rows (``hi`` = inf) contribute P(x > v_i)."""
    lo = np.asarray(lo, float)
    hi = np.asarray(hi, float)
    v = np.asarray(v, float)
    obs = np.isfinite(hi)
    mid = np.where(obs, np.minimum(hi, lo + 0.5), v)
    s0 = max(1.0, float(np.std(mid)) if len(mid) > 1 else 1.0)
    w = np.array([0.5, 0.5])
    mu = np.array([float(np.median(mid)) - s0 / 2, float(np.median(mid)) + s0 / 2])
    sd = np.array([max(0.5, s0 / 2), max(1.0, s0)])
    for _ in range(1_000):
        lik = np.empty((len(lo), 2))
        for k in (0, 1):
            zb = stats.norm.cdf((np.minimum(hi, 1e12) - mu[k]) / sd[k])
            za = stats.norm.cdf((lo - mu[k]) / sd[k])
            p_int = np.maximum(zb - za, 1e-300)
            if trunc:
                denom = np.maximum(stats.norm.cdf((v - mu[k]) / sd[k]), 1e-300)
                lik[:, k] = p_int / denom
            else:
                lik[:, k] = np.where(obs, p_int,
                                     np.maximum(1.0 - stats.norm.cdf((v - mu[k]) / sd[k]), 1e-300))
        joint = lik * w[None, :]
        resp = joint / np.maximum(joint.sum(axis=1, keepdims=True), 1e-300)
        w = resp.sum(axis=0) / len(lo)
        for k in (0, 1):
            a_k = np.where(obs, lo, v)
            b_k = np.where(obs, np.minimum(hi, 1e12), 1e12)
            m, var = _trunc_moments(a_k, b_k, mu[k], sd[k])
            ww = resp[:, k]
            tot = ww.sum()
            if tot < 1e-12:
                continue
            mu[k] = float((ww * m).sum() / tot)
            sd[k] = float(max(np.sqrt((ww * (var + (m - mu[k]) ** 2)).sum() / tot), 0.25))
    mix_mean = float((w * mu).sum())
    mix_var = float((w * (mu ** 2 + sd ** 2)).sum() - mix_mean ** 2)
    return float(np.sqrt(max(mix_var, 0.0)))


# --------------------------------------------------------------------------- bootstrap (Section 13 (c))


def _draw_starts(cdfs: list[np.ndarray], firsts: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """One S draw per site from its smoothed event CDF, as a relative series index."""
    out = np.full(len(cdfs), np.nan)
    for i, f in enumerate(cdfs):
        if f is None:
            continue
        p = np.diff(np.concatenate([[0.0], np.clip(np.asarray(f), 0.0, 1.0)]))
        p = np.maximum(p, 0.0)
        if p.sum() <= 0:
            continue
        out[i] = float(rng.choice(len(p), p=p / p.sum()))
    return out


def _block_draws(blocks: np.ndarray, n: int, rng: np.random.Generator) -> list[np.ndarray]:
    """Site indices with the 50 km blocks resampled with replacement (plan Section 10)."""
    uniq = np.asarray(pd.unique(blocks))
    draws = []
    for _ in range(n):
        chosen = rng.choice(uniq, size=len(uniq), replace=True)
        idx = np.concatenate([np.flatnonzero(np.asarray(blocks) == b) for b in chosen])
        draws.append(idx if len(idx) else np.arange(len(blocks)))
    return draws


def lead_cells_bootstrap(leads: pd.DataFrame, n_boot: int = B_BOOT, seed: int = paths.SEED) -> pd.DataFrame:
    """The four primary cells' bootstrap: draws S from its posterior per site, resamples the 50 km blocks,
    refits the NPMLE and collects the outcomes. One row per (technology, lead, replicate)."""
    rows = []
    for tech, g in leads.groupby("technology"):
        g = g.reset_index(drop=True)
        rng = np.random.default_rng([seed, 7, int(tech == "battery"), len(g)])
        cdfs = list(g["s_cdf"])
        firsts = g["first"].to_numpy()
        draws = _block_draws(g["block_id"].to_numpy(), n_boot, rng)
        for b, idx in enumerate(draws):
            sub = g.loc[idx].reset_index(drop=True)
            starts = _draw_starts([cdfs[i] for i in idx], firsts[idx], rng) + firsts[idx]
            ok_s = np.isfinite(starts)
            v = T_X - starts
            lr_ok = sub["lr_ok"].to_numpy() & ok_s & ~sub["pre_registry"].to_numpy() \
                & ~sub["colocated"].to_numpy() & ~sub["registry_date_exposed"].to_numpy() \
                & ~sub["coord_coarse"].to_numpy() & sub["primary_cohort"].to_numpy()
            if lr_ok.sum() >= N_MIN_CELL:
                lo_r, hi_r = leadtime.lead_interval(
                    starts[lr_ok], sub["r_frac"].to_numpy()[lr_ok], v[lr_ok])
                fit = npmle.fit(lo_r, hi_r, None, v[lr_ok], max_iter=50_000, method="squarem")
                rows.append({"technology": tech, "lead": "L_R", "replicate": b, **cell_outcomes(fit)})
            keep = (ok_s & ~sub["colocated"].to_numpy() & ~sub["registry_date_exposed"].to_numpy()
                    & ~sub["coord_coarse"].to_numpy() & sub["primary_cohort"].to_numpy())
            if keep.sum() >= N_MIN_CELL:
                lr_o = sub["lr_ok"].to_numpy() & lr_ok
                lo_r2, hi_r2 = leadtime.lead_interval(
                    starts[keep], sub["r_frac"].fillna(0.0).to_numpy()[keep], v[keep])
                r_lo = np.where(lr_o[keep], lo_r2, -np.inf)
                r_hi = np.where(lr_o[keep], hi_r2, v[keep])
                obs_c = sub["lc_observed"].to_numpy()[keep] & ok_s[keep]
                lo_c, hi_c = leadtime.lead_interval(
                    starts[keep], sub["c_frac"].fillna(0.0).to_numpy()[keep], v[keep])
                lo_c = np.where(obs_c, lo_c, v[keep])
                hi_c = np.where(obs_c, np.minimum(hi_c, v[keep]), np.inf)
                try:
                    fit2 = npmle.fit_bivariate(r_lo, r_hi, lo_c, hi_c, trunc_hi1=v[keep], max_iter=50_000)
                    rows.append({"technology": tech, "lead": "L_C", "replicate": b,
                                 **cell_outcomes(fit2.marginal(1))})
                except (ValueError, np.linalg.LinAlgError):
                    pass
    return pd.DataFrame(rows)


def _interval_outcomes(boot: pd.DataFrame) -> list[dict]:
    """Percentile intervals of every outcome per cell at the two registered levels, plus the point fit."""
    out = []
    value_cols = [c for c in ("median", "p_lead_lt_0", "p_lead_eq_0", "p_lead_gt_0", "iqr_lo", "iqr_hi")
                  if c in boot.columns]
    for (tech, lead), g in boot.groupby(["technology", "lead"]):
        base = {"technology": tech, "lead": lead, "n_replicates": len(g)}
        for col in value_cols:
            v = g[col].dropna().to_numpy()
            base[col] = float(np.median(v)) if len(v) else np.nan
            for lvl in LEVELS:
                a = (1.0 - lvl) / 2.0
                base[f"{col}_lo_{lvl:g}"] = float(np.quantile(v, a)) if len(v) else np.nan
                base[f"{col}_hi_{lvl:g}"] = float(np.quantile(v, 1.0 - a)) if len(v) else np.nan
        out.append(base)
    return out


# --------------------------------------------------------------------------- durations (plan 7.4)


def _size_class_of(mw: float) -> str:
    if not np.isfinite(mw):
        return "unknown"
    if mw < 5:
        return "1-5"
    if mw < 20:
        return "5-20"
    if mw < 100:
        return "20-100"
    return ">=100"


def duration_intervals(det: pd.DataFrame, leads: pd.DataFrame, sizes: pd.DataFrame) -> pd.DataFrame:
    """D = E - S detected: one row per frame site with a detected start. Both events are month indices, so
    the duration lies in (e - s - 1, e - s] (plan 2.5 discretisation); a site whose completion is not
    detected by the end of the series is right-censored at last - s (still in UC). The C - E lag uses the
    same rules as L_C: the registry commissioning day minus the detected completion month, right-censored
    at T_x - e for sites still In Planung."""
    d = leads[["site_id", "technology", "r_frac", "c_frac", "planned", "pre_registry", "reg_status",
               "colocated", "registry_date_exposed", "coord_coarse"]].merge(
        det[["site_id", "technology", "s_status", "s_month", "e_status", "e_month", "first", "last"]],
        on=["site_id", "technology"], how="inner", validate="one_to_one")
    d = d[d["s_status"] == "detected"].copy()
    d["d_lo"] = np.nan
    d["d_hi"] = np.nan
    d["d_censored"] = False
    both = d["e_status"] == "detected"
    d.loc[both, "d_lo"] = d.loc[both, "e_month"] - d.loc[both, "s_month"] - 1.0
    d.loc[both, "d_hi"] = d.loc[both, "e_month"] - d.loc[both, "s_month"]
    cens = (d["e_status"] == "not_detected")
    d.loc[cens, "d_lo"] = d.loc[cens, "last"] - d.loc[cens, "s_month"]
    d.loc[cens, "d_hi"] = np.inf
    d.loc[cens, "d_censored"] = True
    # C - E with the L_C rules (plan 7.4): observed interval, right-censored at T_x - e when In Planung
    d["ce_lo"] = np.nan
    d["ce_hi"] = np.nan
    obs = both & d["c_frac"].notna() & ~d["planned"]
    d.loc[obs, "ce_lo"] = d.loc[obs, "c_frac"] - d.loc[obs, "e_month"] - 1.0
    d.loc[obs, "ce_hi"] = d.loc[obs, "c_frac"] - d.loc[obs, "e_month"]
    pl = both & d["planned"]
    d.loc[pl, "ce_lo"] = T_X - d.loc[pl, "e_month"]
    d.loc[pl, "ce_hi"] = np.inf
    # size class from the registry capacity
    sz = sizes.drop_duplicates("site_id").set_index("site_id")["mw"]
    d["mw"] = d["site_id"].map(sz)
    d["size_class"] = d["mw"].map(_size_class_of)
    return d


def _fit_lognormal_gamma(lo: np.ndarray, hi: np.ndarray) -> dict:
    """Log-normal and gamma fits on the interval-censored likelihood (plan 7.4), by maximum likelihood
    over the positive durations (D >= 1)."""
    out = {}
    def nll_lognorm(p):
        mu, sig = p
        if sig <= 0:
            return 1e12
        a = (np.log(np.maximum(lo, 1e-6)) - mu) / sig
        b = (np.log(np.maximum(np.minimum(hi, 1e6), lo + 1e-6)) - mu) / sig
        return -float(np.log(np.maximum(stats.norm.cdf(b) - stats.norm.cdf(a), 1e-300)).sum())
    def nll_gamma(p):
        k, th = p
        if k <= 0 or th <= 0:
            return 1e12
        c = stats.gamma.cdf(np.minimum(hi, 1e6), k, scale=th) - stats.gamma.cdf(lo, k, scale=th)
        return -float(np.log(np.maximum(c, 1e-300)).sum())
    for name, fn, x0 in (("lognormal", nll_lognorm, [0.0, 1.0]), ("gamma", nll_gamma, [2.0, 4.0])):
        best = optimize.minimize(fn, x0, method="Nelder-Mead", options={"maxiter": 2_000})
        out[f"{name}_params"] = json.dumps([float(v) for v in best.x]) if best.success else ""
    return out


def duration_cells(dint: pd.DataFrame, n_boot: int = 200, seed: int = paths.SEED) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per (technology, size class) cell on D >= 1: the truncation-free NPMLE (durations are not truncated,
    only interval and right censored), P(D <= k) at the registered k, the stall share, the parametric fits
    and the bootstrap draws that feed the scenario stage (draws sampled from the fitted NPMLE, SC10-rounded)."""

    rows, draws = [], []
    rng = np.random.default_rng([seed, 11])
    for (tech, cls), g in dint.groupby(["technology", "size_class"]):
        # plan 7.4 names no colocated exclusion for durations (only H2/H3 use it); the registry_date_exposed
        # and coord_coarse exclusions from the label mapping still apply to date metrics
        ok = g[~g["registry_date_exposed"] & ~g["coord_coarse"]
               & g["d_lo"].notna() & (g["d_lo"] >= 0.0) & ((g["d_hi"] - g["d_lo"]) >= 1.0)]
        # plan 7.4: fits on D >= 1 (the interval must lie at or above one month)
        ok = ok[(ok["d_hi"] >= 1.0)]
        if len(ok) < 3:  # 3: the minimum that still yields a fit; plan 7.4 needs draws for every pipeline cell
            rows.append({"technology": tech, "size_class": cls, "n_sites": len(ok),
                         "status": "not_estimable"})
            continue
        fit = npmle.fit(ok["d_lo"].to_numpy(), ok["d_hi"].to_numpy(), max_iter=200_000, method="squarem")
        row = {"technology": tech, "size_class": cls, "n_sites": len(ok), "status": "estimated",
               "quantity_type": "detected"}
        for k in K_MONTHS:
            row[f"p_complete_{k}"] = _cdf_mid(fit, float(k))
        row["stall_share"] = 1.0 - _cdf_mid(fit, 36.0)
        row.update(_fit_lognormal_gamma(ok["d_lo"].to_numpy(), ok["d_hi"].to_numpy()))
        # the C - E lag summary on the same cell
        ce = ok[ok["ce_lo"].notna()]
        if len(ce) >= N_MIN_CELL:
            fit_ce = npmle.fit(ce["ce_lo"].to_numpy(), ce["ce_hi"].to_numpy(), max_iter=200_000,
                              method="squarem")
            row["c_minus_e_median"] = float(fit_ce.quantile(0.5)) if fit_ce.quantile(0.5) is not None else np.nan
            row["c_minus_e_n"] = len(ce)
        rows.append(row)
        # bootstrap draws from the fitted NPMLE (SC10: rounded to calendar months)
        u = rng.random(n_boot)
        grid = np.arange(0.0, 121.0, 0.5)
        cdf = np.array([np.mean(fit.cdf_bounds(t)) for t in grid])
        cdf = np.maximum.accumulate(np.clip(cdf, 0.0, 1.0))
        drawn = np.interp(u, cdf, grid)
        draws.append(pd.DataFrame({"technology": tech, "size_class": cls,
                                   "draw": np.arange(n_boot), "duration_months": np.rint(drawn)}))
    return pd.DataFrame(rows), pd.concat(draws, ignore_index=True) if draws else pd.DataFrame(
        columns=["technology", "size_class", "draw", "duration_months"])


# --------------------------------------------------------------------------- SC9 tables


def sc9_tables(det: pd.DataFrame, frame: pd.DataFrame, blocks: pd.Series) -> dict[str, pd.DataFrame]:
    """The SC9 tables for the scenario machinery, from the Track A frozen timeline: the per-site-month
    posterior table (p_construction = P(z in {Cl, UC}), observed capacity, federal state, block), the
    pipeline table (sites with a detected start) and the empty unmatched-areas table (no scan yet)."""
    d = frame.merge(det, on=["site_id", "technology"], how="inner", validate="one_to_one")
    d["capacity_mw"] = d["power_kw"] / 1e3
    d["capacity_mwh"] = d["usable_kwh"].fillna(0) / 1e3  # PV sites carry no storage energy; 0, not NaN
    d["block_id"] = d["site_id"].map(blocks)
    rows, pipe = [], []
    for _, r in d.iterrows():
        months = r["months"]
        p_con = r["p_construction"]
        for m, p in zip(months, p_con, strict=True):
            rows.append({"site_id": r["site_id"], "month": pd.Period(m, "M").to_timestamp(),
                        "p_construction": float(p), "capacity_mw": float(r["capacity_mw"]),
                        "capacity_mwh": float(r["capacity_mwh"]), "technology": r["technology"],
                        "state": r["bundesland"] if isinstance(r["bundesland"], str) else "unknown",
                        "block_id": r["block_id"]})
        if r["s_status"] == "detected" and np.isfinite(r["s_month"]):
            start = pd.Timestamp(year=int(r["s_month"]) // 12, month=int(r["s_month"]) % 12 + 1, day=1)
            pipe.append({"site_id": r["site_id"], "start_month": start,
                         "capacity_mw": float(r["capacity_mw"]),
                         "capacity_mwh": float(r["capacity_mwh"]), "technology": r["technology"]})
    posteriors = pd.DataFrame(rows)
    pipeline = pd.DataFrame(pipe, columns=["site_id", "start_month", "capacity_mw", "capacity_mwh",
                                           "technology"])
    unmatched = pd.DataFrame(columns=["site_id", "area_m2", "commissioning_year", "technology", "track"])
    return {"site_state_posteriors": posteriors, "pipeline_sites": pipeline,
            "discovered_unmatched_areas": unmatched}


# --------------------------------------------------------------------------- orchestration


def _exclusions_table(frame: pd.DataFrame, det: pd.DataFrame) -> pd.DataFrame:
    """The plan 7.3 exclusion counts per technology, from the frame against the decoded starts."""
    d = frame.merge(det, on=["site_id", "technology"], how="left", validate="one_to_one")
    rows = []
    for tech, g in d.groupby("technology"):
        n = len(g)
        rows.append({
            "technology": tech, "n_frame": n,
            "n_no_start": int((g["s_status"] != "detected").sum()),
            "n_start_before_series": int((g["s_status"] == "before_series").sum()),
            "n_colocated": int(g["colocated"].sum()),
            "n_registry_date_exposed": int(g["registry_date_exposed"].sum()),
            "n_coord_coarse": int(g["coord_coarse"].sum()),
            "n_no_registry_dates": int(g["reg_registration_date_first"].isna().sum()),
            "n_pre_registry": int((g["pre_registry"]).sum()) if "pre_registry" in g else 0,
            "n_planned": int(g["reg_status"].fillna("").eq("In Planung").sum()),
            "quantity_type": "observed (registry and label counts)",
        })
    return pd.DataFrame(rows)


def run(freeze_path: Path | None = None, n_boot: int = B_BOOT, seed: int = paths.SEED
        ) -> dict[str, pd.DataFrame]:
    """Plan step 6: registry join, H3, the plan 7.4 durations and the SC9 tables. Runs once; every
    aggregate goes to `results/timeline`, every per-site table to `data/processed/timeline`."""
    guard.require_model_freeze(freeze_path)
    inp = phase4.load_real_inputs()
    splits_all = phase4.validate_splits(inp.splits)
    usable, _ = phase4.dop_usability(inp)
    lab = {t: label_sources.assemble(inp.labels_dir, splits_all, t, inp.labeller_id, inp.rehearsal,
                                    unusable_dop=usable) for t in ("A", "B")}
    keys = inp.features[["site_id", "month"]]
    from bo.models.targets import (  # the same mapping the single run uses
        PRIMARY_MAPPING,
        monthly_targets,
    )

    tgt = {t: monthly_targets(lab[t], keys, **PRIMARY_MAPPING) for t in ("A", "B")}
    folds = splits_all.set_index("queue_id")["fold"].astype(int)
    blocks = splits_all.set_index("queue_id")["block_id"]
    registry = pd.read_parquet(paths.PROCESSED / "registry" / "registry_sites.parquet")
    queue_strata = pd.read_parquet(paths.PROCESSED / "labels" / "queue_round1_strata.parquet")
    frame = h3_frame(registry, queue_strata, lab["B"])
    # the registry writes "ground_pv", the design technology is "pv" (design.TECHNOLOGIES)
    frame["technology"] = frame["technology"].map({"battery": "battery", "ground_pv": "pv"}).fillna(
        frame["technology"])
    tech_map = dict(zip(frame["site_id"], frame["technology"]))
    cfgs = frozen_timeline_configs(freeze_path)
    meta = pd.read_csv(paths.RESULTS / "models" / "phase4_timeline_config.csv")
    spatial_only_of = {}
    for tech in design.TECHNOLOGIES:
        for track in ("A", "B"):
            m = meta[(meta["technology"] == tech) & (meta["track"] == track)]
            spatial_only_of[(tech, track)] = bool(len(m)) and m["guard"].iloc[0].startswith("spatial only")
    det = fit_and_decode(inp, tgt, folds, cfgs, tech_map, spatial_only_of)

    # --- H3 on the primary track (A), the sensitivity on B
    leads = {t: assemble_leads(frame, det[t], blocks) for t in ("A", "B")}
    exclusions = _exclusions_table(frame, det["A"])
    cells = []
    for track in ("A", "B"):
        lf = leads[track]
        for tech in design.TECHNOLOGIES:
            g = lf[lf["technology"] == tech]
            for lead, fitfn in (("L_R", fit_lr_cell), ("L_C", fit_lc_cell)):
                try:
                    fit = fitfn(g)
                    out = cell_outcomes(fit.marginal(1) if lead == "L_C" else fit)
                    elig_mask = (g["primary_cohort"] & ~g["colocated"] & ~g["registry_date_exposed"]
                                 & ~g["coord_coarse"])
                    elig = g[elig_mask & (g["lr_ok"] if lead == "L_R" else g["lc_observed"])]
                    if lead == "L_C":
                        sd = mixture_sd(np.asarray(elig["lc_lo"], float),
                                        np.asarray(elig["lc_hi"], float),
                                        np.asarray(elig["v"], float), trunc=False, seed=seed)
                    else:
                        sd = mixture_sd(np.asarray(elig["lr_lo"], float),
                                        np.asarray(elig["lr_hi"], float),
                                        np.asarray(elig["v"], float), trunc=True, seed=seed)
                    cells.append({"track": track, "technology": tech, "lead": lead,
                                  "n_sites": len(elig), "sd_mixture": sd,
                                  "quantity_type": "detected", **out})
                except ValueError as err:
                    cells.append({"track": track, "technology": tech, "lead": lead, "status":
                                  "not_estimable", "reason": str(err), "quantity_type": "detected"})
    boot = lead_cells_bootstrap(leads["A"], n_boot=n_boot, seed=seed)
    cell_table = pd.DataFrame(cells)
    if len(boot):
        boot_out = _interval_outcomes(boot)
        boot_df = pd.DataFrame(boot_out)
        # merge the interval columns onto the primary cells
        key = ["technology", "lead"]
        prim = cell_table[cell_table["track"] == "A"].merge(boot_df, on=key, how="left",
                                                            suffixes=("", "_boot"))
        for col in ("median", "p_lead_lt_0", "p_lead_eq_0", "p_lead_gt_0", "iqr_lo", "iqr_hi"):
            lo95 = f"{col}_lo_0.95"
            hi95 = f"{col}_hi_0.95"
            lo9875 = f"{col}_lo_0.9875"
            if lo95 in prim.columns:
                prim[f"{col}_lo"] = prim[lo95]
                prim[f"{col}_hi"] = prim[hi95]
                prim[f"{col}_lo_adjusted"] = prim[lo9875]
                prim[f"{col}_hi_adjusted"] = prim[f"{col}_hi_0.9875"]
        prim["decision"] = prim.apply(_decision, axis=1)
        cell_table = pd.concat([prim, cell_table[cell_table["track"] == "B"]], ignore_index=True)

    # --- durations (plan 7.4) on the primary track's leads table (has the registry date columns)
    dint = duration_intervals(det["A"], leads["A"], inp.sizes)
    dur_sum, dur_draws = duration_cells(dint, n_boot=max(200, n_boot // 10), seed=seed)

    # --- the SC9 tables (Track A)
    sc9 = sc9_tables(det["A"], frame, blocks)

    # --- the observed registry lag R - C as the reference (plan 7.3 secondary)
    ref = leads["A"][leads["A"]["r_frac"].notna()].copy()
    ref["registry_lag_days"] = (ref["reg_registration_date_first"] - ref["reg_commissioning_date_first"]).dt.days
    lag_rows = []
    for tech, g in ref.groupby("technology"):
        ok = g[g["registry_lag_days"].notna() & ~g["pre_registry"]]
        late = ok[ok["registry_lag_days"] > 31]
        lag_rows.append({"technology": tech, "n_sites": len(ok),
                        "median_lag_days": float(ok["registry_lag_days"].median()) if len(ok) else np.nan,
                        "n_late_over_31_days": len(late),
                        "share_late_over_31_days": len(late) / len(ok) if len(ok) else np.nan,
                        "quantity_type": "observed (registry dates)"})
    registry_lag = pd.DataFrame(lag_rows)

    # --- write
    OUT.mkdir(parents=True, exist_ok=True)
    SC9_DIR.mkdir(parents=True, exist_ok=True)
    per_site = leads["A"][["site_id", "technology", "stratum", "s_status", "s_month", "v", "r_frac",
                           "c_frac", "planned", "pre_registry", "primary_cohort", "lr_ok", "lr_lo",
                           "lr_hi", "lc_lo", "lc_hi", "colocated", "registry_date_exposed",
                           "coord_coarse", "block_id"]]
    per_site.to_parquet(SC9_DIR / "h3_leads_per_site.parquet", index=False)
    dint.to_parquet(SC9_DIR / "duration_intervals_per_site.parquet", index=False)
    for name, df in sc9.items():
        df.to_parquet(SC9_DIR / f"{name}.parquet", index=False)
    cell_table.to_csv(OUT / "h3_primary_cells.csv", index=False)
    exclusions.to_csv(OUT / "h3_exclusions.csv", index=False)
    dur_sum.to_csv(OUT / "duration_summary.csv", index=False)
    dur_draws.to_parquet(paths.RESULTS / "timeline" / "duration_draws.parquet", index=False)
    registry_lag.to_csv(OUT / "h3_registry_lag.csv", index=False)
    if len(boot):
        boot.to_csv(OUT / "h3_bootstrap_replicates.csv", index=False)
    return {"cells": cell_table, "exclusions": exclusions, "durations": dur_sum,
            "registry_lag": registry_lag, "sc9": {k: len(v) for k, v in sc9.items()}}


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Plan step 6: registry join and H3 (runs once)")
    ap.add_argument("--n-boot", type=int, default=B_BOOT)
    ap.add_argument("--seed", type=int, default=paths.SEED)
    args = ap.parse_args(argv)
    res = run(n_boot=args.n_boot, seed=args.seed)
    cols = [c for c in ("track", "technology", "lead", "n_sites", "median", "status", "reason",
                        "decision") if c in res["cells"].columns]
    print(res["cells"][cols].to_string(index=False))
    print(res["durations"][["technology", "size_class", "n_sites", "status"]].to_string(index=False))
    print("SC9 tables:", res["sc9"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
