"""LEVEL 4 (SCN-004, CHECK-008/009, UJUNGMUN): verdicts, fixed request counts and roles (T-030).

The control apps hold no state, so violations are shown with mock responses only.
"""

import asyncio
import copy
import dataclasses
import json

import httpx
import pytest
from pydantic import ValidationError

from suyangje.domain import agents
from suyangje.domain.catalog import RepeatPolicy, TargetFile
from suyangje.domain.enums import AgentId
from suyangje.domain.enums import Verdict as V
from suyangje.main import ROOT
from suyangje.policy.limits import LIMITS
from suyangje.validation import evaluator as ev
from suyangje.validation.evaluator import Observation
from tests.conftest import make_config
from tests.fixtures.agents import envelope, review_all, role_input, submit
from tests.integration.test_runs import wait_for

L4 = "SCN-004"
A = next(t for t in TargetFile.model_validate_json((ROOT / "config/target_profiles.example.json").read_text("utf-8")).targets if t.target_id == "LAB-CONTROL-A")
REPEAT, AFTER, VERSION = A.policies.repeat, A.policies.after_input, A.configuration_version
ALL_SENT = [("/health", "")] * 6 + [("/validate", "quantity=101"), ("/health", "")]


def health(status=200, version=VERSION):
    return Observation(status, {}, json.dumps({"configuration_version": version}))


GOOD, DOWN, OTHER = health(), health(503), health(version="other")
ACCEPTED, REJECTED = Observation(200, {}, '{"accepted": true}'), Observation(422, {}, '{"accepted": false}')


def sent(lab):
    return [(r.url.path, r.url.query.decode()) for r in lab.requests]


def verdicts(h, run):
    return list(h.verdicts(run["run_id"]).values())


def on_request(lab, answers):
    """Replace the nth request's answer. An exception is raised instead."""
    async def reply(request):
        answer = answers.get(len(lab.requests))
        if isinstance(answer, Exception):
            raise answer
        return answer
    lab.override = reply


# -- verdict rules ---------------------------------------------------------------
@pytest.mark.parametrize("seen,expected", [
    ([GOOD] * 5, V.PASS), ([GOOD, GOOD, DOWN, GOOD, GOOD], V.FINDING), ([DOWN] + [GOOD] * 4, V.FINDING), ([GOOD] * 4 + [OTHER], V.FINDING), ([GOOD] + [DOWN] * 4, V.FINDING),
    ([DOWN] * 5, V.ERROR), ([OTHER, DOWN, OTHER, DOWN, DOWN], V.ERROR), ([GOOD] * 4 + [health(302)], V.ERROR), ([DOWN, GOOD, GOOD, GOOD, health(301)], V.ERROR)])
def test_T030_repeated_answers(seen, expected):
    out = ev.evaluate_repeated(REPEAT, VERSION, seen)
    assert out.verdict is expected
    if expected is V.FINDING:
        wrong = [f"{n}회" for n, o in enumerate(seen, 1) if o is not GOOD]
        assert out.reason.endswith(", ".join(wrong)) and out.evidence.count("일치 아니오") == len(wrong)


@pytest.mark.parametrize("given,after,expected", [
    (ACCEPTED, GOOD, V.PASS), (REJECTED, GOOD, V.PASS), (REJECTED, DOWN, V.FINDING), (ACCEPTED, OTHER, V.FINDING),
    (Observation(500, {}, ""), GOOD, V.INCONCLUSIVE), (Observation(200, {}, "not json"), GOOD, V.INCONCLUSIVE),
    (Observation(500, {}, ""), DOWN, V.FINDING),  # a violation that was seen is not hidden by an unclear answer
    (health(302), GOOD, V.ERROR), (REJECTED, health(302), V.ERROR)])
def test_T030_status_after_a_boundary_input(given, after, expected):
    out = ev.evaluate_after_input(AFTER, VERSION, given, after)
    assert out.verdict is expected and (expected is not V.FINDING or "확정하지 않음" in out.reason)


@pytest.mark.parametrize("count", [1, 4, 6, 50])
def test_T030_the_repeat_count_cannot_be_configured(count):
    with pytest.raises(ValidationError):
        RepeatPolicy(path="/health", count=count, expected_status=200)


# -- runs ------------------------------------------------------------------------
@pytest.mark.parametrize("target", ["LAB-CONTROL-A", "LAB-CONTROL-B"])
def test_T030_control_apps_pass_with_eight_fixed_requests(h, lab, target):
    approval = h.post("/approvals", h.scope(target, L4), 201).json()
    assert approval["planned_requests"] == 8 and approval["catalog_version"] == "0.3.0"
    run = h.run(target, scenario=L4)
    assert verdicts(h, run) == ["PASS"] * 3 and run["request_count"] == 8 and run["lab_recheck"]["outcome"] == "MATCHED"
    assert sent(lab) == ALL_SENT and {r.method for r in lab.requests} == {"GET"}


