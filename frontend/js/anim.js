// Animation: the 3D bike rides the recorded lap, leaning as the GPS says
// (motion.py), in the place of the map. The charts and the values strip
// follow it; with it paused, it follows the cursor of the charts. Another lap can
// ride along as a ghost (ghost.js), its figures next to the ones of this lap.
import { api } from "./api.js";
import { escapeHtml, fixed, fmtLap, fmtTime, limitClass, limitFor } from "./format.js";
import { ghostAt, lapPath, placeKey, toFrameOf } from "./ghost.js";
import { projectTrack } from "./lap_map.js";
import { lapAt, lapName } from "./laps.js";
import { Latest } from "./latest.js";
import { layout } from "./layout.js";
import { advance, playWindow, sampleRide } from "./ride.js";
import { riderMoves } from "./rider_pose.js";
import { dateLabel } from "./setup.js";
import { on, state } from "./state.js";

const RATES = [0.25, 0.5, 1, 2, 4];
const RIDER_KEY = "ams.rider";
const SYNC_MS = 100;            // charts and values: 10 times a second while playing
const MIN_FRAME_MS = 12;       // 60 to 80 pictures a second are enough: a 144 Hz screen gets one of every two
const MAP = { width: 170, maxHeight: 130, pad: 10 };
const GAUGE = 60;               // degrees at the ends of the lean gauge
const DIAL_RPM = 7000;          // end of the rev counter; its red part starts at the red limit
const MORE_KEY = "ams.anim.more", GHOST_KEY = "ams.anim.ghost", COMPARE_KEY = "ams.anim.compare";
// The figures of the ghost: where they are taken from (keys of ghostAt) and what the card says of them
const COMPARE = { here: ["Mismo punto", "lo que hacía al pasar por donde estás tú"], now: ["Mismo instante", "lo que hace ahora la moto azul"] };
// Rows of the display: [signal, label, unit, decimals, full bar, channel (its limits), blue when negative]
const ENGINE = [["throttle_pct", "Puño", "%", 0, 100], ["torque_Nm", "Par", "Nm", 0, 100, null, true], ["power_kW", "Potencia", "kW", 1, 40, null, true]];   // peaks of the motor guide
const TEMPS = [["motor_C", "Motor", "°", 0, 120, "inverter.motor_temp_C"], ["inverter_C", "Inversor", "°", 0, 90, "inverter.heatsink_temp_C"],
               ["battery_C", "Batería", "°", 0, 60, "bms.ntc_max_C"]];
const PHASES = [["iq_A", "Iq", "A", 0, 450], ["id_A", "Id", "A", 0, 450], ["motor_A", "I motor", "A", 0, 450], ["mod_pct", "Modulac.", "%", 0, 100]];
const PACK = [["pack_V", "Pack", "V", 1, 126, "bms.pack_V"], ["battery_A", "Corriente", "A", 0, 450, null, true], ["cell_min_V", "Celda mín", "V", 2, 4.2, "bms.cell_min_V"]];
const ROWS = [...ENGINE, ...TEMPS, ...PHASES, ...PACK];

const DIAL = "M32.5 107.5 A53 53 0 1 1 107.5 107.5";       // 270 degrees, open at the bottom
const rows = (list) => list.map(([key, label]) => `<div class="an-row an-${key}"><span>${label}</span><em><i></i><u></u></em><b class="num">—</b><s class="num"></s></div>`).join("");
const num = (v, d = 0) => (v === null || v === undefined ? "—" : fixed(v, d));
const signed = (v, d) => `${v < 0 ? "−" : "+"}${Math.abs(v).toFixed(d)}`;

