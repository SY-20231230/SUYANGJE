"""Policy records, re-approval after a change, and databases made by v0.1.0."""

import json
import sqlite3

import pytest

from suyangje.main import ROOT
from suyangje.persistence import migration
from suyangje.persistence.migration import MigrationError, upgrade
from tests.conftest import make_config

SCHEMA = (ROOT / "backend/suyangje/persistence/schema.sql").read_text("utf-8")
OLD_SCHEMA = (ROOT / "backend/tests/fixtures/schema_v0_1_0.sql").read_text("utf-8")
CONFIG_TEXT = "사전 선언한 상태 코드로 응답하고 대상 구성이 등록 정보와 일치"


def db(h_or_path):
    return sqlite3.connect(getattr(h_or_path, "runtime", h_or_path) / "suyangje.sqlite3")


def code(response):
    return response.json()["error"]["error_code"]


def old_database(folder):
    """What v0.1.0 leaves behind: finished runs, results and one agent task, no policy record."""
    conn = db(folder)
    conn.executescript(OLD_SCHEMA)
    conn.execute("INSERT INTO recommendations VALUES ('REC-002','CHECK-002','FINDING','x','0.1.0')")
    for target, version in (("LAB-JUICE", "juice-shop-v20.5.0"), ("LAB-CONTROL-A", "control-a-0.1.0"), ("LAB-CONTROL-B", "control-b-0.1.0")):
        conn.execute("INSERT INTO test_targets VALUES (?,?,?,?,1)", (target, target, version, "s"))
    for scenario in ("SCN-001", "SCN-002"):
        conn.execute("INSERT INTO scenarios VALUES (?,'0.1.0',?,'0.1.0')", (scenario, scenario))
    for run, target, scenario, previous, verdict in (("old-j", "LAB-JUICE", "SCN-001", None, "SKIPPED"), ("old-a", "LAB-CONTROL-A", "SCN-002", None, "FINDING"),
                                                     ("old-b", "LAB-CONTROL-B", "SCN-002", "old-a", "PASS")):
        conn.execute("INSERT INTO validation_runs VALUES (?,?,'v',?,'0.1.0','0.1.0','RUNNING','범위',NULL,2,2,'2026-01-01T00:00:00.000Z',NULL,NULL,?,NULL)", (run, target, scenario, previous))
        for check, v, expected, seen in (("CHECK-001", "PASS", CONFIG_TEXT, "상태 코드 200 (기대 200)" + ("" if run == "old-j" else ", 등록 구성 일치 예")), ("CHECK-002", verdict, "e", "x")):
            conn.execute("INSERT INTO validation_results VALUES (?,?,?,1,?,?,'o','r',1,NULL)", (f"{run}-{check}", run, check, v, expected))
            conn.execute("INSERT INTO evidence VALUES (?,?,?,NULL,'2026-01-01T00:00:00.000Z')", (f"e-{run}-{check}", f"{run}-{check}", seen))
        conn.execute("UPDATE validation_runs SET state='COMPLETED', finished_at='2026-01-01T00:00:01.000Z', duration_ms=5 WHERE run_id=?", (run,))
    conn.execute("INSERT INTO agent_tasks (task_id,run_id,agent_id,role,phase,state,source_type,invocation_ref,input_snapshot_digest,error_reason)"
                 " VALUES ('t','old-a','YANGGWANG','COMMANDER','ASSIGN','FAILED','ACTUAL','call-1','d','MODEL_SUCCESS')")
    conn.commit()
    tables = migration._tables(conn)
    before = migration.contents(conn, tables)
    conn.close()
    return tables, before


