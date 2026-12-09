"""Block-level SCL screen score for the option D stage 1 pre-screen.

Implements the screen rule of ``docs/research/scan_screen_rule.md`` sections 2 and 3
(draft of 2026-12-09, status PROPOSAL, not pre-registered). SCL is the 20 m Sentinel-2
L2A scene classification; the classes follow ``docs/research/sentinel2.md``: 4
vegetation, 5 not vegetated, 6 water (the A5 clear set that marks a pixel valid), 2
dark area pixels, 8 to 10 cloud, 11 snow. SCL has no built-up class, so the rule
detects change, not state (draft section 2): clearing turns class 4 into class 5 over
hectares to tens of hectares, and the score is the year-over-year gain of the
not-vegetated share inside blocks of the 20 km scan cell (draft section 3).

Every function here is pure: numpy arrays in, numpy arrays or scalars out, no I/O, no
registry dates, no imagery. Block-months without valid pixels and seasons below the
valid-month floor are missing values (NaN), never interpolated (method guard of draft
section 3 points 1 and 2). numpy alone suffices, so pandas is not imported: placing
months in years is an integer comparison, not a dataframe operation.

Two quantities the draft leaves open are arguments, not constants: the block size
(draft section 3: proposal 100 m, 5 x 5 SCL pixels at 20 m, sensitivity 200 m) and
theta_screen (draft section 4); both are chosen outside this module.
"""

from __future__ import annotations

import warnings

import numpy as np

SCL_DARK = 2  # dark area pixels (cast shadows), docs/research/sentinel2.md
SCL_NOT_VEGETATED = 5  # not vegetated (bare soils), docs/research/sentinel2.md


def _block_counts(mask: np.ndarray, n_by: int, n_bx: int, block_px: int) -> np.ndarray:
    """Sum a (n_months, y, x) boolean mask over the block windows tiling the grid.

    Blocks tile the grid from the top left. The grid is padded to a whole number of
    blocks with False, so a partial edge block counts only its own pixels and no
    block is created beyond the grid.
    """
    n_months, y, x = mask.shape
    padded = np.pad(mask, ((0, 0), (0, n_by * block_px - y), (0, n_bx * block_px - x)),
                    constant_values=False)
    return padded.reshape(n_months, n_by, block_px, n_bx, block_px).sum(axis=(2, 4))


