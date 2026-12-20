"""Laps overlaid against the distance from the line (lapcompare.py)."""

import math

import numpy as np
import pytest

from AMS_Viewer.data import Channel, SessionData
from AMS_Viewer.lapcompare import lap_traces
from AMS_Viewer.laps import Track, crossings, lap_windows, manual_gate

R_M = 200.0
LAT0, LON0 = 41.47, -4.99
K_LON = 111_320.0 * math.cos(math.radians(LAT0))
LAP_S = [40.0, 40.0, 44.0, 40.0, 40.0]     # lap 2 (third piece) is 10 % slower all the way round


def _session(drop=None, rate_hz=20.0):
    """Circle laps at constant speed per lap; throttle = position on the circle
    (0..100 %), so at the same metre every lap must show the same throttle."""
    edges = np.concatenate(([0.0], np.cumsum(LAP_S)))
    t = np.arange(0.0, edges[-1], 1.0 / rate_hz)
    k = np.searchsorted(edges, t, "right") - 1
    frac = (t - edges[k]) / np.array(LAP_S)[k]
    a = math.pi / 2 + 2 * math.pi * frac                       # starts at the top, counter-clockwise
    x, y = R_M * np.cos(a), R_M * np.sin(a)
    lat, lon = LAT0 + y / 110_540.0, LON0 + x / K_LON
    speed = 2 * math.pi * R_M / np.array(LAP_S)[k] * 3.6
    keep = np.ones(len(t), bool) if drop is None else ~((t > drop[0]) & (t < drop[1]))
    track = Track(t[keep], lat[keep], lon[keep], speed[keep])
    ch = {
        "inverter.throttle_pct": Channel("inverter.throttle_pct", "inverter", "throttle_pct",
                                         t, (frac * 100).astype(np.float32), 0.5),
        "gps.speed_kmh": Channel("gps.speed_kmh", "gps", "speed_kmh", t[keep], speed[keep].astype(np.float32), 0.5),
    }
    data = SessionData(ch, track.t, track.lat, track.lon, track.speed, float(edges[-1]))
    gate = manual_gate(track, LAT0 + R_M / 110_540.0 - 2e-6, LON0 + 30 / K_LON)
    laps = [l for l in lap_windows(crossings(track, gate), data.duration_s) if l["kind"] == "lap"]
    return data, track, laps


def test_delta_grows_where_the_lap_is_slower_and_ends_at_the_time_difference():
    data, track, laps = _session()
    # the line is 30 m before the top, where the speed changes: 43.9 / 40.1 s, not 44 / 40
    assert [l["t1"] - l["t0"] for l in laps] == pytest.approx([40.0, 44.0, 40.0, 40.0], abs=0.15)
    res = lap_traces(data, track, laps, ref_n=1)
    assert res["length_m"] == pytest.approx(2 * math.pi * R_M, rel=0.01)
    assert res["d"][-1] == pytest.approx(res["length_m"])
    slow = next(l for l in res["laps"] if l["n"] == 2)
    same = next(l for l in res["laps"] if l["n"] == 3)
    assert slow["delta_s"][-1] == pytest.approx(slow["time_s"] - laps[0]["t1"] + laps[0]["t0"], abs=0.02)
    half = len(res["d"]) // 2
    assert slow["delta_s"][half] == pytest.approx(2.0, abs=0.15)       # linear: half way, half the loss
    assert np.nanmax(np.abs(same["delta_s"])) < 0.2
    assert next(l for l in res["laps"] if l["n"] == 1)["delta_s"][-1] == 0.0


def test_same_place_same_value_on_every_lap():
    data, track, laps = _session()
    res = lap_traces(data, track, laps, ref_n=1)
    thr = [l["series"]["inverter.throttle_pct"] for l in res["laps"]]
    mid = slice(5, len(res["d"]) - 5)          # throttle wraps 100 -> 0 at the line
    for other in thr[1:]:
        assert np.nanmax(np.abs(other[mid] - thr[0][mid])) < 1.5


def test_each_lap_is_scaled_to_the_reference_length():
    data, track, laps = _session()
    res = lap_traces(data, track, laps, ref_n=2)
    assert res["ref_n"] == 2
    for lap in res["laps"]:
        assert lap["t"][-1] == pytest.approx(lap["time_s"], abs=0.05)   # every lap reaches the end of the grid


def test_gps_outage_gives_gaps_not_invented_values():
    data, track, laps = _session(drop=(55.0, 60.0))      # 5 s without fixes inside lap 1
    res = lap_traces(data, track, laps, ref_n=3)
    lap1 = next(l for l in res["laps"] if l["n"] == 1)
    assert np.isnan(lap1["series"]["gps.speed_kmh"]).any()
    assert np.isnan(lap1["delta_s"]).any()
    assert not np.isnan(next(l for l in res["laps"] if l["n"] == 2)["delta_s"]).any()


def test_unknown_reference_lap():
    data, track, laps = _session()
    assert lap_traces(data, track, laps, ref_n=99) is None
