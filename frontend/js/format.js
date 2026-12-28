// Number / time formatting, limit classification, the speed colour ramp.

const DECIMALS = { "rpm": 0, "%": 0, "km/h": 1, "Nm": 1, "A": 1, "V": 2, "kW": 1, "°C": 1, "mV": 0, "ms": 0, "As": 0, "Ah": 3, "kWh": 3, "°": 0, "µH": 1, "": 0 };

export function decimalsFor(id, unit) {
  if (/^bms\.cell_(\d\d|min|max)_V$/.test(id)) return 3;
  return DECIMALS[unit] ?? 2;
}

/** toFixed without "-0". */
export function fixed(v, digits = 0) {
  const text = Number(v).toFixed(digits);
  return Number(text) === 0 ? text.replace("-", "") : text;
}

export function fmtValue(v, id, unit) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return fixed(v, decimalsFor(id, unit));
}

/** Seconds -> "m:ss.s" (or "h:mm:ss" past one hour). */
export function fmtTime(s, decimals = 1) {
  if (s === null || s === undefined || Number.isNaN(s)) return "—";
  const k = 10 ** decimals, neg = Math.round(s * k) < 0 ? "-" : "";
  s = Math.round(Math.abs(s) * k) / k;                       // rounded first: never "0:60.0"
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  const ss = sec.toFixed(decimals).padStart(decimals ? 3 + decimals : 2, "0");
  return h ? `${neg}${h}:${String(m).padStart(2, "0")}:${ss.split(".")[0]}` : `${neg}${m}:${ss}`;
}

export function fmtDuration(s) {
  s = Math.round(s);
  const m = Math.floor(s / 60), sec = s % 60;
  return m ? `${m} min ${sec} s` : `${sec} s`;
}

export function fmtBytes(b) {
  if (b > 1 << 20) return `${(b / (1 << 20)).toFixed(1)} MB`;
  if (b > 1 << 10) return `${(b / (1 << 10)).toFixed(0)} KB`;
  return `${b} B`;
}

export const escapeHtml = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ---- limits ----------------------------------------------------------------
const globToRegex = (g) => new RegExp("^" + g.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*") + "$");
let compiled = [];

export function setLimits(limits) {
  compiled = (limits || []).map((l) => ({ ...l, re: l.channels.map(globToRegex) }));
}

export function limitFor(id) {
  return compiled.find((l) => l.re.some((r) => r.test(id))) || null;
}

/** "crit" | "warn" | "" for a value against its channel limit. */
export function limitClass(id, v) {
  const l = limitFor(id);
  if (!l || v === null || v === undefined) return "";
  if ((l.red_hi !== undefined && v >= l.red_hi) || (l.red_lo !== undefined && v <= l.red_lo)) return "crit";
  if ((l.amber_hi !== undefined && v >= l.amber_hi) || (l.amber_lo !== undefined && v <= l.amber_lo)) return "warn";
  return "";
}

// ---- speed ramp: blue (slow) -> cyan -> green -> yellow -> orange -> red (fast),
// "turbo"-like, as in motorsport telemetry (user choice 2026-11-28) -------------
const RAMP = ["#3b4cc0", "#1fa8e0", "#2fd27a", "#f2d43a", "#ff8a1f", "#e8333b"];
export const RAMP_CSS = `linear-gradient(90deg, ${RAMP.join(", ")})`;

const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
export function rampColor(x) {
  const f = Math.min(Math.max(x, 0), 1) * (RAMP.length - 1);
  const i = Math.min(Math.floor(f), RAMP.length - 2);
  const a = hex(RAMP[i]), b = hex(RAMP[i + 1]), k = f - i;
  return `rgb(${a.map((c, j) => Math.round(c + (b[j] - c) * k)).join(",")})`;
}

// ---- Spanish numbers and lap times -------------------------------------------
const nfCache = new Map();
/** 1234.5 -> "1234,5" (es-ES, no thousands separator under 10 000). */
export function fmtNum(v, decimals = 1) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  if (!nfCache.has(decimals)) {
    nfCache.set(decimals, new Intl.NumberFormat("es-ES", { minimumFractionDigits: decimals, maximumFractionDigits: decimals }));
  }
  return nfCache.get(decimals).format(Number(fixed(v, decimals)));
}

/** Lap time 83.139 -> "1:23.14" (timing screens use a dot). */
export function fmtLap(s) {
  if (s === null || s === undefined) return "—";
  s = Math.round(s * 100) / 100;
  const m = Math.floor(s / 60);
  const rest = (s - m * 60).toFixed(2).padStart(5, "0");
  return `${m}:${rest}`;
}

export function fmtDelta(s) {
  if (s === null || s === undefined) return "";
  return s === 0 ? "mejor" : `+${s.toFixed(2)}`;
}
