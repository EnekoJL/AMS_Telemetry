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
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from AMS_Parser.log_format import BMS_FAULT_BITS
from AMS_Viewer import channels as ch
from AMS_Viewer.data import SessionCache, SessionData
from AMS_Viewer.decimate import minmax, value_at
from AMS_Viewer.lapcompare import MAX_LAPS, lap_traces
from AMS_Viewer.laps import Gate, Track, auto_gate, manual_gate
from AMS_Viewer.limits import LIMITS
from AMS_Viewer import pulls as pulls_mod
from AMS_Viewer.stats import laps_report, session_energy
from AMS_Viewer.store import Store, StoreError

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
MAX_SERIES_CHANNELS = 64
MAX_TRACK_POINTS = 20_000

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")


def _clean(arr: np.ndarray, digits: int) -> List[Optional[float]]:
    """numpy -> JSON list: rounded, NaN -> null (JSON has no NaN)."""
    a = np.round(np.asarray(arr, dtype=np.float64), digits)
    out = a.tolist()
    for i in np.flatnonzero(~np.isfinite(a)):
        out[i] = None
    return out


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


class GateRequest(BaseModel):
    lat: float
    lon: float


def create_app(logs_root: Path, max_upload_B: int = 512 << 20) -> FastAPI:
    store = Store(logs_root, max_upload_B)
    cache = SessionCache()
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

    @app.get("/api/sessions")
    def list_sessions():
        return store.list()

    @app.post("/api/sessions", status_code=201)
    def upload(request: Request, file: UploadFile = File(...)):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > max_upload_B + 64 * 1024:
            raise StoreError(413, f"Fichero demasiado grande (máx. {max_upload_B >> 20} MiB)")
        session_id, existed = store.create(file.filename or "", file.file)
        return {"id": session_id, "existed": existed}

    @app.post("/api/sessions/import", status_code=201)
    def import_loose(req: ImportRequest):
        session_id, existed = store.import_loose(req.name)
        return {"id": session_id, "existed": existed}

    @app.get("/api/setups")
    def setups():
        return {"setups": store.setups()}

    @app.put("/api/sessions/{session_id}/setup")
    def set_setup(session_id: str, req: SetupRequest):
        data = req.model_dump() if hasattr(req, "model_dump") else req.dict()
        clean = {k: (v.strip() if isinstance(v, str) else v) for k, v in data.items()}
        return store.set_setup(session_id, clean).get("setup") or {}

    @app.get("/api/sessions/{session_id}")
    def session_meta(session_id: str):
        meta = store.meta(session_id)
        data = session_data(session_id)
        n_pulls = len(pulls_mod.find_pulls(data))
        if meta.get("pulls_n") != n_pulls:          # shown in the sessions table
            meta = store.update_meta(session_id, "pulls_n", n_pulls)
        used = session_energy(data)                 # Ah / kWh in the sessions table
        if meta.get("energy") != used:
            meta = store.update_meta(session_id, "energy", used)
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
        data = session_data(session_id)
        values = {}
        for cid, c in data.channels.items():
            if len(c.t):
                value = value_at(c.t, c.v, t, 3.0 * c.gap_s)
                values[cid] = None if value is None else round(value, 4)
        return {"t": t, "values": values}

    @app.get("/api/sessions/{session_id}/pulls")
    def pulls(session_id: str):
        """Full-throttle pulls, each signal averaged per rpm bin (Contra rpm view)."""
        out = []
        for p in pulls_mod.find_pulls(session_data(session_id)):
            out.append({**{k: p[k] for k in ("n", "rpm_start", "rpm_max")},
                        "t0": round(p["t0"], 3), "t1": round(p["t1"], 3),
                        "vbat_start": None if p["vbat_start"] is None else round(p["vbat_start"], 1),
                        "vbat_min": None if p["vbat_min"] is None else round(p["vbat_min"], 1),
                        "rpm": p["rpm"],
                        "series": {k: _clean(v, 3) for k, v in p["series"].items()}})
        return {"step_rpm": pulls_mod.RPM_STEP, "pulls": out}

    @app.get("/api/sessions/{session_id}/track")
    def track(session_id: str):
        data = session_data(session_id)
        step = max(1, math.ceil(len(data.track_t) / MAX_TRACK_POINTS))
        sl = slice(None, None, step)
        return {"t": _clean(data.track_t[sl], 3), "lat": _clean(data.track_lat[sl], 7),
                "lon": _clean(data.track_lon[sl], 7), "speed": _clean(data.track_speed[sl], 2)}

    def track_of(data: SessionData) -> Track:
        return Track(data.track_t, data.track_lat, data.track_lon, data.track_speed)

    def report(session_id: str):
        data = session_data(session_id)
        track = track_of(data)
        saved = store.meta(session_id).get("gate")
        gate = Gate.from_dict(saved) if saved else auto_gate(track)
        return laps_report(data, track, gate)

    @app.get("/api/sessions/{session_id}/laps")
    def laps(session_id: str):
        return report(session_id)

    def default_ref(timed):
        """Fastest lap of normal length (a cut lap, e.g. through the pits, is not a reference)."""
        km = sorted(l["distance_km"] or 0.0 for l in timed)
        median = km[len(km) // 2]
        normal = [l for l in timed if abs((l["distance_km"] or 0.0) - median) <= 0.1 * median] or timed
        return min(normal, key=lambda l: l["time_s"])["n"]

    @app.get("/api/sessions/{session_id}/lapcompare")
    def lapcompare(session_id: str, laps_q: str = Query("", alias="laps"), ref: Optional[int] = None):
        """Timed laps against the metres from the line, scaled to the reference
        lap (default: the best one); all timed laps when `laps` is empty."""
        data = session_data(session_id)
        rep = report(session_id)
        timed = [l for l in rep["laps"] if l["kind"] == "lap"]
        if not timed:
            raise StoreError(400, "Esta sesión no tiene vueltas completas para comparar")
        try:
            wanted = {int(x) for x in laps_q.split(",") if x.strip()}
        except ValueError:
            raise StoreError(400, "Vueltas mal escritas: usa números separados por comas")
        ref_n = ref if ref is not None else default_ref(timed)
        if ref_n not in {l["n"] for l in timed}:
            raise StoreError(400, f"La vuelta {ref_n} no existe en esta sesión")
        chosen = [l for l in timed if not wanted or l["n"] in wanted or l["n"] == ref_n]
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
        gate = manual_gate(track_of(session_data(session_id)), req.lat, req.lon)
        if gate is None:
            raise StoreError(400, "Esta grabación no tiene trazada GPS para poner la meta")
        store.update_meta(session_id, "gate", gate.to_dict())
        return report(session_id)

    @app.delete("/api/sessions/{session_id}/gate")
    def reset_gate(session_id: str):
        store.update_meta(session_id, "gate", None)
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
