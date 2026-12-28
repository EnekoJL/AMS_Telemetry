"""The Python layouts must match the firmware: sizes and constants are read
from the C headers of this repo, so a firmware change breaks this test."""

import re
from pathlib import Path

from AMS_Parser import log_format as fmt

REPO = next(p for p in Path(__file__).resolve().parents if (p / "Core/Inc/AMS_BmsConfig.h").is_file())   # AMS_GitHub
LOG_FORMAT_H = (REPO / "Core/Inc/Algorithms/AMS_log_format.h").read_text(encoding="utf-8")
BMS_CONFIG_H = (REPO / "Core/Inc/AMS_BmsConfig.h").read_text(encoding="utf-8")

C_STRUCT_FOR = {
    "FILE_HEADER": "LogPayloadFileHeader_t", "CAN": "LogPayloadCan_t", "ADC": "LogPayloadAdc_t",
    "GPS": "LogPayloadGps_t", "SUSPENSION": "LogPayloadSuspension_t", "GPS_STATUS": "LogPayloadGpsStatus_t",
    "BMS": "LogPayloadBms_t", "BMS_STATUS": "LogPayloadBmsStatus_t", "PUMP": "LogPayloadPump_t",
    "HEALTH": "LogPayloadHealth_t", "LOGGER_STATS": "LogPayloadStats_t",
}


def _c_pinned_size(c_struct: str) -> int:
    match = re.search(rf"sizeof\({c_struct}\)\s*==\s*(\d+)u", LOG_FORMAT_H)
    assert match, f"no pinned size for {c_struct} in AMS_log_format.h"
    return int(match.group(1))


def test_every_payload_struct_has_the_firmware_size():
    for name, c_struct in C_STRUCT_FOR.items():
        assert getattr(fmt, name).size == _c_pinned_size(c_struct) == fmt.C_SIZES[name], name


def test_header_and_constants_match_the_firmware():
    assert fmt.HEADER_SIZE_B == 8
    assert f"LOG_FORMAT_VERSION  {fmt.LOG_FORMAT_VERSION}U" in LOG_FORMAT_H
    assert f"LOG_BLOCK_SIZE_B    {fmt.LOG_BLOCK_SIZE_B}U" in LOG_FORMAT_H
    # the AMS record has one slot per pack NTC: ai16_pack_ntc_cC[BMS_NTC_PACK_COUNT]
    assert "ai16_pack_ntc_cC[BMS_NTC_PACK_COUNT]" in LOG_FORMAT_H
    assert fmt.LOG_BMS_PACK_NTC_SLOTS == fmt.BMS_PACK_NTC_COUNT
    assert re.search(rf"BMS_NTC_PACK_COUNT\s+{fmt.BMS_PACK_NTC_COUNT}u", BMS_CONFIG_H)


def test_source_ids_match_the_firmware():
    for src in fmt.LogSourceId:
        assert re.search(rf"LOG_SRC_{src.name}\s*=\s*0x{src.value:02X}U", LOG_FORMAT_H), src.name
