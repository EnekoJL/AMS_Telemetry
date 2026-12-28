// Animation: the 3D bike rides the recorded lap, leaning as the GPS says
// (motion.py), in the place of the map. The charts and the values strip
// follow it; with it paused, it follows the cursor of the charts.
import { api } from "./api.js";
import { escapeHtml, fmtLap, fmtTime, limitClass, limitFor } from "./format.js";
import { projectTrack } from "./lap_map.js";
import { lapAt, lapName } from "./laps.js";
import { layout } from "./layout.js";
import { advance, playWindow, sampleRide } from "./ride.js";
import { riderMoves } from "./rider_pose.js";
import { on, state } from "./state.js";

const RATES = [0.25, 0.5, 1, 2, 4];
const RIDER_KEY = "ams.rider";
const SYNC_MS = 100;            // charts and values: 10 times a second while playing
const MIN_FRAME_MS = 12;       // 60 to 80 pictures a second are enough: a 144 Hz screen gets one of every two
const MAP = { width: 170, maxHeight: 130, pad: 10 };
const GAUGE = 60;               // degrees at the ends of the lean gauge
const DIAL_RPM = 7000;          // end of the rev counter; its red part starts at the red limit
const FULL_TORQUE = 100, FULL_POWER = 40;      // Nm and kW of a full bar (peaks of the motor guide)
const TEMPS = [["motor_C", "Motor", "inverter.motor_temp_C", 120], ["inverter_C", "Inversor", "inverter.heatsink_temp_C", 90],
               ["battery_C", "Batería", "bms.ntc_max_C", 60]];        // signal, label, channel (its limits), °C of a full bar

const DIAL = "M32.5 107.5 A53 53 0 1 1 107.5 107.5";       // 270 degrees, open at the bottom
const bar = (name, label) => `<div class="an-row an-${name}"><span>${label}</span><em><i></i></em><b class="num">—</b></div>`;

export class Animation {
  constructor(el, { onTime, onClose, toast }) {
    Object.assign(this, { el, onTime, onClose, toast });
    this.scene = null;
    this.ride = null;
    this.sample = null;         // circuit shown with a made-up lap instead of the session
    this.circuits = new Map();
    this.t = 0;
    this.rate = 1;
    this.playing = false;
    this.last = null;           // time stamp of the last picture
    this.synced = 0;
    this.camera = "tras";
    on("cursor", () => { if (this.open && !this.playing && !this.sample && state.cursorT !== null) this.seek(state.cursorT); });
    on("theme", () => { if (this.scene) { this.scene.applyTheme(); this.paint(0); } });
    new ResizeObserver(() => this.resize()).observe(el);
    document.addEventListener("visibilitychange", () => { this.last = null; });
  }

  get open() { return !this.el.hidden; }
  $(sel) { return this.el.querySelector(sel); }

  async show() {
    const id = state.sessionId;
    this.el.hidden = false;
    if (!this.scene) {
      this.build();
      try {
        const { BikeScene, CAMERAS } = await import("./bike3d.js");
        this.scene = new BikeScene(this.$("canvas"));
        this.$(".an-cams").innerHTML = Object.entries(CAMERAS).map(([k, c]) => `<button class="small" data-cam="${k}" aria-pressed="${k === this.camera}">${c.label}</button>`).join("");
      } catch (err) {
        console.warn("3D", err);
        this.toast("Este navegador no puede dibujar en 3D", true);
        this.onClose();
        return;
      }
      this.setRider(localStorage.getItem(RIDER_KEY) !== "0");
      this.scene.rider.load(this.scene.renderer, "/api/rider-model").then(() => this.paint(0)).catch(() => {});
      this.scene.loadModel("/api/bike-model").then(() => this.paint(0))
        .catch(() => { this.$(".an-note").hidden = false; });
    }
    try {
      const sample = this.sample;
      const ride = await (sample ? api.circuitSample(sample) : api.motion(id));
      const cid = ride.circuit?.id;
      if (cid && !this.circuits.has(cid)) this.circuits.set(cid, await api.circuit(cid));
      if (state.sessionId !== id || !this.open || this.sample !== sample) return;      // something else was opened meanwhile
      if (!ride.t.some((_, i) => ride.heading_deg[i] !== null)) throw new Error("Esta grabación no tiene recorrido GPS para animar");
      this.ride = Object.assign(ride, riderMoves(ride));
    } catch (err) {
      this.toast(err.message, true);
      this.onClose();
      return;
    }
    this.setLap();
    this.play();
  }

  hide() {
    this.pause();
    this.el.hidden = true;
  }

  /** Session closed or changed: nothing of the old one stays. */
  reset() {
    this.pause();
    this.sample = null;
    if (this.scene) this.$(".an-circuit").value = "";
    this.ride = null;
  }

