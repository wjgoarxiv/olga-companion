import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

/* Todo 15 probe follow-up: at 320/390 the title row crushed the case chip
 * to 26px and pushed body.scrollWidth to 562 (RS-006 + CF-701 HIGH). The
 * narrow title bar must not crush or overflow the page, and the case chip
 * must keep a usable width. It first scrolled sideways inside itself; that
 * hid the right-hand actions (RS-007 HIGH, plans/agent-link-risks.md row 6),
 * so it now wraps onto more rows instead. */

test('the narrow title bar wraps instead of widening the page or hiding actions', async () => {
  const css = await read('../src/styles/workbench.css');
  assert.match(css, /@media\s*\(max-width:\s*768px\)[\s\S]*?\.wb-titlebar[^{]*\{[^}]*flex-wrap:\s*wrap/s, 'the title bar wraps when narrow');
  assert.doesNotMatch(css, /\.wb-titlebar\s*\{[^}]*overflow-x:\s*auto/s, 'no action is scrolled out of view');
});

test('the case chip keeps a usable width in the narrow title bar', async () => {
  const css = await read('../src/styles/workbench.css');
  assert.match(css, /@media\s*\(max-width:\s*768px\)[\s\S]*?\.wb-crumb\s+\.case-chip[^{]*\{[^}]*min-width:\s*(4\d|5\d|[1-9]\d\d+)px/s, 'the chip never crushes below a usable width');
});
