"""v0.2 Phase 1: request budget, lab recheck, schema 2, manual-check requests, catalog versions, scenario filter (T-031~036)."""

import json
import sqlite3
from types import SimpleNamespace

import pytest

from suyangje.domain.catalog import TargetFile
from suyangje.main import ROOT, init_database
from suyangje.persistence import migration
from suyangje.persistence.migration import MigrationError, upgrade
from suyangje.policy import registry
from suyangje.policy.budget import planned_requests
from suyangje.policy.fingerprint import policy_record
from suyangje.policy.lab_state import LabUnavailable
from tests.conftest import attest, lab_state, make_config
from tests.fixtures.agents import STEPS, envelope, review_all, role_input, submit
from tests.integration.test_policy_history import SCHEMA, old_database

V011_SCHEMA = (ROOT / "backend/tests/fixtures/schema_v0_1_1.sql").read_text("utf-8")
TEST_SCENARIO = "SCN-TEST"  # a second scenario on the same targets, standing in for the later levels
# Computed with the v0.1.1 code and its public example configuration.
HASHES = {
    "JUICE": "sha256:a18bfb8ae6421ff35e68b05b7ee9df0e0b8532abe19b384c58cfabae9b0fa4d2",
    "CONTROL": "sha256:170f4cdb27a6e75779cae737b7953b1fa2fb04fc7e3c859c68d5264ea4c347e1",
}


def code(response):
    return response.json()["error"]["error_code"]


def db(h):
    return sqlite3.connect(h.runtime / "suyangje.sqlite3")


def edit_json(path, change):
    data = json.loads(path.read_text("utf-8"))
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False), "utf-8")


# -- T-031 request budget -------------------------------------------------------
def oversize(h, target="LAB-CONTROL-A", cases=7):
    """The profile file itself allows 5 cases; go around it to see that the budget is a check of its own."""
    profiles = h.app.state.services.targets._profiles
    p = profiles[target]
    many = p.policies.inputs.model_copy(update={"cases": [p.policies.inputs.cases[0]] * cases})
    profiles[target] = p.model_copy(update={"policies": p.policies.model_copy(update={"inputs": many})})


def test_T031_scenario_over_the_budget_is_refused_before_approval(h, lab):
    oversize(h)
    r = h.post("/approvals", h.scope("LAB-CONTROL-A"), 403)
    assert code(r) == "REQUEST_BUDGET_EXCEEDED" and "11건" in r.json()["error"]["message"]
    assert lab.requests == [] and h.get("/runs")["runs"] == []


def test_T031_budget_is_checked_again_at_start(h, lab):
    ref = h.post("/approvals", h.scope("LAB-CONTROL-A"), 201).json()["approval_reference"]
    oversize(h)
    assert code(h.post("/runs", {**h.scope("LAB-CONTROL-A"), "approval_reference": ref}, 403)) == "REQUEST_BUDGET_EXCEEDED"
    assert lab.requests == []


def test_T031_exactly_ten_requests_are_allowed(h):
    oversize(h, cases=6)
    services = h.app.state.services
    assert planned_requests(services.targets.get("LAB-CONTROL-A"), services.scenarios.get("SCN-002", "0.1.0")) == 10
    services.runs._scope("LAB-CONTROL-A", "SCN-002", "0.1.0", None)


@pytest.mark.parametrize("target", ["LAB-CONTROL-A", "LAB-CONTROL-B", "LAB-JUICE"])
def test_T031_planned_number_is_what_a_full_run_sends(h, lab, target):
    planned = h.post("/approvals", h.scope(target), 201).json()["planned_requests"]
    assert h.run(target)["request_count"] == planned == len(lab.requests) <= 10


# -- T-032 lab recheck ----------------------------------------------------------
def change_lab_during_run(lab, **state):
    async def change(request):
        lab.state = lab_state(**state)
    lab.override = change