def test_T030_requests_are_never_parallel(h, lab):
    active, most = 0, 0

    async def watch(request):
        nonlocal active, most
        active += 1
        most = max(most, active)
        await asyncio.sleep(0.01)
        active -= 1
    lab.override = watch
    h.run("LAB-CONTROL-A", scenario=L4)
    assert most == 1 and len(lab.requests) == 8


def test_T030_one_different_answer_is_a_finding_and_adds_no_request(h, lab):
    on_request(lab, {4: httpx.Response(503, json={"error": "busy"})})
    run = h.run("LAB-CONTROL-A", scenario=L4)
    result = h.get(f"/runs/{run['run_id']}/results")["results"][1]
    assert verdicts(h, run) == ["PASS", "FINDING", "PASS"] and sent(lab) == ALL_SENT
    assert result["recommendation_id"] == "REC-008" and result["stage"] == 4 and "3회 상태 코드 503 일치 아니오" in result["evidence"][0]["evidence_summary"]


def test_T030_a_changed_status_after_the_input_is_a_finding(h, lab):
    on_request(lab, {8: httpx.Response(500, json={})})
    run = h.run("LAB-CONTROL-B", scenario=L4)
    result = h.get(f"/runs/{run['run_id']}/results")["results"][2]
    assert verdicts(h, run) == ["PASS", "PASS", "FINDING"] and result["recommendation_id"] == "REC-009"
    assert "경계 입력 상태 코드 422, 처리 REJECT; 이후 상태 확인 상태 코드 500" in result["evidence"][0]["evidence_summary"]


@pytest.mark.parametrize("nth,expected,total", [(3, ["PASS", "ERROR", "PASS"], 5), (7, ["PASS", "PASS", "ERROR"], 7), (8, ["PASS", "PASS", "ERROR"], 8)])
@pytest.mark.parametrize("failure", [httpx.ConnectError("x"), httpx.ReadTimeout("x")])
def test_T030_a_lost_connection_is_an_error_without_a_retry(h, lab, nth, expected, total, failure):
    """The check that failed ends there; the next one still runs."""
    on_request(lab, {nth: failure})
    run = h.run("LAB-CONTROL-A", scenario=L4)
    assert verdicts(h, run) == expected and len(lab.requests) == total and run["state"] == "COMPLETED"
    error = next(r for r in h.get(f"/runs/{run['run_id']}/results")["results"] if r["verdict"] == "ERROR")
    assert error["recommendation_id"] is None  # an error is not a security recommendation


def test_T030_all_answers_wrong_is_a_service_error(h, lab):
    on_request(lab, {n: httpx.Response(503, json={}) for n in range(2, 7)})
    assert verdicts(h, h.run("LAB-CONTROL-A", scenario=L4)) == ["PASS", "ERROR", "PASS"]


def test_T030_a_redirect_is_refused(h, lab):
    on_request(lab, {2: httpx.Response(302, headers={"location": "http://example.invalid/"})})
    assert verdicts(h, h.run("LAB-CONTROL-A", scenario=L4)) == ["PASS", "ERROR", "PASS"] and sent(lab) == ALL_SENT


@pytest.mark.parametrize("at,expected", [(4, ["PASS", "INCONCLUSIVE", "SKIPPED"]), (8, ["PASS", "PASS", "INCONCLUSIVE"])])
def test_T030_a_cancel_stops_before_the_next_request(h, lab, at, expected):
    async def hang(request):
        if len(lab.requests) == at:
            await asyncio.sleep(30)
    lab.override = hang
    run = h.begin("LAB-CONTROL-A", scenario=L4)
    wait_for(lambda: len(lab.requests) == at)
    h.post(f"/runs/{run}/cancel", status=202)
    done = h.finish(run)
    assert done["state"] == "CANCELLED" and verdicts(h, done) == expected and len(lab.requests) == at


def test_T030_the_run_time_limit_covers_slow_sequences(make, lab):
    async def slow(request):
        await asyncio.sleep(0.2)
    lab.override = slow
    run = make(limits=dataclasses.replace(LIMITS, run_timeout_s=0.5)).run("LAB-CONTROL-A", scenario=L4)
    assert run["state"] == "LIMIT_REACHED" and len(lab.requests) < 8


def test_a_profile_from_before_level_4_skips_only_the_new_checks(make, lab, tmp_path):
    def older(targets):
        for t in targets.values():
            for c in ("CHECK-008", "CHECK-009"):
                t["policies"].pop(c, None)
    h = make(config=make_config(tmp_path / "c", older))
    assert verdicts(h, h.run("LAB-CONTROL-A", scenario=L4)) == ["PASS", "SKIPPED", "SKIPPED"] and len(lab.requests) == 1
    assert verdicts(h, h.run("LAB-CONTROL-A", scenario="SCN-003")) == ["PASS", "FINDING", "FINDING"]


