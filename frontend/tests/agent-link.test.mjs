// Agent Link port (plans/agent-link-port.md row 3): the live store and how a call reads.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createAgentLinkStore, parseSnapshot, linkTone, elapsedText, EMPTY_LINK } from '../src/agentLinkModel.mjs';

const live = {
  connected: true, paused: false, product: 'claude-code', label: 'Claude Code', client: 'claude-code 2.1.0',
  active_tool: 'olga_glossary', active_id: 'a1', last_seen_at: '2026-12-07T10:00:00+00:00',
  events: [{ id: 'a1', product: 'claude-code', label: 'Claude Code', client: null, tool: 'olga_glossary', state: 'running', elapsed_s: 1.2, summary: '', at: '2026-12-07T10:00:00+00:00' }],
};

test('a snapshot from the app is read field by field; anything odd becomes the empty state', () => {
  const snap = parseSnapshot(live);
  assert.equal(snap.connected, true);
  assert.equal(snap.activeTool, 'olga_glossary');
  assert.equal(snap.events[0].state, 'running');
  assert.deepEqual(parseSnapshot(null), EMPTY_LINK);
  assert.deepEqual(parseSnapshot({ events: [{ id: 3 }, 'x'] }).events, []);
  assert.equal(parseSnapshot({ events: [{ id: 'b', state: 'weird', tool: 't', product: 'codex' }] }).events[0].state, 'ok');
});

test('the store polls while something listens, keeps the last snapshot on a failure, and stops after', async () => {
  let calls = 0;
  let fail = false;
  const timers = [];
  const store = createAgentLinkStore({
    load: async () => { calls += 1; if (fail) throw new Error('offline'); return live; },
    pause: async (paused) => ({ ...live, paused }),
    pollMs: 2000,
    setTimer: (fn, ms) => { timers.push({ fn, ms, on: true }); return timers.length - 1; },
    clearTimer: (id) => { timers[id].on = false; },
  });
  const stop = store.start();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(calls, 1);
  assert.equal(store.getSnapshot().activeTool, 'olga_glossary');
  assert.equal(timers[0].ms, 2000);
  fail = true;
  await timers[0].fn();
  assert.equal(store.getSnapshot().connected, true, 'a failed poll keeps what was shown');
  await store.setPaused(true);
  assert.equal(store.getSnapshot().paused, true);
  stop();
  assert.equal(timers[0].on, false);
});

test('each call state has one tone, and seconds read short', () => {
  assert.equal(linkTone('ok'), 'pass');
  assert.equal(linkTone('error'), 'fail');
  assert.equal(linkTone('refused'), 'warn');
  assert.equal(linkTone('pending'), 'info');
  assert.equal(linkTone('running'), 'signal');
  assert.equal(elapsedText(0.042), '0.04 s');
  assert.equal(elapsedText(3.456), '3.5 s');
  assert.equal(elapsedText(75), '1:15');
  assert.equal(elapsedText(null), '');
});
