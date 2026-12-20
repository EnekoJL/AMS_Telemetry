"""Warning / alarm limits drawn on the charts and used to colour the HUD.

Cell voltages and the BMS fault trip come from the AMS firmware
(Core/Inc/AMS_BmsConfig.h, Core/Inc/Algorithms/AMS_bms_safety_algorithms.h):
tests/test_limits.py parses those headers and fails if they drift apart.
rpm, motor / heatsink / cell temperatures, the 3.00 V cell warning and the
pack voltages are the bike dashboard limits (Testing_FK1 DashboardLimits.hpp,
same bike); the AMS firmware does not define them.

Each limit applies to the channels matching one of its fnmatch patterns.
amber_hi / red_hi: at or above; amber_lo / red_lo: at or below.
Temperatures: the dashboard compares the value rounded to whole degC
("FROM n" = shown n or more, "ABOVE n" = shown n+1 or more), so here the
same boundary on the raw value is n - 0.5 (FROM) or n + 0.5 (ABOVE).
trip_lo / trip_hi: BMS_OK opens beyond them (dotted line, no colouring).
"""

from fnmatch import fnmatch
from typing import Dict, List, Optional

LIMITS: List[Dict[str, object]] = [
    {"name": "rpm", "channels": ["inverter.rpm"], "amber_hi": 4500, "red_hi": 6000},
    {"name": "motor_temp", "channels": ["inverter.motor_temp_C"], "amber_hi": 89.5, "red_hi": 110.5},
    {"name": "heatsink_temp", "channels": ["inverter.heatsink_temp_C"], "amber_hi": 60.5, "red_hi": 79.5},
    {"name": "cell_voltage", "channels": ["bms.cell_*_V"],
     "amber_lo": 3.00, "red_lo": 2.50, "amber_hi": 4.20, "red_hi": 4.25, "trip_lo": 2.50, "trip_hi": 4.25},
    {"name": "cell_temp", "channels": ["bms.ntc_*_C"], "amber_hi": 40.5, "red_hi": 54.5},
    {"name": "pack_voltage", "channels": ["bms.pack_V", "inverter.battery_voltage_V"],
     "red_lo": 70.0, "amber_hi": 117.6, "red_hi": 126.0},
]


def limit_for(channel_id: str) -> Optional[Dict[str, object]]:
    """The limit that applies to a channel, or None."""
    for limit in LIMITS:
        if any(fnmatch(channel_id, pattern) for pattern in limit["channels"]):
            return limit
    return None
