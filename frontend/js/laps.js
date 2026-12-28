// Lap tower (the memorable element) and the summary column.
// The summary shows the whole session, or the selected lap.
// Charge / energy are net (regen already taken off); % over PACK_AH.
import { escapeHtml, fmtDuration, fmtLap, fmtDelta, fmtNum, limitClass } from "./format.js";
import { state } from "./state.js";

const PACK_AH = 75;   // = stats.py PACK_CAPACITY_AH

export class LapTower {
  constructor(el, { onSelect, onPickGate, onAutoGate, onCompare }) {
    this.el = el;
    this.onCompare = onCompare;
    this.onSelect = onSelect;
    this.onPickGate = onPickGate;
    this.onAutoGate = onAutoGate;
  }

  render() {
    const report = state.laps;
    const laps = report ? report.laps : [];
    const timed = laps.filter((l) => l.kind === "lap");
    const best = report?.summary.best_lap_s;
    const worst = Math.max(...timed.filter((l) => !l.cut).map((l) => l.time_s), best || 0);
    const gate = report?.gate;

    const head = `<div class="tower-head"><h2>Vueltas</h2>${best ? `<span class="best">Mejor <b class="num">${fmtLap(best)}</b></span>` : ""}</div>`;
    let body;
    if (!state.meta?.has_track) {
      body = `<div class="tower-empty">Sin posición GPS en esta grabación: no se pueden contar vueltas.</div>`;
    } else if (!timed.length) {
      body = `<div class="tower-empty">Todavía no hay ninguna vuelta completa con esta meta.
        Pulsa <b>Mover meta</b> y haz clic en el mapa donde está la línea de meta.</div>`;
    } else {
      body = `<ol class="laps">${laps.map((l) => this.row(l, best, worst)).join("")}</ol>`;
    }
    const gateText = !gate ? "Sin meta" : gate.source === "manual" ? "Meta marcada a mano" : gate.source === "racebox" ? "Meta del RaceBox" : "Meta propuesta automáticamente";
    const foot = `<div class="tower-foot"><span class="grow">${gateText}</span>
      ${timed.length >= 2 ? `<button class="small" data-act="compare" title="Vueltas superpuestas contra los metros desde la meta (V)">Comparar</button>` : ""}
      ${gate && gate.source === "manual" ? `<button class="small ghost" data-act="auto">Volver a automática</button>` : ""}
      <button class="small" data-act="pick" ${state.meta?.has_track ? "" : "disabled"}>Mover meta</button></div>`;
    this.el.innerHTML = head + body + foot;

    this.el.querySelectorAll(".lap").forEach((li) => li.addEventListener("click", () => {
      const lap = laps.find((l) => l.kind + l.n === li.dataset.key);
      this.onSelect(state.selectedLap && state.selectedLap === lap ? null : lap);
    }));
    this.el.querySelector('[data-act="compare"]')?.addEventListener("click", () => this.onCompare?.());
    this.el.querySelector('[data-act="pick"]')?.addEventListener("click", () => this.onPickGate());
    this.el.querySelector('[data-act="auto"]')?.addEventListener("click", () => this.onAutoGate());
  }

  row(l, best, worst) {
    const selected = state.selectedLap && state.selectedLap.kind === l.kind && state.selectedLap.n === l.n;
    const info = `<span>${fmtNum(l.distance_km, 2)} km</span><span>${fmtNum(l.ah_net, 2)} Ah</span>` +
      `<span>${fmtNum(l.wh_net, 0)} Wh</span><span>${fmtNum(l.speed_max_kmh, 0)} km/h</span>`;
    if (l.kind !== "lap") {
      const name = l.kind === "out" ? "Salida" : "Entrada";
      return `<li class="lap partial${selected ? " selected" : ""}" data-key="${l.kind}${l.n}">
        <span class="n">${name}</span><span class="time num">${fmtLap(l.duration_s)}</span><span class="delta"></span>
        <span class="info">${info}</span></li>`;
    }
    const span = worst - best;
    const pace = span > 0 ? Math.max(4, 100 - ((l.time_s - best) / span) * 96) : 100;
    const cls = ["lap", l.cut ? "cut" : "", l.best ? "best" : "", l.pb ? "pb" : "", selected ? "selected" : ""].join(" ");
    return `<li class="${cls}" data-key="lap${l.n}" title="${l.cut ? "No cuenta como vuelta: su longitud no es la de las demás" : "Clic: zoom a esta vuelta"}">
      <span class="n num">${l.n}</span><span class="time num">${fmtLap(l.time_s)}</span>
      <span class="delta num">${l.cut ? "no cuenta" : fmtDelta(l.delta_s)}</span>
      <span class="info">${info}</span>${l.cut ? "" : `<span class="pace"><i style="width:${pace}%"></i></span>`}</li>`;
  }
}

