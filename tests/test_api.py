"""HTTP API end to end with a synthetic recording."""

import re
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


@pytest.fixture
def session_id(client, make_bin):
    with open(make_bin(), "rb") as handle:
        r = client.post("/api/sessions", files={"file": ("20260101_100004.bin", handle)})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_upload_list_and_meta(client, session_id):
    listing = client.get("/api/sessions").json()
    assert listing["sessions"][0]["id"] == session_id == "2026-01-01_10-00-04"
    meta = client.get(f"/api/sessions/{session_id}").json()
    assert meta["meta"]["sim_data"] is True and meta["has_track"]
    ids = {c["id"]: c for c in meta["channels"]}
    assert ids["inverter.rpm"]["available"] and ids["inverter.rpm"]["max"] == 6500
    assert ids["inverter.rpm"]["label"] == "RPM" and ids["inverter.rpm"]["unit"] == "rpm"
    assert ids["bms.cell_07_V"]["label"] == "Celda 7"
    assert not ids["bms.ntc_3_C"]["available"]
    assert any(lim["name"] == "heatsink_temp" for lim in meta["limits"])


def test_series_is_decimated_and_has_no_nan(client, session_id):
    r = client.get(f"/api/sessions/{session_id}/series",
                   params={"ch": "inverter.rpm,gps.speed_kmh,nope", "t0": 0, "t1": 100, "n": 100})
    assert "NaN" not in r.text
    series = r.json()["series"]
    assert set(series) == {"inverter.rpm", "gps.speed_kmh"}
    rpm = series["inverter.rpm"]
    assert not rpm["raw"] and len(rpm["t"]) <= 202 and max(v for v in rpm["v"] if v is not None) == 6500
    assert series["gps.speed_kmh"]["v"][0] is None        # no fix at the start


def test_at_and_track(client, session_id):
    values = client.get(f"/api/sessions/{session_id}/at", params={"t": 2.0}).json()["values"]
    assert values["inverter.rpm"] is not None and values["bms.ntc_3_C"] is None
    track = client.get(f"/api/sessions/{session_id}/track").json()
    assert len(track["lat"]) == len(track["t"]) > 0 and None not in track["lat"]


def test_files_download_and_zip(client, session_id):
    names = [f["name"] for f in client.get(f"/api/sessions/{session_id}/files").json()["files"]]
    assert "20260101_100004.bin" in names and "session.json" in names and "arrays.npz" not in names
    assert client.get(f"/api/sessions/{session_id}/files/gps.csv").text.startswith("seq,")
    assert client.get(f"/api/sessions/{session_id}/files/..%2Fsession.json").status_code == 404
    assert client.get(f"/api/sessions/{session_id}/files/nope.csv").status_code == 404
    z = client.get(f"/api/sessions/{session_id}/zip")
    assert z.status_code == 200 and z.content[:2] == b"PK"


def test_errors(client):
    assert client.get("/api/sessions/2030-01-01_00-00-00").status_code == 404
    assert client.get("/api/sessions/..").status_code == 404
    assert client.post("/api/sessions", files={"file": ("x.txt", b"hello")}).status_code == 400
    assert client.post("/api/sessions", files={"file": ("x.bin", b"\x01" * 3000)}).status_code == 400
    big = b"\0" * (1 << 20) + b"\0" * 4096                          # > 1 MiB limit of the test client
    assert client.post("/api/sessions", files={"file": ("big.bin", big)}).status_code == 413
    assert client.post("/api/sessions/import", json={"name": "nope.bin"}).status_code == 404


