"""BIN -> CSV: one CSV per table, written while the file is read (O(1) RAM).

Every row starts with the same time columns:
  seq           record counter of the firmware (a gap = records lost on the board)
  timestamp_ms  RTOS tick when the record was produced (ms since the board booted)
  time_s        seconds since the first record of the file (for plots)
"""

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, TextIO

from AMS_Parser.decoders import default_decoders, table_columns
from AMS_Parser.reader import ReadAudit, read_records

TIME_COLUMNS = ["seq", "timestamp_ms", "time_s"]


@dataclass
class ConvertResult:
    audit: ReadAudit
    file_header: Optional[Dict[str, object]] = None
    rows_per_table: Dict[str, int] = field(default_factory=dict)
    decode_errors: int = 0
    unknown_sources: Dict[int, int] = field(default_factory=dict)
    first_ms: Optional[int] = None
    last_ms: Optional[int] = None
    csv_files: List[Path] = field(default_factory=list)

    @property
    def sim_data(self) -> bool:
        return bool(self.file_header and self.file_header.get("sim_data"))

    @property
    def duration_s(self) -> float:
        if self.first_ms is None or self.last_ms is None:
            return 0.0
        return (self.last_ms - self.first_ms) / 1000.0


class _CsvTables:
    """Opens a table's CSV on its first row, so empty tables leave no file."""

    def __init__(self, out_dir: Path) -> None:
        self._out_dir = out_dir
        self._columns = table_columns()
        self._files: Dict[str, TextIO] = {}
        self._writers: Dict[str, csv.DictWriter] = {}
        self.paths: List[Path] = []

    def write(self, table: str, row: Dict[str, object]) -> None:
        writer = self._writers.get(table)
        if writer is None:
            path = self._out_dir / f"{table}.csv"
            handle = open(path, "w", newline="", encoding="utf-8")
            writer = csv.DictWriter(handle, fieldnames=TIME_COLUMNS + self._columns[table], extrasaction="ignore")
            writer.writeheader()
            self._files[table] = handle
            self._writers[table] = writer
            self.paths.append(path)
        writer.writerow(row)

    def close(self) -> None:
        for handle in self._files.values():
            handle.close()


def convert(bin_path: Path, out_dir: Path) -> ConvertResult:
    """Decodes bin_path into out_dir/<table>.csv. Raises FileNotFoundError."""
    if not bin_path.is_file():
        raise FileNotFoundError(f"log file not found: {bin_path}")
    out_dir.mkdir(parents=True, exist_ok=True)

    result = ConvertResult(audit=ReadAudit())
    decoders = default_decoders()
    tables = _CsvTables(out_dir)
    try:
        for rec in read_records(bin_path, result.audit):
            if result.first_ms is None:
                result.first_ms = rec.timestamp_ms
            result.last_ms = rec.timestamp_ms
            decoder = decoders.get(rec.source_id)
            if decoder is None:
                result.unknown_sources[rec.source_id] = result.unknown_sources.get(rec.source_id, 0) + 1
                continue
            try:
                rows = list(decoder.rows(rec))
            except (ValueError, IndexError):
                result.decode_errors += 1   # one bad record never stops the file
                continue
            time_cols = {"seq": rec.seq, "timestamp_ms": rec.timestamp_ms,
                         "time_s": f"{(rec.timestamp_ms - result.first_ms) / 1000.0:.3f}"}
            for row in rows:
                table = str(row.pop("_table", decoder.table))
                if table == "file_header" and result.file_header is None:
                    result.file_header = dict(row)
                tables.write(table, {**time_cols, **row})
                result.rows_per_table[table] = result.rows_per_table.get(table, 0) + 1
    finally:
        tables.close()
    result.csv_files = tables.paths
    return result