  /** The lap chosen in the tower (it repeats), else the whole session. */
  setLap() {
    if (!this.ride) return;
    if (this.sample && !this.ride.sample) return;            // still loading
    this.window = this.sample ? { ...playWindow(this.ride, null), loop: true } : playWindow(this.ride, state.selectedLap);
    const { t0, t1 } = this.window;
    const g = state.laps?.gate, r = this.ride;
    const circuit = this.circuits.get(r.circuit?.id) ?? null;
    this.$(".an-sample").hidden = !this.sample;
    // a RaceBox session has GPS and lean only: no empty bars
    const has = (...keys) => keys.some((k) => r[k]?.some((v) => v !== null));
    this.$(".an-engine").hidden = !this.sample && !has("throttle_pct", "torque_Nm", "power_kW");
    this.$(".an-temps").hidden = !this.sample && !has(...TEMPS.map(([k]) => k), "pack_V", "battery_A");
    this.$(".an-rpm").hidden = !this.sample && !has("rpm");
    this.$(".an-dial").classList.toggle("no-rpm", this.$(".an-rpm").hidden);
    this.$(".an-lean small").textContent = r.lean_measured ? "inclinación" : "inclinación est.";
    this.$(".an-lean").title = r.lean_measured ? "Medida por el RaceBox" : "Estimada con el GPS (velocidad y curva): no cuenta cómo se descuelga el piloto";
    this.scene.setTrack(r, this.window, this.sample ? { x: circuit.x[0], y: circuit.y[0] } : g && { x: (g.lon - r.lon0) * r.k_lon, y: (g.lat - r.lat0) * r.k_lat, heading_deg: g.heading_deg }, circuit);
    const bar = this.$(".an-pos");
    bar.min = t0;
    bar.max = t1;
    this.drawMap();
    const c = this.sample ? null : state.cursorT;
    this.t = c !== null && c > t0 && c < t1 ? c : this.sample || state.selectedLap ? t0 : this.start();
    this.resize();
    if (!this.playing) this.tell();
  }

  /** The charts follow, unless what is played is not of this session. */
  tell() { if (!this.sample) this.onTime(this.t); }

  async setSample(id) {
    if ((id || null) === this.sample) return;
    this.pause();
    this.sample = id || null;
    this.$(".an-circuit").value = id || "";
    await this.show();
  }

  /** Whole session: start when the bike first moves, not in the box. */
  start() {
    const i = this.ride.heading_deg.findIndex((h) => h !== null);
    return Math.max(this.ride.t[Math.max(i, 0)] - 1, this.window.t0);
  }

  // ---- playback -----------------------------------------------------------------

  play() {
    if (!this.ride || this.playing) return;
    if (this.t >= this.window.t1 - 0.05) this.t = this.window.t0;
    this.playing = true;
    this.last = null;
    this.icons();
    requestAnimationFrame((now) => this.tick(now));
  }

  pause() {
    if (this.playing && this.ride) this.tell();              // the charts stop at this very instant
    this.playing = false;
    if (this.scene) this.icons();
  }

  toggle() { if (this.playing) this.pause(); else this.play(); }

  tick(now) {
    if (!this.playing || !this.open) return;
    if (this.last !== null && now - this.last < MIN_FRAME_MS) { requestAnimationFrame((n) => this.tick(n)); return; }
    const dt = this.last === null ? 0 : Math.min((now - this.last) / 1000, 0.25);
    this.last = now;
    const next = advance(this.t, dt, this.rate, this.window);
    const jump = next === null || next < this.t;
    this.t = next ?? this.window.t1;
    this.paint(jump ? 0 : dt * Math.max(this.rate, 1));
    if (now - this.synced >= SYNC_MS || next === null) {
      this.synced = now;
      this.tell();
    }
    if (next === null) this.pause();
    else requestAnimationFrame((n) => this.tick(n));
  }

  /** Paused: show the instant t. */
  seek(t) {
    if (!this.ride) return;
    this.t = Math.min(Math.max(t, this.window.t0), this.window.t1);
    if (!this.playing) this.paint(0);
  }

  // ---- drawing --------------------------------------------------------------------

