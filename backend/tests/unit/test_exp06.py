"""T-026: both arms get the same snapshot, and scoring cannot reward a missing answer."""

import copy
import json
import sys

import pytest

from suyangje.main import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import exp06  # noqa: E402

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
