"""What the 3D animation draws: motion.py plus distance and the signals on its display."""

from typing import Dict, Optional, Tuple

import numpy as np

from AMS_Viewer import circuits
from AMS_Viewer.data import SessionData
from AMS_Viewer.lapcompare import GPS_HOLD_S, cumulative_distance
from AMS_Viewer.laps import Track
from AMS_Viewer.motion import compute
from AMS_Viewer.pulls import MAX_HOLD_S, on_grid
from AMS_Viewer.stats import LEAN_MEASURED_ID

SIGNALS = {"speed_kmh": "gps.speed_kmh", "throttle_pct": "inverter.throttle_pct",
           "torque_Nm": "inverter.torque_actual_Nm", "rpm": "inverter.rpm", "power_kW": "inverter.power_kW",
           "motor_C": "inverter.motor_temp_C", "inverter_C": "inverter.heatsink_temp_C", "battery_C": "bms.ntc_max_C",
           "pack_V": "bms.pack_V", "battery_A": "inverter.inverter_battery_current_A", "cell_min_V": "bms.cell_min_V",
           "id_A": "inverter.id_A", "iq_A": "inverter.iq_A", "motor_A": "inverter.motor_current_rms_A", "mod_pct": "inverter.mod_index_pct"}
BMS_HOLD_S = 0.3        # the BMS task runs at 4 to 10 Hz


def frames(data: SessionData, track: Track) -> Tuple[Dict[str, np.ndarray], Optional[Dict]]:
    """Everything on the time grid of motion.compute (NaN = no data) and the known
    circuit it was ridden on: {id, dx, dy} (offset of its frame), or None."""
    m = compute(track)
    dist = np.interp(m.t, track.t, cumulative_distance(track)) if len(m.t) else np.empty(0)     # turns the wheels
    out = {"t": m.t, "x": m.x, "y": m.y, "heading_deg": m.heading_deg, "lean_deg": m.lean_deg, "dist_m": dist,
            **{k: on_grid(data.channels.get(cid), m.t, {"gps": GPS_HOLD_S, "bms": BMS_HOLD_S}.get(cid.split(".")[0], MAX_HOLD_S))
               for k, cid in SIGNALS.items()}}
    measured = data.channels.get(LEAN_MEASURED_ID)
    if measured is not None and len(m.t):
        lean = np.interp(m.t, measured.t, measured.v)
        out["lean_deg"] = np.where(np.isfinite(m.lean_deg), lean, np.nan)
    here = circuits.find(track.lat0, track.lon0, m.x, m.y, np.isfinite(m.heading_deg)) if len(m.t) else None
    if here:
        out.update({k: here.pop(k) for k in ("x", "y", "z", "slope_pct", "road_m")})        # drawn position: lean and laps keep the GPS one
    return out, here
