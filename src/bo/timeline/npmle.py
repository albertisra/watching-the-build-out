"""Self-consistency NPMLE for interval-censored, right-censored and truncated data on the real line (plan 7.3).

Each observation i has a censoring interval A_i = (l_i, r_i] that contains the true value (r_i = +inf for
right censoring) and a truncation interval B_i = (u_i, v_i] that contains A_i: the observation entered the
sample only because its value fell in B_i. Right truncation (registry sites satisfy R <= T_x, so
L <= T_x - S) is B_i = (-inf, tau_i].

Support (fixed 2026-11-19, ``results/timeline/simulation_diagnosis.md`` Section 6): innermost intervals
(e_k, e_k+1] whose left end is some l_i or some right truncation bound v_i, and whose right end is some r_i
or some left truncation bound u_i. In words, the sets A_i and the complements of the truncation sets
B_i^c = (-inf, u_i] and (v_i, inf) together define the elementary intervals. Reason: inside a region where
every alpha_ij is constant, moving mass to the right of a right truncation bound v_i (or to the left of a
left truncation bound u_i) leaves every A_i probability unchanged and never increases any B_i probability,
so it never lowers the likelihood. A support built from the A_i only (the version before 2026-11-19,
``support="censoring_only"``) cannot do this and is not the NPMLE when truncation bounds fall inside such a
region: with right truncation plus right censoring it piled the upper tail onto the last A_i interval and
biased F upwards by about 0.01 (3 MC SE). Literature: Turnbull (1976); a correction by Frydman (1994) is
cited as SECONDARY in ``docs/research/bocpd.md`` row 24 and its exact statement is not verified here; the
argument above and the likelihood comparison in the diagnosis carry the fix. Values may be negative:
nothing assumes positive support.

Update (Turnbull 1976): with alpha_ij = 1[q_j in A_i], beta_ij = 1[q_j in B_i],
  p_j <- sum_i [ alpha_ij p_j / sum_k alpha_ik p_k + (1 - beta_ij) p_j / sum_k beta_ik p_k ] / M,
where M normalises. The second term adds the "ghost" observations lost to truncation.
Mass in a support interval that no B_i contains is not identified; ``identified`` flags it and the
caller must report such tail quantities as bounds.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass

import numpy as np


@dataclass
class Npmle:
    left: np.ndarray  # support interval left ends
    right: np.ndarray  # support interval right ends
    p: np.ndarray  # mass per support interval
    identified: np.ndarray  # bool, support interval lies in at least one truncation interval
    n_iter: int
    converged: bool
    log_lik: float

    def cdf_bounds(self, t: float) -> tuple[float, float]:
        """Lower and upper bounds of F(t): mass inside an interval straddling t is undetermined."""
        lo = float(self.p[self.right <= t].sum())
        hi = float(self.p[self.left < t].sum())
        return lo, hi

    def cdf(self, t: float) -> float:
        """F(t) with each interval's mass placed at its right end (the lower bound)."""
        return self.cdf_bounds(t)[0]

    def quantile(self, q: float) -> float:
        """Smallest right end with F >= q (right end convention); inf if not reached."""
        c = np.cumsum(self.p)
        idx = np.flatnonzero(c >= q - 1e-12)
        return float(self.right[idx[0]]) if idx.size else float("inf")


