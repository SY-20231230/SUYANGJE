import { expect, test } from "vitest";
import { duration, isActive, kst, percent, statusTone, stopReason } from "./format";

test("rates without a denominator are N/A, not 0%", () => {
  expect(percent(null)).toBe("N/A");
  expect(percent(0)).toBe("0%");
  expect(percent(1 / 3)).toBe("33.3%");
  expect(percent(1)).toBe("100%");
});

test("UTC timestamps are shown in KST", () => {
  expect(kst("2026-12-26T17:30:00.000Z")).toContain("27");
  expect(kst("2026-12-26T17:30:00.000Z")).toContain("02:30:00");
  expect(kst(null)).toBe("N/A");
});

test("durations and states", () => {
  expect(duration(141)).toBe("141ms");
  expect(duration(12_345)).toBe("12.3초");
  expect(isActive({ state: "RUNNING" })).toBe(true);
  expect(isActive({ state: "CANCELLED" })).toBe(false);
  expect(stopReason("NEW_CODE")).toBe("NEW_CODE");
});

test("only finished states look positive; an agreeing audit is not a safety mark", () => {
  expect(["COMPLETED", "COMPLETE"].map(statusTone)).toEqual(["good", "good"]);
  for (const code of ["CONSISTENT", "HELD", "STOPPED", "REVIEWABLE", "NOT_DONE", "UNKNOWN_CODE"]) expect(statusTone(code)).not.toBe("good");
  expect(stopReason("LAB_CHANGED")).toContain("승인 무효");
});