def test_version_is_the_one_of_pyproject(client):
    pyproject = (FRONTEND.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{client.get("/api/version").json()["version"]}"' in pyproject


def test_both_themes_define_the_same_colours():
    css = (FRONTEND / "css" / "viewer.css").read_text(encoding="utf-8")
    dark, light = (set(re.findall(r"(--[\w-]+):", css.split(f':root[data-theme="{t}"] {{')[1].split("}")[0])) for t in ("dark", "light"))
    assert dark == light and {f"--s{i}" for i in range(1, 8)} <= light
    used = set(re.findall(r"var\((--[\w-]+)", css))
    assert used - set(re.findall(r"(--[\w-]+):", css)) == {"--c", "--accent"}     # these two are set from JS


def test_frontend_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "AMS" in r.text
    for js in sorted((FRONTEND / "js").glob("*.js")):
        r = client.get(f"/js/{js.name}")
        assert r.status_code == 200, js.name
        assert "javascript" in r.headers["content-type"]


def test_laps_and_gate(client, session_id, logs_root):
    r = client.get(f"/api/sessions/{session_id}/laps").json()
    assert r["gate"] is None and r["laps"] == []                 # straight synthetic track: no loop
    assert r["summary"]["distance_km"] > 0 and r["summary"]["ah_out"] > 0
    track = client.get(f"/api/sessions/{session_id}/track").json()
    r = client.put(f"/api/sessions/{session_id}/gate", json={"lat": track["lat"][20], "lon": track["lon"][20]})
    assert r.status_code == 200 and r.json()["gate"]["source"] == "manual"
    assert '"gate"' in (logs_root / session_id / "session.json").read_text()
    r = client.delete(f"/api/sessions/{session_id}/gate").json()
    assert r["gate"] is None
    assert '"gate"' not in (logs_root / session_id / "session.json").read_text()


def test_gps_only_recording(client, tmp_path):
    """A file with only a header and GPS (bench: GPS emulator, no BMS / CAN)."""
    import math
    from AMS_Parser import log_format as fmt
    from logwriter import LogWriter, _header
    w = LogWriter()
    w.add(fmt.LogSourceId.FILE_HEADER, _header(0), 1000)
    for i in range(1200):                                     # 120 s, 10 Hz, circles of 40 s
        a = 2 * math.pi * i / 400
        lat = 41_470_000 + int(1800 * math.sin(a))
        lon = -4_990_000 + int(2400 * math.cos(a))
        gps = fmt.GPS.pack(lat, lon, 100_000, 36_000_000 + i * 100, 9000, 2026, 1, 1, 1)
        w.add(fmt.LogSourceId.GPS_RMC, gps, 1001 + i * 100)
    path = w.save(tmp_path / "gps_only.bin")
    with open(path, "rb") as handle:
        r = client.post("/api/sessions", files={"file": ("gps_only.bin", handle)})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    meta = client.get(f"/api/sessions/{sid}").json()
    available = {c["id"] for c in meta["channels"] if c["available"]}
    assert "gps.speed_kmh" in available and not any(c.startswith(("inverter.", "bms.")) for c in available)
    laps = client.get(f"/api/sessions/{sid}/laps").json()
    assert laps["summary"]["distance_km"] > 1 and laps["summary"]["ah_out"] is None
    assert laps["summary"]["laps"] >= 1                       # laps from the GPS alone
    listed = next(x for x in client.get("/api/sessions").json()["sessions"] if x["id"] == sid)
    assert listed["energy"] == {"ah": None, "kwh": None}     # opened, but no battery current
    assert client.get(f"/api/sessions/{sid}/at", params={"t": 10}).status_code == 200
    assert client.get(f"/api/sessions/{sid}/series", params={"ch": "gps.speed_kmh"}).status_code == 200
    # Comparar vueltas: the laps against the metres from the line
    lc = client.get(f"/api/sessions/{sid}/lapcompare").json()
    timed = [l for l in laps["laps"] if l["kind"] == "lap"]
    assert lc["ref_n"] in {l["n"] for l in timed} and len(lc["laps"]) == len(timed)
    assert len(lc["d"]) == len(lc["lat"]) == len(lc["laps"][0]["delta_s"])
    assert lc["laps"][0]["series"]["inverter.rpm"][0] is None          # no Sevcon here: gaps, not zeros
    assert client.get(f"/api/sessions/{sid}/lapcompare", params={"ref": 99}).status_code == 400
    assert client.get(f"/api/sessions/{sid}/lapcompare", params={"laps": "a"}).status_code == 400


def test_lapcompare_without_laps(client, session_id):
    r = client.get(f"/api/sessions/{session_id}/lapcompare")
    assert r.status_code == 400 and "vueltas" in r.json()["detail"]


def test_setup_save_edit_list_and_validation(client, session_id, logs_root):
    url = f"/api/sessions/{session_id}/setup"
    body = {"name": " T3 L40 Sat100 ", "crown": 72, "dcf": "fk1_100_100_-250", "ls_uH": 40,
            "sat_pct": 100, "im_min_A": -250, "mod_max_pct": 95, "torque_cmd_Nm": 120, "notes": ""}
    saved = client.put(url, json=body).json()
    assert saved["name"] == "T3 L40 Sat100" and saved["ls_uH"] == 40 and "notes" not in saved
    assert saved["edited_at"]
    listing = client.get("/api/sessions").json()["sessions"][0]
    assert listing["setup"]["crown"] == 72
    # a mistake is corrected by saving again
    fixed = client.put(url, json={**body, "ls_uH": 80}).json()
    assert fixed["ls_uH"] == 80
    setups = client.get("/api/setups").json()["setups"]
    assert setups == [{"crown": 72, "dcf": "fk1_100_100_-250", "ls_uH": 80.0, "sat_pct": 100.0,
                       "im_min_A": -250.0, "mod_max_pct": 95.0, "torque_cmd_Nm": 120.0, "sessions": 1,
                       "last_session": session_id}]
    # the recording itself is untouched, the setup lives in session.json
    assert "setup" in (logs_root / session_id / "session.json").read_text(encoding="utf-8")
    assert client.put(url, json={"im_min_A": 250}).status_code == 422      # Im min is negative
    assert client.put(url, json={"crown": 7}).status_code == 422
    assert client.put(url, json={"torque_cmd_Nm": -5}).status_code == 422  # a torque, not a sign
    assert client.put("/api/sessions/2026-01-01_00-00-00/setup", json={}).status_code == 404
    assert client.put(url, json={}).json() == {}                            # empty = removed
    assert client.get("/api/sessions").json()["sessions"][0]["setup"] is None


def test_energy_in_summary_and_sessions_table(client, session_id):
    s = client.get(f"/api/sessions/{session_id}/laps").json()["summary"]
    assert s["ah_net"] == pytest.approx(s["ah_out"]) and s["ah_regen"] == 0
    assert s["battery_pct"] == pytest.approx(100.0 * s["ah_net"] / 75.0, abs=0.01)
    assert client.get("/api/sessions").json()["sessions"][0]["energy"] is None   # counted when opened
    client.get(f"/api/sessions/{session_id}")
    e = client.get("/api/sessions").json()["sessions"][0]["energy"]
    assert e["ah"] == pytest.approx(s["ah_net"], abs=1e-3)
    assert e["kwh"] == pytest.approx(s["wh_net"] / 1000.0, abs=1e-4)


def test_meta_counts_pulls(client, session_id):
    client.get(f"/api/sessions/{session_id}")
    assert client.get("/api/sessions").json()["sessions"][0]["pulls_n"] == 0


def test_numbers_that_are_not_numbers(client, session_id):
    base = f"/api/sessions/{session_id}"
    for query in ("at?t=nan", "at?t=inf", "series?ch=inverter.rpm&t0=nan", "series?ch=inverter.rpm&t0=-inf"):
        assert client.get(f"{base}/{query}").status_code == 400, query
    assert client.get(f"{base}/series?ch=inverter.rpm&t1=nan").status_code == 200         # to the end


def test_the_finish_line_goes_on_the_track(client, session_id):
    url = f"/api/sessions/{session_id}/gate"
    before = client.get(f"/api/sessions/{session_id}/laps").json()["gate"]
    for body in ('{"lat": NaN, "lon": -4.99}', '{"lat": 0, "lon": 0}', '{"lat": 41.48, "lon": -4.99}'):
        assert client.put(url, content=body, headers={"content-type": "application/json"}).status_code == 400, body
    assert client.get(f"/api/sessions/{session_id}/laps").json()["gate"] == before


def test_no_regeneration_is_zero_not_negative(client, session_id):
    summary = client.get(f"/api/sessions/{session_id}/laps").json()["summary"]
    assert summary["power_max_kw"] > 0 and summary["regen_max_kw"] == 0
