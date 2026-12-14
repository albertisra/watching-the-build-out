"""Reviewer checks moved into code (bo.dl.d8_review_checks)."""

import numpy as np
import pandas as pd

from bo.dl import d8_review_checks as rc


def test_choice_draws_resample_whole_blocks():
    g = np.repeat(np.array(["a", "b", "c"]), [2, 3, 1])
    draws = rc.choice_draws(g, 20, seed=7)
    assert len(draws) == 20
    for d in draws:
        counts = pd.Series(g[d]).value_counts()
        for blk, n in counts.items():
            assert n % (g == blk).sum() == 0
    assert all(np.array_equal(a, b) for a, b in zip(draws, rc.choice_draws(g, 20, seed=7), strict=True))


def test_review_files_have_no_coordinates_and_labels():

    for f in (rc.MC_FILE, rc.S1_FILE, rc.POOL_FILE):
        t = pd.read_csv(f)
        assert "quantity_type" in t
        assert not {"lon", "lat", "x", "y"} & set(t.columns)


def test_registered_seed_reproduces_d8_contrasts():
    from bo import paths

    t = pd.read_csv(rc.MC_FILE)
    c = pd.read_csv(paths.RESULTS / "dl" / "d8_contrasts.csv")
    ref = c[(c.contrast == "scratch_minus_gb") & np.isclose(c.fraction, 1.0)].iloc[0]
    mine = t[t.is_registered_seed].iloc[0]
    assert np.isclose(mine.block_boot_lo_975, ref.block_boot_lo_975)
    assert np.isclose(mine.block_boot_hi_975, ref.block_boot_hi_975)
