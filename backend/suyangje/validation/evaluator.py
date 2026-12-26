"""VerdictEvaluator: pure functions from an observation to a verdict.

Response bodies are read here and dropped here. Only policy IDs, status codes and
booleans leave this module.
"""

import json
from dataclasses import dataclass

from ..domain.catalog import AccessPolicy, DiagnosticPolicy, HeaderPolicy, InputCase, InputPolicy, ServicePolicy
from ..domain.enums import Verdict


@dataclass(frozen=True)
class Observation:
    status: int
    headers: dict[str, str]  # lower-case names
    body: str

    @property
    def is_redirect(self) -> bool:
        return 300 <= self.status < 400


@dataclass(frozen=True)
class Outcome:
    verdict: Verdict
    observed: str
    reason: str
    evidence: str


REDIRECT = Outcome(Verdict.ERROR, "리다이렉트 응답 수신", "리다이렉트를 따라가지 않고 거절함", "REDIRECT_REFUSED: 후속 요청 없음")


def _json_object(body: str) -> dict:
    try:
        value = json.loads(body)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _yes(value: bool) -> str:
    return "예" if value else "아니오"


def evaluate_service(policy: ServicePolicy, configuration_version: str, obs: Observation) -> Outcome:
    if obs.is_redirect:
        return REDIRECT
    evidence = f"상태 코드 {obs.status} (기대 {policy.expected_status})"
    if obs.status != policy.expected_status:
        return Outcome(Verdict.ERROR, f"상태 코드 {obs.status}", "기대하지 않은 서비스 상태. 보안 취약점으로 분류하지 않음", evidence)
    if policy.verify_configuration:
        same = _json_object(obs.body).get("configuration_version") == configuration_version
        evidence += f", 등록 구성 일치 {_yes(same)}"
        if not same:
            return Outcome(Verdict.ERROR, "등록 구성과 다른 서비스", "대상 구성 버전을 확인할 수 없음", evidence)
        return Outcome(Verdict.PASS, f"상태 코드 {obs.status}, 등록 구성 확인", "기대한 상태 코드를 받았고 대상 구성이 등록 정보와 일치함", evidence)
    return Outcome(Verdict.PASS, f"상태 코드 {obs.status}", "기대한 상태 코드를 받음. 대상 구성의 일치 여부는 확인하지 않음", evidence)


def evaluate_headers(policy: HeaderPolicy, obs: Observation) -> Outcome:
    if obs.is_redirect:
        return REDIRECT
    if obs.status >= 500:
        return Outcome(Verdict.INCONCLUSIVE, f"상태 코드 {obs.status}", "서버 오류 응답으로는 헤더 정책을 판단할 수 없음", f"상태 코드 {obs.status}")
    met = {r.policy_id: obs.headers.get(r.name.lower(), "").strip().lower() == r.expected.lower() for r in policy.required_headers}
    evidence = ", ".join(f"{r.policy_id} {r.name} 충족 {_yes(met[r.policy_id])}" for r in policy.required_headers)
    failed = [k for k, ok in met.items() if not ok]
    if failed:
        return Outcome(Verdict.FINDING, f"헤더 정책 {len(failed)}/{len(met)}건 미충족", f"선언된 헤더 정책 미충족: {', '.join(failed)}", evidence)
    return Outcome(Verdict.PASS, f"헤더 정책 {len(met)}건 모두 충족", "선언된 헤더 정책을 모두 충족함", evidence)


def evaluate_diagnostics(policy: DiagnosticPolicy, obs: Observation) -> Outcome:
    if obs.is_redirect:
        return REDIRECT
    exposed = policy.marker in obs.body
    evidence = f"{policy.marker_id} 노출 {_yes(exposed)}, 상태 코드 {obs.status} (기대 {policy.expected_status})"
    if exposed:
        return Outcome(Verdict.FINDING, "실험용 진단 표식 노출", "오류 응답에 실험용 진단 표식이 포함됨", evidence)
    if obs.status != policy.expected_status:
        return Outcome(Verdict.INCONCLUSIVE, f"상태 코드 {obs.status}", "정해진 진단 상황이 재현되지 않아 판단할 수 없음", evidence)
    return Outcome(Verdict.PASS, "실험용 진단 표식 없음", "오류 응답에 실험용 진단 표식이 없음", evidence)


def classify_input(obs: Observation) -> str:
    accepted = _json_object(obs.body).get("accepted")
    if obs.status == 200 and accepted is True:
        return "ACCEPT"
    if obs.status in (400, 422) and accepted is False:
        return "REJECT"
    return "UNKNOWN"


def evaluate_inputs(policy: InputPolicy, observed: list[tuple[InputCase, str]]) -> Outcome:
    evidence = ", ".join(f"{c.case_id} 기대 {c.expected} 관측 {seen}" for c, seen in observed)
    wrong = [c.case_id for c, seen in observed if seen not in (c.expected, "UNKNOWN")]
    unknown = [c.case_id for c, seen in observed if seen == "UNKNOWN"]
    if wrong:
        return Outcome(Verdict.FINDING, f"입력 정책 {len(wrong)}/{len(policy.cases)}건 위반", f"문서화된 입력 규칙과 다른 동작: {', '.join(wrong)}", evidence)
    if unknown:
        return Outcome(Verdict.INCONCLUSIVE, "응답의 의미가 모호함", f"수용·거절을 판별할 수 없음: {', '.join(unknown)}", evidence)
    return Outcome(Verdict.PASS, f"입력 케이스 {len(observed)}건 모두 일치", "모든 고정 케이스가 기대 동작과 일치함", evidence)


def evaluate_access(policy: AccessPolicy, obs: Observation) -> Outcome:
    if obs.is_redirect:
        return REDIRECT
    exposed = policy.marker in obs.body
    evidence = f"{policy.policy_id} 상태 코드 {obs.status} (기대 {policy.denied_status}), {policy.marker_id} 노출 {_yes(exposed)}"
    if exposed:
        return Outcome(Verdict.FINDING, "비인증 요청에 보호 표식 노출", "비인증 요청에 실험용 보호 표식이 반환됨", evidence)
    if obs.status == policy.denied_status:
        return Outcome(Verdict.PASS, "비인증 요청 거부", "기대한 거부 동작이며 보호 표식이 노출되지 않음", evidence)
    return Outcome(Verdict.INCONCLUSIVE, f"상태 코드 {obs.status}", "상태 코드만으로 접근 정책을 확정할 수 없음", evidence)
