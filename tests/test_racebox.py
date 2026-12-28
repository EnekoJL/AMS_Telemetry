"""RaceBox CSV exports: decoding, session, lean of the box, team database."""

import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from AMS_Viewer import racebox
from AMS_Viewer.shared import RECORDINGS, Shared
from AMS_Viewer.store import Store, StoreError, sanitize_filename

START = datetime(2025, 10, 18, 16, 10, 0, 600_000, tzinfo=timezone.utc)
HEADER = "Record,Time,Latitude,Longitude,Altitude,Speed,GForceX,GForceZ,Lap,LeanAngle,GyroX,GyroY,GyroZ"
RADIUS_M, SPEED_MS = 60.0, 15.0
LAP_S = 2 * np.pi * RADIUS_M / SPEED_MS


def write_csv(path, laps=3.2, lean=20.0, spoil=()):
    """Clockwise circles; the box counts a lap every time it passes the north point."""
    lines = [HEADER]
    for i in range(int(laps * LAP_S * 25)):
        t = i / 25
        a = t / LAP_S * 2 * np.pi - 1.0
        lat, lon = 41.0 + RADIUS_M * np.cos(a) / 110540, -0.2 + RADIUS_M * np.sin(a) / (111320 * np.cos(np.radians(41)))
        at = (START + timedelta(seconds=t)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        lines.append(f"{i + 1},{at},{lat:.7f},{lon:.7f},400.5,{SPEED_MS * 3.6:.2f},0,1,{max(int(np.floor(a / (2 * np.pi))) + 1, 0)},{lean},0,0,0")
    for i, text in spoil:
        lines[i] = text
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_upload_is_a_session_with_the_laps_of_the_box(client, tmp_path):
    path = write_csv(tmp_path / "RaceBox_Quali.csv")
    with open(path, "rb") as handle:
        res = client.post("/api/sessions", files={"file": (path.name, handle)})
    assert res.status_code == 201
    sid = res.json()["id"]
    assert sid == "2025-10-18_16-10-00"
    info = client.get(f"/api/sessions/{sid}").json()
    assert info["meta"]["recorder"] == "RaceBox" and info["has_track"]
    ids = {c["id"] for c in info["channels"]}
    assert {"gps.speed_kmh", "racebox.lean_deg", "racebox.altitude_m"} <= ids and not any(i.startswith("RaceBox_") for i in ids)
    report = client.get(f"/api/sessions/{sid}/laps").json()
    timed = [l for l in report["laps"] if l["kind"] == "lap"]
    assert report["gate"]["source"] == "racebox" and len(timed) == 3
    assert all(l["time_s"] == pytest.approx(LAP_S, abs=0.05) for l in timed)
    assert client.get(f"/api/sessions/{sid}/lapcompare").status_code == 200


def test_the_measured_lean_moves_the_bike(client, tmp_path):
    path = write_csv(tmp_path / "RaceBox_a.csv", lean=33.0)      # the GPS alone gives atan(15^2 / 60 / 9.81) = 21
    with open(path, "rb") as handle:
        sid = client.post("/api/sessions", files={"file": (path.name, handle)}).json()["id"]
    ride = client.get(f"/api/sessions/{sid}/motion").json()
    assert ride["lean_measured"] is True
    assert np.nanmedian([v for v in ride["lean_deg"] if v is not None]) == pytest.approx(33)
    assert client.get(f"/api/sessions/{sid}/laps").json()["summary"]["lean_right_deg"] == 33


def test_time_is_the_one_of_the_box(tmp_path):
    result = racebox.convert(write_csv(tmp_path / "x.csv"), tmp_path)
    first = (tmp_path / "gps.csv").read_text().splitlines()[1]
    assert first.startswith("0.000,") and result.start == datetime(2025, 10, 18, 16, 10, 0, 600_000)


def test_bad_rows_are_skipped_and_counted(tmp_path):
    spoil = [(5, "5,not a time,41,-0.2,0,1,0,0,0,0,0,0,0"), (9, "9,2025-10-18T16:10:00.920Z,,,0,1,0,0,0,0,0,0,0"),
             (20, "20,2020-01-01T00:00:00Z,41,-0.2,0,1,0,0,0,0,0,0,0")]
    assert racebox.convert(write_csv(tmp_path / "x.csv", spoil=spoil), tmp_path).skipped == 3


@pytest.mark.parametrize("text", ["a,b\n1,2\n", "", HEADER + "\n"])
def test_other_csv_files_are_refused(logs_root, tmp_path, text):
    path = tmp_path / "other.csv"
    path.write_text(text or "\n")
    with open(path, "rb") as handle, pytest.raises(StoreError) as err:
        Store(logs_root).create(path.name, handle)
    assert err.value.status == 400


def test_a_csv_never_takes_the_name_of_a_table():
    assert sanitize_filename("gps.csv") == "RaceBox_gps.csv"
    assert sanitize_filename("RaceBox_Race.csv") == "RaceBox_Race.csv"


def test_it_travels_through_the_team_database(tmp_path):
    drive = tmp_path / "drive"
    drive.mkdir()
    a, b = (Store(tmp_path / n) for n in ("a", "b"))
    ana, bea = Shared(a), Shared(b)
    ana.configure(str(drive), "Ana")
    bea.configure(str(drive), "Bea")
    path = write_csv(tmp_path / "RaceBox_Race.csv")
    with open(path, "rb") as handle:
        sid, _ = a.create(path.name, handle)
    ana.share(sid)
    copies = [p for p in (drive / RECORDINGS).iterdir() if p.suffix == ".csv"]
    assert len(copies) == 1 and copies[0].read_bytes() == path.read_bytes()
    bea.sync()
    there = bea.remote()
    assert len(there) == 1
    got, existed = bea.fetch(there[0]["sha256"])
    assert not existed and b.meta(got)["recorder"] == "RaceBox" and b.meta(got)["gate"] == a.meta(sid)["gate"]
    json.dumps(b.meta(got))


def test_an_empty_lean_column_leaves_the_estimate(client, tmp_path):
    path = write_csv(tmp_path / "RaceBox_NoLean.csv", lean="")
    with open(path, "rb") as handle:
        sid = client.post("/api/sessions", files={"file": (path.name, handle)}).json()["id"]
    ride = client.get(f"/api/sessions/{sid}/motion").json()
    assert not ride["lean_measured"]
    assert max(v for v in ride["lean_deg"] if v is not None) > 10
    assert client.get(f"/api/sessions/{sid}/laps").json()["summary"]["lean_right_deg"] > 10


def test_comparing_the_laps_of_a_very_long_session(client, tmp_path, monkeypatch):
    monkeypatch.setattr("AMS_Viewer.app.MAX_LAPS", 3)
    path = write_csv(tmp_path / "RaceBox_Long.csv", laps=6.3)
    with open(path, "rb") as handle:
        sid = client.post("/api/sessions", files={"file": (path.name, handle)}).json()["id"]
    timed = [l for l in client.get(f"/api/sessions/{sid}/laps").json()["laps"] if l["kind"] == "lap"]
    assert len(timed) >= 5
    url, slowest = f"/api/sessions/{sid}/lapcompare", max(timed, key=lambda l: l["time_s"])["n"]
    res = client.get(url).json()
    assert len(res["laps"]) == 3 and res["ref_n"] in {l["n"] for l in res["laps"]}
    res = client.get(url, params={"ref": slowest}).json()
    assert res["ref_n"] == slowest and slowest in {l["n"] for l in res["laps"]} and len(res["laps"]) <= 4
    assert client.get(url, params={"laps": ",".join(str(l["n"]) for l in timed)}).status_code == 400       # asked for by hand


def test_ghosts_of_two_sessions_at_the_same_place(client, tmp_path):
    ids = []
    for name, laps in (("RaceBox_A.csv", 3.2), ("RaceBox_B.csv", 4.2)):
        path = write_csv(tmp_path / name, laps=laps)
        with open(path, "rb") as handle:
            ids.append(client.post("/api/sessions", files={"file": (name, handle)}).json()["id"])
    for mine, other in (ids, ids[::-1]):
        found = client.get(f"/api/sessions/{mine}/ghosts").json()["sessions"]
        assert [s["id"] for s in found] == [other]
        assert all(l["time_s"] == pytest.approx(LAP_S, abs=0.05) for l in found[0]["laps"])
