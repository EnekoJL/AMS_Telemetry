"""CSV -> channel arrays: TPDO split, NaN rules, derived channels, cache."""

import math
import os

import numpy as np
import pytest

from AMS_Viewer import data as data_module
from AMS_Viewer import derived
from AMS_Viewer.data import CACHE_NAME, SessionCache, build_from_csvs, load_session, read_table
from AMS_Viewer.store import Store
from conftest import FRAME_PERIOD_MS, NO_FIX_GPS, SPIKE_FRAME


@pytest.fixture
def session_dir(logs_root, make_bin):
    with open(make_bin(), "rb") as handle:
        sid, _ = Store(logs_root).create("20260101_100004.bin", handle)
    return logs_root / sid


def test_rpm_only_from_tpdo2_rows(session_dir):
    data = build_from_csvs(session_dir)
    rpm = data.channels["inverter.rpm"]
    assert len(rpm.t) == 500
    assert np.allclose(np.diff(rpm.t), FRAME_PERIOD_MS / 1000.0, atol=1e-3)
    assert rpm.v.max() == 6500 and rpm.v[SPIKE_FRAME] == 6500
    assert len(data.channels["inverter.heatsink_temp_C"].t) == 500
    assert data.channels["inverter.heatsink_temp_C"].v[0] == pytest.approx(45.0)


def test_derived_power_and_battery(session_dir):
    data = build_from_csvs(session_dir)
    assert data.channels["inverter.power_kW"].v[0] == pytest.approx(90.0 * 50.0 / 1000.0)


def test_derived_charge_and_energy_used(session_dir):
    # conftest: 50 A at 90 V on every TPDO3 frame, 500 frames 20 ms apart
    c = build_from_csvs(session_dir).channels
    ah, kwh = c["inverter.charge_used_Ah"], c["inverter.energy_used_kWh"]
    span_s = float(ah.t[-1] - ah.t[0])
    assert ah.v[0] == 0.0 and kwh.v[0] == 0.0
    assert ah.v[-1] == pytest.approx(50.0 * span_s / 3600.0, rel=1e-4)
    assert kwh.v[-1] == pytest.approx(4.5 * span_s / 3600.0, rel=1e-4)
    assert np.all(np.diff(ah.v) >= 0)                                       # only discharge here


def test_running_integral_skips_gaps_and_counts_regen_down():
    t = np.array([0.0, 0.02, 0.04, 5.0, 5.02, 5.04])                        # 5 s of lost frames
    v = np.array([100.0, 100.0, 100.0, -50.0, -50.0, np.nan])
    out = derived.running_integral(t, v)
    assert out[2] == pytest.approx(4.0)                                     # 100 A x 0.04 s
    assert out[3] == pytest.approx(4.0)                                     # the gap adds nothing
    assert out[4] == pytest.approx(3.0)                                     # regen: -50 A x 0.02 s
    assert out[5] == pytest.approx(3.0)                                     # NaN neighbour adds nothing


def test_derived_voltage_and_current_channels(session_dir):
    # conftest burst: Id -1 A, Iq 200 A, Ud 10 V, Uq 20 V, 90 V, rpm 3000 at burst 0
    c = build_from_csvs(session_dir).channels
    assert c["inverter.is_A"].v[0] == pytest.approx(math.hypot(1.0, 200.0), rel=1e-4)
    assert c["inverter.u_mag_V"].v[0] == pytest.approx(math.hypot(10.0, 20.0), rel=1e-4)
    assert c["inverter.u_max_V"].v[0] == pytest.approx(90.0 / math.sqrt(6.0), rel=1e-4)
    assert c["inverter.mod_index_pct"].v[0] == pytest.approx(100.0 * math.hypot(10.0, 20.0) * math.sqrt(6.0) / 90.0,
                                                          rel=1e-4)
    we = 5 * 3000 * 2 * math.pi / 60
    assert c["inverter.lq_app_uH"].v[0] == pytest.approx(-10.0 / (we * 200.0) * 1e6, rel=1e-4)
    # one sample per real frame of the TPDO that carries the fastest input
    assert len(c["inverter.u_mag_V"].t) == len(c["inverter.ud_V"].t) == 500
    assert np.array_equal(c["inverter.is_A"].t, c["inverter.id_A"].t)
    tid, tiq = c["inverter.target_id_A"].v[0], c["inverter.target_iq_A"].v[0]
    assert c["inverter.is_target_A"].v[0] == pytest.approx(math.hypot(tid, tiq), rel=1e-4)
    assert np.array_equal(c["inverter.is_target_A"].t, c["inverter.target_id_A"].t)


