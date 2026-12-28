"""Session folders: naming, dedup, import, sanitising."""

import io
import json
import threading
from datetime import datetime, timezone

import pytest

from AMS_Viewer import store as store_module
from AMS_Viewer.store import Store, StoreError, sanitize_filename


def _upload(store, path, name=None):
    with open(path, "rb") as handle:
        return store.create(name or path.name, handle)


def test_folder_named_from_first_gps_fix(logs_root, make_bin):
    store = Store(logs_root)
    sid, existed = _upload(store, make_bin("anything.bin"))
    assert (sid, existed) == ("2026-01-01_10-00-04", False)
    folder = logs_root / sid
    names = {p.name for p in folder.iterdir()}
    assert {"anything.bin", "summary.txt", "session.json", "inverter.csv", "gps.csv", "bms.csv"} <= names
    meta = json.loads((folder / "session.json").read_text())
    assert meta["date_source"] == "gps" and meta["start_utc"] == "2026-01-01T10:00:04Z"
    assert meta["sim_data"] is True and meta["fw_version"] == "0.1.0"
    assert meta["rows_per_table"]["inverter"] == 2000
    assert "SIMULATED DATA" in (folder / "summary.txt").read_text()
    assert not (logs_root / ".incoming").exists() or not any((logs_root / ".incoming").iterdir())


def test_folder_from_file_name_without_fix(logs_root, make_bin):
    sid, _ = _upload(Store(logs_root), make_bin("20251231_235959.bin", gps_fix=False))
    assert sid == "2025-12-31_23-59-59"
    assert json.loads((logs_root / sid / "session.json").read_text())["date_source"] == "filename"


def test_folder_from_upload_time_as_last_resort(logs_root, make_bin):
    store = Store(logs_root, now=lambda: datetime(2026, 11, 28, 18, 30, 5, tzinfo=timezone.utc))
    sid, _ = _upload(store, make_bin("session_001.bin", gps_fix=False))
    assert sid == "2026-11-28_18-30-05"


def test_same_date_gets_a_suffix_and_same_file_is_deduplicated(logs_root, make_bin):
    store = Store(logs_root)
    first = make_bin("a.bin")
    second = make_bin("b.bin", bursts=400)          # same GPS date, other content
    assert _upload(store, first)[0] == "2026-01-01_10-00-04"
    assert _upload(store, second)[0] == "2026-01-01_10-00-04_2"
    assert _upload(store, first, "renamed.bin") == ("2026-01-01_10-00-04", True)


def test_loose_recordings_are_listed_and_imported_by_copy(logs_root, make_bin):
    loose = make_bin("20260101_100004.bin")
    (logs_root / loose.name).write_bytes(loose.read_bytes())
    store = Store(logs_root)
    assert [x["name"] for x in store.list()["loose"]] == ["20260101_100004.bin"]
    sid, existed = store.import_loose("20260101_100004.bin")
    assert not existed and (logs_root / "20260101_100004.bin").is_file()     # original kept
    listing = store.list()
    assert listing["loose"] == [] and listing["sessions"][0]["id"] == sid
    with pytest.raises(StoreError):
        store.import_loose("../../etc/passwd")


def test_garbage_and_too_big_are_rejected(logs_root):
    store = Store(logs_root, max_upload_B=10_000)
    with pytest.raises(StoreError) as err:
        store.create("x.bin", io.BytesIO(b"\x01" * 5000))
    assert err.value.status == 400
    with pytest.raises(StoreError) as err:
        store.create("x.bin", io.BytesIO(b"\x00" * 20_000))
    assert err.value.status == 413
    with pytest.raises(StoreError):
        store.create("x.bin", io.BytesIO(b""))
    assert [p.name for p in logs_root.iterdir() if p.name != ".incoming"] == []


@pytest.mark.parametrize("name, expected", [
    ("../../x.bin", "x.bin"), ("C:\\temp\\y.bin", "y.bin"), ("a b?.bin", "a_b_.bin"), ("ok-1_2.BIN", "ok-1_2.BIN"),
])
def test_sanitize_filename(name, expected):
    assert sanitize_filename(name) == expected


