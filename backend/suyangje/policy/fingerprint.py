"""What a run was judged by: a policy snapshot and two fingerprints.

`criteria_hash` covers only the rules a scenario applies, so two targets held to the same
rules share it. `target_config_hash` covers one target's whole registered configuration.
Both are SHA-256 over canonical JSON: key order and whitespace never matter.
"""

import json
from dataclasses import dataclass
from typing import Any

from ..domain.catalog import Policies, Scenario, TargetProfile
from ..domain.display import PLANS, check_name
from ..domain.errors import PolicyRejected
from ..domain.ids import digest
from ..validation.sanitizer import contains_secret
from .registry import ScenarioCatalog

# The release whose rules turned the observations into verdicts. Stored with every run.
ENGINE_VERSION = "0.2.1"
# Releases that judge the same policy the same way: 0.2.0 only added CHECK-006~009 and 0.2.1 only a scenario. A release that changes
# an existing rule must not be listed here, so that older runs are no longer compared with it directly.
SAME_RULES = frozenset({"0.1.1", "0.2.0", "0.2.1"})
STATUS_ONLY = "사전 선언한 상태 코드로 응답 (대상 구성의 일치 여부는 확인하지 않음)"
_FIRST_CHECKS = frozenset(f"CHECK-00{n}" for n in range(1, 6))  # v0.1 hashed these even when undeclared
NO_POLICY = "정책이 정의되지 않아 기대 동작이 없음"


@dataclass(frozen=True)
class PolicyRecord:
    policy_version: str | None
    criteria_hash: str
    target_config_hash: str
    snapshot: dict[str, Any]
    expected: list[dict[str, Any]]
    engine_version: str = ENGINE_VERSION

    def behavior(self, check_id: str) -> str:
        return next(e["expected_behavior"] for e in self.expected if e["check_id"] == check_id)


def _rules(policies: Policies) -> dict[str, dict | None]:
    """Rules per check. Response markers are kept as digests: enough to notice a change, nothing to leak."""
    out: dict[str, dict | None] = {}
    for check_id, rule in policies.model_dump(by_alias=True).items():
        if rule is None and check_id not in _FIRST_CHECKS:
            continue  # a check added later must not change the hash of a target that does not declare it
        if rule and "marker" in rule:
            rule = {**{k: v for k, v in rule.items() if k != "marker"}, "marker_digest": digest(rule["marker"])}
        out[check_id] = rule
    return out


def plan(profile: TargetProfile, scenario: Scenario, scenarios: ScenarioCatalog) -> list[dict]:
    """All approved checks: which will run, which have no policy, which the scenario leaves out."""
    rules = _rules(profile.policies)
    rows = []
    for check_id, check in sorted(scenarios.checks.items()):
        if check_id not in scenario.check_ids:
            status, expected = "OUT_OF_SCOPE", None
        elif rules.get(check_id) is None:
            status, expected = "UNDEFINED", NO_POLICY
        else:
            status = "RUN"
            expected = STATUS_ONLY if check_id == "CHECK-001" and not profile.policies.service.verify_configuration else check.expected_behavior
        rows.append({"check_id": check_id, "name": check_name(check_id), "stage": check.stage, "purpose": check.purpose,
                     "status": status, "status_label": PLANS[status], "expected_behavior": expected})
    return rows


def policy_record(profile: TargetProfile, scenario: Scenario, scenarios: ScenarioCatalog) -> PolicyRecord:
    rules = _rules(profile.policies)
    snapshot = {
        "scenario_id": scenario.scenario_id, "scenario_version": scenario.version, "catalog_version": scenario.catalog_version,
        "checks": {c: rules.get(c) for c in scenario.check_ids},
    }
    if contains_secret(json.dumps([snapshot, profile.policy_version], ensure_ascii=False)):
        raise PolicyRejected("POLICY_CONTAINS_SECRET", "대상 정책에 민감한 형태의 값이 있어 기록하거나 실행하지 않았습니다. 요청을 전송하지 않았습니다.")
    config = {"target_id": profile.target_id, "base_url": profile.base_url, "configuration_version": profile.configuration_version, "policies": rules}
    keys = ("check_id", "stage", "status", "expected_behavior")
    expected = [{k: row[k] for k in keys} for row in plan(profile, scenario, scenarios) if row["status"] != "OUT_OF_SCOPE"]
    return PolicyRecord(profile.policy_version, digest(snapshot), digest(config), snapshot, expected)


def changed_checks(before: dict, after: dict) -> list[str]:
    """Checks whose stored rules differ between two snapshots."""
    old, new = before["checks"], after["checks"]
    return sorted(c for c in old.keys() | new.keys() if old.get(c) != new.get(c))
