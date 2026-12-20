"""Full-throttle pull detection and rpm binning (Contra rpm view)."""

import math

import numpy as np

from AMS_Viewer import pulls
from AMS_Viewer.data import Channel, SessionData


def _ch(cid, t, v):
    table, column = cid.split(".", 1)
    return Channel(cid, table, column, np.asarray(t, float), np.asarray(v, np.float32), 0.5)


def _session(throttle, rpm, t, extra=None):
    chans = {c.id: c for c in [_ch(pulls.RPM_ID, t, rpm), _ch(pulls.THROTTLE_ID, t, throttle)]}
    for cid, (ct, cv) in (extra or {}).items():
        chans[cid] = _ch(cid, ct, cv)
    return SessionData(chans, np.empty(0), np.empty(0), np.empty(0), np.empty(0), float(t[-1]))


def test_one_pull_rising_part_only_and_binned():
    t = np.arange(0, 10, 0.02)
    throttle = np.where((t >= 2) & (t < 6), 100.0, 0.0)
    rpm = np.where(t < 2, 500, np.where(t < 5, 500 + (t - 2) * 1000, 3500 - (t - 5) * 1000)).clip(0)
    torque = np.full(len(t), 100.0)
    stator = np.full(len(t), 400.0)
    data = _session(throttle, rpm, t, {
        "inverter.torque_actual_Nm": (t + 0.005, torque),      # other TPDO: 5 ms later
        "inverter.is_A": (t + 0.005, stator),
        "inverter.battery_voltage_V": (t, 116 - (t > 2) * (t - 2)),
    })
    found = pulls.find_pulls(data)
    assert len(found) == 1
    p = found[0]
    assert math.isclose(p["t0"], 2.0, abs_tol=0.03) and math.isclose(p["t1"], 5.0, abs_tol=0.03)
    assert p["rpm_start"] < 520 and p["rpm_max"] > 3450
    assert p["rpm"] == sorted(p["rpm"]) and all(r % pulls.RPM_STEP == 0 for r in p["rpm"])
    i = p["rpm"].index(2000.0)
    assert math.isclose(p["series"]["inverter.torque_actual_Nm"][i], 100.0, rel_tol=1e-4)
    assert math.isclose(p["series"][pulls.NM_PER_A][i], 0.25, rel_tol=1e-4)
    assert math.isclose(p["vbat_start"], 116.0, abs_tol=0.1)
    # channels never recorded stay gaps, not zeros
    assert all(math.isnan(v) for v in p["series"]["inverter.lq_app_uH"])


def test_short_or_flat_throttle_is_not_a_pull():
    t = np.arange(0, 10, 0.02)
    short = np.where((t >= 2) & (t < 2.6), 100.0, 0.0)            # 0.6 s
    rising = 500 + np.clip(t - 2, 0, None) * 3000
    assert pulls.find_pulls(_session(short, rising, t)) == []
    held = np.where((t >= 2) & (t < 6), 100.0, 0.0)               # full gas, rpm flat
    assert pulls.find_pulls(_session(held, np.full(len(t), 3000.0), t)) == []


def test_on_grid_leaves_gaps_where_no_sample_is_near():
    c = _ch("inverter.id_A", [0.0, 0.02, 1.0], [1.0, 3.0, 5.0])
    v = pulls.on_grid(c, np.array([0.01, 0.5, 1.0]))
    assert math.isclose(v[0], 2.0) and math.isnan(v[1]) and math.isclose(v[2], 5.0)
    assert np.isnan(pulls.on_grid(None, np.array([0.0]))).all()