def innermost_intervals(lo: np.ndarray, hi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    lset = set(np.asarray(lo, float).tolist())
    rset = set(np.asarray(hi, float).tolist())
    pts = np.array(sorted(lset | rset))
    keep_l, keep_r = [], []
    for a, b in itertools.pairwise(pts):
        if a in lset and b in rset:
            keep_l.append(a)
            keep_r.append(b)
    return np.array(keep_l), np.array(keep_r)


def _em_map(a_f: np.ndarray, b_f: np.ndarray, truncated: bool):
    """Return the self-consistency map p -> F(p) and the log-likelihood for fixed design matrices."""

    def em(p: np.ndarray) -> np.ndarray:
        # matrix-vector form of sum_i alpha_ij / (alpha_i . p) and sum_i (1 - beta_ij) / (beta_i . p)
        num = (a_f.T @ (1.0 / (a_f @ p))) * p
        if truncated:
            w = 1.0 / (b_f @ p)
            num = num + (w.sum() - b_f.T @ w) * p
        return num / num.sum()

    def loglik(p: np.ndarray) -> float:
        with np.errstate(divide="ignore"):
            return float(np.sum(np.log(a_f @ p)) - np.sum(np.log(b_f @ p)))

    return em, loglik


def support_intervals(lo, hi, trunc_lo=None, trunc_hi=None, support: str = "truncation_aware"
                      ) -> tuple[np.ndarray, np.ndarray]:
    """Candidate support intervals. ``truncation_aware`` (default): left ends from {l_i} and finite {v_i},
    right ends from {r_i} and finite {u_i}. ``censoring_only``: the pre-2026-11-19 construction from the A_i
    only, kept for the diagnosis. ``all_elementary``: every interval between adjacent endpoints (a superset of
    any valid support), used as the likelihood oracle in tests and in the diagnosis."""
    lo = np.asarray(lo, float)
    hi = np.asarray(hi, float)
    if support == "censoring_only":
        return innermost_intervals(lo, hi)
    if support == "all_elementary":  # every interval between adjacent finite endpoints: a slow oracle for tests
        ends = [lo, hi] + [np.asarray(t, float) for t in (trunc_lo, trunc_hi) if t is not None]
        pts = np.unique(np.concatenate(ends))
        pts = pts[np.isfinite(pts)]
        edges = np.r_[[-np.inf] if np.isneginf(lo).any() else [], pts, [np.inf] if np.isposinf(hi).any() else []]
        return edges[:-1], edges[1:]
    if support != "truncation_aware":
        raise ValueError("support must be 'truncation_aware', 'censoring_only' or 'all_elementary'")
    extra_l = np.empty(0) if trunc_hi is None else np.asarray(trunc_hi, float)
    extra_r = np.empty(0) if trunc_lo is None else np.asarray(trunc_lo, float)
    extra_l = extra_l[np.isfinite(extra_l)]
    extra_r = extra_r[np.isfinite(extra_r)]
    return innermost_intervals(np.r_[lo, extra_l], np.r_[hi, extra_r])


KKT_TOL = 1e-7


def fit(lo, hi, trunc_lo=None, trunc_hi=None, max_iter: int = 20000, tol: float = 1e-9,
        method: str = "em", support: str = "truncation_aware", prune_eps: float = 1e-12,
        chunk: int = 1000) -> Npmle:
    """NPMLE of the distribution of a real-valued variable from (lo, hi] intervals.

    ``trunc_lo`` / ``trunc_hi`` give (u_i, v_i]; default (-inf, +inf), i.e. no truncation.

    ``method="em"`` (default, analysis plan v1.0 Section 7.3): plain self-consistency, stopped when
    max |p_new - p| < tol. ``method="squarem"``: SQUAREM acceleration (Varadhan and Roland 2008, scheme
    SqS3) of the same map, allowed by plan Section 13 (2026-11-19, P4). Each
    SQUAREM cycle uses two map evaluations for the extrapolation and one stabilising evaluation; the step
    is backtracked towards alpha = -1 (two plain EM steps) until it stays in the simplex, and falls back
    to two plain EM steps if the log-likelihood would fall. It stops when the plain-EM residual
    max |F(p) - p| < tol, i.e. the same fixed-point criterion as ``em``. ``n_iter`` counts map
    evaluations for both methods, so the two are comparable.

    ``support``: see `support_intervals`. ``prune_eps`` and ``chunk``: support reduction (`_solve`), added
    2026-11-19 because the truncation-aware support has many candidate intervals that end with no mass;
    ``converged`` then also requires the stationarity check on every dropped interval.
    """
    if method not in ("em", "squarem"):
        raise ValueError("method must be 'em' or 'squarem'")
    lo = np.asarray(lo, float)
    hi = np.asarray(hi, float)
    n = lo.size
    u = np.full(n, -np.inf) if trunc_lo is None else np.asarray(trunc_lo, float)
    v = np.full(n, np.inf) if trunc_hi is None else np.asarray(trunc_hi, float)
    if np.any(~(lo < hi)):
        raise ValueError("every censoring interval needs lo < hi")
    if np.any(lo < u) or np.any(hi > v):
        raise ValueError("censoring interval outside its truncation interval")
    ql, qr = support_intervals(lo, hi, u, v, support)
    alpha = (lo[:, None] <= ql[None, :]) & (qr[None, :] <= hi[:, None])
    beta = (u[:, None] <= ql[None, :]) & (qr[None, :] <= v[:, None])
    if not alpha.any(axis=1).all():
        raise ValueError("an observation contains no support interval")
    keep = alpha.any(axis=0)  # an interval inside no A_i gets no mass at the fixed point
    ql, qr, alpha, beta = ql[keep], qr[keep], alpha[:, keep], beta[:, keep]
    a_f, b_f = alpha.astype(float), beta.astype(float)
    truncated = not beta.all()
    p, it, converged = _solve(a_f, b_f, truncated, method, max_iter, tol, prune_eps, chunk)
    _, loglik = _em_map(a_f, b_f, truncated)
    return Npmle(ql, qr, p, beta.any(axis=0), it, converged, loglik(p))


def kkt_ratio(a_f: np.ndarray, b_f: np.ndarray, p: np.ndarray, truncated: bool = True) -> np.ndarray:
    """Self-consistency multiplier minus 1 per support interval, D_j / M with D_j the log-likelihood gradient
    and M = sum_i 1 / (beta_i . p). At a stationary point it is 0 where p_j > 0 and at most 0 where p_j = 0."""
    g = a_f.T @ (1.0 / (a_f @ p))
    if not truncated:
        return g / a_f.shape[0] - 1.0
    w = 1.0 / (b_f @ p)
    return (g - b_f.T @ w) / w.sum()


def _solve(a_f, b_f, truncated, method, max_iter, tol, prune_eps, chunk):
    """Run the chosen map with support reduction: every `chunk` map evaluations, intervals whose mass fell
    below `prune_eps` are dropped (the multiplicative map would only shrink them further). At the end the
    dropped intervals must satisfy the stationarity condition (multiplier at most 1 + KKT_TOL), otherwise they
    are put back and the fit continues. ``prune_eps=0`` disables the reduction (one uninterrupted run)."""
    m = a_f.shape[1]
    active = np.ones(m, bool)
    p = np.full(m, 1.0 / m)
    total = 0
    converged = False
    while total < max_iter:
        em, loglik = _em_map(a_f[:, active], b_f[:, active], truncated)
        budget = max_iter - total if prune_eps <= 0 else min(chunk, max_iter - total)
        pa = p[active] / p[active].sum()
        if method == "em":
            pa, it, conv = _run_em(em, pa, budget, tol)
        else:
            pa, it, conv = _run_squarem(em, loglik, pa, budget, tol)
        total += it
        p = np.zeros(m)
        p[active] = pa
        if conv:
            viol = (~active) & (kkt_ratio(a_f, b_f, p, truncated) > KKT_TOL)
            if not viol.any():
                converged = True
                break
            active |= viol
            p[viol] = prune_eps
            p /= p.sum()
            continue
        if prune_eps > 0:
            small = active & (p < prune_eps)
            if small.all() or not small.any():
                continue
            active &= ~small
            p[small] = 0.0
    return p, total, converged


def _run_em(em, p, max_iter, tol):
    converged = False
    it = 0
    for it in range(1, max_iter + 1):
        p_new = em(p)
        if np.max(np.abs(p_new - p)) < tol:
            p = p_new
            converged = True
            break
        p = p_new
    return p, it, converged


def _run_squarem(em, loglik, p, max_iter, tol, max_backtrack: int = 20):
    evals = 0
    ll = loglik(p)
    while evals < max_iter:
        p1 = em(p)
        evals += 1
        r = p1 - p
        if np.max(np.abs(r)) < tol:
            return p1, evals, True
        p2 = em(p1)
        evals += 1
        v = p2 - 2.0 * p1 + p
        nv = np.sqrt(np.sum(v * v))
        if nv == 0.0:
            p, ll = p2, loglik(p2)
            continue
        a = min(-np.sqrt(np.sum(r * r)) / nv, -1.0)
        cand = None
        for _ in range(max_backtrack):
            q = p - 2.0 * a * r + a * a * v
            if np.all(q >= 0.0) and q.sum() > 0:
                cand = q / q.sum()
                break
            a = (a - 1.0) / 2.0
        if cand is None:
            cand = p2
        q = em(cand)  # stabilising step
        evals += 1
        ll_q = loglik(q)
        if not np.isfinite(ll_q) or ll_q < ll - 1e-12 * max(1.0, abs(ll)):
            p, ll = p2, loglik(p2)
        else:
            p, ll = q, ll_q
    return p, evals, False


# ------------------------------------------------------------------ bivariate NPMLE (review phase-4-prep M2)


@dataclass
class Npmle2:
    """Bivariate NPMLE on a product grid of elementary cells. ``p[j, k]`` is the mass of the cell
    (x_left[j], x_right[j]] x (y_left[k], y_right[k]]; mass inside a cell is not located."""

    x_left: np.ndarray
    x_right: np.ndarray
    y_left: np.ndarray
    y_right: np.ndarray
    p: np.ndarray  # shape (len(x_left), len(y_left))
    n_iter: int
    converged: bool
    log_lik: float

    def marginal(self, axis: int) -> Npmle:
        """Marginal distribution of the first (axis 0) or second (axis 1) variable as an ``Npmle``."""
        if axis == 0:
            left, right, p = self.x_left, self.x_right, self.p.sum(axis=1)
        else:
            left, right, p = self.y_left, self.y_right, self.p.sum(axis=0)
        return Npmle(left, right, p, np.ones(p.size, bool), self.n_iter, self.converged, self.log_lik)


def _axis_cells(lo, hi, u, v) -> tuple[np.ndarray, np.ndarray]:
    """Every elementary interval between adjacent finite endpoints of one axis (censoring and truncation
    bounds), plus the infinite end intervals when some censoring interval reaches infinity. Every censoring
    and truncation set is a union of these intervals, so the product grid can represent any likelihood."""
    pts = np.unique(np.concatenate([lo, hi, u, v]))
    pts = pts[np.isfinite(pts)]
    if pts.size == 0:
        return np.array([-np.inf]), np.array([np.inf])
    left = list(pts[:-1])
    right = list(pts[1:])
    if np.isneginf(lo).any():
        left.insert(0, -np.inf)
        right.insert(0, pts[0])
    if np.isposinf(hi).any():
        left.append(pts[-1])
        right.append(np.inf)
    return np.array(left), np.array(right)


def fit_bivariate(lo1, hi1, lo2, hi2, trunc_lo1=None, trunc_hi1=None, trunc_lo2=None, trunc_hi2=None,
                  max_iter: int = 200_000, tol: float = 1e-9, method: str = "squarem",
                  prune_eps: float = 1e-12, chunk: int = 1000) -> Npmle2:
    """NPMLE of a bivariate distribution from rectangle censoring sets A_i = (lo1, hi1] x (lo2, hi2] and
    rectangle truncation sets B_i = (u1, v1] x (u2, v2] (default: no truncation).

    Added 2026-11-19 for review phase-4-prep M2: registry-sampled sites are selected on R <= T_x, which
    truncates the registration lead L_R = R - S at T_x - S but not the commissioning lead L_C = C - S. The
    L_C margin of the joint (L_R, L_C) fit with truncation on the L_R axis is the estimator that carries that
    selection (``results/timeline/review_lc_selection_summary.csv``). Same self-consistency map, SQUAREM
    option and support reduction as `fit`; the support is the product of the per-axis elementary intervals,
    a superset of every maximal intersection, so the fitted cell masses maximise the likelihood.
    """
    arrs = [np.asarray(a, float) for a in (lo1, hi1, lo2, hi2)]
    lo1, hi1, lo2, hi2 = arrs
    n = lo1.size
    full = (np.full(n, -np.inf), np.full(n, np.inf))
    u1 = full[0] if trunc_lo1 is None else np.asarray(trunc_lo1, float)
    v1 = full[1] if trunc_hi1 is None else np.asarray(trunc_hi1, float)
    u2 = full[0] if trunc_lo2 is None else np.asarray(trunc_lo2, float)
    v2 = full[1] if trunc_hi2 is None else np.asarray(trunc_hi2, float)
    if np.any(~(lo1 < hi1)) or np.any(~(lo2 < hi2)):
        raise ValueError("every censoring interval needs lo < hi")
    if np.any(lo1 < u1) or np.any(hi1 > v1) or np.any(lo2 < u2) or np.any(hi2 > v2):
        raise ValueError("censoring rectangle outside its truncation rectangle")
    xl, xr = _axis_cells(lo1, hi1, u1, v1)
    yl, yr = _axis_cells(lo2, hi2, u2, v2)
    a1 = (lo1[:, None] <= xl[None, :]) & (xr[None, :] <= hi1[:, None])
    a2 = (lo2[:, None] <= yl[None, :]) & (yr[None, :] <= hi2[:, None])
    b1 = (u1[:, None] <= xl[None, :]) & (xr[None, :] <= v1[:, None])
    b2 = (u2[:, None] <= yl[None, :]) & (yr[None, :] <= v2[:, None])
    alpha = (a1[:, :, None] & a2[:, None, :]).reshape(n, -1)
    beta = (b1[:, :, None] & b2[:, None, :]).reshape(n, -1)
    if not alpha.any(axis=1).all():
        raise ValueError("an observation contains no support cell")
    keep = alpha.any(axis=0)
    a_f, b_f = alpha[:, keep].astype(float), beta[:, keep].astype(float)
    truncated = not beta[:, keep].all()
    pk, it, converged = _solve(a_f, b_f, truncated, method, max_iter, tol, prune_eps, chunk)
    _, loglik = _em_map(a_f, b_f, truncated)
    p = np.zeros(keep.size)
    p[keep] = pk
    return Npmle2(xl, xr, yl, yr, p.reshape(xl.size, yl.size), it, converged, loglik(pk))
