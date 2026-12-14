// plans/agent-link-risks.md row 3: tool-row buttons and preview chips keep their visible size,
// and an invisible ::before widens only what a finger or pointer can hit to 44px.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const css = readFileSync(new URL('../src/styles/agent-link.css', import.meta.url), 'utf8');

function rule(selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const found = [...css.matchAll(new RegExp(`(^|\\n|,\\s*)${escaped}\\s*(,[^{]*)?\\{([^}]*)\\}`, 'g'))];
  return found.map((m) => m[3]).join('\n');
}

/* rule() reads only top-level (desktop) rules: at touch widths settings.css and the media blocks
   here draw these controls 44px on purpose. */
test('at desktop widths tool-row buttons are not made 44px tall; their hit area is', () => {
  assert.doesNotMatch(rule('.ai-tool-actions button'), /min-height:\s*44px/);
  assert.match(rule('.ai-tool-actions button'), /position:\s*relative/);
  const hit = rule('.ai-tool-actions button::before');
  assert.match(hit, /content:\s*''/);
  assert.match(hit, /position:\s*absolute/);
  assert.match(hit, /min-height:\s*44px|height:\s*44px/);
});

test('tool-row buttons use the app button look, not the browser default', () => {
  const settings = readFileSync(new URL('../src/styles/settings.css', import.meta.url), 'utf8');
  const look = settings.match(/\n\.ai-tool-actions button \{([^}]*)\}/);
  assert.ok(look, 'a top-level .ai-tool-actions button rule');
  assert.match(look[1], /border:\s*1px solid var\(--hairline\)/);
  assert.match(look[1], /background:\s*var\(--raised\)/);
  assert.match(look[1], /font:[^;]*var\(--font-ui\)/);
  assert.doesNotMatch(look[1], /min-height:\s*44px/, 'drawn size stays; the hit area is widened separately');
  assert.match(settings, /\.ai-tool-actions button:focus-visible\s*\{[^}]*outline:\s*2px solid var\(--focus\)/);
});

test('every theme block defines the OpenCode and Antigravity logo colours', () => {
  const base = readFileSync(new URL('../src/styles/base.css', import.meta.url), 'utf8');
  const blocks = [base.indexOf(':root {'), base.indexOf(':root:not([data-theme="light"])'), base.indexOf(':root[data-theme="dark"]')];
  for (const start of blocks) {
    assert.ok(start >= 0);
    const block = base.slice(start, base.indexOf('}', start));
    for (const token of ['--logo-opencode-frame', '--logo-opencode-inner', '--logo-opencode-frame-alt', '--logo-opencode-inner-alt', '--logo-antigravity']) {
      assert.match(block, new RegExp(`${token}:`), `${token} at ${start}`);
    }
  }
  const selected = rule(".cp-chip[aria-pressed='true'] .provider-logo");
  assert.match(selected, /--logo-antigravity:\s*var\(--on-select\)/);
  assert.match(selected, /--logo-opencode-frame:\s*var\(--logo-opencode-frame-alt\)/);
});

test('at desktop widths preview chips and the close button keep their size and get the same hit area', () => {
  for (const selector of ['.cp-chip', '.cp-close']) {
    assert.doesNotMatch(rule(selector), /min-height:\s*44px/, selector);
    assert.match(rule(`${selector}::before`), /position:\s*absolute/, `${selector}::before`);
  }
});
