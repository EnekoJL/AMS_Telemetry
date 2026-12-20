"""Builds synthetic AMS SD logs for tests (parser and viewer).

Records packed exactly like the firmware logger does (8-byte header + payload,
4096-byte blocks, zero tail).
"""

from pathlib import Path

from AMS_Parser import log_format as fmt


class LogWriter:
    """Builds a .bin the way AMS_log_buffer.c fills its blocks."""

    def __init__(self) -> None:
        self.blocks = []
        self.block = bytearray()
        self.seq = 0

    def add(self, source: int, payload: bytes, t_ms: int, seq: int = None) -> None:
        record = fmt.HEADER.pack(t_ms, self.seq if seq is None else seq, source, len(payload)) + payload
        if len(self.block) + len(record) > fmt.LOG_BLOCK_SIZE_B:
            self._seal()
        self.block += record
        self.seq = ((self.seq if seq is None else seq) + 1) & 0xFFFF

    def _seal(self) -> None:
        self.blocks.append(bytes(self.block) + bytes(fmt.LOG_BLOCK_SIZE_B - len(self.block)))
        self.block = bytearray()

    def save(self, path: Path) -> Path:
        if self.block:
            self._seal()
        path.write_bytes(b"".join(self.blocks))
        return path


def _header(flags: int = 0) -> bytes:
    return fmt.FILE_HEADER.pack(3, 4, 4096, 0, 1, 0, flags)


def _can(can_id: int, data: bytes) -> bytes:
    return fmt.CAN.pack(can_id, len(data), data.ljust(8, b"\0"))
