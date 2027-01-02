import type { AssessmentStatus, Change, CommandState, Consistency, Effect, LabRecheck, ProposedStatus, Run, RunState, SourceType, TaskState, Verdict } from "../types/api";

export type Tone = "good" | "bad" | "warn" | "info" | "mute";
type Labels<K extends string> = Record<K, [label: string, tone: Tone]>;

export const VERDICT: Labels<Verdict> = {
  PASS: ["통과", "good"], FINDING: ["정책 위반", "bad"], INCONCLUSIVE: ["미판정", "warn"], SKIPPED: ["미실행", "mute"], ERROR: ["오류", "warn"],
};
export const RUN_STATE: Labels<RunState> = {
  REQUESTED: ["요청됨", "info"], REJECTED: ["거부됨", "bad"], RUNNING: ["실행 중", "info"], COMPLETED: ["실행 종료", "mute"],
  CANCELLED: ["중지됨", "warn"], LIMIT_REACHED: ["한도 도달", "warn"], FAILED: ["실행 실패", "bad"],
};
export const TASK_STATE: Labels<TaskState> = {
  NOT_CALLED: ["미호출", "mute"], COMPLETED: ["완료", "good"], FAILED: ["실패", "bad"], HELD: ["보류", "warn"],
  NOT_APPLICABLE: ["해당 없음", "mute"], UNSUPPORTED: ["미지원", "mute"],
};
export const SOURCE: Labels<SourceType> = { ACTUAL: ["실제 호출", "info"], MANUAL: ["수동 검토", "mute"], SIMULATED: ["모의", "warn"] };
export const AUDIT: Labels<Consistency> = { CONSISTENT: ["의견 일치", "info"], UNVERIFIED: ["근거 부족", "warn"], DISPUTED: ["불일치", "bad"] };
export const OPINION: Labels<AssessmentStatus> = { SUPPORTED: ["근거 확인", "good"], UNVERIFIED: ["근거 부족", "warn"], DISPUTED: ["이견", "bad"] };
export const DECISION: Labels<ProposedStatus> = {
  PROPOSE_CONTINUE: ["진행 제안", "info"], HOLD: ["보류", "warn"], PROPOSE_REPORT: ["보고 제안", "good"], STOP: ["중단", "bad"], NEED_APPROVAL: ["승인 필요", "warn"],
};
// Labels for the four report states come from the server, so the screen and the exports use the same words.
const STATUS_TONE: Record<string, Tone> = {
  COMPLETED: "good", RUNNING: "info", REQUESTED: "info", REJECTED: "bad", FAILED: "bad", CANCELLED: "warn", LIMIT_REACHED: "warn",
  COMPLETE: "good", INCOMPLETE: "warn", STOPPED: "bad", CONSISTENT: "info", UNVERIFIED: "warn", DISPUTED: "bad", HELD: "warn", REVIEWABLE: "info",
};
export const statusTone = (code: string): Tone => STATUS_TONE[code] ?? "mute";
export const effectTone = (effect: Effect): Tone => (effect === "HOLD" ? "bad" : effect === "LIMIT" ? "warn" : effect === "REVIEW" ? "info" : "mute");
export const EFFECT = { HOLD: "결론 보류", LIMIT: "적용 범위 제한", REVIEW: "관리자 확인 요청" } as const;
export const recheckTone = (outcome: LabRecheck["outcome"]): Tone => (outcome === "MATCHED" ? "good" : outcome === null ? "mute" : "bad");
export const COMMAND_TONE: Record<CommandState, Tone> = { LEGACY: "mute", PASSED: "good", STOPPED: "bad", NOT_CALLED: "mute" };
// Words come from the server: they depend on whether the two policies are proven equal.
export const CHANGE_TONE: Record<Change, Tone> = {
  IMPROVED: "good", UNRESOLVED: "bad", NOT_CONFIRMED: "warn", REGRESSED: "bad", UNCHANGED: "mute", CHANGED: "info", NOT_COMPARABLE: "mute",
};
export const PHASE: Record<string, string> = {
  ASSIGN: "업무 배정", DECIDE: "진행 판단", REVIEW: "결과 분석", INITIAL: "최초 독립 감찰", CROSS_REVIEW: "후속 대조", REPORT: "종합 보고",
};
const REASONS: Record<string, string> = {
  USER_CANCELLED: "관리자가 중지함", RUN_TIME_LIMIT: "전체 실행 시간 한도 도달", REQUEST_COUNT_LIMIT: "요청 수 한도 도달", REQUEST_BUDGET_EXCEEDED: "계획한 요청 수가 한도 초과", SCOPE_VIOLATION: "승인 범위 위반 차단",
  ENGINE_ERROR: "검증 엔진 오류", SERVICE_INTERRUPTED: "서비스 중단", APPROVAL_INVALID: "유효한 승인 없음", APPROVAL_SCOPE_MISMATCH: "승인 범위 불일치", ISOLATION_UNVERIFIED: "랩 격리 미확인",
  POLICY_CHANGED: "정책 설정이 바뀌어 승인 무효", LAB_CHANGED: "랩 구성이 바뀌어 승인 무효", LAB_STATE_UNKNOWN: "현재 랩 구성 확인 불가",
};
export const stopReason = (code: string) => REASONS[code] ?? code;

export const isActive = (run: Pick<Run, "state">) => run.state === "REQUESTED" || run.state === "RUNNING";
export const percent = (value: number | null) => (value === null ? "N/A" : `${(value * 100).toFixed(value === 1 || value === 0 ? 0 : 1)}%`);
export const duration = (ms: number | null) => (ms === null ? "N/A" : ms < 1000 ? `${ms}ms` : `${(ms / 1000).toFixed(1)}초`);
export const shortId = (id: string) => id.slice(0, 8);

const KST = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
export const kst = (iso: string | null) => (iso ? KST.format(new Date(iso)) : "N/A");
