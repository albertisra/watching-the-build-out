"""Phase 4 hook from labels and features to the timeline comparison of plan 7.2 (HMM primary, BOCPD secondary).

The timeline models are `bo.timeline` (owner: changepoint-statistician). This module only wires them to the Phase 4
data: label phase sequences from `bo.models.targets` (states 0 U .. 3 Co, -1 where a bracket masks the month),
standardisation and series from `bo.timeline.adapter`, supervised MAP fit (`hmm.fit_supervised`), decoding
(forward-backward marginals, `events.estimate_event`), BOCPD with HMM segment labelling, and the bracket error of
plan 7.2 (`events.bracket_error`) against the label bracket of each event.

* Events: S = first month with state >= 1 (construction start), E = first month with state 3 (completion). The
  label bracket is the [lo, hi] month-index interval of `targets.level_onsets` with brackets ``"unknown"``.
* Population (plan 7.2, 2.6, decision item 3): present, non-co-located targets with the event inside the series;
  items flagged ``registry_date_exposed`` or ``coord_coarse`` are excluded from date metrics.
* Tuning (plan 4.4): J = mean of min(|e_S|, 12) + min(|e_E|, 12), misses count 12; forward selection of at most 6
  features from a candidate list and the BOCPD grid, both on development folds and months up to DEV_END only
  (inner folds = development folds). Ties go to the simpler setting.
* Track B fusion (plan 6.3): in a month with a DOP flight the reading r = 1{dop_p_<tech> >= 0.5} adds the emission
  log P(r | state), with P(r = 1 | state) estimated on development flights (Beta(1, 1) smoothing).

Every output is detected. Registry dates never enter: inputs pass `adapter.to_series` (allow-list guard).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd
from scipy.special import logsumexp

from bo.labelling.schema import month_index
from bo.timeline import bocpd, events, hmm
from bo.timeline.adapter import fit_standardiser, to_series

from . import design
from .guards import assert_no_test_fold
from .targets import TECH_CODE, date_metric_eligible, level_onsets

CAP = 12.0
DEV_LAST = f"{design.DEV_END:%Y-%m}"


@dataclass(frozen=True)
class TimelineConfig:
    technology: str
    features: tuple[str, ...]
    track: str = "A"
    bocpd: bocpd.BocpdConfig = field(default_factory=bocpd.BocpdConfig)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["bocpd"] = asdict(self.bocpd)
        return d

    def component(self) -> str:
        return f"timeline_{self.technology}_track{self.track}"


# ---------------------------------------------------------------------------------------------------- labels


EVENT_LEVEL = {"S": 0, "S_prime": 1, "E": 2}  # index into targets.level_onsets (state >= 1, >= 2, = 3)


def label_brackets(labels: pd.DataFrame, technology: str, brackets: str = "unknown") -> pd.DataFrame:
    """Per labelled item with `technology` active: [lo, hi] month-index brackets of S, S' (entry to UC, plan 7.2
    secondary and S5) and E (inf outside series). ``brackets="midpoint"`` gives the plan 5 / S4 point brackets."""
    from bo.labelling.schema import active_techs

    code = TECH_CODE[technology]
    cols = ["site_id", *[f"{e}_{b}" for e in EVENT_LEVEL for b in ("lo", "hi")]]
    rows = []
    for _, r in labels.iterrows():
        if code not in active_techs(r["site_class"], str(r.get("colocated", "") or "none")):
            continue
        on = level_onsets(r, code, brackets)
        row = {"site_id": r["site_id"]}
        for e, k in EVENT_LEVEL.items():
            row[f"{e}_lo"], row[f"{e}_hi"] = on[k]
        rows.append(row)
    return pd.DataFrame(rows, columns=cols)


def date_population(targets: pd.DataFrame, technology: str, colocated: bool = False) -> set[str]:
    """Targets eligible for date metrics: present, no exclusion flag (decision item 3), and not co-located (plan
    7.2; ``colocated=True`` gives the co-located targets for their separate report, plan 2.6)."""
    t = targets[(targets["technology"] == technology) & targets["present"].astype(bool)
                & (targets["colocated_target"].astype(bool) == colocated)]
    return set(t.loc[date_metric_eligible(t), "site_id"])


def date_exclusions(targets: pd.DataFrame, technology: str, sites: Sequence[str] | None = None) -> dict:
    """Counts of present targets of `technology` (in `sites` if given) by H2 population rule (review m7):
    co-located, ``registry_date_exposed``, ``coord_coarse`` (a target can carry several), and the eligible rest."""
    t = targets[(targets["technology"] == technology) & targets["present"].astype(bool)]
    if sites is not None:
        t = t[t["site_id"].isin(list(sites))]
    t = t.drop_duplicates("site_id")
    elig = date_metric_eligible(t)
    co = t["colocated_target"].astype(bool)
    return {"technology": technology, "n_present": len(t), "n_colocated": int(co.sum()),
            "n_registry_date_exposed": int(t["registry_date_exposed"].eq(True).sum()),
            "n_coord_coarse": int(t["coord_coarse"].eq(True).sum()),
            "n_eligible_not_colocated": int((elig & ~co).sum()), "n_eligible_colocated": int((elig & co).sum())}


def _states(t: pd.DataFrame, axis: pd.PeriodIndex) -> np.ndarray:
    s = pd.Series(t["state"].to_numpy(), index=pd.PeriodIndex(pd.to_datetime(t["month"]), freq="M"))
    return s.reindex(axis).fillna(-1).astype(int).to_numpy()


# ---------------------------------------------------------------------------------------------------- models


@dataclass
class FittedTimeline:
    cfg: TimelineConfig
    params: hmm.HmmParams
    standardiser: object
    dop_conf: np.ndarray | None = None  # (4,) P(r = 1 | state)


def _series(features: pd.DataFrame, sites: Sequence[str], cfg: TimelineConfig, std, end: str | None):
    f = features[features["site_id"].isin(list(sites))][["site_id", "month", *cfg.features]]
    return {s.site_id: s for s in to_series(f, list(cfg.features), standardiser=std, end=end)}


def dop_confusion(slot: pd.DataFrame, targets: pd.DataFrame, technology: str, sites: Sequence[str]) -> np.ndarray:
    """P(r = 1 | state k) on development flights up to DEV_END, Beta(1, 1) smoothing."""
    s = slot[slot["site_id"].isin(list(sites)) & (slot["flight_month"] <= design.DEV_END)]
    t = targets[targets["technology"] == technology][["site_id", "month", "state"]]
    m = s.merge(t, left_on=["site_id", "flight_month"], right_on=["site_id", "month"]).dropna(subset=["state"])
    r = m[f"dop_p_{technology}"] >= 0.5
    out = np.empty(hmm.N_STATES)
    for k in range(hmm.N_STATES):
        sel = m["state"].astype(int) == k
        out[k] = (r[sel].sum() + 1) / (sel.sum() + 2)
    return out


def fit_timeline(features: pd.DataFrame, targets: pd.DataFrame, folds: dict[str, int], sites: Sequence[str],
                 cfg: TimelineConfig, slot: pd.DataFrame | None = None, spatial_only: bool = False
                 ) -> FittedTimeline:
    """Supervised MAP HMM on `sites` (development folds only), months up to DEV_END unless `spatial_only`
    (plan 4.3 branch 3)."""
    assert_no_test_fold([folds[s] for s in sites], "timeline fit")
    end = None if spatial_only else DEV_LAST
    rows = features[features["site_id"].isin(list(sites))]
    std = fit_standardiser(rows[["site_id", "month", *cfg.features]], list(cfg.features), folds,
                           last_month=end or f"{design.D_END:%Y-%m}")
    ser = _series(features, sites, cfg, std, end)
    tt = targets[(targets["technology"] == cfg.technology) & targets["site_id"].isin(list(ser))]
    by_site = dict(tuple(tt.groupby("site_id")))
    xs, zs = [], []
    for sid, s in ser.items():
        if sid not in by_site:
            continue
        z = _states(by_site[sid], s.months)
        if (z >= 0).any():
            xs.append(s.x)
            zs.append(z)
    if not xs:
        raise ValueError(f"{cfg.component()}: no labelled phase sequence in the fitting sites")
    params = hmm.fit_supervised(xs, zs)
    conf = dop_confusion(slot, targets, cfg.technology, sites) if (cfg.track == "B" and slot is not None) else None
    return FittedTimeline(cfg, params, std, conf)


def _extra_emission(ft: FittedTimeline, slot: pd.DataFrame | None, site: str, axis: pd.PeriodIndex) -> np.ndarray:
    extra = np.zeros((len(axis), hmm.N_STATES))
    if ft.dop_conf is None or slot is None:
        return extra
    s = slot[slot["site_id"] == site]
    for _, r in s.iterrows():
        per = pd.Period(pd.Timestamp(r["flight_month"]), "M")
        if per in axis:
            i = axis.get_loc(per)
            read = r[f"dop_p_{ft.cfg.technology}"] >= 0.5
            extra[i] = np.log(ft.dop_conf if read else 1 - ft.dop_conf)
    return extra


def _forward_backward(le: np.ndarray, p: hmm.HmmParams) -> np.ndarray:
    """Smoothed marginals for a given (T, K) log emission (same recursion as `hmm.forward_backward`)."""
    with np.errstate(divide="ignore"):
        la = np.log(p.transmat)
        lpi = np.log(p.pi)
    t_len = le.shape[0]
    alpha = np.empty((t_len, hmm.N_STATES))
    alpha[0] = lpi + le[0]
    for t in range(1, t_len):
        alpha[t] = logsumexp(alpha[t - 1][:, None] + la, axis=0) + le[t]
    beta = np.zeros((t_len, hmm.N_STATES))
    for t in range(t_len - 2, -1, -1):
        beta[t] = logsumexp(la + (le[t + 1] + beta[t + 1])[None, :], axis=1)
    return np.exp(alpha + beta - logsumexp(alpha[-1]))


def decode(ft: FittedTimeline, features: pd.DataFrame, sites: Sequence[str], slot: pd.DataFrame | None = None,
           methods: Sequence[str] = ("hmm", "bocpd"), event_names: Sequence[str] = ("S", "E")) -> pd.DataFrame:
    """Detected events (S, E, optionally S_prime) per site and method, as absolute month indices
    (`schema.month_index`). ``slot=None`` for a Track B model decodes without the DOP emission (M16)."""
    ser = _series(features, sites, ft.cfg, ft.standardiser, None)
    rows = []
    for sid, s in ser.items():
        extra = _extra_emission(ft, slot, sid, s.months)
        base = np.array([month_index(f"{m:%Y-%m}") for m in s.months])

        def le_fn(x, _extra=extra):
            return hmm.log_emission(x, ft.params) + _extra

        for method in methods:
            if method == "hmm":
                gamma = _forward_backward(le_fn(s.x), ft.params)
                est = {e: events.estimate_event(gamma, e) for e in event_names}
            else:
                res = bocpd.run(s.x, ft.cfg.bocpd)
                cps = bocpd.changepoints(res, ft.cfg.bocpd.lag, ft.cfg.bocpd.tau)
                path = bocpd.label_segments(s.x, cps, le_fn)
                est = {e: events.estimate_from_path(path, e) for e in event_names}
            row = {"site_id": sid, "technology": ft.cfg.technology, "track": ft.cfg.track, "method": method}
            for e, v in est.items():
                row[f"{e}_status"] = v.status
                row[f"{e}_month"] = float(base[v.median]) if v.median is not None else float("nan")
                row[f"{e}_first"] = float(base[0])
                row[f"{e}_last"] = float(base[-1])
            rows.append(row)
    return pd.DataFrame(rows)


def bracket_errors(det: pd.DataFrame, brackets: pd.DataFrame) -> pd.DataFrame:
    """Signed bracket errors (plan 7.2) per site, method and event; events outside the series are dropped. Events
    are those decoded in `det` (``S``, ``E``, optionally ``S_prime``, scored against the struct bracket)."""
    m = det.merge(brackets, on="site_id", how="inner")
    evs = [e for e in EVENT_LEVEL if f"{e}_status" in det.columns]
    rows = []
    for _, r in m.iterrows():
        for e in evs:
            lo, hi = r[f"{e}_lo"], r[f"{e}_hi"]
            if not (math.isfinite(lo) and math.isfinite(hi)) or lo < r[f"{e}_first"] or hi > r[f"{e}_last"]:
                continue  # event outside the (possibly truncated) series: not in the H2 population
            if r[f"{e}_status"] == "before_series":
                d = r[f"{e}_first"]
            elif r[f"{e}_status"] == "not_detected":
                d = None
            else:
                d = r[f"{e}_month"]
            err = events.bracket_error(d, lo, hi)
            rows.append({"site_id": r["site_id"], "technology": r["technology"], "track": r["track"],
                         "method": r["method"], "event": e, "error": err,
                         "capped_abs_error": events.capped_abs_error(err, CAP), "detected": d is not None,
                         "event_in_holdout": hi >= month_index(f"{design.H_START:%Y-%m}")})
    return pd.DataFrame(rows, columns=["site_id", "technology", "track", "method", "event", "error",
                                       "capped_abs_error", "detected", "event_in_holdout"])


def objective_j(err: pd.DataFrame, method: str = "hmm") -> float:
    """Plan 4.4: mean over targets of min(|e_S|, 12) + min(|e_E|, 12); a missing event counts 12."""
    e = err[err["method"] == method]
    if e.empty:
        return float("inf")
    w = e.pivot_table(index="site_id", columns="event", values="capped_abs_error", aggfunc="first")
    for ev in ("S", "E"):
        if ev not in w:
            w[ev] = np.nan
    return float((w["S"].fillna(CAP) + w["E"].fillna(CAP)).mean())


def _inner_j(features, targets, labels_br, folds, dev_sites, cfg, slot, spatial_only, method="hmm") -> float:
    errs = []
    dev_folds = sorted({folds[s] for s in dev_sites})
    for k in dev_folds:
        tr = [s for s in dev_sites if folds[s] != k]
        te = [s for s in dev_sites if folds[s] == k]
        if not tr or not te:
            continue
        try:
            ft = fit_timeline(features, targets, folds, tr, cfg, slot, spatial_only)
        except ValueError:
            continue
        sub = features if spatial_only else features[features["month"] <= design.DEV_END]
        errs.append(bracket_errors(decode(ft, sub, te, slot, methods=(method,)), labels_br))
    return objective_j(pd.concat(errs), method) if errs else float("inf")


def tune(features: pd.DataFrame, targets: pd.DataFrame, labels_br: pd.DataFrame, folds: dict[str, int],
         dev_sites: Sequence[str], base: TimelineConfig, candidates: Sequence[str], slot=None,
         spatial_only: bool = False, max_features: int = 6,
         bocpd_grid: Sequence[bocpd.BocpdConfig] | None = None) -> tuple[TimelineConfig, pd.DataFrame]:
    """Forward selection on J (HMM), then the BOCPD grid on J (BOCPD), on development folds only."""
    assert_no_test_fold([folds[s] for s in dev_sites], "timeline tuning")
    log, chosen, best_j = [], [], float("inf")
    while len(chosen) < max_features:
        step = []
        for c in candidates:
            if c in chosen:
                continue
            cfg = TimelineConfig(base.technology, (*chosen, c), base.track, base.bocpd)
            j = _inner_j(features, targets, labels_br, folds, dev_sites, cfg, slot, spatial_only)
            step.append((j, len(step), c))
            log.append({"stage": "forward_selection", "features": "+".join(cfg.features), "J": j})
        if not step:
            break
        j, _, c = min(step)
        if not j < best_j:
            break
        chosen.append(c)
        best_j = j
    if not chosen:
        raise ValueError(f"timeline tuning for {base.technology}: no feature set gives a finite J")
    cfg = TimelineConfig(base.technology, tuple(chosen), base.track, base.bocpd)
    grid = list(bocpd_grid) if bocpd_grid is not None else [
        bocpd.BocpdConfig(beta0=b, lam=lam, lag=k, tau=t) for b in bocpd.BETA0_GRID for lam in bocpd.LAMBDA_GRID
        for k in bocpd.LAG_GRID for t in bocpd.TAU_GRID]
    best = (float("inf"), 0, cfg.bocpd)
    for i, bc in enumerate(grid):
        c2 = TimelineConfig(cfg.technology, cfg.features, cfg.track, bc)
        j = _inner_j(features, targets, labels_br, folds, dev_sites, c2, slot, spatial_only, method="bocpd")
        log.append({"stage": "bocpd_grid", "features": "+".join(cfg.features), "J": j, **asdict(bc)})
        if j < best[0]:
            best = (j, i, bc)
    return TimelineConfig(cfg.technology, cfg.features, cfg.track, best[2]), pd.DataFrame(log)


def training_base(targets: pd.DataFrame, labels_br: pd.DataFrame, dev_sites: Sequence[str], technology: str
                  ) -> dict:
    """Plan 4.3 / A85: labelled starts and completions in development folds with event month up to DEV_END."""
    dev_end = month_index(DEV_LAST)
    b = labels_br[labels_br["site_id"].isin(list(dev_sites))]
    n_s = int((np.isfinite(b["S_hi"]) & (b["S_hi"] <= dev_end)).sum())
    n_e = int((np.isfinite(b["E_hi"]) & (b["E_hi"] <= dev_end)).sum())
    return {"technology": technology, "n_starts": n_s, "n_completions": n_e, "required": 40,
            "met": n_s >= 40 and n_e >= 40}


def summarise_errors(err: pd.DataFrame, by: Sequence[str] = ("technology", "track", "method", "event")
                     ) -> pd.DataFrame:
    rows = []
    for key, g in err.groupby(list(by)):
        a = g["error"].abs().to_numpy()
        rows.append({**dict(zip(by, key, strict=True)), "n": len(g), "mdae": float(np.median(a)),
                     "share_within_0": float((a <= 0).mean()), "share_within_1": float((a <= 1).mean()),
                     "share_within_2": float((a <= 2).mean()), "share_within_3": float((a <= 3).mean()),
                     "share_missed": float((~g["detected"]).mean()),
                     "signed_bias_median": float(np.median(g.loc[np.isfinite(g["error"]), "error"]))
                     if np.isfinite(g["error"]).any() else float("nan"), "quantity_type": "detected"})
    return pd.DataFrame(rows)
