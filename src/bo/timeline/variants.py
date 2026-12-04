"""Timeline sensitivity variants S3, S15, S16 and S17 of plan Section 11 (owner: changepoint-statistician).

The rules that the plan does not fix are drafted as a Section 13 entry in
``docs/research/timeline_sensitivities.md``; assumptions T1 to T9 in ``docs/assumptions.md`` Part 14.

Variants (``VARIANTS``), each a one-factor change of the frozen primary timeline (assumption M18): same
features, same standardisation rule, same supervised MAP fit on the same development sites and months.

* ``s3_three_state``: U, D, Co. D merges Cl and UC (labels 1 and 2), exit prior Beta(1, 8) (mean dwell
  9 = 3 + 6 months of A72). S' is not defined and not reported.
* ``s3_skip_u_uc``: the four-state chain plus a direct U to UC edge. From U: stay 1 - h_0, to Cl
  h_0 (1 - q), to UC h_0 q; q at its Beta(1, 1) posterior mean (n_skip + 1) / (n_exit_U + 2).
* ``s3_erlang_uc``: UC as three sub-states in series with exit priors Beta(1, 1) each (mean dwell 2, total
  6 months as in A72) and one tied emission. Minimum UC dwell 3 months.
* ``s3_student_t``: four states, diagonal Student-t emissions with 4 degrees of freedom (plan 6.3), same
  location and scale priors; fitted by ECM on the scale-mixture representation.
* ``s3_viterbi``: the primary model, decoded by the Viterbi path instead of the posterior median.
* ``s15_pooled_emissions``: the state emissions are fitted on the development sites of both technologies
  (each site with the phase labels of its own technology, the variant technology's frozen features, one
  standardiser over the pooled rows); transitions and the initial distribution from the own technology only.
* ``s16_hazard_mid``: BOCPD with lambda fixed at the geometric midpoint of the grid {12, 24, 48, 96},
  lambda = 24 sqrt(2) = 33.94 months (hazard 0.0295). beta0, lag and tau are retuned on the development folds
  over their 27-point grid with that lambda (``tune_s16``), by the plan 4.4 objective J.
* ``s17_harmonic``: seasonality removed by a first-order annual harmonic instead of the year-over-year
  difference: every selected ``*_yoy`` feature is replaced by its level column, and each feature gets
  x - a sin(2 pi m / 12) - b cos(2 pi m / 12) (m = calendar month), with (a, b) fitted by least squares per
  technology on labelled-U months of the development fitting sites up to the fitting end month.

Generic engine: hidden states in a chain, each with a reported phase (0 U, 1 Cl, 2 UC, 3 Co) and an emission
group. Labelled sequences are fitted by EM with a label-constrained forward-backward; a sequence the structure
cannot follow is split where the forward reachable set becomes empty, the passed chain states count one exit
each (the rule of ``hmm.split_labels``), and undetermined months inside the bridge are dropped. Missing months
have emission factor 1, partly missing vectors use the observed features; nothing is interpolated.

Circularity guard: feature frames pass ``assert_no_registry_inputs`` (``adapter``); the label frame is read
through ``LABEL_COLUMNS`` only, and its technology column selects rows, never an input. Every fitting site must
lie outside the locked test fold. All outputs are detected quantities.

Run ``uv run python -m bo.timeline.variants`` for the synthetic software check
(``results/timeline/sensitivity_variants_synthetic.csv``).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace

import numpy as np
import pandas as pd
from scipy.special import gammaln, logsumexp

from bo.features.allowlist import FEATURE_COLUMNS
from bo.labelling.schema import month_index
from bo.paths import RESULTS, SEED
from bo.timeline import bocpd, events, hmm
from bo.timeline.adapter import Standardiser, fit_standardiser, to_series
from bo.timeline.guard import TEST_FOLD, assert_no_registry_inputs

LABEL_COLUMNS = ("site_id", "month", "technology", "state")
UND = hmm.UNDETERMINED

# ---------------------------------------------------------------------------------------------- structures


@dataclass(frozen=True)
class Structure:
    name: str
    phase: tuple[int, ...]  # reported phase of each hidden state, chain order
    group: tuple[int, ...]  # emission group of each hidden state
    label_states: tuple[tuple[int, ...], ...]  # hidden states allowed for label phase 0..3
    exit_prior: tuple[tuple[float, float], ...]  # Beta(a, b) on the exit of each non-absorbing hidden state
    skip: bool = False  # direct edge from hidden state 0 to hidden state 2 (U to UC)
    events: tuple[str, ...] = ("S", "S_prime", "E")
    merge_weights: tuple[float, ...] = ()  # weights of merged label phases in one hidden state (DOP emission)

    @property
    def n(self) -> int:
        return len(self.phase)

    @property
    def n_groups(self) -> int:
        return max(self.group) + 1

    def transmat(self, h: np.ndarray, q: float = 0.0) -> np.ndarray:
        n = self.n
        h = np.asarray(h, float)
        if h.shape != (n - 1,) or np.any(h < 0) or np.any(h > 1):
            raise ValueError(f"{self.name}: h must be {n - 1} probabilities")
        a = np.zeros((n, n))
        for k in range(n - 1):
            a[k, k], a[k, k + 1] = 1 - h[k], h[k]
        if self.skip:
            a[0, 1], a[0, 2] = h[0] * (1 - q), h[0] * q
        a[n - 1, n - 1] = 1.0
        return a

    @property
    def support(self) -> np.ndarray:
        return self.transmat(np.full(self.n - 1, 0.5), 0.5) > 0

    def allowed(self, z: np.ndarray) -> np.ndarray:
        out = np.zeros((len(z), self.n), bool)
        for t, lab in enumerate(z):
            if lab == UND:
                out[t] = True
            else:
                out[t, list(self.label_states[lab])] = True
        return out

    def hidden_extra(self, extra: np.ndarray | None, t_len: int) -> np.ndarray:
        """Map a (T, 4) phase-level extra log emission (Track B DOP reading) to the hidden states."""
        out = np.zeros((t_len, self.n))
        if extra is None:
            return out
        extra = np.asarray(extra, float)
        for k in range(self.n):
            labs = [lab for lab in range(4) if k in self.label_states[lab]]
            if len(labs) == 1:
                out[:, k] = extra[:, labs[0]]
            else:
                w = np.log(np.asarray(self.merge_weights, float))
                out[:, k] = logsumexp(extra[:, labs] + w[None, :], axis=1)
        return out


_A72 = hmm.EXIT_PRIOR
FOUR = Structure("four_state", (0, 1, 2, 3), (0, 1, 2, 3), ((0,), (1,), (2,), (3,)), _A72)
SKIP = Structure("skip_u_uc", (0, 1, 2, 3), (0, 1, 2, 3), ((0,), (1,), (2,), (3,)), _A72, skip=True)
THREE = Structure("three_state", (0, 1, 3), (0, 1, 2), ((0,), (1,), (1,), (2,)), (_A72[0], (1.0, 8.0)),
                  events=("S", "E"), merge_weights=(1 / 3, 2 / 3))
ERLANG = Structure("erlang_uc", (0, 1, 2, 2, 2, 3), (0, 1, 2, 2, 2, 3), ((0,), (1,), (2, 3, 4), (5,)),
                   (_A72[0], _A72[1], (1.0, 1.0), (1.0, 1.0), (1.0, 1.0)))
STUDENT_NU = 4.0  # plan 6.3
S16_LAMBDA = 24.0 * math.sqrt(2.0)  # geometric midpoint of {12, 24, 48, 96}


@dataclass(frozen=True)
class Variant:
    name: str
    sensitivity: str
    change: str
    structure: Structure = FOUR
    nu: float | None = None  # Student-t degrees of freedom; None = Gaussian
    decoder: str = "marginal"  # marginal | viterbi
    methods: tuple[str, ...] = ("hmm",)
    pooled: bool = False
    harmonic: bool = False
    hazard_mid: bool = False


VARIANTS: dict[str, Variant] = {v.name: v for v in (
    Variant("s3_three_state", "S3", "three states (Cl merged into UC)", THREE),
    Variant("s3_skip_u_uc", "S3", "U to UC skip", SKIP),
    Variant("s3_erlang_uc", "S3", "Erlang UC (3 sub-states)", ERLANG),
    Variant("s3_student_t", "S3", "Student-t emissions, 4 df", FOUR, nu=STUDENT_NU),
    Variant("s3_viterbi", "S3", "Viterbi decoding", FOUR, decoder="viterbi"),
    Variant("s15_pooled_emissions", "S15", "emissions pooled across technologies", methods=("hmm", "bocpd"),
            pooled=True),
    Variant("s16_hazard_mid", "S16", "BOCPD lambda fixed at 24 sqrt(2) months", methods=("bocpd",),
            hazard_mid=True),
    Variant("s17_harmonic", "S17", "harmonic seasonality instead of year-over-year", methods=("hmm", "bocpd"),
            harmonic=True),
)}


def variants_of(sensitivity: str) -> list[str]:
    return [v.name for v in VARIANTS.values() if v.sensitivity == sensitivity]


# ---------------------------------------------------------------------------------------------- parameters


@dataclass
class VariantParams:
    structure: Structure
    h: np.ndarray  # (n - 1,) exit probabilities
    mu: np.ndarray  # (G, d)
    var: np.ndarray  # (G, d) squared scale
    pi: np.ndarray  # (n,)
    q: float = 0.0
    nu: float | None = None

    @property
    def transmat(self) -> np.ndarray:
        return self.structure.transmat(self.h, self.q)

    def as_dict(self) -> dict:
        return {"structure": self.structure.name, "h": self.h.tolist(), "q": self.q, "nu": self.nu,
                "mu": self.mu.tolist(), "var": self.var.tolist(), "pi": self.pi.tolist()}


def _log(a):
    with np.errstate(divide="ignore"):
        return np.log(a)


def group_log_emission(x: np.ndarray, p: VariantParams) -> np.ndarray:
    """(T, G) log emission per group; 0 in fully missing months, observed-feature marginal otherwise."""
    x = hmm._as2d(x)
    obs = ~np.isnan(x)
    xz = np.where(obs, x, 0.0)
    r2 = (xz[:, None, :] - p.mu[None]) ** 2 / p.var[None]
    if p.nu is None:
        ll = -0.5 * (np.log(2 * np.pi * p.var)[None] + r2)
    else:
        nu = p.nu
        ll = (gammaln((nu + 1) / 2) - gammaln(nu / 2) - 0.5 * np.log(nu * np.pi * p.var)[None]
              - (nu + 1) / 2 * np.log1p(r2 / nu))
    return np.where(obs[:, None, :], ll, 0.0).sum(axis=2)


def hidden_log_emission(x: np.ndarray, p: VariantParams, extra: np.ndarray | None = None) -> np.ndarray:
    le = group_log_emission(x, p)[:, list(p.structure.group)]
    return le + p.structure.hidden_extra(extra, le.shape[0])


def phase_log_emission(x: np.ndarray, p: VariantParams, extra: np.ndarray | None = None) -> np.ndarray:
    """(T, 4) phase-level log emission for BOCPD segment labelling (four-state structures only)."""
    if p.structure.phase != (0, 1, 2, 3):
        raise ValueError("BOCPD segment labelling needs one hidden state per phase")
    return hidden_log_emission(x, p, extra)


def _fb(le: np.ndarray, p: VariantParams, use_pi: bool = True):
    n = p.structure.n
    la = _log(p.transmat)
    lpi = _log(p.pi) if use_pi else np.zeros(n)
    t_len = le.shape[0]
    alpha = np.empty((t_len, n))
    alpha[0] = lpi + le[0]
    for t in range(1, t_len):
        alpha[t] = logsumexp(alpha[t - 1][:, None] + la, axis=0) + le[t]
    beta = np.zeros((t_len, n))
    for t in range(t_len - 2, -1, -1):
        beta[t] = logsumexp(la + (le[t + 1] + beta[t + 1])[None, :], axis=1)
    log_ev = float(logsumexp(alpha[-1]))
    gamma = np.exp(alpha + beta - log_ev)
    xi = np.zeros((n, n))
    for t in range(t_len - 1):
        xi += np.exp(alpha[t][:, None] + la + (le[t + 1] + beta[t + 1])[None, :] - log_ev)
    return gamma, xi, log_ev


def posterior(x: np.ndarray, p: VariantParams, extra: np.ndarray | None = None) -> np.ndarray:
    """(T, n) smoothed hidden-state marginals."""
    gamma, _, log_ev = _fb(hidden_log_emission(x, p, extra), p)
    if not np.isfinite(log_ev):
        raise ValueError("series has zero probability under the model")
    return gamma


def phase_marginals(gamma: np.ndarray, s: Structure) -> np.ndarray:
    out = np.zeros((gamma.shape[0], 4))
    for k, ph in enumerate(s.phase):
        out[:, ph] += gamma[:, k]
    return out


def viterbi(x: np.ndarray, p: VariantParams, extra: np.ndarray | None = None) -> np.ndarray:
    """Most probable hidden path, returned as reported phases."""
    le = hidden_log_emission(x, p, extra)
    la = _log(p.transmat)
    t_len, n = le.shape
    delta = _log(p.pi) + le[0]
    back = np.zeros((t_len, n), int)
    for t in range(1, t_len):
        cand = delta[:, None] + la
        back[t] = np.argmax(cand, axis=0)
        delta = cand[back[t], np.arange(n)] + le[t]
    path = np.zeros(t_len, int)
    path[-1] = int(np.argmax(delta))
    for t in range(t_len - 1, 0, -1):
        path[t - 1] = back[t, path[t]]
    return np.asarray(p.structure.phase)[path]


# ---------------------------------------------------------------------------------------------- fitting


@dataclass
class _Acc:
    n: int
    g: int
    d: int
    trans: np.ndarray = field(init=False)
    init: np.ndarray = field(init=False)
    w: np.ndarray = field(init=False)
    wu: np.ndarray = field(init=False)
    sx: np.ndarray = field(init=False)
    sxx: np.ndarray = field(init=False)

    def __post_init__(self):
        self.trans = np.zeros((self.n, self.n))
        self.init = np.zeros(self.n)
        self.w, self.wu, self.sx, self.sxx = (np.zeros((self.g, self.d)) for _ in range(4))

    def add_emission(self, x: np.ndarray, r: np.ndarray, u: np.ndarray | None) -> None:
        """r (T, G) group responsibilities; u (T, G, d) scale-mixture weights or None (Gaussian)."""
        obs = ~np.isnan(x)
        xz = np.where(obs, x, 0.0)
        uo = np.broadcast_to(obs[:, None, :], (len(x), self.g, self.d)).astype(float)
        if u is not None:
            uo = uo * u
        self.w += r.T @ obs.astype(float)
        self.wu += np.einsum("tg,tgd->gd", r, uo)
        self.sx += np.einsum("tg,tgd->gd", r, uo * xz[:, None, :])
        self.sxx += np.einsum("tg,tgd->gd", r, uo * (xz ** 2)[:, None, :])


@dataclass(frozen=True)
class _Segments:
    segments: list[tuple[int, int]]
    bridges: list[tuple[int, int]]  # (from hidden state, to hidden state) counted as chain exits
    n_dropped: int


def split_for(z: np.ndarray, s: Structure) -> _Segments:
    """Split a label sequence where the structure cannot follow it (forward reachability).

    The segment ends at the last determined month before the empty reachable set; the bridge runs from the most
    advanced hidden state reachable there to the first hidden state of the next label; undetermined months in
    between are dropped. For the four-state chain this equals ``hmm.split_labels``.
    """
    z = np.asarray(z, int)
    hmm.split_labels(z)  # validation: values, at least one determined month, left-to-right order
    allowed = s.allowed(z)
    sup = s.support.astype(int)
    reach = allowed[0].copy()
    hist = {0: reach.copy()}
    last_det = 0 if z[0] != UND else None
    start, segs, bridges, dropped = 0, [], [], 0
    for t in range(1, len(z)):
        nxt = ((reach.astype(int) @ sup) > 0) & allowed[t]
        if not nxt.any():
            a = last_det
            segs.append((start, a + 1))
            bridges.append((int(np.flatnonzero(hist[a]).max()), int(min(s.label_states[z[t]]))))
            dropped += t - a - 1
            start, nxt = t, allowed[t].copy()
        reach = nxt
        hist[t] = reach.copy()
        if z[t] != UND:
            last_det = t
    segs.append((start, len(z)))
    return _Segments(segs, bridges, dropped)


def _weights(x: np.ndarray, p: VariantParams) -> np.ndarray | None:
    if p.nu is None:
        return None
    r2 = (np.nan_to_num(x)[:, None, :] - p.mu[None]) ** 2 / p.var[None]
    return (p.nu + 1) / (p.nu + r2)


def _group_resp(gamma: np.ndarray, s: Structure) -> np.ndarray:
    m = np.zeros((s.n, s.n_groups))
    m[np.arange(s.n), list(s.group)] = 1.0
    return gamma @ m


def _m_step(acc: _Acc, s: Structure, nu: float | None, n_iter_var: int = 50) -> VariantParams:
    h = np.empty(s.n - 1)
    for k, (a, b) in enumerate(s.exit_prior):
        n_stay = acc.trans[k, k]
        n_exit = acc.trans[k].sum() - n_stay
        den = n_exit + n_stay + a + b - 2
        h[k] = (n_exit + a - 1) / den if den > 0 else a / (a + b)
    h = np.clip(h, 0.0, 1.0)
    q = 0.0
    if s.skip:
        q = (acc.trans[0, 2] + 1.0) / (acc.trans[0, 1] + acc.trans[0, 2] + 2.0)
    alpha = np.ones(s.n)  # Dirichlet(1, ..., 1) as A72
    pi = acc.init + alpha - 1
    pi = pi / pi.sum() if pi.sum() > 0 else np.full(s.n, 1 / s.n)
    a0, b0 = hmm.VAR_PRIOR
    tau0 = 1.0 / hmm.MU_PRIOR_SD ** 2
    var = np.full_like(acc.w, b0 / (a0 + 1))
    mu = np.zeros_like(acc.w)
    for _ in range(n_iter_var):
        mu = (acc.sx / var) / (acc.wu / var + tau0)
        ss = acc.sxx - 2 * mu * acc.sx + acc.wu * mu ** 2
        var_new = (b0 + 0.5 * ss) / (a0 + 1 + 0.5 * acc.w)
        done = np.allclose(var_new, var, rtol=1e-10, atol=1e-12)
        var = var_new
        if done:
            break
    return VariantParams(s, h, mu, var, pi, q, nu)


def _init_params(data, s: Structure, nu: float | None, d: int) -> VariantParams:
    acc = _Acc(s.n, s.n_groups, d)
    for x, z, emit, _ in data:
        if not emit:
            continue
        r = np.zeros((len(z), s.n_groups))
        det = np.flatnonzero(z != UND)
        r[det, [s.group[s.label_states[z[t]][0]] for t in det]] = 1.0
        acc.add_emission(x, r, None)
    p = _m_step(acc, s, None)
    p.h = np.array([a / (a + b) for a, b in s.exit_prior])
    p.q = 0.5 if s.skip else 0.0
    p.pi = np.full(s.n, 1 / s.n)
    p.nu = nu
    return p


def fit_variant_params(series: Sequence[np.ndarray], states: Sequence[np.ndarray], s: Structure = FOUR,
                       nu: float | None = None, emission_only: Sequence[bool] | None = None,
                       n_iter: int = 300, tol: float = 1e-8) -> VariantParams:
    """Supervised MAP by EM with label-constrained forward-backward.

    ``emission_only[i]`` True: sequence i contributes to the emissions only (S15 pooled emissions: the other
    technology's sites), not to transitions or the initial distribution.
    """
    if not series:
        raise ValueError("no labelled series")
    eo = list(emission_only) if emission_only is not None else [False] * len(series)
    data = []
    for x, z, e in zip(series, states, eo, strict=True):
        x, z = hmm._as2d(x), np.asarray(z, int)
        if len(x) != len(z):
            raise ValueError("series and labels differ in length")
        data.append((x, z, True, not e))
    if not any(d[3] for d in data):
        raise ValueError("no sequence contributes to the transitions")
    d = data[0][0].shape[1]
    splits = [split_for(z, s) for _, z, _, _ in data]
    p = _init_params(data, s, nu, d)
    for _ in range(n_iter):
        acc = _Acc(s.n, s.n_groups, d)
        for (x, z, _, trans_ok), sp in zip(data, splits, strict=True):
            if trans_ok:
                for i, j in sp.bridges:
                    for k in range(i, j):
                        acc.trans[k, k + 1] += 1.0
            allowed = s.allowed(z)
            # Emission-only sequences (S15: the other technology's sites) are not governed by this technology's
            # dynamics: their hidden path is weighted by neutral dynamics (prior-mean exits, uniform start) and the
            # shared emissions. Under this technology's pi and h such a site can be infeasible (a PV site
            # operational at the series start, no battery site so), which stopped the run (rehearsal 2026-12-03).
            pf = p if trans_ok else replace(p, h=np.array([a_ / (a_ + b_) for a_, b_ in s.exit_prior]),
                                            q=0.5 if s.skip else 0.0, pi=np.full(s.n, 1 / s.n))
            for a, b in sp.segments:
                xs = x[a:b]
                le = np.where(allowed[a:b], hidden_log_emission(xs, p), -np.inf)
                gamma, xi, log_ev = _fb(le, pf, use_pi=(a == 0))
                if not np.isfinite(log_ev):
                    raise ValueError("label constraints infeasible under the current parameters")
                if trans_ok:
                    acc.trans += xi
                    if a == 0:
                        acc.init += gamma[0]
                acc.add_emission(xs, _group_resp(gamma, s), _weights(xs, p))
        p_new = _m_step(acc, s, nu)
        delta = max(np.max(np.abs(p_new.h - p.h)), abs(p_new.q - p.q), np.max(np.abs(p_new.mu - p.mu)),
                    np.max(np.abs(p_new.var - p.var)), np.max(np.abs(p_new.pi - p.pi)))
        p = p_new
        assert not np.any(p.transmat[~s.support]), "structural zero violated"
        if delta < tol:
            break
    return p


def estimates(x: np.ndarray, p: VariantParams, decoder: str = "marginal", extra: np.ndarray | None = None,
              event_names: Sequence[str] = ("S", "S_prime", "E")) -> dict[str, events.EventEstimate]:
    """Event estimates of one series; events the structure does not define are left out."""
    names = [e for e in event_names if e in p.structure.events]
    if decoder == "viterbi":
        path = viterbi(x, p, extra)
        return {e: events.estimate_from_path(path, e) for e in names}
    g = phase_marginals(posterior(x, p, extra), p.structure)
    return {e: events.estimate_event(g, e) for e in names}


# ---------------------------------------------------------------------------------------------- S17 season


def harmonic_features(features: Sequence[str]) -> tuple[str, ...]:
    """S17 feature set: every ``*_yoy`` column replaced by its level column, order kept, duplicates removed."""
    out: list[str] = []
    for f in features:
        g = f.removesuffix("_yoy")
        if g not in FEATURE_COLUMNS:
            raise ValueError(f"level column {g!r} of {f!r} is not on the allow-list")
        if g not in out:
            out.append(g)
    return tuple(out)


def _harmonics(months: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    m = pd.to_datetime(months).dt.month.to_numpy()
    w = 2 * np.pi * (m - 1) / 12.0
    return np.sin(w), np.cos(w)


@dataclass(frozen=True)
class HarmonicSeason:
    features: tuple[str, ...]
    a: np.ndarray  # sine coefficient per feature
    b: np.ndarray  # cosine coefficient per feature

    @classmethod
    def fit(cls, df: pd.DataFrame, features: Sequence[str]) -> HarmonicSeason:
        """Least squares x = c + a sin + b cos per feature over the rows of ``df`` (labelled-U fitting rows)."""
        assert_no_registry_inputs(df[["site_id", "month", *features]])
        s, c = _harmonics(df["month"])
        a, b = np.empty(len(features)), np.empty(len(features))
        moy = pd.to_datetime(df["month"]).dt.month.to_numpy()
        for j, f in enumerate(features):
            y = df[f].to_numpy(float)
            ok = np.isfinite(y)
            if ok.sum() < 6 or len(np.unique(moy[ok])) < 3:
                raise ValueError(f"S17: too few labelled-U months to fit the harmonic of {f}")
            design = np.column_stack([np.ones(ok.sum()), s[ok], c[ok]])
            coef, *_ = np.linalg.lstsq(design, y[ok], rcond=None)
            a[j], b[j] = coef[1], coef[2]
        return cls(tuple(features), a, b)

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        s, c = _harmonics(out["month"])
        for j, f in enumerate(self.features):
            out[f] = out[f].to_numpy(float) - self.a[j] * s - self.b[j] * c
        return out

    def as_dict(self) -> dict:
        return {"features": list(self.features), "a": self.a.tolist(), "b": self.b.tolist()}


# ---------------------------------------------------------------------------------------------- S16 tuning


def s16_grid(frozen: bocpd.BocpdConfig | None = None) -> list[bocpd.BocpdConfig]:
    """beta0 x lag x tau grid (27 points) with lambda fixed at the geometric grid midpoint."""
    base = frozen or bocpd.BocpdConfig()
    return [bocpd.BocpdConfig(beta0=b, lam=S16_LAMBDA, lag=k, tau=t, mu0=base.mu0, kappa0=base.kappa0,
                              alpha0=base.alpha0)
            for b in bocpd.BETA0_GRID for k in bocpd.LAG_GRID for t in bocpd.TAU_GRID]


def tune_s16(j_of: Callable[[bocpd.BocpdConfig], float], frozen: bocpd.BocpdConfig | None = None
             ) -> tuple[bocpd.BocpdConfig, pd.DataFrame]:
    """Select beta0, lag, tau with lambda fixed by the development-fold objective ``j_of`` (plan 4.4 J for
    BOCPD, computed by the caller on development folds only). Ties go to the earlier grid point (simpler, as
    the primary tuning)."""
    grid = s16_grid(frozen)
    log, best = [], (math.inf, 0, grid[0])
    for i, cfg in enumerate(grid):
        j = float(j_of(cfg))
        log.append({"stage": "s16_bocpd_grid", "J": j, **asdict(cfg)})
        if j < best[0]:
            best = (j, i, cfg)
    if not math.isfinite(best[0]):
        raise ValueError("S16: no BOCPD setting gives a finite J")
    return best[2], pd.DataFrame(log)


# ---------------------------------------------------------------------------------------------- frame adapter


@dataclass
class VariantFit:
    variant: str
    technology: str
    track: str
    features: tuple[str, ...]
    params: VariantParams
    standardiser: Standardiser
    bocpd: bocpd.BocpdConfig
    season: HarmonicSeason | None = None

    def component(self) -> str:
        return f"timeline_{self.technology}_track{self.track}__{self.variant}"

    def as_dict(self) -> dict:
        v = VARIANTS[self.variant]
        return {"variant": self.variant, "sensitivity": v.sensitivity, "technology": self.technology,
                "track": self.track, "features": list(self.features), "decoder": v.decoder,
                "methods": list(v.methods), "bocpd": asdict(self.bocpd), "params": self.params.as_dict(),
                "season": self.season.as_dict() if self.season else None,
                "standardiser": {"mean": self.standardiser.mean.tolist(), "sd": self.standardiser.sd.tolist()}}


def _label_frame(targets: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in LABEL_COLUMNS if c not in targets.columns]
    if missing:
        raise ValueError(f"label frame lacks {missing}")
    return targets.loc[:, list(LABEL_COLUMNS)]


def _states(lab: pd.DataFrame, axis: pd.PeriodIndex) -> np.ndarray:
    s = pd.Series(lab["state"].to_numpy(), index=pd.PeriodIndex(pd.to_datetime(lab["month"]), freq="M"))
    return s.reindex(axis).fillna(UND).astype(int).to_numpy()


def _check_folds(folds: Mapping[str, int], sites: Sequence[str]) -> None:
    missing = [s for s in sites if s not in folds]
    if missing:
        raise ValueError(f"{len(missing)} fitting sites without a fold")
    test = [s for s in sites if int(folds[s]) == TEST_FOLD]
    if test:
        raise ValueError(f"{len(test)} fitting sites in the locked test fold {TEST_FOLD}")


def _rows(features: pd.DataFrame, sites: Sequence[str], cols: Sequence[str], end: str | None) -> pd.DataFrame:
    f = features[features["site_id"].isin(list(sites))][["site_id", "month", *cols]]
    if end is not None:
        f = f[pd.PeriodIndex(pd.to_datetime(f["month"]), freq="M") <= pd.Period(end, "M")]
    return f


def fit_variant(variant: str, features: pd.DataFrame, targets: pd.DataFrame, folds: Mapping[str, int],
                sites: Sequence[str], technology: str, frozen_features: Sequence[str],
                frozen_bocpd: bocpd.BocpdConfig, track: str = "A", end: str | None = None,
                std_last_month: str = "2025-10", pooled_sites: Mapping[str, Sequence[str]] | None = None,
                bocpd_cfg: bocpd.BocpdConfig | None = None) -> VariantFit:
    """Fit one variant on development ``sites`` of ``technology`` (months up to ``end``; None = spatial only).

    ``frozen_features`` and ``frozen_bocpd`` are the frozen primary choices. S15 needs ``pooled_sites``
    (technology -> development sites, including ``technology``). S16 needs ``bocpd_cfg`` from ``tune_s16``.
    """
    v = VARIANTS[variant]
    lab = _label_frame(targets)
    feats = harmonic_features(frozen_features) if v.harmonic else tuple(frozen_features)
    groups: dict[str, list[str]] = {technology: list(sites)}
    if v.pooled:
        if not pooled_sites or technology not in pooled_sites:
            raise ValueError("S15 needs pooled_sites with the own technology")
        groups = {t: list(s) for t, s in pooled_sites.items()}
        groups[technology] = list(sites)
    all_sites = sorted({s for g in groups.values() for s in g})
    _check_folds(folds, all_sites)
    rows = _rows(features, all_sites, feats, end)
    season = None
    if v.harmonic:
        lu = lab[(lab["technology"] == technology) & (lab["state"] == 0)][["site_id", "month"]]
        lu = lu.assign(month=pd.to_datetime(lu["month"]))
        own = rows[rows["site_id"].isin(groups[technology])].assign(month=lambda d: pd.to_datetime(d["month"]))
        season = HarmonicSeason.fit(own.merge(lu, on=["site_id", "month"]), feats)
        rows = season.transform(rows)
    std = fit_standardiser(rows, list(feats), dict(folds), last_month=end or std_last_month)
    xs, zs, eo = [], [], []
    for tech, tsites in groups.items():
        lt = lab[(lab["technology"] == tech) & lab["site_id"].isin(tsites)]
        by_site = dict(tuple(lt.groupby("site_id")))
        for s in to_series(rows[rows["site_id"].isin(tsites)], list(feats), standardiser=std, end=end):
            if s.site_id not in by_site:
                continue
            z = _states(by_site[s.site_id], s.months)
            if (z >= 0).any():
                xs.append(s.x)
                zs.append(z)
                eo.append(tech != technology)
    if not any(not e for e in eo):
        raise ValueError(f"{variant}: no labelled phase sequence of {technology} in the fitting sites")
    params = fit_variant_params(xs, zs, v.structure, v.nu, emission_only=eo)
    bc = frozen_bocpd
    if v.hazard_mid:
        if bocpd_cfg is None or not math.isclose(bocpd_cfg.lam, S16_LAMBDA):
            raise ValueError("S16 needs the tuned configuration from tune_s16")
        bc = bocpd_cfg
    return VariantFit(variant, technology, track, feats, params, std, bc, season)


def decode_variant(vf: VariantFit, features: pd.DataFrame, sites: Sequence[str],
                   extra_of: Callable[[str, pd.PeriodIndex], np.ndarray] | None = None,
                   event_names: Sequence[str] = ("S", "S_prime", "E")) -> pd.DataFrame:
    """Detected events per site and method, in the column layout of ``bo.models.timeline_hook.decode`` plus
    ``sensitivity``. ``extra_of(site_id, months)`` gives the (T, 4) Track B DOP log emission of the frozen primary
    model (None: no extra emission)."""
    v = VARIANTS[vf.variant]
    f = features[features["site_id"].isin(list(sites))][["site_id", "month", *vf.features]]
    if vf.season is not None:
        f = vf.season.transform(f)
    rows = []
    for s in to_series(f, list(vf.features), standardiser=vf.standardiser):
        extra = extra_of(s.site_id, s.months) if extra_of is not None else None
        base = np.array([month_index(f"{m:%Y-%m}") for m in s.months])
        for method in v.methods:
            if method == "hmm":
                est = estimates(s.x, vf.params, v.decoder, extra, event_names)
            else:
                res = bocpd.run(s.x, vf.bocpd)
                cps = bocpd.changepoints(res, vf.bocpd.lag, vf.bocpd.tau)
                path = bocpd.label_segments(s.x, cps, lambda x, _e=extra: phase_log_emission(x, vf.params, _e))
                est = {e: events.estimate_from_path(path, e) for e in event_names if e in vf.params.structure.events}
            row = {"site_id": s.site_id, "technology": vf.technology, "track": vf.track, "method": method,
                   "sensitivity": vf.variant}
            for e, val in est.items():
                row[f"{e}_status"] = val.status
                row[f"{e}_month"] = float(base[val.median]) if val.median is not None else float("nan")
                row[f"{e}_first"] = float(base[0])
                row[f"{e}_last"] = float(base[-1])
            rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------------------------- synthetic check


OUT = RESULTS / "timeline" / "sensitivity_variants_synthetic.csv"


def synthetic_check(seed: int = SEED, n: int = 200) -> pd.DataFrame:
    """Software check on the plan 6.4 generator (``simulate``): share of test series with S and E within 1 month
    per HMM variant and gap scenario. Simulation diagnostic, not a result about sites."""
    from bo.timeline import simulate as sim

    rows = []
    for gaps in sim.GAP_SCENARIOS:
        rng_tr = np.random.default_rng([seed, 11, sim.GAP_SCENARIOS.index(gaps)])
        rng_te = np.random.default_rng([seed, 12, sim.GAP_SCENARIOS.index(gaps)])
        train = [sim.simulate_series(rng_tr, gaps) for _ in range(n)]
        test = [sim.simulate_series(rng_te, gaps) for _ in range(n)]
        fits = {"primary": (FOUR, None, "marginal")}
        fits.update({k: (VARIANTS[k].structure, VARIANTS[k].nu, VARIANTS[k].decoder)
                     for k in ("s3_three_state", "s3_skip_u_uc", "s3_erlang_uc", "s3_student_t", "s3_viterbi")})
        for name, (st, nu, dec) in fits.items():
            p = fit_variant_params([s.x for s in train], [s.z for s in train], st, nu)
            ok = ok_s = ok_e = 0
            for s in test:
                est = estimates(s.x, p, dec)
                es = sim._ok(est["S"], s.start)
                ee = sim._ok(est["E"], s.complete)
                ok_s += es
                ok_e += ee
                ok += es and ee
            rows.append({"scenario": gaps, "variant": name, "n_test": n, "share_s_within_1": ok_s / n,
                         "share_e_within_1": ok_e / n, "share_both_within_1": ok / n,
                         "fitted_h": "; ".join(f"{v:.4f}" for v in p.h), "fitted_q": p.q,
                         "quantity_type": "simulation diagnostic (software check)", "seed": seed})
    return pd.DataFrame(rows)


def main() -> int:
    df = synthetic_check()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    print(df.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
