// GPS track on a plain background (works offline), coloured by speed
// (blue = slow -> green -> red = fast). Finish line, selected lap,
// cursor marker. Optional satellite layer.
//
// Rotation (Leaflet has none): the map element is made square (the diagonal
// of its frame, so no corner is ever empty) and turned with a CSS transform.
// Mouse positions are rotated back in mouseEventToContainerPoint (every
// Leaflet click / wheel / hover goes through it) and dragging is done here,
// with the mouse movement rotated into the map frame. Leaflet's own controls
// would turn with the map, so zoom, scale and attribution live outside it.
import { RAMP_CSS, rampColor } from "./format.js";
import { tvZoom } from "./state.js";

const BINS = 24;
const BREAK_GAP_S = 2.0;       // no line across a GPS outage longer than this
const M_PER_DEG_LAT = 110540;
const M_PER_DEG_LON_EQ = 111320;

const MAX_ZOOM = 22;   // ~4 cm per pixel: zoom on a corner or the start line

export class TrackMap {
  constructor(el, { onPick }) {
    this.el = el;
    this.wrap = el.parentElement;
    this.onPick = onPick;
    this.rot = 0;
    this.map = L.map(el, { zoomControl: false, attributionControl: false, dragging: false, zoomSnap: 0.25, maxZoom: MAX_ZOOM });
    L.control.scale({ imperial: false, position: "bottomright" }).addTo(this.map);
    this.patchMouse();
    this.enableDrag();
    this.trackLayer = L.layerGroup().addTo(this.map);
    this.lapLayer = L.layerGroup().addTo(this.map);
    this.gateLayer = L.layerGroup().addTo(this.map);
    this.marker = null;
    this.track = null;
    this.picking = null;
    this.sized = false;
    this.satellite = L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      // Esri has photos down to z19 almost everywhere (z20 in some places):
      // beyond that the z19 tiles are scaled up instead of "no data" tiles.
      { maxNativeZoom: 19, maxZoom: MAX_ZOOM });
    this.satStatus = document.getElementById("sat-status");
    this.satellite.on("tileerror", () => { this.satStatus.textContent = "sin conexión"; });
    this.satellite.on("tileload", () => { this.satStatus.textContent = ""; });
    this.map.on("click", (e) => this.onMapClick(e));
    this.map.setView([41.47, -4.99], 15);
  }

  /** track: {t, lat, lon, speed} (fix-valid points only). */
  setTrack(track) {
    this.map.invalidateSize();
    this.trackLayer.clearLayers();
    this.lapLayer.clearLayers();
    this.marker?.remove();
    this.marker = null;
    const n = track && track.t ? track.t.length : 0;
    document.getElementById("no-track").hidden = n > 1;
    document.getElementById("speed-legend").hidden = n <= 1;
    this.track = n > 1 ? track : null;
    if (!this.track) return;

    let lo = Infinity, hi = -Infinity;
    for (const s of track.speed) if (s !== null) { lo = Math.min(lo, s); hi = Math.max(hi, s); }
    this.lo = lo;
    this.span = Math.max(hi - lo, 1);
    this.drawRuns(this.trackLayer, 0, n, 1);
    this.marker = L.circleMarker([track.lat[0], track.lon[0]], {
      radius: 7, color: "#fff", weight: 2.5, fillColor: "#ff7a1a", fillOpacity: 1, interactive: false,
    }).addTo(this.map);
    document.getElementById("speed-legend").innerHTML =
      `<div>Velocidad GPS</div><div class="ramp" style="background:${RAMP_CSS}"></div>` +
      `<div class="ends"><span>${lo.toFixed(0)}</span><span>${hi.toFixed(0)} km/h</span></div>`;
    this.sized = false;
    this.fit();
  }

  /** Dark casing + speed-coloured runs of the points [i0, i1). */
  drawRuns(layer, i0, i1, opacity) {
    const tr = this.track;
    const binOf = (s) => Math.min(BINS - 1, Math.floor(((s ?? this.lo) - this.lo) / this.span * BINS));
    const pt = (i) => [tr.lat[i], tr.lon[i]];
    const casing = [];
    let seg = [pt(i0)];
    for (let i = i0 + 1; i < i1; i++) {
      if (tr.t[i] - tr.t[i - 1] > BREAK_GAP_S) { casing.push(seg); seg = []; }
      seg.push(pt(i));
    }
    casing.push(seg);
    L.polyline(casing, { color: "#0b1016", weight: 9, opacity: 0.6 * opacity, interactive: false, casing: true }).addTo(layer);
    let start = i0;
    for (let i = i0 + 1; i <= i1; i++) {
      const gap = i < i1 && tr.t[i] - tr.t[i - 1] > BREAK_GAP_S;
      if (i === i1 || gap || binOf(tr.speed[i]) !== binOf(tr.speed[start])) {
        const run = [];
        for (let k = start; k < (gap ? i : Math.min(i + 1, i1)); k++) run.push(pt(k));
        if (run.length > 1) {
          L.polyline(run, { color: rampColor((binOf(tr.speed[start]) + 0.5) / BINS), weight: 4.5, opacity })
            .on("click", (e) => { if (!this.picking && !this.justDragged) { L.DomEvent.stop(e); this.pickTime(e.latlng); } })
            .addTo(layer);
        }
        start = i;
      }
    }
  }

  /** Highlight one lap; the rest of the track fades. null = whole session. */
  setLap(lap) {
    this.lapLayer.clearLayers();
    if (!this.track) return;
    this.trackLayer.eachLayer((l) => l.setStyle({ opacity: lap ? 0.16 : (l.options.casing ? 0.6 : 1) }));
    if (!lap) return;
    const i0 = this.indexAt(lap.t0), i1 = Math.min(this.indexAt(lap.t1) + 2, this.track.t.length);
    if (i1 - i0 > 1) this.drawRuns(this.lapLayer, i0, i1, 1);
  }

  /** Finish line: a short chequered line across the track. */
  setGate(gate) {
    this.gateLayer.clearLayers();
    if (!gate) return;
    const h = gate.heading_deg * Math.PI / 180;
    const kLon = M_PER_DEG_LON_EQ * Math.cos(gate.lat * Math.PI / 180);
    const w = gate.half_width_m;
    const east = Math.cos(h) * w, north = -Math.sin(h) * w;     // riding direction turned 90 degrees
    const a = [gate.lat + north / M_PER_DEG_LAT, gate.lon + east / kLon];
    const b = [gate.lat - north / M_PER_DEG_LAT, gate.lon - east / kLon];
    L.polyline([a, b], { color: "#fff", weight: 7, opacity: 1, interactive: false }).addTo(this.gateLayer);
    L.polyline([a, b], { color: "#0b1016", weight: 7, dashArray: "4 4", interactive: false }).addTo(this.gateLayer);
  }

  /** The next click on the map sets the finish line: cb(lat, lon). */
  startPick(cb) {
    this.picking = cb;
    document.getElementById("map-wrap").classList.add("picking");
    document.getElementById("pick-hint").hidden = false;
  }

  stopPick() {
    this.picking = null;
    document.getElementById("map-wrap").classList.remove("picking");
    document.getElementById("pick-hint").hidden = true;
  }

  onMapClick(e) {
    if (!this.picking || this.justDragged) return;
    const cb = this.picking;
    this.stopPick();
    cb(e.latlng.lat, e.latlng.lng);
  }

  indexAt(t) {
    const ts = this.track.t;
    let lo = 0, hi = ts.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (ts[mid] <= t) lo = mid; else hi = mid - 1;
    }
    return lo;
  }

  /** Nearest track point to a clicked position -> its time. */
  pickTime(latlng) {
    if (!this.track) return;
    const k = Math.cos(latlng.lat * Math.PI / 180);
    let best = 0, bestD = Infinity;
    for (let i = 0; i < this.track.t.length; i++) {
      const dy = this.track.lat[i] - latlng.lat, dx = (this.track.lon[i] - latlng.lng) * k;
      const d = dx * dx + dy * dy;
      if (d < bestD) { bestD = d; best = i; }
    }
    this.onPick(this.track.t[best]);
  }

  setCursor(t) {
    if (!this.track || !this.marker || t === null) return;
    const i = this.indexAt(t);
    this.marker.setLatLng([this.track.lat[i], this.track.lon[i]]);
  }

  /** Zoom and centre so the track fills the visible frame, whatever the rotation. */
  fit() {
    if (!this.track) return;
    const w = this.wrap.clientWidth, h = this.wrap.clientHeight;
    if (!w || !h) return;                                         // hidden: fit when shown
    this.applyGeometry();
    const z0 = 16, a = this.rot * Math.PI / 180, pad = 36;
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    const pts = this.track.lat.map((la, i) => this.map.project([la, this.track.lon[i]], z0));
    for (const p of pts) {
      const x = p.x * Math.cos(a) - p.y * Math.sin(a), y = p.x * Math.sin(a) + p.y * Math.cos(a);
      minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y);
    }
    const scale = Math.min((w - 2 * pad) / Math.max(maxX - minX, 1), (h - 2 * pad) / Math.max(maxY - minY, 1));
    const zoom = Math.floor((z0 + Math.log2(scale)) * 4) / 4;
    const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;           // back to the unrotated frame
    const centre = L.point(cx * Math.cos(-a) - cy * Math.sin(-a), cx * Math.sin(-a) + cy * Math.cos(-a));
    this.map.setView(this.map.unproject(centre, z0), Math.min(zoom, 19), { animate: false });
    this.sized = true;
  }

  setSatellite(on) {
    if (on) this.satellite.addTo(this.map);
    else { this.satellite.remove(); this.satStatus.textContent = ""; }
    document.getElementById("map-attrib").hidden = !on;
  }

  // ---- rotation ----------------------------------------------------------------

  /** deg: clockwise turn of the map on screen (0 = north up). */
  setRotation(deg) {
    this.rot = ((Math.round(deg) % 360) + 540) % 360 - 180;   // -180 .. 179
    if (this.rot === -180) this.rot = 180;
    this.applyGeometry();
    this.sized = false;
    this.fit();
  }

  applyGeometry() {
    const w = this.wrap.clientWidth, h = this.wrap.clientHeight;
    const s = this.el.style;
    this.wrap.classList.toggle("rotated", this.rot !== 0);
    if (!this.rot || !w || !h) {
      s.width = s.height = s.left = s.top = s.transform = "";
    } else {
      const d = Math.ceil(Math.hypot(w, h));
      s.width = s.height = `${d}px`;
      s.left = `${(w - d) / 2}px`;
      s.top = `${(h - d) / 2}px`;
      s.transform = `rotate(${this.rot}deg)`;
    }
    this.map.invalidateSize({ pan: false });
  }

  /** Screen point -> map container point, undoing the rotation. */
  patchMouse() {
    const map = this.map;
    const plain = map.mouseEventToContainerPoint.bind(map);
    map.mouseEventToContainerPoint = (e) => {
      if (!this.rot) return plain(e);
      const r = this.el.getBoundingClientRect();
      const a = -this.rot * Math.PI / 180;
      const dx = (e.clientX - (r.left + r.width / 2)) / tvZoom, dy = (e.clientY - (r.top + r.height / 2)) / tvZoom;
      return L.point(dx * Math.cos(a) - dy * Math.sin(a) + this.el.offsetWidth / 2,
                     dx * Math.sin(a) + dy * Math.cos(a) + this.el.offsetHeight / 2);
    };
  }

  /** Drag to pan, with the mouse movement turned into the map frame. */
  enableDrag() {
    let last = null, moved = 0;
    const move = (e) => {
      const a = -this.rot * Math.PI / 180;
      const dx = (e.clientX - last.x) / tvZoom, dy = (e.clientY - last.y) / tvZoom;
      last = { x: e.clientX, y: e.clientY };
      moved += Math.abs(dx) + Math.abs(dy);
      this.map.panBy(L.point(-(dx * Math.cos(a) - dy * Math.sin(a)), -(dx * Math.sin(a) + dy * Math.cos(a))), { animate: false });
    };
    const up = () => {
      document.removeEventListener("mousemove", move);
      document.removeEventListener("mouseup", up);
      this.wrap.classList.remove("dragging");
      if (moved > 4) { this.justDragged = true; setTimeout(() => { this.justDragged = false; }, 0); }
    };
    this.el.addEventListener("mousedown", (e) => {
      if (e.button !== 0 || e.target.closest(".leaflet-control")) return;
      last = { x: e.clientX, y: e.clientY };
      moved = 0;
      this.wrap.classList.add("dragging");
      document.addEventListener("mousemove", move);
      document.addEventListener("mouseup", up);
      e.preventDefault();
    });
  }

  zoomBy(step) { this.map.setZoom(this.map.getZoom() + step); }

  invalidate() {
    if (!this.wrap.clientWidth || !this.wrap.clientHeight) return;
    this.applyGeometry();
    if (!this.sized) this.fit();
  }
}
