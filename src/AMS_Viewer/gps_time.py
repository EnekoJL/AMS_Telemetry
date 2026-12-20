"""GPS rows -> one row per epoch, placed at the time the epoch was measured.

Two things make the raw gps.csv time (= MCU tick when the RMC was parsed) late:

- firmware up to the 2026-12-12 ride: the USART6 RX DMA ran in circular mode while the code
  re-read the buffer from its start at every idle line, so each burst re-logged
  the 1-2 previous RMC sentences with the tick of *now* (rows x2.7, older epochs
  written after newer ones, ~26 % of the epochs lost when the buffer wrapped);
- the receiver (NEO-M9N) hands over an epoch ~0.13 s after it was measured:
  speed vs motor rpm, 5 sessions of 2026-12-10 / 12, 110-140 ms.

Kept: the first arrival of each epoch (later copies and older epochs dropped).
Time: the epoch's UTC mapped onto the MCU clock. First arrivals travel with a
steady delay (95 % within 6 ms of the fastest), so the fastest ones give the
clock offset (a line, for the tiny drift between the two clocks); then the
receiver delay GPS_LATENCY_S is taken off.
"""

from typing import Optional, Tuple

import numpy as np

GPS_LATENCY_S = 0.13          # receiver delay, measured against motor rpm (2026-12-13)
ENVELOPE_S = 0.010            # "fastest arrivals" = within 10 ms of the 5th percentile
MIN_EPOCHS = 20               # fewer epochs with a date: keep the raw rows
MIN_FIT_SPAN_S = 60.0         # shorter recordings: constant offset, no drift line


def utc_ms(text: np.ndarray) -> np.ndarray:
    """"2026-12-12T15:05:17.150Z" -> ms since 1970, exact in float64 (NaN: empty,
    no date yet)."""
    out = np.full(len(text), np.nan)
    for i, s in enumerate(text):
        if len(s) < 20 or s[:4] < "2000":
            continue
        try:
            out[i] = float(np.datetime64(s.rstrip("Z"), "ms").astype(np.int64))
        except ValueError:
            pass
    return out


def epoch_rows(t: np.ndarray, utc_text: np.ndarray) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """(row indices to keep, their epoch time on the session clock in s), or
    None when the rows carry too few dated epochs (the raw rows are kept)."""
    utc = utc_ms(utc_text)
    filled = np.where(np.isfinite(utc), utc, -np.inf)
    newest_before = np.concatenate(([-np.inf], np.maximum.accumulate(filled)[:-1]))
    keep = np.flatnonzero(np.isfinite(utc) & (filled > newest_before))
    if len(keep) < MIN_EPOCHS:
        return None
    u = (utc[keep] - utc[keep[0]]) / 1000.0     # s from the first epoch
    offset = t[keep] - u
    fastest = offset <= np.percentile(offset, 5) + ENVELOPE_S
    if u[-1] >= MIN_FIT_SPAN_S and fastest.sum() >= MIN_EPOCHS:
        slope, intercept = np.polyfit(u[fastest], offset[fastest], 1)
    else:
        slope, intercept = 0.0, float(np.median(offset[fastest]))
    return keep, u * (1.0 + slope) + intercept - GPS_LATENCY_S
