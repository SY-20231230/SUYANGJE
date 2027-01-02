"""SCN-ALL: every approved check and all seven roles in one run (T-037~T-039)."""

import asyncio
import copy
import dataclasses

import httpx
import pytest

from suyangje.domain.agents import workflow_for
from suyangje.policy.limits import LIMITS
from tests.conftest import make_config
from tests.fixtures.agents import envelope, review_all, role_input, submit
from tests.integration.test_level4 import on_request, sent, verdicts
from tests.integration.test_runs import wait_for
from tests.integration.test_v02_base import code, edit_json, oversize

ALL = "SCN-ALL"
CHECKS = [f"CHECK-{n:03}" for n in range(1, 10)]
EXPECTED = {"LAB-CONTROL-A": ["PASS"] + ["FINDING"] * 6 + ["PASS"] * 2, "LAB-CONTROL-B": ["PASS"] * 9}
SPENT = [1, 2, 3, 7, 8, 10, 12, 17, 19]  # requests sent once each check is done
REVIEWERS = {"MAEKCHEOLJANG": CHECKS[:3], "UMUNSUL": CHECKS[3:5], "NAEHOA": CHECKS[5:7], "UJUNGMUN": CHECKS[7:]}


# -- T-037 request limit ---------------------------------------------------------
def test_T037_only_this_scenario_is_listed_and_approved_with_twenty(h, lab):
    listed = h.get("/scenarios")
    assert {s["scenario_id"]: s["max_requests"] for s in listed["scenarios"]} == {"SCN-001": 10, "SCN-002": 10, "SCN-003": 10, "SCN-004": 10, ALL: 20}
    for scenario, limit in (("SCN-002", 10), ("SCN-003", 10), ("SCN-004", 10), (ALL, 20)):
        approval = h.post("/approvals", h.scope("LAB-CONTROL-A", scenario), 201).json()
        assert approval["limits"] == {**LIMITS.public(), "max_requests": limit} and approval["planned_requests"] <= limit
    assert lab.requests == []


def test_T037_exactly_twenty_requests_can_be_sent(make, lab, tmp_path):
    """Five input cases, the most a profile may declare."""
    def five(targets):
        cases = targets["LAB-CONTROL-B"]["policies"]["CHECK-004"]["cases"]
        cases.append({**cases[0], "case_id": "EXTRA"})
        assert len(cases) == 5
    run = make(config=make_config(tmp_path / "c", five)).run("LAB-CONTROL-B", scenario=ALL)
    assert run["state"] == "COMPLETED" and run["request_count"] == len(lab.requests) == 20


def test_T037_twenty_one_planned_requests_are_refused(h, lab):
    oversize(h, cases=6)
    r = h.post("/approvals", h.scope("LAB-CONTROL-A", ALL), 403)
    assert code(r) == "REQUEST_BUDGET_EXCEEDED" and "21건" in r.json()["error"]["message"] and "한도 20건" in r.json()["error"]["message"]
    assert lab.requests == []


def test_T037_the_larger_limit_cannot_be_claimed_by_configuration_or_request(make, lab, tmp_path):
    def rename(data):
        data["scenarios"].append({**data["scenarios"][-1], "scenario_id": "SCN-ALL2"})
    config = make_config(tmp_path / "c")
    edit_json(config / "scenarios.json", rename)
    h = make(config=config)
    assert code(h.post("/approvals", h.scope("LAB-CONTROL-A", "SCN-ALL2"), 403)) == "REQUEST_BUDGET_EXCEEDED"
    h.post("/approvals", {**h.scope("LAB-CONTROL-A", ALL), "max_requests": 50}, 422)
    edit_json(config / "scenarios.json", lambda d: d["scenarios"][-1].update(max_requests=50))
    with pytest.raises(Exception, match="max_requests"):
        make(config=config)
    assert lab.requests == []


def test_T037_the_engine_itself_stops_at_the_limit(h, lab, monkeypatch):
    """Even if the check before the run were wrong, the gate sends no 21st request."""
    from suyangje.policy import budget
    oversize(h, cases=7)
    monkeypatch.setattr(budget, "assert_within_budget", lambda *a: None)
    monkeypatch.setattr(h.app.state.services.targets, "assert_current", lambda *a: None)  # the in-memory profile differs from the file
    run = h.run("LAB-CONTROL-A", scenario=ALL)
    assert run["state"] == "LIMIT_REACHED" and run["request_count"] == len(lab.requests) == 20 == run["max_requests"]
    lab.requests.clear()
    other = h.run("LAB-CONTROL-A", scenario="SCN-002")
    assert other["state"] == "LIMIT_REACHED" and len(lab.requests) == 10 == other["max_requests"]


