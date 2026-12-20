"""Full-throttle pulls and their signals against rpm (the "Contra rpm" view).

A pull is a stretch with the throttle at or above PULL_THROTTLE_PCT for at
least PULL_MIN_S while the rpm climb by at least PULL_MIN_RISE_RPM. Only the
rising part counts: from the start of the stretch to its highest rpm.

The Sevcon sends each signal in a different TPDO, so every channel is first
put on the rpm samples (TPDO2 rows) by linear interpolation. A sample with no
real value within MAX_HOLD_S stays NaN: a gap, never an invented value. The
samples of a pull are then averaged in RPM_STEP bins, so pulls from different
sessions (L40, L60, L80 ...) share the same x axis and overlay.

nm_per_A (torque actual / Is per bin) is the figure that decides the Ls: the
setting that gives most Nm per ampere without oscillating wins.
"""

from typing import Dict, List, Optional

import numpy as np

from AMS_Viewer.data import Channel, SessionData

RPM_ID = "inverter.rpm"
THROTTLE_ID = "inverter.throttle_pct"
VBAT_ID = "inverter.battery_voltage_V"

PULL_THROTTLE_PCT = 90.0
PULL_MIN_S = 1.0
PULL_MIN_RISE_RPM = 1000.0
RPM_STEP = 50.0
MAX_HOLD_S = 0.1     # TPDOs come every 20 ms; farther than this = no data

SIGNALS = (
    "inverter.torque_actual_Nm", "inverter.torque_demand_Nm",
    "inverter.id_A", "inverter.target_id_A", "inverter.iq_A", "inverter.target_iq_A",
    "inverter.is_A", "inverter.mod_index_pct", "inverter.lq_app_uH",
    VBAT_ID,
)
NM_PER_A = "nm_per_A"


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


def find_pulls(data: SessionData) -> List[dict]:
    rpm_c = data.channels.get(RPM_ID)
    if rpm_c is None or len(rpm_c.t) < 2:
        return []
    t = rpm_c.t
    rpm = rpm_c.v.astype(np.float64)
    throttle = on_grid(data.channels.get(THROTTLE_ID), t)
    grid = {cid: on_grid(data.channels.get(cid), t) for cid in SIGNALS}

    pulls = []
    for a, b in _runs(np.nan_to_num(throttle, nan=0.0) >= PULL_THROTTLE_PCT):
        if t[b - 1] - t[a] < PULL_MIN_S:
            continue
        seg = rpm[a:b]
        if not np.isfinite(seg).any():
            continue
        top = a + int(np.nanargmax(seg))
        start_rpm = float(np.nanmin(rpm[a:top + 1]))
        rise = float(rpm[top]) - start_rpm
        if rise < PULL_MIN_RISE_RPM:
            continue
        pulls.append(_pull(len(pulls) + 1, t, rpm, grid, a, top + 1))
    return pulls


def _pull(n: int, t: np.ndarray, rpm: np.ndarray, grid: Dict[str, np.ndarray], a: int, b: int) -> dict:
    r = rpm[a:b]
    ok = np.isfinite(r)
    bins = np.floor(r[ok] / RPM_STEP) * RPM_STEP
    keys = np.unique(bins)
    series = {}
    for cid, values in grid.items():
        v = values[a:b][ok]
        series[cid] = [_bin_mean(v, bins, k) for k in keys]
    torque = np.array(series["inverter.torque_actual_Nm"], dtype=float)
    stator = np.array(series["inverter.is_A"], dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(stator > 1.0, torque / stator, np.nan)
    series[NM_PER_A] = ratio.tolist()
    vbat = grid[VBAT_ID][a:b]
    first = vbat[np.isfinite(vbat)]
    return {
        "n": n,
        "t0": float(t[a]), "t1": float(t[b - 1]),
        "rpm_start": float(np.nanmin(r)), "rpm_max": float(np.nanmax(r)),
        "vbat_start": float(first[0]) if len(first) else None,
        "vbat_min": float(np.nanmin(vbat)) if len(first) else None,
        "rpm": keys.tolist(),
        "series": series,
    }


def _bin_mean(v: np.ndarray, bins: np.ndarray, key: float) -> float:
    sel = v[bins == key]
    sel = sel[np.isfinite(sel)]
    return float(sel.mean()) if len(sel) else float("nan")
