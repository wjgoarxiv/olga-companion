// Agent Link port (plans/agent-link-port.md rows 3-4): the live card, the status-bar chip and the logos, rendered.
import test from 'node:test';
import assert from 'node:assert/strict';
import { reviewNotesRenderer } from './helpers/render-review-notes.mjs';
import { EMPTY_LINK, parseSnapshot } from '../src/agentLinkModel.mjs';

const running = parseSnapshot({
  connected: true, paused: false, product: 'claude-code', label: 'Claude Code', client: 'claude-code 2.1.0',
  active_tool: 'results_profile', active_id: 'r1', last_seen_at: '2026-12-07T10:00:05+00:00',
  events: [
    { id: 'r1', product: 'claude-code', label: 'Claude Code', tool: 'results_profile', state: 'running', elapsed_s: 2.4, summary: '', at: '2026-12-07T10:00:05+00:00' },
    { id: 'e1', product: 'claude-code', label: 'Claude Code', tool: 'no_such_tool', state: 'error', elapsed_s: 0.01, summary: 'Unknown tool: no_such_tool.', at: '2026-12-07T10:00:03+00:00' },
    { id: 'p1', product: 'codex', label: 'Codex', tool: 'fluids_starter_tab', state: 'pending', elapsed_s: 0.2, summary: 'Waiting for approval in the app', at: '2026-12-07T10:00:02+00:00' },
    { id: 'c1', product: 'claude-code', label: 'Claude Code', tool: 'session', state: 'connected', elapsed_s: null, summary: '', at: '2026-12-07T10:00:00+00:00' },
  ],
});

test('the live card names the connected tool, the running call with its seconds, and every recent call with its result', async () => {
  const { renderAgentLink } = await reviewNotesRenderer();
  const html = renderAgentLink('ko', running);
  assert.match(html, /data-link-state="running"/);
  assert.match(html, /연결됨/);
  assert.match(html, /claude-code 2\.1\.0/);
  assert.match(html, /실행 중[^]*results_profile[^]*2\.4 s/);
  assert.match(html, /오류[^]*/);
  assert.match(html, /Unknown tool: no_such_tool\./);
  assert.match(html, /승인 대기/);
  assert.match(html, /MCP 세션 시작/);
  assert.equal((html.match(/class="agent-link-event"/g) ?? []).length, 4);
  assert.match(html, /role="switch" aria-checked="false"/);
  assert.match(html, /data-provider="claude-code"/);
  assert.match(html, /data-provider="codex"/);
});

test('paused, the switch is on and the card says writes stop while reads answer', async () => {
  const { renderAgentLink } = await reviewNotesRenderer();
  const html = renderAgentLink('en', { ...EMPTY_LINK, paused: true });
  assert.match(html, /role="switch" aria-checked="true"/);
  assert.match(html, />Resume</);
  assert.match(html, /cannot write, run or stop anything; reads still answer/);
  assert.match(renderAgentLink('ko', { ...EMPTY_LINK, paused: true }), /쓰기·실행·중지는 거절하고, 읽기는 계속 답해요/);
  assert.match(html, /No calls yet/);
});

test('the status-bar chip stays hidden until a tool is seen, then shows the tool and the running call', async () => {
  const { renderAgentLinkChip } = await reviewNotesRenderer();
  assert.equal(renderAgentLinkChip('en', EMPTY_LINK), '');
  const html = renderAgentLinkChip('en', running);
  assert.match(html, /Claude Code · results_profile/);
  assert.match(html, /data-link-state="running"/);
  assert.match(html, /aria-label="Agent Link: Claude Code · results_profile\. Open Connect AI tools"/);
  assert.match(renderAgentLinkChip('ko', { ...EMPTY_LINK, paused: true }), /에이전트 연결 일시정지/);
});

test('each AI tool row carries its own logo and a Preview button', async () => {
  const { renderAiToolRow } = await reviewNotesRenderer();
  const logos = { 'claude-code': /D97757|--logo-claude/, gemini: /--logo-gemini/, codex: /M9\.205 8\.658/, grok: /M9\.27 15\.29/, opencode: /M180 60H60V240H180V60ZM240 300H0V0H240V300Z/, antigravity: /M89\.754 92\.75c4\.667 3\.5/ };
  for (const [product, mark] of Object.entries(logos)) {
    const html = renderAiToolRow('ko', { product, label: product, mode: 'command', path: null, connected: false }, null, () => {});
    assert.match(html, mark, product);
    assert.match(html, />미리보기</, product);
    assert.doesNotMatch(html, /data-provider-logo="plug"/, product);
  }
  const unknown = renderAiToolRow('ko', { product: 'some-new-tool', label: 'New', mode: 'command', path: null, connected: false }, null, () => {});
  assert.match(unknown, /data-provider-logo="plug"/);
});

test('Cursor is no longer an AI tool: its logo is gone and the intro does not name it', async () => {
  const { readFileSync } = await import('node:fs');
  const logo = readFileSync(new URL('../src/ProviderLogo.tsx', import.meta.url), 'utf8');
  assert.doesNotMatch(logo, /Cursor|cursor/);
  for (const locale of ['en', 'ko']) {
    const text = readFileSync(new URL(`../src/i18n/${locale}.ts`, import.meta.url), 'utf8');
    const lede = text.match(/'aiTools\.lede': '([^\n]*)',/);
    assert.ok(lede, locale);
    assert.doesNotMatch(lede[1], /Cursor/, locale);
  }
});