export class Animation {
  /** visible: false while another view covers it (it does not start on its own there). */
  constructor(el, { onTime, onClose, toast, visible = () => true }) {
    Object.assign(this, { el, onTime, onClose, toast, visible });
    this.scene = null;
    this.ready = null;          // promise of the scene: built once, whoever asks
    this.requests = new Latest();
    this.wanted = null;         // ghost asked for, maybe still loading (setGhost)
    this.ride = null;
    this.ghost = null;          // {ride, lap, label, own} riding along
    this.others = [];           // laps of other sessions that can (api.ghosts)
    this.compare = COMPARE[localStorage.getItem(COMPARE_KEY)] ? localStorage.getItem(COMPARE_KEY) : "here";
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
    const isCurrent = this.requests.next();                  // else something else was opened, or this closed
    this.el.hidden = false;
    this.ready ??= this.load3d();
    try {
      await this.ready;
    } catch (err) {
      this.ready = null;
      if (!isCurrent()) return;
      console.warn("3D", err);
      this.toast("Este navegador no puede dibujar en 3D", true);
      this.onClose();
      return;
    }
    if (!isCurrent()) return;
    try {
      const ride = await (this.sample ? api.circuitSample(this.sample) : api.motion(state.sessionId));
      const cid = ride.circuit?.id;
      if (cid && !this.circuits.has(cid)) this.circuits.set(cid, await api.circuit(cid));
      if (!isCurrent()) return;
      if (!ride.t.some((_, i) => ride.heading_deg[i] !== null)) throw new Error("Esta grabación no tiene recorrido GPS para animar");
      this.ride = Object.assign(ride, riderMoves(ride));
    } catch (err) {
      if (!isCurrent()) return;
      this.sample = null;                                    // opened again, it shows the session
      this.$(".an-circuit").value = "";
      this.toast(err.message, true);
      this.onClose();
      return;
    }
    this.setLap();
    if (this.visible()) this.play();
  }

  async load3d() {
    this.build();
    const { BikeScene, CAMERAS } = await import("./bike3d.js");
    this.scene = new BikeScene(this.$("canvas"));
    this.$(".an-cams").innerHTML = Object.entries(CAMERAS).map(([k, c]) => `<button class="small" data-cam="${k}" aria-pressed="${k === this.camera}">${c.label}</button>`).join("");
    this.setRider(localStorage.getItem(RIDER_KEY) !== "0");
    this.scene.rider.load(this.scene.renderer, "/api/rider-model").then(() => this.paint(0)).catch(() => {});
    this.scene.loadModel("/api/bike-model").then(() => this.paint(0))
      .catch(() => { this.$(".an-note").hidden = false; });
  }

  hide() {
    this.requests.next();
    this.pause();
    this.el.hidden = true;
  }

  /** Session closed or changed: nothing of the old one stays. */
  reset() {
    this.requests.next();
    this.ride = null;                                        // first: its time means nothing in the new charts
    this.pause();
    this.sample = null;
    this.dropGhost();
    this.others = [];
    this.line = null;
    if (this.scene) this.$(".an-circuit").value = "";
  }

  /** The lap chosen in the tower (it repeats), else the whole session. */
  setLap() {
    if (!this.ride) return;
    this.window = this.sample ? { ...playWindow(this.ride, null), loop: true } : playWindow(this.ride, state.selectedLap);
    const { t0, t1 } = this.window;
    const g = state.laps?.gate, r = this.ride;
    const circuit = this.circuits.get(r.circuit?.id) ?? null;
    this.$(".an-sample").hidden = !this.sample;
    // a RaceBox session has GPS and lean only: no empty bars
    const has = (...keys) => keys.some((k) => r[k]?.some((v) => v !== null));
    this.$(".an-engine").hidden = !this.sample && !has(...ENGINE.map(([k]) => k));
    this.$(".an-side-panel").hidden = !this.sample && !has(...[...TEMPS, ...PHASES, ...PACK].map(([k]) => k));
    this.$(".an-rpm").hidden = !this.sample && !has("rpm");
    this.$(".an-dial").classList.toggle("no-rpm", this.$(".an-rpm").hidden);
    this.$(".an-lean small").textContent = r.lean_measured ? "inclinación" : "inclinación est.";
    this.$(".an-lean").title = r.lean_measured ? "Medida por el RaceBox" : "Estimada con el GPS (velocidad y curva): no cuenta cómo se descuelga el piloto";
    this.scene.setTrack(r, this.window, this.sample ? { x: circuit.x[0], y: circuit.y[0] } : g && { x: (g.lon - r.lon0) * r.k_lon, y: (g.lat - r.lat0) * r.k_lat, heading_deg: g.heading_deg }, circuit);
    const bar = this.$(".an-pos");
    bar.min = t0;
    bar.max = t1;
    this.drawMap();
    const line = this.sample ? null : `${state.sessionId} ${g?.lat} ${g?.lon}`;
    if (line !== this.line) {                                // another finish line: every lap is another one
      this.line = line;
      this.others = [];
      if (this.wanted !== "best") this.dropGhost();
      if (line && g) this.findOthers(line);
    }
    this.ghostMenu();
    if ((this.wanted ?? localStorage.getItem(GHOST_KEY)) === "best") this.setGhost("best");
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
    this.ride = null;                                        // nothing of the other one plays while this loads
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
    this.nextFrame();
  }

