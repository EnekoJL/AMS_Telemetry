"""Session folders under logs/: one per uploaded .bin.

    logs/YYYY-MM-DD_HH-MM-SS[_N]/
        <original>.bin       the recording, as uploaded (or a RaceBox .csv: racebox.py)
        <table>.csv          every table AMS_Parser decodes
        summary.txt          the AMS_Parser summary
        session.json         metadata (this module)
        .cache/arrays.npz    numpy arrays for the viewer (data.py)

The date comes from the first GPS fix, else from the file name
(YYYYMMDD_HHMMSS.bin, as the firmware names it), else the upload time (UTC).
"""

import csv
import hashlib
import json
import re
import shutil
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Callable, Dict, List, Optional, Tuple, TypeVar

from AMS_Parser.convert import convert
from AMS_Parser.main import format_summary
from AMS_Viewer import __version__, racebox

SESSION_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}(_\d+)?$")
# What the user says about the bike for a recording (session.json "setup").
# CONFIG_FIELDS describe the machine; name and notes only this recording.
CONFIG_FIELDS = ("crown", "dcf", "ls_uH", "sat_pct", "im_min_A", "mod_max_pct", "torque_cmd_Nm")
SETUP_FIELDS = ("name", "notes") + CONFIG_FIELDS
NAME_DATE_RE = re.compile(r"(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})")
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]")
INCOMING = ".incoming"
CHUNK_B = 1 << 20
BUSY_TRIES, BUSY_WAIT_S = 25, 0.02
T = TypeVar("T")


