// Cursor strip: time, lap and the key values at the cursor, in one sticky row.
// Amber / red only when a limit is crossed.
import { escapeHtml, fmtLap, fmtTime, fmtValue, limitClass } from "./format.js";
import { lapAt, lapName } from "./laps.js";
import { state } from "./state.js";

// [label, channel ids (shown "a / b"), optional id channel shown as "n.º"]
const ITEMS = [
  ["Velocidad", ["gps.speed_kmh"]], ["RPM", ["inverter.rpm"]], ["Acelerador", ["inverter.throttle_pct"]],
  ["Par dem / act", ["inverter.torque_demand_Nm", "inverter.torque_actual_Nm"]],
  "|",
  ["Id ref / real", ["inverter.target_id_A", "inverter.id_A"]], ["Iq ref / real", ["inverter.target_iq_A", "inverter.iq_A"]],
  ["Is ref / real", ["inverter.is_target_A", "inverter.is_A"]],
  ["Ud / Uq", ["inverter.ud_V", "inverter.uq_V"]], ["Modulación", ["inverter.mod_index_pct"]],
  "|",
  ["I batería", ["inverter.inverter_battery_current_A"]], ["Potencia", ["inverter.power_kW"]],
  ["Pack", ["bms.pack_V"]], ["Celda mín", ["bms.cell_min_V"], "bms.cell_min_id"], ["Celda máx", ["bms.cell_max_V"], "bms.cell_max_id"],
  "|",
  ["Motor", ["inverter.motor_temp_C"]], ["Disipador", ["inverter.heatsink_temp_C"]], ["NTC máx", ["bms.ntc_max_C"]],
  ["12 V", ["adc.battery_12v_V"]], ["Fallos BMS", ["bms_status.fault_flags"]],
];

export class CursorBar {
  constructor(el) {
    this.el = el;
  }

  build() {
    const has = (id) => state.catalog.get(id)?.available;
    const items = ITEMS.filter((it) => it === "|" || it[1].some(has));
    this.el.innerHTML = `<div class="cb-time"><div class="t num" id="cb-t">—</div><div class="lapnow" id="cb-lap"></div></div>` +
      items.map((it) => it === "|" ? `<span class="cb-sep"></span>` : `
        <div class="cb-item" data-ids="${it[1].join(",")}" ${it[2] ? `data-idch="${it[2]}"` : ""}>
          <div class="v num">—</div><div class="k">${escapeHtml(it[0])}</div></div>`).join("")
        .replace(/(<span class="cb-sep"><\/span>\s*){2,}/g, '<span class="cb-sep"></span>');
  }

  update(t, values) {
    this.el.querySelector("#cb-t").textContent = t === null ? "—" : fmtTime(t, 2);
    const lap = lapAt(t);
    this.el.querySelector("#cb-lap").textContent = lap
      ? `${lapName(lap)}, ${fmtLap(t - lap.t0)} en vuelta${this.utc(t)}` : this.utc(t).replace(/^, /, "");
    this.el.querySelectorAll(".cb-item").forEach((item) => {
      const ids = item.dataset.ids.split(",");
      let worst = "";
      const parts = ids.map((id) => {
        const v = values ? values[id] : null;
        const cls = limitClass(id, v);
        if (cls === "crit" || (cls === "warn" && worst !== "crit")) worst = cls;
        return this.text(id, v);
      });
      const unit = state.catalog.get(ids[ids.length - 1])?.unit || "";
      const empty = parts.every((p) => p === "—");
      let extra = "";
      const idv = item.dataset.idch && values ? values[item.dataset.idch] : null;
      if (idv !== null && idv !== undefined) extra = ` n.º ${idv}`;
      item.querySelector(".v").innerHTML = escapeHtml(parts.join(" / ")) +
        (unit && !empty ? `<small>${escapeHtml(unit)}${extra}</small>` : "");
      item.className = "cb-item " + (worst || (empty ? "na" : ""));
    });
  }

  text(id, v) {
    if (v === null || v === undefined) return "—";
    if (id === "bms_status.fault_flags") {
      const names = Object.entries(state.meta?.bms_fault_bits || {})
        .filter(([bit]) => (v & Number(bit)) !== 0).map(([, name]) => name);
      return names.length ? names.join(" ") : "ninguno";
    }
    const c = state.catalog.get(id);
    return fmtValue(v, id, c ? c.unit : "");
  }

  /** ", 10:00:04 UTC" from the first GPS fix (only when the date came from the GPS). */
  utc(t) {
    const m = state.meta?.meta;
    if (t === null || !m || m.date_source !== "gps" || state.trackT0Fix === null) return "";
    const d = new Date(Date.parse(m.start_utc) + (t - state.trackT0Fix) * 1000);
    return `, ${d.toISOString().slice(11, 19)} UTC`;
  }
}