@pytest.mark.parametrize("name", ["x.exe", "", ".bin", "bin", "x.bin.txt"])
def test_sanitize_rejects(name):
    with pytest.raises(StoreError):
        sanitize_filename(name)


@pytest.mark.parametrize("sid", ["..", "../logs", "/etc", "2026-01-01", "2026-01-01_10-00-04/../x", "nope"])
def test_bad_session_ids_are_404(logs_root, sid):
    with pytest.raises(StoreError) as err:
        Store(logs_root).session_dir(sid)
    assert err.value.status == 404


def test_setup_is_kept_in_session_json_and_grouped(logs_root, make_bin):
    store = Store(logs_root, now=lambda: datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc))
    a, _ = _upload(store, make_bin("a.bin"))
    b, _ = _upload(store, make_bin("b.bin", bursts=400))
    bin_before = (logs_root / a / "a.bin").read_bytes()
    l60 = {"crown": 72, "dcf": "fk1_100_40_-250", "ls_uH": 60.0, "sat_pct": 40.0}
    saved = store.set_setup(a, {**l60, "name": "T1 L60", "notes": "", "unknown": 1})["setup"]
    assert saved == {**l60, "name": "T1 L60", "edited_at": "2026-12-12T12:00:00+00:00"}
    store.set_setup(b, {**l60, "name": "T5b repeat"})
    # same machine configuration, different names -> one entry used twice
    assert store.setups() == [{**l60, "sessions": 2, "last_session": b}]
    store.set_setup(b, {**l60, "ls_uH": 40.0})                   # corrected afterwards
    assert sorted(s["ls_uH"] for s in store.setups()) == [40.0, 60.0]
    listed = {s["id"]: s for s in store.list()["sessions"]}
    assert listed[b]["setup"]["ls_uH"] == 40.0 and "name" not in listed[b]["setup"]
    store.set_setup(a, {"name": "", "notes": None})              # emptied -> removed
    assert "setup" not in store.meta(a)
    assert (logs_root / a / "a.bin").read_bytes() == bin_before  # the recording is never touched


def test_the_same_file_at_once_is_one_session(logs_root, make_bin):
    store, path = Store(logs_root), make_bin()
    together = threading.Barrier(3)
    find = store._find_by_hash

    def slow_find(digest):                       # nobody sees the others yet when it first looks
        found = find(digest)
        if threading.current_thread() not in waited:
            waited.add(threading.current_thread())
            together.wait(10)
        return found

    waited, results = set(), []
    store._find_by_hash = slow_find
    threads = [threading.Thread(target=lambda: results.append(_upload(store, path))) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len({sid for sid, _ in results}) == 1
    assert sorted(existed for _, existed in results) == [False, True, True]
    assert len(store.sessions()) == 1


def test_a_file_in_use_is_tried_again(monkeypatch):
    monkeypatch.setattr(store_module, "BUSY_WAIT_S", 0)
    tries = []

    def busy(times):
        tries.append(1)
        if len(tries) <= times:
            raise PermissionError("in use")
        return "done"

    assert store_module._patient(lambda: busy(3)) == "done"
    tries.clear()
    with pytest.raises(PermissionError):
        store_module._patient(lambda: busy(10_000))


def test_reading_while_it_is_saved(logs_root, make_bin):
    """On Windows a file being read cannot be replaced (and the other way round)."""
    store = Store(logs_root)
    sid, _ = _upload(store, make_bin())
    errors, stop = [], threading.Event()

    def read():
        while not stop.is_set():
            try:
                store.meta(sid)
                assert len(store.sessions()) == 1
            except Exception as exc:
                errors.append(exc)

    readers = [threading.Thread(target=read) for _ in range(4)]
    [t.start() for t in readers]
    try:
        for i in range(150):
            store.update_meta(sid, "n", i)
    finally:
        stop.set()
        [t.join() for t in readers]
    assert errors == [] and store.meta(sid)["n"] == 149
