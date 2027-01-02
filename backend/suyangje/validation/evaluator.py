"""VerdictEvaluator: pure functions from an observation to a verdict.

Response bodies are read here and dropped here. Only policy IDs, status codes and
booleans leave this module.
"""

import json
from dataclasses import dataclass

from ..domain.catalog import (
    AccessPolicy,
    AfterInputPolicy,
    CompositeAccessPolicy,
    CompositeHeaderPolicy,
    DiagnosticPolicy,
    HeaderPolicy,
    InputCase,
    InputPolicy,
    RepeatPolicy,
    ServicePolicy,
)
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


def evaluate_composite_headers(policy: CompositeHeaderPolicy, normal: Observation, error: Observation) -> Outcome:
    """Each response is judged only if it is the declared situation; a violation in either one counts."""
    if normal.is_redirect or error.is_redirect:
        return REDIRECT
    evidence, failed, missing = [], [], []
    for label, obs, expected in (("정상 조건", normal, policy.normal_status), ("오류 조건", error, policy.error_status)):
        met = {r.policy_id: obs.headers.get(r.name.lower(), "").strip().lower() == r.expected.lower() for r in policy.required_headers}
        evidence.append(f"{label} 상태 코드 {obs.status} (기대 {expected}), " + ", ".join(f"{r.policy_id} {r.name} 충족 {_yes(met[r.policy_id])}" for r in policy.required_headers))
        if obs.status != expected:
            missing.append(label)
        elif not all(met.values()):
            failed.append(f"{label} {', '.join(k for k, ok in met.items() if not ok)}")
    text = "; ".join(evidence)
    if failed:
        return Outcome(Verdict.FINDING, f"조건 2건 중 {len(failed)}건에서 헤더 정책 미충족", f"선언된 헤더 정책 미충족: {'; '.join(failed)}", text)
    if missing:
        return Outcome(Verdict.INCONCLUSIVE, "정해진 상황이 재현되지 않음", f"기대한 상태 코드가 아니어서 판단할 수 없음: {', '.join(missing)}", text)
    return Outcome(Verdict.PASS, "두 조건 모두 헤더 정책 충족", "정상 응답과 오류 응답이 선언된 헤더 정책을 모두 충족함", text)


def evaluate_composite_access(policy: CompositeAccessPolicy, plain: Observation, error: Observation) -> Outcome:
    if plain.is_redirect or error.is_redirect:
        return REDIRECT
    seen = (("기본 요청", plain), ("범위 밖 입력 요청", error))
    exposed = [label for label, obs in seen if policy.marker in obs.body]
    evidence = f"{policy.policy_id} " + "; ".join(
        f"{label} 상태 코드 {obs.status} (기대 {policy.denied_status}), {policy.marker_id} 노출 {_yes(label in exposed)}" for label, obs in seen)
    if exposed:
        return Outcome(Verdict.FINDING, f"조건 2건 중 {len(exposed)}건에서 보호 표식 노출", f"비인증 요청에 실험용 보호 표식이 반환됨: {', '.join(exposed)}", evidence)
    unclear = [label for label, obs in seen if obs.status != policy.denied_status]
    if unclear:
        return Outcome(Verdict.INCONCLUSIVE, "응답의 의미가 모호함", f"상태 코드만으로 접근 정책을 확정할 수 없음: {', '.join(unclear)}", evidence)
    return Outcome(Verdict.PASS, "두 조건 모두 비인증 요청 거부", "기본 요청과 범위 밖 입력 요청을 모두 거부했고 보호 표식이 노출되지 않음", evidence)


def _status_met(expected_status: int, configuration_version: str, obs: Observation) -> bool:
    return obs.status == expected_status and _json_object(obs.body).get("configuration_version") == configuration_version


def evaluate_repeated(policy: RepeatPolicy, configuration_version: str, seen: list[Observation]) -> Outcome:
    """Only a mix of expected and unexpected answers is a finding. All unexpected is a service problem, like CHECK-001."""
    if any(obs.is_redirect for obs in seen):
        return REDIRECT
    met = [_status_met(policy.expected_status, configuration_version, obs) for obs in seen]
    evidence = f"기대 상태 코드 {policy.expected_status}과 등록 구성. " + ", ".join(
        f"{n}회 상태 코드 {obs.status} 일치 {_yes(ok)}" for n, (obs, ok) in enumerate(zip(seen, met, strict=True), 1))
    wrong = [f"{n}회" for n, ok in enumerate(met, 1) if not ok]
    if len(wrong) == len(seen):
        return Outcome(Verdict.ERROR, "순차 응답이 모두 기대와 다름", "응답이 일관되게 기대와 달라 서비스 상태 문제로 봄. 일관성 위반으로 분류하지 않음", evidence)
    if wrong:
        return Outcome(Verdict.FINDING, f"순차 응답 {len(wrong)}/{len(seen)}건이 기대와 다름", f"같은 요청의 응답이 일관되지 않음: {', '.join(wrong)}", evidence)
    return Outcome(Verdict.PASS, f"순차 응답 {len(seen)}건 모두 기대와 일치", "같은 요청의 응답이 고정된 횟수 안에서 일관됨", evidence)


def evaluate_after_input(policy: AfterInputPolicy, configuration_version: str, given: Observation, after: Observation) -> Outcome:
    """Whether the input itself was judged correctly is CHECK-004's question; here it only has to have a clear meaning."""
    if given.is_redirect or after.is_redirect:
        return REDIRECT
    meaning, met = classify_input(given), _status_met(policy.expected_status, configuration_version, after)
    evidence = f"경계 입력 상태 코드 {given.status}, 처리 {meaning}; 이후 상태 확인 상태 코드 {after.status} (기대 {policy.expected_status}), 기대와 일치 {_yes(met)}"
    if not met:
        return Outcome(Verdict.FINDING, "경계 입력 이후 상태가 기대와 다름", "경계 입력을 보낸 뒤의 상태 응답이 기대와 다름. 입력이 원인인지는 이 기록만으로 확정하지 않음", evidence)
    if meaning == "UNKNOWN":
        return Outcome(Verdict.INCONCLUSIVE, "경계 입력 응답의 의미가 모호함", "경계 입력이 수용되었는지 거절되었는지 판별할 수 없음", evidence)
    return Outcome(Verdict.PASS, "경계 입력 이후 상태 유지", "경계 입력을 처리한 뒤에도 상태 응답이 기대와 일치함", evidence)
