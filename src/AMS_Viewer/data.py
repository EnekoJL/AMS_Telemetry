"""Session CSVs -> per-channel numpy arrays (time in s from the file start).

Rules (never show something that was not measured):
- empty CSV cell = NaN (open NTC, sensor not fitted, "no data");
- inverter / IVT-S columns are taken only from the rows of the frame that
  carries them (see channels.split_key), so each sample is a real frame;
- GPS: one row per epoch, at the time it was measured (gps_time.py);
- GPS speed and the track only where fix_valid = 1;
- a channel with no finite value is "not available" (hidden in the UI);
- computed channels (power, |U|, modulation index, ...) come from derived.py,
  the lean angle from motion.py.

The arrays are cached in <session>/.cache/arrays.npz; loaded sessions stay
in a small LRU. After loading nothing is mutated, so reads need no lock.
"""

import csv
import threading
import uuid
import zipfile
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from AMS_Viewer import channels as ch
from AMS_Viewer import derived, gps_time, motion
from AMS_Viewer.laps import Track

CACHE_NAME = ".cache/arrays.npz"
CACHE_VERSION = 7   # bump when the channel rules change (old caches are rebuilt)
CHUNK_ROWS = 100_000
TRACK_ID = "_track"


@dataclass
class Channel:
    id: str
    table: str
    column: str
    t: np.ndarray        # float64 s, increasing
    v: np.ndarray        # float32, NaN = no data
    gap_s: float

    @property
    def available(self) -> bool:
        return bool(np.isfinite(self.v).any())


@dataclass
class SessionData:
    channels: Dict[str, Channel]
    track_t: np.ndarray
    track_lat: np.ndarray
    track_lon: np.ndarray
    track_speed: np.ndarray
    duration_s: float


# ---- CSV -> columns -----------------------------------------------------------

def _to_numbers(values: List[str]) -> Optional[np.ndarray]:
    """Text column -> float64 (empty = NaN, "0x.." = hex int); None if not numeric."""
    arr = np.array(values, dtype=object)
    empty = arr == ""
    try:
        out = np.where(empty, "nan", arr).astype(np.float64)
        return out
    except ValueError:
        pass
    try:
        return np.array([np.nan if s == "" else float(int(s, 16)) for s in values], dtype=np.float64)
    except ValueError:
        return None


def read_table(path: Path) -> Dict[str, np.ndarray]:
    """CSV -> {column: array}. Numeric columns as float64; tpdo / result kept
    (result as text array) for the frame split, utc_iso (text) for the GPS
    epoch times; other text columns dropped."""
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if not header:
            return {}
        parts: Dict[str, list] = {name: [] for name in header}
        keep_text = {"result", "utc_iso"}
        dropped = set()
        while True:
            chunk = [row for _, row in zip(range(CHUNK_ROWS), reader)]
            if not chunk:
                break
            for i, name in enumerate(header):
                if name in dropped:
                    continue
                values = [row[i] if i < len(row) else "" for row in chunk]
                if name in keep_text:
                    parts[name].append(np.array(values, dtype=object))
                    continue
                numbers = _to_numbers(values)
                if numbers is None:
                    dropped.add(name)
                    parts[name] = []
                    continue
                parts[name].append(numbers)
    return {name: np.concatenate(chunks) for name, chunks in parts.items()
            if name not in dropped and chunks}


def _gap_s(t: np.ndarray) -> float:
    if len(t) < 2:
        return 0.5
    return max(10.0 * float(np.median(np.diff(t))), 0.5)


def _channel(table: str, column: str, t: np.ndarray, v: np.ndarray) -> Channel:
    return Channel(f"{table}.{column}", table, column, t, v.astype(np.float32), _gap_s(t))


