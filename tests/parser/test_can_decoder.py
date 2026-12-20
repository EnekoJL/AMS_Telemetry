"""Sevcon TPDO4 decoding: 7-byte Gen4 frame, legacy 8-byte SIM files, wrong lengths."""

import struct

from AMS_Parser.can_decoder import SEVCON_TPDO1, SEVCON_TPDO4, SevconDecoder


def test_tpdo4_bench_frame_of_the_real_gen4():
    # Captured on the real Gen4 at rest (bench 2026-12-03, 18 degC), as in
    # test_AMS_sevcon_parser.c
    row = SevconDecoder().decode(SEVCON_TPDO4, bytes([0, 0, 0, 0, 0, 0, 0x12]))
    assert row["heatsink_temp_C"] == 18
    assert row["ud_V"] == 0.0 and row["throttle_pct"] == 0.0


def test_tpdo4_heatsink_is_signed_int8():
    row = SevconDecoder().decode(SEVCON_TPDO4, struct.pack("<hhhb", -160, 640, 32767, -20))
    assert row["heatsink_temp_C"] == -20
    assert row["ud_V"] == -10.0 and row["uq_V"] == 40.0 and row["throttle_pct"] == 100.0


def test_tpdo4_legacy_8_byte_sim_files_still_decode():
    row = SevconDecoder().decode(SEVCON_TPDO4, struct.pack("<hhhh", 0, 0, 0, 1120))
    assert row["heatsink_temp_C"] == 70.0


def test_wrong_lengths_are_not_decoded():
    dec = SevconDecoder()
    assert dec.decode(SEVCON_TPDO4, bytes(6)) is None
    assert dec.decode(SEVCON_TPDO1, bytes(7)) is None
