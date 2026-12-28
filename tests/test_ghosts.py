"""Laps of other sessions timed at the finish line of the open one (ghosts.py)."""

import math

import numpy as np
import pytest

from AMS_Viewer import ghosts
from AMS_Viewer.laps import Track, manual_gate

LAT0, LON0 = 41.47, -4.99
K_LON = 111_320.0 * math.cos(math.radians(LAT0))


def rounds(lap_s, start=0.0, lat0=LAT0):
    """Rides round a 100 m radius circle, one lap per value; `start` = share of a lap already done."""
    turn = np.concatenate(([0.0], np.cumsum(np.ones(len(lap_s)))))
    clock = np.concatenate(([0.0], np.cumsum(lap_s)))
    t = np.arange(0, clock[-1], 0.05)
    a = 2 * np.pi * (np.interp(t, clock, turn) + start)
    return Track(t, lat0 + 100 * np.sin(a) / 110_540.0, LON0 + 100 * np.cos(a) / K_LON, np.full_like(t, 60.0))


def gate(track, share):
    a = 2 * np.pi * share
    return manual_gate(track, LAT0 + 100 * math.sin(a) / 110_540.0, LON0 + 100 * math.cos(a) / K_LON)


def test_laps_are_timed_at_the_given_line_and_the_best_is_marked():
    laps = ghosts.timed_laps(rounds([40, 36, 38, 40], start=0.3), gate(rounds([40, 40]), 0.3))
    assert [round(lap["time_s"]) for lap in laps][-2:] == [36, 38]
    assert [lap["best"] for lap in laps].count(True) == 1
    assert min(laps, key=lambda lap: lap["time_s"])["best"]
    other_line = ghosts.timed_laps(rounds([40, 36, 38, 40]), gate(rounds([40, 40]), 0.5))
    assert other_line[0]["time_s"] == pytest.approx(38, abs=0.2)          # half of a 40 s lap and half of a 36 s one


def test_no_whole_lap_or_another_place_gives_nothing():
    line = gate(rounds([40, 40]), 0.5)
    assert ghosts.timed_laps(rounds([40]), line) == []
    assert ghosts.timed_laps(rounds([40, 40, 40], lat0=LAT0 + 1), line) == []


def test_sessions_are_read_once_and_a_bad_one_does_not_hide_the_others(monkeypatch, tmp_path):
    read = []

    def load(folder):
        read.append(folder.name)
        if folder.name == "bad":
            raise ValueError("broken")
        track = rounds([40, 40, 40])
        return type("D", (), dict(track_t=track.t, track_lat=track.lat, track_lon=track.lon, track_speed=track.speed))

    monkeypatch.setattr(ghosts, "load_session", load)
    g, line = ghosts.Ghosts(), gate(rounds([40, 40]), 0.5)
    for _ in range(2):
        assert [s["id"] for s in g.laps(line, [(n, tmp_path / n) for n in ("bad", "good")])] == ["good"]
    assert read.count("good") == 1


def test_unknown_session(client):
    assert client.get("/api/sessions/none/ghosts").status_code == 404
