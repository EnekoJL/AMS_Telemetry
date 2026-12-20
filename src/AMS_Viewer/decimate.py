"""Server-side decimation so a 1 h ride (hundreds of thousands of samples per
channel) reaches the browser as ~2 points per pixel.

Min/max buckets (not LTTB): every peak and dip survives, which matters when
the question is "did the cell go below 2.7 V" or "how high did the rpm go".
"""

import math
from typing import Optional, Tuple

import numpy as np


def window(t: np.ndarray, t0: float, t1: float) -> Tuple[int, int]:
    """Index range [i0, i1) covering [t0, t1] plus one sample on each side,
    so the line reaches the plot edges."""
    i0 = max(int(np.searchsorted(t, t0, side="left")) - 1, 0)
    i1 = min(int(np.searchsorted(t, t1, side="right")) + 1, len(t))
    return i0, max(i0, i1)


def insert_gaps(t: np.ndarray, v: np.ndarray, gap_s: float) -> Tuple[np.ndarray, np.ndarray]:
    """A NaN between two samples further apart than gap_s: lost data shows as
    a break in the line, not as a straight segment."""
    if len(t) < 2:
        return t, v
    breaks = np.flatnonzero(np.diff(t) > gap_s)
    if len(breaks) == 0:
        return t, v
    t_gap = (t[breaks] + t[breaks + 1]) / 2.0
    return (np.insert(t, breaks + 1, t_gap),
            np.insert(v.astype(np.float64), breaks + 1, np.nan))


def minmax(t: np.ndarray, v: np.ndarray, t0: float, t1: float, n: int,
           gap_s: float = math.inf) -> Tuple[np.ndarray, np.ndarray, bool]:
    """Samples of [t0, t1] reduced to at most ~2n points (min and max of n
    buckets, in time order). Returns (t, v, raw); raw = nothing was dropped."""
    i0, i1 = window(t, t0, t1)
    tw, vw = t[i0:i1], v[i0:i1].astype(np.float64)
    if len(tw) <= 2 * n:
        tg, vg = insert_gaps(tw, vw, gap_s)
        return tg, vg, True

    k = math.ceil(len(tw) / n)
    buckets = math.ceil(len(tw) / k)
    pad = buckets * k - len(tw)
    vp = np.concatenate([vw, np.full(pad, np.nan)]).reshape(buckets, k)
    tp = np.concatenate([tw, np.full(pad, tw[-1])]).reshape(buckets, k)

    empty = np.all(np.isnan(vp), axis=1)
    i_min = np.argmin(np.where(np.isnan(vp), np.inf, vp), axis=1)
    i_max = np.argmax(np.where(np.isnan(vp), -np.inf, vp), axis=1)
    first = np.minimum(i_min, i_max)
    second = np.maximum(i_min, i_max)
    rows = np.arange(buckets)

    t_out = np.empty(2 * buckets)
    v_out = np.empty(2 * buckets)
    t_out[0::2], v_out[0::2] = tp[rows, first], vp[rows, first]
    t_out[1::2], v_out[1::2] = tp[rows, second], vp[rows, second]
    # An all-NaN bucket keeps one NaN (a gap), not two
    keep = np.ones(2 * buckets, dtype=bool)
    keep[1::2] = ~empty
    v_out[0::2][empty] = np.nan
    t_out, v_out = t_out[keep], v_out[keep]

    tg, vg = insert_gaps(t_out, v_out, max(gap_s, 2.0 * k * _median_dt(tw)))
    return tg, vg, False


def _median_dt(t: np.ndarray) -> float:
    return float(np.median(np.diff(t))) if len(t) > 1 else 0.0


def value_at(t: np.ndarray, v: np.ndarray, at: float, stale_s: float) -> Optional[float]:
    """Last value at or before `at` (held like the dashboard does); None if
    there is none or it is older than stale_s, or it is NaN."""
    i = int(np.searchsorted(t, at, side="right")) - 1
    if i < 0 or at - t[i] > stale_s:
        return None
    value = float(v[i])
    return None if math.isnan(value) else value
