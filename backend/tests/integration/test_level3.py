"""LEVEL 3 (SCN-003, CHECK-006/007, NAEHOA): verdicts, limits, evidence and roles (T-029)."""

import asyncio
import copy
import dataclasses
import json
import sqlite3

import httpx
import pytest

from suyangje.domain.catalog import TargetFile
from suyangje.domain.enums import Verdict as V
from suyangje.main import ROOT
from suyangje.policy.fingerprint import policy_record
from suyangje.policy.limits import LIMITS
from suyangje.policy.registry import ScenarioCatalog
from suyangje.validation import evaluator as ev
from suyangje.validation.evaluator import Observation
from tests.conftest import _control_app, make_config
from tests.fixtures.agents import envelope, review_all, role_input, submit
from tests.integration.test_command import LocalApi, review

L3 = "SCN-003"
TARGETS = {t.target_id: t for t in TargetFile.model_validate_json((ROOT / "config/target_profiles.example.json").read_text("utf-8")).targets}
HEADERS, ACCESS = TARGETS["LAB-CONTROL-A"].policies.composite_headers, TARGETS["LAB-CONTROL-A"].policies.composite_access
JUICE_CONFIG_HASH = "sha256:5132902755ce08b416de2dedd2077d1a4c1faf57dce51dc3a66b0654539a64a3"  # computed with the v0.1.1 code
GOOD = {"x-content-type-options": "nosniff", "referrer-policy": "no-referrer"}


def obs(status, body="{}", headers=None):
    return Observation(status, GOOD if headers is None else headers, body)


@pytest.fixture
def run_a(h):
    return h.run("LAB-CONTROL-A", scenario=L3)["run_id"]


# -- verdict rules ---------------------------------------------------------------
@pytest.mark.parametrize("normal,error,expected", [
    (obs(200), obs(422), V.PASS), (obs(200), obs(422, headers={}), V.FINDING), (obs(200, headers={}), obs(422), V.FINDING),
    (obs(200), obs(422, headers={"x-content-type-options": "nosniff"}), V.FINDING),
    (obs(200), obs(200), V.INCONCLUSIVE), (obs(200), obs(404, headers={}), V.INCONCLUSIVE), (obs(500, headers={}), obs(422), V.INCONCLUSIVE),
    (obs(200, headers={}), obs(404), V.FINDING),  # a violation that was seen is not hidden by the other condition
    (obs(302), obs(422), V.ERROR), (obs(200), obs(301), V.ERROR)])
def test_T029_header_policy_under_both_conditions(normal, error, expected):
    out = ev.evaluate_composite_headers(HEADERS, normal, error)
    assert out.verdict is expected and (expected is V.ERROR or ("정상 조건" in out.evidence and "오류 조건" in out.evidence))


@pytest.mark.parametrize("plain,error,expected", [
    (obs(401), obs(401), V.PASS), (obs(401), obs(422, ACCESS.marker), V.FINDING), (obs(200, ACCESS.marker), obs(401), V.FINDING), (obs(401, ACCESS.marker), obs(401), V.FINDING),
    (obs(401), obs(422), V.INCONCLUSIVE), (obs(200), obs(401), V.INCONCLUSIVE), (obs(401), obs(500), V.INCONCLUSIVE), (obs(302), obs(401), V.ERROR), (obs(401), obs(302), V.ERROR)])
def test_T029_access_policy_under_both_conditions(plain, error, expected):
    out = ev.evaluate_composite_access(ACCESS, plain, error)
    assert out.verdict is expected and ACCESS.marker not in out.evidence + out.observed + out.reason


def test_T029_the_single_checks_would_miss_this_defect():
    """On A the normal response of each new path satisfies the level 1 and 2 rules; only the error condition breaks them."""
    app, p = _control_app(), TARGETS["LAB-CONTROL-A"].policies
    app.HARDENED = False

    def ask(path, query):
        status, body = app.route(path, query)
        return Observation(status, {k.lower(): v for k, v in app.security_headers(path, status).items()}, json.dumps(body))
    normal, error = ask(HEADERS.path, {"quantity": ["50"]}), ask(HEADERS.path, {"quantity": ["101"]})
    assert ev.evaluate_headers(p.headers, normal).verdict is V.PASS and ev.evaluate_composite_headers(HEADERS, normal, error).verdict is V.FINDING
    plain, error = ask(ACCESS.path, {}), ask(ACCESS.path, {"quantity": ["101"]})
    same_rule = p.access.model_copy(update={"marker": ACCESS.marker})
    assert ev.evaluate_access(same_rule, plain).verdict is V.PASS and ev.evaluate_composite_access(ACCESS, plain, error).verdict is V.FINDING


