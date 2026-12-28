# AMS_Parser — SD log to CSV

Turns an AMS SD log (`*.bin`, log format v3) into **one CSV per record type**,
ready for Excel, Python or the viewer (which runs it on every upload). It
decodes every record the firmware writes, including the CAN frames of the
Sevcon and the IVT-S. The Testing_FK1 board writes the same format, so its
recordings decode too.

No dependencies beyond Python 3.10+. pytest only for the tests.

## Use

```bash
cd AMS_GitHub/tools/analysis/AMS_Telemetry
python3 parse_log.py -i /path/to/20260101_100000.bin            # CSVs in /path/to/20260101_100000/
python3 parse_log.py -i /path/to/20260101_100000.bin -o out/    # or in out/
```

The summary shows the firmware version, the duration, the records per source,
whether records were **lost on the board** (gaps in `seq`) and the CSV files.
A file recorded with `FEATURE_SIM_DATA_ENABLE 1` prints a big
**SIMULATED DATA** warning (flag in the file header).

## CSV files

Every row starts with `seq` (firmware record counter), `timestamp_ms` (board
tick, ms since boot) and `time_s` (seconds since the first record of the file).
A cell is empty when the firmware sent "no data" (open NTC, sensor not fitted).

| File | Record | Rate (default) | Columns |
|---|---|---|---|
| `file_header.csv` | 0x01 | 1 per file | format, firmware version, `debug_build`, `sim_data` |
| `gps.csv` | 0x30 | every RMC (10 Hz) | UTC, fix, latitude, longitude, km/h, course |
| `adc.csv` | 0x20 | 4 Hz | 12 V battery, VDDA, MCU temperature, suspension, pump, coolant |
| `bms.csv` | 0x40 | 10 Hz (4 Hz in files before 2026-11-28) | pack V, cell min / max / delta / ids, 28 cells (V), 10 pack NTCs + balance + critical (°C); on an FK1 file NTCs 6–10 are empty |
| `can_raw.csv` | 0x10 | every frame | ID, DLC, bytes (hex) |
| `inverter.csv` | 0x10, Sevcon 0x181–0x481 | 200 rows/s | rpm, torque, currents, voltages, motor °C, throttle %, heatsink °C (TPDO4 byte 6, int8, 7-byte frame like the real Gen4; older SIM files with an 8-byte TPDO4 decode bytes 6–7 as int16 1/16 °C, and files before 2026-11-28 have the vehicle speed there) |
| `ivt.csv` | 0x10, IVT-S 0x521/0x525/0x527 | ~61 rows/s | pack current (A), shunt °C, charge (As / Ah), lost frames, error bits |
| `logger_stats.csv` | 0xF0 | after each SD sync | dropped records, worst write / sync ms |

`inverter.csv` and `ivt.csv` hold the **accumulated state after each frame**,
like the firmware: a TPDO4 row still shows the rpm of the last TPDO2. Column
`tpdo` / `result` says which frame produced the row. IVT-S current sign: as
the sensor sends it (the simulation uses negative = discharging).

Suspension 0x21, GPS status 0x31, BMS status 0x41, pump 0x50 and health
0xF1 are decoded too when they appear in the file.

## Keeping it in step with the firmware

`src/AMS_Parser/log_format.py` mirrors `Core/Inc/Algorithms/AMS_log_format.h`.
`tests/parser/test_log_format.py` reads that header and the BMS config of AMS_GitHub
and fails if a size, a source ID or a constant no longer matches: change the
firmware and this decoder together.

```bash
python3 -m pytest -q      # from tools/analysis/AMS_Telemetry (parser and viewer tests)
```

## Files

```text
parse_log.py                CLI wrapper (python3 parse_log.py -i FILE.bin)
src/AMS_Parser/
  log_format.py             wire format (structs, IDs, sentinels)
  reader.py                 4096-B blocks -> records, seq gap audit
  can_decoder.py            Sevcon TPDO1-4 and IVT-S results (mirror of the C parsers)
  decoders.py               one decoder per record -> CSV rows
  convert.py                streams rows into the CSV files
  main.py                   argument parsing and summary
tests/parser/               pytest: layouts vs the C header, synthetic .bin end to end (logwriter.py)
```
