"""Numbers for the summary panel and the lap tower, over any time window.

Energy uses the Sevcon TPDO3 battery current / voltage (+ = discharge, the
bike has no IVT-S): Ah out = integral of the positive current, Ah regen =
of the negative one; Wh the same with V x I. Integrals skip gaps (lost
records, no frames) instead of bridging them. Distance is the sum of the
straight segments between GPS fixes (fix only, no segment across an outage).
battery_pct = net Ah over PACK_CAPACITY_AH.
"""

import math
from typing import Dict, List, Optional

import numpy as np

from AMS_Viewer.data import Channel, SessionData
from AMS_Viewer.laps import MAX_FIX_GAP_S, Track, crossings, lap_windows

MOVING_KMH = 5.0
CUT_LAP_SHARE = 0.1       # a lap this much shorter / longer than the median is not a normal lap
PACK_CAPACITY_AH = 75.0   # capacity test of 2026-12-10 (logs/..._gekko): 75 Ah at 25 A to 2.64 V
CURRENT_ID = "inverter.inverter_battery_current_A"
POWER_ID = "inverter.power_kW"
LEAN_MEASURED_ID = "racebox.lean_deg"     # else the estimate of motion.py


def _window(c: Optional[Channel], t0: float, t1: float):
    if c is None or len(c.t) == 0:
        return np.empty(0), np.empty(0)
    i0, i1 = np.searchsorted(c.t, t0, "left"), np.searchsorted(c.t, t1, "right")
    return c.t[i0:i1], c.v[i0:i1].astype(np.float64)


def _integral(c: Optional[Channel], t0: float, t1: float, part: str = "all") -> Optional[float]:
    """Trapezoid integral (unit x s) of a channel over [t0, t1], skipping gaps.
    part: "pos" / "neg" = only the positive / negative side (neg as a positive number)."""
    t, v = _window(c, t0, t1)
    if len(t) < 2:
        return None
    if part == "pos":
        v = np.clip(v, 0, None)
    elif part == "neg":
        v = np.clip(-v, 0, None)
    dt = np.diff(t)
    ok = (dt <= c.gap_s) & np.isfinite(v[:-1]) & np.isfinite(v[1:])
    if not ok.any():
        return None
    return float(np.sum(0.5 * (v[:-1] + v[1:])[ok] * dt[ok]))


def _extreme(c: Optional[Channel], t0: float, t1: float, kind: str):
    """(value, time) of the max / min of a channel in the window, or (None, None)."""
    t, v = _window(c, t0, t1)
    if not len(v) or not np.isfinite(v).any():
        return None, None
    i = int(np.nanargmax(v) if kind == "max" else np.nanargmin(v))
    return float(v[i]), float(t[i])


def _first_last(c: Optional[Channel], t0: float, t1: float):
    _, v = _window(c, t0, t1)
    finite = v[np.isfinite(v)]
    return (float(finite[0]), float(finite[-1])) if len(finite) else (None, None)


def _id_at(c: Optional[Channel], t: Optional[float]) -> Optional[int]:
    if c is None or t is None or not len(c.t):
        return None
    i = int(np.searchsorted(c.t, t, "right")) - 1
    return int(c.v[i]) if i >= 0 and np.isfinite(c.v[i]) else None


def _r(v: Optional[float], digits: int) -> Optional[float]:
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else round(v, digits)


def _distance_moving(track: Track, t0: float, t1: float):
    m = (track.t >= t0) & (track.t <= t1)
    x, y, t, s = track.x[m], track.y[m], track.t[m], track.speed[m]
    if len(t) < 2:
        return 0.0, 0.0
    dt = np.diff(t)
    ok = dt <= MAX_FIX_GAP_S
    dist = float(np.sum(np.hypot(np.diff(x), np.diff(y))[ok]))
    moving = float(np.sum(dt[ok & (s[:-1] >= MOVING_KMH)]))
    return dist, moving


def energy(data: SessionData, t0: float, t1: float) -> Dict[str, Optional[float]]:
    """Battery charge (Ah) and energy (Wh) over [t0, t1]: out, regen and net
    (out - regen); None without battery current / power."""
    ch = data.channels.get
    ah_out = _integral(ch(CURRENT_ID), t0, t1, "pos")
    ah_regen = _integral(ch(CURRENT_ID), t0, t1, "neg")
    wh_out = _integral(ch(POWER_ID), t0, t1, "pos")
    wh_regen = _integral(ch(POWER_ID), t0, t1, "neg")
    ah = lambda as_: None if as_ is None else as_ / 3600.0          # A s -> Ah
    wh = lambda kws: None if kws is None else kws * 1000.0 / 3600.0  # kW s -> Wh
    out = {"ah_out": ah(ah_out), "ah_regen": ah(ah_regen), "wh_out": wh(wh_out), "wh_regen": wh(wh_regen)}
    out["ah_net"] = None if out["ah_out"] is None else out["ah_out"] - (out["ah_regen"] or 0.0)
    out["wh_net"] = None if out["wh_out"] is None else out["wh_out"] - (out["wh_regen"] or 0.0)
    return out


def session_energy(data: SessionData) -> Dict[str, Optional[float]]:
    """Net Ah and kWh of a whole recording (sessions table); None values when
    the recording has no battery current (e.g. GPS only)."""
    e = energy(data, 0.0, data.duration_s)
    return {"ah": _r(e["ah_net"], 3), "kwh": _r(None if e["wh_net"] is None else e["wh_net"] / 1000.0, 4)}


