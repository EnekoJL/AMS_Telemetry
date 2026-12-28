"""Team database: two PCs (two logs folders) on the same shared folder."""

import json
import shutil
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from AMS_Viewer.app import create_app
from AMS_Viewer.shared import CHANGES, MARKER, RECORDINGS, Shared
from AMS_Viewer.store import Store, StoreError

T0 = datetime(2026, 12, 28, 15, 0, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self, at=T0):
        self.at = at

    def __call__(self):
        self.at += timedelta(seconds=1)
        return self.at


class Pc:
    """One team member's PC."""

    def __init__(self, base, name, team, clock=None):
        self.name, self.clock = name, clock or Clock()
        self.store = Store(base / name, now=self.clock)
        self.shared = Shared(self.store, now=self.clock)
        if team:
            self.shared.configure(str(team), name)

    def add(self, path):
        with open(path, "rb") as handle:
            return self.store.create(path.name, handle)[0]

    def edit(self, sid, **setup):
        before = self.store.meta(sid)
        old = {k: v for k, v in (before.get("setup") or {}).items() if not k.startswith("edited")}
        after = self.store.set_setup(sid, {**old, **setup}, self.shared.author)
        self.shared.record_edit(before, after)

    def setup(self, sid):
        self.shared.sync()
        setup = dict(self.store.meta(sid).get("setup") or {})
        setup.pop("edited_at", None)
        return setup


@pytest.fixture
def team(tmp_path):
    folder = tmp_path / "drive"
    folder.mkdir()
    return folder


@pytest.fixture
def pcs(tmp_path, team):
    return Pc(tmp_path, "Ana", team), Pc(tmp_path, "Bea", team)


def _shared_session(ana, bea, make_bin):
    sid = ana.add(make_bin())
    ana.edit(sid, name="T1", crown=72)
    ana.shared.share(sid)
    bea.shared.sync()
    remote = bea.shared.remote()
    return sid, remote


def test_recording_and_setup_reach_the_other_pc(pcs, team, make_bin):
    ana, bea = pcs
    src = make_bin()
    sid, remote = _shared_session(ana, bea, make_bin)
    assert len(remote) == 1 and remote[0]["setup"]["name"] == "T1" and remote[0]["shared_by"] == "Ana"
    got, existed = bea.shared.fetch(remote[0]["sha256"])
    assert (got, existed) == (sid, False)
    assert (bea.store.root / got / src.name).read_bytes() == src.read_bytes()
    assert bea.setup(got) == {"name": "T1", "crown": 72, "edited_by": "Ana"}
    assert bea.shared.remote() == []
    assert not list(team.rglob("*.part"))


def test_edits_at_the_same_time_are_both_kept(pcs, make_bin):
    ana, bea = pcs
    sid, remote = _shared_session(ana, bea, make_bin)
    bea.shared.fetch(remote[0]["sha256"])
    ana.edit(sid, notes="pista húmeda")
    bea.edit(sid, crown=64)                 # Bea has not seen Ana's note yet
    want = {"name": "T1", "notes": "pista húmeda", "crown": 64, "edited_by": "Bea"}
    assert {**ana.setup(sid), "edited_by": "Bea"} == {**bea.setup(sid), "edited_by": "Bea"} == want


def test_newest_edit_wins_even_with_a_slow_clock(tmp_path, team, make_bin):
    ana = Pc(tmp_path, "Ana", team, Clock(T0 + timedelta(hours=2)))
    bea = Pc(tmp_path, "Bea", team, Clock(T0))
    sid, remote = _shared_session(ana, bea, make_bin)
    bea.shared.fetch(remote[0]["sha256"])
    bea.edit(sid, name="T2")
    assert ana.setup(sid)["name"] == bea.setup(sid)["name"] == "T2"


def test_a_cleared_field_is_cleared_for_everybody(pcs, make_bin):
    ana, bea = pcs
    sid, remote = _shared_session(ana, bea, make_bin)
    bea.shared.fetch(remote[0]["sha256"])
    bea.edit(sid, crown=None)
    assert ana.setup(sid) == {"name": "T1", "edited_by": "Bea"}


def test_edits_without_the_folder_wait_and_are_sent_later(pcs, team, make_bin):
    ana, bea = pcs
    sid, remote = _shared_session(ana, bea, make_bin)
    bea.shared.fetch(remote[0]["sha256"])
    away = team.with_name("away")
    team.rename(away)
    ana.edit(sid, notes="sin internet")
    assert ana.setup(sid)["notes"] == "sin internet"
    status = ana.shared.status()
    assert not status["reachable"] and status["pending"] == 1 and not team.exists()
    with pytest.raises(StoreError):
        ana.shared.share(sid)
    away.rename(team)
    ana.shared.sync()
    assert ana.shared.status()["pending"] == 0 and bea.setup(sid)["notes"] == "sin internet"


