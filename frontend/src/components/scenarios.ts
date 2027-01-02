import type { Run, Scenario } from "../types/api";

/** Scenarios offered for a target. A re-validation keeps the earlier run's scenario; the server decides in any case. */
export function scenarioChoices(scenarios: Scenario[], targetId: string, previous: Pick<Run, "scenario_id"> | null): Scenario[] {
  return scenarios.filter((s) => s.target_ids.includes(targetId) && (!previous || s.scenario_id === previous.scenario_id));
}

/** The picked scenario, or the first one while nothing (or nothing valid for this target) is picked. */
export const currentScenario = (choices: Scenario[], picked: string): Scenario | undefined => choices.find((s) => s.scenario_id === picked) ?? choices[0];

export const levels = (s: Scenario): string => [...new Set(s.checks.map((c) => c.stage))].map((n) => `LEVEL ${n}`).join(", ");