def measured_lean(data: SessionData) -> Optional[Channel]:
    """Lean of the RaceBox, when it has any value (its column can be empty)."""
    c = data.channels.get(LEAN_MEASURED_ID)
    return c if c is not None and c.available else None


def window_stats(data: SessionData, track: Track, t0: float, t1: float) -> Dict[str, object]:
    ch = data.channels.get
    dist_m, moving_s = _distance_moving(track, t0, t1)
    e = energy(data, t0, t1)
    wh_net = e["wh_net"]
    km = dist_m / 1000.0
    cell_min, cell_min_t = _extreme(ch("bms.cell_min_V"), t0, t1, "min")
    cell_max, cell_max_t = _extreme(ch("bms.cell_max_V"), t0, t1, "max")
    pack_start, pack_end = _first_last(ch("bms.pack_V") or ch("inverter.battery_voltage_V"), t0, t1)
    lean = measured_lean(data) or ch("gps.lean_deg")
    power_min = _extreme(ch(POWER_ID), t0, t1, "min")[0]
    vmax, _ = _extreme(ch("gps.speed_kmh"), t0, t1, "max")
    return {
        "duration_s": _r(t1 - t0, 3),
        "distance_km": _r(km, 3),
        "moving_s": _r(moving_s, 1),
        "speed_max_kmh": _r(vmax, 1),
        "speed_avg_kmh": _r(km / (moving_s / 3600.0), 1) if moving_s > 0 else None,
        "lean_right_deg": _r(_extreme(lean, t0, t1, "max")[0], 0),
        "lean_left_deg": _r(_extreme(lean, t0, t1, "min")[0], 0),
        "rpm_max": _r(_extreme(ch("inverter.rpm"), t0, t1, "max")[0], 0),
        "ah_out": _r(e["ah_out"], 3),
        "ah_regen": _r(e["ah_regen"], 3),
        "ah_net": _r(e["ah_net"], 3),
        "battery_pct": _r(None if e["ah_net"] is None else 100.0 * e["ah_net"] / PACK_CAPACITY_AH, 2),
        "wh_out": _r(e["wh_out"], 1),
        "wh_regen": _r(e["wh_regen"], 1),
        "wh_net": _r(wh_net, 1),
        "wh_per_km": _r(wh_net / km, 1) if wh_net is not None and km > 0.05 else None,
        "power_max_kw": _r(_extreme(ch(POWER_ID), t0, t1, "max")[0], 1),
        "regen_max_kw": _r(None if power_min is None else max(0.0, -power_min), 1),
        "current_max_a": _r(_extreme(ch(CURRENT_ID), t0, t1, "max")[0], 1),
        "pack_start_v": _r(pack_start, 2),
        "pack_end_v": _r(pack_end, 2),
        "cell_min_v": _r(cell_min, 3),
        "cell_min_id": _id_at(ch("bms.cell_min_id"), cell_min_t),
        "cell_max_v": _r(cell_max, 3),
        "cell_max_id": _id_at(ch("bms.cell_max_id"), cell_max_t),
        "cell_delta_max_mv": _r(_extreme(ch("bms.cell_delta_mV"), t0, t1, "max")[0], 0),
        "motor_temp_max_c": _r(_extreme(ch("inverter.motor_temp_C"), t0, t1, "max")[0], 1),
        "heatsink_temp_max_c": _r(_extreme(ch("inverter.heatsink_temp_C"), t0, t1, "max")[0], 1),
        "ntc_max_c": _r(_extreme(ch("bms.ntc_max_C"), t0, t1, "max")[0], 1),
    }


def normal_laps(timed: List[Dict[str, object]]) -> List[Dict[str, object]]:
    """Timed laps of normal length: within CUT_LAP_SHARE of the median distance.
    A cut lap (through the pits, a short-cut) is no best lap and no reference."""
    km = sorted(lap["distance_km"] or 0.0 for lap in timed)
    if not km:
        return []
    median = km[len(km) // 2]
    return [lap for lap in timed if abs((lap["distance_km"] or 0.0) - median) <= CUT_LAP_SHARE * median] or timed


def laps_report(data: SessionData, track: Track, gate) -> Dict[str, object]:
    """Gate, every lap window with its stats (best = purple, pb = green) and the session summary."""
    cross = crossings(track, gate) if gate is not None else []
    laps: List[Dict[str, object]] = []
    for w in lap_windows(cross, data.duration_s):
        lap = {**w, **window_stats(data, track, w["t0"], w["t1"])}
        lap["time_s"] = lap["duration_s"] if w["kind"] == "lap" else None
        laps.append(lap)
    timed = [lap for lap in laps if lap["kind"] == "lap"]
    normal = normal_laps(timed)
    best = min((lap["time_s"] for lap in normal), default=None)
    best_n = next((lap["n"] for lap in normal if lap["time_s"] == best), None)   # first one on a tie
    running_best = math.inf
    for lap in timed:
        lap["cut"] = lap not in normal
        if lap["cut"]:
            lap.update(delta_s=None, best=False, pb=False)
            continue
        lap["delta_s"] = _r(lap["time_s"] - best, 3)
        lap["best"] = lap["n"] == best_n
        lap["pb"] = lap["time_s"] < running_best     # improved on every earlier lap
        running_best = min(running_best, lap["time_s"])
    summary = window_stats(data, track, 0.0, data.duration_s)
    summary["laps"] = len(timed)
    summary["best_lap_s"] = best
    summary["best_lap_n"] = next((lap["n"] for lap in timed if lap["best"]), None)
    return {"gate": gate.to_dict() if gate is not None else None, "laps": laps, "summary": summary}