/** Summary: the key figures of the whole session, or of the selected lap. */
export function renderSummary(el, { onClearLap }) {
  const report = state.laps;
  if (!report) { el.innerHTML = ""; return; }
  const lap = state.selectedLap;
  const s = lap || report.summary;
  const title = lap ? (lap.kind === "lap" ? `Vuelta ${lap.n}` : lap.kind === "out" ? "Vuelta de salida" : "Vuelta de entrada") : "Sesión completa";
  const stat = (value, unit, label, cls = "", title = "") =>
    `<div class="stat ${cls}"${title ? ` title="${title}"` : ""}><div class="v num">${value}${unit ? `<small>${unit}</small>` : ""}</div><div class="k">${label}</div></div>`;
  const tcls = (id, v) => limitClass(id, v);

  el.innerHTML = `
    <div class="scope"><strong>${title}</strong>
      ${lap ? `<span class="laptime num">${fmtLap(lap.duration_s)}</span><button class="small ghost" id="clear-lap">Ver sesión</button>` : ""}</div>
    <div class="stats">
      ${stat(fmtNum(s.distance_km, 2), "km", "Distancia")}
      ${stat(fmtDuration(s.moving_s || 0), "", "Tiempo en movimiento")}
      ${stat(fmtNum(s.speed_max_kmh, 0), "km/h", "Velocidad máxima")}
      ${stat(`${fmtNum(s.lean_left_deg == null ? null : -s.lean_left_deg, 0)} / ${fmtNum(s.lean_right_deg, 0)}`, "°", "Inclinación máx. izq. / der.", "",
        "Estimada con el GPS (velocidad y curva), no medida: no cuenta cómo se descuelga el piloto")}
      ${stat(fmtNum(s.rpm_max, 0), "rpm", "Régimen máximo", tcls("inverter.rpm", s.rpm_max))}
      ${stat(fmtNum(s.current_max_a, 0), "A", "Corriente máxima")}
      ${stat(`${fmtNum(s.ah_net, 2)}<small>Ah</small><span class="pct">${fmtNum(s.battery_pct, 1)} %</span>`, "",
        "Carga gastada", "", `Integral de la corriente de batería (Sevcon); % sobre ${PACK_AH} Ah (ensayo de capacidad del 10-12)`)}
      ${stat(`${fmtNum(s.wh_net == null ? null : s.wh_net / 1000, 3)}<small>kWh</small><span class="pct">${fmtNum(s.wh_per_km, 0)} Wh/km</span>`, "",
        "Energía gastada", "", "Integral de V × I de batería (Sevcon); Wh/km = consumo")}
      ${s.ah_regen > 0.005 ? stat(`${fmtNum(s.ah_regen, 2)}<small>Ah</small> · ${fmtNum(s.wh_regen / 1000, 3)}`, "kWh", "Regenerado (ya descontado)") : ""}
      ${stat(`${fmtNum(s.pack_start_v, 1)}<span class="arrow">→</span>${fmtNum(s.pack_end_v, 1)}`, "V", "Tensión inicio → fin")}
      ${stat(fmtNum(s.motor_temp_max_c, 0), "°C", "Temp. máx. motor", tcls("inverter.motor_temp_C", s.motor_temp_max_c))}
      ${stat(fmtNum(s.heatsink_temp_max_c, 0), "°C", "Temp. máx. disipador", tcls("inverter.heatsink_temp_C", s.heatsink_temp_max_c))}
      ${stat(fmtNum(s.ntc_max_c, 0), "°C", "Temp. máx. batería (NTC)", tcls("bms.ntc_max_C", s.ntc_max_c))}
      ${stat(fmtNum(s.cell_delta_max_mv, 0), "mV", "Desequilibrio máx. de celdas")}
    </div>`;
  el.querySelector("#clear-lap")?.addEventListener("click", onClearLap);
}

export function lapAt(t) {
  if (!state.laps || t === null) return null;
  return state.laps.laps.find((l) => t >= l.t0 && t < l.t1) || null;
}

export const lapName = (l) => (l.kind === "lap" ? `Vuelta ${l.n}` : l.kind === "out" ? "Salida" : "Entrada");
export { escapeHtml };
