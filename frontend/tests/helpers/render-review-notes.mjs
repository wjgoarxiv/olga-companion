import { mkdtemp, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { rolldown } from 'rolldown';

const src = (p) => fileURLToPath(new URL(`../../src/${p}`, import.meta.url));
const ENTRY = 'review-notes-render-entry';

const entrySource = `
import React, { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ChartUnitBar from ${JSON.stringify(src('ChartUnitBar.tsx'))};
import { ReviewedChangeItem } from ${JSON.stringify(src('CaseEditTable.tsx'))};
import { FluidFreshnessFacts } from ${JSON.stringify(src('FluidFreshness.tsx'))};
import { CaseLintList, KeywordCoverageMap } from ${JSON.stringify(src('CaseChecks.tsx'))};
import { RunFailurePanel } from ${JSON.stringify(src('RunFailurePanel.tsx'))};
import { CaseDiffResult } from ${JSON.stringify(src('CaseCompare.tsx'))};
import { CrossRunPicker } from ${JSON.stringify(src('CrossRunPicker.tsx'))};
import { CapabilityReason, capabilityReason } from ${JSON.stringify(src('EnvDrawer.tsx'))};
import { ko as KO_STRINGS } from ${JSON.stringify(src('i18n/ko.ts'))};
import { VersionMatrix, SupportText } from ${JSON.stringify(src('SupportInfo.tsx'))};
import TrendChart from ${JSON.stringify(src('TrendChart.tsx'))};
import { TrendDataTable } from ${JSON.stringify(src('TrendDataTable.tsx'))};
import { ambiguousGuide } from ${JSON.stringify(src('SweepParameterPicker.tsx'))};
import SweepSummaryTable from ${JSON.stringify(src('SweepSummaryTable.tsx'))};
import ToastQueue, { pushToast, dismissToast } from ${JSON.stringify(src('ui/Toast.tsx'))};
import { RunSweepStatus, sweepPreviewRunnable as runnable } from ${JSON.stringify(src('RunSweepStatus.tsx'))};
export const sweepPreviewRunnable = runnable;
import { AiToolRow } from ${JSON.stringify(src('AiToolsPanel.tsx'))};
import { AgentLinkView } from ${JSON.stringify(src('AgentLinkPanel.tsx'))};
import { AgentLinkChipView } from ${JSON.stringify(src('shell/AgentLinkChip.tsx'))};
import { TutorialResumeChip } from ${JSON.stringify(src('TutorialSpotlight.tsx'))};
import ClosedApprovals from ${JSON.stringify(src('ClosedApprovals.tsx'))};
import WorkspaceBar from ${JSON.stringify(src('WorkspaceBar.tsx'))};
import { CaseDeleteFacts } from ${JSON.stringify(src('CaseDeleteCard.tsx'))};
import ErrorDetail from ${JSON.stringify(src('ErrorDetail.tsx'))};
import EditFromRun from ${JSON.stringify(src('EditFromRun.tsx'))};
import DisplayValue from ${JSON.stringify(src('DisplayValue.tsx'))};
import ProfilePanel from ${JSON.stringify(src('ProfilePanel.tsx'))};
import { CasePreflightPanel } from ${JSON.stringify(src('CasePreflight.tsx'))};
import { setLocale, translate } from ${JSON.stringify(src('i18n/index.ts'))};

export function sweepAmbiguousGuide(locale, names) {
  return ambiguousGuide((key, vars) => translate(locale, key, vars), names);
}

React.useSyncExternalStore = (_subscribe, getSnapshot) => getSnapshot();

export function renderUnitBar(locale, series) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(ChartUnitBar, {
    series, view: { quantity_kind: 'point' }, valueLabel: 'PT', disabled: false, onChange: () => {},
  }));
}

export function renderFluidFreshness(locale, rows) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(FluidFreshnessFacts, { rows }));
}

export function renderLint(locale, warnings) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(CaseLintList, { warnings }));
}

export function renderCoverage(locale, coverage) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(KeywordCoverageMap, { coverage }));
}

export function renderFailedRun(locale, stopReason, failure = null, props = {}, outputs = []) {
  setLocale(locale);
  const status = {
    run_id: 'run-1', state: 'failed', exit_code: 65, elapsed_ms: 1000, log_tail: '', outputs,
    source_name: 'case.genkey', stop_reason: stopReason, failure,
  };
  return renderToStaticMarkup(createElement(RunFailurePanel, { status, ...props }));
}

export function renderSweepSummary(locale, rows, initialSort) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(SweepSummaryTable, { rows, initialSort }));
}

export function renderSweepPreview(locale, preview) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(RunSweepStatus, { preview, status: null }));
}

export function renderCaseDiff(locale, diff) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(CaseDiffResult, { diff }));
}

export function renderCrossRunPicker(locale, runs, variable) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(CrossRunPicker, { runs, variable, disabled: false, onPick: () => {} }));
}

export function envReason(locale, cap) {
  return capabilityReason(cap, (key, vars) => translate(locale, key, vars), (key) => Object.prototype.hasOwnProperty.call(KO_STRINGS, key));
}

export function renderSupportText(locale, bundle) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(SupportText, { bundle }));
}

export function renderVersionMatrix(locale, rows) {
  setLocale(locale);
  return renderToStaticMarkup(React.createElement(VersionMatrix, { rows }));
}

export function renderCapabilityReason(locale, cap) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(CapabilityReason, { cap }));
}

export function renderTrendChart(series, overlays) {
  setLocale('en');
  return renderToStaticMarkup(createElement(TrendChart, { series, overlays, unit: 'bara' }));
}

export function renderTrendChartSynced(series, timeSpan, hoverTime) {
  setLocale('en');
  return renderToStaticMarkup(createElement(TrendChart, { series, unit: '-', timeSpan, hoverTime, onHoverTime: () => {} }));
}

export function renderProfileError(locale, error, errorCode) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(ProfilePanel, { profile: null, loading: false, error, errorCode }));
}

export function renderTwoTrendCharts(series) {
  setLocale('en');
  return renderToStaticMarkup(createElement('div', null,
    createElement(TrendChart, { series, unit: '-' }), createElement(TrendChart, { series: { ...series, variable: 'HOL' }, unit: '-' })));
}

export function renderTrendTable(locale, series, unit) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(TrendDataTable, { series, unit, id: 'tt' }));
}

export function renderTrendChartIn(locale, series) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(TrendChart, { series, unit: 'bara' }));
}

export function renderAiToolRow(locale, tool, outcome = null, onPreview = undefined) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(AiToolRow, { tool, outcome, busy: false, onConnect: () => {}, onRemove: () => {}, onPreview }));
}

export function renderAgentLink(locale, link) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(AgentLinkView, { link, onPause: () => {} }));
}

export function renderAgentLinkChip(locale, link) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(AgentLinkChipView, { link, onOpen: () => {} }));
}

export function renderResumeChip(locale, index, total) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(TutorialResumeChip, { index, total, onResume: () => {} }));
}

export function renderReviewedChange(locale, change) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(ReviewedChangeItem, { change }));
}

export function renderErrorDetail(locale, code, text) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(ErrorDetail, { code, text }));
}

export function renderDisplayValue(locale, value, unit, withRaw = false) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(DisplayValue, { value, unit, withRaw }));
}

export function renderEditFromRun(locale, result) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(EditFromRun, { result }));
}

export function renderCasePreflightList(locale, items) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(CasePreflightPanel, { items, rel: 'case.genkey', onOpenRow: () => {} }));
}

export function renderWorkspaceBar(locale, activeName) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(WorkspaceBar, {
    activeName, cases: [], root: 'C:/ws', contextGeneration: 0, onPick: () => {}, onClose: () => {}, onContextSelected: () => {},
  }));
}

export function renderCaseDeleteFacts(locale, review, error = null) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(CaseDeleteFacts, { review, error, busy: false, onApprove: () => {}, onCancel: () => {} }));
}

export function renderClosedApprovals(locale, items, open = false) {
  setLocale(locale);
  return renderToStaticMarkup(createElement(ClosedApprovals, { items, open }));
}

// Raise a toast in one language, then show the queue after switching to another.
export function renderToastAfterSwitch(raiseLocale, showLocale, input) {
  setLocale(raiseLocale);
  const id = pushToast(input);
  setLocale(showLocale);
  const html = renderToStaticMarkup(createElement(ToastQueue));
  dismissToast(id);
  return html;
}
`;

let rendererPromise;

export function reviewNotesRenderer() {
  rendererPromise ??= (async () => {
    const bundle = await rolldown({
      input: ENTRY,
      platform: 'node',
      plugins: [{
        name: 'review-notes-entry',
        resolveId: (id) => (id === ENTRY ? `\0${ENTRY}` : id.endsWith('.css') ? '\0css-stub' : null),
        load: (id) => (id === `\0${ENTRY}` ? entrySource : id === '\0css-stub' ? 'export {};' : null),
      }],
      resolve: { extensions: ['.tsx', '.ts', '.mjs', '.js'] },
      transform: { define: { 'process.env.NODE_ENV': '"production"' } },
    });
    const { output } = await bundle.generate({ format: 'esm' });
    const dir = await mkdtemp(join(tmpdir(), 'review-notes-'));
    const file = join(dir, 'render.mjs');
    await writeFile(file, output[0].code);
    return import(pathToFileURL(file).href);
  })();
  return rendererPromise;
}