def build_from_csvs(session_dir: Path) -> SessionData:
    channels: Dict[str, Channel] = {}
    track = (np.empty(0), np.empty(0), np.empty(0), np.empty(0))
    duration = 0.0
    for csv_path in sorted(session_dir.glob("*.csv")):
        table = csv_path.stem
        if table in ch.SKIP_TABLES or table.lower().startswith("racebox_"):      # the uploaded file itself
            continue
        cols = read_table(csv_path)
        t = cols.get("time_s")
        if t is None or len(t) == 0:
            continue
        duration = max(duration, float(t[-1]))

        if table == "gps" and "utc_iso" in cols:
            epochs = gps_time.epoch_rows(t, cols["utc_iso"])
            if epochs is not None:
                rows, t = epochs
                cols = {name: values[rows] for name, values in cols.items()}

        if table == "gps" and "fix_valid" in cols:
            fix = cols["fix_valid"] == 1
            for name in ("speed_kmh", "course_deg"):
                if name in cols:
                    cols[name] = np.where(fix, cols[name], np.nan)
            if {"latitude", "longitude", "speed_kmh"} <= cols.keys():
                track = (t[fix], cols["latitude"][fix], cols["longitude"][fix], cols["speed_kmh"][fix])

        for column, values in cols.items():
            if not ch.is_channel_column(table, column) or values.dtype == object:
                continue
            key = ch.split_key(table, column)
            if key is None:
                channels[f"{table}.{column}"] = _channel(table, column, t, values)
                continue
            selector = cols.get(key[0])
            rows = (selector == key[1]) if selector is not None else np.ones(len(t), dtype=bool)
            channels[f"{table}.{column}"] = _channel(table, column, t[rows], values[rows])

        if table == "inverter":
            for column, (dt, dv) in derived.inverter_channels(cols, t).items():
                channels[f"{table}.{column}"] = _channel(table, column, dt, dv)
    ride = motion.compute(Track(*track))
    if len(ride.t):
        channels["gps.lean_deg"] = _channel("gps", "lean_deg", ride.t, ride.lean_deg)
    return SessionData(channels, *track, duration_s=duration)


# ---- npz cache -------------------------------------------------------------------

def _save_cache(path: Path, data: SessionData) -> None:
    arrays = {"__version": np.array(CACHE_VERSION), "__duration": np.array(data.duration_s)}
    for cid, c in data.channels.items():
        arrays[f"{cid}__t"] = c.t
        arrays[f"{cid}__v"] = c.v
    arrays[f"{TRACK_ID}__t"] = data.track_t
    arrays[f"{TRACK_ID}__lat"] = data.track_lat
    arrays[f"{TRACK_ID}__lon"] = data.track_lon
    arrays[f"{TRACK_ID}__speed"] = data.track_speed
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_name(f"arrays.{uuid.uuid4().hex}.tmp.npz")      # two requests can be writing it
    try:
        np.savez(tmp, **arrays)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _load_cache(path: Path) -> Optional[SessionData]:
    try:
        with np.load(path) as npz:
            if int(npz["__version"]) != CACHE_VERSION:
                return None
            arrays = {k: npz[k] for k in npz.files}
    except (OSError, KeyError, ValueError, EOFError, zipfile.BadZipFile):      # cut short: built again
        return None
    channels = {}
    for key in arrays:
        if key.endswith("__t") and not key.startswith(TRACK_ID):
            cid = key[:-3]
            table, column = cid.split(".", 1)
            t = arrays[key]
            channels[cid] = Channel(cid, table, column, t, arrays[f"{cid}__v"], _gap_s(t))
    return SessionData(channels, arrays[f"{TRACK_ID}__t"], arrays[f"{TRACK_ID}__lat"],
                       arrays[f"{TRACK_ID}__lon"], arrays[f"{TRACK_ID}__speed"],
                       float(arrays["__duration"]))


def load_session(session_dir: Path) -> SessionData:
    """From the npz cache if present and valid, else from the CSVs (and cache it)."""
    cache = session_dir / CACHE_NAME
    if cache.is_file():
        data = _load_cache(cache)
        if data is not None:
            return data
    data = build_from_csvs(session_dir)
    try:
        _save_cache(cache, data)
    except OSError:
        pass   # read-only folder: still usable, just slower next time
    return data


def recording_stamp(session_dir: Path) -> int:
    """Changes when another recording takes the same folder name (summary.txt is written once, on import)."""
    try:
        return (session_dir / "summary.txt").stat().st_mtime_ns
    except OSError:
        return 0


class SessionCache:
    """LRU of loaded sessions (one load at a time per session)."""

    def __init__(self, size: int = 3) -> None:
        self._size = size
        self._items: "OrderedDict[Tuple[str, int], SessionData]" = OrderedDict()
        self._lock = threading.Lock()
        self._load_locks: Dict[Tuple[str, int], threading.Lock] = {}

    def get(self, session_id: str, session_dir: Path) -> SessionData:
        key = (session_id, recording_stamp(session_dir))
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
            load_lock = self._load_locks.setdefault(key, threading.Lock())
        with load_lock:
            with self._lock:
                if key in self._items:
                    return self._items[key]
            data = load_session(session_dir)
            with self._lock:
                self._items[key] = data
                while len(self._items) > self._size:
                    self._items.popitem(last=False)
            return data
