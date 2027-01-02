"""Counts, rates and run comparison (TEST_PLAN §5.1, VALIDATION_SCENARIOS §9)."""

from ..domain.display import CHANGES, REFERENCE_CHANGES, check_name
from ..domain.enums import Verdict
from ..policy.fingerprint import SAME_RULES, changed_checks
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


def _comparability(before: dict | None, after: dict | None) -> tuple[str, str | None, list[str]]:
    """Whether both runs were provably judged by the same rules."""
    missing = [name for name, p in (("이전", before), ("현재", after)) if p is None]
    if missing:
        return "LIMITED", f"비교 근거 부족: {' 및 '.join(missing)} 실행에 정책 이력이 기록되지 않아 같은 기준으로 판정했는지 확인할 수 없습니다. 판정 변화는 참고용입니다.", []
    if before["criteria_hash"] != after["criteria_hash"]:
        changed = changed_checks(before["policy_snapshot"], after["policy_snapshot"])
        names = ", ".join(map(check_name, changed)) or "시나리오 또는 카탈로그 버전"
        return "NOT_COMPARABLE", f"두 실행의 정책이 달라 직접 비교할 수 없습니다. 달라진 정책: {names}", changed
    versions = {before["engine_version"], after["engine_version"]}
    if len(versions) > 1 and not versions <= SAME_RULES:
        return "LIMITED", f"판정 엔진 버전이 다릅니다 ({before['engine_version']} → {after['engine_version']}). 판정 변화는 참고용입니다.", []
    return "COMPARABLE", None, []


COMPARABILITY = {"COMPARABLE": "비교 가능", "LIMITED": "비교 근거 부족", "NOT_COMPARABLE": "비교 불가"}


def compare(previous: dict, previous_results: list[dict], current: dict, current_results: list[dict],
            previous_policy: dict | None = None, current_policy: dict | None = None,
            lab_doubt: list[str] | None = None) -> dict:
    pair = (previous["target_id"], current["target_id"])
    reason = None
    if (previous["scenario_id"], previous["scenario_version"]) != (current["scenario_id"], current["scenario_version"]):
        reason = "시나리오 또는 시나리오 버전이 달라 직접 비교할 수 없습니다."
    elif previous["catalog_version"] != current["catalog_version"]:
        reason = "카탈로그 버전이 달라 직접 비교할 수 없습니다."
    elif pair[0] != pair[1] and pair not in REVALIDATION_PAIRS:
        reason = "서로 다른 대상이라 직접 비교할 수 없습니다."
    changed: list[str] = []
    if reason:
        state = "NOT_COMPARABLE"
    else:
        state, reason, changed = _comparability(previous_policy, current_policy)
        if state == "COMPARABLE" and lab_doubt:
            state, reason = "LIMITED", f"비교 근거 부족: {' 및 '.join(lab_doubt)} 실행이 끝난 직후 랩 구성이 승인할 때와 같은지 확인되지 않았습니다. 판정 변화는 참고용입니다."
    labels = CHANGES if state != "LIMITED" else REFERENCE_CHANGES
    before = {r["check_id"]: r["verdict"] for r in previous_results}
    after = {r["check_id"]: r["verdict"] for r in current_results}
    items = [
        {"check_id": c, "previous_verdict": before.get(c), "current_verdict": after.get(c),
         "change": "NOT_COMPARABLE" if state == "NOT_COMPARABLE" else _change(before.get(c), after.get(c))}
        for c in sorted(before.keys() | after.keys())
    ]
    for item in items:
        item |= {"name": check_name(item["check_id"]), "change_label": labels[item["change"]]}
    findings = sum(1 for v in before.values() if v == Verdict.FINDING)
    improved = [i["check_id"] for i in items if i["change"] == "IMPROVED" and state == "COMPARABLE"]
    return {
        "previous_run_id": previous["run_id"],
        "current_run_id": current["run_id"],
        "comparable": state == "COMPARABLE",
        "comparability": state,
        "comparability_label": COMPARABILITY[state],
        "changed_policy_check_ids": changed,
        "reason": reason,
        "configuration_changed": previous["configuration_version"] != current["configuration_version"],
        "previous_configuration_version": previous["configuration_version"],
        "current_configuration_version": current["configuration_version"],
        "items": items,
        "confirmed_improvements": improved,
        "unresolved_check_ids": [i["check_id"] for i in items if i["change"] in ("UNRESOLVED", "NOT_CONFIRMED")],
        "improvement_rate": len(improved) / findings if findings and state == "COMPARABLE" else None,
    }
