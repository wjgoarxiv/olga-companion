// Agent Link port (plans/agent-link-port.md row 5): timing and file view of the connect preview.
import test from 'node:test';
import assert from 'node:assert/strict';
import { PASTE_MS, LINE_MS, registerMarks, fileLines, typed, copyLabelKey, fileName, isApp } from '../src/connectGuide.mjs';

test('the config file view marks only the entry lines as added, inside the servers key', () => {
  const entry = '"olga-companion": {\n  "command": "x.exe",\n  "env": {\n    "OLGA_BRIDGE_SECRET": "••••••••"\n  }\n}';
  const lines = fileLines(entry, 'mcpServers');
  assert.deepEqual(lines.slice(0, 3).map((l) => l.mark), ['ctx', 'fold', 'ctx']);
  assert.equal(lines[2].text, '  "mcpServers": {');
  const added = lines.filter((l) => l.mark === 'add');
  assert.equal(added.length, 6);
  assert.equal(added[0].text, '    "olga-companion": {');
  assert.deepEqual(lines.slice(-2).map((l) => l.text), ['  }', '}']);
});

test('the timeline: a CLI pastes the line, then prints; an app presses its menu, then lines appear one by one', () => {
  const cli = registerMarks('cli', 'x'.repeat(100), 0);
  assert.equal(cli.typedAt, 600 + 100 * PASTE_MS);
  assert.equal(cli.outAt, cli.typedAt + 600);
  assert.equal(cli.linked, cli.outAt);
  assert.ok(cli.end > cli.outAt);
  const app = registerMarks('app', '', 6);
  assert.ok(app.menuAt < app.pressAt && app.pressAt < app.fileAt && app.fileAt < app.linesAt);
  assert.equal(app.linked, app.linesAt + 6 * LINE_MS);
  assert.equal(app.end, app.linked + 1800);
});

test('typing shows nothing before it starts and never more than the text', () => {
  assert.equal(typed('hello', 0, 100, 10), '');
  assert.equal(typed('hello', 130, 100, 10), 'hel');
  assert.equal(typed('hello', 10_000, 100, 10), 'hello');
});

test('the copy button says what it copies; file names come from either slash', () => {
  assert.equal(copyLabelKey('cli'), 'connectPreview.copyCommand');
  assert.equal(copyLabelKey('app'), 'connectPreview.copyEntry');
  assert.equal(isApp(undefined), false);
  assert.equal(fileName('C:\\Users\\me\\.cursor\\mcp.json'), 'mcp.json');
  assert.equal(fileName('/home/me/.gemini/antigravity/mcp_config.json'), 'mcp_config.json');
  assert.equal(fileName(null), '');
});
