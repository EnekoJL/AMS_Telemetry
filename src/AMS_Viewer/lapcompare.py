"""Laps of one session overlaid against the distance from the finish line
(the "Comparar vueltas" view).

Distance in a lap is the sum of the straight segments between GPS fixes (as
the lap tower's km, stats._distance_moving). Across a GPS outage the straight
line between the two fixes keeps the laps aligned, and everything that falls
inside the outage is NaN (shown as a gap). Each lap is then scaled to the length of the reference lap, so the
same corner falls at the same metre even if one lap took a wider line.

On a grid every STEP_M metres of the reference length, each lap gives the
time at which it got there and every signal at that time (pulls.on_grid:
linear interpolation, NaN where there is no real sample close by, never an
invented value). delta_s = lap time at that metre - reference time at that
metre: it climbs where the lap loses time and drops where it gains. At the
end of the lap it equals the lap time difference.
"""

from typing import Dict, List, Optional

import numpy as np

from AMS_Viewer.data import SessionData
from AMS_Viewer.laps import MAX_FIX_GAP_S, Track
from AMS_Viewer.pulls import MAX_HOLD_S, on_grid

STEP_M = 5.0
GPS_HOLD_S = 0.3        # GPS fixes every 50-100 ms; farther than this = no data
MAX_LAPS = 40          # one request brings every lap; the view shows a few

SIGNALS = (
    "gps.speed_kmh", "inverter.throttle_pct",
    "inverter.torque_actual_Nm", "inverter.torque_demand_Nm",
    "inverter.rpm", "inverter.inverter_battery_current_A", "inverter.power_kW",
    "inverter.id_A", "inverter.target_id_A", "inverter.battery_voltage_V",
)


def cumulative_distance(track: Track) -> np.ndarray:
    """Metres travelled at each GPS fix since the first one (a straight line across outages)."""
    if len(track) < 2:
        return np.zeros(len(track))
    seg = np.hypot(np.diff(track.x), np.diff(track.y))
    return np.concatenate(([0.0], np.cumsum(seg)))


def _lap_path(track: Track, cum: np.ndarray, t0: float, t1: float):
    """(times, metres from the line) of a lap: the fixes inside it plus both ends."""
    inside = (track.t > t0) & (track.t < t1)
    t = np.concatenate(([t0], track.t[inside], [t1]))
    d = np.interp(t, track.t, cum) - np.interp(t0, track.t, cum)
    return t, np.maximum.accumulate(d)


def _time_at(t: np.ndarray, d: np.ndarray, grid: np.ndarray) -> np.ndarray:
    """Time at which the lap reached each grid distance (first time, if it stopped)."""
    keep = np.concatenate(([True], np.diff(d) > 1e-6))
    return np.interp(grid, d[keep], t[keep])


def _in_outage(track: Track, t: np.ndarray) -> np.ndarray:
    """True where t falls between two fixes farther apart than MAX_FIX_GAP_S."""
    i = np.clip(np.searchsorted(track.t, t), 1, len(track) - 1)
    return (track.t[i] - track.t[i - 1]) > MAX_FIX_GAP_S


def lap_traces(data: SessionData, track: Track, laps: List[Dict[str, object]],
               ref_n: int, step_m: float = STEP_M) -> Optional[Dict[str, object]]:
    """Every lap in `laps` (timed laps of laps_report) on the distance grid of lap ref_n."""
    by_n = {int(l["n"]): l for l in laps}
    if ref_n not in by_n or len(track) < 2:
        return None
    cum = cumulative_distance(track)
    paths = {n: _lap_path(track, cum, float(l["t0"]), float(l["t1"])) for n, l in by_n.items()}
    length = float(paths[ref_n][1][-1])
    if length < 10 * step_m:
        return None
    grid = np.append(np.arange(0.0, length - 0.5 * step_m, step_m), length)

    out = []
    times = {}
    for n, (t, d) in paths.items():
        if d[-1] <= 0:
            continue
        tg = _time_at(t, d * (length / d[-1]), grid)
        times[n] = tg
        gap = _in_outage(track, tg)
        series = {}
        for cid in SIGNALS:
            c = data.channels.get(cid)
            v = on_grid(c, tg, GPS_HOLD_S if cid.startswith("gps.") else MAX_HOLD_S)
            v[gap] = np.nan
            series[cid] = v
        out.append({"n": n, "t0": float(by_n[n]["t0"]), "time_s": float(by_n[n]["t1"]) - float(by_n[n]["t0"]),
                    "length_m": float(d[-1]), "t": tg - tg[0], "gap": gap, "series": series})
    if ref_n not in times:
        return None
    ref = next(l for l in out if l["n"] == ref_n)
    for lap in out:
        delta = lap["t"] - ref["t"]
        delta[lap["gap"] | ref["gap"]] = np.nan
        lap["delta_s"] = delta

    # reference lap position on the grid, for the mini map
    tg = times[ref_n]
    return {"ref_n": ref_n, "step_m": step_m, "length_m": length, "d": grid,
            "lat": np.interp(tg, track.t, track.lat), "lon": np.interp(tg, track.t, track.lon),
            "laps": sorted(out, key=lambda l: l["n"])}