# -- T-038 run -------------------------------------------------------------------
@pytest.mark.parametrize("target", list(EXPECTED))
def test_T038_all_nine_checks_in_one_run(h, lab, target):
    run = h.run(target, scenario=ALL)
    assert h.verdicts(run["run_id"]) == dict(zip(CHECKS, EXPECTED[target])) and run["state"] == "COMPLETED"
    assert run["request_count"] == len(lab.requests) == 19 and run["max_requests"] == 20 and run["lab_recheck"]["outcome"] == "MATCHED"
    assert {r.method for r in lab.requests} == {"GET"} and sent(lab)[-7:] == [("/health", "")] * 5 + [("/validate", "quantity=101"), ("/health", "")]


@pytest.mark.parametrize("target", list(EXPECTED))
def test_T038_verdicts_are_those_of_the_separate_scenarios(h, target):
    together = h.verdicts(h.run(target, scenario=ALL)["run_id"])
    for scenario in ("SCN-002", "SCN-003", "SCN-004"):
        for check, verdict in h.verdicts(h.run(target, scenario=scenario)["run_id"]).items():
            assert together[check] == verdict


def test_T038_requests_are_never_parallel(h, lab):
    active = most = 0

    async def watch(request):
        nonlocal active, most
        active += 1
        most = max(most, active)
        await asyncio.sleep(0.005)
        active -= 1
    lab.override = watch
    h.run("LAB-CONTROL-A", scenario=ALL)
    assert most == 1 and len(lab.requests) == 19


@pytest.mark.parametrize("at", [1, 5, 9, 15, 19])
def test_T038_a_cancel_sends_nothing_more_and_keeps_every_check_on_record(h, lab, at):
    async def hang(request):
        if len(lab.requests) == at:
            await asyncio.sleep(30)
    lab.override = hang
    run = h.begin("LAB-CONTROL-B", scenario=ALL)
    wait_for(lambda: len(lab.requests) == at)
    h.post(f"/runs/{run}/cancel", status=202)
    done = h.finish(run)
    finished = sum(n < at for n in SPENT)
    assert done["state"] == "CANCELLED" and len(lab.requests) == at
    assert verdicts(h, done) == ["PASS"] * finished + ["INCONCLUSIVE"] + ["SKIPPED"] * (8 - finished)


def test_T038_the_run_time_limit_is_the_same_thirty_seconds(make, lab):
    async def slow(request):
        await asyncio.sleep(0.1)
    lab.override = slow
    run = make(limits=dataclasses.replace(LIMITS, run_timeout_s=0.5)).run("LAB-CONTROL-A", scenario=ALL)
    assert run["state"] == "LIMIT_REACHED" and run["stop_reason"] == "RUN_TIME_LIMIT" and len(lab.requests) < 19
    assert len(verdicts(make(), run)) == 9 and verdicts(make(), run)[-1] == "SKIPPED"


@pytest.mark.parametrize("nth,check", [(1, 0), (4, 3), (9, 5), (14, 7), (19, 8)])
def test_T038_a_lost_connection_is_one_error_without_a_retry(h, lab, nth, check):
    on_request(lab, {nth: httpx.ConnectError("x")})
    run = h.run("LAB-CONTROL-B", scenario=ALL)
    seen = verdicts(h, run)
    assert seen[check] == "ERROR" and len(seen) == 9 and len(lab.requests) <= 19
    assert all(v == "PASS" for n, v in enumerate(seen) if n != check)


def test_T038_revalidation_compares_only_with_the_same_scenario(h):
    a = h.run("LAB-CONTROL-A", scenario=ALL)["run_id"]
    b = h.run("LAB-CONTROL-B", previous=a, scenario=ALL)["run_id"]
    c = h.get(f"/runs/{b}/comparison")["comparison"]
    assert c["comparability"] == "COMPARABLE" and c["confirmed_improvements"] == CHECKS[1:7] and c["improvement_rate"] == 1 and len(c["items"]) == 9
    for scenario in ("SCN-002", "SCN-003", "SCN-004"):
        assert code(h.post("/approvals", {**h.scope("LAB-CONTROL-B", scenario), "previous_run_id": a}, 403)) == "REVALIDATION_CONDITION_MISMATCH"
        old = h.run("LAB-CONTROL-A", scenario=scenario)["run_id"]
        assert code(h.post("/approvals", {**h.scope("LAB-CONTROL-B", ALL), "previous_run_id": old}, 403)) == "REVALIDATION_CONDITION_MISMATCH"
    report = h.get(f"/reports/integrated?scenario={ALL}")
    assert [t["run_id"] for t in report["selection"]["targets"]][:2] == [a, b] and len(report["comparison"]["result"]["items"]) == 9


def test_T038_juice_shop_is_refused(h, lab):
    assert code(h.post("/approvals", h.scope("LAB-JUICE", ALL), 403)) == "CHECK_NOT_ALLOWED_FOR_TARGET" and lab.requests == []