  pause() {
    if (this.playing && this.ride) this.tell();              // the charts stop at this very instant
    this.playing = false;
    cancelAnimationFrame(this.frame);
    if (this.scene) this.icons();
  }

  nextFrame() { this.frame = requestAnimationFrame((now) => this.tick(now)); }

  toggle() { if (this.playing) this.pause(); else this.play(); }

  tick(now) {
    if (!this.playing || !this.open) return;
    if (this.last !== null && now - this.last < MIN_FRAME_MS) { this.nextFrame(); return; }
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
    else this.nextFrame();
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
    const lap = this.sample ? null : lapAt(this.t);
    const g = this.ghostNow(lap);
    this.scene.draw(s, dt, g?.now);
    this.paintGhost(g);
    this.$(".an-speed b").textContent = num(s.speed_kmh);
    const lean = s.lean_deg;
    this.$(".an-lean b").textContent = lean === null ? "—" : `${Math.abs(Math.round(lean))}°`;
    this.$(".an-side").textContent = lean === null || Math.abs(lean) < 3 ? "" : lean > 0 ? "derecha" : "izquierda";
    this.$(".an-needle").setAttribute("transform", `rotate(${Math.min(Math.max(lean ?? 0, -GAUGE), GAUGE)} 50 52)`);
    this.$(".an-revs").style.strokeDashoffset = 100 - 100 * Math.min(Math.max((s.rpm ?? 0) / DIAL_RPM, 0), 1);
    this.$(".an-rpm").textContent = `${num(s.rpm ?? null)} rpm`;
    for (const row of ROWS) this.row(row, s[row[0]] ?? null, g ? g[this.compare][row[0]] ?? null : null);
    const slope = s.slope_pct ?? null;
    this.$(".an-slope").textContent = slope === null ? "" : `${Math.abs(slope) < 0.5 ? "→" : slope > 0 ? "↗" : "↘"} ${Math.abs(slope).toFixed(1)} %`;
    this.$(".an-clock").textContent = lap ? fmtLap(this.t - lap.t0) : fmtTime(this.t, 1);
    this.$(".an-clock-lap").textContent = lap ? lapName(lap) : this.sample ? "Muestra" : "Sesión";
    this.$(".an-lap").textContent = lap ? `${lapName(lap)} · ${fmtLap(this.t - lap.t0)}` : fmtTime(this.t, 2);
    this.$(".an-pos").value = this.t;
    this.dot(".an-me", s);
    this.dot(".an-other", g?.now ?? null);
  }

  /** A row of the display: value, bar, and the ghost (mark on the bar and figure). */
  row([key, , unit, digits, full, channel, regen], v, other) {
    const el = this.cells[key];
    const share = (x) => `${Math.min(Math.abs(x) / full, 1) * 100}%`;
    el.fill.style.width = v === null ? "0%" : share(v);
    el.value.textContent = v === null ? "—" : `${num(v, digits)}${unit === "°" ? "" : " "}${unit}`;
    if (regen) el.root.classList.toggle("regen", v !== null && v < 0);
    if (channel) el.root.dataset.state = limitClass(channel, v);
    el.mark.hidden = other === null;
    if (other !== null) el.mark.style.left = share(other);
    el.other.textContent = num(other, digits);
  }

  dot(sel, s) {
    const p = s && s.x !== null && s.y !== null && this.toMap ? this.toMap(s.x, s.y) : [-20, -20];
    const el = this.$(sel);
    el?.setAttribute("cx", p[0]);
    el?.setAttribute("cy", p[1]);
  }

  // ---- ghost ----------------------------------------------------------------------

  /** Where the ghost is now. null = none, or the bike is not in a timed lap. */
  ghostNow(lap) {
    const g = this.ghost;
    if (!g || !lap || lap.kind !== "lap" || (g.own && g.lap.n === lap.n)) return null;
    if (g.of !== lap) {                                      // another lap started: look its path up once
      g.of = lap;
      const key = placeKey(this.ride, g.ride);
      g.path = lapPath(this.ride, lap, key);
      g.other = lapPath(g.ride, g.lap, key);
    }
    return ghostAt(g.path, g.ride, g.other, this.t);
  }

