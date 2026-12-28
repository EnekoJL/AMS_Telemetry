"""How the bike moved, from the GPS alone: smoothed path, heading and lean angle.

Lean angle: in a steady corner the resultant of gravity and centrifugal force
goes through the tyre contact line, so tan(lean) = v * yaw rate / g. It is an
ESTIMATE of the lean of bike + rider together: a rider hanging off leans the
bike less, tyre width leans it more, and the flicks from one side to the other
come out smoothed. Measuring it needs an IMU. + = right, - = left.

A cubic is fitted to WINDOW_S of positions around every point of a RATE_HZ
grid; its value and derivatives give position, velocity and acceleration.
Next to a GPS outage there is no window, so those points are NaN.
"""

from dataclasses import dataclass

import numpy as np

from AMS_Viewer.laps import Track

G_MS2 = 9.81
RATE_HZ = 20.0
WINDOW_S = 1.0            # 0.5 s: noisy peaks; 1.6 s: flicks flattened (2-3 deg less)
MAX_GAP_S = 0.5           # GPS fixes come every 50-100 ms
MIN_SPEED_MS = 5.0        # below this the direction of the path is GPS noise


@dataclass
class Motion:
    t: np.ndarray
    x: np.ndarray             # m east / north of the first fix (Track frame)
    y: np.ndarray
    speed_ms: np.ndarray      # along the smoothed path
    heading_deg: np.ndarray   # 0 = north, clockwise; NaN when slow
    lean_deg: np.ndarray      # 0 when slow


def compute(track: Track) -> Motion:
    """Motion on a RATE_HZ grid over the whole track (empty if it is too short)."""
    empty = np.empty(0)
    if len(track) < 5 or track.t[-1] - track.t[0] < 2 * WINDOW_S:
        return Motion(empty, empty, empty, empty, empty, empty)
    dt = 1.0 / RATE_HZ
    t = np.arange(track.t[0], track.t[-1], dt)
    i = np.clip(np.searchsorted(track.t, t, "right"), 1, len(track) - 1)
    hole = (track.t[i] - track.t[i - 1]) > MAX_GAP_S

    half = int(round(WINDOW_S * RATE_HZ / 2))
    steps = np.arange(-half, half + 1) * dt
    fit = np.linalg.pinv(np.vander(steps, 4, increasing=True))     # rows: value, 1st, 2nd / 2, 3rd / 6

    def smooth(v: np.ndarray, order: int) -> np.ndarray:
        out = np.full(len(t), np.nan)
        out[half:len(t) - half] = np.convolve(v, fit[order][::-1], "valid")
        return out

    gx, gy = np.interp(t, track.t, track.x), np.interp(t, track.t, track.y)
    x, y, vx, vy = smooth(gx, 0), smooth(gy, 0), smooth(gx, 1), smooth(gy, 1)
    ax, ay = 2 * smooth(gx, 2), 2 * smooth(gy, 2)
    speed = np.hypot(vx, vy)
    slow = speed < MIN_SPEED_MS
    with np.errstate(invalid="ignore", divide="ignore"):
        lateral = (vy * ax - vx * ay) / speed                      # m/s2, + = to the right
    lean = np.where(slow, 0.0, np.degrees(np.arctan(lateral / G_MS2)))
    heading = np.where(slow, np.nan, np.degrees(np.arctan2(vx, vy)) % 360.0)
    bad = np.convolve(hole, np.ones(2 * half + 1), "same") > 0
    out = [np.where(bad, np.nan, v) for v in (x, y, speed, heading, lean)]
    return Motion(t, *out)
