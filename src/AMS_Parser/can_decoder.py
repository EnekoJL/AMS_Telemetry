"""CAN2 frames of the bike, decoded offline (record 0x10 holds them raw).

Mirror of the firmware parsers: Core/Src/Algorithms/AMS_sevcon_parser.c
(Sevcon Gen4 TPDO1..4, little endian) and AMS_ivt_parser.c (IVT-S results,
big endian value). IDs: Core/Inc/AMS_CanConfig.h.

Each decoder keeps the accumulated state like the firmware shadow does, so
every row is "what the dashboard would show after this frame".
"""

import struct
from typing import Dict, Optional

SEVCON_TPDO1 = 0x181
SEVCON_TPDO2 = 0x281
SEVCON_TPDO3 = 0x381
SEVCON_TPDO4 = 0x481
IVT_RESULT_I = 0x521
IVT_RESULT_T = 0x525
IVT_RESULT_AS = 0x527

SEVCON_IDS = (SEVCON_TPDO1, SEVCON_TPDO2, SEVCON_TPDO3, SEVCON_TPDO4)
# Mapped payload length of each TPDO (AMS_CanConfig.h CAN_SEVCON_TPDOn_DLC).
# Another length = another mapping: not decoded (the firmware counts BAD_DLC).
SEVCON_DLC = {SEVCON_TPDO1: 8, SEVCON_TPDO2: 8, SEVCON_TPDO3: 8, SEVCON_TPDO4: 7}
# Files recorded in SIM mode before 2026-12-03 carry an 8-byte TPDO4 (heatsink
# int16 in 1/16 degC): still decoded so the old recordings stay readable.
SEVCON_TPDO4_LEGACY_DLC = 8
IVT_IDS = (IVT_RESULT_I, IVT_RESULT_T, IVT_RESULT_AS)
IVT_MUX = {IVT_RESULT_I: 0x00, IVT_RESULT_T: 0x04, IVT_RESULT_AS: 0x06}

INVERTER_COLUMNS = [
    "tpdo", "target_id_A", "target_iq_A", "id_A", "iq_A",
    "rpm", "torque_demand_Nm", "torque_actual_Nm",
    "battery_voltage_V", "motor_current_rms_A", "inverter_battery_current_A", "motor_temp_C",
    "ud_V", "uq_V", "throttle_pct", "heatsink_temp_C",
]

IVT_COLUMNS = [
    "result", "pack_current_A", "sensor_temp_C", "charge_As", "charge_Ah",
    "counter", "frames_lost", "overcurrent", "result_invalid", "measurement_error", "system_error",
]


def _sixteenth(raw: int) -> float:
    """1/16 units (0.0625 A, V, Nm, °C per LSB)."""
    return raw / 16.0


class SevconDecoder:
    """Accumulated inverter state; decode() returns the full row or None."""

    def __init__(self) -> None:
        self.state: Dict[str, object] = {c: "" for c in INVERTER_COLUMNS}

    def decode(self, can_id: int, data: bytes) -> Optional[Dict[str, object]]:
        if can_id not in SEVCON_IDS:
            return None
        legacy_tpdo4 = can_id == SEVCON_TPDO4 and len(data) == SEVCON_TPDO4_LEGACY_DLC
        if len(data) != SEVCON_DLC[can_id] and not legacy_tpdo4:
            return None
        s = self.state
        if can_id == SEVCON_TPDO1:
            t_id, t_iq, i_d, i_q = struct.unpack_from("<hhhh", data)
            s.update(tpdo=1, target_id_A=_sixteenth(t_id), target_iq_A=_sixteenth(t_iq),
                     id_A=_sixteenth(i_d), iq_A=_sixteenth(i_q))
        elif can_id == SEVCON_TPDO2:
            rpm, demand, actual = struct.unpack_from("<ihh", data)
            s.update(tpdo=2, rpm=rpm, torque_demand_Nm=_sixteenth(demand), torque_actual_Nm=_sixteenth(actual))
        elif can_id == SEVCON_TPDO3:
            volt, i_rms, i_batt, temp = struct.unpack_from("<Hhhh", data)
            s.update(tpdo=3, battery_voltage_V=_sixteenth(volt), motor_current_rms_A=i_rms,
                     inverter_battery_current_A=_sixteenth(i_batt), motor_temp_C=temp)
        else:
            # 7 bytes on the real Gen4 (bench 2026-12-03, AMS 498c110): byte 6 =
            # heatsink temperature, object 0x5100 4, int8 in whole degC.
            ud, uq, throttle = struct.unpack_from("<hhh", data)
            if legacy_tpdo4:
                # Old SIM files: bytes 6-7 int16 in 1/16 degC (AMS 957d9c1); before
                # 2026-11-28 they carried the vehicle speed in 1/16 km/h instead.
                (raw,) = struct.unpack_from("<h", data, 6)
                heatsink = _sixteenth(raw)
            else:
                (heatsink,) = struct.unpack_from("<b", data, 6)
            s.update(tpdo=4, ud_V=_sixteenth(ud), uq_V=_sixteenth(uq),
                     throttle_pct=round(throttle * 100.0 / 32767.0, 2), heatsink_temp_C=heatsink)
        return dict(s)


class IvtDecoder:
    """Accumulated IVT-S state (current of record, shunt temperature, charge counter)."""

    def __init__(self) -> None:
        self.state: Dict[str, object] = {c: "" for c in IVT_COLUMNS}
        self._last_counter: Optional[int] = None
        self.state["frames_lost"] = 0

    def decode(self, can_id: int, data: bytes) -> Optional[Dict[str, object]]:
        if can_id not in IVT_IDS or len(data) < 6 or data[0] != IVT_MUX[can_id]:
            return None
        counter = data[1] & 0x0F
        state_bits = data[1] >> 4
        (value,) = struct.unpack_from(">i", data, 2)
        s = self.state
        if can_id == IVT_RESULT_I:
            if self._last_counter is not None:
                s["frames_lost"] = int(s["frames_lost"]) + ((counter - self._last_counter - 1) & 0x0F)
            self._last_counter = counter
            s.update(result="I", pack_current_A=value / 1000.0, counter=counter,
                     overcurrent=int(bool(state_bits & 0x1)), result_invalid=int(bool(state_bits & 0x2)),
                     measurement_error=int(bool(state_bits & 0x4)), system_error=int(bool(state_bits & 0x8)))
        elif can_id == IVT_RESULT_T:
            s.update(result="T", sensor_temp_C=value / 10.0)
        else:
            s.update(result="As", charge_As=value, charge_Ah=round(value / 3600.0, 4))
        return dict(s)
