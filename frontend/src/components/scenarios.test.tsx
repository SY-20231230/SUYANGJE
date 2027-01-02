import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import type { Agent, Scenario } from "../types/api";
import { AgentChart } from "./AgentChart";
import { currentScenario, levels, scenarioChoices } from "./scenarios";

const scenario = (id: string, targets: string[], stages: number[]): Scenario => ({
  scenario_id: id, version: "0.1.0", catalog_version: "0.1.0", name: id, display_name: id, target_ids: targets, max_requests: 10,
  checks: stages.map((stage, n) => ({ check_id: `CHECK-00${n}`, name: "", display_name: "", stage, purpose: "", expected_behavior: "" })),
});
const CONTROL = ["LAB-CONTROL-A", "LAB-CONTROL-B"];
const all = [scenario("SCN-001", ["LAB-JUICE"], [1]), scenario("SCN-002", CONTROL, [1, 1, 2]), scenario("SCN-003", CONTROL, [1, 3, 3]), scenario("SCN-004", CONTROL, [1, 4, 4]), scenario("SCN-ALL", CONTROL, [1, 1, 1, 2, 2, 3, 3, 4, 4])];
const ids = (list: Scenario[]) => list.map((s) => s.scenario_id);

test("a control app offers every scenario for it and keeps the earlier one as the default", () => {
  const choices = scenarioChoices(all, "LAB-CONTROL-A", null);
  expect(ids(choices)).toEqual(["SCN-002", "SCN-003", "SCN-004", "SCN-ALL"]);
  expect(currentScenario(choices, "")?.scenario_id).toBe("SCN-002");
  expect(currentScenario(choices, "SCN-003")?.scenario_id).toBe("SCN-003");
  expect(levels(all[2])).toBe("LEVEL 1, LEVEL 3");
  expect(levels(all[3])).toBe("LEVEL 1, LEVEL 4");
  expect(levels(all[4])).toBe("LEVEL 1, LEVEL 2, LEVEL 3, LEVEL 4");
});

test("a choice made for one target is not carried to a target without it", () => {
  const juice = scenarioChoices(all, "LAB-JUICE", null);
  expect(ids(juice)).toEqual(["SCN-001"]);
  expect(currentScenario(juice, "SCN-003")?.scenario_id).toBe("SCN-001");
  expect(currentScenario([], "SCN-003")).toBeUndefined();
});

test("a re-validation is limited to the scenario of the earlier run", () => {
  expect(ids(scenarioChoices(all, "LAB-CONTROL-B", { scenario_id: "SCN-003" }))).toEqual(["SCN-003"]);
});

test("the chart places reviewers by level; a role the server disables is marked", () => {
  const agent = (agent_id: string, name: string, stage: number | null, supported = true): Agent => ({
    agent_id, name, romanized: "", role: "", duty: `${name} 임무`, stage, supported, steps: supported ? [{ phase: "REVIEW", state: "NOT_CALLED", task: null }] : [] });
  const html = renderToStaticMarkup(<AgentChart agents={[agent("UJUNGMUN", "우중문", 4, false), agent("NAEHOA", "내호아", 3), agent("UMUNSUL", "우문술", 2), agent("MAEKCHEOLJANG", "맥철장", 1)]} />);
  const order = ["맥철장 임무", "우문술 임무", "내호아 임무", "우중문 임무"].map((n) => html.indexOf(n));
  expect(order).toEqual([...order].sort((a, b) => a - b));
  expect(html.match(/이번 버전에서 실행 불가/g)).toHaveLength(1);
  expect(html.indexOf("이번 버전에서 실행 불가")).toBeGreaterThan(html.indexOf("우중문 임무"));
  expect(renderToStaticMarkup(<AgentChart agents={[agent("UJUNGMUN", "우중문", 4)]} />)).not.toContain("실행 불가");
});

test("a run with every level shows all seven roles as taking part", () => {
  const agent = (agent_id: string, stage: number | null): Agent => ({
    agent_id, name: agent_id, romanized: "", role: "", duty: "", stage, supported: true, steps: [{ phase: "REVIEW", state: "NOT_CALLED", task: null }] });
  const html = renderToStaticMarkup(<AgentChart agents={[agent("YANGGWANG", null), agent("MAEKCHEOLJANG", 1), agent("UMUNSUL", 2), agent("NAEHOA", 3), agent("UJUNGMUN", 4), agent("BAEGU", null), agent("GOKSAJEONG", null)]} />);
  for (const id of ["YANGGWANG", "MAEKCHEOLJANG", "UMUNSUL", "NAEHOA", "UJUNGMUN", "BAEGU", "GOKSAJEONG"]) expect(html).toContain(id);
  expect(html).not.toContain("해당 없음");
  expect(html).not.toContain("실행 불가");
});
