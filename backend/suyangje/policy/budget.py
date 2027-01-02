"""How many requests a scenario can send at most, known before anything is approved (NFR-014)."""

from ..domain.catalog import Scenario, TargetProfile
from ..domain.errors import PolicyRejected
from .limits import limits_for


def planned_requests(profile: TargetProfile, scenario: Scenario) -> int:
    p = profile.policies
    costs = {
        "CHECK-001": 1, "CHECK-002": int(p.headers is not None), "CHECK-003": int(p.diagnostics is not None),
        "CHECK-004": len(p.inputs.cases) if p.inputs else 0, "CHECK-005": int(p.access is not None),
        "CHECK-006": 2 if p.composite_headers else 0, "CHECK-007": 2 if p.composite_access else 0,
        "CHECK-008": p.repeat.count if p.repeat else 0, "CHECK-009": 2 if p.after_input else 0,
    }
    if not set(scenario.check_ids) <= set(costs):
        raise PolicyRejected("REQUEST_BUDGET_UNKNOWN", "요청 수를 미리 계산할 수 없는 검증 항목이 있습니다. 요청을 전송하지 않았습니다.")
    return sum(costs[c] for c in scenario.check_ids)


def assert_within_budget(profile: TargetProfile, scenario: Scenario) -> int:
    """Always the documented limit: the engine's own counter still stops a run that goes over."""
    planned, allowed = planned_requests(profile, scenario), limits_for(scenario.scenario_id).max_requests
    if planned > allowed:
        raise PolicyRejected("REQUEST_BUDGET_EXCEEDED", f"이 시나리오는 요청이 최대 {planned}건 필요해 한도 {allowed}건을 넘습니다. 요청을 전송하지 않았습니다.")
    return planned