@pytest.mark.parametrize("state", [{"version": 2}, {"isolated": False}])
def test_T032_lab_change_during_a_run_holds_only_the_conclusion(h, lab, state):
    normal = h.verdicts(h.run("LAB-CONTROL-A")["run_id"])
    change_lab_during_run(lab, **state)
    run = h.run("LAB-CONTROL-A")
    assert run["state"] == "COMPLETED" and run["stop_reason"] is None and run["lab_recheck"]["outcome"] == "CHANGED"
    assert h.verdicts(run["run_id"]) == normal
    r = h.get(f"/runs/{run['run_id']}/report")
    assert [(i["effect"], i["kind"]) for i in r["open_items"]] == [("HOLD", "랩 재대조")]
    end = r["status"]["conclusion"]
    assert end["code"] == "HELD" and "그대로 두지만" in end["detail"] and "그대로 유효합니다" not in end["detail"]
    assert "실행 직후 랩 재대조: 구성 변경 감지" in h.http.get(f"/api/v1/runs/{run['run_id']}/export").text
    assert not (h.runtime / "lab_isolation.json").exists()  # a new verify is needed before the next approval


@pytest.mark.parametrize("fault", [LabUnavailable("private detail"), RuntimeError("private detail")])
def test_T032_unreadable_lab_after_a_run_is_stated_not_guessed(h, lab, fault):
    def unreadable():
        raise fault

    async def lose(request):
        h.app.state.services.isolation._inspect = unreadable
    lab.override = lose
    run = h.run("LAB-CONTROL-B")
    assert run["state"] == "COMPLETED" and run["lab_recheck"]["outcome"] == "UNKNOWN" and run["summary"]["pass"] == 5
    assert h.get(f"/runs/{run['run_id']}/report")["status"]["conclusion"]["code"] == "HELD"
    assert "private detail" not in h.db_text() and (h.runtime / "lab_isolation.json").exists()


def test_T032_unchanged_lab_is_recorded_for_every_scenario_and_sends_nothing(h, lab):
    for target in ("LAB-JUICE", "LAB-CONTROL-A"):
        run = h.run(target)
        assert run["lab_recheck"]["outcome"] == "MATCHED" and not any(i["kind"] == "랩 재대조" for i in h.get(f"/runs/{run['run_id']}/report")["open_items"])
        assert run["request_count"] == len(lab.requests)
        lab.requests.clear()


def test_T032_attestation_expiring_during_a_run_is_not_a_lab_change(h, lab):
    async def expire(request):
        attest(h.runtime, hours=-1)
    lab.override = expire
    assert h.run("LAB-CONTROL-A")["lab_recheck"]["outcome"] == "MATCHED"


def test_T032_stopped_and_failed_runs_are_rechecked_too(h, lab, monkeypatch):
    import suyangje.services.runs as runs

    async def broken(*_):
        raise RuntimeError
    with monkeypatch.context() as m:
        m.setattr(runs, "execute", broken)
        run = h.run("LAB-CONTROL-A")
    assert run["state"] == "FAILED" and run["lab_recheck"]["outcome"] == "MATCHED"


def test_T032_improvement_is_not_confirmed_when_the_lab_changed(h, lab):
    first = h.run("LAB-CONTROL-A")["run_id"]
    change_lab_during_run(lab, version=2)
    second = h.run("LAB-CONTROL-B", previous=first)["run_id"]
    c = h.get(f"/runs/{second}/comparison")["comparison"]
    assert (c["comparability"], c["improvement_rate"], c["confirmed_improvements"]) == ("LIMITED", None, []) and "현재 실행" in c["reason"]


def test_T032_reviewers_are_told_and_an_optimistic_proposal_is_flagged(h, lab):
    change_lab_during_run(lab, version=2)
    run = h.run("LAB-CONTROL-A")["run_id"]
    review_all(h, run)
    assert role_input(h, run, "BAEGU", "INITIAL")["lab_recheck"]["outcome"] == "CHANGED"
    r = h.get(f"/runs/{run}/report")
    assert r["report_state"] == "ON_HOLD" and r["decision_conflict"] and r["status"]["conclusion"]["code"] == "HELD"


def test_T032_cancel_while_the_lab_is_rechecked_is_answered_honestly(h, lab):
    import threading
    started, release = threading.Event(), threading.Event()
    real = h.app.state.services.isolation._inspect

    def slow():
        started.set()
        assert release.wait(10)
        return real()

    async def arm(request):
        h.app.state.services.isolation._inspect = slow
    lab.override = arm
    run = h.begin("LAB-CONTROL-A")
    assert started.wait(10)
    assert code(h.post(f"/runs/{run}/cancel", status=409)) == "RUN_NOT_ACTIVE"
    release.set()
    assert h.finish(run)["state"] == "COMPLETED"


