"""Lap timing from the GPS track: a finish line (gate) and its crossings.

The gate is a short line across the track: a point, the riding direction at
that point and a half width. A lap ends when the bike crosses the line in the
riding direction (from behind to in front, within the half width). The time
is interpolated between the two GPS fixes around the crossing (10 Hz fixes:
a few hundredths of a second).

Without a known finish line the gate is proposed automatically: a point the
bike passes at speed early in the session, chosen among a few candidates as
the one that gives the most laps. The user can move it (store.py keeps it in
session.json).
"""

import math
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Tuple

import numpy as np

GATE_HALF_WIDTH_M = 15.0     # track width + GPS error
MIN_LAP_S = 15.0             # two crossings closer than this are one
MAX_FIX_GAP_S = 2.0          # no crossing across a GPS outage
AUTO_MIN_SPEED_KMH = 25.0
AUTO_CANDIDATES = 12
AUTO_CANDIDATE_STEP_S = 4.0

M_PER_DEG_LAT = 110_540.0
M_PER_DEG_LON_EQ = 111_320.0


@dataclass
class Gate:
    lat: float
    lon: float
    heading_deg: float          # riding direction, 0 = north, clockwise
    half_width_m: float = GATE_HALF_WIDTH_M
    source: str = "auto"        # auto | manual

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)

    @staticmethod
    def from_dict(d: Dict[str, object]) -> "Gate":
        return Gate(float(d["lat"]), float(d["lon"]), float(d["heading_deg"]),
                    float(d.get("half_width_m", GATE_HALF_WIDTH_M)), str(d.get("source", "manual")))


class Track:
    """GPS fixes in a local metric frame (x east, y north) around the first fix."""

    def __init__(self, t: np.ndarray, lat: np.ndarray, lon: np.ndarray, speed: np.ndarray) -> None:
        self.t, self.lat, self.lon, self.speed = t, lat, lon, speed
        self.lat0 = float(lat[0]) if len(lat) else 0.0
        self.lon0 = float(lon[0]) if len(lon) else 0.0
        self.k = M_PER_DEG_LON_EQ * math.cos(math.radians(self.lat0))
        self.x, self.y = self.to_xy(lat, lon)

    def to_xy(self, lat, lon) -> Tuple[np.ndarray, np.ndarray]:
        return (np.asarray(lon) - self.lon0) * self.k, (np.asarray(lat) - self.lat0) * M_PER_DEG_LAT

    def __len__(self) -> int:
        return len(self.t)

    def nearest(self, lat: float, lon: float) -> int:
        x, y = self.to_xy(lat, lon)
        return int(np.argmin((self.x - x) ** 2 + (self.y - y) ** 2))

    def distance_m(self, lat: float, lon: float) -> float:
        """From a point to the nearest fix."""
        x, y = self.to_xy(lat, lon)
        return float(np.min(np.hypot(self.x - x, self.y - y)))

    def heading_at(self, i: int, span: int = 2) -> float:
        a, b = max(i - span, 0), min(i + span, len(self) - 1)
        dx, dy = self.x[b] - self.x[a], self.y[b] - self.y[a]
        return math.degrees(math.atan2(dx, dy)) % 360.0

    def gate_at(self, i: int, source: str) -> Gate:
        return Gate(float(self.lat[i]), float(self.lon[i]), self.heading_at(i), GATE_HALF_WIDTH_M, source)


def crossings(track: Track, gate: Gate) -> List[float]:
    """Times at which the bike crossed the gate in the riding direction."""
    if len(track) < 2:
        return []
    gx, gy = track.to_xy(gate.lat, gate.lon)
    h = math.radians(gate.heading_deg)
    dx, dy = math.sin(h), math.cos(h)             # along the riding direction
    along = (track.x - gx) * dx + (track.y - gy) * dy
    side = (track.x - gx) * dy - (track.y - gy) * dx
    dt = np.diff(track.t)
    hit = (along[:-1] < 0) & (along[1:] >= 0) & (dt <= MAX_FIX_GAP_S)
    out: List[float] = []
    for i in np.flatnonzero(hit):
        frac = -along[i] / (along[i + 1] - along[i])
        lateral = side[i] + frac * (side[i + 1] - side[i])
        if abs(lateral) > gate.half_width_m:
            continue
        t = float(track.t[i] + frac * dt[i])
        if out and t - out[-1] < MIN_LAP_S:
            continue
        out.append(t)
    return out


def auto_gate(track: Track) -> Optional[Gate]:
    """The candidate point (passed at speed early on) that yields the most laps."""
    if len(track) < 10:
        return None
    moving = np.flatnonzero(track.speed >= AUTO_MIN_SPEED_KMH)
    if len(moving) == 0:
        return None
    best: Optional[Gate] = None
    best_n = 1
    t_start = track.t[moving[0]]
    for k in range(AUTO_CANDIDATES):
        idx = int(np.searchsorted(track.t, t_start + k * AUTO_CANDIDATE_STEP_S))
        if idx >= len(track) or track.speed[idx] < AUTO_MIN_SPEED_KMH:
            continue
        gate = track.gate_at(idx, "auto")
        n = len(crossings(track, gate))
        if n > best_n:
            best, best_n = gate, n
    return best


def manual_gate(track: Track, lat: float, lon: float) -> Optional[Gate]:
    """Gate snapped to the track point nearest to a clicked position."""
    if len(track) < 3:
        return None
    return track.gate_at(track.nearest(lat, lon), "manual")


def lap_windows(cross: List[float], t_end: float) -> List[Dict[str, object]]:
    """Out lap (before the first crossing), timed laps, in lap (after the last)."""
    if not cross:
        return []
    laps: List[Dict[str, object]] = [{"n": 0, "kind": "out", "t0": 0.0, "t1": cross[0]}]
    for i in range(1, len(cross)):
        laps.append({"n": i, "kind": "lap", "t0": cross[i - 1], "t1": cross[i]})
    if t_end - cross[-1] > 1.0:
        laps.append({"n": len(cross), "kind": "in", "t0": cross[-1], "t1": t_end})
    return laps
