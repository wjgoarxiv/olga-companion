// Agent Link: the live feed of outside AI tools (GET /api/agent-link), polled while shown.

const STATES = new Set(['connected', 'running', 'ok', 'pending', 'error', 'refused']);

export const EMPTY_LINK = Object.freeze({
  connected: false, paused: false, product: null, label: null, client: null,
  activeTool: null, activeId: null, lastSeenAt: null, events: Object.freeze([]),
});

const text = (value) => (typeof value === 'string' && value ? value : null);

export function parseSnapshot(raw) {
  if (!raw || typeof raw !== 'object') return EMPTY_LINK;
  const events = [];
  for (const item of Array.isArray(raw.events) ? raw.events : []) {
    if (!item || typeof item !== 'object' || typeof item.id !== 'string' || !item.id) continue;
    events.push({
      id: item.id,
      product: text(item.product) ?? '',
      label: text(item.label) ?? text(item.product) ?? '',
      client: text(item.client),
      tool: text(item.tool) ?? '',
      state: STATES.has(item.state) ? item.state : 'ok',
      elapsed: typeof item.elapsed_s === 'number' && Number.isFinite(item.elapsed_s) ? item.elapsed_s : null,
      summary: text(item.summary) ?? '',
      at: text(item.at),
    });
  }
  return {
    connected: raw.connected === true,
    paused: raw.paused === true,
    product: text(raw.product),
    label: text(raw.label),
    client: text(raw.client),
    activeTool: text(raw.active_tool),
    activeId: text(raw.active_id),
    lastSeenAt: text(raw.last_seen_at),
    events,
  };
}

/** One shared poll: it runs while at least one view listens, and keeps the last snapshot when a poll fails. */
export function createAgentLinkStore({ load, pause, pollMs = 2000, setTimer = setInterval, clearTimer = clearInterval }) {
  let snapshot = EMPTY_LINK;
  let timer = null;
  let refs = 0;
  const listeners = new Set();
  const emit = () => { for (const fn of listeners) fn(); };

  async function refresh() {
    try {
      snapshot = parseSnapshot(await load());
      emit();
    } catch {
      // The app is starting or offline: keep what is shown.
    }
  }

  return {
    subscribe(listener) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    getSnapshot: () => snapshot,
    refresh,
    async setPaused(paused) {
      try {
        snapshot = parseSnapshot(await pause(paused));
        emit();
      } catch {
        await refresh();
      }
    },
    start() {
      refs += 1;
      if (refs === 1) {
        void refresh();
        timer = setTimer(() => refresh(), pollMs);
      }
      return () => {
        refs = Math.max(0, refs - 1);
        if (refs === 0 && timer !== null) {
          clearTimer(timer);
          timer = null;
        }
      };
    },
  };
}

const TONES = { ok: 'pass', connected: 'pass', error: 'fail', refused: 'warn', pending: 'info', running: 'signal' };

export function linkTone(state) {
  return TONES[state] ?? 'mute';
}

export function elapsedText(seconds) {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds)) return '';
  if (seconds < 1) return `${seconds.toFixed(2)} s`;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}
