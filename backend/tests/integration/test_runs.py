import asyncio
import dataclasses
import sqlite3
import time
from types import SimpleNamespace

import httpx
import pytest

from suyangje.policy.limits import LIMITS
from suyangje.policy.lab_state import LabUnavailable
from tests.conftest import attest, lab_state

EXPECTED_A = {"CHECK-001": "PASS", "CHECK-002": "FINDING", "CHECK-003": "FINDING", "CHECK-004": "FINDING", "CHECK-005": "FINDING"}
EXPECTED_B = dict.fromkeys(EXPECTED_A, "PASS")


def code(response):
    return response.json()["error"]["error_code"]


def wait_for(condition):
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.005)


@pytest.mark.parametrize("target,expected", [("LAB-CONTROL-A", EXPECTED_A), ("LAB-CONTROL-B", EXPECTED_B)])
def test_control_apps_get_expected_verdicts(h, lab, target, expected):
    run = h.run(target)
    assert run["state"] == "COMPLETED" and run["request_count"] == len(lab.requests) == 8 <= LIMITS.max_requests
    assert h.verdicts(run["run_id"]) == expected
    for r in h.get(f"/runs/{run['run_id']}/results")["results"]:
        assert r["evidence"] and (r["recommendation"] is not None) == (r["verdict"] == "FINDING")


def test_T001_unregistered_target_sends_nothing(h, lab):
    for body in (h.scope("LAB-OTHER", "SCN-002"), h.scope("http://example.com", "SCN-002")):
        assert h.post("/approvals", body, 403).json()["error"]["error_code"] == "TARGET_NOT_REGISTERED"
        assert code(h.post("/runs", {**body, "approval_reference": "APR-x"}, 403)) == "TARGET_NOT_REGISTERED"
    assert lab.requests == []


def test_T002_check_not_allowed_for_target(h, lab):
    assert code(h.post("/approvals", h.scope("LAB-JUICE", "SCN-002"), 403)) == "CHECK_NOT_ALLOWED_FOR_TARGET"
    assert lab.requests == []


def test_requests_cannot_carry_urls_or_self_approval(h, lab):
    body = {**h.scope("LAB-CONTROL-A"), "approval_reference": "APR-x"}
    for extra in ({"approved": True}, {"url": "http://example.com"}, {"check_ids": ["CHECK-001"]}):
        r = h.post("/runs", {**body, **extra}, 422)
        assert "example.com" not in r.text
    assert code(h.post("/runs", body, 403)) == "APPROVAL_INVALID"
    rejected = h.get("/runs")["runs"][0]
    assert rejected["state"] == "REJECTED" and rejected["request_count"] == 0 and rejected["stop_reason"] == "APPROVAL_INVALID"
    assert lab.requests == []


def test_approval_cannot_be_reused_or_moved(h, lab):
    scope = h.scope("LAB-CONTROL-A")
    ref = h.post("/approvals", scope, 201).json()["approval_reference"]
    assert code(h.post("/runs", {**h.scope("LAB-CONTROL-B"), "approval_reference": ref}, 403)) == "APPROVAL_SCOPE_MISMATCH"
    assert code(h.post("/runs", {**scope, "approval_reference": ref}, 403)) == "APPROVAL_INVALID"
    assert lab.requests == []


def test_T003_redirect_is_not_followed(h, lab):
    async def redirect(request):
        return httpx.Response(302, headers={"Location": "http://example.com/"})
    lab.override = redirect
    run = h.run("LAB-CONTROL-A")
    results = h.get(f"/runs/{run['run_id']}/results")["results"]
    assert {r["verdict"] for r in results if r["check_id"] != "CHECK-004"} == {"ERROR"}
    assert {r.url.host for r in lab.requests} == {"127.0.0.1"}
    assert "example.com" not in h.db_text()


@pytest.mark.parametrize("error", [httpx.ConnectError("refused secret-host"), httpx.ReadTimeout("slow")])
def test_T004_connection_failure_is_error(h, lab, error):
    async def fail(request):
        raise error
    lab.override = fail
    run = h.run("LAB-CONTROL-B")
    assert set(h.verdicts(run["run_id"]).values()) == {"ERROR"}
    assert len(lab.requests) == 5  # one per check, no retry
    assert "secret-host" not in h.db_text()


def test_T004_slow_response_hits_the_request_timeout(make, lab):
    h = make(limits=dataclasses.replace(LIMITS, request_timeout_s=0.05))

    async def slow(request):
        if request.url.path == "/health":
            await asyncio.sleep(5)
    lab.override = slow
    run = h.run("LAB-CONTROL-B")
    assert h.verdicts(run["run_id"]) == {**EXPECTED_B, "CHECK-001": "ERROR"}


