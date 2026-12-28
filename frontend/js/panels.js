// Fixed panels. One unit per panel (one y axis), except Ud / Uq, whose
// modulation index (%) uses the right axis.
// Colours: every channel has its own slot (--s1..--s7) and keeps it in every
// chart, so the same colour means the same signal. A target and its measured
// value share the slot, the target is dashed. Slots were chosen so that no
// chart has two that clash (SLOT_CLASHES) and neighbouring charts differ,
// except the d / q pairs (blue / orange) on purpose. The domain colour stays
// on the panel's header tick.
//   series: { ch, slot | ref, dash?, on?, added? }   ref:true = grey reference
//   line (a limit, not a signal); on:false = off by default;
//   onlyIfData:true = no chip in the recordings that do not have it
//   added:true = series added after the first release (layout.js: it shows up
//   even where the user had saved this panel's toggles before)

export const PANELS = [
  { id: "speed", title: "Velocidad", unit: "km/h", domain: "power",
    series: [{ ch: "gps.speed_kmh", slot: 3 }] },
  // Estimated from the GPS (motion.py): + = right, - = left.
  { id: "lean", title: "Inclinación (izquierda − / derecha +)", unit: "°", domain: "gps",
    series: [{ ch: "gps.lean_deg", slot: 7 }, { ch: "racebox.lean_deg", slot: 4, onlyIfData: true, added: true }] },
  { id: "rpm", title: "RPM", unit: "rpm", domain: "power",
    series: [{ ch: "inverter.rpm", slot: 1 }] },
  { id: "throttle", title: "Acelerador", unit: "%", domain: "power", height: 110,
    series: [{ ch: "inverter.throttle_pct", slot: 4 }] },
  { id: "torque", title: "Par", unit: "Nm", domain: "power",
    series: [{ ch: "inverter.torque_demand_Nm", slot: 3, dash: true }, { ch: "inverter.torque_actual_Nm", slot: 3 }] },
  // d axis = blue, q axis = orange, here and in Ud / Uq and Lq.
  { id: "idq", title: "Corrientes Id / Iq", unit: "A", domain: "control",
    series: [
      { ch: "inverter.target_id_A", slot: 1, dash: true }, { ch: "inverter.id_A", slot: 1 },
      { ch: "inverter.target_iq_A", slot: 2, dash: true }, { ch: "inverter.iq_A", slot: 2 },
      { ch: "inverter.motor_current_rms_A", slot: 3, on: false },
    ] },
  // Stator current magnitude (derived.py), the current the Sevcon limits with
  // Is max (4641sub2, 650 A in the FK1 DCFs). Own slot, target dashed.
  { id: "is", title: "Corriente de estator Is", unit: "A", domain: "control",
    series: [{ ch: "inverter.is_target_A", slot: 5, dash: true }, { ch: "inverter.is_A", slot: 5 }] },
  // |U|, U max, modulation index and Lq are computed (derived.py). The
  // modulation index (%) takes the right axis; Lq (µH) is a third unit, so it
  // has its own panel. U max is a ceiling: grey reference line. A fourth slot
  // always clashes with blue / orange / teal; pink is the least bad and the
  // index sits on its own (right) axis.
  { id: "udq", title: "Tensiones Ud / Uq", unit: "V", domain: "control",
    series: [{ ch: "inverter.ud_V", slot: 1 }, { ch: "inverter.uq_V", slot: 2 },
             { ch: "inverter.u_mag_V", slot: 3, added: true },
             { ch: "inverter.u_max_V", ref: true, dash: true, added: true },
             { ch: "inverter.mod_index_pct", slot: 5, added: true }] },
  { id: "lq", title: "Inductancia aparente Lq", unit: "µH", domain: "control", height: 110,
    series: [{ ch: "inverter.lq_app_uH", slot: 2 }] },
  { id: "batt_v", title: "Tensión batería", unit: "V", domain: "battery",
    series: [{ ch: "inverter.battery_voltage_V", slot: 1 }, { ch: "bms.pack_V", slot: 3 }] },
  { id: "batt_i", title: "Corriente batería (Sevcon)", unit: "A", domain: "battery",
    series: [{ ch: "inverter.inverter_battery_current_A", slot: 4 }] },
  { id: "power", title: "Potencia", unit: "kW", domain: "battery",
    series: [{ ch: "inverter.power_kW", slot: 5 }] },
  // Running integrals of the battery current and the power (derived.py):
  // same slots as current (4) and power (5); kWh takes the right axis. With
  // a steady pack voltage the two lines lie on top of each other: kWh dashed
  // so both show.
  { id: "energy", title: "Carga y energía gastadas", unit: "Ah", domain: "battery",
    series: [{ ch: "inverter.charge_used_Ah", slot: 4 }, { ch: "inverter.energy_used_kWh", slot: 5, dash: true }] },
  { id: "cells", title: "Celdas", unit: "V", domain: "cells", cells28: true,
    series: [{ ch: "bms.cell_min_V", slot: 1 }, { ch: "bms.cell_max_V", slot: 2 }] },
  { id: "cell_delta", title: "Desequilibrio de celdas", unit: "mV", domain: "cells", height: 110,
    series: [{ ch: "bms.cell_delta_mV", slot: 3 }] },
  { id: "temp_drive", title: "Temperaturas motor / inversor", unit: "°C", domain: "thermal",
    series: [{ ch: "inverter.motor_temp_C", slot: 4 }, { ch: "inverter.heatsink_temp_C", slot: 7 },
             { ch: "adc.mcu_temp_C", slot: 5, on: false }] },
  // The AMS pack has 10 NTCs (BMS_NTC_PACK_COUNT): with 7 slots some share a
  // colour (see SLOT_CLASHES), so the chips and the cursor values name each one.
  { id: "temp_pack", title: "Temperaturas batería (NTC)", unit: "°C", domain: "thermal",
    series: [1, 4, 3, 7, 5, 2, 6, 1, 4, 3].map((slot, i) => ({ ch: `bms.ntc_${i + 1}_C`, slot }))
      .concat([{ ch: "bms.ntc_max_C", slot: 6, on: false }]) },
  { id: "v12", title: "Batería 12 V", unit: "V", domain: "system", height: 110,
    series: [{ ch: "adc.battery_12v_V", slot: 6 }] },
  { id: "logger", title: "Logger SD", unit: "ms", domain: "system", height: 110,
    series: [{ ch: "logger_stats.max_write_ms", slot: 1 }, { ch: "logger_stats.max_sync_ms", slot: 2 }] },
  { id: "ivt", title: "IVT-S (no montado)", unit: "A", domain: "ivt", onlyIfData: true, collapsed: true,
    series: [{ ch: "ivt.pack_current_A", slot: 3 }] },
];

