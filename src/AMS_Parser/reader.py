"""Streams the records of one SD log file, block by block (O(1) RAM).

File layout (AMS_log_format.h): a sequence of LOG_BLOCK_SIZE_B blocks, each
with back-to-back records (8-byte header + payload). The rest of a block is
zero: a PAD source id, or less than a header left, means "next block".
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Tuple

from AMS_Parser.log_format import HEADER, HEADER_SIZE_B, LOG_BLOCK_SIZE_B, LogSourceId


@dataclass(frozen=True)
class Record:
    timestamp_ms: int
    seq: int
    source_id: int
    payload: bytes


@dataclass
class ReadAudit:
    """What the reader saw, for the summary."""
    file_size_B: int = 0
    blocks: int = 0
    records: int = 0
    counts: Dict[int, int] = field(default_factory=dict)
    seq_gaps: List[Tuple[int, int]] = field(default_factory=list)   # (last seq, next seq): records lost on the board
    lost_records: int = 0
    truncated: int = 0                                              # header announcing more bytes than the block has


def read_records(path: Path, audit: ReadAudit) -> Iterator[Record]:
    """Yields every record in file order and fills audit."""
    last_seq = None
    with open(path, "rb") as f:
        while True:
            block = f.read(LOG_BLOCK_SIZE_B)
            if not block:
                break
            audit.file_size_B += len(block)
            audit.blocks += 1
            offset = 0
            while offset + HEADER_SIZE_B <= len(block):
                timestamp_ms, seq, source_id, payload_len = HEADER.unpack_from(block, offset)
                if source_id == LogSourceId.PAD:
                    break
                offset += HEADER_SIZE_B
                if offset + payload_len > len(block):
                    audit.truncated += 1
                    break
                payload = block[offset:offset + payload_len]
                offset += payload_len

                # The seq counter is also consumed by records dropped on the board: a gap = data loss
                if last_seq is not None:
                    expected = (last_seq + 1) & 0xFFFF
                    if seq != expected:
                        audit.seq_gaps.append((last_seq, seq))
                        audit.lost_records += (seq - expected) & 0xFFFF
                last_seq = seq
                audit.records += 1
                audit.counts[source_id] = audit.counts.get(source_id, 0) + 1
                yield Record(timestamp_ms, seq, source_id, payload)
