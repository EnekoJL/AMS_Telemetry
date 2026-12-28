"""RaceBox CSV export -> the tables of a session (gps.csv, racebox.csv).

The RaceBox is a stand-alone GPS (25 Hz) + IMU box: no inverter, no battery.
Its rows carry the time of the measurement, so unlike the AMS recordings no
receiver delay is taken off (gps_time.py): gps.csv is written without utc_iso.

LeanAngle: + = right, as in motion.py. Checked on the two MotorLand sessions of
October 2025: its derivative is the roll rate of the box (GyroY, slope 1.00) and it
follows the GPS estimate (correlation 0.999). GForceX, GyroX and GyroZ are not
shown: GForceX does not follow the acceleration of the bike, so what it measures is
not known. They stay in the original file.
"""

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from AMS_Viewer.laps import AUTO_MIN_SPEED_KMH, Track

NEEDED = ("Time", "Latitude", "Longitude", "Speed")
EXTRA = {"LeanAngle": "lean_deg", "Altitude": "altitude_m", "GForceZ": "g_vertical", "GyroY": "roll_rate_dps"}
MAX_BAD_SHARE = 0.05


@dataclass
class RaceBoxResult:
    start: datetime                      # UTC, naive as in store.py
    duration_s: float
    rows: int
    skipped: int                         # unreadable or out of order
    rows_per_table: Dict[str, int]
    gate: Optional[Dict[str, object]]    # finish line of the box, None if it counted no lap


def _number(row: Dict[str, str], key: str) -> float:
    try:
        return float(row.get(key) or "nan")
    except ValueError:
        return float("nan")


def _read(path: Path) -> tuple:
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        names = reader.fieldnames or []
        if not set(NEEDED) <= set(names):
            raise ValueError("no es un CSV de RaceBox (faltan las columnas " + ", ".join(k for k in NEEDED if k not in names) + ")")
        columns = [k for k in ("Latitude", "Longitude", "Speed", "Lap", *EXTRA) if k in names]
        times: List[datetime] = []
        values: List[List[float]] = []
        skipped = 0
        for row in reader:
            try:
                at = datetime.fromisoformat((row["Time"] or "").replace("Z", "+00:00"))
            except ValueError:
                skipped += 1
                continue
            at = (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
            v = [_number(row, k) for k in columns]
            position_ok = np.isfinite(v[:3]).all() and abs(v[0]) <= 90 and abs(v[1]) <= 180
            if not position_ok or (times and at <= times[-1]):
                skipped += 1
                continue
            times.append(at)
            values.append(v)
    return times, dict(zip(columns, np.array(values, float).T)) if values else {}, skipped


def _finish_line(t: np.ndarray, cols: Dict[str, np.ndarray]) -> Optional[Dict[str, object]]:
    """Where the box started its first lap at speed."""
    if "Lap" not in cols:
        return None
    lap = cols["Lap"]
    track = Track(t, cols["Latitude"], cols["Longitude"], cols["Speed"])
    for i in np.flatnonzero(lap[1:] > lap[:-1]) + 1:
        if track.speed[i] >= AUTO_MIN_SPEED_KMH:
            return track.gate_at(int(i), "racebox").to_dict()
    return None


def _write(path: Path, t: np.ndarray, cols: Dict[str, np.ndarray]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle, lineterminator="\n")
        out.writerow(["time_s", *cols])
        for i, at in enumerate(t):
            out.writerow([f"{at:.3f}", *("" if np.isnan(v[i]) else repr(float(v[i])) for v in cols.values())])


def convert(path: Path, out_dir: Path) -> RaceBoxResult:
    """Writes the tables in out_dir. ValueError if it is not a RaceBox export."""
    times, cols, skipped = _read(path)
    if len(times) < 10 or skipped > MAX_BAD_SHARE * (len(times) + skipped):
        raise ValueError("el CSV de RaceBox no tiene posiciones suficientes")
    t = np.array([(at - times[0]).total_seconds() for at in times])
    _write(out_dir / "gps.csv", t, {"fix_valid": np.ones(len(t)), "latitude": cols["Latitude"],
                                    "longitude": cols["Longitude"], "speed_kmh": cols["Speed"]})
    tables = {"gps": len(t)}
    extra = {name: cols[k] for k, name in EXTRA.items() if k in cols}
    if extra:
        _write(out_dir / "racebox.csv", t, extra)
        tables["racebox"] = len(t)
    return RaceBoxResult(times[0].replace(tzinfo=None), float(t[-1]), len(t), skipped, tables, _finish_line(t, cols))
