"""Screen score tests: hand-computed synthetic SCL grids, no network, no imagery.

Every expected number below is computed by hand from the synthetic grid that produces
it, following the rule draft ``docs/research/scan_screen_rule.md`` sections 2 and 3.
The valid mask is the A5 clear set (SCL 4, 5, 6) unless a test says otherwise; the
S-scr-1 sensitivity also keeps class 2 valid.
"""

from __future__ import annotations

import numpy as np
import pytest

from bo.imagery import screen_score as S

A5 = (4, 5, 6)  # the primary valid set of the draft, section 3 point 1
WITH_DARK = (2, 4, 5, 6)  # the S-scr-1 valid set: A5 plus dark area pixels


def _months(year, cal):
    """One year's calendar months as the (n, 2) (year, month) array the rule takes."""
    return np.array([[year, c] for c in cal], dtype=int)


def test_block_fractions_exact_p5_and_n_valid():
    """A 3 by 4 grid in 2 by 2 blocks; the second block row holds one row of pixels."""
    scl = np.array([[[4, 5, 6, 8],
                     [5, 9, 2, 5],
                     [4, 4, 5, 0]]])
    out = S.block_fractions(scl, np.isin(scl, A5), 2)
    # block (0, 0): valid 4, 5, 5 (the 9 is not): p5 = 2/3
    # block (0, 1): valid 6, 5 (the 8 and the 2 are not): p5 = 1/2
    # block (1, 0): the single last row, valid 4, 4: p5 = 0
    # block (1, 1): valid 5 only (the 0 is not): p5 = 1, no padding in the denominator
    np.testing.assert_allclose(out["p5"], [[[2 / 3, 0.5], [0.0, 1.0]]])
    np.testing.assert_allclose(out["n_valid"], [[[3.0, 2.0], [2.0, 1.0]]])
    assert out["p5"].shape == out["p2"].shape == out["n_valid"].shape == (1, 2, 2)


def test_p2_fractions_and_the_valid_set_choice():
    """Under A5, class 2 is never valid, so p2 is identically 0; the S-scr-1 valid set
    gives the hand-computed p2, and p2 + p5 is the share of valid pixels classed 2 or 5."""
    scl = np.array([[[2, 5, 4],
                     [2, 2, 9]]])
    a5 = S.block_fractions(scl, np.isin(scl, A5), 2)
    np.testing.assert_allclose(a5["p2"], [[[0.0, 0.0]]])
    np.testing.assert_allclose(a5["p5"], [[[1.0, 0.0]]])
    np.testing.assert_allclose(a5["n_valid"], [[[1.0, 1.0]]])
    dark = S.block_fractions(scl, np.isin(scl, WITH_DARK), 2)
    # block (0, 0): four valid pixels, one class 5, three class 2
    # block (0, 1): one valid pixel (the 9 is not), neither class 2 nor 5
    np.testing.assert_allclose(dark["p2"], [[[0.75, 0.0]]])
    np.testing.assert_allclose(dark["p5"], [[[0.25, 0.0]]])
    np.testing.assert_allclose(dark["n_valid"], [[[4.0, 1.0]]])
    np.testing.assert_allclose(dark["p2"] + dark["p5"], [[[1.0, 0.0]]])


def test_all_invalid_month_gives_nan_shares_and_zero_count():
    """A month of cloud classes 8, 9, 10 has no valid pixel: NaN shares, count 0."""
    scl = np.array([[[4, 5], [5, 6]],
                    [[8, 9], [9, 10]]])
    out = S.block_fractions(scl, np.isin(scl, A5), 2)
    np.testing.assert_allclose(out["n_valid"], [[[4.0]], [[0.0]]])
    np.testing.assert_allclose(out["p5"][0], [[0.5]])
    assert np.isnan(out["p5"][1]).all()
    assert np.isnan(out["p2"][1]).all()


def test_partial_edge_blocks_keep_their_own_share():
    """A 4 by 4 grid in 3 by 3 blocks: the edge blocks hold three pixels or one corner
    pixel, and every share divides by that block's own valid count."""
    scl = np.array([[[5, 4, 4, 4],
                     [4, 4, 5, 4],
                     [4, 5, 4, 4],
                     [4, 4, 4, 5]]])
    out = S.block_fractions(scl, np.isin(scl, A5), 3)
    # block (0, 0) holds the class 5 at (0, 0), (1, 2) and (2, 1): p5 = 3/9
    # block (1, 1) is the single corner pixel (3, 3), class 5: p5 = 1
    np.testing.assert_allclose(out["p5"], [[[1 / 3, 0.0], [0.0, 1.0]]])
    np.testing.assert_allclose(out["n_valid"], [[[9.0, 3.0], [3.0, 1.0]]])


