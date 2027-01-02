import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";
import type { Comparison, Guide, Integrated, PlanItem, Report } from "../types/api";
import { ComparisonTable } from "./ComparisonTable";
import { GuidePanel, LAB_VERIFY_COMMAND, copyText } from "./CopyCommand";
import { IntegratedView } from "./IntegratedView";
import { PlanList } from "./PlanList";
import { ReportView } from "./ReportView";
import integrated from "./integrated.fixture.json";
import single from "./report.fixture.json";
import { readView, withBasis, withRun, withScenario, writeView } from "./reports";

const report = integrated as unknown as Integrated;
const html = (node: React.ReactNode) => renderToStaticMarkup(<MemoryRouter>{node}</MemoryRouter>);
const text = (node: React.ReactNode) => html(node).replace(/<[^>]+>/g, " ").replaceAll("&#x27;", "'").replaceAll("&quot;", '"').replaceAll("&amp;", "&");
const page = (r: Integrated) => text(<IntegratedView report={r} linkTo={(slot) => `/reports?tab=${slot}`} />);
const view = (query: string) => readView(new URLSearchParams(query));
afterEach(() => vi.unstubAllGlobals());

test("the overview shows every target, verdict, gap, recommendation and run used", () => {
  const shown = page(report);
  for (const t of report.targets) {
    if (!t.run) throw new Error("fixture has all targets");
    for (const s of [t.label, t.run.ai.label, t.status.audit.label, t.status.conclusion.label, t.run.policy.label, t.run.configuration_version]) expect(shown).toContain(s);
    for (const r of t.results) for (const s of [r.name, r.reason, r.evidence[0].evidence_summary]) expect(shown).toContain(s);
    for (const i of t.open_items) expect(shown).toContain(i.text);
    for (const r of t.recommendations) expect(shown).toContain(r.description);
  }
  for (const s of [report.comparison.relation_label, report.admin_review.label, ...report.caveats, ...report.selection.targets.map((t) => t.rule_label)]) expect(shown).toContain(s);
});

test("friendly names are the text; internal IDs stay reachable", () => {
  const node = <IntegratedView report={report} linkTo={() => "/reports"} />;
  for (const id of ["LAB-CONTROL-A", "LAB-JUICE", "CHECK-002"]) {
    expect(text(node)).not.toContain(id);
    expect(html(node)).toContain(`title="${id}"`);
  }
});

test("a target without a run and an unlinked pair are stated, not filled in", () => {
  const empty: Integrated = {
    ...report, targets: report.targets.map((t) => (t.slot === "after" ? { slot: t.slot, label: t.label, target_id: t.target_id, run: null } : t)),
    selection: { ...report.selection, targets: report.selection.targets.map((t) => (t.slot === "after" ? { ...t, run_id: null, rule: "NONE" as const, rule_label: "조건에 맞는 실행 없음" } : t)) },
    comparison: { linked: false, relation_label: "재검증 관계 아님", relation_detail: "비교하지 않습니다", result: null },
  };
  const shown = page(empty);
  expect(shown).toContain("조건에 맞는 실행 없음");
  expect(shown).toContain("재검증 관계 아님");
  expect(shown).not.toContain("개선 확인율");
});

test("without policy history the change is only a reference and the rate is N/A", () => {
  const old: Comparison = { ...report.comparison.result!, comparable: false, comparability: "LIMITED", comparability_label: "비교 근거 부족", reason: "정책 이력이 기록되지 않아", improvement_rate: null,
    items: report.comparison.result!.items.map((i) => ({ ...i, change_label: "위반에서 통과로 바뀜 (참고)" })) };
  const shown = text(<ComparisonTable comparison={old} />);
  for (const s of ["비교 근거 부족", "정책 이력이 기록되지 않아", "N/A", "(참고)"]) expect(shown).toContain(s);
  expect(shown).not.toContain("100%");
  expect(html(<ComparisonTable comparison={old} />)).not.toMatch(/badge good" title="IMPROVED/);
});

test("the address keeps the tab, the rule and the chosen runs", () => {
  expect(view("")).toEqual({ tab: "all", basis: "latest", scenario: "SCN-002", chosen: {} });
  expect(view("tab=nonsense&basis=best")).toEqual({ tab: "all", basis: "latest", scenario: "SCN-002", chosen: {} });
  for (const q of ["tab=before&basis=analyzed", "tab=all&scenario=SCN-003&after=b1", "tab=juice&before=a1&juice=j1"]) expect(writeView(view(q))).toBe(`/reports?${q}`);
});