# -- T-039 all seven roles -------------------------------------------------------
@pytest.mark.parametrize("target", list(EXPECTED))
def test_T039_seven_roles_finish_nine_steps_and_none_is_left_out(h, target):
    run = h.run(target, scenario=ALL)["run_id"]
    guide = h.get(f"/runs/{run}/analysis")["guide"]
    assert guide["expected_calls"] == 9 == len(workflow_for({1, 2, 3, 4}))
    steps = role_input(h, run, "YANGGWANG", "ASSIGN")["review_material"]["assignable_steps"]
    assert {s["agent_id"]: s["check_ids"] for s in steps if s["phase"] == "REVIEW"} == REVIEWERS
    review_all(h, run)
    analysis = h.get(f"/runs/{run}/analysis")
    assert len({t["agent_id"] for t in analysis["tasks"]}) == 7 and len(analysis["tasks"]) == 9
    assert {s["state"] for a in analysis["agents"] for s in a["steps"]} == {"COMPLETED"}
    r = h.get(f"/runs/{run}/report")
    assert r["report_state"] == "AI_COMPLETE" and [o["check_id"] for o in r["ai_opinions"]] == CHECKS
    assert h.http.get(f"/api/v1/runs/{run}/export").status_code == 200


def test_T039_a_role_cannot_report_another_levels_check(h):
    run = h.run("LAB-CONTROL-A", scenario=ALL)["run_id"]
    review_all(h, run, [("YANGGWANG", "ASSIGN"), ("BAEGU", "INITIAL")])
    for agent, own in REVIEWERS.items():
        inp = role_input(h, run, agent, "REVIEW")
        assert [r["check_id"] for r in inp["records"]] == own
        bad = envelope(inp)
        foreign = next(c for c in CHECKS if c not in own)
        bad["output"]["payload"]["assessments"].append({**copy.deepcopy(bad["output"]["payload"]["assessments"][0]), "check_id": foreign})
        assert submit(h, run, bad, 422)["error"]["error_code"] == "REFERENCE_INVALID"


def test_T039_an_audit_or_report_that_leaves_out_a_check_is_refused(h):
    run = h.run("LAB-CONTROL-A", scenario=ALL)["run_id"]
    review_all(h, run, [("YANGGWANG", "ASSIGN")])
    audit = envelope(role_input(h, run, "BAEGU", "INITIAL"))
    assert len(audit["output"]["payload"]["reviewed_items"]) == 9
    audit["output"]["payload"]["reviewed_items"].pop()
    submit(h, run, audit, 422)
    steps = [("BAEGU", "INITIAL"), *((a, "REVIEW") for a in REVIEWERS), ("BAEGU", "CROSS_REVIEW"), ("YANGGWANG", "DECIDE")]
    review_all(h, run, steps)
    report = envelope(role_input(h, run, "GOKSAJEONG", "REPORT"))
    assert len(report["output"]["payload"]["original_items"]) == 9
    report["output"]["payload"]["original_items"].pop()
    submit(h, run, report, 422)


def test_T039_long_texts_over_nine_checks_fit_but_stay_limited(h):
    run = h.run("LAB-CONTROL-A", scenario=ALL)["run_id"]
    review_all(h, run, workflow_steps()[:-1])
    for size, status in ((4001, 422), (4000, 201)):
        report = envelope(role_input(h, run, "GOKSAJEONG", "REPORT"))
        report["output"]["payload"]["summary"] = "가" * size
        submit(h, run, report, status)


def workflow_steps():
    return [(a.value, p.value) for a, p in workflow_for({1, 2, 3, 4})]


# -- older scenarios -------------------------------------------------------------
@pytest.mark.parametrize("target,scenario,expected", [
    ("LAB-JUICE", "SCN-001", "a18bfb8ae6421ff35e68b05b7ee9df0e0b8532abe19b384c58cfabae9b0fa4d2"),
    ("LAB-CONTROL-A", "SCN-002", "170f4cdb27a6e75779cae737b7953b1fa2fb04fc7e3c859c68d5264ea4c347e1"),
    ("LAB-CONTROL-B", "SCN-003", "ae1bf7f9936f11f53857226f962699d690dec80fa724f96eed93bb3f9f3eb182"),
    ("LAB-CONTROL-A", "SCN-004", "6ece7a519c23853a7a31fb7b019d3cedfb2ae5f6e83c98b90cc726b801f409fd")])
def test_criteria_of_earlier_scenarios_stay_the_same(h, target, scenario, expected):
    """Read from real runs stored before SCN-ALL existed."""
    assert h.run(target, scenario=scenario)["policy"]["criteria_hash"] == f"sha256:{expected}"
