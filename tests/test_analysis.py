"""Tests for the analysis workbench: loaders (schema and range checks) and aggregations.

The loaders are checked against synthetic frames written to tmp_path, so no produced data file
is needed; the aggregations are pure functions checked on hand-built frames with known results.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from bo.analysis import aggregate as agg
from bo.analysis import loaders

# ---------- loader helpers ----------

def _registry_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "site_id": ["B1", "P1", "P2"],
        "technology": ["battery", "ground_pv", "ground_pv"],
        "gross_kw": [2000.0, 1500.0, 3000.0],
        "power_kw": [2000.0, 1500.0, 3000.0],
        "usable_kwh": [4000.0, 0.0, 0.0],
        "reg_status": ["In Betrieb"] * 3,
        "bundesland": ["Bayern", "Hamburg", "Hamburg"],
        "reg_registration_date_first": pd.to_datetime(["2024-01-05", "2023-02-01", "2024-03-01"]),
        "reg_commissioning_date_first": pd.to_datetime(["2024-06-01", "2023-08-01", "2025-01-01"]),
    })


def _write_parquet(df: pd.DataFrame, path, **kwargs):
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path


class TestLoadRegistrySites:
    def test_loads_and_checks(self, tmp_path):
        path = _write_parquet(_registry_frame(), tmp_path / "sites.parquet")
        df = loaders.load_registry_sites(path)
        assert list(df["technology"].unique()) == ["battery", "ground_pv"]

    def test_missing_file_raises_with_name(self, tmp_path):
        with pytest.raises(loaders.TableError, match="does not exist"):
            loaders.load_registry_sites(tmp_path / "sites.parquet")

    def test_missing_column_raises(self, tmp_path):
        frame = _registry_frame().drop(columns=["usable_kwh"])
        path = _write_parquet(frame, tmp_path / "sites.parquet")
        with pytest.raises(loaders.TableError, match="usable_kwh"):
            loaders.load_registry_sites(path)

    def test_duplicate_site_id_raises(self, tmp_path):
        frame = pd.concat([_registry_frame(), _registry_frame().head(1)], ignore_index=True)
        path = _write_parquet(frame, tmp_path / "sites.parquet")
        with pytest.raises(loaders.TableError, match="not unique"):
            loaders.load_registry_sites(path)

    def test_unknown_technology_raises(self, tmp_path):
        frame = _registry_frame()
        frame.loc[0, "technology"] = "fusion"
        path = _write_parquet(frame, tmp_path / "sites.parquet")
        with pytest.raises(loaders.TableError, match="fusion"):
            loaders.load_registry_sites(path)

    def test_negative_capacity_raises(self, tmp_path):
        frame = _registry_frame()
        frame.loc[0, "gross_kw"] = -5.0
        path = _write_parquet(frame, tmp_path / "sites.parquet")
        with pytest.raises(loaders.TableError, match="outside"):
            loaders.load_registry_sites(path)

    def test_empty_usable_kwh_allowed_for_pv(self, tmp_path):
        frame = _registry_frame()
        frame.loc[1, "usable_kwh"] = float("nan")  # PV sites carry no storage
        path = _write_parquet(frame, tmp_path / "sites.parquet")
        df = loaders.load_registry_sites(path)
        assert df["usable_kwh"].isna().sum() == 1


def _feature_frame() -> pd.DataFrame:
    months = pd.date_range("2024-01-01", periods=6, freq="MS")
    return pd.DataFrame({
        "site_id": ["X"] * 6,
        "month": months,
        "s2_valid_c": [1.0] * 6,
        "s2_ndvi_c": [0.2, 0.3, np.nan, 0.5, 0.6, 0.7],
        "s2_ndpi_c": [-0.1, -0.2, np.nan, -0.4, -0.5, -0.6],
        "s2_b11_c": [0.1] * 6,
        "s1_valid_c": [1.0] * 6,
        "s1_vv_c": [-12.0, -11.5, -13.0, -12.2, -11.9, -12.4],
        "s1_vh_c": [-19.0] * 6,
    })


class TestLoadFeatures:
    def test_loads_and_allows_nan_months(self, tmp_path):
        path = _write_parquet(_feature_frame(), tmp_path / "features.parquet")
        df = loaders.load_features(path)
        assert df["s2_ndvi_c"].isna().sum() == 1

    def test_out_of_range_index_raises(self, tmp_path):
        frame = _feature_frame()
        frame.loc[0, "s2_ndvi_c"] = 1.5  # a normalised difference is bounded by construction
        path = _write_parquet(frame, tmp_path / "features.parquet")
        with pytest.raises(loaders.TableError, match="s2_ndvi_c"):
            loaders.load_features(path)

    def test_unbounded_ratio_accepted(self, tmp_path):
        # NDPI is (B11 - B08) / (B08 - B12), a ratio whose denominator crosses zero
        # (src/bo/features/indices.py), so values outside [-1, 1] are valid
        frame = _feature_frame()
        frame.loc[0, "s2_ndpi_c"] = 5.2
        path = _write_parquet(frame, tmp_path / "features.parquet")
        df = loaders.load_features(path)
        assert df["s2_ndpi_c"].iloc[0] == 5.2

    def test_non_finite_feature_raises(self, tmp_path):
        frame = _feature_frame()
        frame.loc[0, "s2_ndpi_c"] = float("inf")
        path = _write_parquet(frame, tmp_path / "features.parquet")
        with pytest.raises(loaders.TableError, match="non-finite"):
            loaders.load_features(path)

    def test_out_of_range_s1_db_raises(self, tmp_path):
        frame = _feature_frame()
        frame.loc[0, "s1_vv_c"] = -60.0
        path = _write_parquet(frame, tmp_path / "features.parquet")
        with pytest.raises(loaders.TableError, match="s1_vv_c"):
            loaders.load_features(path)

    def test_duplicate_site_month_raises(self, tmp_path):
        frame = pd.concat([_feature_frame(), _feature_frame().head(1)], ignore_index=True)
        path = _write_parquet(frame, tmp_path / "features.parquet")
        with pytest.raises(loaders.TableError, match="not unique"):
            loaders.load_features(path)

    def test_non_datetime_month_raises(self, tmp_path):
        frame = _feature_frame()
        frame["month"] = frame["month"].astype(str)
        path = _write_parquet(frame, tmp_path / "features.parquet")
        with pytest.raises(loaders.TableError, match="datetime"):
            loaders.load_features(path)


class TestLoadMarket:
    def test_spreads_load(self, tmp_path):
        frame = pd.DataFrame({
            "day": pd.to_datetime(["2024-01-01", "2024-01-02"]),
            "n": [24, 24],
            "complete": [True, True],
            "max_min": [50.0, 60.0],
            "top_bottom": [40.0, 45.0],
            "evening_midday": [20.0, 22.0],
            "post_switch": [True, True],
        })
        path = _write_parquet(frame, tmp_path / "spreads.parquet")
        df = loaders.load_market_spreads(path)
        assert len(df) == 2

    def test_spreads_out_of_range_raise(self, tmp_path):
        frame = pd.DataFrame({
            "day": pd.to_datetime(["2024-01-01"]),
            "n": [24], "complete": [True],
            "max_min": [5000.0], "top_bottom": [1.0], "evening_midday": [1.0],
            "post_switch": [True],
        })
        path = _write_parquet(frame, tmp_path / "spreads.parquet")
        with pytest.raises(loaders.TableError, match="max_min"):
            loaders.load_market_spreads(path)

    def test_prices_load(self, tmp_path):
        frame = pd.DataFrame({
            "ts_utc": pd.date_range("2024-01-01", periods=4, freq="15min", tz="UTC"),
            "price": [10.0, -5.0, 300.0, 42.0],
        })
        path = _write_parquet(frame, tmp_path / "prices.parquet")
        df = loaders.load_market_prices(path)
        assert len(df) == 4


class TestLoadLabelCounts:
    def _store(self, tmp_path, rows):
        import bo.labelling.labels as lab

        frame = pd.DataFrame(rows, columns=[
            "label_id", "record_type", "queue_id", "labeller_id", "is_relabel", "voids_label_id",
            "label_source",
        ])
        frame.to_csv(tmp_path / lab.LABELS_FILE, index=False)
        return tmp_path

    def test_counts_and_voids(self, tmp_path):
        store = self._store(tmp_path, [
            ["a", "label", "L1-0001", "author", "False", "", "author"],
            ["b", "label", "L1-0002", "author", "False", "", "author"],
            ["c", "label", "L1-0002", "author", "True", "", "author"],  # blind repeat
            ["d", "dop_review", "L1-0001", "author", "False", "", "author"],
            ["e", "label", "L1-0003", "ai_x", "False", "", "model"],
            ["f", "label", "L1-0004", "ai_x", "False", "", "model"],
            ["g", "void", "", "author", "False", "f", "model"],  # voids f
        ])
        counts = loaders.load_label_counts(store)
        by = {(r["labeller_id"], r["record_type"]): r for _, r in counts.iterrows()}
        assert by[("author", "label")]["n_rows"] == 3
        assert by[("author", "label")]["n_items"] == 2
        assert by[("author", "label")]["n_relabel_rows"] == 1
        assert by[("author", "dop_review")]["n_rows"] == 1
        assert by[("ai_x", "label")]["n_rows"] == 1  # two written, one voided (g voids f)
        # never an answer column in the output
        assert not set(counts.columns) & {"site_class", "note", "confidence"}


# ---------- aggregations ----------

class TestAggregations:
    def test_capacity_by_state_sums_mw(self):
        out = agg.capacity_by_state(_registry_frame(), "ground_pv")
        assert out.loc[out["bundesland"] == "Hamburg", "gross_mw"].iloc[0] == pytest.approx(4.5)
        assert out.loc[out["bundesland"] == "Hamburg", "n_sites"].iloc[0] == 2

    def test_capacity_by_state_unknown_tech_raises(self):
        with pytest.raises(ValueError, match="unknown technology"):
            agg.capacity_by_state(_registry_frame(), "wind")

    def test_events_by_month_counts(self):
        out = agg.events_by_month(_registry_frame(), "ground_pv", "commissioning")
        assert out.loc[out["month"] == pd.Timestamp("2023-08-01"), "n_sites"].iloc[0] == 1
        assert out.loc[out["month"] == pd.Timestamp("2025-01-01"), "n_sites"].iloc[0] == 1
        assert out["n_sites"].sum() == 2

    def test_events_by_month_empty(self):
        frame = _registry_frame()
        frame["reg_commissioning_date_first"] = pd.NaT
        out = agg.events_by_month(frame, "battery", "commissioning")
        assert len(out) == 0

    def test_capacity_stock_cumulative(self):
        out = agg.capacity_stock(_registry_frame(), "battery")
        # one battery site, commissioned 2024-06, so the stock holds exactly that month: 2 MW / 4 MWh
        assert len(out) == 1
        assert out.iloc[0]["month"] == pd.Timestamp("2024-06-01")
        assert out.iloc[0]["gross_mw"] == pytest.approx(2.0)
        assert out.iloc[0]["usable_mwh"] == pytest.approx(4.0)
        assert out.iloc[0]["n_sites"] == 1

    def test_capacity_stock_accumulates_over_months(self):
        frame = pd.DataFrame({
            "site_id": ["B1", "B2"],
            "technology": ["battery"] * 2,
            "reg_status": ["In Betrieb"] * 2,
            "gross_kw": [1000.0, 3000.0],
            "power_kw": [1000.0, 3000.0],
            "usable_kwh": [2000.0, 6000.0],
            "reg_commissioning_date_first": pd.to_datetime(["2024-01-01", "2024-03-01"]),
        })
        out = agg.capacity_stock(frame, "battery")
        assert len(out) == 3  # January to March 2024
        assert out.iloc[0]["gross_mw"] == pytest.approx(1.0)
        assert out.iloc[1]["gross_mw"] == pytest.approx(1.0)  # February: no commissioning
        assert out.iloc[2]["gross_mw"] == pytest.approx(4.0)  # March: the second site adds 3 MW
        assert out.iloc[2]["n_sites"] == 2

    def test_capacity_stock_empty(self):
        frame = _registry_frame()
        frame["reg_commissioning_date_first"] = pd.NaT
        assert len(agg.capacity_stock(frame, "battery")) == 0

    def test_size_distribution_bins(self):
        out = agg.size_distribution(_registry_frame(), "battery", n_bins=2)
        assert out["n_sites"].sum() == 1
        assert (out["bin_left_mw"] <= out["bin_right_mw"]).all()

    def test_feature_series_and_errors(self):
        frame = _feature_frame()
        series = agg.feature_series(frame, "X", ["s2_ndvi_c", "s1_vv_c"])
        assert len(series) == 6
        assert series["s2_ndvi_c"].isna().sum() == 1  # gaps stay gaps
        with pytest.raises(ValueError, match="no feature rows"):
            agg.feature_series(frame, "Y", ["s2_ndvi_c"])
        with pytest.raises(ValueError, match="unknown feature column"):
            agg.feature_series(frame, "X", ["s2_typo_c"])

    def test_feature_climatology_median(self):
        frame = _feature_frame()
        frame["month"] = pd.to_datetime([
            "2024-01-01", "2023-01-15", "2024-01-01", "2023-01-01", "2024-01-01", "2025-01-01",
        ])
        out = agg.feature_climatology(frame, "s1_vv_c")
        jan = out.loc[out["calendar_month"] == 1, "median"].iloc[0]
        assert jan == pytest.approx(np.median([-12.0, -11.5, -13.0, -12.2, -11.9, -12.4]))

    def test_feature_climatology_grouped(self):
        frame = _feature_frame()
        by = pd.Series(["a", "a", "b", "b", "a", "b"])
        out = agg.feature_climatology(frame, "s1_vv_c", by=by)
        assert set(out["group"]) == {"a", "b"}
        with pytest.raises(ValueError, match="align"):
            agg.feature_climatology(frame, "s1_vv_c", by=pd.Series(["a"]))

    def test_spread_series(self):
        spreads = pd.DataFrame({
            "day": pd.to_datetime(["2024-01-02", "2024-01-01"]),
            "max_min": [60.0, 50.0],
            "complete": [True, True],
            "post_switch": [True, True],
        })
        out = agg.spread_series(spreads, "max_min")
        assert out["day"].is_monotonic_increasing
        with pytest.raises(ValueError, match="unknown spread metric"):
            agg.spread_series(spreads, "typo")

    def test_price_daily(self):
        prices = pd.DataFrame({
            "ts_utc": pd.to_datetime([
                "2024-01-01 00:00", "2024-01-01 12:00", "2024-01-02 00:00",
            ]),
            "price": [10.0, 30.0, 20.0],
        })
        out = agg.price_daily(prices)
        assert len(out) == 2
        first = out[out["day"] == pd.Timestamp("2024-01-01")].iloc[0]
        assert first["mean_eur_mwh"] == pytest.approx(20.0)
        assert first["min_eur_mwh"] == pytest.approx(10.0)
        assert first["max_eur_mwh"] == pytest.approx(30.0)
