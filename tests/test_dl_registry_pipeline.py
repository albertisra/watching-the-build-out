"""Synthetic checks for src/bo/dl/registry_pipeline.py."""

import pandas as pd

from bo.dl import registry_pipeline as rp


def _unit(site, tech, status, kw, lat=50.0, lon=10.0, comm=None, plan=None, past=False, state="ok"):
    return {
        "site_id": site, "technology": tech, "reg_status": status, "power_kw": kw, "bundesland": "X",
        "coord_state": state, "lat": lat, "lon": lon, "coord_unc_m": 7.0,
        "reg_commissioning_date": pd.Timestamp(comm) if comm else pd.NaT,
        "reg_planned_commissioning_date": pd.Timestamp(plan) if plan else pd.NaT,
        "reg_flag_commissioning_placeholder": False, "reg_flag_commissioning_before_1990": False,
        "reg_flag_commissioning_future": False, "reg_flag_planned_date_in_past": past,
    }  # fmt: skip


def _frame():
    return pd.DataFrame(
        [
            _unit("B1", "battery", "In Planung", 30000, plan="2027-03-01"),
            _unit("B2", "battery", "In Planung", 2000, plan="2025-01-01", past=True),
            _unit("B3", "battery", "In Planung", 150000, state="missing", lat=None, lon=None),
            _unit("B4", "battery", "In Betrieb", 4000, comm="2019-05-01"),
            _unit("B4", "battery", "In Betrieb", 3000, comm="2020-01-01"),
            _unit("B4", "battery", "In Planung", 6000, plan="2028-01-01"),
            _unit("P1", "ground_pv", "In Betrieb", 25000, comm="2016-06-01"),
            _unit("P2", "ground_pv", "In Betrieb", 1500, comm="2024-02-01"),
        ]
    )


def test_size_class_edges():
    s = rp.size_class(pd.Series([1.0, 4.99, 5.0, 19.9, 20.0, 99.9, 100.0, 0.5]))
    assert list(s[:7]) == ["1-5", "1-5", "5-20", "5-20", "20-100", "20-100", ">=100"]
    assert pd.isna(s.iloc[7])


def test_status_sites_split_mixed_site():
    ss = rp.build_status_sites(_frame())
    b4 = ss[ss.site_id == "B4"].set_index("reg_status")
    assert b4.loc["In Betrieb", "mw"] == 7.0 and b4.loc["In Betrieb", "n_units"] == 2
    assert b4.loc["In Planung", "mw"] == 6.0
    assert b4.loc["In Betrieb", "size_class"] == "5-20"


def test_pipeline_shares_and_no_coordinates():
    t = rp.pipeline_by_size(rp.build_status_sites(_frame()))
    p = t[(t.technology == "battery") & (t.status == "In Planung")].set_index("size_class")
    assert abs(p["share_of_mw_in_technology_status"].sum() - 1.0) < 1e-9
    assert p.loc[">=100", "share_sites_with_usable_coords"] == 0.0
    assert p.loc["1-5", "share_planned_date_in_past"] == 1.0
    assert p.loc["20-100", "planned_year_2027_sites"] == 1
    assert p.loc[">=100", "planned_year_none_sites"] == 1
    assert not {"lat", "lon"} & set(t.columns)
    assert (t["quantity_type"] == "observed").all()


def test_backtest_and_candidates():
    ss = rp.build_status_sites(_frame())
    b = rp.backtest_base(ss)
    assert b["year"].min() == 2017 and b["year"].max() == 2026
    assert b[(b.technology == "ground_pv")]["sites"].sum() == 1  # 2016 site excluded
    assert b[(b.technology == "battery") & (b.year == 2019)]["mw"].sum() == 7.0
    c = rp.candidates(ss, {"B1"})
    assert set(c.site_id) == {"B1", "B2", "B3", "B4", "P2"}
    assert c.set_index(["site_id", "status"]).loc[("B1", "In Planung"), "in_queue"]
    assert c[c.site_id == "B1"]["registry_month"].iloc[0] == "2027-03"
    s = rp.candidates_summary(c)
    assert not {"lat", "lon"} & set(s.columns)
    assert s["sites"].sum() == len(c)
