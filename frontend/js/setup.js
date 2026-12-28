// Bike setup of a recording (session.json "setup"): name, crown, Sevcon DCF and
// parameters, notes. Labels used everywhere + the form to fill or correct it.
import { api } from "./api.js";
import { escapeHtml } from "./format.js";

// [field, label, unit, input attributes]
export const CONFIG = [
  ["crown", "Corona", "dientes", 'type="number" step="1" min="20" max="150" list="setup-crowns"'],
  ["dcf", "DCF / mapa", "", 'type="text" maxlength="120" list="setup-dcfs" placeholder="fk1_100_100_-250"'],
  ["ls_uH", "Ls (4641subA)", "µH", 'type="number" step="any" min="0" max="1000"'],
  ["sat_pct", "Saturación mín. de Ls (4641sub2B)", "%", 'type="number" step="any" min="0" max="100"'],
  ["im_min_A", "Im min (4641sub3)", "A", 'type="number" step="any" min="-1000" max="0" placeholder="-250"'],
  ["mod_max_pct", "Modulación máx. (4641sub1E)", "%", 'type="number" step="any" min="10" max="120"'],
  ["torque_cmd_Nm", "Par pedido a gas 100 % (escala del puño)", "Nm", 'type="number" step="any" min="0" max="300" placeholder="100"'],
];
const NUMERIC = new Set(["crown", "ls_uH", "sat_pct", "im_min_A", "mod_max_pct", "torque_cmd_Nm"]);
const KNOWN_DCFS = ["fk1_100_35_-250", "fk1_100_35_-300", "fk1_100_40_-250", "fk1_100_40_-300", "fk1_100_100_-250"];

const num = (v) => (Number.isInteger(v) ? String(v) : String(Number(v.toFixed(2))));

/** "72 · 100_100_-250 · L40 Sat100 · Im-250 · Mod95 · Par120" ("" if nothing is set). */
export function setupSummary(s) {
  if (!s) return "";
  const parts = [];
  if (s.crown != null) parts.push(`${s.crown}`);
  if (s.dcf) parts.push(s.dcf.replace(/^fk1_/, ""));
  const ls = [s.ls_uH != null ? `L${num(s.ls_uH)}` : "", s.sat_pct != null ? `Sat${num(s.sat_pct)}` : ""].filter(Boolean).join(" ");
  if (ls) parts.push(ls);
  if (s.im_min_A != null) parts.push(`Im${num(s.im_min_A)}`);
  if (s.mod_max_pct != null) parts.push(`Mod${num(s.mod_max_pct)}`);
  if (s.torque_cmd_Nm != null) parts.push(`Par${num(s.torque_cmd_Nm)}`);
  return parts.join(" · ");
}

/** "12-12 12:31:05" from a session id (folder name). */
export function dateLabel(id) {
  const m = /^\d{4}-(\d\d)-(\d\d)_(\d\d)-(\d\d)-(\d\d)/.exec(id || "");
  return m ? `${m[2]}-${m[1]} ${m[3]}:${m[4]}:${m[5]}` : id;
}

/** Name the user gave, else the setup summary, else the date. */
export function sessionLabel(entry) {
  if (!entry) return "";
  return entry.setup?.name || setupSummary(entry.setup) || dateLabel(entry.id);
}

// ---- form ---------------------------------------------------------------------------------

export class SetupForm {
  constructor({ toast, onSaved }) {
    this.toast = toast;
    this.onSaved = onSaved;
    this.el = document.getElementById("setup-modal");
    this.el.addEventListener("click", (e) => { if (e.target === this.el) this.close(); });
  }

  get isOpen() { return !this.el.hidden; }

  close() { this.el.hidden = true; }

