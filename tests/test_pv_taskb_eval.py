"""Task B step 1 evaluation (`bo.dl.pv.evaluate_image_labels`) on a hand-computed synthetic frame (review pv-final O3)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from bo.dl import pv
from bo.labelling.schema import month_index


def _frames():
    a, b = month_index("2020-11"), month_index("2021-01")  # bracket [a, b], before the hold-out window H
    t0 = month_index(pv.T0)
    cases = {  # pv_id: (status, decoded month, expected signed error)
        "inside": ("detected", a + 1, 0.0),
        "early": ("detected", a - 5, -5.0),
        "late": ("detected", b + 2, 2.0),
        "miss": ("not_detected", np.nan, np.inf),
        "left": ("left_censored", t0, float(t0 - a)),  # uses its month: 2017-12 minus 2020-11 = -35
    }
    det = pd.DataFrame([{"pv_id": k, "arm": "sc", "tau": pv.TAU, "status": s, "month_index": m,
                         "fold": 1, "block_id": f"B{i}", "source": "queue"}
                        for i, (k, (s, m, _)) in enumerate(cases.items())])
    tg = pd.DataFrame([{"pv_id": k, "event": "struct", "a": float(a), "b": float(b)} for k in cases])
    return det, tg, {k: v[2] for k, v in cases.items()}


def test_bracket_errors_hand_computed():
    _, tg, exp = _frames()
    det, _, _ = _frames()
    d = det.set_index("pv_id")
    for k, e in exp.items():
        assert pv.bracket_error(float(d.loc[k, "month_index"]), tg.a[0], tg.b[0]) == e
    assert exp["left"] == -35.0


def test_evaluate_image_labels_hand_computed():
    det, tg, _ = _frames()
    out = pv.evaluate_image_labels(det, tg)
    assert set(out.period) == {"all", "before_H"}
    r = out[out.period == "all"].iloc[0]
    # |e| = 0, 5, 2, inf, 35 -> median 5; within 2: 2 of 5; capped at 12: (0 + 5 + 2 + 12 + 12) / 5 = 6.2
    assert r["n"] == 5 and r["n_miss"] == 1 and r["n_blocks"] == 5
    assert r["mdae"] == pytest.approx(5.0)
    assert r["share_within_2"] == pytest.approx(0.4)
    assert r["capped_mean_abs"] == pytest.approx(6.2)
    # signed median among detections (miss excluded): median of 0, -5, 2, -35 = -2.5
    assert r["signed_median_non_miss"] == pytest.approx(-2.5)
    # n < 10: points only, no interval and no H2 reading
    assert "mdae_lo" not in out.columns or np.isnan(r.get("mdae_lo", np.nan))
    b = out[out.period == "before_H"].iloc[0]
    assert b["mdae"] == r["mdae"] and b["n"] == 5
