"""ValidationEngine: runs approved checks one by one under hard limits."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from ..domain.catalog import CheckDef, TargetProfile
from ..domain.enums import RunState, Verdict
from ..policy.limits import LIMITS, Limits
from ..policy.scope import ScopedTransport, ScopeViolation
from . import evaluator as ev
from .evaluator import Observation, Outcome

TransportFactory = Callable[[], httpx.AsyncBaseTransport]


def default_transport() -> httpx.AsyncBaseTransport:
    return httpx.AsyncHTTPTransport(retries=0, trust_env=False)


class RunStopped(Exception):
    """No further request may start."""

    def __init__(self, state: RunState, reason: str):
        super().__init__(reason)
        self.state = state
        self.reason = reason


class RequestFailed(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class RequestGate:
    """Every request passes here. Checks cancel, time and count before each send."""

    def __init__(self, profile: TargetProfile, transport: httpx.AsyncBaseTransport, limits: Limits = LIMITS):
        self._profile = profile
        self._limits = limits
        self._client = httpx.AsyncClient(
            base_url=profile.base_url, transport=ScopedTransport(profile, transport), follow_redirects=False,
            trust_env=False, timeout=limits.request_timeout_s, headers={"User-Agent": "SUYANGJE/0.1 (local lab)"},
        )
        self._started = time.monotonic()
        self._cancelled = False
        self._inflight: asyncio.Task | None = None
        self.count = 0

    @property
    def elapsed_ms(self) -> int:
        return round((time.monotonic() - self._started) * 1000)

    def cancel(self) -> None:
        self._cancelled = True
        if self._inflight is not None:
            self._inflight.cancel()

    def check(self) -> None:
        if self._cancelled:
            raise RunStopped(RunState.CANCELLED, "USER_CANCELLED")
        if time.monotonic() - self._started >= self._limits.run_timeout_s:
            raise RunStopped(RunState.LIMIT_REACHED, "RUN_TIME_LIMIT")

    async def get(self, path: str, params: dict[str, str] | None = None) -> Observation:
        self.check()
        if self.count >= self._limits.max_requests:
            raise RunStopped(RunState.LIMIT_REACHED, "REQUEST_COUNT_LIMIT")
        self.count += 1
        remaining = self._limits.run_timeout_s - (time.monotonic() - self._started)
        self._inflight = asyncio.create_task(self._read(path, params))
        try:
            return await asyncio.wait_for(self._inflight, min(self._limits.request_timeout_s, remaining))
        except asyncio.CancelledError:
            if self._cancelled:
                raise RunStopped(RunState.CANCELLED, "USER_CANCELLED") from None
            raise
        except (TimeoutError, httpx.TimeoutException):
            self.check()
            if remaining <= self._limits.request_timeout_s:  # the run limit fired, possibly a clock tick early
                raise RunStopped(RunState.LIMIT_REACHED, "RUN_TIME_LIMIT") from None
            raise RequestFailed("REQUEST_TIMEOUT", "개별 요청 시간 한도를 초과함") from None
        except httpx.HTTPError:
            raise RequestFailed("CONNECTION_FAILED", "대상에 연결하거나 응답을 읽지 못함") from None
        finally:
            self._inflight = None

    async def _read(self, path: str, params: dict[str, str] | None) -> Observation:
        async with self._client.stream("GET", path, params=params) as response:
            body = b""
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > self._limits.max_body_bytes:
                    body = body[: self._limits.max_body_bytes]
                    break
            return Observation(response.status_code, {k.lower(): v for k, v in response.headers.items()}, body.decode("utf-8", "replace"))

    async def aclose(self) -> None:
        await self._client.aclose()


@dataclass(frozen=True)
class CheckResult:
    check: CheckDef
    outcome: Outcome
    duration_ms: int


def _not_applicable() -> Outcome:
    return Outcome(Verdict.SKIPPED, "점검하지 않음", "대상에 선언된 정책이 없어 적용하지 않음", "요청 미전송. 사유: POLICY_NOT_DECLARED")


async def _run_check(check_id: str, profile: TargetProfile, gate: RequestGate) -> Outcome:
    p = profile.policies
    if check_id == "CHECK-001":
        return ev.evaluate_service(p.service, profile.configuration_version, await gate.get(p.service.path))
    if check_id == "CHECK-002" and p.headers:
        return ev.evaluate_headers(p.headers, await gate.get(p.headers.path))
    if check_id == "CHECK-003" and p.diagnostics:
        return ev.evaluate_diagnostics(p.diagnostics, await gate.get(p.diagnostics.path))
    if check_id == "CHECK-004" and p.inputs:
        seen = [(c, ev.classify_input(await gate.get(p.inputs.path, {p.inputs.parameter: c.value}))) for c in p.inputs.cases]
        return ev.evaluate_inputs(p.inputs, seen)
    if check_id == "CHECK-005" and p.access:
        return ev.evaluate_access(p.access, await gate.get(p.access.path))
    if check_id == "CHECK-006" and (h := p.composite_headers):
        return ev.evaluate_composite_headers(h, await gate.get(h.path, {h.parameter: h.normal_value}), await gate.get(h.path, {h.parameter: h.error_value}))
    if check_id == "CHECK-007" and (a := p.composite_access):
        return ev.evaluate_composite_access(a, await gate.get(a.path), await gate.get(a.path, {a.parameter: a.error_value}))
    if check_id == "CHECK-008" and (r := p.repeat):
        return ev.evaluate_repeated(r, profile.configuration_version, [await gate.get(r.path) for _ in range(r.count)])
    if check_id == "CHECK-009" and (b := p.after_input):
        given = await gate.get(b.path, {b.parameter: b.value})
        return ev.evaluate_after_input(b, profile.configuration_version, given, await gate.get(b.status_path))
    return _not_applicable()


async def execute(checks: list[CheckDef], profile: TargetProfile, gate: RequestGate,
                  on_result: Callable[[CheckResult], None]) -> tuple[RunState, str | None]:
    """Run checks in order and report each result once. Returns the final state."""
    stopped: RunStopped | None = None
    for check in checks:
        started, sent_before = time.monotonic(), gate.count
        if stopped is None:
            try:
                gate.check()
                outcome = await _run_check(check.check_id, profile, gate)
            except RunStopped as stop:
                stopped = stop
            except RequestFailed as failure:
                outcome = Outcome(Verdict.ERROR, "응답을 받지 못함", failure.message, f"{failure.code}: 재시도 없음")
            except ScopeViolation:
                stopped = RunStopped(RunState.FAILED, "SCOPE_VIOLATION")
        if stopped is not None:
            if gate.count > sent_before:
                outcome = Outcome(Verdict.INCONCLUSIVE, "점검이 도중에 중단됨", f"실행이 중단되어 근거가 부족함 ({stopped.reason})", f"점검 미완료. 사유: {stopped.reason}")
            else:
                outcome = Outcome(Verdict.SKIPPED, "점검하지 않음", f"실행이 중단되어 점검하지 않음 ({stopped.reason})", f"요청 미전송. 사유: {stopped.reason}")
        on_result(CheckResult(check, outcome, round((time.monotonic() - started) * 1000)))
    return (stopped.state, stopped.reason) if stopped else (RunState.COMPLETED, None)