def _two_year_p5():
    """24 months of 2024 and 2025, two blocks, all values binary-exact fractions.

    Block A: season 2024 [0.25, 0.25, 0.5, 0.5, 0.75, 0.75] with median 0.5, season
    2025 [0.75, 0.75, 0.75, 1.0, 1.0, 1.0] with differences [0.25, 0.25, 0.25, 0.5,
    0.5, 0.5] and median 0.375. Block B: 0.25 across the 2024 season, 0.5 across 2025,
    gain 0.25. The off-season values (1.0 in 2024, 0.0 in 2025) move both medians if
    the season filter leaks.
    """
    a24 = [1.0] * 3 + [0.25, 0.25, 0.5, 0.5, 0.75, 0.75] + [1.0] * 3
    a25 = [0.0] * 3 + [0.75, 0.75, 0.75, 1.0, 1.0, 1.0] + [0.0] * 3
    b24 = [0.0] * 3 + [0.25] * 6 + [0.0] * 3
    b25 = [0.0] * 3 + [0.5] * 6 + [0.0] * 3
    p5 = np.array([[a, b] for a, b in zip(a24 + a25, b24 + b25)]).reshape(24, 1, 2)
    months = np.vstack([_months(2024, range(1, 13)), _months(2025, range(1, 13))])
    return p5, months


def test_season_gain_exact_on_a_two_year_series():
    p5, months = _two_year_p5()
    gains = S.season_gain(p5, months)
    assert list(gains) == [2025]  # 2024 has no predecessor in the series
    assert all(isinstance(y, int) for y in gains)
    np.testing.assert_allclose(gains[2025], [[0.375, 0.25]])


def _guard_p5():
    """Two years of season months only (April to September), three blocks.

    Block A: six valid months in 2024 and five in 2025 (one NaN), gain 0.25 from the
    differences [0, 0.25, 0.25, 0.5, 0.5]. Block B: two valid months in 2024, below
    the floor of 3. Block C: two valid months in 2025, below the floor of 3.
    """
    months = np.vstack([_months(2024, range(4, 10)), _months(2025, range(4, 10))])
    a = [0.25, 0.25, 0.5, 0.5, 0.75, 0.75] + [0.5, np.nan, 0.75, 0.75, 1.0, 1.0]
    b = [0.25, 0.25, np.nan, np.nan, np.nan, np.nan] + [1.0] * 6
    c = [0.5] * 6 + [0.75, 0.75, np.nan, np.nan, np.nan, np.nan]
    p5 = np.array([a, b, c], dtype=float).T.reshape(12, 1, 3)
    return p5, months


def test_min_valid_months_guard():
    p5, months = _guard_p5()
    gains = S.season_gain(p5, months)
    np.testing.assert_allclose(gains[2025], [[0.25, np.nan, np.nan]])
    # a lower floor admits B (median 0.25 of 2024, differences 0.75) and C (0.25)
    gains2 = S.season_gain(p5, months, min_valid_months=2)
    np.testing.assert_allclose(gains2[2025], [[0.25, 0.75, 0.25]])
    # a floor of 6 fails block A too: 2025 has only five non-NaN months
    gains6 = S.season_gain(p5, months, min_valid_months=6)
    assert np.isnan(gains6[2025]).all()
    flags = S.flag_from_scores(gains, 0.2)  # NaN blocks never flag
    assert flags.tolist() == [[True, False, False]]
    assert S.cell_flagged(flags)


def test_year_keys_need_a_predecessor_and_empty_seasons_give_nan():
    """2023 is present only in December, so 2024 is keyed but NaN (its previous season
    is empty); 2025 computes normally. A series with a missing year keys nothing."""
    months = np.vstack([_months(2023, [12]), _months(2024, range(4, 10)),
                        _months(2025, range(4, 10))])
    gains = S.season_gain(np.full((13, 1, 1), 0.5), months)
    assert list(gains) == [2024, 2025]
    assert np.isnan(gains[2024]).all()
    np.testing.assert_allclose(gains[2025], [[0.0]])  # constant p5: zero gain
    gapped = S.season_gain(np.full((12, 1, 1), 0.5),
                           np.vstack([_months(2024, range(4, 10)),
                                      _months(2026, range(4, 10))]))
    assert gapped == {}


