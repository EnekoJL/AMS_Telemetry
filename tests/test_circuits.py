"""Known circuits: file contents, placing a ride on them, the sample lap."""

import numpy as np
import pytest

from AMS_Viewer import circuits

IDS = [c["id"] for c in circuits.names()]


def closed_length(c):
    x, y = np.r_[c["x"], c["x"][0]], np.r_[c["y"], c["y"][0]]
    return np.hypot(np.diff(x), np.diff(y)).sum()


def test_the_two_circuits_are_there():
    assert IDS == ["fk1", "motorland"]
    assert circuits.load("../app") is None and circuits.load("nowhere") is None


@pytest.mark.parametrize("cid", IDS)
def test_file_is_complete_and_says_where_its_data_come_from(cid):
    c = circuits.load(cid)
    n = len(c["x"])
    assert all(len(c[k]) == n for k in ("y", "z", "left_m", "right_m", "kerb_left", "kerb_right"))
    assert set(c["kerb_left"]) | set(c["kerb_right"]) <= {0, 1, 2}
    width = np.array(c["left_m"]) + c["right_m"]
    assert 9 < width.min() and width.max() < 19 and min(c["left_m"] + c["right_m"]) > 3
    assert closed_length(c) == pytest.approx(c["length_m"], rel=0.01)
    assert len(c["terrain"]["z_dm"]) % c["terrain"]["nx"] == 0
    assert c["source"] and c["edges"] and c["kerbs"] and c["heights"]


def test_motorland_has_the_length_of_the_regulations_and_its_hills():
    c = circuits.load("motorland")
    assert c["length_m"] == pytest.approx(5077.65, abs=5)          # MotoStudent G.4.1.1, FIM layout
    assert max(c["z"]) - min(c["z"]) == pytest.approx(50, abs=3)


@pytest.mark.parametrize("cid", IDS)
def test_the_ground_never_covers_the_road(cid):
    c = circuits.load(cid)
    t, x, y, z = c["terrain"], *(np.array(c[k]) for k in "xyz")
    h = np.array(t["z_dm"]).reshape(-1, t["nx"]) / 10
    tx, ty = np.roll(x, -1) - np.roll(x, 1), np.roll(y, -1) - np.roll(y, 1)
    d = np.hypot(tx, ty)
    for side in (-1, 0, 1):
        w = side * (np.array(c["left_m"]) + 1)
        u, v = (x - ty / d * w - t["x0"]) / t["cell_m"], (y + tx / d * w - t["y0"]) / t["cell_m"]
        i, j = u.astype(int), v.astype(int)
        cell = np.max([h[j, i], h[j, i + 1], h[j + 1, i], h[j + 1, i + 1]], axis=0)      # any split of the cell into triangles
        fu, fv = u - i, v - j
        ground = h[j, i] * (1 - fu) * (1 - fv) + h[j, i + 1] * fu * (1 - fv) + h[j + 1, i] * (1 - fu) * fv + h[j + 1, i + 1] * fu * fv
        assert (ground < z).all() and (cell < z + 0.6).all()


def test_place_gives_distance_height_and_slope():
    c = {"x": [0, 10, 20, 30, 40, 30, 20, 10], "y": [0, 0, 0, 0, 5, 10, 10, 10], "z": [0, 1, 2, 3, 3, 3, 2, 1], "step_m": 10.0}
    dist, z, slope, along = circuits.place(c, np.array([15.0, np.nan]), np.array([2.0, 0.0]))
    assert dist[0] == pytest.approx(np.hypot(5, 2)) and z[0] == pytest.approx(1.5) and slope[0] == pytest.approx(10)
    assert np.isnan(dist[1]) and np.isnan(z[1])
    assert along[0] == pytest.approx(15) and np.isnan(along[1])


def test_road_metres_add_up_lap_after_lap_whatever_the_line():
    c = circuits.load("fk1")
    x, y = np.tile(c["x"], 2), np.tile(c["y"], 2)
    nx, ny = -np.gradient(y), np.gradient(x)
    norm = np.hypot(nx, ny)
    lap = len(c["x"]) * c["step_m"]
    for off in (0.0, 3.0, -3.0):                                    # middle, left and right of the road
        dist, _, _, along = circuits.place(c, x + nx / norm * off, y + ny / norm * off)
        m = circuits.road_metres(c, dist, along)
        assert m[-1] - m[0] == pytest.approx(2 * lap - c["step_m"], abs=2 * c["step_m"])
        assert np.abs(m - m[0] - np.arange(len(m)) * c["step_m"]).max() < 4.0
    away = circuits.road_metres(c, np.array([1.0, 60.0, 1.0]), np.array([5.0, 6.0, 7.0]))
    assert np.isnan(away[1]) and away[2] == 7.0                    # box, paddock: no place on the road


