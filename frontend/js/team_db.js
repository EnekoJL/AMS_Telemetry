// Team database strip of the sessions page: state, folder and name of this PC,
// and sharing the recordings that are only here.
import { api } from "./api.js";
import { escapeHtml } from "./format.js";

/** Real recordings of this PC that the team database does not have. */
export function onlyHere({ sessions, shared }) {
  return shared.connected ? sessions.filter((s) => s.shared !== shared.db_id && !s.sim_data) : [];
}

/** One line for the strip: [kind, text]; kind = off, ok or warn. */
export function teamStatus({ remote, shared }) {
  if (!shared.connected) return ["off", "Sin conectar: las sesiones y las notas solo están en este PC"];
  const waiting = shared.pending ? ` · ${shared.pending} ${shared.pending === 1 ? "cambio" : "cambios"} sin enviar` : "";
  if (!shared.reachable) return ["warn", `No se ve la carpeta del equipo: abre Google Drive${waiting}`];
  const drive = remote.length ? ` · ${remote.length} en Drive sin descargar` : "";
  return ["ok", `Conectada como ${shared.author}${drive}${waiting}`];
}

export class TeamDb {
  constructor({ toast, refresh }) {
    this.toast = toast;
    this.refresh = refresh;
    this.el = document.getElementById("team-db");
    this.editing = false;
  }

  render(data) {
    this.data = data;
    const { shared } = data;
    const [kind, text] = teamStatus(data);
    const mine = shared.reachable ? onlyHere(data) : [];
    this.el.innerHTML = `
      <div class="team-line"><b>Base de datos del equipo</b> <span class="team-${kind}">${escapeHtml(text)}</span>
        <span class="team-actions">
          ${mine.length ? `<button class="small" data-share>Compartir ${mine.length} ${mine.length === 1 ? "sesión" : "sesiones"} de este PC</button>` : ""}
          <button class="small ghost" data-config>${shared.connected ? "Cambiar" : "Conectar"}</button>
        </span></div>
      <form class="team-form" autocomplete="off" ${this.editing ? "" : "hidden"}>
        <label>Tu nombre <input name="author" maxlength="40" value="${escapeHtml(shared.author)}"></label>
        <label class="wide">Carpeta de la base de datos en este PC <input name="dir" maxlength="400" value="${escapeHtml(shared.dir)}"
          placeholder="G:\\Mi unidad\\…\\Telemetría_BD"></label>
        <button type="submit" class="small">Guardar</button>
        ${shared.connected ? `<button type="button" class="small ghost" data-off title="No borra nada">Desconectar</button>` : ""}
      </form>`;
    const form = this.el.querySelector("form");
    this.el.querySelector("[data-config]").addEventListener("click", () => {
      this.editing = !this.editing;
      form.hidden = !this.editing;
      if (this.editing) form.elements.author.focus();
    });
    form.addEventListener("submit", (e) => { e.preventDefault(); this.save(form.elements.dir.value, form.elements.author.value); });
    this.el.querySelector("[data-off]")?.addEventListener("click", () => this.save("", shared.author));
    this.el.querySelector("[data-share]")?.addEventListener("click", (e) => this.shareAll(mine, e.target));
  }

  async save(dir, author) {
    try {
      const st = await api.setShared(dir, author);
      this.editing = false;
      this.toast(st.connected ? "Conectado a la base de datos del equipo" : "Desconectado: no se ha borrado nada");
      await this.refresh();
    } catch (err) { this.toast(err.message, true); }
  }

  async shareAll(list, button) {
    button.disabled = true;
    let done = 0;
    try {
      for (const s of list) {
        button.textContent = `Compartiendo ${done + 1} de ${list.length}…`;
        await api.share(s.id);
        done += 1;
      }
      this.toast(`${done} ${done === 1 ? "sesión compartida" : "sesiones compartidas"} con el equipo`);
    } catch (err) {
      this.toast(`${done} de ${list.length} compartidas. ${err.message}`, true);
    }
    await this.refresh();
  }
}