// Slot pairs that are hard to tell apart on the dark page (dataviz palette
// validator, 2026-12-11): normal vision ΔE < 15 or colour-blind ΔE < 8.
// Only s1+s2+s3, s1+s3+s4, s1+s4+s5, s1+s5+s6, s2+s3+s7, s3+s4+s7, s4+s5+s7
// and s5+s6+s7 are three slots that never clash.
export const SLOT_CLASHES = [[1, 7], [2, 4], [2, 5], [2, 6], [3, 5], [3, 6], [4, 6]];
const clashes = (a, b) => SLOT_CLASHES.some(([x, y]) => (x === a && y === b) || (x === b && y === a));

const CHANNEL_SLOT = new Map();
PANELS.forEach((p) => p.series.forEach((s) => s.slot && !CHANNEL_SLOT.has(s.ch) && CHANNEL_SLOT.set(s.ch, s.slot)));

/** Colour slot of a channel added to a chart with ＋: its own slot (a channel
 *  keeps its colour everywhere) unless another channel of that chart already
 *  uses it; then the first slot that is free and clashes with none in use. */
export function slotForExtra(ch, usedSlots) {
  const own = CHANNEL_SLOT.get(ch);
  if (own && !usedSlots.includes(own)) return own;
  const free = [1, 2, 3, 4, 5, 6, 7].filter((s) => !usedSlots.includes(s));
  return free.find((s) => usedSlots.every((u) => !clashes(s, u))) ?? free[0] ?? 1;
}

export const CELL_IDS = Array.from({ length: 28 }, (_, i) => `bms.cell_${String(i + 1).padStart(2, "0")}_V`);

/** Channels shown by some fixed panel (the "Otro canal" picker offers the rest). */
export function channelsInPanels() {
  const ids = new Set(CELL_IDS);
  PANELS.forEach((p) => p.series.forEach((s) => ids.add(s.ch)));
  return ids;
}
