// Every changed value is shown before approval, and a save whose changes cannot be shown cannot be approved.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { buildOperations, formatDisplay, matchingRows, planExisting, rowUnit, withUnit, writtenValue } from '../src/caseEditModel.mjs';
import { planStepRows } from '../src/planApproval.mjs';
import { readChanges } from '../src/valueChanges.mjs';
import { approvalCardRenderer } from './helpers/render-approval-card.mjs';

const renderCard = await approvalCardRenderer();
const table = readFileSync(new URL('../src/CaseEditTable.tsx', import.meta.url), 'utf8');

const DIAMETER = { target: 'FLOWPATH_1/PIPE Pipe-14', key: 'DIAMETER', before: '330.2 mm', after: '250 mm' };
const START = { target: 'FLOWPATH_2/GEOMETRY GEOMETRY-2', key: 'XSTART', before: '700 m', after: '800 m' };
const publish = (display) => ({
  id: 'a1', name: 'case_publish', kind: 'approval',
  args: { transaction_id: 't'.repeat(32), source_hash: 'a'.repeat(64), compiled_hash: 'b'.repeat(64), destination_rel: 'x.edit1.genkey', context_generation: 1 },
  ...(display ? { display } : {}),
});
const approveButton = (html) => html.match(/<button[^>]*class="[^"]*\bapprove\b[^"]*"[^>]*>/)?.[0] ?? '';

test('the card of a foreign case lists every changed value, linked ones too', () => {
  for (const locale of ['ko', 'en']) {
    const html = renderCard(locale, publish({ changes: [DIAMETER, START] }));
    for (const text of ['FLOWPATH_1/PIPE Pipe-14 DIAMETER', '330.2 mm', '250 mm', 'FLOWPATH_2/GEOMETRY GEOMETRY-2 XSTART', '800 m']) {
      assert.ok(html.includes(text), `${locale}: ${text}`);
    }
    assert.doesNotMatch(html, />changes\./);
    assert.doesNotMatch(approveButton(html), /disabled=""/);
  }
});

test('Approve is off when the changes of a save cannot be shown', () => {
  for (const display of [undefined, {}, { changes: [] }, { changes: [DIAMETER, { target: 'X' }] }]) {
    const html = renderCard('en', publish(display));
    assert.match(approveButton(html), /disabled=""/);
    assert.match(html, /cannot be shown, so this cannot be approved/);
  }
});

test('an edit that shows inputs but no changes is not approvable; a new case is', () => {
  const inputs = [{ group: 'Case', name: 'End time', value: '3600', unit: 's' }];
  assert.match(approveButton(renderCard('en', publish({ inputs, changes: [] }))), /disabled=""/);
  assert.doesNotMatch(approveButton(renderCard('en', publish({ inputs }))), /disabled=""/);
  const [row] = planStepRows({ plan: { steps: [{ index: 1, kind: 'case_publish', inputs, changes: [] }] } }, undefined);
  assert.equal(row.shown, false);
});

test('a plan step that saves a case carries its changes', () => {
  const [row] = planStepRows({ plan: { steps: [{ index: 1, kind: 'case_publish', changes: [DIAMETER] }] } }, undefined);
  assert.deepEqual(row.changes, [DIAMETER]);
  const plan = (step) => renderCard('en', { id: 'p', name: 'action_plan', kind: 'approval', args: {}, display: { plan: { steps: [step] } } });
  assert.ok(plan({ index: 1, kind: 'case_publish', changes: [DIAMETER] }).includes('330.2 mm'));
  assert.match(approveButton(plan({ index: 1, kind: 'case_publish' })), /disabled=""/);
});

test('a list with one unreadable entry is not shown as if it were whole', () => {
  assert.deepEqual(readChanges([DIAMETER, { target: 'X', key: 'Y', before: 3, after: '4' }]), []);
  assert.deepEqual(readChanges(null), []);
});

test('a value of a foreign case is typed in the file\'s own unit', () => {
  const row = {
    id: 'v', target: 'FLOWPATH_2/RESERVOIRCONTACT Res-1', field: 'value', value: 35, unit: 'bara', keyword: 'RESERVOIRCONTACT.PRESSURE',
    op: { op: 'set_case_value', component: 'FLOWPATH_2', keyword: 'RESERVOIRCONTACT', name: 'Res-1', key: 'PRESSURE', unit: 'bara' },
  };
  assert.equal(withUnit(row, formatDisplay(row)), '35 bara');
  assert.equal(rowUnit(row), 'bara');
  assert.deepEqual(buildOperations([row], { v: '40' }).operations, [{ ...row.op, value: 40 }]);
  assert.deepEqual(matchingRows([row], 'res-1 pressure', (r) => r.op.key), [row]);
  assert.deepEqual(matchingRows([row], 'res-1 diameter', (r) => r.op.key), []);
});

test('the file\'s own writing is shown only when it differs from the shown value', () => {
  const end = { id: 'e', target: 'ENDTIME', field: 'end_time_s', value: 86400, unit: 's', op: {} };
  assert.equal(writtenValue({ ...end, written: '1 d' }), '1 d');
  assert.equal(writtenValue({ ...end, written: '86400 s' }), null);
  assert.equal(writtenValue(end), null);
});

test('the table offers a reload after a failed load, a search, the full list and the old errors apart', () => {
  assert.match(table, /kind: 'load', title: t\('caseEdit\.loadFailed'\)/);
  assert.match(table, /problem\.kind !== 'refused'\s*\?\s*<Button[^>]*onClick=\{\(\) => \{ void load\(\); \}\}/);
  assert.match(table, /type="search"/);
  assert.match(table, /<ValueChangeList changes=\{changes\} \/>/);
  assert.match(table, /void approve\(\); \}\} disabled=\{changes\.length === 0\}/);
  assert.match(table, /t\('caseEdit\.existingTitle'/);
  assert.deepEqual(planExisting({ validation: { existing: ['[X014] old', ''] } }), ['[X014] old']);
});