def test_scenario_is_refused_for_juice_shop(h, lab):
    assert h.post("/approvals", h.scope("LAB-JUICE", L4), 403).json()["error"]["error_code"] == "CHECK_NOT_ALLOWED_FOR_TARGET" and lab.requests == []


def test_criteria_of_level_3_runs_stay_the_same(h):
    """Computed from a real SCN-003 run made before LEVEL 4 existed."""
    run = h.run("LAB-CONTROL-A", scenario="SCN-003")
    assert run["policy"]["criteria_hash"] == "sha256:ae1bf7f9936f11f53857226f962699d690dec80fa724f96eed93bb3f9f3eb182" and run["catalog_version"] == "0.2.0"


def test_revalidation_and_reports_keep_scenarios_apart(h, lab):
    on_request(lab, {3: httpx.Response(503, json={})})
    a = h.run("LAB-CONTROL-A", scenario=L4)["run_id"]
    lab.override = None
    b = h.run("LAB-CONTROL-B", previous=a, scenario=L4)["run_id"]
    c = h.get(f"/runs/{b}/comparison")["comparison"]
    assert c["comparability"] == "COMPARABLE" and c["confirmed_improvements"] == ["CHECK-008"]
    other = {**h.scope("LAB-CONTROL-B", "SCN-003"), "previous_run_id": a}
    assert h.post("/approvals", other, 403).json()["error"]["error_code"] == "REVALIDATION_CONDITION_MISMATCH"
    picks = [t["run_id"] for t in h.get(f"/reports/integrated?scenario={L4}")["selection"]["targets"]]
    assert picks[:2] == [a, b] and h.get("/reports/integrated")["selection"]["targets"][0]["run_id"] is None


# -- roles -----------------------------------------------------------------------
def test_roles_follow_the_levels_of_the_scenario(h):
    run = h.run("LAB-CONTROL-A", scenario=L4)["run_id"]
    given = role_input(h, run, "YANGGWANG", "ASSIGN")["review_material"]["assignable_steps"]
    assert {s["agent_id"]: s["check_ids"] for s in given if s["phase"] == "REVIEW"} == {"MAEKCHEOLJANG": ["CHECK-001"], "UJUNGMUN": ["CHECK-008", "CHECK-009"]}
    review_all(h, run, [("YANGGWANG", "ASSIGN"), ("BAEGU", "INITIAL")])
    inp = role_input(h, run, "UJUNGMUN", "REVIEW")
    assert [r["check_id"] for r in inp["records"]] == ["CHECK-008", "CHECK-009"] and inp["role"] == "SPECIAL_FORCE" and inp["review_material"] == {}
    for other in ("UMUNSUL", "NAEHOA"):
        assert role_input(h, run, other, "REVIEW", 403)["error"]["error_code"] == "ROLE_NOT_ASSIGNABLE"
    bad = envelope(inp)
    bad["output"]["payload"]["assessments"].append({**copy.deepcopy(bad["output"]["payload"]["assessments"][0]), "check_id": "CHECK-001"})
    assert submit(h, run, bad, 422)["error"]["error_code"] == "REFERENCE_INVALID"
    review_all(h, run)
    r = h.get(f"/runs/{run}/report")
    assert r["report_state"] == "AI_COMPLETE" and {o["check_id"] for o in r["ai_opinions"]} == {"CHECK-001", "CHECK-008", "CHECK-009"}


def test_an_error_keeps_the_conclusion_on_hold(h, lab):
    on_request(lab, {3: httpx.ConnectError("x")})
    run = h.run("LAB-CONTROL-A", scenario=L4)["run_id"]
    review_all(h, run)
    assert h.get(f"/runs/{run}/report")["report_state"] == "ON_HOLD"


def test_every_level_is_supported_and_a_disabled_role_would_still_be_refused(h, monkeypatch):
    listed = h.get("/scenarios")
    assert listed["unsupported_levels"] == [] and [s["scenario_id"] for s in listed["scenarios"]] == ["SCN-001", "SCN-002", "SCN-003", "SCN-004", "SCN-ALL"]
    run = h.run("LAB-CONTROL-A", scenario=L4)["run_id"]
    monkeypatch.setitem(agents.AGENTS, AgentId.UJUNGMUN, dataclasses.replace(agents.AGENTS[AgentId.UJUNGMUN], supported=False))
    assert role_input(h, run, "UJUNGMUN", "REVIEW", 403)["error"]["error_code"] == "AGENT_NOT_SUPPORTED"
    assert h.get("/scenarios")["unsupported_levels"] == [{"level": 4, "name": "별동대", "agent": "우중문"}]


def test_every_agent_file_names_the_active_range():
    files = list((ROOT / ".claude/agents").glob("*.md"))
    assert len(files) == 7
    for f in files:
        text = f.read_text("utf-8")
        assert "SCN-001~004, SCN-ALL과 CHECK-001~009" in text and "활성화되기 전까지" not in text, f.name
