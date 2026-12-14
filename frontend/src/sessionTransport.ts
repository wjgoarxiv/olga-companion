import type { Health, ProviderInfo } from './types';
import { jsonOrThrow } from './sessionResponse';
import { isPackagedLocation, obtainSessionToken } from './sessionTokenSource.mjs';

const PACKAGED_SIDECAR_ORIGIN = 'http://127.0.0.1:8865';

export type TransportFailureCode = 'local_runtime_offline' | 'local_session_expired';
export type TransportFailureState = 'offline' | 'reconnecting';

export class TransportFailure extends Error {
  readonly name = 'TransportFailure';
  readonly retryable = true;

  private constructor(
    readonly code: TransportFailureCode,
    readonly state: TransportFailureState,
    readonly operatorMessage: string,
  ) {
    super(operatorMessage);
  }

  static offline(): TransportFailure {
    return new TransportFailure('local_runtime_offline', 'offline', 'Local runtime is offline');
  }

  static expired(): TransportFailure {
    return new TransportFailure('local_session_expired', 'reconnecting', 'Local session expired');
  }
}

export function isTransportFailure(error: unknown): error is TransportFailure {
  return error instanceof TransportFailure;
}

type TransportFailureListener = (failure: TransportFailure) => void;
const failureListeners = new Set<TransportFailureListener>();

export function subscribeTransportFailures(listener: TransportFailureListener): () => void {
  failureListeners.add(listener);
  return () => failureListeners.delete(listener);
}

function publishFailure(failure: TransportFailure): void {
  for (const listener of failureListeners) {
    try {
      listener(failure);
    } catch {
      // A UI observer cannot change the outcome of the request it observes.
    }
  }
}

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

function resolveLocalInput(input: RequestInfo | URL): RequestInfo | URL {
  if (typeof input !== 'string' || !input.startsWith('/')) return input;
  const { location } = window;
  const packaged = location.hostname === 'tauri.localhost' || location.protocol === 'tauri:';
  return packaged ? new URL(input, PACKAGED_SIDECAR_ORIGIN) : input;
}

async function localFetch(input: RequestInfo | URL, init: RequestInit): Promise<Response> {
  try {
    return await fetch(resolveLocalInput(input), init);
  } catch (error: unknown) {
    if (isAbort(error)) throw error;
    const failure = TransportFailure.offline();
    publishFailure(failure);
    throw failure;
  }
}

// The per-boot token is rotated by safe hydration and read at request time.
let sessionToken = '';

export async function fetchSessionToken(): Promise<string> {
  try {
    sessionToken = await obtainSessionToken({
      packaged: isPackagedLocation(window.location),
      native: async () => (await import('@tauri-apps/api/core')).invoke<string>('session_token'),
      http: async () => {
        const response = await localFetch('/api/session/token', { cache: 'no-store' });
        return ((await jsonOrThrow(response)) as { token: string }).token;
      },
    });
  } catch (error: unknown) {
    if (isTransportFailure(error)) throw error;
    // The shell has no token yet (the backend is still starting or did not start).
    const failure = TransportFailure.offline();
    publishFailure(failure);
    throw failure;
  }
  return sessionToken;
}

export async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set('X-Session-Token', sessionToken);
  const response = await localFetch(input, { ...init, headers });
  if (response.status === 401) {
    const failure = TransportFailure.expired();
    publishFailure(failure);
    throw failure;
  }
  return response;
}

export async function fetchHealth(): Promise<Health> {
  return (await jsonOrThrow(await localFetch('/health', { cache: 'no-store' }))) as Health;
}

/** `fresh` waits for each connected provider's live model list (Settings → AI provider). */
export async function fetchProviders({ fresh = false }: { fresh?: boolean } = {}): Promise<ProviderInfo[]> {
  const body = (await jsonOrThrow(await apiFetch(fresh ? '/api/providers?fresh=1' : '/api/providers'))) as { providers: ProviderInfo[] };
  return body.providers;
}
