/** The server's list of changed values, or [] when any entry cannot be read: a part of it is never shown as the whole. */
export function readChanges(raw) {
  if (!Array.isArray(raw)) return [];
  const side = (value) => value === null || typeof value === 'string';
  const whole = raw.every((entry) => entry !== null && typeof entry === 'object'
    && typeof entry.target === 'string' && typeof entry.key === 'string' && side(entry.before) && side(entry.after));
  return whole ? raw.map(({ target, key, before, after }) => ({ target, key, before, after })) : [];
}

/** A save may be approved when its edit lists its changes, or when a new case (no list at all) shows its inputs. */
export function saveIsShown(changes, hasInputs) {
  return changes === undefined ? hasInputs : readChanges(changes).length > 0;
}
