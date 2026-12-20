"""Min/max decimation and the held value at the cursor."""

import math

import numpy as np

from AMS_Viewer.decimate import insert_gaps, minmax, value_at


def _signal(n=100_000):
    t = np.arange(n) * 0.02
    v = np.sin(t).astype(np.float32)
    if n > 60_000:
        v[12_345] = 9.0      # spike
        v[54_321] = -7.0     # dip
    return t, v


def test_keeps_exact_min_and_max_with_bounded_length():
    t, v = _signal()
    td, vd, raw = minmax(t, v, 0, t[-1], 500)
    assert not raw
    assert len(td) <= 2 * 500 + 2
    assert np.all(np.diff(td) >= 0)
    assert np.nanmax(vd) == 9.0 and np.nanmin(vd) == -7.0


def test_small_ranges_are_returned_raw_with_edge_samples():
    t, v = _signal(1000)
    td, vd, raw = minmax(t, v, 1.0, 2.0, 500)
    assert raw
    assert td[0] < 1.0 and td[-1] > 2.0
    assert np.array_equal(vd, v[(t >= td[0]) & (t <= td[-1])].astype(np.float64))


def test_all_nan_bucket_becomes_one_null():
    t = np.arange(10_000) * 0.01
    v = np.ones(10_000, dtype=np.float32)
    v[4000:6000] = np.nan
    _, vd, _ = minmax(t, v, 0, t[-1], 100)
    assert np.isnan(vd).any()
    assert np.nanmin(vd) == 1.0


def test_gaps_break_the_line():
    t = np.array([0.0, 0.02, 0.04, 5.0, 5.02])
    tg, vg = insert_gaps(t, np.ones(5), gap_s=0.5)
    assert len(tg) == 6 and math.isnan(vg[3]) and 0.04 < tg[3] < 5.0


def test_empty_range():
    t, v = _signal(100)
    td, vd, raw = minmax(t, v, 500.0, 600.0, 100)
    assert len(td) <= 1


def test_value_at_holds_and_goes_stale():
    t = np.array([0.0, 1.0, 2.0])
    v = np.array([10.0, np.nan, 30.0], dtype=np.float32)
    assert value_at(t, v, 0.5, stale_s=2.0) == 10.0
    assert value_at(t, v, 1.5, stale_s=2.0) is None      # NaN sample = no data
    assert value_at(t, v, 2.9, stale_s=2.0) == 30.0
    assert value_at(t, v, 9.0, stale_s=2.0) is None      # too old
    assert value_at(t, v, -1.0, stale_s=2.0) is None