@pytest.mark.parametrize("sql", ["UPDATE run_lab_rechecks SET outcome='MATCHED'", "DELETE FROM run_lab_rechecks",
                                 "INSERT INTO run_lab_rechecks SELECT 'x','MATCHED','a','a','t' FROM validation_runs LIMIT 1",
                                 "INSERT OR REPLACE INTO run_lab_rechecks SELECT run_id,'CHANGED','a','b','t' FROM validation_runs"])
def test_T032_recheck_records_are_append_only(h, sql):
    h.run("LAB-CONTROL-A")
    conn = db(h)
    conn.execute("PRAGMA foreign_keys = ON")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql)
    conn.close()


# -- T-033 schema 2 -------------------------------------------------------------
def v011_database(folder):
    """The same records as an untouched v0.1.0 database, as v0.1.1 would have left them."""
    old_database(folder)
    conn = sqlite3.connect(folder / "suyangje.sqlite3")
    conn.executescript(V011_SCHEMA + "\nPRAGMA user_version = 1;")
    conn.execute("INSERT INTO scenario_items VALUES ('SCN-002','0.1.0',1,'CHECK-001',1,'e')")
    conn.commit()
    conn.close()
    return folder / "suyangje.sqlite3"


def triggers(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}


@pytest.mark.parametrize("prepare,version,count", [(old_database, 0, 18), (v011_database, 1, 21)])
def test_T033_upgrade_keeps_rows_references_and_protection(tmp_path, prepare, version, count):
    prepare(tmp_path)
    path = tmp_path / "suyangje.sqlite3"
    conn = sqlite3.connect(path)
    tables, guards = migration._tables(conn), triggers(conn)
    before = migration.contents(conn, tables)
    rowids = conn.execute("SELECT rowid, task_id FROM agent_tasks").fetchall()
    conn.close()
    assert len(guards) == count
    backup = upgrade(path, SCHEMA)
    assert f"-schema{version}-" in backup.name and migration.contents(sqlite3.connect(backup), tables) == before
    conn = sqlite3.connect(path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 2 and migration.contents(conn, tables) == before
    assert conn.execute("SELECT rowid, task_id FROM agent_tasks").fetchall() == rowids
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == [] and conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    fresh = sqlite3.connect(":memory:")
    fresh.executescript(SCHEMA)
    assert guards < triggers(conn) and migration._objects(conn) == migration._objects(fresh)  # exactly what a new install has
    for sql in ("UPDATE agent_tasks SET state='COMPLETED'", "DELETE FROM agent_tasks"):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)
    conn.close()
    assert upgrade(path, SCHEMA) is None


def test_T033_new_constraints_accept_levels_3_and_4_and_nothing_else(tmp_path):
    path = v011_database(tmp_path)
    upgrade(path, SCHEMA)
    conn = sqlite3.connect(path)
    item = "INSERT INTO scenario_items VALUES ('SCN-002','0.1.0',?,'CHECK-001',?,'e')"
    task = "INSERT INTO agent_tasks (task_id,run_id,agent_id,role,phase,state,source_type,input_snapshot_digest) VALUES (?,'old-a',?,'r','REVIEW','FAILED','SIMULATED','d')"
    for stage in (3, 4):
        conn.execute(item, (stage, stage))
    for agent in ("NAEHOA", "UJUNGMUN"):
        conn.execute(task, (agent, agent))
    for sql, args in ((item, (9, 5)), (task, ("x", "OTHER"))):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql, args)
    conn.close()