def block_fractions(scl: np.ndarray, valid: np.ndarray, block_px: int) -> dict[str, np.ndarray]:
    """Per-block monthly base statistics: p5, p2 and n_valid.

    Implements point 1 of section 3 of ``docs/research/scan_screen_rule.md`` (base
    statistics). ``scl`` is an integer array (n_months, y, x) of SCL classes and
    ``valid`` a boolean array of the same shape marking the valid pixels (SCL 4, 5
    and 6 under the A5 clear rule). Blocks are ``block_px`` by ``block_px`` windows
    tiling the grid from the top left; a partial edge block keeps its own share and
    nothing is padded into the statistics. For each month and block the function
    returns, as float arrays (n_months, n_by, n_bx):

    * ``p5``: the share of the block's valid pixels classed 5 (not vegetated),
    * ``p2``: the share of the block's valid pixels classed 2 (dark area pixels),
    * ``n_valid``: the count of valid pixels.

    A block-month with no valid pixel has NaN shares and a count of 0: it is
    missing, never interpolated (method guard of draft section 3 point 1).

    The draft fixes the valid set to SCL 4, 5 and 6 and still defines p2. Under that
    set p2 is identically 0, because class 2 is never valid. The sensitivity S-scr-1
    (draft section 3 point 4, p2 + p5) therefore needs a valid mask that keeps class 2
    as well, the blacklist reading of ``docs/research/sentinel2.md``. This function
    takes the mask as an argument and computes both shares over it, so the caller
    chooses the valid set and p2 + p5 stays the share of valid pixels classed 2 or 5.
    """
    scl = np.asarray(scl)
    valid = np.asarray(valid).astype(bool)
    if scl.ndim != 3:
        raise ValueError("scl must be an (n_months, y, x) array")
    if scl.shape != valid.shape:
        raise ValueError("scl and valid must have the same shape")
    if block_px < 1:
        raise ValueError("block_px must be at least 1")
    y, x = scl.shape[1:]
    n_by = -(-y // block_px)
    n_bx = -(-x // block_px)
    n_valid = _block_counts(valid, n_by, n_bx, block_px).astype(float)
    c5 = _block_counts(valid & (scl == SCL_NOT_VEGETATED), n_by, n_bx, block_px)
    c2 = _block_counts(valid & (scl == SCL_DARK), n_by, n_bx, block_px)
    with np.errstate(divide="ignore", invalid="ignore"):
        p5 = np.where(n_valid > 0, c5 / n_valid, np.nan)
        p2 = np.where(n_valid > 0, c2 / n_valid, np.nan)
    return {"p5": p5, "p2": p2, "n_valid": n_valid}


def _season_median(a: np.ndarray) -> np.ndarray:
    """nanmedian over the month axis; all-NaN slices stay NaN without the warning."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmedian(a, axis=0)


def _pair_gain(p5: np.ndarray, idx_y: np.ndarray, idx_p: np.ndarray,
               min_valid_months: int) -> np.ndarray:
    """Gain of one year pair for every block (draft section 3 point 2).

    The gain is the median over the current year's season months of p5 minus the
    previous season's per-block median. NaN wherever either season is below the
    valid-month floor. Empty seasons give NaN everywhere, so a year whose predecessor
    has no month inside the season stays missing rather than computed from nothing.
    """
    n_by, n_bx = p5.shape[1:]
    if len(idx_y) == 0 or len(idx_p) == 0:
        return np.full((n_by, n_bx), np.nan)
    cur = p5[idx_y]
    prev = p5[idx_p]
    ok_cur = (~np.isnan(cur)).sum(axis=0) >= min_valid_months
    ok_prev = (~np.isnan(prev)).sum(axis=0) >= min_valid_months
    med_prev = _season_median(prev)
    with np.errstate(invalid="ignore"):
        gain = _season_median(cur - med_prev)
    return np.where(ok_cur & ok_prev, gain, np.nan)


def season_gain(p5: np.ndarray, months: np.ndarray, season: tuple[int, int] = (4, 9),
                min_valid_months: int = 3) -> dict[int, np.ndarray]:
    """Per-block year-over-year not-vegetated gain, one array per year.

    Implements point 2 of section 3 of ``docs/research/scan_screen_rule.md`` (change
    score). The growing season is April to September by default (draft section 3
    point 2; snow and harvest confusion concentrate outside it). For a year Y the
    gain of a block is the median over the season's months of (p5_month -
    p5_season_median(Y-1)), the year-over-year not-vegetated gain. A block-year is
    NaN when either season holds fewer than ``min_valid_months`` non-NaN p5 values
    (the draft requires at least 3 valid months in both seasons); NaN months are
    never interpolated (method guard).

    ``p5`` is a float array (n_months, n_by, n_bx) of per-block monthly shares with
    NaN for missing block-months (the ``p5`` output of ``block_fractions``). The
    sensitivity S-scr-1 of draft section 3 point 4 reuses this function on p2 + p5.

    ``months`` is an integer array (n_months, 2) of (year, month) pairs, not a bare
    calendar-month array: with months missing through cloud and snow, a 1 to 12
    array cannot place its months in years, and a gap must stay a gap. Each pair
    must be unique and each calendar month 1 to 12. ``season`` is the inclusive
    (first, last) month window and must not wrap the year end.

    Returns a dict keyed by year (Python int, ascending). A year is keyed when its
    predecessor year is in the series; the first year has no predecessor and no key.
    A keyed year whose seasons are empty or below the guard is NaN, not absent.
    """
    p5 = np.asarray(p5, dtype=float)
    months = np.asarray(months)
    if p5.ndim != 3:
        raise ValueError("p5 must be an (n_months, n_by, n_bx) array")
    if months.ndim != 2 or months.shape != (p5.shape[0], 2):
        raise ValueError("months must be an (n_months, 2) integer array of (year, month)")
    if not np.issubdtype(months.dtype, np.integer):
        raise ValueError("months must be an (n_months, 2) integer array of (year, month)")
    year = months[:, 0]
    cal = months[:, 1]
    if ((cal < 1) | (cal > 12)).any():
        raise ValueError("calendar months must be between 1 and 12")
    if len(np.unique(months, axis=0)) != len(months):
        raise ValueError("months must be unique (year, month) pairs")
    first, last = season
    if not 1 <= first <= last <= 12:
        raise ValueError("season must be (first, last) calendar months with first <= last, "
                         "no wrap over the year end")
    if min_valid_months < 1:
        raise ValueError("min_valid_months must be at least 1")
    years = np.unique(year)
    in_season = (cal >= first) & (cal <= last)
    out: dict[int, np.ndarray] = {}
    for y in years:
        if (y - 1) not in years:
            continue
        idx_y = np.nonzero((year == y) & in_season)[0]
        idx_p = np.nonzero((year == y - 1) & in_season)[0]
        out[int(y)] = _pair_gain(p5, idx_y, idx_p, min_valid_months)
    return out


def flag_from_scores(gains_by_year: dict[int, np.ndarray], theta: float) -> np.ndarray:
    """Blocks whose gain exceeds theta in any year of the scan window.

    Implements point 3 of section 3 of ``docs/research/scan_screen_rule.md`` (flag):
    a block flags when its gain is strictly greater than ``theta`` in any year, and
    NaN never flags. ``gains_by_year`` is the dict returned by ``season_gain``, the
    scan window is the dict itself, and ``theta`` is theta_screen, chosen outside
    this module by the calibration of draft section 4; it must be finite. Returns a
    boolean (n_by, n_bx) array; the cell-level flag is ``cell_flagged``.
    """
    if not gains_by_year:
        raise ValueError("gains_by_year is empty, so the block shape is unknown")
    if not np.isfinite(theta):
        raise ValueError("theta must be finite")
    gains = []
    for y, g in gains_by_year.items():
        g = np.asarray(g, dtype=float)
        if g.ndim != 2:
            raise ValueError(f"the gain of year {y} must be an (n_by, n_bx) array")
        gains.append(g)
    shape = gains[0].shape
    if any(g.shape != shape for g in gains):
        raise ValueError("the gains of all years must have the same (n_by, n_bx) shape")
    return (np.stack(gains) > theta).any(axis=0)


def cell_flagged(flags: np.ndarray) -> bool:
    """The cell-level flag: the cell is flagged when any of its blocks flags.

    Implements point 3 of section 3 of ``docs/research/scan_screen_rule.md``: the
    block flags of ``flag_from_scores`` reduce to one boolean per 20 km cell with
    ``any``. An empty flag array (a cell without blocks) is False.
    """
    flags = np.asarray(flags)
    if flags.dtype != np.bool_:
        raise ValueError("flags must be a boolean array")
    return bool(flags.any())
