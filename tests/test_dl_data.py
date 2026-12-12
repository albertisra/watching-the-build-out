import numpy as np
import pandas as pd
import pytest
import xarray as xr

from bo.dl.data import CacheConfig, center_crop, channel_stats, chip_to_arrays


def _chip(n_months=4, size=8):
    months = pd.date_range("2016-12-01", periods=n_months, freq="MS")
    rng = np.random.default_rng(0)
    s2 = rng.uniform(0, 0.5, (n_months, 6, size, size)).astype(np.float32)
    vv = rng.uniform(-20, 0, (n_months, size, size)).astype(np.float32)
    vh = rng.uniform(-25, -5, (n_months, size, size)).astype(np.float32)
    s2[1] = np.nan  # a fully cloudy month
    s2[2, 3, 0, 0] = np.nan  # one band missing at one pixel
    vv[3, :, :] = np.nan
    return xr.Dataset(
        {
            "s2_refl": (("month", "band", "y", "x"), s2),
            "s1_vv_db": (("month", "y", "x"), vv),
            "s1_vh_db": (("month", "y", "x"), vh),
        },
        coords={"month": months, "band": ["B02", "B03", "B04", "B08", "B11", "B12"]},
    )


def test_center_crop_shape_and_position():
    a = np.arange(64).reshape(8, 8)
    c = center_crop(a, 4)
    assert c.shape == (4, 4)
    assert c[0, 0] == a[2, 2]
    with pytest.raises(ValueError):
        center_crop(a, 10)


def test_chip_to_arrays_masks_missing_without_interpolation():
    cfg = CacheConfig(start="2017-01-01", end="2017-03-01", crop=8)
    x, m, months = chip_to_arrays(_chip(), cfg)
    assert list(months) == ["2017-01", "2017-02", "2017-03"]  # December 2016 dropped by the window
    assert x.shape == (3, 8, 8, 8) and x.dtype == np.float16
    assert m.shape == (3, 2, 8, 8)
    # month index 0 here is the cloudy month of the fixture (2017-01)
    assert not m[0, 0].any() and (x[0, :6] == 0).all()
    # a single missing band invalidates the whole Sentinel-2 pixel
    assert m[1, 0, 0, 0] == 0 and m[1, 0, 1, 1] == 1
    # Sentinel-1 missing in the last month, Sentinel-2 unaffected
    assert not m[2, 1].any() and (x[2, 6:] == 0).all() and m[2, 0].all()
    assert np.isfinite(x.astype(np.float32)).all()


def test_channel_stats_ignore_masked_pixels():
    x = np.zeros((2, 1, 8, 2, 2), dtype=np.float16)
    mask = np.zeros((2, 1, 2, 2, 2), dtype=np.uint8)
    x[0, 0, 0] = 1.0
    mask[0, 0, 0] = 1  # only site 0 valid for Sentinel-2
    x[1, 0, 0] = 100.0  # masked, must not count
    mean, std = channel_stats(x, mask)
    assert mean[0] == pytest.approx(1.0)
    assert std[6] == 1.0  # no valid Sentinel-1 pixels: defaults kept
