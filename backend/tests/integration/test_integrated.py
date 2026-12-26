"""Integrated report: which run is used for each target, and what is never mixed."""

import json
import sqlite3

import pytest

from tests.fixtures.agents import review_all


def build(h, status=200, **query):
    return h.get("/reports/integrated" + ("?" + "&".join(f"{k}={v}" for k, v in query.items()) if query else ""), status)


def picks(report):
    return {t["slot"]: (t["run_id"], t["rule"]) for t in report["selection"]["targets"]}


def target(report, slot):
    return next(t for t in report["targets"] if t["slot"] == slot)


@pytest.fixture
def actual(h):
    """Marks synthetic reviews as if observed, only to test selection. The API itself refuses this."""
    def review(run_id):
        review_all(h, run_id)
        conn = sqlite3.connect(h.runtime / "suyangje.sqlite3")
        conn.execute("DROP TRIGGER agent_tasks_no_update")
        conn.execute("UPDATE agent_tasks SET source_type='ACTUAL', invocation_ref=task_id WHERE run_id=?", (run_id,))
        conn.commit()
        conn.close()
    return review


def test_empty_history_has_nothing_to_export(h):
    r = build(h)
    assert all(t["run"] is None for t in r["targets"]) and r["comparison"]["result"] is None
    assert h.get("/reports/integrated/export", 409)["error"]["error_code"] == "REPORT_NOT_AVAILABLE"


def test_latest_uses_the_run_that_was_really_revalidated(h):
    a1 = h.run("LAB-CONTROL-A")["run_id"]
    b = h.run("LAB-CONTROL-B", previous=a1)["run_id"]
    a2 = h.run("LAB-CONTROL-A")["run_id"]
    j = h.run("LAB-JUICE")["run_id"]
    r = build(h)
    assert picks(r) == {"before": (a1, "LINKED"), "after": (b, "LATEST"), "juice": (j, "LATEST")}
    assert "더 최근에 완료된 실행이 있습니다." in r["selection"]["targets"][0]["notes"]
    c = r["comparison"]
    assert c["linked"] and c["result"]["comparability"] == "COMPARABLE" and c["result"]["improvement_rate"] == 1
    # The same results without the re-validation link are not compared.
    unlinked = build(h, before=a2)
    assert picks(unlinked)["before"] == (a2, "MANUAL")
    assert not unlinked["comparison"]["linked"] and unlinked["comparison"]["result"] is None and unlinked["comparison"]["relation_label"] == "재검증 관계 아님"


def test_analysed_run_is_a_separate_choice_and_never_lends_its_opinions(h, actual):
    old = h.run("LAB-CONTROL-A")["run_id"]
    actual(old)
    new = h.run("LAB-CONTROL-A")["run_id"]
    latest, analyzed = build(h), build(h, basis="analyzed")
    assert picks(latest)["before"] == (new, "LATEST") and picks(analyzed)["before"] == (old, "ANALYZED")
    entry = target(latest, "before")
    assert entry["run"]["ai"]["code"] == "NOT_RUN" and entry["agent_calls"]["total"] == 0 and entry["status"]["audit"]["code"] == "NOT_DONE"
    row = latest["selection"]["targets"][0]
    assert row["latest_run_id"] == new and row["latest_analyzed_run_id"] == old and any("여기에 표시하지 않습니다" in n for n in row["notes"])
    assert target(analyzed, "before")["agent_calls"] == {"completed": 7, "failed": 0, "held": 0, "actual": 7, "total": 7}
    assert target(analyzed, "after")["run"] is None  # no analysed run is not replaced by an unanalysed one


def test_simulated_reviews_do_not_count_as_real_analysis(h):
    run = h.run("LAB-CONTROL-A")["run_id"]
    review_all(h, run)
    assert h.get(f"/runs/{run}")["ai"]["code"] == "COMPLETE_NOT_ACTUAL"
    assert picks(build(h, basis="analyzed"))["before"] == (None, "NONE")


