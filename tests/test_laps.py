"""Lap timing (gate crossings) and window statistics (energy, distance)."""

import math

import numpy as np
import pytest

from AMS_Viewer.data import Channel, SessionData
from AMS_Viewer.laps import Gate, Track, auto_gate, crossings, lap_windows, manual_gate
from AMS_Viewer.stats import laps_report, window_stats

R_M = 200.0            # circular track, 2 * pi * 200 m = 1256.6 m per lap
LAP_S = 40.0           # constant speed -> 113.1 km/h
LAT0, LON0 = 41.47, -4.99


def circle_track(laps: float = 3.25, rate_hz: float = 10.0) -> Track:
    t = np.arange(0, laps * LAP_S, 1.0 / rate_hz)
    a = 2 * math.pi * t / LAP_S                       # counter-clockwise from the east
    x, y = R_M * np.cos(a), R_M * np.sin(a)
    lat = LAT0 + y / 110_540.0
    lon = LON0 + x / (111_320.0 * math.cos(math.radians(LAT0)))
    speed = np.full_like(t, 2 * math.pi * R_M / LAP_S * 3.6)
    return Track(t, lat, lon, speed)


def test_crossings_once_per_lap_in_the_riding_direction():
    track = circle_track()
    gate = manual_gate(track, LAT0 + R_M / 110_540.0, LON0)     # top of the circle, riding west
    assert gate.heading_deg == pytest.approx(270.0, abs=2.0)
    cross = crossings(track, gate)
    assert np.diff(cross) == pytest.approx([LAP_S] * (len(cross) - 1), abs=0.05)
    assert len(cross) == 3
    reverse = Gate(gate.lat, gate.lon, 90.0)                    # wrong way: never crossed
    assert crossings(track, reverse) == []


def test_auto_gate_finds_the_laps():
    track = circle_track()
    gate = auto_gate(track)
    assert gate is not None and gate.source == "auto"
    assert len(crossings(track, gate)) >= 3


def test_no_laps_on_a_straight_line():
    t = np.arange(0, 60, 0.1)
    track = Track(t, LAT0 + t * 1e-5, np.full_like(t, LON0), np.full_like(t, 80.0))
    assert auto_gate(track) is None


def test_lap_windows_out_laps_in():
    laps = lap_windows([10.0, 50.0, 90.0], 100.0)
    assert [(l["kind"], l["n"]) for l in laps] == [("out", 0), ("lap", 1), ("lap", 2), ("in", 3)]
    assert lap_windows([], 100.0) == []


def _channel(cid, t, v, gap=0.5):
    table, column = cid.split(".", 1)
    return Channel(cid, table, column, np.asarray(t, float), np.asarray(v, np.float32), gap)


def test_energy_distance_and_laps_report():
    track = circle_track(laps=2.5)
    t = np.arange(0, track.t[-1], 0.02)                         # 50 Hz Sevcon frames
    current = np.where(t < 50.0, 100.0, -20.0)                  # 100 A out, then 20 A regen
    channels = {
        "inverter.inverter_battery_current_A": _channel("inverter.inverter_battery_current_A", t, current),
        "inverter.power_kW": _channel("inverter.power_kW", t, current * 100.0 / 1000.0),
        "gps.speed_kmh": _channel("gps.speed_kmh", track.t, track.speed),
    }
    data = SessionData(channels, track.t, track.lat, track.lon, track.speed, float(track.t[-1]))

    s = window_stats(data, track, 0.0, data.duration_s)
    assert s["ah_out"] == pytest.approx(100.0 * 50.0 / 3600.0, rel=1e-3)
    assert s["ah_regen"] == pytest.approx(20.0 * (data.duration_s - 50.0) / 3600.0, rel=1e-2)
    assert s["distance_km"] == pytest.approx(2.5 * 2 * math.pi * R_M / 1000.0, abs=0.005)   # last 0.1 s not sampled
    assert s["wh_per_km"] is not None and s["power_max_kw"] == pytest.approx(10.0)

    gate = manual_gate(track, LAT0 + R_M / 110_540.0, LON0)
    report = laps_report(data, track, gate)
    timed = [l for l in report["laps"] if l["kind"] == "lap"]
    assert len(timed) == 2 and report["summary"]["laps"] == 2
    assert all(l["time_s"] == pytest.approx(LAP_S, abs=0.05) for l in timed)
    assert sum(l["best"] for l in timed) == 1 and timed[0]["pb"]
    assert report["gate"]["source"] == "manual"


def test_gaps_are_not_integrated():
    t = np.array([0.0, 0.1, 0.2, 10.0, 10.1])                   # 9.8 s hole (lost records)
    c = _channel("inverter.inverter_battery_current_A", t, [36.0] * 5, gap=0.5)
    from AMS_Viewer.stats import _integral
    assert _integral(c, 0, 20) == pytest.approx(36.0 * 0.3)
