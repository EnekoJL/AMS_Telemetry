"""Synthetic recordings (tests/parser/logwriter.py) and an API client."""

import struct
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from AMS_Parser import log_format as fmt
from AMS_Viewer.app import create_app
from logwriter import LogWriter, _can, _header

T0_MS = 1000          # board tick of the first record
FRAME_PERIOD_MS = 20  # one TPDO1..4 burst every 20 ms
SPIKE_FRAME = 100     # rpm spike (6500) at this burst
NO_FIX_GPS = 5        # first GPS rows without fix


def gps_payload(i: int, fix: bool) -> bytes:
    ms_of_day = 36_000_000 + 4_000 + i * 100            # 10:00:04.000 + i * 100 ms
    return fmt.GPS.pack(41_470_000 + i * 10, -4_990_000 + i * 10, 80_000 + i * 100,
                        ms_of_day, 9000, 2026, 1, 1, 1 if fix else 0)


def bms_payload(cell7_mV: int = 3990) -> bytes:
    cells = [3300 + i for i in range(28)]
    cells[6] = cell7_mV
    ntcs = [2512, 2600, fmt.TEMP_ERROR_CC, 2550, 2490] + [fmt.TEMP_ERROR_CC] * 5
    return fmt.BMS.pack(*cells, *ntcs, fmt.TEMP_ERROR_CC, fmt.TEMP_ERROR_CC)


def build_bin(path: Path, bursts: int = 500, gps_fix: bool = True, sim: bool = True) -> Path:
    """`bursts` Sevcon TPDO1..4 bursts (50 Hz), GPS at 10 Hz, BMS / ADC at 4 Hz."""
    w = LogWriter()
    w.add(fmt.LogSourceId.FILE_HEADER, _header(fmt.BUILD_FLAG_SIM_DATA if sim else 0), T0_MS)
    gps_i = bms_i = 0
    for i in range(bursts):
        t = T0_MS + 1 + i * FRAME_PERIOD_MS
        rpm = 6500 if i == SPIKE_FRAME else 3000 + (i % 50) * 10
        w.add(fmt.LogSourceId.CAN_INVERTER, _can(0x181, struct.pack("<hhhh", 0, 160, -16, 3200)), t)
        w.add(fmt.LogSourceId.CAN_INVERTER, _can(0x281, struct.pack("<ihh", rpm, 800, 784)), t + 1)
        # TPDO3: 90 V (1440/16), I rms 120 A, battery current 50 A (800/16), motor 61 degC
        w.add(fmt.LogSourceId.CAN_INVERTER, _can(0x381, struct.pack("<Hhhh", 1440, 120, 800, 61)), t + 2)
        w.add(fmt.LogSourceId.CAN_INVERTER, _can(0x481, struct.pack("<hhhb", 160, 320, 16384, 45)), t + 3)
        if (t - T0_MS) // 100 >= gps_i:
            w.add(fmt.LogSourceId.GPS_RMC, gps_payload(gps_i, gps_fix and gps_i >= NO_FIX_GPS), t + 4)
            gps_i += 1
        if (t - T0_MS) // 250 >= bms_i:
            w.add(fmt.LogSourceId.BMS_SPI, bms_payload(), t + 5)
            adc = fmt.ADC.pack(2780, 0, 0, 0, 3301, 3825, fmt.TEMP_ERROR_CC, fmt.TEMP_ERROR_CC, 13076, 0, 0)
            w.add(fmt.LogSourceId.SENSORS_ADC, adc, t + 6)
            bms_i += 1
    w.add(fmt.LogSourceId.LOGGER_STATS, fmt.LOGGER_STATS.pack(0, 12, 40, 0, 1, 0), T0_MS + bursts * FRAME_PERIOD_MS)
    return w.save(path)


@pytest.fixture
def make_bin(tmp_path):
    def _make(name: str = "20260101_100004.bin", **kwargs) -> Path:
        src = tmp_path / "src"
        src.mkdir(exist_ok=True)
        return build_bin(src / name, **kwargs)
    return _make


@pytest.fixture
def logs_root(tmp_path) -> Path:
    root = tmp_path / "logs"
    root.mkdir()
    return root


@pytest.fixture
def client(logs_root) -> TestClient:
    return TestClient(create_app(logs_root, max_upload_B=1 << 20))
