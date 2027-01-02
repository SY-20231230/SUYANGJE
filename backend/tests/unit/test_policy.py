import asyncio
import dataclasses

import httpx
import pytest

from suyangje.domain.catalog import TargetFile
from suyangje.domain.errors import PolicyRejected
from suyangje.main import ROOT
from suyangje.policy.approvals import APPROVAL_TTL_S, ApprovalStore, ApprovedScope
from suyangje.policy.budget import planned_requests
from suyangje.policy.limits import LIMITS, SCENARIO_MAX_REQUESTS, limits_for
from suyangje.policy.registry import ScenarioCatalog, TargetRegistry
from suyangje.policy.scope import ScopedTransport, ScopeViolation

PROFILES = TargetFile.model_validate_json((ROOT / "config/target_profiles.example.json").read_text("utf-8")).targets
A = next(p for p in PROFILES if p.target_id == "LAB-CONTROL-A")


def test_limits_are_the_documented_ones():
    assert (LIMITS.request_timeout_s, LIMITS.run_timeout_s, LIMITS.max_requests, LIMITS.max_concurrent_runs, LIMITS.max_retries) == (5, 30, 10, 1, 0)


def test_only_the_all_levels_scenario_has_a_larger_request_limit():
    assert dict(SCENARIO_MAX_REQUESTS) == {"SCN-ALL": 20}
    for other in ("SCN-001", "SCN-002", "SCN-003", "SCN-004", "SCN-005", "scn-all", "SCN-ALL ", "", "x"):
        assert limits_for(other) == LIMITS
    assert limits_for("SCN-ALL") == dataclasses.replace(LIMITS, max_requests=20)  # nothing but the count differs
    with pytest.raises(TypeError):
        SCENARIO_MAX_REQUESTS["SCN-002"] = 20


@pytest.mark.parametrize("url", ["http://example.com", "http://127.0.0.1:9999", "https://127.0.0.1:8102", "http://192.168.0.2:8102",
                                 "http://localhost:8102", "http://u:p@127.0.0.1:8102", "http://127.0.0.1:8102/x", "http://127.0.0.1:8103"])
def test_profile_file_cannot_widen_scope(url):
    with pytest.raises(PolicyRejected):
        TargetRegistry([A.model_copy(update={"base_url": url})])


def test_profile_file_cannot_add_a_target():
    with pytest.raises(PolicyRejected):
        TargetRegistry([A.model_copy(update={"target_id": "LAB-OTHER"})])


@pytest.mark.parametrize("method,url", [("GET", "http://example.com/health"), ("GET", "http://127.0.0.1:8103/health"),
                                        ("GET", "http://127.0.0.1:8102/admin"), ("POST", "http://127.0.0.1:8102/health")])
def test_T003_transport_refuses_out_of_scope_requests_before_sending(method, url):
    sent = []
    inner = httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200))
    with pytest.raises(ScopeViolation):
        asyncio.run(ScopedTransport(A, inner).handle_async_request(httpx.Request(method, url)))
    assert sent == []


def test_scenarios_fit_the_request_budget():
    catalog, registry = ScenarioCatalog.load(ROOT / "config"), TargetRegistry(PROFILES)
    for s in catalog.scenarios.values():
        for t in s.target_ids:
            assert planned_requests(registry.get(t), s) <= limits_for(s.scenario_id).max_requests


def test_approval_is_single_use_bound_and_short_lived():
    now = [0.0]
    store = ApprovalStore(lambda: now[0])
    scope = ApprovedScope("LAB-CONTROL-A", "v", "SCN-002", "0.1.0", "0.1.0", None, "c", "t")
    ref = store.issue(scope, "lab-1")
    assert store.consume(ref, scope) == "lab-1"
    with pytest.raises(PolicyRejected):
        store.consume(ref, scope)
    ref = store.issue(scope, "lab-1")
    with pytest.raises(PolicyRejected, match="다릅니다"):
        store.consume(ref, ApprovedScope("LAB-CONTROL-B", "v", "SCN-002", "0.1.0", "0.1.0", None, "c", "t"))
    ref = store.issue(scope, "lab-1")
    now[0] = APPROVAL_TTL_S + 1
    with pytest.raises(PolicyRejected):
        store.consume(ref, scope)
