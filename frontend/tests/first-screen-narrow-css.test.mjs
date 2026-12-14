import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

const css = (name) => readFile(new URL(`../src/styles/${name}`, import.meta.url), 'utf8');

/* Bodies of every `@media (max-width: 768px)` block in a stylesheet. */
function narrowBlocks(text) {
  const out = [];
  const re = /@media \(max-width: 768px\)[^{]*\{/g;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    let depth = 1;
    let i = m.index + m[0].length;
    const start = i;
    while (depth > 0 && i < text.length) {
      if (text[i] === '{') depth += 1;
      if (text[i] === '}') depth -= 1;
      i += 1;
    }
    out.push(text.slice(start, i - 1));
  }
  return out.join('\n');
}

test('narrow title-bar actions wrap and are drawn 44px', async () => {
  const narrow = narrowBlocks(await css('workbench.css'));
  assert.match(narrow, /\.wb-title-actions\s*\{[^}]*flex-wrap:\s*wrap/);
  assert.match(narrow, /\.wb-title-actions \.wb-btn:not\(\[data-busy="true"\]\)::after\s*\{\s*content:\s*none/, 'no hit-area extender overlaps a wrapped row');
  assert.match(narrow, /\.wb-title-actions \.ui-iconbutton\s*\{[^}]*width:\s*44px/, 'icon buttons stay square');
  assert.match(narrow, /\.wb-title-actions \.wb-btn[^{]*\{[^}]*min-height:\s*44px/);
});

test('on phone widths the three-row title bar scrolls away instead of covering a quarter of the screen', async () => {
  const text = await css('workbench.css');
  const phone = text.match(/@media \(max-width: 560px\) \{([\s\S]*?)\n\}/);
  assert.ok(phone, 'a 560px block exists');
  assert.match(phone[1], /\.wb-titlebar\s*\{[^}]*position:\s*static/);
});

test('narrow empty workspace grows with the page instead of scrolling inside itself', async () => {
  const narrow = narrowBlocks(await css('workspace.css'));
  assert.match(narrow, /\.ws-canvas\.empty\s*\{[^}]*height:\s*auto/);
});

test('skip link and tutorial buttons are drawn 44px on touch widths', async () => {
  assert.match(await css('shell.css'), /\.skip-link\s*\{[^}]*min-height:\s*44px/);
  const tutorialCss = await css('tutorial.css');
  assert.match(tutorialCss, /\.tutorial-welcome\s*\{[^}]*max-height:\s*calc\(100dvh - 32px\)[^}]*overflow-y:\s*auto/, 'the welcome card never runs off a short window');
  const tutorial = narrowBlocks(tutorialCss);
  assert.match(tutorial, /\.tutorial-primary[^{]*\{[^}]*min-height:\s*44px/);
  assert.match(await css('controls.css'), /@media \(max-width: 768px\), \(pointer: coarse\) \{\s*\.ui-button\s*\{[^}]*min-height:\s*44px/);
});
