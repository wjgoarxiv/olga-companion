// Timing and file view of the "How it connects" preview. The other product's own words (its
// `mcp add` output, its settings menu) and the masked line or entry come from the sidecar
// (ai_tool_connect.py), so this module only places them in time.

export const ENTRY_NAME = 'olga-companion';

/** Typed text advances one character every CHAR_MS; a pasted line fills in faster. */
export const CHAR_MS = 34;
export const PASTE_MS = 12;
/** One added config line appears every LINE_MS. */
export const LINE_MS = 380;

export function isApp(kind) {
  return kind === 'app';
}

/** The desktop app's MCP file around the pasted entry: the entry's lines are marked as added. */
export function fileLines(entry, serversKey) {
  return [
    { text: '{', mark: 'ctx' },
    { text: '  …', mark: 'fold' },
    { text: `  ${JSON.stringify(serversKey)}: {`, mark: 'ctx' },
    ...entry.split('\n').map((text) => ({ text: `    ${text}`, mark: 'add' })),
    { text: '  }', mark: 'ctx' },
    { text: '}', mark: 'ctx' },
  ];
}

/** Scene timing (ms from the start): a CLI pastes its line, then prints; an app opens its MCP file from its menu. */
export function registerMarks(kind, command, addedLines) {
  if (!isApp(kind)) {
    const typedAt = 600 + command.length * PASTE_MS;
    const outAt = typedAt + 600;
    return { typedAt, outAt, menuAt: 0, pressAt: 0, fileAt: 0, linesAt: 0, linked: outAt, end: outAt + 2400 };
  }
  const menuAt = 500;
  const pressAt = menuAt + 800;
  const fileAt = pressAt + 700;
  const linesAt = fileAt + 500;
  const linked = linesAt + addedLines * LINE_MS;
  return { typedAt: 0, outAt: 0, menuAt, pressAt, fileAt, linesAt, linked, end: linked + 1800 };
}

/** How much of `text` is typed by `elapsed`, when typing starts at `from`, one character every `rate` ms. */
export function typed(text, elapsed, from = 0, rate = CHAR_MS) {
  if (elapsed <= from) return '';
  return text.slice(0, Math.min(text.length, Math.floor((elapsed - from) / rate)));
}

export function copyLabelKey(kind) {
  return isApp(kind) ? 'connectPreview.copyEntry' : 'connectPreview.copyCommand';
}

/** The file name a path ends in. */
export function fileName(path) {
  const parts = String(path ?? '').split(/[\\/]/);
  return parts[parts.length - 1] || String(path ?? '');
}