  paintGhost(g) {
    this.el.classList.toggle("ghosted", Boolean(g));
    const box = this.$(".an-ghost");
    box.hidden = !this.ghost;
    this.$(".an-speed s").textContent = g ? num(g[this.compare].speed_kmh) : "";
    const lean = g ? g[this.compare].lean_deg : null;
    this.$(".an-needle2").setAttribute("transform", `rotate(${Math.min(Math.max(lean ?? 0, -GAUGE), GAUGE)} 50 52)`);
    if (!this.ghost) return;
    box.querySelector(".an-ghost-name span").textContent = this.ghost.label;
    const late = g && Math.abs(g.delta_s) >= 0.005 ? g.delta_s > 0 : null;
    box.dataset.state = late === null ? "" : late ? "loses" : "gains";
    box.querySelector(".an-gap b").textContent = g ? `${signed(g.delta_s, 2)} s` : "—";
    const lap = lapAt(this.t);
    box.querySelector(".an-gap small").textContent = !g ? (this.ghost.own && lap?.n === this.ghost.lap.n && lap.kind === "lap" ? "es esta misma vuelta" : "solo en vueltas completas")
      : g.ahead_m === null ? "ya ha cruzado la meta" : Math.abs(g.ahead_m) < 1 ? "a la par" : `va ${Math.abs(g.ahead_m).toFixed(0)} m ${g.ahead_m > 0 ? "por delante" : "por detrás"}`;
  }

  /** Laps of other sessions at this place: read in the background, the first time takes some seconds. */
  async findOthers(line) {
    const id = state.sessionId;
    try {
      const [{ sessions }, list] = await Promise.all([api.ghosts(id), api.sessions()]);
      if (this.line !== line) return;
      this.others = sessions.map((s) => ({ ...s, name: [dateLabel(s.id), list.sessions.find((m) => m.id === s.id)?.setup?.name].filter(Boolean).join(" · ") }));
      this.ghostMenu();
    } catch (err) { console.warn("ghosts", err); }
  }

  ghostMenu() {
    const el = this.$(".an-pick");
    const laps = this.sample ? [] : (state.laps?.laps ?? []).filter((l) => l.kind === "lap" && !l.cut);
    const option = (value, text) => `<option value="${escapeHtml(value)}">${escapeHtml(text)}</option>`;
    const group = (name, list) => (list.length ? `<optgroup label="${escapeHtml(name)}">${list.join("")}</optgroup>` : "");
    el.innerHTML = option("", "Ninguno")
      + group("Esta sesión", [...(laps.length > 1 ? [option("best", "Mejor vuelta")] : []), ...laps.map((l) => option(`|${l.n}`, `Vuelta ${l.n} · ${fmtLap(l.time_s)}`))])
      + this.others.map((s) => group(s.name, s.laps.map((l) => option(`${s.id}|${l.n}`, `Vuelta ${l.n} · ${fmtLap(l.time_s)}${l.best ? " · mejor" : ""}`)))).join("");
    el.disabled = this.sample !== null || !el.querySelector("optgroup");
    el.value = this.ghost?.key ?? "";
  }

  /** key: "" none, "best" of this session, "<session>|<lap>" (empty session = this one). */
  async setGhost(key) {
    const ride = this.ride;
    if (!ride) return;
    this.wanted = key;
    const laps = (state.laps?.laps ?? []).filter((l) => l.kind === "lap");
    let ghost = null;
    if (key && !this.sample) {
      const cut = key.lastIndexOf("|"), session = cut > 0 ? key.slice(0, cut) : "", n = Number(key.slice(cut + 1));
      try {
        const other = this.others.find((s) => s.id === session);
        const lap = key === "best" ? laps.find((l) => l.best) : session ? other?.laps.find((l) => l.n === n) : laps.find((l) => l.n === n);
        if (lap) {
          let shown = ride;
          if (session) {
            if (this.cached?.id !== session) this.cached = { id: session, ride: await api.motion(session) };
            shown = toFrameOf(ride, this.cached.ride);
            Object.assign(shown, riderMoves(shown));
          }
          ghost = { key, lap, ride: shown, own: !session, auto: key === "best", label: `${session ? `${dateLabel(session)} · ` : ""}Vuelta ${lap.n} · ${fmtLap(lap.time_s)}` };
          await this.scene.addGhost();
        }
      } catch (err) { this.toast(err.message, true); ghost = null; }
    }
    if (this.wanted !== key || this.ride !== ride) return;       // something else was chosen meanwhile
    this.ghost = ghost;
    if (!ghost && key) this.wanted = null;                       // it could not be
    this.scene.setGhostLine(ghost?.ride, ghost?.lap);
    this.$(".an-pick").value = ghost?.key ?? "";
    this.paint(0);
  }

  dropGhost() {
    this.ghost = null;
    this.wanted = null;
    this.scene?.setGhostLine(null);
  }

