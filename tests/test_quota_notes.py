"""Quota log notes never hold site coordinates (review dl-pv-closure M-1)."""

import csv

import pandas as pd
import pytest

from bo.dl import pool
from bo.imagery import quota


@pytest.mark.parametrize("note", ["12.42793,49.58912", "x 9.12345, 52.12345 y", "4321000,3210000",
                                  "4321000.5;3210000.0"])
def test_note_with_coordinates_is_refused(note, tmp_path):
    assert quota.note_has_coordinates(note)
    with pytest.raises(ValueError, match="coordinates"):
        quota.Stage("s", "p", note=note, log=tmp_path / "q.csv")
    with pytest.raises(ValueError, match="coordinates"):
        quota.append_ee_row("s", 1.0, note=note, log=tmp_path / "q.csv")
    with pytest.raises(ValueError, match="coordinates"):
        quota.append_request_row("s", 1.0, note=note, log=tmp_path / "q.csv")


@pytest.mark.parametrize("note", ["pool_id=rnd_00000", "10 sites 32px 2017-01..2026-10", "2017-01..2026-10 scale=0.5",
                                  "reg_PV-SEE912809754810 2024", "osm_way_1095199784", ""])
def test_ordinary_notes_pass(note):
    assert not quota.note_has_coordinates(note)


def test_pool_site_rows_log_pool_id_not_coordinates(tmp_path):
    log = tmp_path / "q.csv"
    sites = pd.DataFrame({"pool_id": ["rnd_00007"], "lon": [12.42793], "lat": [49.58912]})

    def stage(*a, **kw):
        return quota.Stage(*a, log=log, **kw)

    fetch = pool.logged_fetch(sites, stage, fetch_fn=lambda lon, lat, cfg: "ok")
    assert fetch(12.42793, 49.58912, None) == "ok"
    with open(log) as f:
        rows = list(csv.DictReader(f))
    assert [r["note"] for r in rows] == ["pool_id=rnd_00007"]
    assert not quota.note_has_coordinates(rows[0]["note"])


def test_tracked_quota_log_holds_no_coordinates():
    q = pd.read_csv(quota.QUOTA_LOG, dtype=str, keep_default_na=False, usecols=["stage", "note"])
    bad = q[q["note"].map(quota.note_has_coordinates)]
    assert bad.empty, f"{len(bad)} quota log notes hold coordinate pairs (stages {sorted(set(bad['stage']))})"
