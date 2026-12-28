"""Known circuits (circuits/*.json): real road edges, kerbs and heights for the animation.

Local frame of each file: x = metres east, y = metres north of (lat0, lon0), one
point every step_m along the centre line in the riding direction, first point
on the finish line when it is known. Where each value comes from (measured on
an aerial photo or estimated) is written in its source / edges / kerbs / heights.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from AMS_Viewer.laps import M_PER_DEG_LAT
from AMS_Viewer.motion import G_MS2, RATE_HZ

FOLDER = Path(__file__).parent / "circuits"
ON_TRACK_M = 25.0         # GPS error + half a road
MIN_SHARE = 0.6           # of the moving points on the road: the rest is the box, the paddock
MARGIN_M = 0.4            # a corrected ride stays this far inside the white line
GPS_ERROR_M = 5.0         # further out than this it is a real way off the road (box, run-off): not corrected
MAX_SHIFT_M = 4.0         # most the slow drift of the GPS is taken to be
DRIFT_S = 40.0            # it changes over this time
EASE_S = 1.0              # the correction comes and goes over this time
SLOPE_M = 10.0            # the slope is taken over this distance each way

# sample ride of a circuit without recordings: round figures, not telemetry
SAMPLE_LATERAL_MS2, SAMPLE_BRAKE_MS2, SAMPLE_ACCEL_MS2 = 9.0, 7.0, 3.5
SAMPLE_POWER_W_KG, SAMPLE_VMAX_MS = 110.0, 47.0


@lru_cache(maxsize=None)
def load(circuit_id: str) -> Optional[dict]:
    """The circuit file, or None. Only names of files in the folder are accepted."""
    if circuit_id not in {p.stem for p in FOLDER.glob("*.json")}:
        return None
    return json.loads((FOLDER / f"{circuit_id}.json").read_text(encoding="utf-8"))


def names() -> List[Dict[str, str]]:
    return [{"id": p.stem, "name": load(p.stem)["name"]} for p in sorted(FOLDER.glob("*.json"))]


def place(circuit: dict, x: np.ndarray, y: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(distance to the centre line, height, slope %, metres along it) at points of the circuit's frame."""
    cx, cy, cz = (np.asarray(circuit[k], float) for k in "xyz")
    n, step = len(cx), circuit["step_m"]
    tx, ty = np.roll(cx, -1) - np.roll(cx, 1), np.roll(cy, -1) - np.roll(cy, 1)
    norm = np.hypot(tx, ty)
    k = max(int(round(SLOPE_M / step)), 1)
    slope = (np.roll(cz, -k) - np.roll(cz, k)) / (2 * k * step) * 100
    dist, z, pct, along_m = (np.full(len(x), np.nan) for _ in range(4))
    ok = np.flatnonzero(np.isfinite(x) & np.isfinite(y))
    for part in np.array_split(ok, len(ok) // 2000 + 1):
        dx, dy = x[part, None] - cx, y[part, None] - cy
        i = np.argmin(dx * dx + dy * dy, axis=1)
        row = np.arange(len(part))
        along = (dx[row, i] * tx[i] + dy[row, i] * ty[i]) / norm[i] / step
        at = (i + np.clip(along, -1, 1)) % n
        dist[part] = np.hypot(dx[row, i], dy[row, i])
        z[part] = np.interp(at, np.arange(n + 1), np.r_[cz, cz[0]])
        pct[part] = np.interp(at, np.arange(n + 1), np.r_[slope, slope[0]])
        along_m[part] = at * step
    return dist, z, pct, along_m


def road_metres(circuit: dict, dist: np.ndarray, along_m: np.ndarray) -> np.ndarray:
    """Metres along the centre line, adding up lap after lap; NaN off the road (box, paddock).
    The same place of the road is the same figure in every lap, whatever line it took:
    metres ridden are not (up to 20 m apart at the same corner)."""
    out = np.full(len(along_m), np.nan)
    on = dist < ON_TRACK_M
    out[on] = np.unwrap(along_m[on], period=len(circuit["x"]) * circuit["step_m"])
    return out


class _Edges:
    """Distance of the points of a ride to the edges of the road. The nearest station of
    every point is searched once; later calls move it a little, only look around it."""

    def __init__(self, circuit: dict, x: np.ndarray, y: np.ndarray) -> None:
        self.cx, self.cy, self.left, self.right = (np.asarray(circuit[k], float) for k in ("x", "y", "left_m", "right_m"))
        tx, ty = np.roll(self.cx, -1) - np.roll(self.cx, 1), np.roll(self.cy, -1) - np.roll(self.cy, 1)
        norm = np.hypot(tx, ty)
        self.nx, self.ny = -ty / norm, tx / norm                    # to the left
        self.near = np.array([-5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5])
        self.ok = np.flatnonzero(np.isfinite(x) & np.isfinite(y))
        self.i = np.zeros(len(self.ok), int)
        for part in np.array_split(np.arange(len(self.ok)), len(self.ok) // 2000 + 1):
            p = self.ok[part]
            self.i[part] = np.argmin((x[p, None] - self.cx) ** 2 + (y[p, None] - self.cy) ** 2, axis=1)

    def outside(self, x: np.ndarray, y: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(metres beyond the edge less MARGIN_M, negative = inside; unit vector x, y back to the road)."""
        out, bx, by = np.full(len(x), -np.inf), np.zeros(len(x)), np.zeros(len(x))
        px, py = x[self.ok], y[self.ok]
        around = (self.i[:, None] + self.near) % len(self.cx)
        best = np.argmin((px[:, None] - self.cx[around]) ** 2 + (py[:, None] - self.cy[around]) ** 2, axis=1)
        i = around[np.arange(len(best)), best]
        side = (px - self.cx[i]) * self.nx[i] + (py - self.cy[i]) * self.ny[i]
        over_left, over_right = side - self.left[i], -side - self.right[i]
        sign = np.where(over_left > over_right, 1.0, -1.0)
        out[self.ok] = np.maximum(over_left, over_right) + MARGIN_M
        bx[self.ok], by[self.ok] = -sign * self.nx[i], -sign * self.ny[i]
        return out, bx, by


def _to_correct(out: np.ndarray) -> np.ndarray:
    """Metres outside, 0 inside and along every excursion that went further than GPS_ERROR_M."""
    push = np.maximum(out, 0)
    ends = np.flatnonzero(np.diff(np.r_[0, push > 0, 0]))
    for a, b in zip(ends[::2], ends[1::2]):
        if push[a:b].max() > GPS_ERROR_M:
            push[a:b] = 0
    return push


def _drift(edges: _Edges, x: np.ndarray, y: np.ndarray, moving: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Error of the GPS along the ride, metres to add: it wanders over minutes, so it is
    fitted every DRIFT_S / 2 on the points that are outside, with the rest holding it back."""
    at = np.arange(len(x)) / RATE_HZ
    nodes = np.arange(0, at[-1] + DRIFT_S / 2, DRIFT_S / 2) if len(x) else np.zeros(1)
    weight = np.exp(-0.5 * ((at - nodes[:, None]) / DRIFT_S) ** 2) * moving
    hold = 0.1 * weight.sum(1) + 1e-6
    shift = np.zeros((len(nodes), 2))
    sx = sy = np.zeros(len(x))
    for _ in range(15):
        out, bx, by = edges.outside(x + sx, y + sy)
        use = np.flatnonzero((_to_correct(out) > 0) & moving)
        if len(use) < 10:
            break
        w, b, e = weight[:, use], np.c_[bx[use], by[use]], out[use]
        a = np.einsum("nk,ki,kj->nij", w, b, b) + hold[:, None, None] * np.eye(2)
        shift += np.linalg.solve(a, np.einsum("nk,ki,k->ni", w, b, e)[..., None])[..., 0]
        shift *= np.minimum(1.0, MAX_SHIFT_M / np.maximum(np.hypot(*shift.T), 1e-9))[:, None]
        sx, sy = np.interp(at, nodes, shift[:, 0]), np.interp(at, nodes, shift[:, 1])
    return sx, sy


def keep_on_road(circuit: dict, x: np.ndarray, y: np.ndarray, moving: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """The ride as drawn on the road: the GPS is 1 to 4 m off, enough to put an apex on the
    grass. First its slow drift is taken off, then what is still outside is eased in.
    Points more than GPS_ERROR_M out, and the whole excursion around them, stay as recorded."""
    edges = _Edges(circuit, x, y)
    sx, sy = _drift(edges, x, y, moving)
    x, y = x + sx, y + sy
    half = max(int(EASE_S * RATE_HZ), 1)
    window = np.hanning(2 * half + 3)[1:-1]
    window /= window.sum()
    for _ in range(4):                                              # a push can uncover the other side of a chicane
        out, bx, by = edges.outside(x, y)
        push = _to_correct(out)
        if push.max(initial=0) < 0.05:
            break
        for v, direction in ((x, bx), (y, by)):
            v += _ease(push * direction, half, window)
    return x, y


def _ease(v: np.ndarray, half: int, window: np.ndarray) -> np.ndarray:
    """v with a gradual start and end, never smaller than v where v is not 0."""
    out = np.zeros(len(v))
    for sign in (1, -1):
        wide = np.lib.stride_tricks.sliding_window_view(np.pad(np.maximum(sign * v, 0), 2 * half), 2 * half + 1).max(-1)
        out += sign * np.convolve(wide, window, "valid")
    return out


def find(lat0: float, lon0: float, x: np.ndarray, y: np.ndarray, moving: np.ndarray) -> Optional[Dict]:
    """The circuit under a ride (x, y metres from lat0, lon0) with the height and slope
    of every point, its metres along the road, the offset of its frame and the ride kept on the road (x, y); None
    when it is at no known circuit."""
    if not moving.any():
        return None
    for item in names():
        c = load(item["id"])
        dx = (c["lon0"] - lon0) * 111320 * np.cos(np.radians(c["lat0"]))
        dy = (c["lat0"] - lat0) * M_PER_DEG_LAT
        if np.hypot(np.nanmedian(x[moving]) - dx, np.nanmedian(y[moving]) - dy) > c["length_m"]:
            continue
        dist = place(c, x - dx, y - dy)[0]
        if np.mean(dist[moving] < ON_TRACK_M) >= MIN_SHARE:
            rx, ry = keep_on_road(c, x - dx, y - dy, moving)
            dist, z, slope, along = place(c, rx, ry)
            return {"id": item["id"], "dx": float(dx), "dy": float(dy), "z": z, "slope_pct": slope, "road_m": road_metres(c, dist, along), "x": rx + dx, "y": ry + dy}
    return None


def sample_ride(circuit: dict) -> Dict[str, np.ndarray]:
    """One lap along the centre line at a made-up pace, to look at a circuit nobody has
    recorded yet. NOT telemetry: grip, brakes and power are the constants above."""
    x, y, z = (np.asarray(circuit[k], float) for k in "xyz")
    n, step = len(x), circuit["step_m"]
    heading = np.unwrap(np.arctan2(np.roll(x, -2) - np.roll(x, 2), np.roll(y, -2) - np.roll(y, 2)))
    turn = np.angle(np.exp(1j * (np.roll(heading, -4) - np.roll(heading, 4)))) / (8 * step)
    window = np.hanning(17) / np.hanning(17).sum()
    turn = np.convolve(np.r_[turn[-8:], turn, turn[:8]], window, "valid")
    v = np.minimum(np.sqrt(SAMPLE_LATERAL_MS2 / np.maximum(np.abs(turn), 1e-4)), SAMPLE_VMAX_MS)
    for i in list(range(n)) * 2:                    # twice round, so the start fits the end
        push = min(SAMPLE_ACCEL_MS2, SAMPLE_POWER_W_KG / v[i - 1])
        v[i] = min(v[i], np.sqrt(v[i - 1] ** 2 + 2 * push * step))
    for i in list(range(n - 1, -1, -1)) * 2:
        v[i] = min(v[i], np.sqrt(v[(i + 1) % n] ** 2 + 2 * SAMPLE_BRAKE_MS2 * step))
    nxt = np.roll(v, -1)
    clock = np.r_[0, np.cumsum(2 * step / (v + nxt))]
    t = np.arange(0, clock[-1], 1 / RATE_HZ)
    s = np.interp(t, clock, np.arange(n + 1))
    at = lambda a, last=None: np.interp(s, np.arange(n + 1), np.r_[a, a[0] if last is None else last])
    speed = at(v)
    _, height, slope, _ = place(circuit, at(x), at(y))
    heading = np.unwrap(heading)
    lap = heading[0] + 2 * np.pi * np.round((heading[-1] - heading[0]) / (2 * np.pi))
    return {"t": t, "x": at(x), "y": at(y), "z": height, "slope_pct": slope,
            "heading_deg": np.degrees(at(heading, lap)) % 360,
            "lean_deg": np.degrees(np.arctan(speed ** 2 * at(turn) / G_MS2)),
            "dist_m": s * step, "speed_kmh": speed * 3.6}