def test_input_validation():
    scl = np.ones((1, 2, 2), int)
    valid = np.ones((1, 2, 2), bool)
    with pytest.raises(ValueError, match="same shape"):
        S.block_fractions(scl, np.ones((1, 2, 3), bool), 2)
    with pytest.raises(ValueError, match="n_months, y, x"):
        S.block_fractions(np.ones((2, 2), int), np.ones((2, 2), bool), 2)
    with pytest.raises(ValueError, match="block_px"):
        S.block_fractions(scl, valid, 0)
    p5 = np.full((6, 1, 1), 0.5)
    ok_months = _months(2024, range(4, 10))
    with pytest.raises(ValueError, match="n_months, 2"):
        S.season_gain(p5, np.array([4, 5, 6, 7, 8, 9]))
    with pytest.raises(ValueError, match="n_months, 2"):
        S.season_gain(p5, np.vstack([ok_months, _months(2025, [4])]))
    with pytest.raises(ValueError, match="integer array"):
        S.season_gain(p5, np.array([[2024.0, c] for c in range(4, 10)]))
    with pytest.raises(ValueError, match="between 1 and 12"):
        S.season_gain(p5, _months(2024, [13, 4, 5, 6, 7, 8]))
    with pytest.raises(ValueError, match="unique"):
        S.season_gain(p5, _months(2024, [4, 4, 5, 6, 7, 8]))
    with pytest.raises(ValueError, match="no wrap"):
        S.season_gain(p5, ok_months, season=(9, 4))
    with pytest.raises(ValueError, match="no wrap"):
        S.season_gain(p5, ok_months, season=(4, 13))
    with pytest.raises(ValueError, match="at least 1"):
        S.season_gain(p5, ok_months, min_valid_months=0)


def test_flag_from_scores_respects_theta_and_nan_never_flags():
    gains = {2024: np.array([[0.5, 0.2]]), 2025: np.array([[0.1, 0.3]])}
    assert S.flag_from_scores(gains, 0.25).tolist() == [[True, True]]
    assert S.flag_from_scores(gains, 0.35).tolist() == [[True, False]]
    nan_gains = {2024: np.array([[np.nan, 0.4]])}
    assert S.flag_from_scores(nan_gains, 0.25).tolist() == [[False, True]]
    # equality does not flag: the rule is strictly greater
    assert not S.flag_from_scores({2024: np.array([[0.25]])}, 0.25).any()


def test_flag_from_scores_validation():
    with pytest.raises(ValueError, match="empty"):
        S.flag_from_scores({}, 0.1)
    with pytest.raises(ValueError, match="finite"):
        S.flag_from_scores({2024: np.zeros((1, 1))}, np.nan)
    with pytest.raises(ValueError, match="finite"):
        S.flag_from_scores({2024: np.zeros((1, 1))}, np.inf)
    with pytest.raises(ValueError, match="same"):
        S.flag_from_scores({2024: np.zeros((1, 1)), 2025: np.zeros((2, 1))}, 0.1)
    with pytest.raises(ValueError, match="n_by, n_bx"):
        S.flag_from_scores({2024: np.zeros(1)}, 0.1)


def test_cell_flagged_is_any_over_blocks():
    assert S.cell_flagged(np.array([[True, False], [False, False]]))
    assert not S.cell_flagged(np.array([[False, False], [False, False]]))
    assert not S.cell_flagged(np.zeros((0, 0), bool))
    with pytest.raises(ValueError, match="boolean"):
        S.cell_flagged(np.zeros((2, 2), float))


def test_determinism_same_input_twice_identical_output():
    scl = np.array([[[4, 5, 6, 8],
                     [5, 9, 2, 5],
                     [4, 4, 5, 0]]])
    valid = np.isin(scl, A5)
    a = S.block_fractions(scl, valid, 2)
    b = S.block_fractions(scl, valid, 2)
    for key in a:
        assert np.array_equal(a[key], b[key], equal_nan=True)
    p5, months = _two_year_p5()
    g1 = S.season_gain(p5, months)
    g2 = S.season_gain(p5, months)
    assert list(g1) == list(g2)
    for year in g1:
        assert np.array_equal(g1[year], g2[year], equal_nan=True)
    f1 = S.flag_from_scores(g1, 0.3)
    f2 = S.flag_from_scores(g1, 0.3)
    assert np.array_equal(f1, f2)
