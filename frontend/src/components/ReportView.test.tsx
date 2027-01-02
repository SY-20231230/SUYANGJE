import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { expect, test } from "vitest";
import type { Command, Report } from "../types/api";
import { CommandPanel } from "./CommandPanel";
import { ReportView } from "./ReportView";
import fixture from "./report.fixture.json";

const report = fixture as unknown as Report;
const text = (node: React.ReactNode) =>
  renderToStaticMarkup(<MemoryRouter>{node}</MemoryRouter>).replace(/<[^>]+>/g, " ").replaceAll("&#x27;", "'").replaceAll("&quot;", '"').replaceAll("&amp;", "&");
const page = text(<ReportView report={report} />);

test("every recorded gap is on the screen with its source", () => {
  expect(report.open_items.length).toBe(3);
  for (const item of report.open_items) {
    expect(page).toContain(item.text);
    expect(page).toContain(item.source);
  }
  expect(page).toContain("적용 범위 제한");
});

test("the four states are shown separately, in the server's words", () => {
  for (const axis of Object.values(report.status)) {
    expect(page).toContain(axis.label);
    expect(page).toContain(axis.detail);
  }
});

test("facts, opinions, audits, recommendations and limits are all rendered", () => {
  for (const r of report.results) expect(page).toContain(r.reason);
  for (const o of report.ai_opinions) expect(page).toContain(o.assessment_summary);
  for (const r of report.recommendations) expect(page).toContain(r.description);
  for (const x of report.role_limitations) for (const t of x.limitations) expect(page).toContain(t);
  for (const c of report.caveats) expect(page).toContain(c);
  expect(page).toContain("후속 대조");
});

test("a stopped review shows its cause and keeps the program results", () => {
  const command: Command = {
    ...report.command, state: "STOPPED", label: "후속 분석 중단", reason: "원인: assignments.0.phase: enum",
    attempts: [{ task_id: "t", state: "FAILED", source_type: "SIMULATED", started_at: null, error_reason: "PAYLOAD_INVALID assignments.0.phase: enum", error_label: "실패: 작업이 완료되지 않음" }],
  };
  const stopped = text(<ReportView report={{ ...report, command, ai_opinions: [], audits: [], decision: null, agent_report: null }} />);
  expect(stopped).toContain("후속 분석 중단");
  expect(stopped).toContain("PAYLOAD_INVALID assignments.0.phase: enum");
  expect(stopped).toContain(report.results[1].reason);
});

test("the fixed procedure and the proposal are labelled apart", () => {
  const panel = text(<CommandPanel command={{ ...report.command, state: "LEGACY", label: "이전 절차", reason: "반영되지 않았습니다" }} />);
  for (const s of ["기본 절차 (프로그램 고정)", "양광의 배정", "이전 절차", "반영되지 않았습니다"]) expect(panel).toContain(s);
  expect(panel).not.toContain("진행 여부만 정하며"); // the current rule did not apply to older records
});

test("a request for a manual check is shown as a request, not as a hold", () => {
  const asked = text(<ReportView report={{ ...report, open_items: [{ effect: "REVIEW", check_id: null, check_name: "실행 전체", source: "배구", source_type: "ACTUAL", kind: "후속 대조", text: "관리자가 직접 확인하도록 요청했습니다." }] }} />);
  expect(asked).toMatch(/관리자 확인 요청\s+실행 전체/);
  expect(asked).not.toContain("결론 보류");
});

test("the lab check after the run is shown, also when it failed or was never recorded", () => {
  expect(page).toContain("실행 직후 랩 재대조: 일치");
  for (const [outcome, label] of [["CHANGED", "구성 변경 감지"], ["UNKNOWN", "확인하지 못함"], [null, "기록 없음"]] as const)
    expect(text(<ReportView report={{ ...report, run: { ...report.run, lab_recheck: { outcome, label, detail: "설명" } } }} />)).toContain(`실행 직후 랩 재대조: ${label}`);
});
