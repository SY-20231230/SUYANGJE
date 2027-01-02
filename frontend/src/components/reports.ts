import type { Basis, Slot } from "../types/api";

/** The page's whole state lives in the address, so a link or a reload shows the same report. */
export const TABS = [["all", "전체"], ["before", "보완 전"], ["after", "보완 후"], ["juice", "Juice Shop"]] as const;
export type Tab = (typeof TABS)[number][0];
export const SLOTS: Slot[] = ["before", "after", "juice"];

export interface View { tab: Tab; basis: Basis; scenario: string; chosen: Partial<Record<Slot, string>> }

export const DEFAULT_SCENARIO = "SCN-002"; // the server decides which ones exist

export function readView(query: URLSearchParams): View {
  const tab = TABS.find(([key]) => key === query.get("tab"))?.[0] ?? "all";
  const chosen: View["chosen"] = {};
  for (const slot of SLOTS) {
    const id = query.get(slot);
    if (id) chosen[slot] = id;
  }
  return { tab, basis: query.get("basis") === "analyzed" ? "analyzed" : "latest", scenario: query.get("scenario") || DEFAULT_SCENARIO, chosen };
}

export function writeView({ tab, basis, scenario, chosen }: View): string {
  const query = new URLSearchParams({ tab });
  if (basis !== "latest") query.set("basis", basis);
  if (scenario !== DEFAULT_SCENARIO) query.set("scenario", scenario);
  for (const slot of SLOTS) if (chosen[slot]) query.set(slot, chosen[slot]);
  return `/reports?${query}`;
}

/** Changing the rule starts over; hand-picked runs belong to the rule they were picked under. */
export const withBasis = (view: View, basis: Basis): View => ({ ...view, basis, chosen: {} });

/** Before and after belong to one scenario, so runs picked under another one are dropped. */
export const withScenario = (view: View, scenario: string): View => ({ ...view, scenario, chosen: view.chosen.juice ? { juice: view.chosen.juice } : {} });

export function withRun(view: View, slot: Slot, runId: string): View {
  const chosen = { ...view.chosen };
  if (runId) chosen[slot] = runId;
  else delete chosen[slot];
  return { ...view, chosen };
}
