import type { SolverProgress } from './runContracts';
import { jsonOrThrow } from './sessionResponse';
import { apiFetch } from './sessionTransport';
import { publishTaskbarObservation } from './taskbarRunFeed.mjs';

export interface SweepCaseStatus {
  index: number;
  path: string;
  valid: boolean;
  validation_errors: string[];
  params: Record<string, unknown>[];
  run_id: string | null;
  state: string;
  ok: boolean;
  pvt_files: string[];
  /** Boundary or source points outside or near the base case's fluid table; a warning only. */
  range_flags?: SweepRangeFlag[];
  exit_code?: number | null;
  elapsed_ms?: number;
  log_tail?: string;
  error?: string;
  cancel_requested: boolean;
  solver_progress: SolverProgress;
}

export interface SweepRangeFlag {
  origin: string;
  kind: string;
  quantity: 'pressure' | 'temperature';
  value: string;
  status: 'outside' | 'near';
  relation: 'above' | 'below';
}

export interface SweepStatus {
  sweep_id: string;
  plan_id: string;
  state: string;
  ok: boolean;
  dry_run: boolean;
  base: string;
  strategy: string;
  sweeps: string[];
  timeout_s: number;
  output_dir: string;
  cases: SweepCaseStatus[];
  case_count: number;
  counts: Readonly<Record<string, number>>;
  elapsed_ms: number;
  approval_payload: {
    sweep_id: string;
    plan_id: string;
  };
}

export interface SweepParameterOption {
  path: string;
  keyword: string;
  key: string;
  /** The value the case writes now, with its unit. */
  current?: string;
}

export interface SweepParameterCatalog {
  parameters: SweepParameterOption[];
  /** Paths written more than once in the case; a sweep cannot tell which one to change. */
  ambiguous: string[];
}

export async function fetchSweepParameters(
  base: string,
  signal?: AbortSignal,
): Promise<SweepParameterCatalog> {
  const catalog = (await jsonOrThrow(
    await apiFetch('/api/sweep/parameters', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ base }),
      signal,
    }),
  )) as { parameters: SweepParameterOption[]; ambiguous?: string[] };
  return { parameters: catalog.parameters, ambiguous: catalog.ambiguous ?? [] };
}

export async function sweepPreview(
  base: string,
  sweeps: string[],
  strategy = 'oat',
  maxCases = 20,
  timeoutS = 3600,
): Promise<SweepStatus> {
  return (await jsonOrThrow(
    await apiFetch('/api/sweep/preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ base, sweeps, strategy, max_cases: maxCases, timeout_s: timeoutS }),
    }),
  )) as SweepStatus;
}

export async function sweepExecute(sweepId: string, planId: string): Promise<SweepStatus> {
  return (await jsonOrThrow(
    await apiFetch('/api/sweep/execute', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sweep_id: sweepId, plan_id: planId, approved: true }),
    }),
  )) as SweepStatus;
}

export async function sweepStatus(sweepId: string): Promise<SweepStatus> {
  const status = (await jsonOrThrow(
    await apiFetch(`/api/sweep/status/${encodeURIComponent(sweepId)}`),
  )) as SweepStatus;
  publishTaskbarObservation({ kind: 'sweep', status });
  return status;
}

export interface SweepSummaryCell {
  value: number | null;
  unit: string | null;
  time: number | null;
  time_unit: string | null;
  reason: string | null;
  /** Stable code for `reason`, translated in the UI; the text stays as the detail (0.1.25). */
  reason_code?: string | null;
  /** End value minus the base (first) case's, same unit; null with change_reason otherwise. */
  change?: number | null;
  change_reason?: string | null;
  change_reason_code?: string | null;
}

export interface SweepSummaryRow {
  index: number;
  params: Record<string, unknown>[];
  run_id: string | null;
  state: string;
  ok: boolean;
  tpl: string | null;
  outputs: Record<string, SweepSummaryCell>;
}

export interface SweepSummary {
  sweep_id: string;
  case_count: number;
  rows: SweepSummaryRow[];
}

export async function sweepSummary(sweepId: string): Promise<SweepSummary> {
  return (await jsonOrThrow(
    await apiFetch(`/api/sweep/summary/${encodeURIComponent(sweepId)}`),
  )) as SweepSummary;
}

export async function sweepCancel(sweepId: string): Promise<SweepStatus> {
  return (await jsonOrThrow(
    await apiFetch(`/api/sweep/cancel/${encodeURIComponent(sweepId)}`, {
      method: 'POST',
    }),
  )) as SweepStatus;
}