class StoreError(Exception):
    """Error with an HTTP status for the API (400 bad input, 404, 413)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def sanitize_filename(name: str) -> str:
    """Base name only, [A-Za-z0-9._-], at most 80 characters, .bin or (RaceBox) .csv.
    A .csv always starts with RaceBox, so it is never one of the decoded tables."""
    base = Path((name or "").replace("\\", "/")).name
    safe = SAFE_NAME_RE.sub("_", base).lstrip(".")
    ext = safe[-4:].lower()
    if ext not in (".bin", ".csv") or len(safe) <= 4:
        raise StoreError(400, "Solo se aceptan grabaciones .bin o CSV de RaceBox")
    if ext == ".csv" and not safe.lower().startswith("racebox_"):
        safe = "RaceBox_" + safe
    if len(safe) > 80:
        safe = safe[:76] + ext
    return safe


def _date_from_gps(gps_csv: Path) -> Optional[datetime]:
    if not gps_csv.is_file():
        return None
    with open(gps_csv, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row.get("fix_valid") == "1" and row.get("utc_iso"):
                try:
                    return datetime.strptime(row["utc_iso"][:19], "%Y-%m-%dT%H:%M:%S")
                except ValueError:
                    return None
    return None


def _date_from_name(name: str) -> Optional[datetime]:
    m = NAME_DATE_RE.search(name)
    if not m:
        return None
    try:
        return datetime(*(int(g) for g in m.groups()))
    except ValueError:
        return None


def _patient(action: Callable[[], T]) -> T:
    """Windows refuses to replace a file while another request reads it, and to
    open it while it is being replaced: try again for a moment."""
    for _ in range(BUSY_TRIES):
        try:
            return action()
        except PermissionError:
            time.sleep(BUSY_WAIT_S)
    return action()


def _read_meta(path: Path) -> Dict[str, object]:
    return json.loads(_patient(lambda: path.read_text(encoding="utf-8")))


class Store:
    def __init__(self, logs_root: Path, max_upload_B: int = 512 << 20,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self.root = Path(logs_root)
        self.max_upload_B = max_upload_B
        self._now = now
        self._lock = threading.Lock()
        self.root.mkdir(parents=True, exist_ok=True)

    # ---- lookup ---------------------------------------------------------------

    def session_dir(self, session_id: str) -> Path:
        if not SESSION_ID_RE.match(session_id or ""):
            raise StoreError(404, "Sesión no encontrada")
        path = (self.root / session_id).resolve()
        if path.parent != self.root.resolve() or not (path / "session.json").is_file():
            raise StoreError(404, "Sesión no encontrada")
        return path

    def meta(self, session_id: str) -> Dict[str, object]:
        return _read_meta(self.session_dir(session_id) / "session.json")

    def update_meta(self, session_id: str, key: str, value: object) -> Dict[str, object]:
        """Sets (or with value None removes) one key of session.json."""
        path = self.session_dir(session_id) / "session.json"
        with self._lock:
            meta = _read_meta(path)
            if value is None:
                meta.pop(key, None)
            else:
                meta[key] = value
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            _patient(lambda: tmp.replace(path))
        return meta

    # ---- bike setup (name, crown, Sevcon DCF and parameters, notes) ---------------

    def set_setup(self, session_id: str, setup: Dict[str, object], author: str = "") -> Dict[str, object]:
        """Stores the user's description of the bike for this recording in
        session.json ("setup"). Empty fields are dropped; an empty setup removes
        it. The recording files are never touched."""
        clean = {k: v for k, v in setup.items() if k in SETUP_FIELDS and v not in (None, "")}
        if clean:
            clean["edited_at"] = self._now().isoformat(timespec="seconds")
            if author:
                clean["edited_by"] = author
        return self.update_meta(session_id, "setup", clean or None)

    def setups(self) -> List[Dict[str, object]]:
        """Distinct bike configurations used so far (no name / notes), newest
        session first, each with how many sessions used it."""
        seen: Dict[tuple, Dict[str, object]] = {}
        for meta in self.sessions():
            setup = meta.get("setup") or {}
            config = {k: setup[k] for k in CONFIG_FIELDS if k in setup}
            if not config:
                continue
            key = tuple(sorted(config.items()))
            if key in seen:
                seen[key]["sessions"] += 1
            else:
                seen[key] = {**config, "sessions": 1, "last_session": meta.get("id")}
        return list(seen.values())

    def file_path(self, session_id: str, name: str) -> Path:
        folder = self.session_dir(session_id)
        if name not in self.list_files(session_id):
            raise StoreError(404, "Fichero no encontrado")
        return folder / name

    def list_files(self, session_id: str) -> List[str]:
        folder = self.session_dir(session_id)
        return sorted(p.name for p in folder.iterdir() if p.is_file())

    def sessions(self) -> List[Dict[str, object]]:
        out = []
        for meta_path in self.root.glob("*/session.json"):
            if SESSION_ID_RE.match(meta_path.parent.name):
                try:
                    out.append(_read_meta(meta_path))
                except (OSError, ValueError):
                    continue
        return sorted(out, key=lambda m: str(m.get("id")), reverse=True)

    def list(self) -> Dict[str, list]:
        sessions = self.sessions()
        known = {(m.get("source_name"), m.get("size_B")) for m in sessions}
        loose = []
        for path in sorted(self.root.glob("*.bin")):
            size = path.stat().st_size
            if (path.name, size) not in known:
                loose.append({"name": path.name, "size_B": size,
                              "mtime": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")})
        keys = ("id", "start_utc", "date_source", "duration_s", "sim_data", "fw_version", "source_name",
                "size_B", "lost_records", "setup", "pulls_n", "energy", "shared")
        return {"sessions": [{k: m.get(k) for k in keys} for m in sessions], "loose": loose}

    # ---- create -----------------------------------------------------------------

    def create(self, filename: str, stream: BinaryIO,
               origin: Optional[Dict[str, object]] = None) -> Tuple[str, bool]:
        """Stores and decodes an uploaded recording. Returns (session id, existed).
        origin = entry of the team database it comes from (shared.py): its sha256
        must match, and a recording without a date of its own keeps the team's."""
        name = sanitize_filename(filename)
        work = self.root / INCOMING / uuid.uuid4().hex
        work.mkdir(parents=True)
        try:
            bin_path = work / name
            digest, size = self._copy(stream, bin_path)
            if origin and digest != origin["sha256"]:
                raise StoreError(503, "La grabación de Drive está incompleta: espera a que termine de sincronizar")
            existing = self._find_by_hash(digest)
            if existing:
                return existing, True
            return self._decode_and_place(work, bin_path, digest, size, origin)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def import_loose(self, name: str) -> Tuple[str, bool]:
        """Imports a .bin lying directly in logs/ (copied, the original stays)."""
        loose = {item["name"] for item in self.list()["loose"]}
        if name not in loose:
            raise StoreError(404, "Grabación no encontrada")
        with open(self.root / name, "rb") as handle:
            return self.create(name, handle)

    def _copy(self, stream: BinaryIO, dest: Path) -> Tuple[str, int]:
        sha = hashlib.sha256()
        size = 0
        with open(dest, "wb") as out:
            while True:
                chunk = stream.read(CHUNK_B)
                if not chunk:
                    break
                size += len(chunk)
                if size > self.max_upload_B:
                    raise StoreError(413, f"Fichero demasiado grande (máx. {self.max_upload_B >> 20} MiB)")
                sha.update(chunk)
                out.write(chunk)
        if size == 0:
            raise StoreError(400, "Fichero vacío")
        return sha.hexdigest(), size

    def _find_by_hash(self, digest: str) -> Optional[str]:
        for meta in self.sessions():
            if meta.get("sha256") == digest:
                return str(meta["id"])
        return None

    def _decode_and_place(self, work: Path, bin_path: Path, digest: str, size: int,
                          origin: Optional[Dict[str, object]] = None) -> Tuple[str, bool]:
        if bin_path.suffix.lower() == ".csv":
            return self._place(work, *self._decode_racebox(work, bin_path, digest, size))
        try:
            result = convert(bin_path, work)
        except (OSError, ValueError) as exc:
            raise StoreError(400, f"No se pudo decodificar: {exc}") from exc
        if result.audit.records == 0 or (result.file_header is None and not result.rows_per_table):
            raise StoreError(400, "No parece una grabación del AMS (ningún registro válido)")

        start, source = _date_from_gps(work / "gps.csv"), "gps"
        if start is None:
            start, source = _date_from_name(bin_path.name), "filename"
        if start is None and origin:
            start, source = datetime.strptime(str(origin["start_utc"]), "%Y-%m-%dT%H:%M:%SZ"), "upload"
        if start is None:
            start, source = self._now().replace(tzinfo=None), "upload"

        (work / "summary.txt").write_text(format_summary(result, Path(bin_path.name)) + "\n", encoding="utf-8")
        hdr = result.file_header or {}
        meta = {
            "id": None, "source_name": bin_path.name, "size_B": size, "sha256": digest,
            "uploaded_at": self._now().isoformat(timespec="seconds"),
            "start_utc": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "date_source": source,
            "duration_s": round(result.duration_s, 3), "sim_data": result.sim_data,
            "fw_version": hdr.get("fw_version"), "debug_build": bool(hdr.get("debug_build")),
            "format_version": hdr.get("format_version"),
            "records": result.audit.records, "lost_records": result.audit.lost_records,
            "seq_gaps": len(result.audit.seq_gaps), "truncated": result.audit.truncated,
            "decode_errors": result.decode_errors, "rows_per_table": result.rows_per_table,
            "viewer_version": __version__,
        }
        return self._place(work, start, meta)

    def _decode_racebox(self, work: Path, path: Path, digest: str, size: int) -> Tuple[datetime, Dict[str, object]]:
        try:
            result = racebox.convert(path, work)
        except (OSError, ValueError, csv.Error) as exc:
            raise StoreError(400, f"No se pudo leer: {exc}") from exc
        (work / "summary.txt").write_text(
            f"{path.name}: RaceBox (GPS + IMU), {result.rows} rows, {result.skipped} skipped, {result.duration_s:.1f} s\n", encoding="utf-8")
        meta = {
            "id": None, "recorder": "RaceBox", "source_name": path.name, "size_B": size, "sha256": digest,
            "uploaded_at": self._now().isoformat(timespec="seconds"),
            "start_utc": result.start.strftime("%Y-%m-%dT%H:%M:%SZ"), "date_source": "gps",
            "duration_s": round(result.duration_s, 3), "sim_data": False, "fw_version": None,
            "records": result.rows, "lost_records": 0, "rows_per_table": result.rows_per_table, "viewer_version": __version__,
        }
        if result.gate:
            meta["gate"] = result.gate
        return result.start, meta

    def _place(self, work: Path, start: datetime, meta: Dict[str, object]) -> Tuple[str, bool]:
        base = start.strftime("%Y-%m-%d_%H-%M-%S")
        with self._lock:
            existing = self._find_by_hash(str(meta["sha256"]))      # the same file, uploaded twice at once
            if existing:
                return existing, True
            session_id, n = base, 2
            while (self.root / session_id).exists():
                session_id, n = f"{base}_{n}", n + 1
            meta["id"] = session_id
            (work / "session.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
            work.rename(self.root / session_id)
        return session_id, False