def ride_at(cid, dlat=0.0):
    c = circuits.load(cid)
    lat0, lon0 = c["lat0"] + 0.001 + dlat, c["lon0"] - 0.001                 # the ride has another origin
    x = np.array(c["x"]) + (c["lon0"] - lon0) * 111320 * np.cos(np.radians(c["lat0"]))
    y = np.array(c["y"]) + (c["lat0"] - lat0 + dlat) * 110540
    return lat0, lon0, x, y


@pytest.mark.parametrize("cid", IDS)
def test_find_recognises_a_ride(cid):
    lat0, lon0, x, y = ride_at(cid)
    here = circuits.find(lat0, lon0, x + 4, y, np.ones(len(x), bool))
    assert here["id"] == cid
    assert here["z"] == pytest.approx(circuits.load(cid)["z"], abs=0.6)


def straight_road():
    """300 m square loop, 10 m wide; the first side runs east along y = 0."""
    side = np.arange(0, 300, 2.0)
    zero, full = np.zeros(len(side)), np.full(len(side), 300.0)
    x, y = np.r_[side, full, 300 - side, zero], np.r_[zero, side, full, 300 - side]
    return {"x": x, "y": y, "left_m": np.full(len(x), 5.0), "right_m": np.full(len(x), 5.0), "step_m": 2.0}


def test_a_ride_a_little_off_the_road_is_drawn_on_it():
    x = np.arange(50, 250, 1.0)
    y = np.where((x > 120) & (x < 160), -7.0, 0.0)                              # 2 m out for a while
    rx, ry = circuits.keep_on_road(straight_road(), x, y, np.ones(len(x), bool))
    assert ry.min() > -5 and ry.max() < 5
    assert np.abs(np.diff(ry - y)).max() < 0.4                                  # eased, no jump
    assert y.min() == -7                                                        # the recording is not touched


def test_a_ride_inside_the_road_is_not_moved():
    x = np.arange(50, 250, 1.0)
    y = 4 * np.sin(x / 20)
    rx, ry = circuits.keep_on_road(straight_road(), x, y, np.ones(len(x), bool))
    assert np.array_equal(rx, x) and np.array_equal(ry, y)


def test_a_real_way_off_the_road_stays():
    x = np.arange(20, 280, 1.0)
    y = -15 * np.exp(-((x - 150) / 15) ** 2)                                    # 10 m out: a run-off
    rx, ry = circuits.keep_on_road(straight_road(), x, y, np.ones(len(x), bool))
    assert ry.min() < -11


def test_points_without_position_stay_empty():
    x = np.arange(50, 250, 1.0)
    y = np.full(len(x), -6.0)
    y[80:90] = np.nan
    rx, ry = circuits.keep_on_road(straight_road(), x, y, np.isfinite(y))
    assert np.isnan(ry[80:90]).all() and np.nanmin(ry) > -5


def test_find_does_not_invent_a_circuit():
    lat0, lon0, x, y = ride_at("fk1", dlat=0.5)                              # 55 km away
    assert circuits.find(lat0, lon0, x, y, np.ones(len(x), bool)) is None
    lat0, lon0, x, y = ride_at("fk1")
    assert circuits.find(lat0, lon0, x * 0 - 200, y, np.ones(len(x), bool)) is None      # next to it, not on it
    assert circuits.find(lat0, lon0, x, y, np.zeros(len(x), bool)) is None


@pytest.mark.parametrize("cid", IDS)
def test_sample_ride_is_one_smooth_lap(cid):
    c = circuits.load(cid)
    r = circuits.sample_ride(c)
    assert all(np.isfinite(v).all() and len(v) == len(r["t"]) for v in r.values())
    assert r["dist_m"][-1] == pytest.approx(c["length_m"], rel=0.02)
    assert np.hypot(r["x"][-1] - r["x"][0], r["y"][-1] - r["y"][0]) < 5
    assert np.abs(r["lean_deg"]).max() < 50 and r["speed_kmh"].min() > 15
    turn = np.abs((np.diff(r["heading_deg"]) + 180) % 360 - 180)
    assert turn.max() < 8                                                     # no jump where the lap closes


def test_api(tmp_path):
    from fastapi.testclient import TestClient

    from AMS_Viewer.app import create_app

    api = TestClient(create_app(tmp_path))
    assert [c["id"] for c in api.get("/api/circuits").json()["circuits"]] == IDS
    assert api.get("/api/circuits/fk1").json()["id"] == "fk1"
    sample = api.get("/api/circuits/motorland/sample").json()
    assert sample["sample"] and sample["circuit"] == {"id": "motorland", "dx": 0, "dy": 0}
    assert api.get("/api/circuits/none").status_code == 404 and api.get("/api/circuits/none/sample").status_code == 404
