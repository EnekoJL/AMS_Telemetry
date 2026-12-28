"""What the 3D animation draws: motion.py plus distance and the signals on its display."""

from typing import Dict

import numpy as np

from AMS_Viewer.data import SessionData
from AMS_Viewer.lapcompare import GPS_HOLD_S, cumulative_distance
from AMS_Viewer.laps import Track
from AMS_Viewer.motion import compute
from AMS_Viewer.pulls import MAX_HOLD_S, on_grid

SIGNALS = {"speed_kmh": "gps.speed_kmh", "throttle_pct": "inverter.throttle_pct",
           "torque_Nm": "inverter.torque_actual_Nm", "rpm": "inverter.rpm", "power_kW": "inverter.power_kW"}


def frames(data: SessionData, track: Track) -> Dict[str, np.ndarray]:
    """Everything on the time grid of motion.compute (NaN = no data)."""
    m = compute(track)
    dist = np.interp(m.t, track.t, cumulative_distance(track)) if len(m.t) else np.empty(0)     # turns the wheels
    return {"t": m.t, "x": m.x, "y": m.y, "heading_deg": m.heading_deg, "lean_deg": m.lean_deg, "dist_m": dist,
            **{k: on_grid(data.channels.get(cid), m.t, GPS_HOLD_S if cid.startswith("gps.") else MAX_HOLD_S)
               for k, cid in SIGNALS.items()}}
