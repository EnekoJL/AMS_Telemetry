"""AMS Telemetry Viewer: FastAPI app (API under /api, the frontend at /)."""

import math
import mimetypes
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from AMS_Parser.log_format import BMS_FAULT_BITS
from AMS_Viewer import __version__, channels as ch, circuits
from AMS_Viewer.animation import frames
from AMS_Viewer.data import SessionCache, SessionData
from AMS_Viewer.decimate import minmax, value_at
from AMS_Viewer.ghosts import Ghosts
from AMS_Viewer.lapcompare import MAX_LAPS, lap_traces
from AMS_Viewer.laps import M_PER_DEG_LAT, Gate, Track, auto_gate, manual_gate
from AMS_Viewer.limits import LIMITS
from AMS_Viewer.pulls import count_pulls
from AMS_Viewer.shared import BIKE_MODEL, RIDER_MODEL, Shared
from AMS_Viewer.stats import laps_report, measured_lean, normal_laps, session_energy
from AMS_Viewer.store import Store, StoreError

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
MAX_SERIES_CHANNELS = 64
MAX_TRACK_POINTS = 20_000
MAX_GATE_M = 200       # a click for the finish line further from the ride is a mistake

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")


def _clean(arr: np.ndarray, digits: int) -> List[Optional[float]]:
    """numpy -> JSON list: rounded, NaN -> null (JSON has no NaN)."""
    a = np.round(np.asarray(arr, dtype=np.float64), digits)
    out = a.tolist()
    for i in np.flatnonzero(~np.isfinite(a)):
        out[i] = None
    return out


def _finite(*values: float) -> None:
    if not all(math.isfinite(v) for v in values):
        raise StoreError(400, "Número no válido")


def _channel_catalog(data: SessionData) -> List[Dict[str, object]]:
    items = []
    for cid, c in data.channels.items():
        d = ch.channel_def(c.table, c.column)
        finite = c.v[np.isfinite(c.v)]
        span = float(c.t[-1] - c.t[0]) if len(c.t) > 1 else 0.0
        items.append({
            "id": cid, "table": c.table, "column": c.column, "label": d.label, "unit": d.unit,
            "domain": d.domain, "available": len(finite) > 0, "n": int(len(c.t)),
            "rate_hz": round((len(c.t) - 1) / span, 2) if span > 0 else 0.0,
            "min": float(finite.min()) if len(finite) else None,
            "max": float(finite.max()) if len(finite) else None,
        })
    return sorted(items, key=lambda x: x["id"])


class ImportRequest(BaseModel):
    name: str


class SetupRequest(BaseModel):
    """Bike setup of one recording; every field optional (empty = not known)."""
    name: Optional[str] = Field(None, max_length=80)
    notes: Optional[str] = Field(None, max_length=500)
    crown: Optional[int] = Field(None, ge=20, le=150)
    dcf: Optional[str] = Field(None, max_length=120)
    ls_uH: Optional[float] = Field(None, gt=0, le=1000)
    sat_pct: Optional[float] = Field(None, ge=0, le=100)
    im_min_A: Optional[float] = Field(None, ge=-1000, le=0)
    mod_max_pct: Optional[float] = Field(None, ge=10, le=120)
    # torque the Sevcon asks for at full throttle (throttle scaling, set live with DVT)
    torque_cmd_Nm: Optional[float] = Field(None, ge=0, le=300)


class SharedRequest(BaseModel):
    """Team database: folder on this PC (empty = disconnect) and who edits here."""
    dir: str = Field("", max_length=400)
    author: str = Field("", max_length=40)


class FetchRequest(BaseModel):
    sha256: str = Field(..., pattern="^[0-9a-f]{64}$")


class GateRequest(BaseModel):
    lat: float
    lon: float