def test_T005_undeclared_policy_is_skipped_without_a_request(h, lab):
    run = h.run("LAB-JUICE")
    assert h.verdicts(run["run_id"]) == {"CHECK-001": "PASS", "CHECK-002": "SKIPPED", "CHECK-003": "SKIPPED"}
    assert len(lab.requests) == 1
    assert run["summary"]["completion_rate"] == pytest.approx(1 / 3)


def test_T006_cancel_stops_new_requests(h, lab):
    async def hang(request):
        if request.url.path == "/diagnostics/sample-error":
            await asyncio.sleep(30)
    lab.override = hang
    run_id = h.begin("LAB-CONTROL-A")
    wait_for(lambda: len(lab.requests) == 3)
    h.post(f"/runs/{run_id}/cancel", status=202)
    run = h.finish(run_id)
    sent = len(lab.requests)
    assert run["state"] == "CANCELLED" and run["stop_reason"] == "USER_CANCELLED" and run["duration_ms"] < 5000
    assert h.verdicts(run_id) == {"CHECK-001": "PASS", "CHECK-002": "FINDING", "CHECK-003": "INCONCLUSIVE", "CHECK-004": "SKIPPED", "CHECK-005": "SKIPPED"}
    time.sleep(0.1)
    assert len(lab.requests) == sent == 3
    assert code(h.post(f"/runs/{run_id}/cancel", status=409)) == "RUN_NOT_ACTIVE"


def test_T007_request_count_limit(make, lab):
    h = make(limits=dataclasses.replace(LIMITS, max_requests=4))
    run = h.run("LAB-CONTROL-A")
    assert run["state"] == "LIMIT_REACHED" and run["stop_reason"] == "REQUEST_COUNT_LIMIT" and len(lab.requests) == 4
    verdicts = h.verdicts(run["run_id"])
    assert verdicts["CHECK-004"] == "INCONCLUSIVE" and verdicts["CHECK-005"] == "SKIPPED"