  paint(dt) {
    if (!this.ride || !this.scene || !this.open) return;
    const s = sampleRide(this.ride, this.t);
    this.scene.draw(s, dt);
    const num = (v, d = 0) => (v === null ? "—" : v.toFixed(d));
    this.$(".an-speed b").textContent = num(s.speed_kmh);
    const lean = s.lean_deg;
    this.$(".an-lean b").textContent = lean === null ? "—" : `${Math.abs(Math.round(lean))}°`;
    this.$(".an-side").textContent = lean === null || Math.abs(lean) < 3 ? "" : lean > 0 ? "derecha" : "izquierda";
    this.$(".an-needle").setAttribute("transform", `rotate(${Math.min(Math.max(lean ?? 0, -GAUGE), GAUGE)} 50 52)`);
    this.$(".an-revs").style.strokeDashoffset = 100 - 100 * Math.min(Math.max((s.rpm ?? 0) / DIAL_RPM, 0), 1);
    this.$(".an-rpm").textContent = `${num(s.rpm ?? null)} rpm`;
    this.bar("gas", s.throttle_pct, 100, (v) => `${num(v)} %`);
    this.bar("torque", s.torque_Nm, FULL_TORQUE, (v) => `${num(v)} Nm`);
    this.bar("power", s.power_kW, FULL_POWER, (v) => `${num(v, 1)} kW`);
    for (const [key, , channel, full] of TEMPS) {
      this.bar(key, s[key], full, (v) => `${num(v)}°`);
      this.$(`.an-${key}`).dataset.state = limitClass(channel, s[key]);
    }
    this.bar("pack", s.pack_V, 126, (v) => `${num(v, 1)} V`);
    this.$(".an-amps").textContent = s.battery_A === null || s.battery_A === undefined ? "— A" : `${num(s.battery_A)} A`;
    const slope = s.slope_pct ?? null;
    this.$(".an-slope").textContent = slope === null ? "" : `${Math.abs(slope) < 0.5 ? "→" : slope > 0 ? "↗" : "↘"} ${Math.abs(slope).toFixed(1)} %`;
    const lap = this.sample ? null : lapAt(this.t);
    this.$(".an-clock").textContent = lap ? fmtLap(this.t - lap.t0) : fmtTime(this.t, 1);
    this.$(".an-clock-lap").textContent = lap ? lapName(lap) : this.sample ? "Muestra" : "Sesión";
    this.$(".an-lap").textContent = lap ? `${lapName(lap)} · ${fmtLap(this.t - lap.t0)}` : fmtTime(this.t, 2);
    this.$(".an-pos").value = this.t;
    const p = this.mapPoints?.[Math.round(((this.t - this.ride.t[0]) / (this.ride.t.at(-1) - this.ride.t[0])) * (this.ride.t.length - 1))];
    const dot = this.$(".an-map circle");
    if (p && dot) { dot.setAttribute("cx", p[0]); dot.setAttribute("cy", p[1]); }
  }

  /** A bar of the display; negative (the motor brakes) fills it in another colour. */
  bar(name, v, full, text) {
    const el = this.$(`.an-${name}`);
    const none = v === null || v === undefined;
    el.querySelector("i").style.width = `${none ? 0 : Math.min(Math.abs(v) / full, 1) * 100}%`;
    el.classList.toggle("regen", !none && v < 0);
    el.querySelector("b").textContent = none ? "—" : text(v);
  }

  /** Small map of the played part, turned like the main one. */
  drawMap() {
    const r = this.ride;
    const shown = r.t.map((t, i) => t >= this.window.t0 && t <= this.window.t1 && r.heading_deg[i] !== null);
    // metres -> the degrees projectTrack takes, near the equator (cos = 1)
    const { height, points } = projectTrack(r.y.map((v, i) => (shown[i] ? v / 1e6 : null)), r.x.map((v, i) => (shown[i] ? v / 1e6 : null)), layout.mapRotation || 0, MAP);
    this.mapPoints = points;
    let d = "", pen = "M";
    points.forEach((p) => { if (!p) { pen = "M"; return; } d += `${pen}${p[0].toFixed(1)} ${p[1].toFixed(1)}`; pen = "L"; });
    this.$(".an-map").innerHTML = `<svg viewBox="0 0 ${MAP.width} ${height.toFixed(1)}" width="${MAP.width}" height="${height.toFixed(1)}"><path d="${d}"/><circle r="5" cx="-20" cy="-20"/></svg>`;
  }

  resize() {
    if (!this.scene || !this.open) return;
    const { clientWidth: w, clientHeight: h } = this.$(".an-stage");
    if (!w || !h) return;
    this.scene.resize(w, h);
    this.paint(0);
  }

  // ---- controls ---------------------------------------------------------------------

  icons() {
    this.$(".an-play").textContent = this.playing ? "❚❚" : "▶";
    this.$(".an-play").title = this.playing ? "Pausa (espacio)" : "Reproducir (espacio)";
  }

  setRider(on) {
    this.rider = on;
    localStorage.setItem(RIDER_KEY, on ? "1" : "0");
    this.scene.showRider(on);
    this.$(".an-rider").setAttribute("aria-pressed", on);
    this.paint(0);
  }

  toggleFull(force) {
    const full = force ?? !this.el.classList.contains("full");
    this.el.classList.toggle("full", full);
    this.el.parentElement.classList.toggle("map-full", full);
    this.$(".an-full").textContent = full ? "✕" : "⤢";
    document.body.style.overflow = full ? "hidden" : "";
  }