def test_T029_existing_lab_paths_behave_as_before():
    app = _control_app()
    for hardened in (False, True):
        app.HARDENED = hardened
        for path in ("/", "/health", "/diagnostics/sample-error", "/validate", "/protected/status", "/missing"):
            assert bool(app.security_headers(path, 200)) is bool(app.security_headers(path, 400)) is hardened
    app.HARDENED = False
    assert app.route("/protected/status", {"quantity": ["101"]})[0] == 200 and app.route("/validate", {"quantity": ["101"]}) == (200, {"accepted": True})


# -- runs ------------------------------------------------------------------------
@pytest.mark.parametrize("target,expected", [("LAB-CONTROL-A", "FINDING"), ("LAB-CONTROL-B", "PASS")])
def test_T029_control_apps_are_told_apart_with_five_fixed_requests(h, lab, target, expected):
    approval = h.post("/approvals", h.scope(target, L3), 201).json()
    assert approval["planned_requests"] == 5 and approval["catalog_version"] == "0.2.0"
    run = h.run(target, scenario=L3)
    assert h.verdicts(run["run_id"]) == {"CHECK-001": "PASS", "CHECK-006": expected, "CHECK-007": expected}
    assert run["request_count"] == 5 and run["lab_recheck"]["outcome"] == "MATCHED"
    sent = [(r.method, r.url.path, r.url.query.decode()) for r in lab.requests]
    assert sent == [("GET", "/health", ""), ("GET", "/composite/quote", "quantity=50"), ("GET", "/composite/quote", "quantity=101"),
                    ("GET", "/composite/protected", ""), ("GET", "/composite/protected", "quantity=101")]
    assert not any(r.headers.get(x) for r in lab.requests for x in ("authorization", "cookie"))


def test_T029_evidence_names_both_conditions_and_no_marker(h, run_a):
    results = {r["check_id"]: r for r in h.get(f"/runs/{run_a}/results")["results"]}
    headers, access = (results[c]["evidence"][0]["evidence_summary"] for c in ("CHECK-006", "CHECK-007"))
    assert "정상 조건 상태 코드 200 (기대 200), HEADER-01 X-Content-Type-Options 충족 예" in headers and "오류 조건 상태 코드 422 (기대 422), HEADER-01 X-Content-Type-Options 충족 아니오" in headers
    assert "기본 요청 상태 코드 401 (기대 401), COMPOSITE-MARKER-01 노출 아니오" in access and "범위 밖 입력 요청 상태 코드 422 (기대 401), COMPOSITE-MARKER-01 노출 예" in access
    assert [results[c]["recommendation_id"] for c in ("CHECK-006", "CHECK-007")] == ["REC-006", "REC-007"] and {results[c]["stage"] for c in ("CHECK-006", "CHECK-007")} == {3}
    assert "SUYANGJE-LAB" not in h.db_text() + h.http.get(f"/api/v1/runs/{run_a}/export").text


def test_T029_request_limit_stops_between_the_two_conditions(make, lab):
    run = make(limits=dataclasses.replace(LIMITS, max_requests=4)).run("LAB-CONTROL-A", scenario=L3)
    assert run["state"] == "LIMIT_REACHED" and len(lab.requests) == 4


@pytest.mark.parametrize("at,expected", [(3, ["PASS", "INCONCLUSIVE", "SKIPPED"]), (5, ["PASS", "FINDING", "INCONCLUSIVE"])])
def test_T029_cancel_between_conditions_is_not_judged_from_half_the_evidence(h, lab, at, expected):
    from tests.integration.test_runs import wait_for

    async def hang(request):
        if len(lab.requests) == at:
            await asyncio.sleep(30)
    lab.override = hang
    run = h.begin("LAB-CONTROL-A", scenario=L3)
    wait_for(lambda: len(lab.requests) == at)
    h.post(f"/runs/{run}/cancel", status=202)
    assert h.finish(run)["state"] == "CANCELLED" and list(h.verdicts(run).values()) == expected and len(lab.requests) == at


