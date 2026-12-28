// HTTP calls to the AMS Viewer backend.
async function json(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) {
    let detail = "";
    try { detail = (await r.json()).detail; } catch { /* not JSON */ }
    if (Array.isArray(detail)) detail = detail.map((d) => `${(d.loc || []).slice(-1)[0] ?? ""}: ${d.msg}`).join("; ");
    throw new Error(detail || `HTTP ${r.status}`);
  }
  return r.json();
}

const base = (id) => `/api/sessions/${encodeURIComponent(id)}`;

export const api = {
  version: () => json("/api/version"),
  sessions: () => json("/api/sessions"),
  meta: (id) => json(base(id)),
  track: (id) => json(`${base(id)}/track`),
  files: (id) => json(`${base(id)}/files`),
  fileUrl: (id, name) => `${base(id)}/files/${encodeURIComponent(name)}`,
  zipUrl: (id) => `${base(id)}/zip`,
  series: (id, ids, t0, t1, n, signal) =>
    json(`${base(id)}/series?` + new URLSearchParams({ ch: ids.join(","), t0, t1, n }), { signal }),
  at: (id, t, signal) => json(`${base(id)}/at?t=${t}`, { signal }),
  circuits: () => json("/api/circuits"),
  circuit: (id) => json(`/api/circuits/${encodeURIComponent(id)}`),
  circuitSample: (id) => json(`/api/circuits/${encodeURIComponent(id)}/sample`),
  motion: (id) => json(`${base(id)}/motion`),
  ghosts: (id) => json(`${base(id)}/ghosts`),
  laps: (id) => json(`${base(id)}/laps`),
  lapCompare: (id, ref) => json(`${base(id)}/lapcompare` + (ref === null || ref === undefined ? "" : `?ref=${ref}`)),
  setShared: (dir, author) => json("/api/shared", {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dir, author }),
  }),
  share: (id) => json(`${base(id)}/share`, { method: "POST" }),
  fetchShared: (sha256) => json("/api/shared/fetch", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ sha256 }),
  }),
  setups: () => json("/api/setups"),
  setSetup: (id, body) => json(`${base(id)}/setup`, {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  }),
  setGate: (id, lat, lon) => json(`${base(id)}/gate`, {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ lat, lon }),
  }),
  resetGate: (id) => json(`${base(id)}/gate`, { method: "DELETE" }),
  importLoose: (name) => json("/api/sessions/import", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }),
  }),

  /** Upload with progress (0..1 while sending; the server then decodes). */
  upload(file, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/sessions");
      xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
      xhr.upload.onload = () => onProgress(1);
      xhr.onload = () => {
        let body = {};
        try { body = JSON.parse(xhr.responseText); } catch { /* empty */ }
        if (xhr.status < 300) resolve(body);
        else reject(new Error(body.detail || `HTTP ${xhr.status}`));
      };
      xhr.onerror = () => reject(new Error("Error de red"));
      const form = new FormData();
      form.append("file", file);
      xhr.send(form);
    });
  },
};
