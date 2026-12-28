"""Full-throttle pulls of a recording (the "Pasadas" column of the sessions table).

A pull is a stretch with the throttle at or above PULL_THROTTLE_PCT for at
least PULL_MIN_S while the rpm climb by at least PULL_MIN_RISE_RPM.

The Sevcon sends each signal in a different TPDO, so the throttle is first put
on the rpm samples (on_grid, also used by lapcompare.py). A sample with no
real value within MAX_HOLD_S stays NaN: a gap, never an invented value.
"""

from typing import List, Optional

import numpy as np

from AMS_Viewer.data import Channel, SessionData

RPM_ID = "inverter.rpm"
THROTTLE_ID = "inverter.throttle_pct"

PULL_THROTTLE_PCT = 90.0
PULL_MIN_S = 1.0
PULL_MIN_RISE_RPM = 1000.0
MAX_HOLD_S = 0.1     # TPDOs come every 20 ms; farther than this = no data


def on_grid(c: Optional[Channel], t: np.ndarray, max_hold_s: float = MAX_HOLD_S) -> np.ndarray:
    """Channel values at times t (linear interpolation), NaN where the nearest
    real sample is farther than max_hold_s or the channel is missing."""
    out = np.full(len(t), np.nan)
    if c is None or not len(c.t):
        return out
    ok = np.isfinite(c.v)
    ct, cv = c.t[ok], c.v[ok].astype(np.float64)
    if not len(ct):
        return out
    out = np.interp(t, ct, cv)
    i = np.searchsorted(ct, t)
    last = len(ct) - 1
    before = ct[np.clip(i - 1, 0, last)]
    after = ct[np.clip(i, 0, last)]
    nearest = np.minimum(np.abs(t - before), np.abs(after - t))
    out[nearest > max_hold_s] = np.nan
    return out


def _runs(mask: np.ndarray) -> List[tuple]:
    """[(start, end)) index ranges where mask is True."""
    edges = np.diff(np.concatenate(([0], mask.astype(np.int8), [0])))
    return list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)))


def count_pulls(data: SessionData) -> int:
    rpm_c = data.channels.get(RPM_ID)
    if rpm_c is None or len(rpm_c.t) < 2:
        return 0
    t = rpm_c.t
    rpm = rpm_c.v.astype(np.float64)
    throttle = on_grid(data.channels.get(THROTTLE_ID), t)

    n = 0
    for a, b in _runs(np.nan_to_num(throttle, nan=0.0) >= PULL_THROTTLE_PCT):
        if t[b - 1] - t[a] < PULL_MIN_S:
            continue
        seg = rpm[a:b]
        if not np.isfinite(seg).any():
            continue
        top = int(np.nanargmax(seg))
        if float(seg[top] - np.nanmin(seg[:top + 1])) >= PULL_MIN_RISE_RPM:
            n += 1
    return n