def create_app(logs_root: Path, max_upload_B: int = 512 << 20, allow_config: bool = True) -> FastAPI:
    store = Store(logs_root, max_upload_B)
    shared = Shared(store)
    cache = SessionCache()
    ghosts = Ghosts()
    app = FastAPI(title="AMS Telemetry Viewer")

    @app.exception_handler(StoreError)
    def _store_error(_request: Request, exc: StoreError):
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})

    @app.middleware("http")
    async def _no_cache(request: Request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    def session_data(session_id: str) -> SessionData:
        return cache.get(session_id, store.session_dir(session_id))

    def refresh_derived(session_id: str) -> Dict[str, object]:
        """Pulls and energy of the sessions table, stored in session.json."""
        meta, data = store.meta(session_id), session_data(session_id)
        for key, value in (("pulls_n", count_pulls(data)), ("energy", session_energy(data))):
            if meta.get(key) != value:
                meta = store.update_meta(session_id, key, value)
        return meta

    def created(session_id: str, existed: bool) -> Dict[str, object]:
        """Answer of an upload; a new real recording also goes to the team database.
        A problem there never loses the upload: it stays on this PC, to share later."""
        out: Dict[str, object] = {"id": session_id, "existed": existed, "share_error": None}
        if shared.root is not None and not existed and not store.meta(session_id).get("sim_data"):
            refresh_derived(session_id)
            try:
                shared.share(session_id)
            except StoreError as exc:
                out["share_error"] = str(exc)
        return out

    @app.get("/api/version")
    def version():
        return {"version": __version__}

    @app.get("/api/sessions")
    def list_sessions():
        shared.sync()
        return {**store.list(), "remote": shared.remote(), "shared": shared.status()}

    @app.put("/api/shared")
    def set_shared(req: SharedRequest):
        if not allow_config:
            raise StoreError(403, "Solo se puede cambiar desde el PC que ejecuta el visor")
        return shared.configure(req.dir, req.author)

    @app.post("/api/shared/fetch", status_code=201)
    def fetch_shared(req: FetchRequest):
        session_id, existed = shared.fetch(req.sha256)
        return {"id": session_id, "existed": existed}

    @app.post("/api/sessions/{session_id}/share")
    def share(session_id: str):
        refresh_derived(session_id)
        shared.share(session_id)
        return {"id": session_id}

    @app.post("/api/sessions", status_code=201)
    def upload(request: Request, file: UploadFile = File(...)):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > max_upload_B + 64 * 1024:
            raise StoreError(413, f"Fichero demasiado grande (máx. {max_upload_B >> 20} MiB)")
        return created(*store.create(file.filename or "", file.file))

    @app.post("/api/sessions/import", status_code=201)
    def import_loose(req: ImportRequest):
        return created(*store.import_loose(req.name))

    @app.get("/api/setups")
    def setups():
        return {"setups": store.setups()}

    @app.put("/api/sessions/{session_id}/setup")
    def set_setup(session_id: str, req: SetupRequest):
        data = req.model_dump() if hasattr(req, "model_dump") else req.dict()
        clean = {k: (v.strip() if isinstance(v, str) else v) for k, v in data.items()}
        before = store.meta(session_id)
        after = store.set_setup(session_id, clean, shared.author)
        shared.record_edit(before, after)
        return after.get("setup") or {}

    @app.get("/api/sessions/{session_id}")
    def session_meta(session_id: str):
        shared.sync()
        data = session_data(session_id)
        meta = refresh_derived(session_id)
        summary_path = store.session_dir(session_id) / "summary.txt"
        return {
            "meta": meta,
            "summary": summary_path.read_text(encoding="utf-8") if summary_path.is_file() else "",
            "duration_s": data.duration_s,
            "channels": _channel_catalog(data),
            "limits": LIMITS,
            "bms_fault_bits": {str(k): v for k, v in BMS_FAULT_BITS.items()},
            "has_track": bool(len(data.track_t)),
        }

    @app.get("/api/sessions/{session_id}/series")
    def series(session_id: str, ch_ids: str = Query("", alias="ch"), t0: float = 0.0,
               t1: Optional[float] = None, n: int = 1000):
        _finite(t0)
        data = session_data(session_id)
        ids = [c for c in ch_ids.split(",") if c][:MAX_SERIES_CHANNELS]
        n = min(max(n, 100), 8000)
        t1 = data.duration_s if t1 is None or not math.isfinite(t1) else t1
        out = {}
        for cid in ids:
            c = data.channels.get(cid)
            if c is None:
                continue
            t, v, raw = minmax(c.t, c.v, t0, t1, n, c.gap_s)
            out[cid] = {"t": _clean(t, 3), "v": _clean(v, 4), "raw": raw}
        return {"t0": t0, "t1": t1, "series": out}

    @app.get("/api/sessions/{session_id}/at")
    def at(session_id: str, t: float):
        _finite(t)
        data = session_data(session_id)
        values = {}
        for cid, c in data.channels.items():
            if len(c.t):
                value = value_at(c.t, c.v, t, 3.0 * c.gap_s)
                values[cid] = None if value is None else round(value, 4)
        return {"t": t, "values": values}

    @app.get("/api/sessions/{session_id}/track")
    def track(session_id: str):
        data = session_data(session_id)
        step = max(1, math.ceil(len(data.track_t) / MAX_TRACK_POINTS))
        sl = slice(None, None, step)
        return {"t": _clean(data.track_t[sl], 3), "lat": _clean(data.track_lat[sl], 7),
                "lon": _clean(data.track_lon[sl], 7), "speed": _clean(data.track_speed[sl], 2)}

    def track_of(data: SessionData) -> Track:
        return Track(data.track_t, data.track_lat, data.track_lon, data.track_speed)

    def gate_of(session_id: str, track: Track) -> Optional[Gate]:
        saved = store.meta(session_id).get("gate")
        return Gate.from_dict(saved) if saved else auto_gate(track)

    def report(session_id: str):
        data = session_data(session_id)
        track = track_of(data)
        return laps_report(data, track, gate_of(session_id, track))

    @app.get("/api/sessions/{session_id}/ghosts")
    def ghost_laps(session_id: str):
        """Laps of the other sessions of this PC ridden at the same place, timed at the
        finish line of this one (each session has its own), for the ghost of the animation."""
        gate = gate_of(session_id, track_of(session_data(session_id)))
        others = [] if gate is None else [m["id"] for m in store.sessions() if m["id"] != session_id and not m.get("sim_data")]
        return {"sessions": ghosts.laps(gate, [(i, store.session_dir(i)) for i in others])}

    @app.get("/api/sessions/{session_id}/motion")
    def motion(session_id: str):
        """The whole ride on a fixed grid, for the 3D animation: metres east / north
        of the first fix, heading, lean and the signals of its display."""
        data = session_data(session_id)
        track = track_of(data)
        out, circuit = frames(data, track)
        return {"lat0": track.lat0, "lon0": track.lon0, "k_lon": track.k, "k_lat": M_PER_DEG_LAT, "circuit": circuit,
                "lean_measured": measured_lean(data) is not None, **{k: _clean(v, 3) for k, v in out.items()}}

    @app.get("/api/circuits")
    def circuit_list():
        return {"circuits": circuits.names()}

    def circuit_of(circuit_id: str) -> dict:
        found = circuits.load(circuit_id)
        if found is None:
            raise StoreError(404, "Circuito desconocido")
        return found

    @app.get("/api/circuits/{circuit_id}")
    def circuit(circuit_id: str):
        """Road, kerbs and terrain of a circuit (circuits.py)."""
        return circuit_of(circuit_id)

    @app.get("/api/circuits/{circuit_id}/sample")
    def circuit_sample(circuit_id: str):
        """A made-up lap to look at the circuit, same shape as /motion. Not telemetry."""
        c = circuit_of(circuit_id)
        return {"lat0": c["lat0"], "lon0": c["lon0"], "circuit": {"id": c["id"], "dx": 0.0, "dy": 0.0}, "sample": True,
                **{k: _clean(v, 3) for k, v in circuits.sample_ride(c).items()}}

    @app.get("/api/bike-model")
    def bike_model():
        """The 3D bike. The team's design: never in the (public) repository, it comes
        from the team folder and a copy stays on this PC."""
        path = shared.model(BIKE_MODEL)
        if path is None:
            raise StoreError(404, "Sin modelo 3D en este PC ni en la carpeta del equipo")
        return FileResponse(path, media_type="model/gltf-binary")

    @app.get("/api/rider-model")
    def rider_model():
        """The rider with the team's suit and helmet, private like the bike. Without it
        (204) the animation uses the plain one of vendor/rider."""
        path = shared.model(RIDER_MODEL)
        return FileResponse(path, media_type="model/gltf-binary") if path else Response(status_code=204)

    @app.get("/api/sessions/{session_id}/laps")
    def laps(session_id: str):
        return report(session_id)

    @app.get("/api/sessions/{session_id}/lapcompare")
    def lapcompare(session_id: str, laps_q: str = Query("", alias="laps"), ref: Optional[int] = None):
        """Timed laps against the metres from the line, scaled to the reference
        lap (default: the best one); when `laps` is empty all timed laps, of a very
        long session the fastest MAX_LAPS (cut ones last)."""
        data = session_data(session_id)
        rep = report(session_id)
        timed = [l for l in rep["laps"] if l["kind"] == "lap"]
        if not timed:
            raise StoreError(400, "Esta sesión no tiene vueltas completas para comparar")
        try:
            wanted = {int(x) for x in laps_q.split(",") if x.strip()}
        except ValueError:
            raise StoreError(400, "Vueltas mal escritas: usa números separados por comas")
        ref_n = ref if ref is not None else min(normal_laps(timed), key=lambda l: l["time_s"])["n"]
        if ref_n not in {l["n"] for l in timed}:
            raise StoreError(400, f"La vuelta {ref_n} no existe en esta sesión")
        chosen = [l for l in timed if not wanted or l["n"] in wanted or l["n"] == ref_n]
        if not wanted and len(chosen) > MAX_LAPS:
            whole = {l["n"] for l in normal_laps(timed)}
            fastest = sorted(timed, key=lambda l: (l["n"] not in whole, l["time_s"]))[:MAX_LAPS]
            keep = {ref_n, *(l["n"] for l in fastest)}
            chosen = [l for l in timed if l["n"] in keep]
        if len(chosen) > MAX_LAPS + 1:
            raise StoreError(400, f"Como mucho {MAX_LAPS} vueltas a la vez")
        res = lap_traces(data, track_of(data), chosen, ref_n)
        if res is None:
            raise StoreError(400, "La vuelta de referencia no tiene trazada GPS suficiente")
        return {
            "ref_n": res["ref_n"], "step_m": res["step_m"], "length_m": round(res["length_m"], 1),
            "d": _clean(res["d"], 1), "lat": _clean(res["lat"], 7), "lon": _clean(res["lon"], 7),
            "laps": [{"n": l["n"], "t0": round(l["t0"], 3), "time_s": round(l["time_s"], 3),
                      "length_m": round(l["length_m"], 1), "t": _clean(l["t"], 3),
                      "delta_s": _clean(l["delta_s"], 3),
                      "series": {k: _clean(v, 3) for k, v in l["series"].items()}} for l in res["laps"]],
        }

    @app.put("/api/sessions/{session_id}/gate")
    def set_gate(session_id: str, req: GateRequest):
        _finite(req.lat, req.lon)
        ridden = track_of(session_data(session_id))
        if len(ridden) and ridden.distance_m(req.lat, req.lon) > MAX_GATE_M:
            raise StoreError(400, "Ese punto está lejos de la trazada: marca la meta sobre ella")
        gate = manual_gate(ridden, req.lat, req.lon)
        if gate is None:
            raise StoreError(400, "Esta grabación no tiene trazada GPS para poner la meta")
        before = store.meta(session_id)
        shared.record_edit(before, store.update_meta(session_id, "gate", gate.to_dict()))
        return report(session_id)

    @app.delete("/api/sessions/{session_id}/gate")
    def reset_gate(session_id: str):
        before = store.meta(session_id)
        shared.record_edit(before, store.update_meta(session_id, "gate", None))
        return report(session_id)

    @app.get("/api/sessions/{session_id}/files")
    def files(session_id: str):
        folder = store.session_dir(session_id)
        return {"files": [{"name": n, "size_B": (folder / n).stat().st_size} for n in store.list_files(session_id)]}

    @app.get("/api/sessions/{session_id}/files/{name}")
    def download(session_id: str, name: str):
        return FileResponse(store.file_path(session_id, name), filename=name)

    @app.get("/api/sessions/{session_id}/zip")
    def download_zip(session_id: str):
        folder = store.session_dir(session_id)
        fd, tmp = tempfile.mkstemp(suffix=".zip")
        os.close(fd)
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for name in store.list_files(session_id):
                zf.write(folder / name, f"{session_id}/{name}")
        return FileResponse(tmp, filename=f"{session_id}.zip", background=BackgroundTask(os.remove, tmp))

    @app.get("/api/{rest:path}")
    def api_not_found(rest: str):
        raise HTTPException(404, "No existe")

    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    return app
