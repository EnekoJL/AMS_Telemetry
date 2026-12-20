"""CLI: python3 main.py -i 20260101_100000.bin [-o out_dir]"""

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from AMS_Parser.convert import ConvertResult, convert
from AMS_Parser.log_format import LOG_FORMAT_VERSION, LogSourceId


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ams-bin2csv",
        description="AMS SD log (*.bin, format v3) -> one CSV per record type",
    )
    parser.add_argument("-i", "--input", type=Path, required=True, help="SD log file (*.bin)")
    parser.add_argument("-o", "--output-dir", type=Path, default=None,
                        help="where the CSV files go (default: a folder named like the .bin, next to it)")
    return parser


def format_summary(result: ConvertResult, bin_path: Path) -> str:
    a = result.audit
    lines = ["=" * 72, " AMS SD LOG -> CSV", "=" * 72]
    lines.append(f" File:          {bin_path} ({a.file_size_B:,} B, {a.blocks} blocks)")
    hdr = result.file_header
    if hdr:
        lines.append(f" Format:        v{hdr['format_version']}   firmware {hdr['fw_version']}"
                     f"{'   DEBUG build' if hdr['debug_build'] else ''}")
        if hdr["format_version"] != LOG_FORMAT_VERSION:
            lines.append(f" WARNING:       this decoder knows format v{LOG_FORMAT_VERSION}: check the columns")
    else:
        lines.append(" WARNING:       no file header record (first block missing?)")
    if result.sim_data:
        lines.append(" " + "!" * 70)
        lines.append(" !!  SIMULATED DATA (FEATURE_SIM_DATA_ENABLE): nothing here was measured  !!")
        lines.append(" " + "!" * 70)
    lines.append(f" Duration:      {result.duration_s:.1f} s  ({a.records:,} records)")
    lines.append("-" * 72)
    lines.append(" Records by source:")
    for src, count in sorted(a.counts.items()):
        lines.append(f"   0x{src:02X} {LogSourceId.name_of(src):<14} {count:>10,}")
    lines.append("-" * 72)
    if a.seq_gaps:
        lines.append(f" Integrity:     {a.lost_records:,} records LOST on the board ({len(a.seq_gaps)} gaps in seq)")
    else:
        lines.append(" Integrity:     OK (seq continuous, nothing lost)")
    if a.truncated or result.decode_errors or result.unknown_sources:
        lines.append(f"                truncated {a.truncated}, undecodable {result.decode_errors}, "
                     f"unknown sources {sum(result.unknown_sources.values())}")
    lines.append("-" * 72)
    lines.append(" CSV files:")
    for path in result.csv_files:
        lines.append(f"   {path}  ({result.rows_per_table.get(path.stem, 0):,} rows)")
    lines.append("=" * 72)
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    out_dir = args.output_dir if args.output_dir is not None else args.input.with_suffix("")
    try:
        result = convert(args.input, out_dir)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(format_summary(result, args.input))
    return 0


if __name__ == "__main__":
    sys.exit(main())
