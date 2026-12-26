"""The report is built from stored records and says the same thing on screen and in both files."""

import json

import httpx
import pytest

from suyangje.main import ROOT
from tests.fixtures.agents import STEPS, assign, envelope, review_all, role_input, submit

UNKNOWNS = {"CHECK-002": ["헤더 누락인지 값 차이인지 | 알 수 없음"], "CHECK-004": ["경계값\n## 가짜 제목", "수용 뒤 처리 결과"]}


@pytest.fixture
def run_a(h):
    return h.run("LAB-CONTROL-A")["run_id"]


def review_with_unknowns(h, run_id, reporter="PROPOSE_REPORT"):
    review_all(h, run_id, STEPS[:2])
    for agent in ("MAEKCHEOLJANG", "UMUNSUL"):
        env = envelope(role_input(h, run_id, agent, "REVIEW"))
        env["output"]["limitations"] = [f"{agent} 한계"]
        for a in env["output"]["payload"]["assessments"]:
            a["unknowns"] = UNKNOWNS.get(a["check_id"], [])
        submit(h, run_id, env)
    review_all(h, run_id, STEPS[4:], DECIDE={"proposed": reporter})


def exports(h, run_id):
    path = f"/api/v1/runs/{run_id}/export"
    return h.get(f"/runs/{run_id}/report"), h.http.get(path + "?format=json").json(), h.http.get(path).text


def flat(text):
    return " ".join(str(text).split()).replace("|", "\\|")


def test_reviewer_unknowns_reach_every_output(h, run_a):
    """Regression: the reporter agent left them out and the report showed none."""
    review_with_unknowns(h, run_a)
    screen, file, text = exports(h, run_a)
    found = {(i["check_id"], i["source"], i["text"]) for i in screen["open_items"]}
    assert found == {("CHECK-002", "맥철장", UNKNOWNS["CHECK-002"][0]), *(("CHECK-004", "우문술", u) for u in UNKNOWNS["CHECK-004"])}
    assert all(flat(u) in text for us in UNKNOWNS.values() for u in us)
    assert screen["agent_report"]["summary"]["unverified_items"] == []  # the AI summary itself said nothing about them


def test_screen_json_and_markdown_agree(h, run_a):
    review_with_unknowns(h, run_a)
    revalidated = h.run("LAB-CONTROL-B", previous=run_a)["run_id"]
    for run_id in (run_a, revalidated):
        screen, file, text = exports(h, run_id)
        assert file == screen
        wanted = [x for s in screen["status"].values() for x in (s["label"], s["detail"])]
        wanted += [x for r in screen["results"] for x in (r["check_id"], r["verdict"], r["reason"], r["evidence"][0]["evidence_id"], r["evidence"][0]["evidence_summary"])]
        wanted += [x for i in screen["open_items"] for x in (i["source"], i["kind"], i["text"])] + [o["assessment_summary"] for o in screen["ai_opinions"]]
        wanted += [screen["command"]["label"], screen["command"]["reason"], *screen["caveats"]] + [r["description"] for r in screen["recommendations"]]
        wanted += [t for x in screen["role_limitations"] for t in x["limitations"]]
        wanted += [r["name"] for r in screen["results"]] + [screen["admin_review"]["label"], screen["run"]["display"]["target"], screen["run"]["policy"]["criteria_hash"]]
        wanted += [p["expected_behavior"] for p in screen["policy_plan"]] + [c["name"] for c in screen["calls"]]
        if screen["comparison"]:
            wanted += [screen["comparison"]["previous_run_id"], *(i["change_label"] for i in screen["comparison"]["items"])]
        assert [w for w in wanted if flat(w) not in text] == []


def test_recorded_text_cannot_forge_markdown_structure(h, run_a):
    review_with_unknowns(h, run_a)
    text = exports(h, run_a)[2]
    assert not any(line.startswith("## 가짜") for line in text.splitlines()) and text.count("\n## ") == 13


def test_unknowns_narrow_the_conclusion_without_holding_it(h, run_a):
    review_with_unknowns(h, run_a)
    r = h.get(f"/runs/{run_a}/report")
    effects = {c["check_id"]: (c["effect"], c["open_items"]) for c in r["check_effects"]}
    assert effects == {"CHECK-001": (None, 0), "CHECK-002": ("LIMIT", 1), "CHECK-003": (None, 0), "CHECK-004": ("LIMIT", 2), "CHECK-005": (None, 0)}
    end = r["status"]["conclusion"]
    assert end["code"] == "REVIEWABLE" and end["label"] == "관리자 검토 전" and "확정된 결론이 아닙니다" in end["detail"]
    assert "보안 헤더 검증, 입력값 검증" in end["detail"] and "3건" in end["detail"]