@pytest.mark.parametrize("fault", ["second table fails", "trigger lost", "row lost", "broken reference"])
def test_T033_failure_part_way_leaves_the_database_as_it_was(tmp_path, monkeypatch, fault):
    path = v011_database(tmp_path)
    real = migration._rebuild

    def faulty(conn, table, definition):
        if fault == "second table fails" and table == "agent_tasks":
            raise sqlite3.OperationalError("disk I/O error")
        real(conn, table, definition)
        if fault == "trigger lost" and table == "agent_tasks":
            conn.execute("DROP TRIGGER agent_tasks_no_delete")
        elif fault == "row lost" and table == "scenario_items":
            conn.execute("DELETE FROM scenario_items")
    monkeypatch.setattr(migration, "_rebuild", faulty)
    if fault == "broken reference":
        conn = sqlite3.connect(path)
        conn.execute("INSERT INTO scenario_items VALUES ('SCN-GONE','0.1.0',1,'CHECK-001',1,'e')")
        conn.commit()
        conn.close()
    before = path.read_bytes()
    with pytest.raises(MigrationError):
        upgrade(path, SCHEMA)
    assert path.read_bytes() == before


def test_T033_a_level_the_database_refuses_is_an_error_not_a_silent_gap(tmp_path):
    """Regression: INSERT OR IGNORE also swallowed the CHECK violation, so the plan lost items."""
    targets, scenarios, repo = init_database(make_config(tmp_path / "c"), tmp_path / "r")
    scenarios.checks["CHECK-005"] = scenarios.checks["CHECK-005"].model_copy(update={"stage": 5})
    scenarios.scenarios = {("SCN-X", "1"): scenarios.get("SCN-002", "0.1.0").model_copy(update={"scenario_id": "SCN-X", "version": "1"})}
    with pytest.raises(sqlite3.IntegrityError):
        repo.initialize(targets, scenarios)
    assert repo.scenario_plan("SCN-X", "1") == []


def test_T033_one_version_cannot_mean_two_plans(tmp_path):
    config = make_config(tmp_path / "c")
    init_database(config, tmp_path / "r")
    edit_json(config / "scenarios.json", lambda d: d["scenarios"][1]["check_ids"].pop())
    with pytest.raises(MigrationError, match="버전을 올려야"):
        init_database(config, tmp_path / "r")


# -- T-034 manual-check requests ------------------------------------------------
def submit_with(h, run, agent, phase, change, status=201, limitations=()):
    env = envelope(role_input(h, run, agent, phase))
    change(env["output"]["payload"])
    env["output"]["limitations"] = list(limitations)
    return submit(h, run, env, status)


def test_T034_request_is_shown_and_does_not_hold(h):
    run = h.run("LAB-CONTROL-A")["run_id"]
    review_all(h, run, STEPS[:1])
    submit_with(h, run, "BAEGU", "INITIAL", lambda p: p.update(manual_review_required=True), limitations=["헤더 값을 직접 볼 것"])
    submit_with(h, run, "MAEKCHEOLJANG", "REVIEW", lambda p: p.update(review_required=True))
    review_all(h, run, STEPS[3:6])
    told = role_input(h, run, "GOKSAJEONG", "REPORT")["review_material"]
    assert told["manual_review_requests"] == [
        {"agent_id": "BAEGU", "phase": "INITIAL", "reasons": ["헤더 값을 직접 볼 것"]}, {"agent_id": "MAEKCHEOLJANG", "phase": "REVIEW", "reasons": []}]
    assert [a["manual_review_required"] for a in told["audits"]] == [True, False]
    review_all(h, run, STEPS[6:])
    r = h.get(f"/runs/{run}/report")
    asks = [i for i in r["open_items"] if i["effect"] == "REVIEW"]
    assert [(i["source"], i["kind"]) for i in asks] == [("배구", "최초 감찰"), ("맥철장", "결과 분석")] and "한계' 1건" in asks[0]["text"] and "남기지 않았습니다" in asks[1]["text"]
    assert r["role_limitations"][0]["limitations"] == ["헤더 값을 직접 볼 것"]
    assert len(asks) == len(r["open_items"]) and r["hold_reasons"] == [] and r["report_state"] == "AI_COMPLETE"
    assert r["status"]["conclusion"]["code"] == "REVIEWABLE" and "관리자 확인 요청이 2건" in r["status"]["conclusion"]["detail"]
    text = h.http.get(f"/api/v1/runs/{run}/export").text
    assert text.count("| 관리자 확인 요청 |") == 2 and "결론 보류" not in text
    entry = next(t for t in h.get("/reports/integrated")["targets"] if t["slot"] == "before")
    assert entry["open_items"] == r["open_items"]


