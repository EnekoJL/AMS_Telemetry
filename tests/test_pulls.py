"""Full-throttle pull detection (Pasadas column)."""

import math

import numpy as np

from AMS_Viewer import pulls
from AMS_Viewer.data import Channel, SessionData


def _ch(cid, t, v):
    table, column = cid.split(".", 1)
    return Channel(cid, table, column, np.asarray(t, float), np.asarray(v, np.float32), 0.5)


def _session(throttle, rpm, t):
    chans = {c.id: c for c in [_ch(pulls.RPM_ID, t, rpm), _ch(pulls.THROTTLE_ID, t, throttle)]}
    return SessionData(chans, np.empty(0), np.empty(0), np.empty(0), np.empty(0), float(t[-1]))


def test_counts_each_full_throttle_climb():
    t = np.arange(0, 20, 0.02)
    one = np.where(t % 10 < 5, 500 + (t % 10) * 700, 500)          # climbs twice, 10 s apart
    throttle = np.where(t % 10 < 5, 100.0, 0.0)
    assert pulls.count_pulls(_session(throttle, one, t)) == 2
    assert pulls.count_pulls(SessionData({}, np.empty(0), np.empty(0), np.empty(0), np.empty(0), 1.0)) == 0


def test_short_or_flat_throttle_is_not_a_pull():
    t = np.arange(0, 10, 0.02)
    short = np.where((t >= 2) & (t < 2.6), 100.0, 0.0)            # 0.6 s
    rising = 500 + np.clip(t - 2, 0, None) * 3000
    assert pulls.count_pulls(_session(short, rising, t)) == 0
    held = np.where((t >= 2) & (t < 6), 100.0, 0.0)               # full gas, rpm flat
    assert pulls.count_pulls(_session(held, np.full(len(t), 3000.0), t)) == 0


def test_on_grid_leaves_gaps_where_no_sample_is_near():
    c = _ch("inverter.id_A", [0.0, 0.02, 1.0], [1.0, 3.0, 5.0])
    v = pulls.on_grid(c, np.array([0.01, 0.5, 1.0]))
    assert math.isclose(v[0], 2.0) and math.isnan(v[1]) and math.isclose(v[2], 5.0)
    assert np.isnan(pulls.on_grid(None, np.array([0.0]))).all()
