import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

// .trend-line is a non-scaling stroke, so a dash normalised with pathLength is measured in screen
// pixels: once the chart is wider than its 600-unit viewBox the end of the series is never painted.
const read = async (path) => readFile(new URL(path, import.meta.url), 'utf8');

test('the trend line draws in without a dash, so a wide chart shows the whole series', async () => {
  const css = await read('../src/styles/results.css');
  const chart = await read('../src/TrendChart.tsx');
  const drawRules = css.match(/[^{}]*\.trend-draw[^{]*\{[^}]*\}/g);
  assert.ok(drawRules, 'the draw-in rule exists');
  for (const rule of drawRules) assert.doesNotMatch(rule, /stroke-dash/);
  const keyframes = css.match(/@keyframes trend-draw-in \{.*\}/)[0];
  assert.doesNotMatch(keyframes, /stroke-dash/);
  assert.doesNotMatch(chart, /pathLength/);
});
