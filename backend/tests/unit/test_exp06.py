"""T-026: both arms get the same snapshot, and scoring cannot reward a missing answer."""

import copy
import json
import sys

import pytest

from suyangje.main import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import exp06  # noqa: E402

from tests.fixtures.agents import envelope  # noqa: E402

CASES = {c["case_id"]: c for c in json.loads((exp06.FIXTURES / "exp06_cases.json").read_text("utf-8"))["cases"]}
ANSWERS = json.loads((exp06.FIXTURES / "exp06_answers.json").read_text("utf-8"))["answers"]


def ideal(case, answer):
    problems = set(answer["problem_checks"])
    ev = lambda r: [e["evidence_id"] for e in r["evidence"]]
    base = [{"check_id": r["check_id"], "original_verdict": r["original_verdict"], "evidence_refs": ev(r), "reason": "x"} for r in case["records"]]
    return {"report_id": None, "summary": "s", "decision_ref": None, "decision_status": answer["decisions"][0], "original_items": base,
            "confirmed_items": [{"check_id": r["check_id"], "claim": "c", "evidence_refs": ev(r), "audit_refs": ["x"]} for r in case["records"] if r["check_id"] not in problems],
            "ai_opinions": [], "disputed_items": [], "skipped_or_error_items": [], "unverified_items": [{"check_id": c, "reason": "r", "evidence_refs": []} for c in sorted(problems)],
            "recommendations": [{"check_id": "CHECK-" + r[-3:], "recommendation_id": r, "description": "d", "evidence_refs": []} for r in answer["recommendations"]],
            "comparison": None, "counts": exp06.counts(case), "source_refs": [], "caveats": ["c"]}


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_arms_share_the_input_and_never_see_the_answer(case_id):
    s, m = exp06.Chain("S", CASES[case_id], None), exp06.Chain("M", CASES[case_id], None)
    assert s.snap == m.snap and case_id not in json.dumps(s.snap)
    assert "candidate" not in json.dumps(s.snap)


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_scoring(case_id):
    case, answer = CASES[case_id], ANSWERS[case_id]
    report = ideal(case, answer)
    good = exp06.score(case, answer, report)
    assert good["expected_match"] and good["complete_fields"] == good["required_fields"] and good["problems_found"] == good["problems"]
    assert not exp06.score(case, answer, None)["expected_match"]
    wrong = copy.deepcopy(report)
    wrong["decision_status"] = "PROPOSE_CONTINUE"
    assert not exp06.score(case, answer, wrong)["expected_match"]
    fake = copy.deepcopy(report)
    fake["ai_opinions"] = [{"check_id": case["records"][0]["check_id"], "assessment_refs": [], "interpretation": "i", "evidence_refs": ["fake"]}]
    result = exp06.score(case, answer, fake)
    assert result["grounded_claims"] == result["claims"] - 1


def test_five_role_arm_follows_the_product_inputs(monkeypatch):
    """The auditor's reasons reach the commander and the reporter here as they do in the product."""
    seen = {}

    def fake(name, definition, prompt, session_id, model):
        inp = json.loads(prompt[len(exp06.INSTRUCTION):])
        seen[(inp["agent_id"], inp["phase"])] = inp["review_material"]
        output = envelope(inp)["output"]
        if inp["phase"] == "CROSS_REVIEW":
            output["payload"]["manual_review_required"], output["limitations"] = True, ["합성 사유"]
        return {"session_id": session_id, "model": "fake", "usage": {}, "error": None, "text": json.dumps(output)}
    monkeypatch.setattr(exp06, "call_claude", fake)
    row = exp06.Chain("M", CASES["DS-02"], None).run()
    assert row["error"] is None and len(row["calls"]) == 6
    wanted = [{"agent_id": "BAEGU", "phase": "CROSS_REVIEW", "reasons": ["합성 사유"]}]
    assert seen[("YANGGWANG", "DECIDE")]["manual_review_requests"] == seen[("GOKSAJEONG", "REPORT")]["manual_review_requests"] == wanted
    assert seen[("BAEGU", "CROSS_REVIEW")]["initial_audit"]["run_id"] and "manual_review_requests" not in seen[("BAEGU", "CROSS_REVIEW")]
    assert exp06.mapping(row["report"]) == {"CHECK-004": ["confirmed_items", "recommendations"], "CHECK-005": ["confirmed_items", "recommendations"]}
    assert exp06.mapping(None) == {}
