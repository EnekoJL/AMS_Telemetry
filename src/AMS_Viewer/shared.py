"""Team database in a shared folder (Google Drive for desktop, or any folder).

    <shared folder>/
        telemetria_ams.json                    marks the folder as ours, with the database id
        grabaciones/<date>_<sha8>_<name>.bin   the raw recording, never changed (.csv = RaceBox)
        grabaciones/<date>_<sha8>_<name>.json  what it is (sha256, duration, who shared it)
        cambios/<sha16>_<time>_<random>.json   one file per edit: fields, author, time
        modelo/moto.glb, modelo/piloto.glb     3D bike and rider of the animation (optional, put there by hand)

Nothing is ever overwritten: two people editing at once write two files, and
the state of a recording is the newest value of each field. So a file sync
service cannot lose an edit. Edits made without the folder wait in an outbox.
A recording is identified by its sha256, not by its folder name. session.json
"shared" holds the id of the database it was joined to: with another database
it is joined again, so changing folder never wipes local data.

The files come from other PCs: every value is checked before it is used.
"""

import json
import math
import os
import re
import shutil
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from AMS_Viewer.store import SESSION_ID_RE, SETUP_FIELDS, Store, StoreError

MARKER = "telemetria_ams.json"
RECORDINGS = "grabaciones"
CHANGES = "cambios"
MODEL_DIR = "modelo"               # 3D bike and rider of the animation
BIKE_MODEL, RIDER_MODEL = "moto.glb", "piloto.glb"
MAX_MODEL_B = 64 << 20
LOCAL_DIR = ".compartido"          # inside logs/: settings and outbox of this PC
FORMAT = 1
MAX_JSON_B = 64 << 10
IGNORED = {"desktop.ini", ".ds_store", "thumbs.db"}

DB_ID_RE = re.compile(r"^[0-9a-f]{32}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
BIN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,150}\.(bin|csv)$")
TEXT_MAX = {"name": 80, "notes": 500, "dcf": 120}
ENTRY_KEYS = ("start_utc", "date_source", "duration_s", "sim_data", "fw_version", "source_name",
              "size_B", "lost_records", "pulls_n", "energy")


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _valid_field(field: str, value: object) -> bool:
    """A field of a change file: right name, right type (None = cleared)."""
    if field == "gate":
        return value is None or (isinstance(value, dict)
                                 and all(_number(value.get(k)) for k in ("lat", "lon", "heading_deg", "half_width_m"))
                                 and value.get("source") in ("manual", "auto", "racebox"))
    group, _, name = field.partition(".")
    if group != "setup" or name not in SETUP_FIELDS:
        return False
    if value is None:
        return True
    if name in TEXT_MAX:
        return isinstance(value, str) and len(value) <= TEXT_MAX[name]
    return _number(value)


def _parse_time(text: object) -> Optional[datetime]:
    try:
        at = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return at if at.tzinfo else None


def _read_json(path: Path) -> Optional[Dict[str, object]]:
    """None if it is missing, half synced or not an object."""
    try:
        if path.stat().st_size > MAX_JSON_B:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_new(path: Path, data: Dict[str, object]) -> None:
    """Whole file or nothing (temporary name, then rename)."""
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _parse_change(data: Optional[Dict[str, object]]) -> Optional[Dict[str, object]]:
    if not data or not SHA_RE.match(str(data.get("sha256"))) or not isinstance(data.get("fields"), dict):
        return None
    at = _parse_time(data.get("at"))
    if at is None:
        return None
    fields = {k: v for k, v in data["fields"].items() if _valid_field(str(k), v)}
    return {"sha256": data["sha256"], "at": at, "by": str(data.get("by") or "")[:40], "fields": fields}


def _parse_recording(data: Optional[Dict[str, object]]) -> Optional[Dict[str, object]]:
    if not data or not SHA_RE.match(str(data.get("sha256"))) or not BIN_RE.match(str(data.get("file"))):
        return None
    if not _number(data.get("size_B")) or not _number(data.get("duration_s")):
        return None
    start = _parse_time(str(data.get("start_utc")).replace("Z", "+00:00"))
    if not SESSION_ID_RE.match(str(data.get("id"))) or start is None:
        return None
    energy = data.get("energy")
    if not (isinstance(energy, dict) and all(v is None or _number(v) for v in energy.values())):
        energy = None
    return {
        "sha256": data["sha256"], "file": data["file"], "id": data["id"],
        "start_utc": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date_source": data.get("date_source") if data.get("date_source") in ("gps", "filename", "upload") else "upload",
        "duration_s": data["duration_s"], "size_B": data["size_B"], "sim_data": data.get("sim_data") is True,
        "source_name": str(data.get("source_name") or data["file"])[:80], "fw_version": str(data.get("fw_version") or "")[:20],
        "lost_records": data["lost_records"] if _number(data.get("lost_records")) else 0,
        "pulls_n": data["pulls_n"] if _number(data.get("pulls_n")) else None,
        "energy": energy, "shared_by": str(data.get("shared_by") or "")[:40],
    }


