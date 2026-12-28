"""Channel catalog: id "table.column" -> Spanish label, unit, domain.

Columns not listed here still become channels (label = column name, unit from
the name suffix), so tables the firmware may write later (suspension, pump,
health, status) appear without code changes.
"""

from dataclasses import dataclass
from typing import Dict, Optional

# Domains drive the accent colour in the UI.
POWER, CONTROL, BATTERY, CELLS, THERMAL, SYSTEM, GPS, IVT, OTHER = (
    "power", "control", "battery", "cells", "thermal", "system", "gps", "ivt", "other")


@dataclass(frozen=True)
class ChannelDef:
    label: str
    unit: str
    domain: str


# Sevcon TPDO that carries each inverter column (the inverter CSV holds the
# accumulated state after every frame: a channel is built only from the rows
# of its own TPDO, so every sample is a real frame).
INVERTER_TPDO = {
    "target_id_A": 1, "target_iq_A": 1, "id_A": 1, "iq_A": 1,
    "rpm": 2, "torque_demand_Nm": 2, "torque_actual_Nm": 2,
    "battery_voltage_V": 3, "motor_current_rms_A": 3, "inverter_battery_current_A": 3, "motor_temp_C": 3,
    "ud_V": 4, "uq_V": 4, "throttle_pct": 4, "heatsink_temp_C": 4,
}

# IVT-S result frame that carries each ivt column (counter is not a channel).
IVT_RESULT = {
    "pack_current_A": "I", "frames_lost": "I", "overcurrent": "I", "result_invalid": "I",
    "measurement_error": "I", "system_error": "I",
    "sensor_temp_C": "T",
    "charge_As": "As", "charge_Ah": "As",
}

# Columns that are never plotted (text, row bookkeeping, raw CAN).
NOT_CHANNELS = {"seq", "timestamp_ms", "time_s", "tpdo", "result", "counter", "utc_iso", "faults"}
SKIP_TABLES = {"can_raw", "file_header"}

# Computed in derived.py (not sent by the Sevcon): power, Is, |U|, U max,
# modulation index, apparent Lq, charge and energy used. Their catalog entries are below.
DERIVED_POWER_ID = "inverter.power_kW"