def test_T034_the_auditors_reasons_reach_the_commander_and_the_reporter(h):
    run = h.run("LAB-CONTROL-A")["run_id"]
    review_all(h, run, STEPS[:4])
    asks = ["CHECK-002 관리자 확인 필요: 헤더 누락인지 값 불일치인지", "마스킹된 요약만 검토함"]
    submit_with(h, run, "BAEGU", "CROSS_REVIEW", lambda p: p.update(manual_review_required=True), limitations=asks)
    expected = [{"agent_id": "BAEGU", "phase": "CROSS_REVIEW", "reasons": asks}]
    assert role_input(h, run, "YANGGWANG", "DECIDE")["review_material"]["manual_review_requests"] == expected
    review_all(h, run, [("YANGGWANG", "DECIDE")])
    assert role_input(h, run, "GOKSAJEONG", "REPORT")["review_material"]["manual_review_requests"] == expected
    for agent, phase in (("BAEGU", "INITIAL"), ("MAEKCHEOLJANG", "REVIEW"), ("BAEGU", "CROSS_REVIEW")):
        assert "manual_review_requests" not in role_input(h, run, agent, phase)["review_material"]  # reviewers stay unaware of each other's requests


def test_T034_a_request_on_a_consistent_audit_must_say_what_to_check(h):
    run = h.run("LAB-CONTROL-A")["run_id"]
    review_all(h, run, STEPS[:1])
    ask = lambda p: p.update(manual_review_required=True)
    for empty in ((), (" ",)):
        assert any("limitations" in d for d in submit_with(h, run, "BAEGU", "INITIAL", ask, 422, empty)["error"]["details"])
    submit_with(h, run, "BAEGU", "INITIAL", ask, 201, ("직접 확인할 것",))


@pytest.mark.parametrize("status", ["UNVERIFIED", "DISPUTED"])
def test_T034_disagreement_still_holds_and_must_ask_for_a_check(h, status):
    run = h.run("LAB-CONTROL-A")["run_id"]
    review_all(h, run, STEPS[:4])
    env = envelope(role_input(h, run, "BAEGU", "CROSS_REVIEW"), consistency=status)
    env["output"]["payload"]["manual_review_required"] = False
    assert "manual_review_required" in json.dumps(submit(h, run, env, 422), ensure_ascii=False)
    review_all(h, run, CROSS_REVIEW={"consistency": status})
    r = h.get(f"/runs/{run}/report")
    assert r["status"]["conclusion"]["code"] == "HELD" and {i["effect"] for i in r["open_items"]} == {"HOLD", "REVIEW"}


def test_T034_auditor_can_tell_both_phases_saw_the_same_run(h):
    """Regression: stored audits asked for a manual check only because this was missing."""
    run = h.run("LAB-CONTROL-A")["run_id"]
    review_all(h, run, STEPS[:4])
    now = role_input(h, run, "BAEGU", "CROSS_REVIEW")
    initial = now["review_material"]["initial_audit"]
    assert (initial["run_id"], initial["input_snapshot_digest"]) == (run, now["input_snapshot_digest"])


def with_unknowns(h):
    run = h.run("LAB-CONTROL-A")["run_id"]
    review_all(h, run, STEPS[:2])
    submit_with(h, run, "MAEKCHEOLJANG", "REVIEW", lambda p: p["assessments"][1].update(unknowns=["누락인지 값 차이인지 알 수 없음"]))
    review_all(h, run, STEPS[3:5])
    return run


def test_T034_unknowns_cannot_be_dropped_by_the_commander_or_the_reporter(h):
    run = with_unknowns(h)
    refused = submit_with(h, run, "YANGGWANG", "DECIDE", lambda p: p.update(unverified_check_ids=[]), 422)
    assert any("unverified_check_ids" in d and "CHECK-002" in d for d in refused["error"]["details"])
    review_all(h, run, STEPS[5:6])
    refused = submit_with(h, run, "GOKSAJEONG", "REPORT", lambda p: p.update(unverified_items=[], caveats=["누락인지 값 차이인지 알 수 없음"]), 422)
    assert any("unverified_items" in d and "CHECK-002" in d for d in refused["error"]["details"])
    review_all(h, run, STEPS[6:])
    assert h.get(f"/runs/{run}/report")["status"]["conclusion"]["code"] == "REVIEWABLE"  # unknowns narrow, they do not hold


