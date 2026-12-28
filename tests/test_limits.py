"""limits.py must match the AMS firmware: cell limits (AMS_BmsConfig.h) and the
BMS cell-voltage fault trip (AMS_bms_safety_algorithms.h). The other limits are
the bike dashboard ones (Testing_FK1), pinned here so a change is deliberate."""

import re
from pathlib import Path

import pytest

from AMS_Viewer.limits import LIMITS, limit_for

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "Core/Inc/AMS_BmsConfig.h").is_file())   # AMS_GitHub
BMS = ROOT / "Core/Inc/AMS_BmsConfig.h"
SAFETY = ROOT / "Core/Inc/Algorithms/AMS_bms_safety_algorithms.h"


def _defines(path: Path):
    """Numeric #defines, plus aliases (#define A B) resolved to B's value."""
    text = path.read_text(encoding="utf-8")
    values = {m.group(1): float(m.group(2)) for m in
              re.finditer(r"#define\s+(\w+)\s+\(?(-?\d+)u?\)?", text)}
    aliases = re.findall(r"#define\s+(\w+)\s+([A-Za-z_]\w*)\s*$", text, flags=re.M)
    return values, aliases


@pytest.fixture(scope="module")
def c():
    values, aliases = {}, []
    for path in (BMS, SAFETY):
        v, a = _defines(path)
        values.update(v)
        aliases += a
    for name, target in aliases:
        if target in values:
            values[name] = values[target]
    return values


def _limit(name):
    return next(lim for lim in LIMITS if lim["name"] == name)


def test_cell_voltage_matches_the_ams_firmware(c):
    cell = _limit("cell_voltage")
    assert cell["red_lo"] == c["BMS_CELL_END_OF_DISCHARGE_mV"] / 1000
    assert cell["amber_hi"] == c["BMS_CELL_CHARGE_LIMIT_mV"] / 1000
    assert cell["red_hi"] == c["BMS_CELL_ABS_MAX_mV"] / 1000
    assert cell["trip_lo"] == c["BMS_CELL_UNDERVOLTAGE_mV"] / 1000
    assert cell["trip_hi"] == c["BMS_CELL_OVERVOLTAGE_mV"] / 1000


def test_bike_dashboard_limits_are_pinned():
    assert (_limit("rpm")["amber_hi"], _limit("rpm")["red_hi"]) == (4500, 6000)
    assert (_limit("motor_temp")["amber_hi"], _limit("motor_temp")["red_hi"]) == (89.5, 110.5)
    assert (_limit("heatsink_temp")["amber_hi"], _limit("heatsink_temp")["red_hi"]) == (60.5, 79.5)
    assert (_limit("cell_temp")["amber_hi"], _limit("cell_temp")["red_hi"]) == (40.5, 54.5)
    assert _limit("cell_voltage")["amber_lo"] == 3.00
    pack = _limit("pack_voltage")
    assert (pack["red_lo"], pack["amber_hi"], pack["red_hi"]) == (70.0, 117.6, 126.0)


def test_limit_for_matches_patterns():
    assert limit_for("bms.cell_min_V")["name"] == "cell_voltage"
    assert limit_for("bms.cell_17_V")["name"] == "cell_voltage"
    assert limit_for("bms.ntc_max_C")["name"] == "cell_temp"
    assert limit_for("bms.ntc_10_C")["name"] == "cell_temp"
    assert limit_for("inverter.id_A") is None
