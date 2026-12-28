"""Laps of other sessions that can ride as a ghost next to the open one (animation).

Every session has its own finish line (proposed or set by hand), so their lap
times are not comparable as they are: here all are timed at one line.
"""

import logging
from pathlib import Path
from threading import Lock
from typing import Dict, Iterable, List, Tuple

import numpy as np

from AMS_Viewer.data import load_session, recording_stamp
from AMS_Viewer.lapcompare import cumulative_distance
from AMS_Viewer.laps import Gate, Track, crossings
from AMS_Viewer.stats import normal_laps

log = logging.getLogger(__name__)


def timed_laps(track: Track, gate: Gate) -> List[Dict[str, object]]:
    """Whole laps at that line (cut ones left out), the best one marked."""
    at = crossings(track, gate)
    if len(at) < 2:
        return []
    d = np.interp(at, track.t, cumulative_distance(track))
    laps = normal_laps([{"n": i + 1, "t0": at[i], "t1": at[i + 1], "time_s": at[i + 1] - at[i],
                         "distance_km": (d[i + 1] - d[i]) / 1000} for i in range(len(at) - 1)])
    best = min((lap["time_s"] for lap in laps), default=None)
    return [{"n": lap["n"], "t0": round(lap["t0"], 3), "t1": round(lap["t1"], 3), "time_s": round(lap["time_s"], 3),
             "best": lap["time_s"] == best} for lap in laps]


class Ghosts:
    """Keeps only the GPS track of every session: reading one takes 0.1 to 1 s."""

    def __init__(self) -> None:
        self._tracks: Dict[Tuple[str, int], Track] = {}
        self._lock = Lock()

    def laps(self, gate: Gate, sessions: Iterable[Tuple[str, Path]]) -> List[Dict[str, object]]:
        """Sessions with laps at that line: [{id, laps}]. A place elsewhere never crosses it."""
        out = []
        with self._lock:
            for session_id, folder in sessions:
                key = (session_id, recording_stamp(folder))
                if key not in self._tracks:
                    try:
                        d = load_session(folder)
                    except Exception as exc:                        # one bad recording does not hide the others
                        log.warning("ghosts: %s not read: %s", session_id, exc)
                        continue
                    self._tracks[key] = Track(d.track_t, d.track_lat, d.track_lon, d.track_speed)
                laps = timed_laps(self._tracks[key], gate)
                if laps:
                    out.append({"id": session_id, "laps": laps})
        return out
