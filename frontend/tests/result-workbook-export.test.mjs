// A result can be exported as an Excel workbook (.xlsx) beside the CSV button.
import assert from 'node:assert/strict';
import test from 'node:test';
import { resultAnalysisRenderer } from './helpers/render-result-analysis.mjs';

const r = await resultAnalysisRenderer();

test('the Excel workbook button sits next to the CSV button, in English and Korean', () => {
  assert.match(r.renderAnalysis('en', {}), /class="[^"]*result-export[^"]*"[^>]*>(?:<[^>]+>)*Export Excel file/);
  assert.match(r.renderAnalysis('ko', {}), /엑셀 파일 내보내기/);
});

test('a workbook receipt names the Excel file and offers to save it', () => {
  const csvExport = { variable: 'PT', position: 'B', unit: 'bar', download_path: 'C:/x/selected.xlsx', row_count: 2, workbook: true };
  const en = r.renderAnalysis('en', { csvExport });
  assert.match(en, /Excel file ready/);
  assert.match(en, /Save Excel file as…/);
  assert.doesNotMatch(en, /CSV export ready/);
  const ko = r.renderAnalysis('ko', { csvExport });
  assert.match(ko, /엑셀 파일 준비됨/);
  assert.match(ko, /엑셀 파일 저장…/);
});

function captureFetch(reply) {
  const bodies = [];
  globalThis.window ??= { location: { hostname: 'localhost', protocol: 'http:' } };
  globalThis.fetch = async (_url, init) => {
    bodies.push(JSON.parse(init.body));
    return new Response(JSON.stringify(reply), { status: 200, headers: { 'Content-Type': 'application/json' } });
  };
  return bodies;
}

test('the request carries workbook only when an Excel file is asked for', async () => {
  const bodies = captureFetch({ ok: true, csv: 'x.csv', xlsx: 'x.xlsx' });
  await r.exportSelectedCsv('run:a/case.tpl', 'PT', 'B', undefined, false, true);
  const profile = await r.exportProfileCsv('run:a/case.ppl', 'HOL', 'MAIN', undefined, false, true);
  await r.exportProfileCsv('run:a/case.ppl', 'HOL', 'MAIN');
  assert.equal(profile.xlsx, 'x.xlsx');
  assert.deepEqual(bodies, [
    { path: 'run:a/case.tpl', variables: ['PT'], position: 'B', workbook: true },
    { path: 'run:a/case.ppl', variables: ['HOL'], branch: 'MAIN', workbook: true },
    { path: 'run:a/case.ppl', variables: ['HOL'], branch: 'MAIN' },
  ]);
});
