export type Verdict = "PASS" | "FINDING" | "INCONCLUSIVE" | "SKIPPED" | "ERROR";
export type RunState = "REQUESTED" | "REJECTED" | "RUNNING" | "COMPLETED" | "CANCELLED" | "LIMIT_REACHED" | "FAILED";
export type TaskState = "NOT_CALLED" | "COMPLETED" | "FAILED" | "HELD" | "NOT_APPLICABLE" | "UNSUPPORTED";
export type SourceType = "ACTUAL" | "MANUAL" | "SIMULATED";
export type Consistency = "CONSISTENT" | "UNVERIFIED" | "DISPUTED";
export type AssessmentStatus = "SUPPORTED" | "UNVERIFIED" | "DISPUTED";
export type ProposedStatus = "PROPOSE_CONTINUE" | "HOLD" | "PROPOSE_REPORT" | "STOP" | "NEED_APPROVAL";
export type ReportState = "NOT_AVAILABLE" | "PROGRAM_ONLY" | "AI_INCOMPLETE" | "ON_HOLD" | "AI_COMPLETE";

export interface Isolation { verified: boolean; reason: string | null; expires_at?: string }
export interface Target {
  target_id: string; name: string; configuration_version: string; enabled: boolean; scope_summary: string; isolation: Isolation;
}
export interface CheckDef { check_id: string; name: string; stage: number; purpose: string; expected_behavior: string }
export interface Scenario { scenario_id: string; version: string; name: string; target_ids: string[]; checks: CheckDef[] }
export interface Limits { request_timeout_s: number; run_timeout_s: number; max_requests: number; max_concurrent_runs: number; max_retries: number }
export interface ScenarioList {
  catalog_version: string; limits: Limits; scenarios: Scenario[]; unsupported_levels: { level: number; name: string; agent: string }[];
}
export interface ScopeRequest { target_id: string; scenario_id: string; scenario_version: string }
export interface Approval extends ScopeRequest {
  approval_reference: string; expires_in_s: number; scope_summary: string; configuration_version: string; catalog_version: string;
  previous_run_id: string | null; checks: Pick<CheckDef, "check_id" | "name" | "stage" | "expected_behavior">[]; limits: Limits;
}
export interface Summary {
  planned: number; pass: number; finding: number; inconclusive: number; skipped: number; error: number;
  completion_rate: number | null; pass_rate: number | null;
}
export interface Run {
  run_id: string; target_id: string; configuration_version: string; scenario_id: string; scenario_version: string; catalog_version: string;
  state: RunState; approved_scope_summary: string; planned_count: number; request_count: number; started_at: string; finished_at: string | null;
  duration_ms: number | null; previous_run_id: string | null; stop_reason: string | null; summary: Summary;
}
export interface Evidence { evidence_id: string; evidence_summary: string }
export interface Recommendation { recommendation_id: string; check_id: string; description: string }
export interface Result {
  result_id: string; check_id: string; name: string; stage: number; verdict: Verdict; expected_behavior: string; observed_summary: string;
  reason: string; duration_ms: number; evidence: Evidence[]; recommendation: Recommendation | null;
}
export interface AuditItem { check_id: string; consistency_status: Consistency; discrepancy_reason: string | null }
export interface AgentTask {
  task_id: string; agent_id: string; phase: string; state: TaskState; source_type: SourceType; invocation_ref: string | null;
  started_at: string | null; finished_at: string | null; model_label: string | null; usage: Record<string, number | null> | null;
  error_reason: string | null;
  payload: { output?: { reviewed_items?: AuditItem[] } | null; limitations?: string[]; observation?: { tools: string[] } } | null;
}
export interface Agent {
  agent_id: string; name: string; romanized: string; role: string; duty: string; supported: boolean;
  steps: { phase: string; state: TaskState; task: AgentTask | null }[];
}
export interface Assessment {
  assessment_id: string; agent_id: string; source_type: SourceType; check_id: string; assessment_summary: string; unknowns: string[];
  confidence_basis: string; status: AssessmentStatus;
}
export interface Audit {
  review_id: string; task_id: string; source_type: SourceType; phase: "INITIAL" | "CROSS_REVIEW"; consistency_status: Consistency;
  discrepancy_reason: string | null; initial_review_id: string | null;
}
export interface Decision { decision_id: string; source_type: SourceType; proposed_status: ProposedStatus; reason: string; approval_required: number }
export type CommandState = "LEGACY" | "PASSED" | "STOPPED" | "NOT_CALLED";
export interface Command {
  state: CommandState; label: string; reason: string;
  base_procedure: { agent_id: string; name: string; phase: string; check_ids: string[]; proposed: boolean; state: TaskState }[];
  attempts: { task_id: string; state: TaskState; source_type: SourceType; started_at: string | null; error_reason: string | null }[];
}
export interface Analysis {
  run_id: string; agents: Agent[]; tasks: AgentTask[]; assessments: Assessment[]; audits: Audit[]; decisions: Decision[];
  hold_reasons: string[]; decision_conflict: boolean; command: Command;
}
export type Change = "IMPROVED" | "UNRESOLVED" | "NOT_CONFIRMED" | "REGRESSED" | "UNCHANGED" | "CHANGED" | "NOT_COMPARABLE";
export interface Comparison {
  previous_run_id: string; current_run_id: string; comparable: boolean; reason: string | null; configuration_changed: boolean;
  previous_configuration_version: string; current_configuration_version: string; improvement_rate: number | null;
  items: { check_id: string; previous_verdict: Verdict | null; current_verdict: Verdict | null; change: Change }[];
}
export type Effect = "HOLD" | "LIMIT" | null;
export type StatusAxis = "execution" | "analysis" | "audit" | "conclusion";
export interface OpenItem { effect: "HOLD" | "LIMIT"; check_id: string | null; source: string; source_type: SourceType | null; kind: string; text: string }
export interface Report {
  report_state: ReportState; status: Record<StatusAxis, { code: string; label: string; detail: string }>; open_items: OpenItem[];
  check_effects: { check_id: string; verdict: Verdict; open_items: number; effect: Effect; effect_label: string }[]; command: Command;
  role_limitations: { agent_id: string; name: string; phase: string; limitations: string[] }[];
  run: Run; results: Result[]; ai_opinions: Assessment[]; audits: (Audit & { reviewed_items: AuditItem[] })[]; decision: Decision | null;
  decision_conflict: boolean; hold_reasons: string[];
  recommendations: Recommendation[]; comparison: Comparison | null; caveats: string[];
  agent_report: { report_id: string; source_type: SourceType; created_at: string; summary: { summary: string }; caveats: string[] } | null;
}
