"""Plan 6.4 software tests for the timeline models. Synthetic data only."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest
from scipy.special import logsumexp

from bo.paths import SEED
from bo.timeline import bocpd, events, hmm, npmle
from bo.timeline import simulate as sim

# ------------------------------------------------------------------ BOCPD


def _seg_ll(x, cfg):
    tot = 0.0
    for j in range(x.shape[1]):
        m, k, a, b = cfg.mu0, cfg.kappa0, cfg.alpha0, cfg.beta0
        for v in x[:, j]:
            if np.isnan(v):
                continue
            tot += float(bocpd._student_t_logpdf(v, m, k, a, b))
            b = b + k * (v - m) ** 2 / (2 * (k + 1))
            m = (k * m + v) / (k + 1)
            k += 1
            a += 0.5
    return tot


def test_bocpd_evidence_matches_brute_force_with_gaps():
    cfg = bocpd.BocpdConfig(beta0=1.0, lam=4.0)
    rng = np.random.default_rng(SEED)
    t_len = 7
    x = rng.normal(0, 1, (t_len, 2))
    x[2] = np.nan
    x[4, 1] = np.nan
    x[5:] += 3
    h = 1 / cfg.lam
    terms = []
    for cp in itertools.product([0, 1], repeat=t_len - 1):
        b = [0] + [i + 1 for i, c in enumerate(cp) if c] + [t_len]
        lp = sum(math.log(h) if c else math.log1p(-h) for c in cp)
        lp += sum(_seg_ll(x[b[i]:b[i + 1]], cfg) for i in range(len(b) - 1))
        terms.append(lp)
    assert bocpd.run(x, cfg).log_evidence[-1] == pytest.approx(logsumexp(terms), abs=1e-10)


def test_runlength_probabilities_sum_to_one():
    assert sim.runlength_sum_max_dev() <= 1e-9


def test_constant_series_runlength_grows_per_calendar_month():
    assert sim.constant_series_check()


def test_missing_month_leaves_evidence_unchanged():
    d = sim.missing_month_evidence()
    assert d["bocpd_missing_month"] <= 1e-9
    assert d["hmm_trailing_missing"] <= 1e-9
    assert d["hmm_missing_month_quadrature"] <= 1e-6
    assert d["hmm_partial_month_quadrature"] <= 1e-6


def test_bocpd_finds_large_step():
    rng = np.random.default_rng(SEED)
    x = rng.normal(0, 0.3, (40, 2))
    x[20:, 0] += 3.0
    res = bocpd.run(x, bocpd.BocpdConfig(beta0=0.5, lam=24))
    assert 20 in bocpd.changepoints(res, lag=2, tau=0.5)


def test_bocpd_segment_labels_are_monotone():
    rng = np.random.default_rng(SEED)
    s = sim.simulate_series(rng)
    p = hmm.fit_supervised([s.x], [s.z])
    path = bocpd.label_segments(s.x, [10, 20, 30, 40], lambda x: hmm.log_emission(x, p))
    assert np.all(np.diff(path) >= 0)


# ------------------------------------------------------------------ HMM


def _params():
    return hmm.HmmParams(np.array([0.2, 0.5, 0.3]), sim.MEANS.copy(), np.ones((4, 3)),
                         np.array([0.4, 0.3, 0.2, 0.1]))


def test_hmm_forward_backward_and_viterbi_match_enumeration():
    p = _params()
    rng = np.random.default_rng(SEED)
    t_len = 6
    x = rng.normal(0, 1, (t_len, 3))
    x[2] = np.nan
    x[3, 0] = np.nan
    le = hmm.log_emission(x, p)
    paths = list(itertools.product(range(4), repeat=t_len))
    lp = np.array([hmm.path_log_prob(np.array(z), p) + le[np.arange(t_len), z].sum() for z in paths])
    ev = logsumexp(lp)
    post = hmm.forward_backward(x, p)
    assert post.log_evidence == pytest.approx(ev, abs=1e-10)
    marg = np.zeros((t_len, 4))
    w = np.exp(lp - ev)
    for z, wi in zip(paths, w, strict=True):
        marg[np.arange(t_len), z] += wi
    np.testing.assert_allclose(post.gamma, marg, atol=1e-10)
    assert list(hmm.viterbi(x, p)) == list(paths[int(np.argmax(lp))])


def test_hmm_zero_pattern_survives_estimation():
    d = sim.zero_pattern_checks()
    assert d["max_forbidden_entry_supervised"] == 0.0
    assert d["max_forbidden_entry_em"] == 0.0
    assert d["max_forbidden_entry_em_unlabelled_only"] == 0.0
    assert d["em_trace_min_increment"] >= -1e-6


def test_u_to_co_path_has_zero_probability():
    p = _params()
    assert hmm.path_log_prob(np.array([0, 0, 3, 3]), p) == -np.inf
    assert hmm.path_log_prob(np.array([0, 2, 3]), p) == -np.inf
    assert hmm.path_log_prob(np.array([0, 1, 2, 3]), p) > -np.inf
    # Even with emissions that scream "complete", the posterior never puts U then Co adjacent.
    x = np.vstack([np.tile(sim.MEANS[0], (5, 1)), np.tile(sim.MEANS[3], (5, 1))])
    post = hmm.forward_backward(x, p)
    assert post.xi_counts[0, 3] == 0.0 and post.xi_counts[0, 2] == 0.0


def test_transition_matrix_rejects_bad_h():
    with pytest.raises(ValueError):
        hmm.transition_matrix([0.1, 1.2, 0.1])


def test_supervised_fit_rejects_backward_labels():
    with pytest.raises(ValueError):
        hmm.fit_supervised([np.zeros((3, 1))], [np.array([0, 2, 1])])
    with pytest.raises(ValueError):
        hmm.fit_supervised([np.zeros((3, 1))], [np.array([-1, -1, -1])])
    with pytest.raises(ValueError):
        hmm.fit_supervised([np.zeros((3, 1))], [np.array([0, 4, 4])])


# ------------------------------------------------------------------ labels with skips and -1 (review N1)


def _labelled_set(seed=SEED, n=40):
    rng = np.random.default_rng(seed)
    out = [sim.simulate_series(rng) for _ in range(n)]
    return [s.x for s in out], [s.z.copy() for s in out]


def test_split_labels():
    sp = hmm.split_labels([0, 0, 2, 2, 3])
    assert sp.segments == [(0, 2), (2, 5)] and sp.bridges == [(0, 2)] and sp.n_dropped == 0
    sp = hmm.split_labels([0, -1, 3, 3])
    assert sp.bridges == [(0, 3)] and sp.n_dropped == 1
    sp = hmm.split_labels([-1, 0, -1, -1, 2, 3])  # feasible bridge: 2 steps in 3 months
    assert sp.segments == [(0, 6)] and sp.bridges == []


def test_skip_labels_are_fitted_and_zero_pattern_kept():
    xs, zs = _labelled_set()
    for z in zs[:10]:  # clearing not visible: U straight to UC
        z[z == 1] = 2
    p = hmm.fit_supervised(xs, zs)
    assert not np.any(p.transmat[~hmm.ALLOWED])
    assert 0 < p.h[1] <= 1


def test_skip_counts_one_exit_per_state_passed():
    x = np.zeros((4, 1))
    p_skip = hmm.fit_supervised([x], [np.array([0, 0, 2, 2])])
    # Cl had one exit and no stay: MAP under Beta(1, 2) is 1 / (1 + 1) = 0.5.
    assert p_skip.h[1] == pytest.approx(0.5)
    # U had one stay and one exit: (1) / (2 + 58).
    assert p_skip.h[0] == pytest.approx(1 / 60)


def test_leading_undetermined_months_are_not_state_3():
    xs, zs = _labelled_set()
    z_unk = [z.copy() for z in zs]
    z_zero = [z.copy() for z in zs]
    for zu, zz in zip(z_unk[:10], z_zero[:10], strict=True):
        zu[:3] = -1  # leading undetermined months; monotonicity forces them to U
        zz[:3] = 0
    p_unk = hmm.fit_supervised(xs, z_unk)
    p_zero = hmm.fit_supervised(xs, z_zero)
    np.testing.assert_allclose(p_unk.mu, p_zero.mu, atol=1e-8)
    np.testing.assert_allclose(p_unk.h, p_zero.h, atol=1e-8)


def test_undetermined_months_are_marginalised():
    xs, zs = _labelled_set()
    z_unk = [z.copy() for z in zs]
    for z in z_unk[:20]:
        s = int(np.argmax(z >= 1))
        z[s - 1:s + 2] = -1  # bracket around the start
    p = hmm.fit_supervised(xs, z_unk)
    p_full = hmm.fit_supervised(xs, zs)
    assert not np.any(p.transmat[~hmm.ALLOWED])
    np.testing.assert_allclose(p.mu, p_full.mu, atol=0.2)
    # An infeasible bridge (U, undetermined, Co) is split and its undetermined month dropped.
    p2 = hmm.fit_supervised([np.zeros((4, 1))], [np.array([0, -1, 3, 3])])
    assert np.all(np.isfinite(p2.mu))


def test_map_em_accepts_skips_and_undetermined():
    xs, zs = _labelled_set(n=20)
    for z in zs[:5]:
        z[z == 1] = 2
    zs[6][:2] = -1
    rng = np.random.default_rng(SEED + 1)
    unl = [sim.simulate_series(rng).x for _ in range(10)]
    p, trace = hmm.fit_map_em(list(zip(xs, zs, strict=True)), unl, n_iter=30)
    assert not np.any(p.transmat[~hmm.ALLOWED])
    assert np.min(np.diff(trace)) >= -1e-6


# ------------------------------------------------------------------ events


def test_event_rules():
    g = np.zeros((6, 4))
    g[:, 0] = [1, 1, 0.6, 0.2, 0, 0]
    g[:, 1] = [0, 0, 0.4, 0.5, 0.3, 0]
    g[:, 2] = [0, 0, 0, 0.3, 0.6, 0.4]
    g[:, 3] = [0, 0, 0, 0, 0.1, 0.6]
    s = events.estimate_event(g, "S")
    assert (s.status, s.median, s.lo, s.hi) == ("detected", 3, 2, 4)
    e = events.estimate_event(g, "E")
    assert (e.status, e.median) == ("detected", 5)
    assert events.estimate_event(np.tile([0.2, 0.8, 0, 0], (4, 1)), "S").status == "before_series"
    assert events.estimate_event(np.tile([0.9, 0.1, 0, 0], (4, 1)), "S").status == "not_detected"
    assert events.estimate_from_path(np.array([0, 0, 1, 2, 3]), "S_prime").median == 3
    assert events.alert_month(np.array([[1, 0, 0, 0], [0.6, 0.4, 0, 0], [0.3, 0.7, 0, 0]])) == 2


def test_bracket_error():
    assert events.bracket_error(5, 4, 6) == 0
    assert events.bracket_error(2, 4, 6) == -2
    assert events.bracket_error(9, 4, 6) == 3
    assert events.bracket_error(None, 4, 6) == math.inf
    assert events.capped_abs_error(math.inf) == 12
    assert events.capped_abs_error(-20) == 12
    with pytest.raises(ValueError):
        events.bracket_error(1, 3, 2)


# ------------------------------------------------------------------ recovery (plan 6.4 [P])


# Known failures of the ORIGINAL plan 6.4 criterion at the registered seed (results/timeline/
# simulation_checks.csv, 2026-11-19). It is kept as the original reading; the registered P1 criteria
# (plan Section 13) are tested below. Strict xfail turns the suite red if a scenario starts to pass.
_HMM_FAIL = pytest.mark.xfail(strict=True, reason="plan 6.4 recovery threshold not met; see CSV")


@pytest.mark.parametrize("gaps", [pytest.param(g, marks=_HMM_FAIL) for g in sim.GAP_SCENARIOS])
def test_hmm_recovery_threshold(gaps):
    """Original plan 6.4: S and E within 1 month in >= 90 % of 200 series at SNR 2 (failed)."""
    r = sim.recovery(gaps)["hmm_marginal"]
    assert r["ok"] / r["n"] >= sim.RECOVERY_SHARE


# ------------------------------------------------------------------ NPMLE


def test_npmle_exact_data_is_ecdf():
    x = np.array([-2.0, 0.0, 1.0, 1.0, 3.0])
    fit = npmle.fit(x - 0.5, x)
    assert fit.cdf(1.0) == pytest.approx(0.8)
    assert fit.cdf(-1.0) == pytest.approx(0.2)


def test_npmle_rejects_interval_outside_truncation():
    with pytest.raises(ValueError):
        npmle.fit([0.0], [2.0], [-np.inf], [1.0])


@pytest.mark.parametrize("scenario", [
    "interval", "right_censored", "right_truncated", "registry_mix",
    pytest.param("combined", marks=pytest.mark.xfail(
        run=False, reason="stress design with a weakly identified upper tail: the full NPMLE drifts along a flat "
                          "likelihood ridge and the old support is inconsistent; simulation_diagnosis.md Section 6")),
])
def test_npmle_recovery(scenario):
    r = sim.npmle_check(scenario)
    assert r["converged"]
    assert r["sup_abs_err"] <= sim.NPMLE_MAX_SUP


def test_onehot_rejects_negative_and_out_of_range_states():
    """Review N1 residual: -1 must not wrap to state 3 inside ``_onehot``."""
    with pytest.raises(ValueError):
        hmm._onehot(np.array([-1, 0, 1, 2, 3]))
    with pytest.raises(ValueError):
        hmm._onehot(np.array([0, 4]))
    with pytest.raises(ValueError):
        hmm._onehot(np.array([0.0, 1.0]))
    r = hmm._onehot(np.array([0, 1, 1, 3]))
    np.testing.assert_array_equal(r.argmax(axis=1), [0, 1, 1, 3])
    assert r.sum() == 4


def test_npmle_squarem_matches_em():
    """SQUAREM option (proposed deviation P4) reaches the plain-EM fixed point with fewer map evaluations."""
    rng = np.random.default_rng(SEED)
    lo, hi, tl, th = sim.npmle_sample("combined", rng, n=300)
    f_em = npmle.fit(lo, hi, tl, th, max_iter=100_000, tol=1e-10)
    f_sq = npmle.fit(lo, hi, tl, th, max_iter=100_000, tol=1e-10, method="squarem")
    assert f_em.converged and f_sq.converged
    assert f_sq.n_iter < f_em.n_iter
    assert f_sq.log_lik >= f_em.log_lik - 1e-6
    assert np.all(f_sq.p >= 0) and f_sq.p.sum() == pytest.approx(1.0)
    for t in (-2.0, 0.0, 3.0, 6.0, 9.0):
        assert f_sq.cdf(t) == pytest.approx(f_em.cdf(t), abs=1e-4)
    with pytest.raises(ValueError):
        npmle.fit(lo, hi, method="newton")


# ------------------------------------------------------------------ NPMLE support (diagnosis Section 6)


def test_npmle_support_without_truncation_is_turnbull():
    rng = np.random.default_rng(SEED)
    lo, hi, tl, th = sim.npmle_sample("right_censored", rng, n=200)
    a = npmle.support_intervals(lo, hi, tl, th, "truncation_aware")
    b = npmle.support_intervals(lo, hi, tl, th, "censoring_only")
    np.testing.assert_array_equal(a[0], b[0])
    np.testing.assert_array_equal(a[1], b[1])


def test_npmle_truncation_aware_support_is_the_maximiser():
    """Regression test for the combined-censoring bias: a support built from the censoring intervals only is not
    the NPMLE once truncation bounds fall between censoring endpoints. The fixed support reaches the likelihood
    of the all-elementary-interval oracle; the old one stays below it."""
    rng = np.random.default_rng([1, 5, 0, 400])  # seed 1 of diag_npmle_support_oracle.csv, registry_mix
    lo, hi, tl, th = sim.npmle_sample("registry_mix", rng, n=400)
    kw = {"method": "squarem", "max_iter": 400_000, "tol": 1e-11}
    new = npmle.fit(lo, hi, tl, th, support="truncation_aware", **kw)
    old = npmle.fit(lo, hi, tl, th, support="censoring_only", **kw)
    oracle = npmle.fit(lo, hi, tl, th, support="all_elementary", **kw)
    assert new.converged and old.converged and oracle.converged
    assert new.log_lik >= oracle.log_lik - 1e-6
    assert old.log_lik < new.log_lik - 1e-3
    v = th[np.isfinite(th)]
    assert np.isin(new.left[new.p > 1e-6], v).any()  # some mass sits right of a truncation bound
    alpha = (lo[:, None] <= new.left[None, :]) & (new.right[None, :] <= hi[:, None])
    beta = (tl[:, None] <= new.left[None, :]) & (new.right[None, :] <= th[:, None])
    assert npmle.kkt_ratio(alpha.astype(float), beta.astype(float), new.p).max() <= 1e-6  # stationary point


def test_npmle_support_reduction_matches_full_run():
    rng = np.random.default_rng(SEED)
    lo, hi, tl, th = sim.npmle_sample("registry_mix", rng, n=200)
    a = npmle.fit(lo, hi, tl, th, method="squarem", max_iter=200_000, tol=1e-11)
    b = npmle.fit(lo, hi, tl, th, method="squarem", max_iter=200_000, tol=1e-11, prune_eps=0.0)
    assert a.converged and b.converged
    assert a.log_lik == pytest.approx(b.log_lik, abs=1e-6)
    for t in (-2.0, 0.0, 3.0, 6.0, 9.0):
        assert a.cdf(t) == pytest.approx(b.cdf(t), abs=1e-5)


# ------------------------------------------------------------------ registered P1 and P4 (review m2)


@pytest.mark.parametrize("gaps", sim.GAP_SCENARIOS)
def test_p1a_registered_hmm_within_margin_of_bayes(gaps):
    """Plan Section 13 P1 (a): HMM share >= Bayes posterior-median share of the same series minus 0.10.
    The margin is post hoc (review phase-4-prep M1); the observed gaps are pinned so a change shows up."""
    from bo.timeline import review_checks as rc

    r = rc.p1_paired(gaps, "registered")
    assert r["share_hmm"] >= r["share_bayes_median"] - sim.P1_MARGIN - 1e-12
    assert r["gap_bayes_minus_hmm"] == pytest.approx({"none": 0.095, "random30": 0.05,
                                                      "winter3": 0.075}[gaps])


def test_p1b_registered_snr3_no_gaps():
    from bo.timeline import review_checks as rc

    assert rc.p1_paired("none", "registered", snr=sim.P1B_SNR)["share_hmm"] >= sim.P1B_SHARE


@pytest.mark.parametrize("scenario", sim.P4_SCENARIOS)
def test_p4a_no_bias_beyond_3se(scenario):
    """Plan Section 13 P4 (a) at the registered design: 20 seeds, n = 2,000."""
    r = sim.p4_check(scenario, sim.NPMLE_N)
    assert r["n_converged"] == r["n_seeds"]
    assert r["n_failing"] == 0


@pytest.mark.parametrize("scenario", sim.P4_SCENARIOS)
def test_p4b_sup_error_shrinks_with_n(scenario):
    """Plan Section 13 P4 (b). The test uses n = 500 and 2,000 for speed; simulation_checks.csv carries the
    registered n = 2,000 and 8,000 rows."""
    small, big = sim.p4_check(scenario, 500), sim.p4_check(scenario, 2000)
    assert big["sup_mean"] <= sim.P4_RATIO * small["sup_mean"]


# ------------------------------------------------------------------ bivariate NPMLE (review M2)


def test_bivariate_npmle_exact_data_is_joint_ecdf():
    x = np.array([0.0, 1.0, 1.0, 2.0])
    y = np.array([5.0, 3.0, 3.0, 4.0])
    f = npmle.fit_bivariate(x - 1, x, y - 1, y)
    assert f.converged
    assert f.marginal(0).cdf(1.0) == pytest.approx(0.75)
    assert f.marginal(1).cdf(3.0) == pytest.approx(0.5)
    assert f.p.max() == pytest.approx(0.5)


def test_bivariate_npmle_with_uninformative_axis_equals_univariate_oracle():
    """With the second axis uninformative the bivariate fit is the univariate NPMLE (oracle support)."""
    rng = np.random.default_rng([SEED, 40])
    lo, hi, tl, th = sim.npmle_sample("registry_mix", rng, n=300)
    uni = npmle.fit(lo, hi, tl, th, max_iter=400_000, tol=1e-11, method="squarem", support="all_elementary")
    inf = np.full(lo.size, np.inf)
    biv = npmle.fit_bivariate(lo, hi, -inf, inf, trunc_hi1=th, max_iter=400_000, tol=1e-11)
    assert uni.converged and biv.converged
    assert biv.log_lik == pytest.approx(uni.log_lik, abs=1e-5)
    for t in range(-3, 10):
        assert biv.marginal(0).cdf_bounds(t)[0] == pytest.approx(uni.cdf_bounds(t)[0], abs=1e-4)


def test_bivariate_npmle_rejects_rectangle_outside_truncation():
    with pytest.raises(ValueError):
        npmle.fit_bivariate([0.0], [2.0], [0.0], [1.0], trunc_hi1=[1.0])


def test_lc_selection_naive_is_biased_and_joint_is_not():
    """Review M2: with corr(L_R, L_C) = 0.9, ignoring R <= T_x biases F_C upwards; the joint fit does not."""
    from bo.timeline import review_checks as rc

    rows = [r for k in range(6) for r in rc._lc_job((0.9, k, 2000, SEED)) if r["lead"] == "L_C"]
    cols = [f"err_t{t}" for t in rc.LC_GRID]
    naive = np.mean([[r[c] for c in cols] for r in rows if r["estimator"] == "naive_p7c"], axis=0)
    joint = np.mean([[r[c] for c in cols] for r in rows if r["estimator"] == "joint"], axis=0)
    assert naive.max() > 0.03
    assert np.abs(joint).max() < 0.012


def test_p1c_companion_criterion_passes_and_fails_on_the_bound():
    """Review r2 n8: P1 (c) passes iff the one-sided 95 % upper bound of the paired gap is <= 0.10."""
    from bo.timeline import review_checks as rc

    def pairs(n, n10, n01, n11):  # n10 only Bayes ok, n01 only HMM ok, n11 both ok
        b = np.r_[np.ones(n10), np.zeros(n01), np.ones(n11), np.zeros(n - n10 - n01 - n11)].astype(bool)
        h = np.r_[np.zeros(n10), np.ones(n01), np.ones(n11), np.zeros(n - n10 - n01 - n11)].astype(bool)
        return b, h

    # gap 0.05, n = 2,000: SE sqrt((0.07 - 0.0025) / 2000) = 0.00581, bound 0.0596 -> pass
    r = rc.p1c_companion(*pairs(2000, 120, 20, 1500))
    assert r["gap"] == pytest.approx(0.05)
    assert r["se"] == pytest.approx(math.sqrt((0.07 - 0.0025) / 2000))
    assert r["upper95"] == pytest.approx(0.05 + rc.Z95_ONE_SIDED * r["se"])
    assert r["pass"]
    # gap 0.095 at n = 200 (the registered no-gap case): bound 0.135 > 0.10 -> fail
    r = rc.p1c_companion(*pairs(200, 22, 3, 155))
    assert r["gap"] == pytest.approx(0.095)
    assert r["upper95"] > 0.10 and not r["pass"]
    # point gap below the margin but bound above it: the companion is stricter than P1 (a)
    r = rc.p1c_companion(*pairs(2000, 210, 20, 1500))
    assert r["gap"] == pytest.approx(0.095) and r["upper95"] > 0.10 and not r["pass"]
    # bound exactly at the margin passes (<=)
    b, h = pairs(2000, 120, 20, 1500)
    assert rc.p1c_companion(b, h, margin=rc.p1c_companion(b, h)["upper95"])["pass"]
    with pytest.raises(ValueError):
        rc.p1c_companion([True], [True, False])


def test_supervised_fit_when_every_phase_change_sits_in_undetermined_months():
    """Phase 4 rehearsal 2026-12-03: real labels put undetermined months between all phases, so the determined
    months hold no transition and the Beta(1, b) prior mode gave h = 0; EM then found every sequence infeasible.
    The EM start now uses the prior mean; the fit must succeed with positive exit probabilities."""
    rng = np.random.default_rng(SEED)
    series, states = [], []
    for i in range(12):
        z = np.r_[np.zeros(30 + i), -np.ones(3), np.ones(2), -np.ones(2), 2 * np.ones(3), -np.ones(3),
                  3 * np.ones(10)].astype(int)
        mu = np.array([0.0, 1.0, 2.0, 3.0])
        x = (mu[np.clip(z, 0, 3)] + rng.normal(0, 0.3, len(z)))[:, None]
        series.append(x)
        states.append(z)
    # one sequence that starts operational (built before the series) keeps pi > 0 for state 3
    series.append(rng.normal(3.0, 0.3, (20, 1)))
    states.append(np.full(20, 3))
    p = hmm.fit_supervised(series, states)
    assert np.all(np.isfinite(p.h)) and np.all(p.h > 0)
    assert np.all(np.diff(p.mu[:, 0]) > 0)
