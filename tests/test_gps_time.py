"""GPS epochs: first arrival kept, placed at the time the epoch was measured."""

import numpy as np
import pytest

from AMS_Viewer.data import build_from_csvs
from AMS_Viewer.gps_time import GPS_LATENCY_S, epoch_rows, utc_ms
from AMS_Viewer.store import Store


def iso(ms_of_day: int, date: str = "2026-12-12") -> str:
    h, rem = divmod(ms_of_day, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{date}T{h:02d}:{m:02d}:{s:02d}.{ms:03d}Z"


def circular_dma_rows(n_epochs: int, delay_s: float = 0.04):
    """What firmware 0.3.0 logs: every 50 ms burst re-logs up to two older
    epochs before the new one, all with the tick of the burst."""
    t, utc = [], []
    for k in range(n_epochs):
        tick = 10.0 + k * 0.05 + delay_s
        for old in range(max(0, k - k % 3), k + 1):       # buffer wraps every 3 sentences
            t.append(tick)
            utc.append(iso(54_317_000 + old * 50))
    return np.array(t), np.array(utc, dtype=object)


def test_utc_ms_parses_and_rejects_undated():
    out = utc_ms(np.array(["2026-12-12T15:05:17.150Z", "0000-00-00T00:00:01.000Z", ""], dtype=object))
    assert out[0] == np.datetime64("2026-12-12T15:05:17.150", "ms").astype(np.int64)
    assert np.isnan(out[1]) and np.isnan(out[2])


def test_repeated_and_older_epochs_dropped_time_is_the_epoch():
    t, utc = circular_dma_rows(60)
    rows, te = epoch_rows(t, utc)
    assert len(t) > 100 and len(rows) == 60                       # one row per epoch
    assert list(utc[rows]) == sorted(set(utc))
    assert np.all(np.diff(te) == pytest.approx(0.05))
    assert te[0] == pytest.approx(t[0] - GPS_LATENCY_S)           # first arrival minus the receiver delay


def test_epoch_written_after_a_newer_one_is_dropped():
    t = np.arange(30) * 0.1
    utc = np.array([iso(1_000 + k * 100) for k in range(30)], dtype=object)
    utc[10] = utc[5]                                              # stale epoch logged late
    rows, _ = epoch_rows(t, utc)
    assert 10 not in rows and len(rows) == 29


def test_clock_drift_and_slow_arrivals():
    n = 2000                                                      # 100 s at 20 Hz
    u_ms = 54_317_000 + np.arange(n) * 50
    delay = np.where(np.arange(n) % 7 == 0, 0.06, 0.0)            # a busy MCU only adds delay
    t = 5.0 + np.arange(n) * 0.05 * (1 + 20e-6) + delay           # MCU clock 20 ppm fast
    rows, te = epoch_rows(t, np.array([iso(int(x)) for x in u_ms], dtype=object))
    expected = 5.0 + np.arange(n) * 0.05 * (1 + 20e-6) - GPS_LATENCY_S
    assert np.max(np.abs(te - expected)) < 0.001                  # slow arrivals don't shift the time


def test_too_few_dated_epochs_keep_raw_rows():
    utc = np.array(["0000-00-00T00:00:01.000Z"] * 50, dtype=object)
    assert epoch_rows(np.arange(50) * 0.1, utc) is None


def test_session_gps_time_is_shifted_by_the_receiver_delay(logs_root, make_bin):
    with open(make_bin(), "rb") as handle:
        sid, _ = Store(logs_root).create("20260101_100004.bin", handle)
    data = build_from_csvs(logs_root / sid)
    gps_t = data.channels["gps.speed_kmh"].t
    assert gps_t[0] == pytest.approx(0.005 - GPS_LATENCY_S, abs=1e-3)   # first GPS row: tick T0 + 5 ms
    assert np.all(np.diff(gps_t) > 0)
