"""Counts, rates and run comparison (TEST_PLAN §5.1, VALIDATION_SCENARIOS §9)."""

from ..domain.enums import Verdict
from ..policy.scope import REVALIDATION_PAIRS


def summarize(planned: int, counts: dict[str, int]) -> dict:
    n = {v: counts.get(v, 0) for v in Verdict}
    judged = n[Verdict.PASS] + n[Verdict.FINDING]
    return {
        "planned": planned,
        "pass": n[Verdict.PASS],
        "finding": n[Verdict.FINDING],
        "inconclusive": n[Verdict.INCONCLUSIVE],
        "skipped": n[Verdict.SKIPPED],
        "error": n[Verdict.ERROR],
        "completion_rate": judged / planned if planned else None,
        "pass_rate": n[Verdict.PASS] / judged if judged else None,
    }


def _change(before: str | None, after: str | None) -> str:
    if before == Verdict.FINDING:
        if after == Verdict.PASS:
            return "IMPROVED"
        return "UNRESOLVED" if after == Verdict.FINDING else "NOT_CONFIRMED"
    if after == Verdict.FINDING and before == Verdict.PASS:
        return "REGRESSED"
    return "UNCHANGED" if before == after else "CHANGED"


def compare(previous: dict, previous_results: list[dict], current: dict, current_results: list[dict]) -> dict:
    pair = (previous["target_id"], current["target_id"])
    reason = None
    if (previous["scenario_id"], previous["scenario_version"]) != (current["scenario_id"], current["scenario_version"]):
        reason = "시나리오 또는 시나리오 버전이 달라 직접 비교할 수 없습니다."
    elif previous["catalog_version"] != current["catalog_version"]:
        reason = "카탈로그 버전이 달라 직접 비교할 수 없습니다."
    elif pair[0] != pair[1] and pair not in REVALIDATION_PAIRS:
        reason = "서로 다른 대상이라 직접 비교할 수 없습니다."
    before = {r["check_id"]: r["verdict"] for r in previous_results}
    after = {r["check_id"]: r["verdict"] for r in current_results}
    items = [
        {"check_id": c, "previous_verdict": before.get(c), "current_verdict": after.get(c),
         "change": "NOT_COMPARABLE" if reason else _change(before.get(c), after.get(c))}
        for c in sorted(before.keys() | after.keys())
    ]
    findings = sum(1 for v in before.values() if v == Verdict.FINDING)
    improved = [i["check_id"] for i in items if i["change"] == "IMPROVED"]
    return {
        "previous_run_id": previous["run_id"],
        "current_run_id": current["run_id"],
        "comparable": reason is None,
        "reason": reason,
        "configuration_changed": previous["configuration_version"] != current["configuration_version"],
        "previous_configuration_version": previous["configuration_version"],
        "current_configuration_version": current["configuration_version"],
        "items": items,
        "confirmed_improvements": improved,
        "unresolved_check_ids": [i["check_id"] for i in items if i["change"] in ("UNRESOLVED", "NOT_CONFIRMED")],
        "improvement_rate": len(improved) / findings if findings and reason is None else None,
    }