def test_only_finished_runs_of_the_right_target_can_be_chosen(h):
    a = h.run("LAB-CONTROL-A")["run_id"]
    build(h, 404, after=a)
    build(h, 404, juice="missing")
    h.post("/runs", {**h.scope("LAB-CONTROL-A"), "approval_reference": "APR-x"}, 403)
    rejected = h.get("/runs?target_id=LAB-CONTROL-A")["runs"][0]
    assert rejected["state"] == "REJECTED"
    build(h, 409, before=rejected["run_id"])
    assert picks(build(h))["before"][0] == a
    build(h, 422, basis="best")


def test_a_failed_latest_run_is_mentioned(h, monkeypatch):
    import suyangje.services.runs as runs

    async def broken(*_):
        raise RuntimeError
    done = h.run("LAB-CONTROL-A")["run_id"]
    with monkeypatch.context() as m:
        m.setattr(runs, "execute", broken)
        h.run("LAB-CONTROL-A")
    row = build(h)["selection"]["targets"][0]
    assert row["run_id"] == done and any("FAILED" in n for n in row["notes"])


def test_no_total_and_no_score_across_targets(h):
    for t in ("LAB-CONTROL-A", "LAB-CONTROL-B", "LAB-JUICE"):
        h.run(t)
    r = build(h)
    assert set(r) == {"selection", "targets", "comparison", "admin_review", "caveats"} and r["admin_review"]["label"] == "검토 기록 없음"
    assert target(r, "juice")["run"]["summary"]["skipped"] == 2
    assert not any(w in json.dumps(r, ensure_ascii=False) for w in ("안전 등급", "종합 점수"))


def test_integrated_entries_equal_the_individual_reports(h):
    a = h.run("LAB-CONTROL-A")["run_id"]
    review_all(h, a)
    b = h.run("LAB-CONTROL-B", previous=a)["run_id"]
    r = build(h)
    for slot, run in (("before", a), ("after", b)):
        one, entry = h.get(f"/runs/{run}/report"), target(r, slot)
        for key in ("run", "status", "open_items", "recommendations"):
            assert entry[key] == one[key]
        assert [(x["check_id"], x["verdict"], x["reason"]) for x in entry["results"]] == [(x["check_id"], x["verdict"], x["reason"]) for x in one["results"]]
    assert r["comparison"]["result"] == h.get(f"/runs/{b}/report")["comparison"]


def test_integrated_screen_json_and_markdown_agree(h):
    a = h.run("LAB-CONTROL-A")["run_id"]
    review_all(h, a, CROSS_REVIEW={"consistency": "DISPUTED"}, DECIDE={"proposed": "HOLD"})
    b = h.run("LAB-CONTROL-B", previous=a)["run_id"]
    h.run("LAB-JUICE")
    path = f"/api/v1/reports/integrated/export?before={a}&after={b}"
    screen, file, text = build(h, before=a, after=b), h.http.get(path + "&format=json").json(), h.http.get(path).text
    assert file == screen and picks(screen)["before"][1] == "LINKED"  # pinning the shown runs keeps the shown reason
    wanted = [screen["selection"]["rule"], screen["admin_review"]["label"], screen["comparison"]["relation_label"], *screen["caveats"]]
    for t in screen["targets"]:
        wanted += [t["label"], t["run"]["run_id"], t["run"]["policy"]["criteria_hash"], t["run"]["policy"]["label"], t["run"]["ai"]["label"], *(s["label"] for s in t["status"].values())]
        wanted += [x for r in t["results"] for x in (r["name"], r["verdict_label"], r["reason"], r["evidence"][0]["evidence_id"], r["evidence"][0]["evidence_summary"])]
        wanted += [i["text"] for i in t["open_items"]] + [x["description"] for x in t["recommendations"]]
    wanted += [i["change_label"] for i in screen["comparison"]["result"]["items"]]
    assert [w for w in wanted if " ".join(w.split()).replace("|", "\\|") not in text] == []


def test_reading_reports_sends_nothing_and_stores_nothing(h, lab):
    h.run("LAB-CONTROL-A")
    sent, before = len(lab.requests), h.db_text()
    for path in ("/reports/integrated", "/reports/integrated/export", "/reports/integrated/export?format=json"):
        assert h.http.get("/api/v1" + path).status_code == 200
    assert len(lab.requests) == sent and h.db_text() == before


