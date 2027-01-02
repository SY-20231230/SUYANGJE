import pytest

from suyangje import __version__
from suyangje.domain.enums import Verdict as V
from suyangje.policy.fingerprint import ENGINE_VERSION, SAME_RULES
from suyangje.reporting.metrics import compare, summarize
from suyangje.validation import evaluator as ev
from suyangje.validation.evaluator import Observation
from suyangje.validation.sanitizer import MAX_TEXT, contains_secret, sanitize

from .test_policy import A

P = A.policies


def obs(status=200, body="{}", **headers):
    return Observation(status, {k.replace("_", "-"): v for k, v in headers.items()}, body)


@pytest.mark.parametrize("o,expected", [(obs(body='{"configuration_version":"control-a-0.1.0"}'), V.PASS), (obs(body='{"configuration_version":"other"}'), V.ERROR),
                                        (obs(500), V.ERROR), (obs(302), V.ERROR), (obs(body="not json"), V.ERROR)])
def test_service(o, expected):
    assert ev.evaluate_service(P.service, A.configuration_version, o).verdict is expected


@pytest.mark.parametrize("o,expected", [(obs(x_content_type_options="nosniff", referrer_policy="no-referrer"), V.PASS), (obs(x_content_type_options="nosniff"), V.FINDING),
                                        (obs(), V.FINDING), (obs(503), V.INCONCLUSIVE), (obs(301), V.ERROR)])
def test_headers(o, expected):
    assert ev.evaluate_headers(P.headers, o).verdict is expected


@pytest.mark.parametrize("o,expected", [(obs(400), V.PASS), (obs(400, P.diagnostics.marker), V.FINDING), (obs(200), V.INCONCLUSIVE)])
def test_diagnostics(o, expected):
    assert ev.evaluate_diagnostics(P.diagnostics, o).verdict is expected


@pytest.mark.parametrize("seen,expected", [(["ACCEPT", "ACCEPT", "REJECT", "REJECT"], V.PASS), (["ACCEPT"] * 4, V.FINDING), (["ACCEPT", "ACCEPT", "UNKNOWN", "REJECT"], V.INCONCLUSIVE),
                                           (["ACCEPT", "UNKNOWN", "ACCEPT", "REJECT"], V.FINDING)])
def test_inputs(seen, expected):
    assert ev.evaluate_inputs(P.inputs, list(zip(P.inputs.cases, seen, strict=True))).verdict is expected


@pytest.mark.parametrize("o,expected", [(obs(401), V.PASS), (obs(200, P.access.marker), V.FINDING), (obs(401, P.access.marker), V.FINDING), (obs(200), V.INCONCLUSIVE), (obs(403), V.INCONCLUSIVE)])
def test_access_is_not_judged_by_status_alone(o, expected):
    assert ev.evaluate_access(P.access, o).verdict is expected


def test_rates_are_none_without_a_denominator():
    assert summarize(3, {})["pass_rate"] is None
    assert summarize(0, {})["completion_rate"] is None
    s = summarize(5, {"PASS": 1, "FINDING": 3, "ERROR": 1})
    assert s["completion_rate"] == 0.8 and s["pass_rate"] == 0.25


POLICY = {"criteria_hash": "sha256:a", "engine_version": "1", "policy_snapshot": {"checks": {"CHECK-002": {"path": "/"}}}}


def _run(**kw):
    return {"run_id": "r", "target_id": "LAB-CONTROL-A", "scenario_id": "SCN-002", "scenario_version": "0.1.0", "catalog_version": "0.1.0", "configuration_version": "a", **kw}


@pytest.mark.parametrize("after,change", [("PASS", "IMPROVED"), ("FINDING", "UNRESOLVED"), ("ERROR", "NOT_CONFIRMED"), ("SKIPPED", "NOT_CONFIRMED"), ("INCONCLUSIVE", "NOT_CONFIRMED")])
def test_only_finding_to_pass_counts_as_improved(after, change):
    c = compare(_run(), [{"check_id": "CHECK-002", "verdict": "FINDING"}], _run(target_id="LAB-CONTROL-B"), [{"check_id": "CHECK-002", "verdict": after}], POLICY, POLICY)
    assert c["comparable"] and c["items"][0]["change"] == change
    assert c["improvement_rate"] == (1.0 if after == "PASS" else 0.0)


