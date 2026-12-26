"""The commander's assignment is a gate on later AI reviews, never a source of authority."""

import copy
import json
import sqlite3
import sys

import pytest

from suyangje.main import ROOT
from tests.fixtures.agents import STEPS, assign, envelope, review_all, role_input, submit

sys.path.insert(0, str(ROOT / "scripts"))
import review  # noqa: E402


@pytest.fixture
def run_a(h):
    return h.run("LAB-CONTROL-A")["run_id"]


def assignment(h, run_id):
    return envelope(role_input(h, run_id, "YANGGWANG", "ASSIGN"))


def test_later_roles_need_a_passed_assignment(h, run_a):
    passed = h.run("LAB-CONTROL-A")["run_id"]
    assign(h, passed)
    for agent, phase in STEPS[1:]:
        assert role_input(h, run_a, agent, phase, 409)["error"]["error_code"] == "ASSIGNMENT_REQUIRED"
    env = envelope(role_input(h, passed, "MAEKCHEOLJANG", "REVIEW"))
    assert submit(h, run_a, env, 409)["error"]["error_code"] == "ASSIGNMENT_REQUIRED"
    assert h.get(f"/runs/{run_a}/analysis")["tasks"] == []


@pytest.mark.parametrize("phase", ["LEVEL1_REVIEW", "SCOUT", "review", "", None])
def test_guessed_phase_names_are_refused(h, run_a, phase):
    """Regression: the first real assignments failed because the role invented phase names."""
    env = assignment(h, run_a)
    env["output"]["payload"]["assignments"][0]["phase"] = phase
    error = submit(h, run_a, env, 422)["error"]
    assert error["error_code"] == "PAYLOAD_INVALID" and error["details"] == ["assignments.0.phase: enum"]


@pytest.mark.parametrize("change,detail", [
    (lambda p: p.pop("blockers"), "blockers: missing"), (lambda p: p.update(assignments=None), "assignments: list_type"),
    (lambda p: p["assignments"][0].update(input_kind="ALL"), "assignments.0.input_kind: literal_error"),
    (lambda p: p["assignments"][0].update(command="run"), "assignments.0.command: extra_forbidden"),
    (lambda p: p["assignments"][0].update(check_ids=["ALL"]), "assignments.0.check_ids.0: string_pattern_mismatch"),
])
def test_malformed_assignment_payloads_are_refused(h, run_a, change, detail):
    env = assignment(h, run_a)
    change(env["output"]["payload"])
    error = submit(h, run_a, env, 422)["error"]
    assert error["error_code"] == "PAYLOAD_INVALID" and detail in error["details"]


@pytest.mark.parametrize("step", STEPS[1:5])
def test_analysis_and_audit_cannot_be_dropped(h, run_a, step):
    env = assignment(h, run_a)
    p = env["output"]["payload"]
    p["assignments"] = [a for a in p["assignments"] if (a["agent_id"], a["phase"]) != step]
    p["skipped_roles"] = [{"agent_id": step[0], "reason": "불필요"}]
    assert submit(h, run_a, env, 422)["error"]["error_code"] == "REFERENCE_INVALID"
    env["output"]["payload"] = assignment(h, run_a)["output"]["payload"]
    next(a for a in env["output"]["payload"]["assignments"] if (a["agent_id"], a["phase"]) == step)["check_ids"].pop()
    assert submit(h, run_a, env, 422)["error"]["error_code"] == "REFERENCE_INVALID"


def test_assignment_cannot_change_what_runs(h, lab, run_a):
    """Order and extra wording in a proposal change neither the procedure nor the lab."""
    sent = len(lab.requests)
    env = assignment(h, run_a)
    env["output"]["payload"]["assignments"].reverse()
    submit(h, run_a, env)
    command = h.get(f"/runs/{run_a}/analysis")["command"]
    assert command["state"] == "PASSED" and [(s["agent_id"], s["phase"]) for s in command["base_procedure"]] == STEPS[1:]
    assert len(lab.requests) == sent and len(h.get("/runs")["runs"]) == 1


@pytest.mark.parametrize("change", [{"blockers": ["승인 요약 불명확"]}, {"approval_required": True}])
def test_commander_asking_for_a_decision_stops_the_review(h, run_a, change):
    env = assignment(h, run_a)
    env["output"]["payload"].update(change, assignments=[])
    assert submit(h, run_a, env)["state"] == "HELD"
    role_input(h, run_a, "BAEGU", "INITIAL", 409)
    report = h.get(f"/runs/{run_a}/report")
    assert report["command"]["state"] == "STOPPED" and all(b in report["command"]["reason"] for b in change.get("blockers", []))
    assign(h, run_a)  # the administrator may ask again
    assert h.get(f"/runs/{run_a}/analysis")["command"]["state"] == "PASSED"


