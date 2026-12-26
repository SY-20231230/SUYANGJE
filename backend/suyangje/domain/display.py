"""Names shown to people. Screens and exports use these; every record, API call and AI input keeps the internal ID."""

TARGETS = {"LAB-CONTROL-A": "보완 전", "LAB-CONTROL-B": "보완 후", "LAB-JUICE": "OWASP Juice Shop"}
SCENARIOS = {"SCN-001": "기본 보안 검증", "SCN-002": "확장 보안 검증"}
CHECKS = {
    "CHECK-001": "서비스 상태 확인", "CHECK-002": "보안 헤더 검증", "CHECK-003": "오류 응답 정보 노출 검증",
    "CHECK-004": "입력값 검증", "CHECK-005": "접근 제어 검증",
}
VERDICTS = {"PASS": "통과", "FINDING": "정책 위반", "INCONCLUSIVE": "미판정", "SKIPPED": "미실행", "ERROR": "오류"}
PLANS = {"RUN": "실행 예정", "UNDEFINED": "정책 미정의로 미실행 예정", "OUT_OF_SCOPE": "시나리오 범위 밖"}
AI_STATES = {"NOT_RUN": "AI 분석 미실행", "INCOMPLETE": "AI 분석 미완료", "COMPLETE": "AI 분석 완료", "COMPLETE_NOT_ACTUAL": "AI 분석 완료 (모의·수동 기록 포함)"}
CHANGES = {
    "IMPROVED": "개선 확인", "UNRESOLVED": "미해결", "NOT_CONFIRMED": "개선 미확인", "REGRESSED": "악화",
    "UNCHANGED": "변화 없음", "CHANGED": "변경됨", "NOT_COMPARABLE": "비교 불가",
}
# Without proof that both runs used the same policy, a change is only something that was seen.
REFERENCE_CHANGES = {
    "IMPROVED": "위반에서 통과로 바뀜 (참고)", "UNRESOLVED": "위반 유지 (참고)", "NOT_CONFIRMED": "위반 후 판정 없음 (참고)",
    "REGRESSED": "통과에서 위반으로 바뀜 (참고)", "UNCHANGED": "변화 없음 (참고)", "CHANGED": "변경됨 (참고)",
}
CONTROL_NOTE = "보완 전과 보완 후는 처음부터 다르게 구성한 두 통제 앱입니다. SUYANGJE가 자동으로 고친 결과가 아닙니다."

_FAILURES = (
    ("MODEL_", "Claude Code가 오류를 돌려줌"), ("CLI_EXIT_", "Claude Code가 비정상 종료됨"), ("NO_RESULT", "Claude Code가 결과를 남기지 않음"),
    ("CALL_TIMEOUT", "응답 시간 초과"), ("OUTPUT_", "출력 형식이 계약과 다름"), ("CONTRACT_REJECTED", "출력이 계약 검증을 통과하지 못함"),
    ("ISOLATION_NOT_CONFIRMED", "격리된 세션임을 확인하지 못함"),
)


def target_name(target_id: str) -> str:
    return TARGETS.get(target_id, target_id)


def scenario_name(scenario_id: str) -> str:
    return SCENARIOS.get(scenario_id, scenario_id)


def check_name(check_id: str | None) -> str:
    return "실행 전체" if check_id is None else CHECKS.get(check_id, check_id)


def failure_label(state: str, reason: str | None) -> str | None:
    """Words for a stored error code. The code itself is kept as recorded.

    v0.1.0 could store MODEL_SUCCESS for a failed call, so the label never follows the code's wording.
    """
    if reason is None:
        return None
    text = next((label for prefix, label in _FAILURES if reason.startswith(prefix)), "작업이 완료되지 않음")
    return f"실패: {text}" if state == "FAILED" else text
