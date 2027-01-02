"""T-014 and T-028 through the real review script. Only the `claude` process itself is replaced.

These tests cannot show that a model was really called. docs/TEST_RESULTS.md records the real calls.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest

from suyangje.domain.agents import workflow_for
from suyangje.main import ROOT
from tests.fixtures.agents import envelope
from tests.integration.test_command import LocalApi, review

CASES = [("SCN-001", "LAB-JUICE", {1}), ("SCN-002", "LAB-CONTROL-A", {1, 2}), ("SCN-003", "LAB-CONTROL-A", {1, 3}), ("SCN-004", "LAB-CONTROL-A", {1, 4}),
         ("SCN-ALL", "LAB-CONTROL-A", {1, 2, 3, 4})]
AGENT_FILES = sorted((ROOT / ".claude" / "agents").glob("*.md"))


class FakeCli:
    """Answers like `claude -p --output-format stream-json` and keeps what it was started with."""

    def __init__(self, fail_at=None, **init):
        self.calls, self.fail_at, self.init = [], fail_at, init

    def __call__(self, command, *, input, cwd, **_):
        option = lambda name: command[command.index(name) + 1]
        body = json.loads(input[len(review.INSTRUCTION):])
        step = (body["agent_id"], body["phase"])
        self.calls.append({"step": step, "command": command, "cwd": Path(cwd), "files": list(Path(cwd).iterdir()), "session": option("--session-id"),
                           "agents": json.loads(Path(option("--agents")).read_text("utf-8")), "input": body})
        start = {"type": "system", "subtype": "init", "session_id": option("--session-id"), "tools": [], "mcp_servers": [], "model": "fake-model",
                 "claude_code_version": "0.0.0", **self.init}
        output = {**envelope(body)["output"], "task_id": body["task_id"]}
        result = {"type": "result", "subtype": "success", "result": json.dumps(output), "usage": {"input_tokens": 11, "output_tokens": 7}, "duration_ms": 5}
        if step == self.fail_at:
            result = {"type": "result", "subtype": "error_during_execution", "is_error": True}
        return subprocess.CompletedProcess(command, 0, "\n".join(map(json.dumps, [start, result])), "")


@pytest.fixture
def call(h, monkeypatch):
    def start(run_id, **options):
        cli = FakeCli(**options)
        monkeypatch.setattr(review.shutil, "which", lambda _: "claude")
        monkeypatch.setattr(review.subprocess, "run", cli)
        monkeypatch.setattr(review, "RUNTIME", h.runtime)
        monkeypatch.setattr(review, "Api", lambda: LocalApi(h))
        code = review.run_review(type("Args", (), {"run_id": run_id, "confirm_send": True, "model": None}))
        return code, cli
    return start


def states(analysis):
    return {(a["agent_id"], s["phase"]): s["state"] for a in analysis["agents"] for s in a["steps"]}


@pytest.mark.parametrize("scenario,target,stages", CASES)
def test_T014_each_role_is_called_once_and_recorded(h, lab, call, scenario, target, stages):
    run_id = h.run(target, scenario=scenario)["run_id"]
    sent = len(lab.requests)
    code, cli = call(run_id)
    wanted = [(str(a), str(p)) for a, p in workflow_for(stages)]
    assert code == 0 and [c["step"] for c in cli.calls] == wanted
    assert all(list(c["agents"]) == [c["step"][0].lower()] for c in cli.calls)  # one role per session

    analysis = h.get(f"/runs/{run_id}/analysis")
    tasks = {(t["agent_id"], t["phase"]): t for t in analysis["tasks"]}
    assert len(analysis["tasks"]) == len(tasks) == len(wanted)
    assert len({t["invocation_ref"] for t in tasks.values()}) == len(wanted)
    for c in cli.calls:
        task, log = tasks[c["step"]], json.loads((h.runtime / "observations" / f"{c['session']}.json").read_text("utf-8"))
        assert (task["source_type"], task["state"], task["invocation_ref"], task["model_label"]) == ("ACTUAL", "COMPLETED", c["session"], "fake-model")
        assert task["usage"]["output_tokens"] == 7 and task["started_at"] and task["finished_at"]
        assert (log["agent_id"], log["phase"], log["task_id"], log["tools"]) == (*c["step"], task["task_id"], [])
    # Roles of the other levels stay visible as not applicable instead of looking called.
    assert {k for k, v in states(analysis).items() if v == "COMPLETED"} == set(wanted)
    assert set(states(analysis).values()) <= {"COMPLETED", "NOT_APPLICABLE"}
    assert len(lab.requests) == sent


@pytest.mark.parametrize("step", [("MAEKCHEOLJANG", "REVIEW"), ("YANGGWANG", "DECIDE"), ("GOKSAJEONG", "REPORT")])
def test_T014_failed_call_is_shown_and_only_it_is_repeated(h, call, step):
    run_id = h.run("LAB-CONTROL-A")["run_id"]
    code, _ = call(run_id, fail_at=step)
    analysis = h.get(f"/runs/{run_id}/analysis")
    failed = [t for t in analysis["tasks"] if t["state"] == "FAILED"]
    assert code == 1 and states(analysis)[step] == "FAILED" and h.get(f"/runs/{run_id}/report")["status"]["analysis"]["code"] != "COMPLETED"
    assert [(t["agent_id"], t["phase"], t["error_reason"]) for t in failed][0] == (*step, "MODEL_ERROR_DURING_EXECUTION")

    code, cli = call(run_id)
    repeated = [c["step"] for c in cli.calls]
    again = h.get(f"/runs/{run_id}/analysis")
    assert code == 0 and step in repeated and ("BAEGU", "INITIAL") not in repeated and ("YANGGWANG", "ASSIGN") not in repeated
    assert set(states(again).values()) <= {"COMPLETED", "NOT_APPLICABLE"}
    assert [t for t in again["tasks"] if t["task_id"] == failed[0]["task_id"]] == failed  # the failure stays on record


def test_T028_sessions_start_without_tools_outside_the_repository(h, call):
    _, cli = call(h.run("LAB-CONTROL-A")["run_id"])
    for c in cli.calls:
        command = c["command"]
        assert command[command.index("--tools") + 1] == "" and command[command.index("--permission-mode") + 1] == "dontAsk"
        assert {"--restricted", "--strict-mcp-config", "--no-session-persistence"} <= set(command)
        assert not [x for x in command if re.search(r"allow|skip-permissions|add-dir|mcp-config=|bypass|resume|continue", x.replace("--strict-mcp-config", ""), re.I)]
        assert c["files"] == [] and not c["cwd"].is_relative_to(ROOT) and not c["cwd"].is_relative_to(h.runtime)
        assert set(c["agents"][c["step"][0].lower()]) == {"description", "prompt"}  # the file's own tool list is not passed on
        text = json.dumps([c["input"], c["agents"]], ensure_ascii=False)
        assert h.token not in text and str(h.runtime) not in text and "suyangje.sqlite3" not in json.dumps(c["input"])
        assert not c["cwd"].exists()  # nothing is left behind


@pytest.mark.parametrize("init", [{"tools": ["Bash"]}, {"tools": ["Read"]}, {"tools": None}, {"mcp_servers": [{"name": "x", "status": "connected"}]}, {"mcp_servers": None}])
def test_T028_a_session_with_any_tool_is_not_accepted(h, call, init):
    """Isolation is read from what the session reports, not assumed from the command line."""
    run_id = h.run("LAB-CONTROL-A")["run_id"]
    code, cli = call(run_id, **init)
    analysis = h.get(f"/runs/{run_id}/analysis")
    assert code == 1 and len(cli.calls) == 1  # the first role already stops the review
    assert [(t["state"], t["error_reason"]) for t in analysis["tasks"]] == [("FAILED", "ISOLATION_NOT_CONFIRMED")]
    assert analysis["assessments"] == analysis["audits"] == analysis["decisions"] == []


@pytest.mark.parametrize("path", AGENT_FILES, ids=lambda p: p.stem)
def test_T028_role_files_grant_nothing_else(path):
    front = path.read_text("utf-8").split("---", 2)[1]
    keys = dict(re.findall(r"^(\w[\w-]*):\s*(.*)$", front, re.M))
    # dontAsk refuses anything not already allowed instead of asking for it.
    assert keys["tools"] == "Read" and keys["permissionMode"] == "dontAsk" and not {"mcpServers", "hooks", "skills", "memory"} & set(keys)
