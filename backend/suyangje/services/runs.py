"""RunService: approval, single worker, cancellation and re-validation links."""

import asyncio
import logging

from ..domain.catalog import Scenario, TargetProfile
from ..domain.enums import ACTIVE_STATES, RunState, Verdict
from ..domain.errors import Conflict, NotFound, PolicyRejected
from ..persistence.repository import Repository
from ..policy import scope
from ..policy.approvals import APPROVAL_TTL_S, ApprovalStore, ApprovedScope
from ..policy.isolation import IsolationGate
from ..policy.limits import LIMITS, Limits
from ..policy.registry import ScenarioCatalog, TargetRegistry
from ..validation.engine import CheckResult, RequestGate, TransportFactory, default_transport, execute
from ..validation.sanitizer import sanitize

log = logging.getLogger("suyangje.runs")


class RunService:
    def __init__(self, repo: Repository, targets: TargetRegistry, scenarios: ScenarioCatalog, isolation: IsolationGate,
                 transport_factory: TransportFactory = default_transport, limits: Limits = LIMITS):
        self._repo = repo
        self._targets = targets
        self._scenarios = scenarios
        self._isolation = isolation
        self._transport_factory = transport_factory
        self._limits = limits
        self._approvals = ApprovalStore()
        self._active: tuple[str, RequestGate, asyncio.Task] | None = None
        self._starting = False

    def _scope(self, target_id: str, scenario_id: str, version: str, previous_run_id: str | None) -> tuple[TargetProfile, Scenario, ApprovedScope]:
        profile = self._targets.get(target_id)
        scenario = self._scenarios.get(scenario_id, version)
        scope.assert_combination(profile, scenario)
        if previous_run_id is not None:
            previous = self._repo.get_run(previous_run_id)
            if previous is None:
                raise NotFound("RUN_NOT_FOUND", "이전 실행을 찾을 수 없습니다.")
            if previous["state"] in ACTIVE_STATES or previous["state"] == RunState.REJECTED:
                raise Conflict("PREVIOUS_RUN_NOT_FINISHED", "종료된 실행만 재검증할 수 있습니다.")
            scope.assert_revalidation(previous["target_id"], target_id)
            if (previous["scenario_id"], previous["scenario_version"], previous["catalog_version"]) != (scenario_id, version, self._scenarios.version):
                raise PolicyRejected("REVALIDATION_CONDITION_MISMATCH", "이전 실행과 시나리오 또는 카탈로그 버전이 다릅니다.")
        return profile, scenario, ApprovedScope(target_id, profile.configuration_version, scenario_id, version, self._scenarios.version, previous_run_id)

    @staticmethod
    def _summary(profile: TargetProfile, scenario: Scenario) -> str:
        return f"{profile.target_id} ({profile.configuration_version}) / {scenario.scenario_id} v{scenario.version} / {', '.join(scenario.check_ids)}"

    def issue_approval(self, target_id: str, scenario_id: str, version: str, previous_run_id: str | None) -> dict:
        profile, scenario, approved = self._scope(target_id, scenario_id, version, previous_run_id)
        fingerprint = self._isolation.require(target_id)
        return {
            "approval_reference": self._approvals.issue(approved, fingerprint),
            "expires_in_s": APPROVAL_TTL_S,
            "scope_summary": self._summary(profile, scenario),
            "target_id": target_id,
            "configuration_version": profile.configuration_version,
            "scenario_id": scenario_id,
            "scenario_version": version,
            "catalog_version": self._scenarios.version,
            "previous_run_id": previous_run_id,
            "checks": [
                {"check_id": c.check_id, "name": c.name, "stage": c.stage, "expected_behavior": c.expected_behavior}
                for c in map(self._scenarios.check, scenario.check_ids)
            ],
            "limits": self._limits.public(),
        }

    async def start(self, target_id: str, scenario_id: str, version: str, approval_reference: str, previous_run_id: str | None = None) -> str:
        profile, scenario, approved = self._scope(target_id, scenario_id, version, previous_run_id)
        if self._active is not None or self._starting:
            raise Conflict("RUN_IN_PROGRESS", "다른 검증이 실행 중입니다. 동시 실행은 1건으로 제한됩니다.")
        common = dict(
            target_id=target_id, configuration_version=profile.configuration_version, scenario_id=scenario_id, scenario_version=version,
            catalog_version=self._scenarios.version, scope_summary=self._summary(profile, scenario),
            planned_count=len(scenario.check_ids), previous_run_id=previous_run_id,
        )
        self._starting = True  # the lab check below yields, so hold the single run slot
        try:
            approved_lab = self._approvals.consume(approval_reference, approved)
            if await asyncio.to_thread(self._isolation.require, target_id) != approved_lab:
                raise PolicyRejected("LAB_CHANGED", "승인한 뒤 랩 구성이 바뀌어 승인이 무효가 되었습니다. 범위를 다시 확인하고 승인하세요. 요청을 전송하지 않았습니다.")
        except PolicyRejected as rejected:
            self._repo.create_run(**common, approval_reference=None, rejected_reason=rejected.error_code)
            raise
        finally:
            self._starting = False
        run_id = self._repo.create_run(**common, approval_reference=approval_reference)
        gate = RequestGate(profile, self._transport_factory(), self._limits)
        task = asyncio.create_task(self._work(run_id, profile, scenario, gate))
        self._active = (run_id, gate, task)
        return run_id

    async def _work(self, run_id: str, profile: TargetProfile, scenario: Scenario, gate: RequestGate) -> None:
        checks = [self._scenarios.check(c) for c in scenario.check_ids]
        recorded: set[str] = set()

        def record(result: CheckResult) -> None:
            check, out = result.check, result.outcome
            recommendation = check.recommendation_id if out.verdict is Verdict.FINDING else None
            self._repo.add_result(run_id, check.check_id, check.stage, out.verdict, check.expected_behavior, sanitize(out.observed),
                                  sanitize(out.reason), result.duration_ms, recommendation, sanitize(out.evidence))
            recorded.add(check.check_id)
            self._repo.set_request_count(run_id, gate.count)

        try:
            try:
                self._repo.mark_running(run_id)
                state, reason = await execute(checks, profile, gate, record)
            except Exception as exc:  # engine defect: keep what was recorded, never report success
                log.error("run %s engine error: %s", run_id, type(exc).__name__)
                state, reason = RunState.FAILED, "ENGINE_ERROR"
                for check in checks:
                    if check.check_id not in recorded:
                        self._repo.add_result(run_id, check.check_id, check.stage, Verdict.ERROR, check.expected_behavior, "점검하지 못함",
                                              "검증 엔진 오류", 0, None, "점검 미완료. 사유: ENGINE_ERROR")
            self._repo.finish_run(run_id, state, gate.elapsed_ms, gate.count, reason)
        except Exception as exc:  # storage failed too: the open run is closed as FAILED on the next start
            log.error("run %s could not be closed: %s", run_id, type(exc).__name__)
        finally:
            self._active = None  # never block later runs
            await gate.aclose()

    def cancel(self, run_id: str) -> None:
        run = self._repo.get_run(run_id)
        if run is None:
            raise NotFound("RUN_NOT_FOUND", "실행을 찾을 수 없습니다.")
        if self._active is None or self._active[0] != run_id:
            raise Conflict("RUN_NOT_ACTIVE", "이미 종료된 실행입니다.")
        self._active[1].cancel()

    async def wait(self) -> None:
        """Wait for the current run (used on shutdown and in tests)."""
        if self._active is not None:
            await asyncio.shield(self._active[2])

    async def shutdown(self) -> None:
        if self._active is not None:
            self._active[1].cancel()
            await self.wait()