  build() {
    this.el.innerHTML = `
      <div class="an-stage"><canvas></canvas>
        <div class="an-map"></div>
        <div class="map-tools"><div class="seg an-cams"></div>
          <button class="small an-rider" title="Muñeco orientativo: su postura sale de la inclinación, la velocidad y la frenada, no está grabada">Piloto</button>
          <button class="small an-full" title="Pantalla completa (Esc para volver)">⤢</button>
          <button class="small an-close" title="Volver al mapa (A)">Ver mapa</button></div>
        <div class="an-top"><span class="an-clock-lap"></span><b class="num an-clock">—</b><span class="an-slope num" title="Pendiente de la pista (modelo de alturas del IGN)"></span></div>
        <div class="an-temps">${TEMPS.map(([key, label]) => bar(key, label)).join("")}
          <hr>${bar("pack", "Pack")}<div class="an-row"><span>Corriente</span><b class="num an-amps">—</b></div></div>
        <div class="an-hud">
          <div class="an-lean">
            <svg viewBox="0 0 100 56"><path d="M10.2 29 A46 46 0 0 1 89.8 29"/><g class="an-needle"><line x1="50" y1="52" x2="50" y2="12"/></g></svg>
            <b class="num">—</b><span class="an-side"></span><small></small></div>
          <div class="an-engine">${bar("gas", "Puño")}${bar("torque", "Par")}${bar("power", "Potencia")}</div>
        </div>
        <div class="an-dial"><svg viewBox="0 0 140 140">
            <path class="bg" pathLength="100" d="${DIAL}"/><path class="red" pathLength="100" d="${DIAL}"/><path class="an-revs" pathLength="100" d="${DIAL}"/></svg>
          <div class="an-speed"><b class="num">—</b><span>km/h</span><small class="num an-rpm"></small></div></div>
        <div class="an-sample" hidden>Vuelta de muestra para ver el circuito: no es telemetría</div>
        <div class="an-note" hidden>Moto simplificada: falta el modelo 3D del equipo (modelo/moto.glb)</div>
      </div>
      <div class="an-bar"><button class="small an-play">▶</button>
        <input class="an-pos" type="range" step="0.02" aria-label="Instante">
        <span class="an-lap num"></span>
        <select class="an-circuit" aria-label="Circuito" title="Ver otro circuito con una vuelta de muestra"><option value="">Esta sesión</option></select>
        <select class="an-rate" aria-label="Velocidad de reproducción">${RATES.map((r) => `<option value="${r}" ${r === 1 ? "selected" : ""}>×${String(r).replace(".", ",")}</option>`).join("")}</select></div>`;
    const red = limitFor("inverter.rpm")?.red_hi ?? DIAL_RPM;
    this.$(".an-dial .red").style.strokeDasharray = `0 ${(red / DIAL_RPM) * 100} 100`;
    api.circuits().then(({ circuits }) => circuits.forEach((c) => this.$(".an-circuit").insertAdjacentHTML("beforeend", `<option value="${escapeHtml(c.id)}">${escapeHtml(c.name)}, muestra</option>`))).catch(() => {});
    this.$(".an-circuit").addEventListener("change", (e) => { e.target.blur(); this.setSample(e.target.value); });
    this.$(".an-play").addEventListener("click", () => this.toggle());
    this.$(".an-rider").addEventListener("click", (e) => { e.currentTarget.blur(); this.setRider(!this.rider); });
    this.$(".an-close").addEventListener("click", () => this.onClose());
    this.$(".an-full").addEventListener("click", () => this.toggleFull());
    this.$(".an-rate").addEventListener("change", (e) => { this.rate = Number(e.target.value); e.target.blur(); });
    this.$(".an-pos").addEventListener("input", (e) => { this.t = Number(e.target.value); this.paint(0); this.tell(); });
    this.$(".an-pos").addEventListener("change", (e) => e.target.blur());       // the keys go back to the page
    this.$(".an-cams").addEventListener("click", (e) => {
      const name = e.target.dataset.cam;
      if (!name) return;
      this.camera = name;
      this.scene.setCamera(name);
      this.$(".an-cams").querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.cam === name));
      this.paint(0);
    });
    const canvas = this.$("canvas");
    canvas.addEventListener("pointerdown", (e) => canvas.setPointerCapture(e.pointerId));
    canvas.addEventListener("pointermove", (e) => {
      if (!e.buttons || !this.scene) return;
      this.scene.orbit(e.movementX, e.movementY);
      this.paint(0);
    });
    canvas.addEventListener("wheel", (e) => { e.preventDefault(); this.scene?.zoom(Math.exp(e.deltaY * 0.001)); this.paint(0); }, { passive: false });
  }
}
