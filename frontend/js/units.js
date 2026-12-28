// Units of one chart: the first is the left axis, the second the right one,
// and a third one has no axis (it would be drawn on a scale that is not its own).

export const MAX_UNITS = 2;

/** Units of those channels, in order. first = unit of the panel, or undefined. */
export function unitsOf(ids, unitOf, first) {
  const list = first === undefined ? [] : [first];
  for (const id of ids) if (!list.includes(unitOf(id))) list.push(unitOf(id));
  return list.slice(0, MAX_UNITS);
}

export const unitFits = (units, unit) => units.includes(unit) || units.length < MAX_UNITS;

/** The channels that have an axis. */
export function withAxis(ids, unitOf, first) {
  const units = unitsOf(ids, unitOf, first);
  return ids.filter((id) => units.includes(unitOf(id)));
}
