"""One decoder per record type: payload -> CSV rows.

Each decoder names its CSV table and columns and turns one record into zero
or more rows (dicts). Units are converted to SI-ish human units (V, A, degC,
km/h, mm); "no data" sentinels become empty cells.
"""

from typing import Dict, Iterable, List

from AMS_Parser import log_format as fmt
from AMS_Parser.can_decoder import INVERTER_COLUMNS, IVT_COLUMNS, IVT_IDS, SEVCON_IDS, IvtDecoder, SevconDecoder
from AMS_Parser.reader import Record

Row = Dict[str, object]


def _temp(cC: int) -> object:
    """cC -> degC, or empty for the "no data" sentinel."""
    return "" if cC == fmt.TEMP_ERROR_CC else cC / 100.0


def _fault_names(flags: int) -> str:
    return "|".join(name for bit, name in fmt.BMS_FAULT_BITS.items() if flags & bit)


class Decoder:
    """Base: one CSV table."""
    source_id: int = -1
    table: str = ""
    columns: List[str] = []
    payload: object = None   # struct.Struct

    def rows(self, rec: Record) -> Iterable[Row]:
        raise NotImplementedError

    def fields(self, rec: Record):
        if len(rec.payload) < self.payload.size:
            raise ValueError(f"{self.table}: payload {len(rec.payload)} B < {self.payload.size} B")
        return self.payload.unpack_from(rec.payload)


class FileHeaderDecoder(Decoder):
    source_id = fmt.LogSourceId.FILE_HEADER
    table = "file_header"
    columns = ["format_version", "pool_blocks", "block_size_B", "fw_version", "debug_build", "sim_data"]
    payload = fmt.FILE_HEADER

    def rows(self, rec):
        ver, blocks, block_size, major, minor, patch, flags = self.fields(rec)
        yield {"format_version": ver, "pool_blocks": blocks, "block_size_B": block_size,
               "fw_version": f"{major}.{minor}.{patch}",
               "debug_build": int(bool(flags & fmt.BUILD_FLAG_DEBUG)),
               "sim_data": int(bool(flags & fmt.BUILD_FLAG_SIM_DATA))}


class CanDecoder(Decoder):
    """Raw frames to can_raw.csv; Sevcon to inverter.csv; IVT-S to ivt.csv."""
    source_id = fmt.LogSourceId.CAN_INVERTER
    table = "can_raw"
    columns = ["can_id", "dlc", "data"]
    payload = fmt.CAN

    def __init__(self) -> None:
        self.sevcon = SevconDecoder()
        self.ivt = IvtDecoder()

    def rows(self, rec):
        can_id, dlc, data = self.fields(rec)
        dlc = min(dlc, 8)
        data = data[:dlc]
        yield {"can_id": f"0x{can_id:03X}", "dlc": dlc, "data": data.hex(" ").upper()}
        if can_id in SEVCON_IDS:
            row = self.sevcon.decode(can_id, data)
            if row is not None:
                yield {"_table": "inverter", **row}
        elif can_id in IVT_IDS:
            row = self.ivt.decode(can_id, data)
            if row is not None:
                yield {"_table": "ivt", **row}


class AdcDecoder(Decoder):
    source_id = fmt.LogSourceId.SENSORS_ADC
    table = "adc"
    columns = ["battery_12v_V", "batt_12v_pin_mV", "vdda_mV", "mcu_temp_C",
               "coolant_inlet_C", "coolant_outlet_C", "susp_1_pin_mV", "susp_2_pin_mV",
               "susp_travel_1_mm", "susp_travel_2_mm", "pump_pot_mV"]
    payload = fmt.ADC

    def rows(self, rec):
        (batt_pin, susp1_pin, susp2_pin, pot, vdda, mcu, cool_in, cool_out,
         batt_12v, travel1, travel2) = self.fields(rec)
        yield {"battery_12v_V": batt_12v / 1000.0, "batt_12v_pin_mV": batt_pin, "vdda_mV": vdda,
               "mcu_temp_C": mcu / 100.0, "coolant_inlet_C": _temp(cool_in), "coolant_outlet_C": _temp(cool_out),
               "susp_1_pin_mV": susp1_pin, "susp_2_pin_mV": susp2_pin,
               "susp_travel_1_mm": travel1 / 10.0, "susp_travel_2_mm": travel2 / 10.0, "pump_pot_mV": pot}


class SuspensionDecoder(Decoder):
    source_id = fmt.LogSourceId.SUSPENSION
    table = "suspension"
    columns = ["susp_travel_1_mm", "susp_travel_2_mm"]
    payload = fmt.SUSPENSION

    def rows(self, rec):
        t1, t2 = self.fields(rec)
        yield {"susp_travel_1_mm": t1 / 10.0, "susp_travel_2_mm": t2 / 10.0}


class GpsDecoder(Decoder):
    source_id = fmt.LogSourceId.GPS_RMC
    table = "gps"
    columns = ["utc_iso", "fix_valid", "latitude", "longitude", "speed_kmh", "course_deg"]
    payload = fmt.GPS

    def rows(self, rec):
        lat, lon, vel, utc_ms, course, year, month, day, fix = self.fields(rec)
        h, rem = divmod(utc_ms, 3_600_000)
        m, rem = divmod(rem, 60_000)
        s, ms = divmod(rem, 1000)
        yield {"utc_iso": f"{year:04d}-{month:02d}-{day:02d}T{h:02d}:{m:02d}:{s:02d}.{ms:03d}Z",
               "fix_valid": int(bool(fix)), "latitude": f"{lat / 1e6:.6f}", "longitude": f"{lon / 1e6:.6f}",
               "speed_kmh": vel / 1000.0, "course_deg": course / 100.0}


