"""Lean angle and animation data from the GPS (motion.py, animation.py)."""

import math

import numpy as np
import pytest

from AMS_Viewer.laps import Track
from AMS_Viewer.motion import compute
from AMS_Viewer.stats import normal_laps

LAT0, LON0 = 41.47, -4.99
K_LON = 111_320.0 * math.cos(math.radians(LAT0))


def track_of(t, x, y) -> Track:
    return Track(t, LAT0 + y / 110_540.0, LON0 + x / K_LON, np.full_like(t, 50.0))


def circle(speed_ms=20.0, radius_m=50.0, right=True, seconds=30.0) -> Track:
    t = np.arange(0, seconds, 0.05)
    a = speed_ms / radius_m * t
    return track_of(t, radius_m * (1 - np.cos(a)) * (1 if right else -1), radius_m * np.sin(a))     # leaves northwards


@pytest.mark.parametrize("right, sign", [(True, 1), (False, -1)])
def test_steady_corner(right, sign):
    m = compute(circle(right=right))
    ok = np.isfinite(m.lean_deg)
    assert m.lean_deg[ok] == pytest.approx(sign * math.degrees(math.atan(20.0 ** 2 / 50.0 / 9.81)), abs=0.3)   # 39.2 deg
    assert m.speed_ms[ok] == pytest.approx(20.0, abs=0.1)
    assert m.heading_deg[ok][0] == pytest.approx((sign * math.degrees(0.4 * m.t[ok][0])) % 360, abs=0.5)


def test_straight_and_stopped_do_not_lean():
    t = np.arange(0, 20, 0.05)
    straight = compute(track_of(t, 30.0 * t, 0 * t))
    assert np.nanmax(np.abs(straight.lean_deg)) < 0.1
    assert np.nanmedian(straight.heading_deg) == pytest.approx(90.0, abs=0.1)
    rng = np.random.default_rng(1)
    stopped = compute(track_of(t, rng.normal(0, 0.5, len(t)), rng.normal(0, 0.5, len(t))))     # GPS noise in the box
    assert np.nanmax(np.abs(stopped.lean_deg)) == 0.0 and not np.isfinite(stopped.heading_deg).any()


def test_outage_is_a_gap_and_short_tracks_are_empty():
    full = circle()
    keep = (full.t < 10) | (full.t > 13)
    m = compute(Track(full.t[keep], full.lat[keep], full.lon[keep], full.speed[keep]))
    inside = (m.t > 10) & (m.t < 13)
    assert np.isnan(m.lean_deg[inside]).all() and np.isnan(m.x[inside]).all()
    assert np.isfinite(m.lean_deg[(m.t > 3) & (m.t < 9)]).all()
    assert len(compute(circle(seconds=1.0)).t) == 0


def test_cut_lap_is_not_normal():
    laps = [{"n": 1, "distance_km": 1.06}, {"n": 2, "distance_km": 1.80}, {"n": 3, "distance_km": 1.79}]
    assert [l["n"] for l in normal_laps(laps)] == [2, 3]
    assert normal_laps([]) == []
    assert len(normal_laps([{"distance_km": None}])) == 1


def test_motion_endpoint_and_model(client, make_bin, logs_root):
    with open(make_bin(), "rb") as handle:
        sid = client.post("/api/sessions", files={"file": ("20260101_100004.bin", handle)}).json()["id"]
    ride = client.get(f"/api/sessions/{sid}/motion").json()
    n = len(ride["t"])
    assert n > 50 and all(len(ride[k]) == n for k in ("x", "y", "heading_deg", "lean_deg", "dist_m", "speed_kmh", "rpm"))
    assert ride["dist_m"] == sorted(ride["dist_m"]) and ride["k_lat"] == 110_540.0
    assert client.get("/api/bike-model").status_code == 404
    (logs_root / ".compartido").mkdir(exist_ok=True)
    (logs_root / ".compartido" / "moto.glb").write_bytes(b"glTF")
    assert client.get("/api/bike-model").content == b"glTF"
    assert client.get("/api/rider-model").status_code == 204                 # the plain rider is used
    (logs_root / ".compartido" / "piloto.glb").write_bytes(b"glTF2")
    assert client.get("/api/rider-model").content == b"glTF2"