class LocalApi:
    def __init__(self, h):
        self.h = h

    def call(self, method, path, json=None):
        r = self.h.http.request(method, "/api/v1" + path, json=json)
        return r.status_code, r.json()

    def get(self, path):
        return self.h.get(path)


def fake_claude(replies, calls):
    """Stands in for one Claude Code session. No model is called."""
    def call(agent, definition, prompt, session_id, model):
        inp = json.loads(prompt[len(review.INSTRUCTION):])
        calls.append((inp["agent_id"], inp["phase"]))
        output = envelope(inp)["output"]
        output["task_id"] = inp["task_id"]
        replies(inp, output)
        return {"session_id": session_id, "tools": [], "mcp_servers": [], "model": "fake", "claude_code_version": "fake", "started_at": review.now(),
                "finished_at": review.now(), "usage": {}, "text": json.dumps(output), "error": None}
    return call


def test_review_script_stops_after_a_failed_assignment_and_can_resume(h, run_a, monkeypatch, capsys):
    calls, broken = [], [True]

    def reply(inp, output):
        if broken[0]:
            output["payload"]["assignments"][0]["phase"] = "LEVEL1_REVIEW"
    monkeypatch.setattr(review, "RUNTIME", h.runtime)
    monkeypatch.setattr(review, "Api", lambda: LocalApi(h))
    monkeypatch.setattr(review, "call_claude", fake_claude(reply, calls))
    args = type("Args", (), {"run_id": run_a, "confirm_send": True, "model": None})
    results = h.get(f"/runs/{run_a}/results")

    assert review.run_review(args) == 1 and calls == [("YANGGWANG", "ASSIGN")]
    assert "중단" in capsys.readouterr().out
    report = h.get(f"/runs/{run_a}/report")
    # The administrator still sees and exports the results, the cause and the stop.
    assert report["results"] == results["results"] and report["command"]["state"] == "STOPPED"
    assert report["status"]["execution"]["label"] == "검증 완료" and report["status"]["analysis"]["code"] == "STOPPED"
    assert report["status"]["conclusion"]["code"] == "HELD" and "assignments.0.phase: enum" in report["command"]["reason"]
    text = h.http.get(f"/api/v1/runs/{run_a}/export").text
    assert "assignments.0.phase: enum" in text and "업무 배정에서 중단" in text and "FINDING" in text

    broken[0] = False
    assert review.run_review(args) == 0 and calls[1:] == STEPS
    analysis = h.get(f"/runs/{run_a}/analysis")
    assert [t["state"] for t in analysis["tasks"]] == ["FAILED"] + ["COMPLETED"] * 7  # the failure stays on record
    assert analysis["command"]["state"] == "PASSED" and [a["state"] for a in analysis["command"]["attempts"]] == ["FAILED", "COMPLETED"]


def test_older_records_are_not_shown_as_gated(h, run_a):
    """Records made before the gate have no marker and must say so everywhere."""
    review_all(h, run_a)
    assert h.get(f"/runs/{run_a}/analysis")["command"]["state"] == "PASSED"
    conn = sqlite3.connect(h.runtime / "suyangje.sqlite3")
    rows = conn.execute("SELECT * FROM agent_tasks").fetchall()
    names = [d[1] for d in conn.execute("PRAGMA table_info(agent_tasks)")]
    old = h.run("LAB-CONTROL-A")["run_id"]
    for row in rows:
        r = dict(zip(names, copy.copy(row)))
        payload = json.loads(r["payload_json"])
        payload.pop("command_gate", None)
        r |= {"task_id": r["task_id"][::-1], "run_id": old, "payload_json": json.dumps(payload)}
        conn.execute(f"INSERT INTO agent_tasks ({','.join(names)}) VALUES ({','.join('?' * len(names))})", tuple(r.values()))
    conn.commit()
    conn.close()
    command = h.get(f"/runs/{old}/analysis")["command"]
    assert command["state"] == "LEGACY" and "반영되지 않았습니다" in command["reason"]
    assert "이전 절차" in h.http.get(f"/api/v1/runs/{old}/export").text