def test_T007_run_time_limit(make, lab, monkeypatch):
    """The run clock moves only when the test says so, so a busy PC cannot use up the time first."""
    import suyangje.validation.engine as engine
    clock = [0.0]
    monkeypatch.setattr(engine, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    h = make(limits=dataclasses.replace(LIMITS, run_timeout_s=1.0))

    async def slow(request):
        if len(lab.requests) == 1:
            clock[0] = 0.9  # leaves 0.1 seconds for the second request, which never answers
        else:
            await asyncio.sleep(30)
    lab.override = slow
    run = h.run("LAB-CONTROL-A")
    assert run["state"] == "LIMIT_REACHED" and run["stop_reason"] == "RUN_TIME_LIMIT" and len(lab.requests) == 2
    assert list(h.verdicts(run["run_id"]).values()) == ["PASS", "INCONCLUSIVE", "SKIPPED", "SKIPPED", "SKIPPED"]


def test_T008_T021_raw_and_secret_text_is_never_stored(h, lab):
    async def leak(request):
        return httpx.Response(200, json={"note": "SYNTHETIC-SECRET-01 password=hunter2x RAW-BODY-TEXT", "configuration_version": "control-a-0.1.0"},
                              headers={"Set-Cookie": "sid=SYNTHETIC-SECRET-02"})
    lab.override = leak
    run_id = h.run("LAB-CONTROL-A")["run_id"]
    exposed = [h.db_text(), h.http.get(f"/api/v1/runs/{run_id}/results").text, h.http.get(f"/api/v1/runs/{run_id}/analysis-input").text,
               h.http.get(f"/api/v1/runs/{run_id}/report").text, h.http.get(f"/api/v1/runs/{run_id}/export").text]
    for text in exposed:
        assert not any(s in text for s in ("SYNTHETIC-SECRET", "hunter2x", "RAW-BODY-TEXT", "sid="))


def test_T009_history_survives_restart(make):
    first = make()
    run_id = first.run("LAB-CONTROL-A")["run_id"]
    before = first.get(f"/runs/{run_id}/results")
    second = make()
    assert second.get(f"/runs/{run_id}/results") == before


def test_interrupted_run_becomes_failed(make, lab):
    h = make()
    run_id = h.run("LAB-CONTROL-A")["run_id"]
    row = h.get(f"/runs/{run_id}")
    conn = sqlite3.connect(h.runtime / "suyangje.sqlite3")
    conn.execute("INSERT INTO validation_runs (run_id,target_id,configuration_version,scenario_id,scenario_version,catalog_version,state,approved_scope_summary,planned_count,started_at)"
                 " VALUES ('crashed','LAB-CONTROL-A',?,'SCN-002','0.1.0','0.1.0','RUNNING','x',5,?)", (row["configuration_version"], row["started_at"]))
    conn.commit()
    conn.close()
    sent = len(lab.requests)
    h2 = make()
    assert h2.get("/runs/crashed")["state"] == "FAILED"
    assert set(h2.verdicts("crashed").values()) == {"SKIPPED"} and len(lab.requests) == sent


def test_T010_T025_revalidation_creates_a_linked_run(h):
    first = h.run("LAB-CONTROL-A")["run_id"]
    original = h.get(f"/runs/{first}/results")
    second = h.run("LAB-CONTROL-B", previous=first)
    assert second["previous_run_id"] == first and second["run_id"] != first
    assert h.get(f"/runs/{first}/results") == original
    c = h.get(f"/runs/{second['run_id']}/comparison")["comparison"]
    assert c["comparable"] and c["configuration_changed"] and len(c["confirmed_improvements"]) == 4 and c["improvement_rate"] == 1


def test_revalidation_only_same_target_or_a_to_b(h):
    b = h.run("LAB-CONTROL-B")["run_id"]
    r = h.post("/approvals", {**h.scope("LAB-CONTROL-A"), "previous_run_id": b}, 403)
    assert code(r) == "REVALIDATION_TARGET_MISMATCH"
    assert h.run("LAB-CONTROL-B", previous=b)["previous_run_id"] == b


@pytest.mark.parametrize("scenario", ["SCN-004", "LEVEL-3", "LEVEL-4", "SCN-CUSTOM"])
def test_T011_level_4_and_unregistered_scenarios_are_refused(h, lab, scenario):
    assert code(h.post("/approvals", h.scope("LAB-CONTROL-A", scenario), 403)) == "SCENARIO_NOT_SUPPORTED"
    assert lab.requests == []


def test_only_one_run_at_a_time(h, lab):
    async def hang(request):
        await asyncio.sleep(30)
    lab.override = hang
    scope = h.scope("LAB-CONTROL-B")
    ref = h.post("/approvals", scope, 201).json()["approval_reference"]
    run_id = h.begin("LAB-CONTROL-A")
    assert code(h.post("/runs", {**scope, "approval_reference": ref}, 409)) == "RUN_IN_PROGRESS"
    h.post(f"/runs/{run_id}/cancel", status=202)
    h.finish(run_id)


@pytest.mark.parametrize("kwargs", [{"hours": -1}, {"isolated": False}, None])
def test_unverified_isolation_blocks_execution(h, lab, kwargs):
    if kwargs is None:
        (h.runtime / "lab_isolation.json").unlink()
    else:
        attest(h.runtime, **kwargs)
    assert code(h.post("/approvals", h.scope("LAB-CONTROL-A"), 403)) == "ISOLATION_UNVERIFIED"
    assert lab.requests == []


def test_isolation_is_checked_again_at_start(h, lab):
    scope = h.scope("LAB-CONTROL-A")
    ref = h.post("/approvals", scope, 201).json()["approval_reference"]
    (h.runtime / "lab_isolation.json").unlink()
    assert code(h.post("/runs", {**scope, "approval_reference": ref}, 403)) == "ISOLATION_UNVERIFIED"
    assert lab.requests == []


@pytest.mark.parametrize("headers,expected", [({"Host": "evil.example"}, "HOST_NOT_ALLOWED"), ({"Origin": "http://evil.example"}, "ORIGIN_NOT_ALLOWED"), ({"X-Suyangje-Session": "x"}, "SESSION_REQUIRED")])
def test_api_is_local_session_only(h, headers, expected):
    r = h.http.get("/api/v1/runs", headers=headers)
    assert r.status_code == 403 and code(r) == expected


@pytest.mark.parametrize("sql", ["UPDATE validation_results SET verdict='PASS'", "DELETE FROM validation_results", "UPDATE evidence SET evidence_summary='x'", "DELETE FROM evidence",
                                 "UPDATE validation_runs SET state='RUNNING'", "DELETE FROM validation_runs",
                                 "INSERT INTO validation_results SELECT 'new', run_id, 'CHECK-009', 1, 'PASS', '', '', '', 0, NULL FROM validation_runs"])
def test_database_refuses_changes_to_originals(h, sql):
    h.run("LAB-CONTROL-A")
    conn = sqlite3.connect(h.runtime / "suyangje.sqlite3")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql)
    conn.close()


