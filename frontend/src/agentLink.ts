// The app-wide Agent Link store: one 2 s poll of GET /api/agent-link while the status bar or the
// Settings panel shows it.
import { useEffect, useSyncExternalStore } from 'react';
import { apiFetch } from './sessionTransport';
import { jsonOrThrow } from './sessionResponse';
import { createAgentLinkStore, type AgentLinkStore, type LinkSnapshot } from './agentLinkModel.mjs';

let shared: AgentLinkStore | null = null;

export function agentLinkStore(): AgentLinkStore {
  return (shared ??= createAgentLinkStore({
    load: async () => jsonOrThrow(await apiFetch('/api/agent-link', { cache: 'no-store' })),
    pause: async (paused: boolean) => jsonOrThrow(await apiFetch('/api/agent-link/pause', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ paused }),
    })),
  }));
}

export function useAgentLink(): LinkSnapshot {
  const store = agentLinkStore();
  useEffect(() => store.start(), [store]);
  return useSyncExternalStore(store.subscribe, store.getSnapshot, store.getSnapshot);
}
