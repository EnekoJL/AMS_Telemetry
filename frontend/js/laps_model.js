// Which laps "Comparar vueltas" shows and marks, without the page.

export const SLOTS = 7;          // colours

/** Numbers of the cut laps, as the lap tower marks them (against the median, not the reference). */
export const cutLaps = (report) => new Set((report?.laps ?? []).filter((l) => l.kind === "lap" && l.cut).map((l) => l.n));

/** The reference and the two fastest whole laps after it. */
export function defaultSelection(laps, refN, cut) {
  const others = laps.filter((l) => l.n !== refN && !cut.has(l.n)).sort((a, b) => a.time_s - b.time_s);
  return [refN, ...others.slice(0, 2).map((l) => l.n)];
}

/** Best time of the whole laps, null if there is none. */
export function bestTime(laps, cut) {
  const times = laps.filter((l) => !cut.has(l.n)).map((l) => l.time_s);
  return times.length ? Math.min(...times) : null;
}

/** First free colour, or null. */
export function freeSlot(used) {
  for (let s = 1; s <= SLOTS; s++) if (!used.has(s)) return s;
  return null;
}
