// Sessions drawer: saved sessions, loose recordings to import, upload with progress.
import { api } from "./api.js";
import { escapeHtml, fmtBytes, fmtDuration, fmtNum } from "./format.js";
import { dateLabel } from "./setup.js";
import { state } from "./state.js";
import { TeamDb } from "./team_db.js";

const DAYS = ["dom", "lun", "mar", "mié", "jue", "vie", "sáb"];
const NOT_OPENED = `<span class="dim" title="Se calcula al abrir la sesión">—</span>`;
const NO_CURRENT = `<span class="dim" title="Sin corriente de batería del Sevcon en esta grabación">·</span>`;
/** Ah / kWh cell: value, not counted yet (session never opened) or no data. */
const energyCell = (s, key, d) => (!s.energy ? NOT_OPENED : s.energy[key] == null ? NO_CURRENT : fmtNum(s.energy[key], d));
const fmtN = (v, unit) => (v === null || v === undefined ? "" : `${Number(v.toFixed ? v.toFixed(2) : v)}${unit}`);

export class Sessions {
  constructor({ onOpen, onEdit, toast }) {
    this.onOpen = onOpen;
    this.onEdit = onEdit;
    this.toast = toast;
    this.drawer = document.getElementById("drawer");
    this.table = document.getElementById("session-table");
    this.loose = document.getElementById("loose-list");
    this.bar = document.getElementById("upload-bar");
    this.all = [];
    this.team = new TeamDb({ toast, refresh: () => this.refresh() });
    this.filters = { q: document.getElementById("sess-q"), day: document.getElementById("sess-day"),
      crown: document.getElementById("sess-crown"), ls: document.getElementById("sess-ls") };
    Object.values(this.filters).forEach((f) => f.addEventListener("input", () => this.renderTable()));
    const input = document.getElementById("file-input");
    input.addEventListener("change", () => { if (input.files[0]) this.upload(input.files[0]); input.value = ""; });
    const dz = document.getElementById("dropzone");
    dz.addEventListener("click", () => input.click());
    dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("over"); });
    dz.addEventListener("dragleave", () => dz.classList.remove("over"));
  }

  async open() {
    this.drawer.hidden = false;
    await this.refresh();
  }

  close() { this.drawer.hidden = true; }

  get isOpen() { return !this.drawer.hidden; }

  async refresh() {
    let data;
    try { data = await api.sessions(); } catch (err) { this.toast(err.message, true); return; }
    this.shared = data.shared;
    this.all = data.sessions.concat(data.remote).sort((a, b) => (a.id < b.id ? 1 : -1));
    this.team.render(data);
    this.fillFilters();
    this.renderTable();

    this.loose.innerHTML = data.loose.length ? data.loose.map((f) => `
      <li><span class="meta">${escapeHtml(f.name)}, ${fmtBytes(f.size_B)}</span>
        <button class="small" data-name="${escapeHtml(f.name)}">Importar</button></li>`).join("")
      : `<li class="muted">Ninguna (los .bin sueltos en logs/ aparecen aquí)</li>`;
    this.loose.querySelectorAll("button[data-name]").forEach((b) =>
      b.addEventListener("click", () => this.importLoose(b.dataset.name, b)));
  }

  fillFilters() {
    const keep = (sel, opts, all) => {
      const v = sel.value;
      sel.innerHTML = `<option value="">${all}</option>` + opts.map(([val, txt]) => `<option value="${escapeHtml(val)}">${escapeHtml(txt)}</option>`).join("");
      if (opts.some(([val]) => val === v)) sel.value = v;
    };
    const days = [...new Set(this.all.map((s) => s.id.slice(0, 10)))];
    keep(this.filters.day, days.map((d) => [d, d.split("-").reverse().join("-")]), "Todos los días");
    const crowns = [...new Set(this.all.map((s) => s.setup?.crown).filter((v) => v != null))].sort((a, b) => b - a);
    keep(this.filters.crown, crowns.map((c) => [String(c), `Corona ${c}`]), "Todas las coronas");
    const ls = [...new Set(this.all.map((s) => s.setup?.ls_uH).filter((v) => v != null))].sort((a, b) => a - b);
    keep(this.filters.ls, ls.map((l) => [String(l), `Ls ${l} µH`]), "Todas las Ls");
  }

  filtered() {
    const q = this.filters.q.value.trim().toLowerCase();
    const day = this.filters.day.value, crown = this.filters.crown.value, ls = this.filters.ls.value;
    return this.all.filter((s) => {
      const st = s.setup || {};
      if (day && !s.id.startsWith(day)) return false;
      if (crown && String(st.crown) !== crown) return false;
      if (ls && String(st.ls_uH) !== ls) return false;
      if (q && ![st.name, st.dcf, st.notes, s.source_name, s.id].some((x) => x && String(x).toLowerCase().includes(q))) return false;
      return true;
    });
  }

  renderTable() {
    const rows = this.filtered();
    if (!this.all.length) { this.table.innerHTML = `<p class="muted">Ninguna sesión todavía: sube una grabación .bin.</p>`; return; }
    if (!rows.length) { this.table.innerHTML = `<p class="muted">Ninguna sesión con estos filtros.</p>`; return; }
    const head = `<tr><th>Nombre</th><th>Hora</th><th>Corona</th><th>DCF / mapa</th><th>Ls</th><th>Sat.</th>
      <th>Im min</th><th>Mod.</th><th title="Par pedido a gas 100 % (escala del puño)">Par ped.</th><th>Pasadas</th><th>Duración</th><th title="Carga gastada (neta)">Ah</th>
      <th title="Energía gastada (neta)">kWh</th><th>Notas</th><th></th></tr>`;
    const out = [];
    let day = null;
    for (const s of rows) {
      const d = s.id.slice(0, 10);
      if (d !== day) {
        day = d;
        const date = new Date(`${d}T12:00:00Z`);
        out.push(`<tr class="day"><td colspan="15">${DAYS[date.getUTCDay()]} ${d.split("-").reverse().join("-")}` +
          `${this.dayTotal(d)}</td></tr>`);
      }
      const st = s.setup || {};
      const tags = (s.sim_data ? `<span class="tag tag-sim">SIM</span>` : "") +
        (s.lost_records ? `<span class="tag tag-lost">${s.lost_records} perdidos</span>` : "") +
        (s.remote ? `<span class="tag tag-team" title="Está en Drive; al abrirla se descarga a este PC">en Drive</span>` : "") +
        (!s.remote && this.shared.connected && s.shared !== this.shared.db_id ? `<span class="tag tag-local" title="El equipo todavía no la ve">solo aquí</span>` : "");
      out.push(`<tr class="sess${!s.remote && s.id === state.sessionId ? " current" : ""}" data-id="${escapeHtml(s.id)}"${s.remote ? ` data-sha="${escapeHtml(s.sha256)}"` : ""}>
        <td class="name">${st.name ? escapeHtml(st.name) : `<span class="dim">sin nombre</span>`} ${tags}</td>
        <td class="num">${escapeHtml(dateLabel(s.id).slice(6))}</td>
        <td class="num">${st.crown ?? ""}</td>
        <td>${escapeHtml(st.dcf || "")}</td>
        <td class="num">${fmtN(st.ls_uH, " µH")}</td>
        <td class="num">${fmtN(st.sat_pct, " %")}</td>
        <td class="num">${fmtN(st.im_min_A, " A")}</td>
        <td class="num">${fmtN(st.mod_max_pct, " %")}</td>
        <td class="num">${fmtN(st.torque_cmd_Nm, " Nm")}</td>
        <td class="num">${s.pulls_n ?? `<span class="dim" title="Se cuenta al abrir la sesión">—</span>`}</td>
        <td class="num">${fmtDuration(s.duration_s || 0)}</td>
        <td class="num">${energyCell(s, "ah", 2)}</td>
        <td class="num">${energyCell(s, "kwh", 3)}</td>
        <td class="notes" title="${escapeHtml(st.notes || "")}">${escapeHtml(st.notes || "")}</td>
        <td class="edit">${s.remote ? "" : `<button class="small ghost" data-edit="${escapeHtml(s.id)}" title="Nombre y configuración">✎ Editar</button>`}</td>
      </tr>`);
    }
    this.table.innerHTML = `<table>${head}${out.join("")}</table>`;
    this.table.querySelectorAll("tr.sess").forEach((tr) => tr.addEventListener("click", (e) => {
      if (e.target.closest("[data-edit]")) return;
      if (tr.dataset.sha) { this.fetchShared(tr); return; }
      this.close();
      this.onOpen(tr.dataset.id);
    }));
    this.table.querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", () => this.onEdit(b.dataset.edit)));
  }

  /** Day row: Ah / kWh of every real recording of that day (whatever the
   *  filters: it is what came out of the battery). Charging in between is not
   *  known here: take it off by hand. */
  dayTotal(day) {
    const real = this.all.filter((s) => s.id.startsWith(day) && !s.sim_data);
    const known = real.filter((s) => s.energy?.ah != null && s.energy?.kwh != null);
    const notOpened = real.filter((s) => !s.energy).length;
    if (!known.length) return "";
    const ah = known.reduce((a, s) => a + s.energy.ah, 0);
    const kwh = known.reduce((a, s) => a + s.energy.kwh, 0);
    return `<span class="day-total" title="Suma de las salidas del día (sin las simuladas). Si se ha cargado entre medias, réstalo.">` +
      `Total del día <b>${fmtNum(ah, 2)} Ah</b> · <b>${fmtNum(kwh, 3)} kWh</b>` +
      `${notOpened ? ` · <span class="dim">${notOpened} sin abrir</span>` : ""}</span>`;
  }

  /** Team recording that is not on this PC: download, decode and open. */
  async fetchShared(tr) {
    if (this.fetching) return;
    this.fetching = true;
    tr.classList.add("busy");
    this.toast("Descargando de Drive y decodificando…");
    try {
      const res = await api.fetchShared(tr.dataset.sha);
      this.close();
      await this.onOpen(res.id);
    } catch (err) {
      tr.classList.remove("busy");
      this.toast(err.message, true);
    } finally {
      this.fetching = false;
    }
  }

  async importLoose(name, button) {
    button.disabled = true;
    button.textContent = "Decodificando…";
    try {
      const res = await api.importLoose(name);
      this.close();
      await this.onOpen(res.id);
      this.toast(res.share_error || (res.existed ? "Ya estaba importada: abierta" : `Importada como ${res.id}`), !!res.share_error);
      if (!res.existed) this.onEdit(res.id, { fresh: true });
    } catch (err) {
      this.toast(err.message, true);
      button.disabled = false;
      button.textContent = "Importar";
    }
  }

  async upload(file) {
    if (!/\.(bin|csv)$/i.test(file.name)) { this.toast("Solo grabaciones .bin o CSV de RaceBox", true); return; }
    const fill = this.bar.querySelector(".upload-fill");
    const text = this.bar.querySelector(".upload-text");
    this.bar.hidden = false;
    const progress = (p) => {
      fill.style.width = `${Math.round(p * 100)}%`;
      text.textContent = p < 1 ? `Subiendo ${file.name}… ${Math.round(p * 100)} %`
        : `Decodificando ${file.name} y escribiendo los CSV…`;
    };
    progress(0);
    try {
      const res = await api.upload(file, progress);
      this.close();
      await this.onOpen(res.id);
      this.toast(res.share_error || (res.existed ? "Esta grabación ya estaba guardada: abierta" : `Guardada en logs/${res.id}`), !!res.share_error);
      if (!res.existed) this.onEdit(res.id, { fresh: true });
    } catch (err) {
      this.toast(`No se pudo subir: ${err.message}`, true);
    } finally {
      this.bar.hidden = true;
    }
  }
}