def test_derived_gaps_instead_of_invented_values():
    t = np.arange(4, dtype=np.float64)
    nan = np.nan
    cols = {
        "tpdo": np.array([4.0, 4.0, 4.0, 4.0]),
        "ud_V": np.array([-12.0, -12.0, -12.0, nan]), "uq_V": np.array([30.0, 30.0, 30.0, 30.0]),
        "battery_voltage_V": np.array([nan, 107.0, 107.0, 107.0]),
        "iq_A": np.array([400.0, 400.0, 10.0, 400.0]), "rpm": np.array([3500.0, 3500.0, 3500.0, 3500.0]),
    }
    out = derived.inverter_channels(cols, t)
    mod = out["mod_index_pct"][1]
    assert np.isnan(mod[0]) and np.isfinite(mod[1]) and np.isnan(mod[3])   # no Vbat yet / no Ud
    lq = out["lq_app_uH"][1]
    assert np.isfinite(lq[1]) and np.isnan(lq[2])                           # |Iq| too small for the ratio
    assert lq[1] == pytest.approx(12.0 / (5 * 3500 * 2 * math.pi / 60 * 400.0) * 1e6)
    assert "power_kW" not in out and "is_A" not in out                      # inputs not in the table
    assert derived.inverter_channels({"ud_V": cols["ud_V"]}, t) == {}       # no TPDO column


def test_gps_speed_masked_without_fix_and_track(session_dir):
    data = build_from_csvs(session_dir)
    speed = data.channels["gps.speed_kmh"].v
    assert np.isnan(speed[:NO_FIX_GPS]).all() and np.isfinite(speed[NO_FIX_GPS:]).all()
    assert len(data.track_t) == len(speed) - NO_FIX_GPS
    assert data.track_lat[0] == pytest.approx(41.47005)


def test_empty_cells_are_nan_and_empty_columns_unavailable(session_dir):
    data = build_from_csvs(session_dir)
    assert np.isnan(data.channels["bms.ntc_3_C"].v).all()
    assert not data.channels["bms.ntc_3_C"].available
    assert data.channels["bms.ntc_1_C"].available
    assert not data.channels["adc.coolant_inlet_C"].available
    assert "gps.utc_iso" not in data.channels and "inverter.tpdo" not in data.channels


def test_hex_columns_are_numbers(tmp_path):
    p = tmp_path / "bms_status.csv"
    p.write_text("seq,timestamp_ms,time_s,fault_flags,faults,pec_errors\n1,10,0.0,0x00000005,CELL_VOLTAGE|SAFETY_OPEN,0\n")
    cols = read_table(p)
    assert cols["fault_flags"][0] == 5 and "faults" not in cols


def test_cache_gives_the_same_data(session_dir):
    first = load_session(session_dir)
    assert (session_dir / ".cache" / "arrays.npz").is_file()
    second = load_session(session_dir)
    assert first.channels.keys() == second.channels.keys()
    for cid in first.channels:
        assert np.array_equal(first.channels[cid].t, second.channels[cid].t)
        assert np.array_equal(first.channels[cid].v, second.channels[cid].v, equal_nan=True)
    assert np.array_equal(first.track_lon, second.track_lon)
    assert first.duration_s == second.duration_s


@pytest.mark.parametrize("keep", [0, 5000])
def test_a_damaged_cache_is_built_again(session_dir, keep):
    good = load_session(session_dir)
    cache = session_dir / CACHE_NAME
    cache.write_bytes(cache.read_bytes()[:keep])
    again = load_session(session_dir)
    assert again.channels.keys() == good.channels.keys()
    assert [p.name for p in cache.parent.iterdir()] == [cache.name]          # no temporary file left
    with np.load(cache) as npz:
        assert "__version" in npz.files


def test_an_old_cache_is_built_again(session_dir, monkeypatch):
    load_session(session_dir)
    monkeypatch.setattr(data_module, "CACHE_VERSION", data_module.CACHE_VERSION + 1)
    monkeypatch.setattr(data_module, "build_from_csvs", lambda folder: "built")
    monkeypatch.setattr(data_module, "_save_cache", lambda path, data: None)
    assert load_session(session_dir) == "built"


def test_another_recording_in_the_same_folder_is_not_the_old_one(session_dir):
    cache = SessionCache()
    first = cache.get("s", session_dir)
    assert cache.get("s", session_dir) is first
    os.utime(session_dir / "summary.txt", ns=(1, 1))                         # imported again
    assert cache.get("s", session_dir) is not first