def test_joining_with_own_data_keeps_the_teams_and_adds_the_rest(pcs, make_bin):
    ana, bea = pcs
    bea_sid = bea.add(make_bin())
    bea.edit(bea_sid, name="mía", notes="nota de Bea")
    sid = ana.add(make_bin())
    ana.edit(sid, name="T1")
    ana.shared.share(sid)
    want = {"name": "T1", "notes": "nota de Bea"}
    assert {k: v for k, v in bea.setup(bea_sid).items() if k != "edited_by"} == want
    assert {k: v for k, v in ana.setup(sid).items() if k != "edited_by"} == want
    assert bea.store.meta(bea_sid)["before_sharing"]["setup"]["name"] == "mía"


def test_another_database_never_wipes_local_data(pcs, tmp_path, make_bin):
    ana, _ = pcs
    sid = ana.add(make_bin())
    ana.edit(sid, name="T1")
    ana.shared.share(sid)
    other = tmp_path / "other"
    other.mkdir()
    ana.shared.configure(str(other), "Ana")
    assert ana.setup(sid)["name"] == "T1"
    ana.shared.share(sid)
    assert ana.setup(sid)["name"] == "T1" and len(list((other / RECORDINGS).glob("*.bin"))) == 1


def test_edits_while_disconnected_survive_the_reconnection(pcs, team, make_bin):
    ana, _ = pcs
    sid = ana.add(make_bin())
    ana.shared.share(sid)
    ana.shared.configure("", "Ana")
    ana.edit(sid, name="desconectada")
    ana.shared.configure(str(team), "Ana")
    assert ana.setup(sid)["name"] == "desconectada"


def test_incomplete_recording_is_refused(pcs, team, make_bin):
    ana, bea = pcs
    _sid, remote = _shared_session(ana, bea, make_bin)
    path = next((team / RECORDINGS).glob("*.bin"))
    path.write_bytes(path.read_bytes()[:4096])
    with pytest.raises(StoreError) as err:
        bea.shared.fetch(remote[0]["sha256"])
    assert err.value.status == 503 and bea.store.sessions() == []
    path.unlink()
    with pytest.raises(StoreError):
        bea.shared.fetch(remote[0]["sha256"])


def test_bad_files_from_the_folder_are_ignored(pcs, team, make_bin):
    ana, bea = pcs
    sid, _ = _shared_session(ana, bea, make_bin)
    sha = ana.store.meta(sid)["sha256"]
    later = "2027-01-01T00:00:00+00:00"
    bad = {
        "half.json": '{"sha256": "',
        "list.json": "[]",
        "types.json": json.dumps({"sha256": sha, "at": later, "by": "x", "fields": {
            "setup.crown": "<img src=x>", "setup.name": "x" * 200, "setup.other": 1, "gate": {"lat": "a"}, "id": "x"}}),
        "time.json": json.dumps({"sha256": sha, "at": "mañana", "by": "x", "fields": {"setup.name": "no"}}),
    }
    for name, text in bad.items():
        (team / CHANGES / name).write_text(text, encoding="utf-8")
    entry = json.loads(next((team / RECORDINGS).glob("*.json")).read_text(encoding="utf-8"))
    for i, change in enumerate(({"file": "../../secret.bin"}, {"id": "<b>"}, {"start_utc": "x"}, {"duration_s": "1"})):
        (team / RECORDINGS / f"bad{i}.json").write_text(json.dumps({**entry, "sha256": f"{i}" * 64, **change}), encoding="utf-8")
    setup = ana.setup(sid)
    assert setup["name"] == "T1" and setup["crown"] == 72
    assert len(bea.shared.remote()) == 1


def test_recording_without_a_date_keeps_the_teams(tmp_path, team, make_bin):
    ana = Pc(tmp_path, "Ana", team, Clock(T0))
    bea = Pc(tmp_path, "Bea", team, Clock(T0 + timedelta(days=3)))
    sid = ana.add(make_bin("session_001.bin", gps_fix=False))
    ana.shared.share(sid)
    bea.shared.sync()
    assert bea.shared.fetch(bea.shared.remote()[0]["sha256"])[0] == sid


def test_connect_checks_the_folder(tmp_path, team):
    pc = Pc(tmp_path, "Ana", None)
    other = tmp_path / "fotos"
    other.mkdir()
    (other / "foto.jpg").write_bytes(b"x")
    for folder, name in ((str(team), " "), (str(tmp_path / "nope"), "Ana"), (str(other), "Ana"), ("rel", "Ana"),
                         (str(pc.store.root), "Ana")):
        with pytest.raises(StoreError):
            pc.shared.configure(folder, name)
    assert [p.name for p in other.iterdir()] == ["foto.jpg"] and not pc.shared.status()["connected"]
    (team / "desktop.ini").write_text("")
    assert pc.shared.configure(f'"{team}"', "Ana")["reachable"] and (team / MARKER).is_file()
    assert Shared(pc.store).status()["connected"]            # remembered