@pytest.mark.parametrize("before,after,state,words", [
    (None, POLICY, "LIMITED", "이전 실행에 정책 이력이"), (POLICY, None, "LIMITED", "현재 실행에 정책 이력이"), (None, None, "LIMITED", "이전 및 현재"),
    (POLICY, {**POLICY, "engine_version": "2"}, "LIMITED", "엔진"), ({**POLICY, "engine_version": "0.1.1"}, {**POLICY, "engine_version": "9.9.9"}, "LIMITED", "엔진"),
    (POLICY, {**POLICY, "criteria_hash": "sha256:b", "policy_snapshot": {"checks": {"CHECK-002": {"path": "/x"}}}}, "NOT_COMPARABLE", "보안 헤더 검증")])
def test_no_improvement_is_confirmed_without_proof_of_the_same_policy(before, after, state, words):
    c = compare(_run(), [{"check_id": "CHECK-002", "verdict": "FINDING"}], _run(target_id="LAB-CONTROL-B"), [{"check_id": "CHECK-002", "verdict": "PASS"}], before, after)
    assert (c["comparability"], c["comparable"], c["improvement_rate"], c["confirmed_improvements"]) == (state, False, None, []) and words in c["reason"]
    assert c["items"][0]["previous_verdict"] == "FINDING" and "개선 확인" not in c["items"][0]["change_label"]
    assert ("참고" in c["items"][0]["change_label"]) == (state == "LIMITED")


@pytest.mark.parametrize("earlier", ["0.1.1", "0.2.0"])
def test_runs_judged_by_earlier_releases_stay_comparable(earlier):
    """Later releases added checks and a scenario without touching the existing rules, so older runs keep their comparison."""
    old, new = {**POLICY, "engine_version": earlier}, {**POLICY, "engine_version": ENGINE_VERSION}
    c = compare(_run(), [{"check_id": "CHECK-002", "verdict": "FINDING"}], _run(target_id="LAB-CONTROL-B"), [{"check_id": "CHECK-002", "verdict": "PASS"}], old, new)
    assert ENGINE_VERSION == __version__ == "0.2.1" and ENGINE_VERSION in SAME_RULES
    assert (c["comparability"], c["improvement_rate"]) == ("COMPARABLE", 1.0)


def test_service_pass_says_what_was_checked():
    checked = ev.evaluate_service(P.service, A.configuration_version, obs(body='{"configuration_version":"control-a-0.1.0"}'))
    status_only = ev.evaluate_service(P.service.model_copy(update={"verify_configuration": False}), "x", obs())
    assert checked.verdict is status_only.verdict is V.PASS
    assert "일치함" in checked.reason and "확인하지 않음" in status_only.reason and "등록 구성 일치" not in status_only.evidence


def test_T012_different_catalog_version_is_not_comparable():
    c = compare(_run(), [{"check_id": "CHECK-002", "verdict": "FINDING"}], _run(catalog_version="0.2.0"), [{"check_id": "CHECK-002", "verdict": "PASS"}])
    assert not c["comparable"] and "카탈로그" in c["reason"] and c["improvement_rate"] is None and c["confirmed_improvements"] == []


@pytest.mark.parametrize("text", ["password=hunter2x", "Authorization: Bearer abcdef123456", "Cookie: sid=1234", "eyJhbGciOiJI.eyJzdWIiOiIx.abc", "AKIAABCDEFGHIJKLMNOP", "문의 someone@example.com", "SYNTHETIC-SECRET-01"])
def test_sanitizer_masks_secret_shapes(text):
    assert contains_secret(text)
    assert not contains_secret(sanitize(text)) and "[MASKED]" in sanitize(text)


def test_sanitizer_bounds_length_and_keeps_plain_text():
    assert len(sanitize("가" * 5000)) == MAX_TEXT
    assert sanitize("HEADER-01 충족 아니오") == "HEADER-01 충족 아니오"