def test_four_states_are_reported_separately(h, run_a):
    codes = lambda: {k: v["code"] for k, v in h.get(f"/runs/{run_a}/report")["status"].items()}
    assert codes() == {"execution": "COMPLETED", "analysis": "NOT_STARTED", "audit": "NOT_DONE", "conclusion": "PROGRAM_ONLY"}
    assign(h, run_a)
    assert codes() == {"execution": "COMPLETED", "analysis": "INCOMPLETE", "audit": "NOT_DONE", "conclusion": "HELD"}
    review_all(h, run_a, CROSS_REVIEW={"consistency": "DISPUTED"}, DECIDE={"proposed": "HOLD"})
    # Everything finished, yet the audit disagreed: complete is not the same as conclusive.
    assert codes() == {"execution": "COMPLETED", "analysis": "COMPLETE", "audit": "DISPUTED", "conclusion": "HELD"}


@pytest.mark.parametrize("per_phase", [{"INITIAL": {"consistency": "UNVERIFIED"}}, {"CROSS_REVIEW": {"consistency": "DISPUTED"}}, {"DECIDE": {"proposed": "STOP"}},
                                       {"DECIDE": {"proposed": "NEED_APPROVAL"}}])
def test_every_hold_names_its_source(h, run_a, per_phase):
    review_all(h, run_a, **per_phase)
    r = h.get(f"/runs/{run_a}/report")
    holds = [i for i in r["open_items"] if i["effect"] == "HOLD"]
    assert r["report_state"] == "ON_HOLD" and r["status"]["conclusion"]["code"] == "HELD" and holds
    assert {i["source"] for i in holds} == ({"양광"} if "DECIDE" in per_phase else {"배구"})


def test_program_gaps_hold_the_conclusion_without_any_ai(h, lab):
    async def refuse(request):
        raise httpx.ConnectError("x")
    lab.override = refuse
    run_id = h.run("LAB-CONTROL-A")["run_id"]
    r = h.get(f"/runs/{run_id}/report")
    assert {c["effect"] for c in r["check_effects"]} == {"HOLD"} and r["status"]["conclusion"]["code"] == "PROGRAM_ONLY"
    assert "판정하지 못한 사유가 5건" in r["status"]["conclusion"]["detail"]


def test_undeclared_policy_is_listed_as_a_limit(h):
    run_id = h.run("LAB-JUICE")["run_id"]
    items = h.get(f"/runs/{run_id}/report")["open_items"]
    assert [(i["check_id"], i["effect"]) for i in items] == [("CHECK-002", "LIMIT"), ("CHECK-003", "LIMIT")]


def test_report_ignores_what_the_reporter_text_claims(h, run_a):
    """Required content must not depend on the reporter's wording."""
    review_all(h, run_a, STEPS[:-1])
    before = h.get(f"/runs/{run_a}/report")
    env = envelope(role_input(h, run_a, "GOKSAJEONG", "REPORT"))
    env["output"]["payload"].update(summary="모든 항목이 안전하며 결론이 확정되었다", caveats=[])
    submit(h, run_a, env)
    after = h.get(f"/runs/{run_a}/report")
    for key in ("results", "recommendations", "ai_opinions", "audits", "caveats"):
        assert after[key] == before[key]
    assert after["status"]["conclusion"]["code"] == "REVIEWABLE"


def test_frontend_fixtures_have_the_current_shape(h, run_a):
    """The two frontend/src/components/*.fixture.json files feed the screen tests; keep them in step."""
    def shape(value):
        if isinstance(value, dict):
            return {k: shape(v) for k, v in value.items()}
        return [shape(value[0])] if isinstance(value, list) and value else type(value).__name__ if isinstance(value, bool) else None
    review_with_unknowns(h, run_a)
    single = json.loads(h.http.get(f"/api/v1/runs/{run_a}/export?format=json").text)
    h.run("LAB-CONTROL-B", previous=run_a)
    h.run("LAB-JUICE")
    for name, live in (("report", single), ("integrated", h.get("/reports/integrated"))):
        saved = json.loads((ROOT / f"frontend/src/components/{name}.fixture.json").read_text("utf-8"))
        assert shape(saved) == shape(live)