def test_every_new_run_stores_what_it_was_judged_by(make, tmp_path):
    h = make(config=make_config(tmp_path / "c"))
    a = h.run("LAB-CONTROL-A")
    b = h.run("LAB-CONTROL-B", previous=a["run_id"])
    assert a["policy"]["recorded"] and a["policy"]["policy_version"] == a["policy"]["label"] == "lab-policy-3" and a["policy"]["engine_version"]
    assert a["policy"]["criteria_hash"] == b["policy"]["criteria_hash"] and a["policy"]["target_config_hash"] != b["policy"]["target_config_hash"]
    row = db(h).execute("SELECT policy_snapshot_json, expected_json FROM run_policy_records WHERE run_id=?", (a["run_id"],)).fetchone()
    assert set(json.loads(row[0])["checks"]) == {f"CHECK-00{n}" for n in range(1, 6)} and "SUYANGJE-LAB" not in row[0]
    stored = {e["check_id"]: e["expected_behavior"] for e in json.loads(row[1])}
    assert stored == {r["check_id"]: r["expected_behavior"] for r in h.get(f"/runs/{a['run_id']}/results")["results"]}


def test_missing_policy_version_is_stated_not_invented(make, tmp_path):
    h = make(config=make_config(tmp_path / "c", lambda t: t["LAB-JUICE"].pop("policy_version")))
    p = h.run("LAB-JUICE")["policy"]
    assert p["recorded"] and p["policy_version"] is None and p["label"] == "버전 미선언" and p["criteria_hash"].startswith("sha256:")


def edit_policy(folder):
    make_config(folder, lambda t: t["LAB-CONTROL-A"]["policies"]["CHECK-002"]["required_headers"].pop())


def test_policy_change_after_approval_needs_a_new_approval(make, lab, tmp_path):
    config = make_config(tmp_path / "c")
    h = make(config=config)
    scope = h.scope("LAB-CONTROL-A")
    ref = h.post("/approvals", scope, 201).json()["approval_reference"]
    edit_policy(config)
    assert code(h.post("/runs", {**scope, "approval_reference": ref}, 403)) == "POLICY_CHANGED"
    rejected = h.get("/runs")["runs"][0]
    assert (rejected["state"], rejected["stop_reason"], rejected["request_count"]) == ("REJECTED", "POLICY_CHANGED", 0)
    make_config(config)  # restoring the file does not revive the spent approval
    assert code(h.post("/runs", {**scope, "approval_reference": ref}, 403)) == "APPROVAL_INVALID"
    edit_policy(config)
    assert code(h.post("/approvals", scope, 403)) == "POLICY_CHANGED" and lab.requests == []
    assert make(config=config).run("LAB-CONTROL-A")["state"] == "COMPLETED"  # a restart loads and records the new policy


@pytest.mark.parametrize("name", ["target_profiles.json", "catalog.json", "scenarios.json"])
def test_unreadable_configuration_blocks_the_run(make, lab, tmp_path, name):
    config = make_config(tmp_path / "c")
    h = make(config=config)
    (config / name).write_text("{", "utf-8")
    assert code(h.post("/approvals", h.scope("LAB-CONTROL-A"), 403)) == "POLICY_CHANGED" and lab.requests == []


def test_policy_edited_during_a_run_does_not_change_that_run(make, lab, tmp_path):
    config = make_config(tmp_path / "c")
    h = make(config=config)

    async def edit_then_answer(request):
        edit_policy(config)
    lab.override = edit_then_answer
    run = h.run("LAB-CONTROL-A")
    evidence = h.get(f"/runs/{run['run_id']}/results")["results"][1]["evidence"][0]["evidence_summary"]
    assert run["state"] == "COMPLETED" and "HEADER-01" in evidence and "HEADER-02" in evidence


def test_runs_under_different_policies_are_not_compared(make, tmp_path):
    config = make_config(tmp_path / "c")
    first = make(config=config).run("LAB-CONTROL-A")["run_id"]
    edit_policy(config)
    h = make(config=config)
    c = h.get(f"/runs/{h.run('LAB-CONTROL-A', previous=first)['run_id']}/comparison")["comparison"]
    assert (c["comparability"], c["improvement_rate"], c["changed_policy_check_ids"]) == ("NOT_COMPARABLE", None, ["CHECK-002"])
    assert c["previous_policy"]["policy_version"] == c["current_policy"]["policy_version"]  # an unchanged label does not hide it