CATALOG: Dict[str, ChannelDef] = {
    # GPS
    "gps.speed_kmh": ChannelDef("Velocidad GPS", "km/h", POWER),
    "gps.course_deg": ChannelDef("Rumbo", "°", GPS),
    "gps.lean_deg": ChannelDef("Inclinación estimada (GPS)", "°", GPS),      # motion.py, + = right
    "gps.fix_valid": ChannelDef("Fix GPS", "", GPS),
    "gps.latitude": ChannelDef("Latitud", "°", GPS),
    "gps.longitude": ChannelDef("Longitud", "°", GPS),
    # RaceBox (racebox.py)
    "racebox.lean_deg": ChannelDef("Inclinación (RaceBox)", "°", GPS),
    "racebox.altitude_m": ChannelDef("Altitud (RaceBox)", "m", GPS),
    "racebox.g_vertical": ChannelDef("G vertical (RaceBox)", "g", GPS),
    "racebox.roll_rate_dps": ChannelDef("Giro de inclinación (RaceBox)", "°/s", GPS),
    # Sevcon
    "inverter.rpm": ChannelDef("RPM", "rpm", POWER),
    "inverter.throttle_pct": ChannelDef("Acelerador", "%", POWER),
    "inverter.torque_demand_Nm": ChannelDef("Par demanda", "Nm", POWER),
    "inverter.torque_actual_Nm": ChannelDef("Par actual", "Nm", POWER),
    "inverter.target_id_A": ChannelDef("Id consigna", "A", CONTROL),
    "inverter.target_iq_A": ChannelDef("Iq consigna", "A", CONTROL),
    "inverter.id_A": ChannelDef("Id", "A", CONTROL),
    "inverter.iq_A": ChannelDef("Iq", "A", CONTROL),
    "inverter.ud_V": ChannelDef("Ud", "V", CONTROL),
    "inverter.uq_V": ChannelDef("Uq", "V", CONTROL),
    "inverter.battery_voltage_V": ChannelDef("V batería (Sevcon)", "V", BATTERY),
    "inverter.inverter_battery_current_A": ChannelDef("I batería (Sevcon)", "A", BATTERY),
    "inverter.motor_current_rms_A": ChannelDef("I motor RMS", "A", CONTROL),
    DERIVED_POWER_ID: ChannelDef("Potencia", "kW", BATTERY),
    "inverter.charge_used_Ah": ChannelDef("Carga gastada (acumulada)", "Ah", BATTERY),
    "inverter.energy_used_kWh": ChannelDef("Energía gastada (acumulada)", "kWh", BATTERY),
    "inverter.is_A": ChannelDef("Is (√(Id²+Iq²))", "A", CONTROL),
    "inverter.is_target_A": ChannelDef("Is consigna", "A", CONTROL),
    "inverter.u_mag_V": ChannelDef("|U| (√(Ud²+Uq²))", "V", CONTROL),
    "inverter.u_max_V": ChannelDef("U máx (Vbat/√6)", "V", CONTROL),
    "inverter.mod_index_pct": ChannelDef("Índice modulación |U|/U máx", "%", CONTROL),
    "inverter.lq_app_uH": ChannelDef("Lq aparente (−Ud/(ωe·Iq))", "µH", CONTROL),
    "inverter.motor_temp_C": ChannelDef("T motor", "°C", THERMAL),
    "inverter.heatsink_temp_C": ChannelDef("T disipador", "°C", THERMAL),
    # BMS
    "bms.pack_V": ChannelDef("V pack (BMS)", "V", BATTERY),
    "bms.cell_min_V": ChannelDef("Celda mín", "V", CELLS),
    "bms.cell_max_V": ChannelDef("Celda máx", "V", CELLS),
    "bms.cell_delta_mV": ChannelDef("Delta celdas", "mV", CELLS),
    "bms.cell_min_id": ChannelDef("Nº celda mín", "", CELLS),
    "bms.cell_max_id": ChannelDef("Nº celda máx", "", CELLS),
    "bms.ntc_max_C": ChannelDef("NTC máx", "°C", THERMAL),
    "bms.balance_ntc_C": ChannelDef("NTC balanceo", "°C", THERMAL),
    "bms.critical_ntc_C": ChannelDef("NTC crítica", "°C", THERMAL),
    # ADC
    "adc.battery_12v_V": ChannelDef("Batería 12 V", "V", SYSTEM),
    "adc.vdda_mV": ChannelDef("VDDA", "mV", SYSTEM),
    "adc.mcu_temp_C": ChannelDef("T MCU", "°C", THERMAL),
    # Logger
    "logger_stats.dropped_records": ChannelDef("Registros perdidos", "", SYSTEM),
    "logger_stats.max_write_ms": ChannelDef("Escritura SD máx", "ms", SYSTEM),
    "logger_stats.max_sync_ms": ChannelDef("Sync SD máx", "ms", SYSTEM),
    "logger_stats.write_errors": ChannelDef("Errores escritura SD", "", SYSTEM),
    "logger_stats.pool_full_max": ChannelDef("Pool lleno máx", "", SYSTEM),
    "logger_stats.broker_faults": ChannelDef("Fallos broker", "", SYSTEM),
    # IVT-S (not fitted on the bike; sim files carry it)
    "ivt.pack_current_A": ChannelDef("I pack (IVT-S)", "A", IVT),
    "ivt.sensor_temp_C": ChannelDef("T shunt (IVT-S)", "°C", IVT),
    "ivt.charge_As": ChannelDef("Carga (IVT-S)", "As", IVT),
    "ivt.charge_Ah": ChannelDef("Carga (IVT-S)", "Ah", IVT),
    "ivt.frames_lost": ChannelDef("Tramas perdidas (IVT-S)", "", IVT),
}

_SUFFIX_UNITS = [("_kmh", "km/h"), ("_pct", "%"), ("_mV", "mV"), ("_mm", "mm"), ("_ms", "ms"),
                 ("_Nm", "Nm"), ("_As", "As"), ("_Ah", "Ah"), ("_V", "V"), ("_A", "A"), ("_C", "°C"),
                 ("_B", "B"), ("_deg", "°")]


def _unit_from_name(column: str) -> str:
    for suffix, unit in _SUFFIX_UNITS:
        if column.endswith(suffix):
            return unit
    return ""


def channel_def(table: str, column: str) -> ChannelDef:
    """Catalog entry, or a generic one for an unlisted column."""
    cid = f"{table}.{column}"
    known = CATALOG.get(cid)
    if known is not None:
        return known
    if table == "bms" and column.startswith("cell_") and column.endswith("_V"):
        return ChannelDef(f"Celda {int(column[5:7])}", "V", CELLS)
    if table == "bms" and column.startswith("ntc_") and column.endswith("_C"):
        return ChannelDef(f"NTC {column[4:-2]}", "°C", THERMAL)
    domain = IVT if table == "ivt" else OTHER
    return ChannelDef(column, _unit_from_name(column), domain)


def is_channel_column(table: str, column: str) -> bool:
    return table not in SKIP_TABLES and column not in NOT_CHANNELS


def split_key(table: str, column: str) -> Optional[tuple]:
    """(selector column, value) whose rows carry this column, or None (all rows)."""
    if table == "inverter" and column in INVERTER_TPDO:
        return ("tpdo", float(INVERTER_TPDO[column]))
    if table == "ivt" and column in IVT_RESULT:
        return ("result", IVT_RESULT[column])
    return None