test("switching tabs keeps the selection; choosing and clearing a run changes only that target", () => {
  const chosen = withRun(withRun(view("tab=before"), "before", "a1"), "after", "b1");
  expect(view(writeView({ ...chosen, tab: "after" }).split("?")[1])).toEqual({ tab: "after", basis: "latest", scenario: "SCN-002", chosen: { before: "a1", after: "b1" } });
  expect(withRun(chosen, "before", "").chosen).toEqual({ after: "b1" });
  expect(withBasis(chosen, "analyzed")).toEqual({ tab: "before", basis: "analyzed", scenario: "SCN-002", chosen: {} });
  expect(withScenario(withRun(chosen, "juice", "j1"), "SCN-003")).toEqual({ tab: "before", basis: "latest", scenario: "SCN-003", chosen: { juice: "j1" } });
});

const guide: Guide = { available: true, expected_calls: 7, command: '.\\.venv\\Scripts\\python.exe scripts\\review.py run "663c1a24-799e" --confirm-send', steps: ["양광 ASSIGN", "배구 INITIAL"] };

test("the AI guide shows the full ID, the exact command, the cost and the consent notice", () => {
  const shown = text(<GuidePanel guide={guide} runId="663c1a24-799e" started={false} />);
  for (const s of [guide.command!, "663c1a24-799e", "최대 7회", "업무 배정", "PowerShell", "사용량이 소비됩니다", "AI 분석 미실행", "명령어 복사"]) expect(shown).toContain(s);
  expect(html(<GuidePanel guide={{ ...guide, available: false, command: null }} runId="x" started />)).toBe("");
  expect(LAB_VERIFY_COMMAND.startsWith(".\\.venv\\Scripts\\python.exe scripts\\")).toBe(true);
});

test("copying writes the text to the clipboard and sends nothing", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined), fetchSpy = vi.fn();
  vi.stubGlobal("navigator", { clipboard: { writeText } });
  vi.stubGlobal("fetch", fetchSpy);
  expect(await copyText(guide.command!)).toBe(true);
  expect(writeText.mock.calls).toEqual([[guide.command]]);
  expect(fetchSpy).not.toHaveBeenCalled();
  vi.stubGlobal("navigator", {});
  expect(await copyText("x")).toBe(false);
});

test("checks that will not run are announced under their own headings", () => {
  const item = (n: number, status: PlanItem["status"], status_label: string): PlanItem => ({ check_id: `CHECK-00${n}`, name: `항목${n}`, stage: 1, purpose: "", status, status_label, expected_behavior: "기대" });
  const shown = text(<PlanList plan={[item(1, "RUN", "실행 예정"), item(2, "UNDEFINED", "정책 미정의로 미실행 예정"), item(3, "UNDEFINED", "정책 미정의로 미실행 예정"), item(4, "OUT_OF_SCOPE", "시나리오 범위 밖")]} />);
  expect(shown).toMatch(/실행 예정\s+1건[\s\S]*항목1[\s\S]*정책 미정의로 미실행 예정\s+2건[\s\S]*항목2[\s\S]*항목3[\s\S]*시나리오 범위 밖\s+1건[\s\S]*항목4/);
});

test("a single report shows calls, policy history and the admin review state", () => {
  const r = single as unknown as Report;
  const shown = text(<ReportView report={r} />);
  for (const s of [r.admin_review.label, r.run.policy.criteria_hash!, r.run.display.target, "에이전트 호출 기록", ...r.calls.map((c) => c.name)]) expect(shown).toContain(s);
  const old = { ...r, policy_plan: [], run: { ...r.run, policy: { recorded: false, label: "정책 이력 미기록", policy_version: null, criteria_hash: null, target_config_hash: null, engine_version: null } } };
  expect(text(<ReportView report={old} />)).toContain("현재 정책으로 대신 채우지 않습니다");
});

test("a failed call is never worded as a success", () => {
  const r = single as unknown as Report;
  const failed = { ...r, calls: [{ ...r.calls[0], state: "FAILED" as const, error_reason: "MODEL_SUCCESS", error_label: "실패: Claude Code가 오류를 돌려줌" }] };
  expect(text(<ReportView report={failed} />)).toMatch(/실패\s+실패: Claude Code가 오류를 돌려줌/);
});
