import type { Analysis, Approval, Basis, Comparison, Integrated, Report, Result, Run, ScenarioList, ScopeRequest, Slot, Target } from "../types/api";

export class ApiError extends Error {
  constructor(readonly code: string, message: string, readonly details: string[] = []) {
    super(message);
  }
}

async function request<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      signal,
      ...(body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new ApiError("NETWORK", "백엔드에 연결할 수 없습니다. start.ps1로 실행했는지 확인하세요.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = data?.error;
    throw new ApiError(error?.error_code ?? "UNAVAILABLE", error?.message ?? "백엔드에 연결할 수 없습니다. start.ps1로 실행했는지 확인하세요.", error?.details);
  }
  return data as T;
}

const id = encodeURIComponent;
const integratedQuery = (basis: Basis, scenario: string, chosen: Partial<Record<Slot, string>>) => new URLSearchParams({ basis, scenario, ...chosen }).toString();

export const api = {
  targets: (s?: AbortSignal) => request<{ targets: Target[]; control_note: string }>("/targets", undefined, s),
  scenarios: (s?: AbortSignal) => request<ScenarioList>("/scenarios", undefined, s),
  runs: (s?: AbortSignal) => request<{ runs: Run[] }>("/runs?limit=100", undefined, s).then((r) => r.runs),
  targetRuns: (targetId: string, s?: AbortSignal) => request<{ runs: Run[] }>(`/runs?limit=200&target_id=${id(targetId)}`, undefined, s).then((r) => r.runs),
  integrated: (basis: Basis, scenario: string, chosen: Partial<Record<Slot, string>>, s?: AbortSignal) => request<Integrated>(`/reports/integrated?${integratedQuery(basis, scenario, chosen)}`, undefined, s),
  integratedExportUrl: (basis: Basis, scenario: string, runs: Partial<Record<Slot, string>>, format: "json" | "markdown") => `/api/v1/reports/integrated/export?${integratedQuery(basis, scenario, runs)}&format=${format}`,
  run: (runId: string, s?: AbortSignal) => request<Run>(`/runs/${id(runId)}`, undefined, s),
  results: (runId: string, s?: AbortSignal) => request<{ results: Result[] }>(`/runs/${id(runId)}/results`, undefined, s).then((r) => r.results),
  analysis: (runId: string, s?: AbortSignal) => request<Analysis>(`/runs/${id(runId)}/analysis`, undefined, s),
  report: (runId: string, s?: AbortSignal) => request<Report>(`/runs/${id(runId)}/report`, undefined, s),
  comparison: (runId: string, s?: AbortSignal) => request<{ comparison: Comparison | null }>(`/runs/${id(runId)}/comparison`, undefined, s).then((r) => r.comparison),
  approve: (scope: ScopeRequest, previousRunId: string | null) => request<Approval>("/approvals", { ...scope, previous_run_id: previousRunId }),
  start: (a: Approval) => {
    const body = { target_id: a.target_id, scenario_id: a.scenario_id, scenario_version: a.scenario_version, approval_reference: a.approval_reference };
    return request<{ run_id: string }>(a.previous_run_id ? `/runs/${id(a.previous_run_id)}/revalidate` : "/runs", body);
  },
  cancel: (runId: string) => request<unknown>(`/runs/${id(runId)}/cancel`, {}),
  importAnalysis: (runId: string, body: unknown) => request<{ state: string }>(`/runs/${id(runId)}/analysis-import`, body),
  exportUrl: (runId: string, format: "json" | "markdown") => `/api/v1/runs/${id(runId)}/export?format=${format}`,
};