@pytest.mark.parametrize("reason,flagged", [("미검증 없음. 보고를 제안한다", True), ("미확인 사항은 없습니다", True), ("미검증 0건", True),
                                            ("미확인 사항 1건이 남아 있다", False), ("미검증 항목을 빠짐없이 적었다", False), ("미검증 10건", False)])
def test_T034_claim_that_nothing_is_unverified_is_contradicted_on_the_report(h, reason, flagged):
    run = with_unknowns(h)
    submit_with(h, run, "YANGGWANG", "DECIDE", lambda p: p.update(reason=reason))
    items = h.get(f"/runs/{run}/report")["open_items"]
    assert any(i["source"] == "프로그램" and i["effect"] == "REVIEW" and "1건" in i["text"] for i in items) is flagged


def test_T034_agent_files_state_the_rules():
    text = {n: (ROOT / f".claude/agents/{n}.md").read_text("utf-8") for n in ("baegu", "yanggwang", "goksajeong")}
    assert "true는 관리자 확인 요청이며 보류가 아니다" in text["baegu"] and "미검증 없음" in text["yanggwang"] and "unverified_items에 넣는다" in text["goksajeong"]


# -- T-035 catalog versions per scenario ----------------------------------------
def later_catalog(config):
    """What the next phases do: a new check and a new catalog version, nothing else."""
    def change(d):
        d["catalog_version"] = "0.4.0"
        d["checks"].append({**d["checks"][-1], "check_id": "CHECK-010", "recommendation_id": None})
    edit_json(config / "catalog.json", change)


def test_T035_new_checks_do_not_break_existing_runs(make, tmp_path, monkeypatch):
    config = make_config(tmp_path / "c")
    h = make(config=config)
    a = h.run("LAB-CONTROL-A")
    review_all(h, a["run_id"])
    before = h.get(f"/runs/{a['run_id']}/report")
    later_catalog(config)
    monkeypatch.setattr(registry, "APPROVED_CHECKS", registry.APPROVED_CHECKS | {"CHECK-010"})
    h = make(config=config)
    assert h.get("/scenarios")["catalog_version"] == "0.4.0" and h.get(f"/runs/{a['run_id']}/report") == before
    b = h.run("LAB-CONTROL-B", previous=a["run_id"])
    assert b["catalog_version"] == "0.1.0" and b["policy"]["criteria_hash"] == a["policy"]["criteria_hash"]
    c = h.get(f"/runs/{b['run_id']}/comparison")["comparison"]
    assert c["comparability"] == "COMPARABLE" and c["improvement_rate"] == 1
    plan = h.get("/targets")["targets"][1]["plans"]["SCN-002"]
    assert next(p for p in plan if p["check_id"] == "CHECK-010")["status"] == "OUT_OF_SCOPE"


@pytest.mark.parametrize("target,scenario,expected", [("LAB-JUICE", "SCN-001", "JUICE"), ("LAB-CONTROL-A", "SCN-002", "CONTROL"), ("LAB-CONTROL-B", "SCN-002", "CONTROL")])
def test_T035_criteria_hashes_are_those_of_v0_1_1(target, scenario, expected):
    """Runs stored by v0.1.1 carry these hashes. A change here makes them incomparable with new runs."""
    targets = registry.TargetRegistry(TargetFile.model_validate_json((ROOT / "config/target_profiles.example.json").read_text("utf-8")).targets)
    catalog = registry.ScenarioCatalog.load(ROOT / "config")
    assert policy_record(targets.get(target), catalog.get(scenario, "0.1.0"), catalog).criteria_hash == HASHES[expected]