def test_api_two_viewers(tmp_path, team, make_bin):
    ana = TestClient(create_app(tmp_path / "a"))
    bea = TestClient(create_app(tmp_path / "b"))
    for c, name in ((ana, "Ana"), (bea, "Bea")):
        assert c.put("/api/shared", json={"dir": str(team), "author": name}).json()["connected"]
    with open(make_bin(sim=False), "rb") as handle:             # a new real recording is shared by itself
        res = ana.post("/api/sessions", files={"file": ("r.bin", handle)}).json()
    sid = res["id"]
    assert res["share_error"] is None
    ana.put(f"/api/sessions/{sid}/setup", json={"name": "T1", "crown": 72})
    listing = bea.get("/api/sessions").json()
    assert listing["sessions"] == [] and listing["remote"][0]["setup"]["name"] == "T1"
    assert listing["remote"][0]["energy"]["ah"] is not None
    assert bea.post("/api/shared/fetch", json={"sha256": listing["remote"][0]["sha256"]}).json()["id"] == sid
    track = bea.get(f"/api/sessions/{sid}/track").json()
    assert bea.put(f"/api/sessions/{sid}/gate", json={"lat": track["lat"][50], "lon": track["lon"][50]}).status_code == 200
    assert ana.get(f"/api/sessions/{sid}").json()["meta"]["gate"]["source"] == "manual"
    assert ana.delete(f"/api/sessions/{sid}/gate").status_code == 200
    assert "gate" not in bea.get(f"/api/sessions/{sid}").json()["meta"]
    assert bea.post("/api/shared/fetch", json={"sha256": "f" * 64}).status_code == 404


def test_api_upload_survives_a_closed_drive_and_sim_stays_here(tmp_path, team, make_bin):
    c = TestClient(create_app(tmp_path / "a"))
    c.put("/api/shared", json={"dir": str(team), "author": "Ana"})
    with open(make_bin("sim.bin"), "rb") as handle:
        c.post("/api/sessions", files={"file": ("sim.bin", handle)})
    assert not list((team / RECORDINGS).iterdir())
    shutil.rmtree(team)
    with open(make_bin("real.bin", sim=False), "rb") as handle:
        r = c.post("/api/sessions", files={"file": ("real.bin", handle)})
    assert r.status_code == 201 and "Drive" in r.json()["share_error"]
    team.mkdir()
    assert not c.get("/api/sessions").json()["shared"]["reachable"] and not list(team.iterdir())


def test_api_config_only_from_this_pc(tmp_path, team):
    c = TestClient(create_app(tmp_path / "a", allow_config=False))
    assert c.put("/api/shared", json={"dir": str(team), "author": "x"}).status_code == 403


@pytest.mark.parametrize("name", ["moto.glb", "piloto.glb"])
def test_3d_models_come_from_the_team_folder_and_stay(pcs, team, name):
    ana, _ = pcs
    assert ana.shared.model(name) is None
    (team / "modelo").mkdir()
    (team / "modelo" / name).write_bytes(b"v1")
    assert ana.shared.model(name).read_bytes() == b"v1"
    (team / "modelo" / name).write_bytes(b"new one")
    assert ana.shared.model(name).read_bytes() == b"new one"
    (team / "modelo" / name).unlink()
    assert ana.shared.model(name).read_bytes() == b"new one"      # Drive closed or file gone: the copy


def test_missing_change_files_never_clear_what_this_pc_has(pcs, team, make_bin):
    ana, bea = pcs
    sid, _ = _shared_session(ana, bea, make_bin)
    gate = {"lat": 41.47, "lon": -4.99, "heading_deg": 0.0, "half_width_m": 12.0, "source": "manual"}
    before = ana.store.meta(sid)
    ana.shared.record_edit(before, ana.store.update_meta(sid, "gate", gate))
    ana.edit(sid, name="T1", notes="seca")
    kept = ana.setup(sid)
    assert kept["name"] == "T1"
    shutil.rmtree(team / CHANGES)                                    # Drive half synced, or the folder lost
    fresh = Pc.__new__(Pc)
    fresh.name, fresh.clock, fresh.store = ana.name, ana.clock, ana.store
    fresh.shared = Shared(ana.store, now=ana.clock)                  # the viewer started again
    assert fresh.setup(sid) == kept
    assert ana.store.meta(sid)["gate"] == gate
    # an edit made meanwhile brings its own field and touches no other
    (team / CHANGES).mkdir()
    fresh.edit(sid, notes="mojada")
    assert fresh.setup(sid) == {**kept, "notes": "mojada"}
    assert ana.store.meta(sid)["gate"] == gate


def test_date_with_an_offset_is_understood(pcs, team, make_bin):
    ana, bea = pcs
    sid = ana.add(make_bin("noname.bin", gps_fix=False))             # without a date of its own
    ana.shared.share(sid)
    entry = next((team / RECORDINGS).glob("*.json"))
    data = json.loads(entry.read_text(encoding="utf-8"))
    data["start_utc"] = "2026-03-01T12:00:00+02:00"
    entry.write_text(json.dumps(data), encoding="utf-8")
    new, _ = bea.shared.fetch(data["sha256"])
    assert bea.store.meta(new)["start_utc"] == "2026-03-01T10:00:00Z"
