"""Tests of the timeline sensitivity variants S3, S15, S16, S17 (`bo.timeline.variants`). Synthetic data only."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from bo.models import sensitivities
from bo.paths import SEED
from bo.timeline import bocpd, hmm
from bo.timeline import simulate as sim
from bo.timeline import variants as tv
from bo.timeline.guard import CircularityError


def _train(gaps="none", n=60, seed=SEED):
    rng = np.random.default_rng([seed, 5, sim.GAP_SCENARIOS.index(gaps)])
    return [sim.simulate_series(rng, gaps) for _ in range(n)]


def test_generic_four_state_equals_primary_fit():
    tr = _train("random30")
    p0 = hmm.fit_supervised([s.x for s in tr], [s.z for s in tr])
    p1 = tv.fit_variant_params([s.x for s in tr], [s.z for s in tr], tv.FOUR)
    np.testing.assert_allclose(p1.h, p0.h, atol=1e-10)
    np.testing.assert_allclose(p1.mu, p0.mu, atol=1e-8)
    np.testing.assert_allclose(p1.var, p0.var, atol=1e-8)
    np.testing.assert_allclose(p1.pi, p0.pi, atol=1e-10)


def test_generic_four_state_equals_primary_with_undetermined_and_skip_labels():
    tr = _train(n=40)
    zs = []
    for i, s in enumerate(tr):
        z = s.z.copy()
        if i % 3 == 0:
            z[s.start: s.start + 2] = -1  # undetermined months around the start
        if i % 4 == 1:
            z[z == 1] = 2  # clearing not seen: adjacent 0 then 2
        zs.append(z)
    p0 = hmm.fit_supervised([s.x for s in tr], zs, n_iter=500, tol=1e-12)
    p1 = tv.fit_variant_params([s.x for s in tr], zs, tv.FOUR, n_iter=500, tol=1e-12)
    np.testing.assert_allclose(p1.h, p0.h, atol=1e-6)
    np.testing.assert_allclose(p1.mu, p0.mu, atol=1e-5)


def test_split_for_matches_split_labels_on_four_state():
    for z in ([0, 0, 2, 2, 3], [0, -1, 3, 3], [0, 1, 1, 2, 3], [-1, 0, 2, -1, -1, 3]):
        a, b = tv.split_for(np.array(z), tv.FOUR), hmm.split_labels(np.array(z))
        assert a.segments == b.segments and a.bridges == b.bridges and a.n_dropped == b.n_dropped


def test_skip_edge_makes_adjacent_u_uc_feasible_and_counts_it():
    z = np.array([0, 0, 2, 2, 3])
    assert tv.split_for(z, tv.SKIP).bridges == []
    tr = _train(n=40)
    zs = []
    for i, s in enumerate(tr):
        z = s.z.copy()
        if i % 2 == 0:
            z[z == 1] = 2
        zs.append(z)
    p = tv.fit_variant_params([s.x for s in tr], zs, tv.SKIP)
    n_skip, n_u_exit = 20, 40
    assert p.q == pytest.approx((n_skip + 1) / (n_u_exit + 2))
    a = p.transmat
    assert a[0, 2] > 0 and a[0, 3] == 0 and a[1, 3] == 0
    np.testing.assert_allclose(a.sum(axis=1), 1.0)


@pytest.mark.parametrize("st", [tv.FOUR, tv.SKIP, tv.THREE, tv.ERLANG])
def test_zero_pattern_survives_fit_and_u_to_co_impossible(st):
    tr = _train("winter3", n=40)
    p = tv.fit_variant_params([s.x for s in tr], [s.z for s in tr], st)
    a = p.transmat
    assert not np.any(a[~st.support])
    co = st.n - 1
    assert a[0, co] == 0  # no direct jump from U to Co
    for k in range(st.n):
        assert np.all(a[k, :k] == 0)  # left to right


def test_erlang_uc_has_minimum_dwell_three_and_bridges_short_uc():
    z = np.array([0, 0, 1, 2, 3, 3])
    sp = tv.split_for(z, tv.ERLANG)
    assert sp.bridges == [(2, 5)] and sp.segments == [(0, 4), (4, 6)]
    x = np.zeros((6, 1))
    p = tv.fit_variant_params([x, x], [z, np.array([0, 1, 2, 2, 2, 3])], tv.ERLANG)
    assert p.h.shape == (5,)
    # posterior on a path with a one-month UC cannot place Co right after it
    assert tv.split_for(np.array([0, 1, 2, 2, 2, 3]), tv.ERLANG).bridges == []


def test_three_state_reports_no_s_prime_and_maps_labels():
    tr = _train(n=40)
    p = tv.fit_variant_params([s.x for s in tr], [s.z for s in tr], tv.THREE)
    est = tv.estimates(tr[0].x, p)
    assert set(est) == {"S", "E"}
    assert p.mu.shape[0] == 3


def test_student_t_is_robust_to_an_outlier_month():
    tr = _train(n=40)
    xs = [s.x.copy() for s in tr]
    xs[0][5] = 60.0
    pg = tv.fit_variant_params(xs, [s.z for s in tr], tv.FOUR)
    pt = tv.fit_variant_params(xs, [s.z for s in tr], tv.FOUR, nu=tv.STUDENT_NU)
    clean = tv.fit_variant_params([s.x for s in tr], [s.z for s in tr], tv.FOUR, nu=tv.STUDENT_NU)
    assert abs(pt.mu[0, 0] - clean.mu[0, 0]) < abs(pg.mu[0, 0] - clean.mu[0, 0])


@pytest.mark.parametrize("name", ["s3_three_state", "s3_skip_u_uc", "s3_erlang_uc", "s3_student_t", "s3_viterbi"])
def test_variants_recover_known_events_with_missing_months(name):
    v = tv.VARIANTS[name]
    tr = _train("random30", n=120)
    p = tv.fit_variant_params([s.x for s in tr], [s.z for s in tr], v.structure, v.nu)
    rng = np.random.default_rng([SEED, 99])
    te = [sim.simulate_series(rng, "random30", snr=3.0) for _ in range(40)]
    ok = 0
    for s in te:
        est = tv.estimates(s.x, p, v.decoder)
        ok += sim._ok(est["S"], s.start) and sim._ok(est["E"], s.complete)
    assert ok / len(te) >= 0.6


def test_missing_month_has_emission_factor_one():
    tr = _train(n=30)
    p = tv.fit_variant_params([s.x for s in tr], [s.z for s in tr], tv.ERLANG)
    x = np.full((3, 3), np.nan)
    assert np.all(tv.hidden_log_emission(x, p) == 0)


def test_dop_extra_emission_mixes_merged_phases():
    extra = np.log(np.array([[0.1, 0.3, 0.6, 0.9]]))
    h = tv.THREE.hidden_extra(extra, 1)
    assert h[0, 1] == pytest.approx(math.log(0.3 / 3 + 0.6 * 2 / 3))
    assert h[0, 0] == pytest.approx(math.log(0.1)) and h[0, 2] == pytest.approx(math.log(0.9))


# ------------------------------------------------------------------ S16, S17


def test_s16_lambda_is_geometric_grid_midpoint_and_grid_size():
    lam = np.log(bocpd.LAMBDA_GRID)
    assert math.log(tv.S16_LAMBDA) == pytest.approx((lam.min() + lam.max()) / 2)
    assert math.log(tv.S16_LAMBDA) == pytest.approx(np.median(lam))
    g = tv.s16_grid()
    assert len(g) == 27 and {c.lam for c in g} == {tv.S16_LAMBDA}


def test_tune_s16_picks_minimum_and_first_on_ties():
    cfg, log = tv.tune_s16(lambda c: abs(c.beta0 - 1.0) + abs(c.tau - 0.5) + (c.lag != 2))
    assert (cfg.beta0, cfg.lag, cfg.tau) == (1.0, 2, 0.5) and len(log) == 27
    cfg2, _ = tv.tune_s16(lambda c: 1.0)
    assert cfg2 == tv.s16_grid()[0]


def test_harmonic_features_swap_yoy_for_levels():
    assert tv.harmonic_features(["s2_ndvi_c_yoy", "s1_vv_c", "s1_vv_c_yoy", "s1_vh_c_cv12"]) == (
        "s2_ndvi_c", "s1_vv_c", "s1_vh_c_cv12")


def test_harmonic_season_recovers_known_amplitude():
    months = pd.date_range("2019-01-01", periods=48, freq="MS")
    w = 2 * np.pi * (months.month - 1) / 12
    df = pd.DataFrame({"site_id": "a", "month": months, "s2_ndvi_c": 0.4 + 0.2 * np.sin(w) - 0.1 * np.cos(w)})
    s = tv.HarmonicSeason.fit(df, ["s2_ndvi_c"])
    assert s.a[0] == pytest.approx(0.2) and s.b[0] == pytest.approx(-0.1)
    np.testing.assert_allclose(s.transform(df)["s2_ndvi_c"], 0.4)


# ------------------------------------------------------------------ frame adapter


def _frames(n_sites=24, seed=SEED):
    rng = np.random.default_rng([seed, 7])
    months = pd.date_range("2019-01-01", periods=72, freq="MS")
    feats, tg, folds = [], [], {}
    for i in range(n_sites):
        tech = "battery" if i % 2 == 0 else "ground_pv"
        s = sim.simulate_series(rng, "random30")
        sid = f"s{i:02d}"
        folds[sid] = i % 5
        w = np.sin(2 * np.pi * (months.month - 1) / 12)
        feats.append(pd.DataFrame({"site_id": sid, "month": months, "s1_vv_c": s.x[:, 0] + 2.0 * w,
                                   "s1_vh_c": s.x[:, 1], "s1_vv_c_yoy": s.x[:, 0], "s1_vvvh_c": s.x[:, 2]}))
        tg.append(pd.DataFrame({"site_id": sid, "month": months, "technology": tech, "state": s.z}))
    return pd.concat(feats, ignore_index=True), pd.concat(tg, ignore_index=True), folds


@pytest.mark.parametrize("name", list(tv.VARIANTS))
def test_fit_and_decode_every_variant(name):
    feats, tg, folds = _frames()
    dev = [s for s, f in folds.items() if f != 0]
    bat = [s for s in dev if int(s[1:]) % 2 == 0]
    pv = [s for s in dev if int(s[1:]) % 2 == 1]
    extra = {}
    if name == "s16_hazard_mid":
        extra["bocpd_cfg"], _ = tv.tune_s16(lambda c: c.tau)
    vf = tv.fit_variant(name, feats, tg, folds, bat, "battery", ("s1_vv_c_yoy", "s1_vh_c", "s1_vvvh_c"),
                        bocpd.BocpdConfig(), end="2023-12", pooled_sites={"battery": bat, "ground_pv": pv},
                        **extra)
    test_sites = [s for s, f in folds.items() if f == 0 and int(s[1:]) % 2 == 0]
    det = tv.decode_variant(vf, feats, test_sites, extra_of=lambda sid, ax: np.zeros((len(ax), 4)))
    assert set(det["method"]) == set(tv.VARIANTS[name].methods)
    assert set(det["sensitivity"]) == {name}
    assert ("S_prime_status" in det) == (name != "s3_three_state")
    assert vf.component().endswith(f"__{name}")
    if name == "s17_harmonic":
        assert vf.features == ("s1_vv_c", "s1_vh_c", "s1_vvvh_c")
        assert vf.season.a[0] == pytest.approx(2.0, abs=0.3)


def test_fit_refuses_test_fold_and_registry_columns():
    feats, tg, folds = _frames()
    with pytest.raises(ValueError, match="test fold"):
        tv.fit_variant("s3_viterbi", feats, tg, folds, list(folds), "battery", ("s1_vh_c",), bocpd.BocpdConfig())
    dev = [s for s, f in folds.items() if f != 0]
    bad = feats.assign(commissioning_date=pd.Timestamp("2020-01-01"))
    with pytest.raises(CircularityError):
        tv.fit_variant("s3_viterbi", bad, tg, folds, dev, "battery", ("commissioning_date",),
                       bocpd.BocpdConfig())


def test_s16_fit_needs_the_tuned_config():
    feats, tg, folds = _frames()
    dev = [s for s, f in folds.items() if f != 0]
    with pytest.raises(ValueError, match="tune_s16"):
        tv.fit_variant("s16_hazard_mid", feats, tg, folds, dev, "battery", ("s1_vh_c",), bocpd.BocpdConfig())


def test_register_names_the_adapter_variants():
    reg = {r[0]: r for r in sensitivities.REGISTER}
    for sid in ("S3", "S15", "S16", "S17"):
        names = {n.strip() for n in reg[sid][4].split(",")}
        assert names == set(tv.variants_of(sid))


def test_s15_emission_only_sequence_in_a_start_state_this_technology_never_has():
    """Rehearsal 2026-12-03: an emission-only sequence (the other technology's site) that starts operational,
    while no sequence of this technology starts so, was infeasible under this technology's pi. It must fit, and it
    must not change this technology's initial distribution or exit probabilities."""
    rng = np.random.default_rng(SEED)
    mu = np.array([0.0, 1.0, 2.0, 3.0])
    xs, zs = [], []
    for i in range(10):
        z = np.r_[np.zeros(20 + i), -np.ones(2), np.ones(3), -np.ones(2), 2 * np.ones(3), -np.ones(2),
                  3 * np.ones(8)].astype(int)
        xs.append((mu[np.clip(z, 0, 3)] + rng.normal(0, 0.3, len(z)))[:, None])
        zs.append(z)
    other_z = np.r_[3 * np.ones(5), -np.ones(3), 3 * np.ones(5)].astype(int)
    other_x = rng.normal(3.0, 0.3, (len(other_z), 1))
    p_own = tv.fit_variant_params(xs, zs, tv.FOUR)
    p_pool = tv.fit_variant_params([*xs, other_x], [*zs, other_z], tv.FOUR,
                                   emission_only=[False] * len(xs) + [True])
    assert np.all(np.isfinite(p_pool.h)) and p_pool.pi[3] == pytest.approx(p_own.pi[3])
    np.testing.assert_allclose(p_pool.h, p_own.h, rtol=1e-6)