def test_old_database_is_backed_up_and_upgraded_without_touching_records(make, tmp_path):
    tables, before = old_database(tmp_path)
    h = make()
    conn = db(h)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == migration.SCHEMA_VERSION
    now = migration.contents(conn, tables)
    for table in ("validation_runs", "validation_results", "evidence", "agent_tasks"):
        assert now[table] == before[table]
    assert conn.execute("SELECT COUNT(*) FROM run_policy_records").fetchone()[0] == 0
    backups = list((tmp_path / "backups").iterdir())
    assert len(backups) == 1 and migration.contents(sqlite3.connect(backups[0]), tables) == before
    make()
    assert len(list((tmp_path / "backups").iterdir())) == 1  # only the first start upgrades


def test_old_runs_show_that_policy_history_is_missing(make, tmp_path):
    old_database(tmp_path)
    h = make()
    run = h.get("/runs/old-b")
    assert run["policy"] == {"recorded": False, "label": "정책 이력 미기록", "policy_version": None, "criteria_hash": None, "target_config_hash": None, "engine_version": None}
    c = h.get("/runs/old-b/comparison")["comparison"]
    assert c["comparability_label"] == "비교 근거 부족" and c["improvement_rate"] is None and c["items"][1]["change_label"] == "위반에서 통과로 바뀜 (참고)"
    text = h.http.get("/api/v1/runs/old-b/export").text
    assert "정책 이력 미기록" in text and "비교 근거 부족" in text and "개선 확인율: N/A" in text
    # A new run that re-validates an old one is still allowed, and still not proof of improvement.
    new = h.run("LAB-CONTROL-B", previous="old-a")["run_id"]
    assert h.get(f"/runs/{new}/comparison")["comparison"]["comparability"] == "LIMITED"


def test_old_status_only_pass_gets_a_note_and_keeps_its_text(make, tmp_path):
    old_database(tmp_path)
    h = make()
    juice, a = (h.get(f"/runs/{r}/results")["results"][0] for r in ("old-j", "old-a"))
    assert juice["expected_behavior"] == CONFIG_TEXT and "확인한 기록이 없습니다" in juice["note"] and a["note"] is None
    new = h.get(f"/runs/{h.run('LAB-JUICE')['run_id']}/results")["results"][0]
    assert new["note"] is None and "확인하지 않음" in new["expected_behavior"] and "확인하지 않음" in new["reason"]


def test_old_model_success_failure_is_never_shown_as_success(make, tmp_path):
    old_database(tmp_path)
    h = make()
    task = h.get("/runs/old-a/analysis")["tasks"][0]
    assert task["state"] == "FAILED" and task["error_reason"] == "MODEL_SUCCESS" and task["error_label"].startswith("실패")
    r = h.get("/runs/old-a/report")
    assert r["calls"][0]["error_label"].startswith("실패") and r["run"]["ai"]["code"] == "INCOMPLETE" and "실패" in r["command"]["reason"]


def test_policy_cannot_be_added_to_or_changed_on_a_finished_run(make, tmp_path):
    old_database(tmp_path)
    h = make()
    h.run("LAB-CONTROL-A")
    conn = db(h)
    for sql in ("INSERT INTO run_policy_records VALUES ('old-a',NULL,'c','t','{}','[]','1','x')", "UPDATE run_policy_records SET criteria_hash='x'", "DELETE FROM run_policy_records"):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)
        conn.rollback()
    conn.close()


@pytest.mark.parametrize("fault", ["bad schema", "changes a record", "bad backup", "newer database"])
def test_failed_upgrade_leaves_the_database_as_it_was(tmp_path, monkeypatch, fault):
    old_database(tmp_path)
    path, schema = tmp_path / "suyangje.sqlite3", SCHEMA
    if fault == "bad schema":
        schema += "\nCREATE TABLE broken (;"
    elif fault == "changes a record":
        schema += "\nUPDATE test_targets SET name='x';"
    elif fault == "bad backup":
        real = migration.contents
        monkeypatch.setattr(migration, "contents", lambda c, t: {} if "backups" in c.execute("PRAGMA database_list").fetchone()[2] else real(c, t))
    else:
        sqlite3.connect(path).execute("PRAGMA user_version = 99")
    before = path.read_bytes()
    with pytest.raises(MigrationError):
        upgrade(path, schema)
    assert path.read_bytes() == before
