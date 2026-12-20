"""Channels computed from the Sevcon frames (none of them is sent by the Sevcon).

The inverter CSV holds the accumulated state after every CAN frame, so a row
of one TPDO also carries the latest values of the other TPDOs of the same
SYNC burst (TPDO1..3 arrive a few ms before TPDO4). Each derived channel is
built on the rows of the TPDO that carries its fastest-changing input, and a
missing input gives NaN (a gap), never an invented value.

Units (checked on the 2026-12-10 17:47 run with the real Gen4): Id, Iq, Ud,
Uq are phase RMS. psi from Uq at no load = 0.01665 Wb and
3 * 5 * psi * 402 A = 100 Nm, the torque the Sevcon reported.

- power_kW: battery V x battery current (TPDO3 rows).
- charge_used_Ah / energy_used_kWh: battery charge and energy taken since the
  start of the recording, the running trapezoid integral of the battery
  current and of power_kW (TPDO3 rows; net: regen counts down). A gap (lost
  frames) adds nothing instead of being bridged, like stats.py.
- is_A: stator current magnitude sqrt(Id^2 + Iq^2) (TPDO1 rows).
- is_target_A: the same for the targets, sqrt(Id target^2 + Iq target^2)
  (TPDO1 rows).
- u_mag_V: stator voltage magnitude sqrt(Ud^2 + Uq^2) (TPDO4 rows).
- u_max_V: the most phase RMS voltage the inverter can make from the battery
  with space vector modulation, Vbat / sqrt(6) (TPDO4 rows).
- mod_index_pct: u_mag / u_max in %. About 95-100 % and flat = voltage
  limited, the Sevcon is in field weakening (TPDO4 rows).
- lq_app_uH: apparent q inductance -Ud / (we * Iq), we = pole pairs * rpm *
  2 pi / 60, Rs * Id neglected (TPDO4 rows). Only where |Iq| and rpm are high
  enough for the ratio to mean something; elsewhere NaN.
"""

import math
from typing import Dict, Tuple

import numpy as np

POLE_PAIRS = 5
SQRT6 = math.sqrt(6.0)
LQ_MIN_IQ_A = 50.0     # below this |Iq| the Ud / Iq ratio is noise
LQ_MIN_RPM = 500.0     # below this speed we * Iq is too small

Series = Tuple[np.ndarray, np.ndarray]   # (t, v)
MIN_GAP_S = 0.5        # samples farther apart than this (and 10 x the usual step) are a gap


def running_integral(t: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Running trapezoid integral of v over t (unit x s), 0 at the first sample;
    a gap or a NaN neighbour adds nothing."""
    if len(t) < 2:
        return np.zeros(len(t))
    dt = np.diff(t)
    gap = max(10.0 * float(np.median(dt)), MIN_GAP_S)
    step = 0.5 * (v[:-1] + v[1:]) * dt
    ok = (dt <= gap) & np.isfinite(step)
    return np.concatenate(([0.0], np.cumsum(np.where(ok, step, 0.0))))


def _rows(cols: Dict[str, np.ndarray], tpdo: int) -> np.ndarray:
    return cols["tpdo"] == tpdo


def inverter_channels(cols: Dict[str, np.ndarray], t: np.ndarray) -> Dict[str, Series]:
    """{column name: (t, v)} of the derived inverter channels the CSV allows."""
    out: Dict[str, Series] = {}
    if "tpdo" not in cols:
        return out
    have = cols.keys()

    if {"battery_voltage_V", "inverter_battery_current_A"} <= have:
        r = _rows(cols, 3)
        power = cols["battery_voltage_V"][r] * cols["inverter_battery_current_A"][r] / 1000.0
        out["power_kW"] = (t[r], power)
        out["charge_used_Ah"] = (t[r], running_integral(t[r], cols["inverter_battery_current_A"][r]) / 3600.0)
        out["energy_used_kWh"] = (t[r], running_integral(t[r], power) / 3600.0)

    if {"id_A", "iq_A"} <= have:
        r = _rows(cols, 1)
        out["is_A"] = (t[r], np.hypot(cols["id_A"][r], cols["iq_A"][r]))

    if {"target_id_A", "target_iq_A"} <= have:
        r = _rows(cols, 1)
        out["is_target_A"] = (t[r], np.hypot(cols["target_id_A"][r], cols["target_iq_A"][r]))

    if {"ud_V", "uq_V"} <= have:
        r = _rows(cols, 4)
        ud, uq = cols["ud_V"][r], cols["uq_V"][r]
        u_mag = np.hypot(ud, uq)
        out["u_mag_V"] = (t[r], u_mag)

        if "battery_voltage_V" in have:
            vbat = cols["battery_voltage_V"][r]
            u_max = np.where(vbat > 0, vbat / SQRT6, np.nan)
            out["u_max_V"] = (t[r], u_max)
            with np.errstate(invalid="ignore", divide="ignore"):
                out["mod_index_pct"] = (t[r], 100.0 * u_mag / u_max)

        if {"iq_A", "rpm"} <= have:
            iq, rpm = cols["iq_A"][r], cols["rpm"][r]
            we = POLE_PAIRS * rpm * 2.0 * math.pi / 60.0
            valid = (np.abs(iq) >= LQ_MIN_IQ_A) & (np.abs(rpm) >= LQ_MIN_RPM)
            with np.errstate(invalid="ignore", divide="ignore"):
                lq = np.where(valid, -ud / (we * iq) * 1e6, np.nan)
            out["lq_app_uH"] = (t[r], lq)
    return out