# -- approval plan and AI guide -----------------------------------------------
def test_skipped_checks_are_announced_before_approval_and_match_the_run(h):
    listed = next(t for t in h.get("/targets")["targets"] if t["target_id"] == "LAB-JUICE")["plans"]["SCN-001"]
    approval = h.post("/approvals", h.scope("LAB-JUICE"), 201).json()
    assert approval["plan"] == listed
    planned = {p["check_id"]: p["status"] for p in listed if p["status"] != "OUT_OF_SCOPE"}
    done = h.verdicts(h.run("LAB-JUICE")["run_id"])
    assert {c for c, s in planned.items() if s == "UNDEFINED"} == {c for c, v in done.items() if v == "SKIPPED"} == {"CHECK-002", "CHECK-003"}


def test_guide_gives_the_exact_command_for_what_is_left(h, monkeypatch, capsys):
    from tests.integration.test_command import LocalApi, review
    run = h.run("LAB-JUICE")["run_id"]
    guide = h.get(f"/runs/{run}/analysis")["guide"]
    assert guide["command"] == rf'.\.venv\Scripts\python.exe scripts\review.py run "{run}" --confirm-send' and "\n" not in guide["command"]
    # The number of calls the screen announces is the number the script would make.
    monkeypatch.setattr(review, "Api", lambda: LocalApi(h))
    assert review.run_review(type("Args", (), {"run_id": run, "confirm_send": False, "model": None})) == 2
    assert guide["available"] and f"{guide['expected_calls']}회" in capsys.readouterr().out and guide["expected_calls"] == 6
    review_all(h, run, [s for s in (("YANGGWANG", "ASSIGN"), ("BAEGU", "INITIAL"))])
    assert h.get(f"/runs/{run}/analysis")["guide"]["expected_calls"] == 4
    other = h.run("LAB-CONTROL-A")["run_id"]
    review_all(h, other)
    assert h.get(f"/runs/{other}/analysis")["guide"] == {"available": False, "expected_calls": 0, "command": None, "steps": []}


def test_messages_name_a_command_that_exists(h):
    (h.runtime / "lab_isolation.json").unlink()
    message = h.post("/approvals", h.scope("LAB-CONTROL-A"), 403).json()["error"]["message"]
    assert r".\.venv\Scripts\python.exe scripts\lab.py verify" in message


@pytest.mark.parametrize("event,code", [({"is_error": True, "subtype": "success"}, "MODEL_ERROR_RESULT"), ({"subtype": "error_max_turns"}, "MODEL_ERROR_MAX_TURNS"), ({}, "MODEL_ERROR")])
def test_failure_codes_never_say_success(event, code):
    from tests.integration.test_command import review
    assert review.model_error(event) == code


@pytest.mark.parametrize("lines,returncode,code", [
    ([{"type": "result", "subtype": "success", "is_error": True, "result": "limit"}], 1, "MODEL_ERROR_RESULT"), ([], 0, "NO_RESULT"), ([], 3, "CLI_EXIT_3")])
def test_failed_call_is_recorded_as_failed_with_a_matching_code(h, monkeypatch, capsys, lines, returncode, code):
    """End to end with a fake process: script output, stored state, code and report agree."""
    import subprocess

    from tests.integration.test_command import LocalApi, review
    run = h.run("LAB-CONTROL-A")["run_id"]

    def fake_process(command, **_):
        session = command[command.index("--session-id") + 1]
        start = {"type": "system", "subtype": "init", "session_id": session, "tools": [], "mcp_servers": [], "model": "fake"}
        return subprocess.CompletedProcess(command, returncode, "\n".join(map(json.dumps, [start, *lines])), "")
    monkeypatch.setattr(review.shutil, "which", lambda _: "claude")
    monkeypatch.setattr(review.subprocess, "run", fake_process)
    monkeypatch.setattr(review, "RUNTIME", h.runtime)
    monkeypatch.setattr(review, "Api", lambda: LocalApi(h))
    assert review.run_review(type("Args", (), {"run_id": run, "confirm_send": True, "model": None})) == 1
    task = h.get(f"/runs/{run}/analysis")["tasks"][0]
    assert (task["state"], task["error_reason"]) == ("FAILED", code) and task["error_label"].startswith("실패") and "SUCCESS" not in capsys.readouterr().out