class Shared:
    def __init__(self, store: Store, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self.store = store
        self._now = now
        self._lock = threading.RLock()
        self._local = store.root / LOCAL_DIR
        self._outbox = self._local / "pendientes"
        self._recordings: Dict[str, Dict[str, object]] = {}     # file name -> parsed (files never change)
        self._changes: Dict[str, Dict[str, object]] = {}
        config = _read_json(self._local / "config.json") or {}
        self.root = Path(str(config["dir"])) if config.get("dir") else None
        self.author = str(config.get("author") or "")
        self.db_id = str(config.get("db_id") or "")

    def model(self, name: str) -> Optional[Path]:
        """3D bike or rider on this PC, refreshed from the team folder when that one changed."""
        local = self._local / name
        with self._lock:
            try:
                if self.reachable():
                    team = self.root / MODEL_DIR / name
                    info = team.stat()
                    have = local.stat() if local.is_file() else None
                    if info.st_size <= MAX_MODEL_B and (have is None or (have.st_size, int(have.st_mtime)) != (info.st_size, int(info.st_mtime))):
                        self._local.mkdir(exist_ok=True)
                        tmp = local.with_name(name + ".part")
                        shutil.copy2(team, tmp)
                        os.replace(tmp, local)
            except OSError:
                pass            # not there, or Drive still syncing: the local copy, if any
        return local if local.is_file() else None

    # ---- settings -------------------------------------------------------------

    def reachable(self) -> bool:
        """The marker of our database is there. Never creates anything: Drive may just be closed."""
        return self.root is not None and (_read_json(self.root / MARKER) or {}).get("id") == self.db_id

    def status(self) -> Dict[str, object]:
        with self._lock:
            return {"connected": self.root is not None, "dir": str(self.root) if self.root else "",
                    "author": self.author, "db_id": self.db_id if self.root else "", "reachable": self.reachable(), "pending": len(self._pending_files())}

    def configure(self, folder: str, author: str) -> Dict[str, object]:
        """Connects this PC to a shared folder, or disconnects it (empty folder)."""
        folder, author = folder.strip().strip('"'), author.strip()[:40]
        with self._lock:
            if folder:
                self._connect(Path(folder), author)
            else:
                self.root = None
            self._recordings.clear()
            self._changes.clear()
            self._local.mkdir(exist_ok=True)
            _write_new(self._local / "config.json", {"dir": str(self.root) if self.root else "", "author": self.author, "db_id": self.db_id})
        return self.status()

    def _connect(self, root: Path, author: str) -> None:
        if not author:
            raise StoreError(400, "Pon tu nombre: se guarda con cada cambio")
        if not root.is_absolute() or not root.is_dir():
            raise StoreError(400, "Esa carpeta no existe en este PC (¿está abierto Google Drive?)")
        if self.store.root.resolve() in (root.resolve(), *root.resolve().parents):
            raise StoreError(400, "Elige una carpeta fuera de logs/")
        if not (root / MARKER).is_file():
            if any(p.name.lower() not in IGNORED for p in root.iterdir()):
                raise StoreError(400, "Esa carpeta tiene otras cosas y no es la base de datos: elige la buena o una vacía")
            _write_new(root / MARKER, {"format": FORMAT, "id": uuid.uuid4().hex, "created_by": author, "created_at": self._stamp(self._now())})
        marker = _read_json(root / MARKER) or {}
        if marker.get("format") != FORMAT or not DB_ID_RE.match(str(marker.get("id"))):
            raise StoreError(400, "Esa base de datos es de otra versión del visor: actualiza AMS_Telemetry")
        for name in (RECORDINGS, CHANGES):
            (root / name).mkdir(exist_ok=True)
        self.root, self.author, self.db_id = root, author, str(marker["id"])

    # ---- reading the folder -----------------------------------------------------

    @staticmethod
    def _load(folder: Path, cache: Dict[str, Dict[str, object]], parse) -> None:
        """New .json files into the cache; an unreadable one is tried again next time."""
        try:
            names = {e.name for e in os.scandir(folder) if e.name.endswith(".json")}
        except OSError:
            return
        for gone in set(cache) - names:
            del cache[gone]
        for name in names - set(cache):
            item = parse(_read_json(folder / name))
            if item is not None:
                cache[name] = item

    def _by_sha(self) -> Dict[str, Dict[str, object]]:
        return {self._recordings[n]["sha256"]: self._recordings[n] for n in sorted(self._recordings, reverse=True)}

    def _pending_files(self) -> List[Path]:
        return sorted((self._outbox / self.db_id).glob("*.json")) if self.db_id else []

    def _all_changes(self) -> List[Tuple[datetime, str, Dict[str, object]]]:
        items = dict(self._changes)
        for path in self._pending_files():
            change = _parse_change(_read_json(path))
            if change is not None:
                items[path.name] = change
        return sorted((c["at"], name, c) for name, c in items.items())

    def _states(self) -> Dict[str, Dict[str, object]]:
        """sha256 -> field -> newest value, plus who edited the setup last."""
        states: Dict[str, Dict[str, object]] = {}
        for at, _name, change in self._all_changes():
            state = states.setdefault(change["sha256"], {"fields": {}, "last": at, "by": "", "at": None})
            state["fields"].update(change["fields"])
            state["last"] = at
            if any(f.startswith("setup.") for f in change["fields"]):
                state["by"], state["at"] = change["by"], at
        return states

    @staticmethod
    def _edited(state: Dict[str, object]) -> Dict[str, str]:
        return {"edited_at": state["at"].isoformat(timespec="seconds"), "edited_by": state["by"]}

    @staticmethod
    def _setup_of(state: Optional[Dict[str, object]]) -> Optional[Dict[str, object]]:
        if not state:
            return None
        setup = {f[6:]: v for f, v in state["fields"].items() if f.startswith("setup.") and v is not None}
        if setup:
            setup.update(Shared._edited(state))
        return setup or None

    # ---- writing ------------------------------------------------------------------

    @staticmethod
    def _stamp(at: datetime) -> str:
        return at.astimezone(timezone.utc).isoformat(timespec="microseconds")

    def _add_change(self, db_id: str, sha: str, fields: Dict[str, object]) -> None:
        """Into the outbox; later than every known edit even if this PC's clock is behind."""
        at = self._now()
        state = self._states().get(sha)
        if state and state["last"] >= at:
            at = state["last"] + timedelta(milliseconds=1)
        at = at.astimezone(timezone.utc)
        folder = self._outbox / db_id
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{sha[:16]}_{at.strftime('%Y%m%dT%H%M%S%f')}_{uuid.uuid4().hex[:8]}.json"
        _write_new(folder / name, {"sha256": sha, "at": self._stamp(at), "by": self.author, "fields": fields})

    def _push(self) -> None:
        for path in self._pending_files():
            dest = self.root / CHANGES / path.name
            try:
                if not dest.exists():
                    tmp = dest.with_name(dest.name + ".part")
                    shutil.copyfile(path, tmp)
                    os.replace(tmp, dest)
                path.unlink()
            except OSError:
                return                      # Drive closed meanwhile: they stay in the outbox

    @staticmethod
    def _fields_of(meta: Dict[str, object]) -> Dict[str, object]:
        setup = meta.get("setup") or {}
        fields = {f"setup.{k}": setup[k] for k in SETUP_FIELDS if k in setup}
        if meta.get("gate"):
            fields["gate"] = meta["gate"]
        return fields

    def record_edit(self, before: Dict[str, object], after: Dict[str, object]) -> None:
        """Call after a local edit: queues only the fields that changed."""
        with self._lock:
            db_id = str(after.get("shared"))
            if not DB_ID_RE.match(db_id):
                return                      # never shared: it goes whole when it is
            old, new = self._fields_of(before), self._fields_of(after)
            changed = {f: new.get(f) for f in {*old, *new} if old.get(f) != new.get(f)}
            if changed:
                self._add_change(db_id, str(after["sha256"]), changed)
            if self.reachable():
                self._push()

    def share(self, session_id: str) -> None:
        """Copies the recording to the shared folder (once) and joins its data."""
        with self._lock:
            if not self.reachable():
                raise StoreError(503, "No se ve la carpeta del equipo: abre Google Drive y prueba otra vez")
            self._load(self.root / RECORDINGS, self._recordings, _parse_recording)
            meta = self.store.meta(session_id)
            if meta["sha256"] not in self._by_sha():
                try:
                    self._publish(session_id, meta)
                except OSError as exc:
                    raise StoreError(503, f"No se pudo copiar a la carpeta del equipo: {exc}") from exc
            self.sync()

    def _publish(self, session_id: str, meta: Dict[str, object]) -> None:
        source = self.store.session_dir(session_id) / str(meta["source_name"])
        stem = f"{session_id[:19]}_{meta['sha256'][:8]}_{Path(str(meta['source_name'])).stem}"
        dest = self.root / RECORDINGS / f"{stem}{source.suffix.lower()}"
        if not (dest.is_file() and dest.stat().st_size == meta["size_B"]):
            tmp = dest.with_name(dest.name + ".part")
            shutil.copyfile(source, tmp)
            os.replace(tmp, dest)
        _write_new(dest.with_suffix(".json"), {
            "sha256": meta["sha256"], "file": dest.name, "id": session_id, **{k: meta.get(k) for k in ENTRY_KEYS},
            "shared_by": self.author, "shared_at": self._stamp(self._now())})

    # ---- both ways -----------------------------------------------------------------

    def sync(self) -> None:
        """Sends the outbox and brings the team's names, setups, notes and finish lines."""
        with self._lock:
            if not self.reachable():
                return
            self._push()
            self._load(self.root / RECORDINGS, self._recordings, _parse_recording)
            self._load(self.root / CHANGES, self._changes, _parse_change)
            known, states = self._by_sha(), self._states()
            joined = False
            for meta in self.store.sessions():
                if meta.get("sha256") in known and meta.get("shared") != self.db_id:
                    self._join(meta, states.get(meta["sha256"]))
                    joined = True
            if joined:
                self._push()
                self._load(self.root / CHANGES, self._changes, _parse_change)
                states = self._states()
            for meta in self.store.sessions():
                if meta.get("sha256") in known:
                    self._apply(meta, states.get(meta["sha256"]))

    def _join(self, meta: Dict[str, object], state: Optional[Dict[str, object]]) -> None:
        """First time a local session meets the team's copy: the team's values win,
        this PC adds the ones the team lacks and keeps a copy of its own."""
        team = state["fields"] if state else {}
        local = self._fields_of(meta)
        missing = {f: v for f, v in local.items() if f not in team}
        if missing:
            self._add_change(self.db_id, str(meta["sha256"]), missing)
        if any(team.get(f) != v for f, v in local.items() if f in team):
            self.store.update_meta(str(meta["id"]), "before_sharing", {"setup": meta.get("setup"), "gate": meta.get("gate")})
        self.store.update_meta(str(meta["id"]), "shared", self.db_id)

    def _apply(self, meta: Dict[str, object], state: Optional[Dict[str, object]]) -> None:
        """Only the fields the team's change files name: one that is missing there (Drive
        half synced, files lost) is not a cleared one, which is written as null."""
        fields = state["fields"] if state else {}
        setup = dict(meta.get("setup") or {})
        for field, value in fields.items():
            if field.startswith("setup."):
                setup[field[6:]] = value
        setup = {k: v for k, v in setup.items() if v is not None}
        if state and state["at"] is not None:
            setup.update(self._edited(state))
        if not any(k in SETUP_FIELDS for k in setup):
            setup = None
        for key, value in (("setup", setup), ("gate", fields.get("gate", meta.get("gate")))):
            if meta.get(key) != value:
                self.store.update_meta(str(meta["id"]), key, value)

    def remote(self) -> List[Dict[str, object]]:
        """Team recordings that are not on this PC yet (after sync)."""
        with self._lock:
            if not self.reachable():
                return []
            here = {m.get("sha256") for m in self.store.sessions()}
            states = self._states()
            return [{**r, "setup": self._setup_of(states.get(sha)), "remote": True}
                    for sha, r in self._by_sha().items() if sha not in here]

    def fetch(self, sha: str) -> Tuple[str, bool]:
        """Brings one team recording to this PC and decodes it."""
        with self._lock:
            if not self.reachable():
                raise StoreError(503, "No se ve la carpeta del equipo: abre Google Drive y prueba otra vez")
            self._load(self.root / RECORDINGS, self._recordings, _parse_recording)
            entry = self._by_sha().get(sha)
            if entry is None:
                raise StoreError(404, "Esa grabación no está en la base de datos del equipo")
            path = self.root / RECORDINGS / str(entry["file"])
        try:
            with open(path, "rb") as stream:
                result = self.store.create(str(entry["source_name"]), stream, origin=entry)
        except OSError as exc:
            raise StoreError(503, "Drive todavía no ha terminado de subir o bajar esa grabación") from exc
        self.sync()
        return result