class GpsStatusDecoder(Decoder):
    source_id = fmt.LogSourceId.GPS_STATUS
    table = "gps_status"
    columns = ["lost_fix_count", "current_no_fix_ms", "no_fix_duration_ms", "last_fix_tick_ms"]
    payload = fmt.GPS_STATUS

    def rows(self, rec):
        yield dict(zip(self.columns, self.fields(rec)))


class BmsDecoder(Decoder):
    source_id = fmt.LogSourceId.BMS_SPI
    table = "bms"
    columns = (["pack_V", "cell_min_V", "cell_max_V", "cell_delta_mV", "cell_min_id", "cell_max_id"]
               + [f"cell_{i + 1:02d}_V" for i in range(fmt.BMS_TOTAL_CELLS)]
               + [f"ntc_{i + 1}_C" for i in range(fmt.BMS_PACK_NTC_COUNT)]
               + ["ntc_max_C", "balance_ntc_C", "critical_ntc_C"])
    payload = fmt.BMS

    def rows(self, rec):
        values = self.fields(rec)
        cells = values[:fmt.BMS_TOTAL_CELLS]
        ntcs = values[fmt.BMS_TOTAL_CELLS:fmt.BMS_TOTAL_CELLS + fmt.BMS_PACK_NTC_COUNT]
        balance, critical = values[-2], values[-1]
        lo = min(range(len(cells)), key=cells.__getitem__)
        hi = max(range(len(cells)), key=cells.__getitem__)
        real_ntcs = [n for n in ntcs if n != fmt.TEMP_ERROR_CC]
        row: Row = {"pack_V": sum(cells) / 1000.0, "cell_min_V": cells[lo] / 1000.0, "cell_max_V": cells[hi] / 1000.0,
                    "cell_delta_mV": cells[hi] - cells[lo], "cell_min_id": lo + 1, "cell_max_id": hi + 1}
        row.update({f"cell_{i + 1:02d}_V": c / 1000.0 for i, c in enumerate(cells)})
        row.update({f"ntc_{i + 1}_C": _temp(n) for i, n in enumerate(ntcs)})
        row.update({"ntc_max_C": max(real_ntcs) / 100.0 if real_ntcs else "",
                    "balance_ntc_C": _temp(balance), "critical_ntc_C": _temp(critical)})
        yield row


class BmsStatusDecoder(Decoder):
    source_id = fmt.LogSourceId.BMS_STATUS
    table = "bms_status"
    columns = ["fault_flags", "faults", "pec_errors"]
    payload = fmt.BMS_STATUS

    def rows(self, rec):
        flags, pec = self.fields(rec)
        yield {"fault_flags": f"0x{flags:08X}", "faults": _fault_names(flags), "pec_errors": pec}


class PumpDecoder(Decoder):
    source_id = fmt.LogSourceId.PUMP
    table = "pump"
    columns = ["pump_duty_pct", "mode", "output_ok"]
    payload = fmt.PUMP

    def rows(self, rec):
        duty, mode, ok = self.fields(rec)
        yield {"pump_duty_pct": duty / 10.0, "mode": mode, "output_ok": ok}


class HealthDecoder(Decoder):
    source_id = fmt.LogSourceId.SYSTEM_HEALTH
    table = "health"
    columns = ["broker_faults", "console_dropped_B", "link_dropped_frames", "fresh_mask", "status_flags"]
    payload = fmt.HEALTH

    def rows(self, rec):
        faults, dropped, link, fresh, status = self.fields(rec)
        yield {"broker_faults": faults, "console_dropped_B": dropped, "link_dropped_frames": link,
               "fresh_mask": f"0x{fresh:02X}", "status_flags": f"0x{status:02X}"}


class LoggerStatsDecoder(Decoder):
    source_id = fmt.LogSourceId.LOGGER_STATS
    table = "logger_stats"
    columns = ["dropped_records", "max_write_ms", "max_sync_ms", "broker_faults", "pool_full_max", "write_errors"]
    payload = fmt.LOGGER_STATS

    def rows(self, rec):
        yield dict(zip(self.columns, self.fields(rec)))


def default_decoders() -> Dict[int, Decoder]:
    """Source id -> decoder (fresh state per file)."""
    decoders = [FileHeaderDecoder(), CanDecoder(), AdcDecoder(), SuspensionDecoder(), GpsDecoder(),
                GpsStatusDecoder(), BmsDecoder(), BmsStatusDecoder(), PumpDecoder(), HealthDecoder(),
                LoggerStatsDecoder()]
    return {int(d.source_id): d for d in decoders}


def table_columns() -> Dict[str, List[str]]:
    """Every CSV table and its data columns (without the common time columns)."""
    tables = {d.table: list(d.columns) for d in default_decoders().values()}
    tables["inverter"] = list(INVERTER_COLUMNS)
    tables["ivt"] = list(IVT_COLUMNS)
    return tables