def test_T029_connection_failure_is_an_error_without_a_retry(h, lab):
    async def fail(request):
        if request.url.path == "/composite/quote" and b"101" in request.url.query:
            raise httpx.ConnectError("x")
    lab.override = fail
    run = h.run("LAB-CONTROL-A", scenario=L3)
    assert list(h.verdicts(run["run_id"]).values()) == ["PASS", "ERROR", "FINDING"] and len(lab.requests) == 5


def test_T029_old_lab_code_without_the_paths_is_inconclusive_not_a_finding(h, lab):
    async def missing(request):
        if request.url.path.startswith("/composite/"):
            return httpx.Response(404, json={"error": "not_found"})
    lab.override = missing
    assert list(h.verdicts(h.run("LAB-CONTROL-A", scenario=L3)["run_id"]).values()) == ["PASS", "INCONCLUSIVE", "INCONCLUSIVE"]


def test_a_profile_from_before_level_3_still_works_and_skips_the_new_checks(make, lab, tmp_path):
    """The user's own profile file is never rewritten, so it may lack the new policies."""
    def older(targets):
        for t in targets.values():
            for c in ("CHECK-006", "CHECK-007"):
                t["policies"].pop(c, None)
    h = make(config=make_config(tmp_path / "c", older))
    plan = h.post("/approvals", h.scope("LAB-CONTROL-A", L3), 201).json()
    assert [c["status"] for c in plan["checks"]] == ["RUN", "UNDEFINED", "UNDEFINED"] and plan["planned_requests"] == 1
    assert list(h.verdicts(h.run("LAB-CONTROL-A", scenario=L3)["run_id"]).values()) == ["PASS", "SKIPPED", "SKIPPED"] and len(lab.requests) == 1
    assert h.run("LAB-CONTROL-A")["summary"]["finding"] == 4


def test_undeclared_new_checks_do_not_change_the_configuration_hash():
    """LAB-JUICE declares nothing new, so its hash is the one v0.1.1 stored."""
    catalog = ScenarioCatalog.load(ROOT / "config")
    assert policy_record(TARGETS["LAB-JUICE"], catalog.get("SCN-001", "0.1.0"), catalog).target_config_hash == JUICE_CONFIG_HASH


def test_scenario_is_refused_for_juice_shop(h, lab):
    assert h.post("/approvals", h.scope("LAB-JUICE", L3), 403).json()["error"]["error_code"] == "CHECK_NOT_ALLOWED_FOR_TARGET" and lab.requests == []


def test_revalidation_confirms_the_improvement_and_reports_stay_apart(h, run_a):
    old = h.run("LAB-CONTROL-A")["run_id"]
    b = h.run("LAB-CONTROL-B", previous=run_a, scenario=L3)["run_id"]
    c = h.get(f"/runs/{b}/comparison")["comparison"]
    assert c["comparability"] == "COMPARABLE" and c["confirmed_improvements"] == ["CHECK-006", "CHECK-007"] and c["improvement_rate"] == 1
    assert h.post("/approvals", {**h.scope("LAB-CONTROL-B", L3), "previous_run_id": old}, 403).json()["error"]["error_code"] == "REVALIDATION_CONDITION_MISMATCH"
    picks = lambda q: [t["run_id"] for t in h.get("/reports/integrated" + q)["selection"]["targets"]]
    assert picks("?scenario=SCN-003")[:2] == [run_a, b] and picks("")[:2] == [old, None]


# -- roles -----------------------------------------------------------------------
def test_roles_follow_the_levels_of_the_scenario(h, run_a):
    given = role_input(h, run_a, "YANGGWANG", "ASSIGN")["review_material"]["assignable_steps"]
    assert [(s["agent_id"], s["phase"]) for s in given] == [("BAEGU", "INITIAL"), ("MAEKCHEOLJANG", "REVIEW"), ("NAEHOA", "REVIEW"), ("BAEGU", "CROSS_REVIEW"), ("YANGGWANG", "DECIDE"), ("GOKSAJEONG", "REPORT")]
    assert {s["agent_id"]: s["check_ids"] for s in given if s["phase"] == "REVIEW"} == {"MAEKCHEOLJANG": ["CHECK-001"], "NAEHOA": ["CHECK-006", "CHECK-007"]}
    review_all(h, run_a, [("YANGGWANG", "ASSIGN"), ("BAEGU", "INITIAL")])
    inp = role_input(h, run_a, "NAEHOA", "REVIEW")
    assert [r["check_id"] for r in inp["records"]] == ["CHECK-006", "CHECK-007"] and inp["role"] == "MAIN_FORCE" and inp["review_material"] == {}
    role_input(h, run_a, "UMUNSUL", "REVIEW", 403)
    bad = envelope(inp)
    other = copy.deepcopy(bad["output"]["payload"]["assessments"][0])
    bad["output"]["payload"]["assessments"].append({**other, "check_id": "CHECK-001"})
    assert submit(h, run_a, bad, 422)["error"]["error_code"] == "REFERENCE_INVALID"