def test_no_mutation_routes_beyond_the_design(h):
    for method in ("PUT", "PATCH", "DELETE"):
        run_id = h.get("/runs")["runs"]
        assert h.http.request(method, "/api/v1/runs/x").status_code in (404, 405), run_id


def test_engine_defect_is_recorded_as_failed_and_does_not_block_later_runs(h, lab, monkeypatch):
    import suyangje.services.runs as runs

    async def broken(*_):
        raise RuntimeError("private detail")
    with monkeypatch.context() as m:
        m.setattr(runs, "execute", broken)
        run = h.run("LAB-CONTROL-A")
    assert run["state"] == "FAILED" and set(h.verdicts(run["run_id"]).values()) == {"ERROR"} and "private detail" not in h.db_text()
    assert h.run("LAB-CONTROL-B")["state"] == "COMPLETED"


def start_with(h, ref):
    return code(h.post("/runs", {**h.scope("LAB-CONTROL-A"), "approval_reference": ref}, 403))


def approve(h):
    return h.post("/approvals", h.scope("LAB-CONTROL-A"), 201).json()["approval_reference"]


def test_lab_change_voids_an_existing_approval(h, lab):
    """Regression: a recreated lab stayed approved until the attestation file expired."""
    ref = approve(h)
    lab.state = lab_state(version=2)
    assert start_with(h, ref) == "LAB_CHANGED"
    rejected = h.get("/runs")["runs"][0]
    assert (rejected["state"], rejected["stop_reason"], rejected["request_count"]) == ("REJECTED", "LAB_CHANGED", 0)
    # The attestation is void too, so the dashboard asks for a new check.
    assert not any(t["isolation"]["verified"] for t in h.get("/targets")["targets"])
    assert code(h.post("/approvals", h.scope("LAB-CONTROL-A"), 403)) == "ISOLATION_UNVERIFIED"
    assert lab.requests == []


def test_new_check_does_not_revive_an_old_approval(h, lab):
    ref = approve(h)
    lab.state = lab_state(version=2)
    attest(h.runtime, version=2)
    assert start_with(h, ref) == "LAB_CHANGED" and lab.requests == []
    assert h.run("LAB-CONTROL-A")["state"] == "COMPLETED"  # a fresh approval works


def test_lost_isolation_is_noticed_before_approval_and_before_start(h, lab):
    ref = approve(h)
    lab.state = lab_state(isolated=False)
    assert start_with(h, ref) == "LAB_CHANGED"
    attest(h.runtime)
    assert code(h.post("/approvals", h.scope("LAB-CONTROL-A"), 403)) == "LAB_CHANGED"
    assert lab.requests == []


def test_unreadable_lab_blocks_but_keeps_the_attestation(h, lab):
    ref = approve(h)

    def unreadable():
        raise LabUnavailable("private detail")
    h.app.state.services.isolation._inspect = unreadable
    assert start_with(h, ref) == "LAB_STATE_UNKNOWN"
    r = h.post("/approvals", h.scope("LAB-CONTROL-A"), 403)
    assert code(r) == "LAB_STATE_UNKNOWN" and "private detail" not in r.text
    assert (h.runtime / "lab_isolation.json").exists() and lab.requests == []


def test_attestation_from_before_fingerprints_is_not_accepted(h, lab):
    import json
    path = h.runtime / "lab_isolation.json"
    data = json.loads(path.read_text())
    for entry in data["targets"].values():
        del entry["fingerprint"]
    path.write_text(json.dumps(data))
    assert code(h.post("/approvals", h.scope("LAB-CONTROL-A"), 403)) == "ISOLATION_UNVERIFIED" and lab.requests == []


def test_run_slot_is_held_while_the_lab_is_checked(h, lab):
    """The check waits for Docker; a second start in that time must not slip through."""
    from concurrent.futures import ThreadPoolExecutor
    first, second = approve(h), approve(h)

    def slow():
        time.sleep(0.5)
        return lab.state
    h.app.state.services.isolation._inspect = slow
    body = h.scope("LAB-CONTROL-A")
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda ref: h.post("/runs", {**body, "approval_reference": ref}), (first, second)))
    assert sorted(r.status_code for r in replies) == [202, 409]
    h.finish(next(r.json()["run_id"] for r in replies if r.status_code == 202))
    assert len(lab.requests) == 8