  /** Opens the form for one session. fresh = just uploaded: prefilled from the
   *  previous session's setup (nothing is saved until Guardar). */
  async open(sessionId, { fresh = false } = {}) {
    let sessions = [], setups = [];
    try {
      [{ sessions }, { setups }] = await Promise.all([api.sessions(), api.setups()]);
    } catch (err) { this.toast(err.message, true); return; }
    const entry = sessions.find((s) => s.id === sessionId) || { id: sessionId };
    const previous = sessions.find((s) => s.id !== sessionId && s.setup && setupSummary(s.setup) && s.id < sessionId)
      || sessions.find((s) => s.id !== sessionId && s.setup && setupSummary(s.setup));
    const current = entry.setup || {};
    const start = fresh && !entry.setup && previous ? { ...previous.setup, name: "", notes: "" } : current;
    const dcfs = [...new Set(KNOWN_DCFS.concat(setups.map((s) => s.dcf).filter(Boolean)))];

    this.el.innerHTML = `
      <form class="modal-box setup-box" autocomplete="off">
        <header><h2>Configuración de la moto · ${escapeHtml(dateLabel(sessionId))}</h2>
          <button type="button" class="close" data-x aria-label="Cerrar">✕</button></header>
        <div class="setup-body">
          ${fresh ? `<p class="setup-note">Grabación nueva. ${previous ? "Viene rellena con la configuración de la sesión anterior: cambia lo que no sea igual." : "Rellena lo que sepas; se puede cambiar después."}</p>` : ""}
          <div class="setup-quick">
            ${previous ? `<button type="button" class="small" data-prev>Igual que la anterior (${escapeHtml(sessionLabel(previous))})</button>` : ""}
            ${setups.length ? `<select data-used><option value="">Configuraciones usadas…</option>${setups.map((s, i) =>
              `<option value="${i}">${escapeHtml(setupSummary(s))} (${s.sessions} ${s.sessions === 1 ? "sesión" : "sesiones"})</option>`).join("")}</select>` : ""}
          </div>
          <label class="setup-row wide"><span>Nombre</span>
            <input name="name" type="text" maxlength="80" placeholder="p. ej. T3 L40 Sat100" value="${escapeHtml(start.name || "")}"></label>
          ${CONFIG.map(([k, label, unit, attrs]) => `
            <label class="setup-row"><span>${escapeHtml(label)}${unit ? ` <i>${escapeHtml(unit)}</i>` : ""}</span>
              <input name="${k}" ${attrs} value="${escapeHtml(start[k] ?? "")}"></label>`).join("")}
          <label class="setup-row wide"><span>Notas</span>
            <textarea name="notes" maxlength="500" rows="2" placeholder="pista húmeda, piloto, lo que se note…">${escapeHtml(start.notes || "")}</textarea></label>
          <datalist id="setup-crowns"><option value="72"><option value="64"><option value="58"></datalist>
          <datalist id="setup-dcfs">${dcfs.map((d) => `<option value="${escapeHtml(d)}">`).join("")}</datalist>
          <p class="setup-note dim">La grabación no se toca y se puede corregir cuando quieras.${entry.shared ? " Lo que guardes lo ve todo el equipo." : ""}${current.edited_by ? ` Último cambio: ${escapeHtml(current.edited_by)}, ${escapeHtml(new Date(current.edited_at).toLocaleString("es-ES", { dateStyle: "short", timeStyle: "short" }))}.` : ""}</p>
        </div>
        <footer class="setup-foot">
          <button type="button" class="ghost" data-x>Cancelar</button>
          <button type="submit" class="btn-hv">Guardar</button>
        </footer>
      </form>`;
    const form = this.el.querySelector("form");
    const fill = (s) => CONFIG.forEach(([k]) => { form.elements[k].value = s[k] ?? ""; });
    this.el.querySelectorAll("[data-x]").forEach((b) => b.addEventListener("click", () => this.close()));
    form.querySelector("[data-prev]")?.addEventListener("click", () => fill(previous.setup));
    form.querySelector("[data-used]")?.addEventListener("change", (e) => {
      if (e.target.value !== "") fill(setups[Number(e.target.value)]);
    });
    form.addEventListener("submit", (e) => { e.preventDefault(); this.save(sessionId, form); });
    form.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); this.close(); } });
    this.el.hidden = false;
    form.elements.name.focus();
  }

  async save(sessionId, form) {
    const body = {};
    for (const k of ["name", "notes", ...CONFIG.map(([key]) => key)]) {
      const raw = form.elements[k].value.trim();
      body[k] = raw === "" ? null : NUMERIC.has(k) ? Number(raw) : raw;
    }
    try {
      const setup = await api.setSetup(sessionId, body);
      this.close();
      this.toast("Configuración guardada");
      this.onSaved(sessionId, setup);
    } catch (err) {
      this.toast(`No se pudo guardar: ${err.message}`, true);
    }
  }
}