def test_T035_runs_of_a_retired_scenario_version_stay_readable(make, tmp_path):
    config = make_config(tmp_path / "c")
    h = make(config=config)
    a = h.run("LAB-CONTROL-A")["run_id"]
    review_all(h, a, STEPS[:3])
    before = h.get(f"/runs/{a}/report")
    edit_json(config / "scenarios.json", lambda d: d["scenarios"][1].update(version="0.2.0"))
    h = make(config=config)
    assert h.get(f"/runs/{a}/report") == before and h.get("/runs")["runs"][0]["run_id"] == a and h.get("/reports/integrated")
    review_all(h, a)  # the review can also be finished
    assert h.get(f"/runs/{a}/report")["status"]["analysis"]["code"] == "COMPLETE"
    assert code(h.post("/approvals", {**h.scope("LAB-CONTROL-A"), "scenario_version": "0.2.0", "previous_run_id": a}, 403)) == "REVALIDATION_CONDITION_MISMATCH"


# -- T-036 scenarios are never mixed --------------------------------------------
@pytest.fixture
def two(make, tmp_path):
    config = make_config(tmp_path / "c")
    edit_json(config / "scenarios.json", lambda d: d["scenarios"].append({**d["scenarios"][1], "scenario_id": TEST_SCENARIO, "check_ids": ["CHECK-001", "CHECK-002"]}))
    h = make(config=config)

    def run(target, scenario, previous=None):
        scope = h.scope(target, scenario)
        ref = h.post("/approvals", {**scope, "previous_run_id": previous}, 201).json()["approval_reference"]
        return h.finish(h.post(f"/runs/{previous}/revalidate" if previous else "/runs", {**scope, "approval_reference": ref}, 202).json()["run_id"])["run_id"]
    return SimpleNamespace(h=h, run=run)


def picks(report):
    return {t["slot"]: t["run_id"] for t in report["selection"]["targets"]}


def test_T036_only_runs_of_the_selected_scenario_are_used(two):
    h = two.h
    a2 = two.run("LAB-CONTROL-A", "SCN-002")
    b2 = two.run("LAB-CONTROL-B", "SCN-002", a2)
    at = two.run("LAB-CONTROL-A", TEST_SCENARIO)
    bt = two.run("LAB-CONTROL-B", TEST_SCENARIO, at)
    j = two.run("LAB-JUICE", "SCN-001")
    default, other = h.get("/reports/integrated"), h.get(f"/reports/integrated?scenario={TEST_SCENARIO}")
    assert picks(default) == {"before": a2, "after": b2, "juice": j} and picks(other) == {"before": at, "after": bt, "juice": j}
    for r, scenario, checks in ((default, "SCN-002", 5), (other, TEST_SCENARIO, 2)):
        assert r["selection"]["scenario_id"] == scenario and len(r["comparison"]["result"]["items"]) == checks
        assert {t["run"]["scenario_id"] for t in r["targets"]} == {scenario, "SCN-001"}
        assert any("다른 시나리오로 완료된 실행이 1건" in n for n in r["selection"]["targets"][0]["notes"])
        assert not any("더 최근에" in n for t in r["selection"]["targets"] for n in t["notes"])
    assert [s["scenario_id"] for s in default["selection"]["scenarios"]] == ["SCN-002", "SCN-003", "SCN-004", "SCN-ALL", TEST_SCENARIO]
    text = h.http.get(f"/api/v1/reports/integrated/export?scenario={TEST_SCENARIO}").text
    assert at in text and a2 not in text


def test_T036_a_missing_scenario_is_empty_and_a_foreign_run_is_refused(two):
    h = two.h
    at = two.run("LAB-CONTROL-A", TEST_SCENARIO)
    assert picks(h.get("/reports/integrated"))["before"] is None  # not filled with the other scenario's run
    assert h.get(f"/reports/integrated?before={at}", 409)["error"]["error_code"] == "SCENARIO_MISMATCH"
    for scenario in ("SCN-001", "SCN-005", "x"):
        assert h.get(f"/reports/integrated?scenario={scenario}", 403)["error"]["error_code"] == "SCENARIO_NOT_SUPPORTED"


def test_T036_revalidation_cannot_cross_scenarios(two):
    a2 = two.run("LAB-CONTROL-A", "SCN-002")
    r = two.h.post("/approvals", {**two.h.scope("LAB-CONTROL-B", TEST_SCENARIO), "previous_run_id": a2}, 403)
    assert code(r) == "REVALIDATION_CONDITION_MISMATCH"