  /** Small map of the played part, turned like the main one. */
  drawMap() {
    const r = this.ride;
    const shown = r.t.map((t, i) => t >= this.window.t0 && t <= this.window.t1 && r.heading_deg[i] !== null);
    // metres -> the degrees projectTrack takes, near the equator (cos = 1)
    const { height, points } = projectTrack(r.y.map((v, i) => (shown[i] ? v / 1e6 : null)), r.x.map((v, i) => (shown[i] ? v / 1e6 : null)), layout.mapRotation || 0, MAP);
    this.toMap = affine(r, points);
    let d = "", pen = "M";
    points.forEach((p) => { if (!p) { pen = "M"; return; } d += `${pen}${p[0].toFixed(1)} ${p[1].toFixed(1)}`; pen = "L"; });
    this.$(".an-map").innerHTML = `<svg viewBox="0 0 ${MAP.width} ${height.toFixed(1)}" width="${MAP.width}" height="${height.toFixed(1)}"><path d="${d}"/><circle class="an-other" r="4.5" cx="-20" cy="-20"/><circle class="an-me" r="5" cx="-20" cy="-20"/></svg>`;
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

  setMore(on) {
    localStorage.setItem(MORE_KEY, on ? "1" : "0");
    this.el.classList.toggle("more", on);
    this.$(".an-more").setAttribute("aria-pressed", on);
  }

  /** Figures of the ghost at the same place of the track ("here") or at the same time of the lap ("now"). */
  setCompare(mode) {
    this.compare = mode;
    localStorage.setItem(COMPARE_KEY, mode);
    for (const k of Object.keys(COMPARE)) this.$(`[data-compare="${k}"]`).setAttribute("aria-pressed", k === mode);
    this.$(".an-means").textContent = COMPARE[mode][1];
    this.paint(0);
  }

  toggleCompare() { if (this.ghost) this.setCompare(this.compare === "here" ? "now" : "here"); }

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
        <div class="an-left"><div class="an-map"></div>
          <div class="an-ghost" hidden>
            <div class="an-ghost-name"><i></i><span></span></div>
            <div class="an-gap" title="Tiempo que le pierdes (+) o le ganas (−) en este punto de la pista"><b class="num"></b><small class="num"></small></div>
            <div class="seg">${Object.entries(COMPARE).map(([k, [name]]) => `<button class="small" data-compare="${k}">${name}</button>`).join("")}</div>
            <p><em>Cifras azules:</em> <span class="an-means"></span></p>
          </div></div>
        <div class="map-tools"><div class="seg an-cams"></div>
          <button class="small an-rider" title="Muñeco orientativo: su postura sale de la inclinación, la velocidad y la frenada, no está grabada">Piloto</button>
          <button class="small an-more" title="Iq, Id, corriente del motor, modulación y celda más baja">Más datos</button>
          <button class="small an-full" title="Pantalla completa (Esc para volver)">⤢</button>
          <button class="small an-close" title="Volver al mapa (A)">Ver mapa</button></div>
        <div class="an-top"><span class="an-clock-lap"></span><b class="num an-clock">—</b><span class="an-slope num" title="Pendiente de la pista (modelo de alturas del IGN)"></span></div>
        <div class="an-side-panel">${rows(TEMPS)}<hr class="an-extra">
          <div class="an-extra">${rows(PHASES)}</div><hr>${rows(PACK)}</div>
        <div class="an-hud">
          <div class="an-lean">
            <svg viewBox="0 0 100 56"><path d="M10.2 29 A46 46 0 0 1 89.8 29"/><g class="an-needle2"><line x1="50" y1="52" x2="50" y2="12"/></g><g class="an-needle"><line x1="50" y1="52" x2="50" y2="12"/></g></svg>
            <b class="num">—</b><span class="an-side"></span><small></small></div>
          <div class="an-engine">${rows(ENGINE)}</div>
        </div>
        <div class="an-dial"><svg viewBox="0 0 140 140">
            <path class="bg" pathLength="100" d="${DIAL}"/><path class="red" pathLength="100" d="${DIAL}"/><path class="an-revs" pathLength="100" d="${DIAL}"/></svg>
          <div class="an-speed"><s class="num"></s><b class="num">—</b><span>km/h</span><small class="num an-rpm"></small></div></div>
        <div class="an-sample" hidden>Vuelta de muestra para ver el circuito: no es telemetría</div>
        <div class="an-note" hidden>Moto simplificada: falta el modelo 3D del equipo (modelo/moto.glb)</div>
      </div>
      <div class="an-bar"><button class="small an-play">▶</button>
        <input class="an-pos" type="range" step="0.02" aria-label="Instante">
        <span class="an-lap num"></span>
        <label class="an-choice" title="Otra vuelta en la misma animación, en azul">Fantasma <select class="an-pick"></select></label>
        <select class="an-circuit" aria-label="Circuito" title="Ver otro circuito con una vuelta de muestra"><option value="">Esta sesión</option></select>
        <select class="an-rate" aria-label="Velocidad de reproducción">${RATES.map((r) => `<option value="${r}" ${r === 1 ? "selected" : ""}>×${String(r).replace(".", ",")}</option>`).join("")}</select></div>`;
    this.cells = Object.fromEntries(ROWS.map(([key]) => {
      const root = this.$(`.an-${key}`);
      return [key, { root, fill: root.querySelector("i"), mark: root.querySelector("u"), value: root.querySelector("b"), other: root.querySelector("s") }];
    }));
    this.setCompare(this.compare);
    this.$(".an-ghost .seg").addEventListener("click", (e) => {
      if (!e.target.dataset.compare) return;
      e.target.blur();
      this.setCompare(e.target.dataset.compare);
    });
    this.setMore(localStorage.getItem(MORE_KEY) !== "0");
    const red = limitFor("inverter.rpm")?.red_hi ?? DIAL_RPM;
    this.$(".an-dial .red").style.strokeDasharray = `0 ${(red / DIAL_RPM) * 100} 100`;
    api.circuits().then(({ circuits }) => circuits.forEach((c) => this.$(".an-circuit").insertAdjacentHTML("beforeend", `<option value="${escapeHtml(c.id)}">${escapeHtml(c.name)}, muestra</option>`))).catch(() => {});
    this.$(".an-circuit").addEventListener("change", (e) => { e.target.blur(); this.setSample(e.target.value); });
    this.$(".an-play").addEventListener("click", () => this.toggle());
    this.$(".an-rider").addEventListener("click", (e) => { e.currentTarget.blur(); this.setRider(!this.rider); });
    this.$(".an-more").addEventListener("click", (e) => { e.currentTarget.blur(); this.setMore(!this.el.classList.contains("more")); });
    this.$(".an-pick").addEventListener("change", (e) => {
      e.target.blur();
      localStorage.setItem(GHOST_KEY, e.target.value === "best" ? "best" : "");
      this.setGhost(e.target.value);
    });
    this.$(".an-close").addEventListener("click", () => this.onClose());
    this.$(".an-full").addEventListener("click", (e) => { e.currentTarget.blur(); this.toggleFull(); });
    this.$(".an-rate").addEventListener("change", (e) => { this.rate = Number(e.target.value); e.target.blur(); });
    this.$(".an-pos").addEventListener("input", (e) => {
      if (!this.ride) return;                                    // another session is loading
      this.t = Number(e.target.value);
      this.paint(0);
      this.tell();
    });
    this.$(".an-pos").addEventListener("change", (e) => e.target.blur());       // the keys go back to the page
    this.$(".an-cams").addEventListener("click", (e) => {
      const name = e.target.dataset.cam;
      if (!name) return;
      e.target.blur();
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

/** Metres -> point of the small map: the straight-line rule that fits what projectTrack gave. */
function affine(ride, points) {
  const known = points.map((p, i) => i).filter((i) => points[i]);
  if (known.length < 3) return null;
  const far = (from) => known.reduce((a, b) => (from(b) > from(a) ? b : a));
  const a = known[0], b = far((i) => Math.hypot(ride.x[i] - ride.x[a], ride.y[i] - ride.y[a]));
  const area = (i) => (ride.x[b] - ride.x[a]) * (ride.y[i] - ride.y[a]) - (ride.y[b] - ride.y[a]) * (ride.x[i] - ride.x[a]);
  const c = far((i) => Math.abs(area(i))), det = area(c);
  if (!det) return null;
  return (x, y) => {
    const u = ((x - ride.x[a]) * (ride.y[c] - ride.y[a]) - (y - ride.y[a]) * (ride.x[c] - ride.x[a])) / det;
    const v = ((ride.x[b] - ride.x[a]) * (y - ride.y[a]) - (ride.y[b] - ride.y[a]) * (x - ride.x[a])) / det;
    return [0, 1].map((k) => points[a][k] + u * (points[b][k] - points[a][k]) + v * (points[c][k] - points[a][k]));
  };
}