def test_a_complete_review_is_stored_and_reported(h, run_a):
    review_all(h, run_a)
    a = h.get(f"/runs/{run_a}/analysis")
    assert [t["agent_id"] for t in a["tasks"] if t["phase"] == "REVIEW"] == ["MAEKCHEOLJANG", "NAEHOA"]
    assert next(x for x in a["agents"] if x["agent_id"] == "UMUNSUL")["steps"][0]["state"] == "NOT_APPLICABLE"
    r = h.get(f"/runs/{run_a}/report")
    assert r["report_state"] == "AI_COMPLETE" and {o["check_id"] for o in r["ai_opinions"]} == {"CHECK-001", "CHECK-006", "CHECK-007"}
    conn = sqlite3.connect(h.runtime / "suyangje.sqlite3")
    assert conn.execute("SELECT COUNT(*) FROM agent_tasks WHERE agent_id='NAEHOA'").fetchone()[0] == 1
    conn.close()


@pytest.mark.parametrize("target,scenario,calls", [("LAB-CONTROL-A", L3, 7), ("LAB-CONTROL-A", "SCN-002", 7), ("LAB-JUICE", "SCN-001", 6)])
def test_script_calls_the_roles_the_server_named(h, monkeypatch, capsys, target, scenario, calls):
    run = h.run(target, scenario=scenario)["run_id"]
    called = []
    monkeypatch.setattr(review, "Api", lambda: LocalApi(h))
    monkeypatch.setattr(review, "review_step", lambda api, run_id, agent, phase, model: called.append((agent, phase)) or review_all(h, run_id, [(agent, phase)]) or True)
    args = type("Args", (), {"run_id": run, "confirm_send": False, "model": None})
    assert review.run_review(args) == 2 and f"{calls}회" in capsys.readouterr().out and called == []
    args.confirm_send = True
    assert review.run_review(args) == 0 and len(called) == calls and h.get(f"/runs/{run}/report")["status"]["analysis"]["code"] == "COMPLETE"
    assert (("NAEHOA", "REVIEW") in called) is (scenario == L3) and (("UMUNSUL", "REVIEW") in called) is (scenario == "SCN-002")


@pytest.mark.parametrize("change", [lambda p: p["assessments"][0].update(status="UNVERIFIED"), lambda p: p["assessments"][0].update(status="DISPUTED")])
def test_reviewers_must_ask_for_a_check_when_evidence_is_lacking(h, run_a, change):
    review_all(h, run_a, [("YANGGWANG", "ASSIGN"), ("BAEGU", "INITIAL")])
    env = envelope(role_input(h, run_a, "NAEHOA", "REVIEW"))
    change(env["output"]["payload"])
    assert any("review_required" in d for d in submit(h, run_a, env, 422)["error"]["details"])
    env["output"]["payload"]["review_required"] = True
    submit(h, run_a, env)
    assert {i["effect"] for i in h.get(f"/runs/{run_a}/report")["open_items"] if i["source"] == "내호아"} == {"HOLD", "REVIEW"}


def test_level_4_is_still_listed_as_unsupported(h):
    listed = h.get("/scenarios")
    assert listed["unsupported_levels"] == [{"level": 4, "name": "별동대", "agent": "우중문"}]
    assert [s["scenario_id"] for s in listed["scenarios"]] == ["SCN-001", "SCN-002", "SCN-003"]


def test_every_agent_file_names_the_active_range():
    for f in (ROOT / ".claude/agents").glob("*.md"):
        text = f.read_text("utf-8")
        assert "SCN-001~003과 CHECK-001~007" in text and "LEVEL 4(SCN-004)는 활성화되기 전까지" in text, f.name
