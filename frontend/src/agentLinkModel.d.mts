export type LinkState = 'connected' | 'running' | 'ok' | 'pending' | 'error' | 'refused';

export type LinkEvent = {
  readonly id: string;
  readonly product: string;
  readonly label: string;
  readonly client: string | null;
  readonly tool: string;
  readonly state: LinkState;
  readonly elapsed: number | null;
  readonly summary: string;
  readonly at: string | null;
};

export type LinkSnapshot = {
  readonly connected: boolean;
  readonly paused: boolean;
  readonly product: string | null;
  readonly label: string | null;
  readonly client: string | null;
  readonly activeTool: string | null;
  readonly activeId: string | null;
  readonly lastSeenAt: string | null;
  readonly events: readonly LinkEvent[];
};

export type AgentLinkStore = {
  subscribe(listener: () => void): () => void;
  getSnapshot(): LinkSnapshot;
  refresh(): Promise<void>;
  setPaused(paused: boolean): Promise<void>;
  start(): () => void;
};

export const EMPTY_LINK: LinkSnapshot;
export function parseSnapshot(raw: unknown): LinkSnapshot;
export function createAgentLinkStore(options: {
  load: () => Promise<unknown>;
  pause: (paused: boolean) => Promise<unknown>;
  pollMs?: number;
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (id: unknown) => void;
}): AgentLinkStore;
export function linkTone(state: LinkState): 'pass' | 'fail' | 'warn' | 'info' | 'signal' | 'mute';
export function elapsedText(seconds: number | null): string;
