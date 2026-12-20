"""SD log wire format of the AMS (format v3), little endian.

Mirror of Core/Inc/Algorithms/AMS_log_format.h: that header is the source of
truth. Every struct size here is checked against the C _Static_assert sizes in
tests/test_log_format.py; change both together.
"""

import struct
from enum import IntEnum

LOG_FORMAT_VERSION = 3
LOG_BLOCK_SIZE_B = 4096

HEADER = struct.Struct("<IHBB")  # ui32_timestamp_ms, ui16_seq, ui8_source_id, ui8_payload_len
HEADER_SIZE_B = HEADER.size      # 8

TEMP_ERROR_CC = -27315           # BMS_NTC_ERROR_SENTINEL_cC / COOLANT_TEMP_ERROR_cC: "no data"

BMS_TOTAL_CELLS = 28             # BMS_TOTAL_CELLS (2 x LTC6813, 28S)
BMS_PACK_NTC_COUNT = 10          # BMS_NTC_PACK_COUNT (AMS_BmsConfig.h)
LOG_BMS_PACK_NTC_SLOTS = 10      # slots in the record (= BMS_NTC_PACK_COUNT on the AMS)

BUILD_FLAG_DEBUG = 0x01          # FW_BUILD_FLAG_DEBUG
BUILD_FLAG_SIM_DATA = 0x02       # FW_BUILD_FLAG_SIM_DATA: the file holds INVENTED data

BMS_FAULT_BITS = {               # BMS_FAULT_* (AMS_DataStructs.h)
    0x01: "CELL_VOLTAGE",
    0x02: "CELL_TEMP",
    0x04: "SAFETY_OPEN",
}


class LogSourceId(IntEnum):
    """LogSourceId_t (ui8_source_id)."""
    PAD = 0x00
    FILE_HEADER = 0x01
    CAN_INVERTER = 0x10
    SENSORS_ADC = 0x20
    SUSPENSION = 0x21
    GPS_RMC = 0x30
    GPS_STATUS = 0x31
    BMS_SPI = 0x40
    BMS_STATUS = 0x41
    PUMP = 0x50
    CONSOLE = 0xE0
    LOGGER_STATS = 0xF0
    SYSTEM_HEALTH = 0xF1

    @classmethod
    def name_of(cls, value: int) -> str:
        try:
            return cls(value).name
        except ValueError:
            return f"UNKNOWN_0x{value:02X}"


# One struct per payload, same field order as the C structs (packed)
FILE_HEADER = struct.Struct("<BBHBBBB")           # LogPayloadFileHeader_t   8 B
CAN = struct.Struct("<HB8s")                      # LogPayloadCan_t         11 B
ADC = struct.Struct("<HHHHHhhhHHH")               # LogPayloadAdc_t         22 B
GPS = struct.Struct("<iiiIHHBBB")                 # LogPayloadGps_t         23 B
SUSPENSION = struct.Struct("<HH")                 # LogPayloadSuspension_t   4 B
GPS_STATUS = struct.Struct("<IIII")               # LogPayloadGpsStatus_t   16 B
BMS = struct.Struct(f"<{BMS_TOTAL_CELLS}H{LOG_BMS_PACK_NTC_SLOTS}hhh")  # LogPayloadBms_t 80 B
BMS_STATUS = struct.Struct("<IH")                 # LogPayloadBmsStatus_t    6 B
PUMP = struct.Struct("<HBB")                      # LogPayloadPump_t         4 B
HEALTH = struct.Struct("<IIHBB")                  # LogPayloadHealth_t      12 B
LOGGER_STATS = struct.Struct("<IHHHBB")           # LogPayloadStats_t       12 B

# Sizes pinned by the firmware (_Static_assert in AMS_log_format.h)
C_SIZES = {
    "FILE_HEADER": 8, "CAN": 11, "ADC": 22, "GPS": 23, "SUSPENSION": 4, "GPS_STATUS": 16,
    "BMS": 80, "BMS_STATUS": 6, "PUMP": 4, "HEALTH": 12, "LOGGER_STATS": 12,
}
