"""AnalysisExchange: role-scoped review inputs out, validated agent output in.

This module has no reference to the validation engine or RunService, so importing
an analysis can neither send a request nor touch an original record.
"""

import json
import re
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from ..domain.agents import AGENTS, COMMAND_GATE, REQUIRED_PHASES, workflow_for
from ..domain.contracts import PAYLOADS, SCHEMA_VERSION, AgentOutput, AnalysisImport, AssignPayload, AuditPayload, DecisionPayload, ReportPayload, ReviewPayload, TaskMeta
from ..domain.enums import REVIEWABLE_STATES, AgentId, AssessmentStatus, Consistency, Phase, SourceType, TaskState, Verdict
from ..domain.errors import Conflict, ContractViolation, PolicyRejected
from ..domain.ids import digest, new_id, utc_now
from ..persistence.repository import Repository
from ..policy.registry import ScenarioCatalog
from ..reporting.compose import review_requests
from ..validation.sanitizer import contains_secret
from .reading import ReadService

_SAFE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


class AnalysisExchange:
    def __init__(self, repo: Repository, reader: ReadService, scenarios: ScenarioCatalog, observations: Path):
        self._repo = repo
        self._reader = reader
        self._scenarios = scenarios
        self._observations = observations

    # -- export -----------------------------------------------------------
    def snapshot(self, run_id: str) -> dict:
        run = self._reader.run(run_id)
        if run["state"] not in REVIEWABLE_STATES:
            raise Conflict("RUN_NOT_REVIEWABLE", "종료된 실행만 분석 자료로 내보낼 수 있습니다.")
        body = {
            "analysis_schema_version": SCHEMA_VERSION,
            "run_id": run_id,
            "target_profile_id": run["target_id"],
            "configuration_version": run["configuration_version"],
            "scenario_id": run["scenario_id"],
            "scenario_version": run["scenario_version"],
            "catalog_version": run["catalog_version"],
            "approved_scope_summary": run["approved_scope_summary"],
            "run_state": run["state"],
            "stop_reason": run["stop_reason"],
            "planned_check_ids": list(self._reader.plan(run)),
            "records": [
                {
                    "check_id": r["check_id"], "stage": r["stage"], "original_verdict": r["verdict"],
                    "expected_behavior": r["expected_behavior"], "observed_summary": r["observed_summary"], "reason": r["reason"],
                    "duration_ms": r["duration_ms"], "recommendation_id": r["recommendation_id"],
                    "evidence": [{"evidence_id": e["evidence_id"], "evidence_summary": e["evidence_summary"]} for e in r["evidence"]],
                }
                for r in self._repo.results(run_id)
            ],
        }
        if run["lab_recheck"]["outcome"]:  # absent for older runs, whose snapshots must stay the same
            body["lab_recheck"] = {k: run["lab_recheck"][k] for k in ("outcome", "detail")}
        if contains_secret(json.dumps(body, ensure_ascii=False)):
            raise PolicyRejected("SNAPSHOT_CONTAINS_SECRET", "민감한 형태의 값이 있어 분석 자료를 내보내지 않았습니다.")
        return {**body, "input_snapshot_digest": digest(body)}

    def role_input(self, run_id: str, agent_id: AgentId, phase: Phase) -> dict:
        """The exact material one role may see in one phase. BAEGU INITIAL gets originals only."""
        snap = self.snapshot(run_id)
        self._require_step(run_id, agent_id, phase)
        spec = AGENTS[agent_id]
        if spec.stage is not None:
            snap["records"] = [r for r in snap["records"] if r["stage"] == spec.stage]
            snap["planned_check_ids"] = [c for c, stage in self._reader.plan(self._reader.run(run_id)).items() if stage == spec.stage]
        analysis = self._reader.analysis(run_id)
        material: dict[str, Any] = {}
        if phase is Phase.ASSIGN:
            # The role file does not name other roles' phases, so state them instead of letting it guess.
            material = {"assignable_steps": self._reader.base_steps(self._reader.run(run_id))}
        elif phase is Phase.CROSS_REVIEW:
            initial = self._initial_audit(analysis)
            material = {"initial_audit": initial, "assessments": self._assessments(analysis)}
        elif phase in (Phase.DECIDE, Phase.REPORT):
            material = {
                "assessments": self._assessments(analysis),
                "audits": self._audits(analysis),
                "manual_review_requests": [{"agent_id": r["agent_id"], "phase": r["phase"], "reasons": r["limitations"]} for r in review_requests(analysis["tasks"])],
                "role_task_states": [
                    {"agent_id": a["agent_id"], "phase": s["phase"], "state": s["state"], "source_type": s["task"]["source_type"] if s["task"] else None}
                    for a in analysis["agents"] if a["supported"] for s in a["steps"]
                    if s["phase"] is not Phase.REPORT and not (phase is Phase.DECIDE and s["phase"] is Phase.DECIDE)
                ],
            }
        if phase is Phase.REPORT:
            decision = analysis["decisions"][-1] if analysis["decisions"] else None
            used = {r["recommendation_id"] for r in snap["records"]} - {None}
            comparison = self._reader.comparison(run_id)
            material |= {
                "decision": decision and {k: decision[k] for k in ("decision_id", "proposed_status", "reason", "source_audit_refs", "evidence_refs", "approval_required")},
                "recommendation_catalog": [self._scenarios.recommendations[i].model_dump() for i in sorted(used) if i in self._scenarios.recommendations],
                "comparison": comparison and {k: comparison[k] for k in ("previous_run_id", "comparable", "reason", "confirmed_improvements", "unresolved_check_ids", "items")},
                "counts": self._reader.run(run_id)["summary"],
            }
        return {**snap, "agent_id": agent_id, "role": spec.role, "phase": phase, "review_material": material}

    @staticmethod
    def _assessments(analysis: dict) -> list[dict]:
        keys = ("assessment_id", "agent_id", "check_id", "assessment_summary", "unknowns", "evidence_refs", "confidence_basis", "status")
        return [{k: a[k] for k in keys} for a in analysis["assessments"]]

    @staticmethod
    def _audits(analysis: dict) -> list[dict]:
        items = {t["task_id"]: (t["payload"] or {}).get("output") or {} for t in analysis["tasks"]}
        keys = ("review_id", "phase", "initial_review_id", "referenced_assessments", "consistency_status", "discrepancy_reason", "evidence_refs")
        return [{**{k: a[k] for k in keys}, "reviewed_items": items[a["task_id"]].get("reviewed_items", []),
                 "manual_review_required": items[a["task_id"]].get("manual_review_required")} for a in analysis["audits"]]

    def _initial_audit(self, analysis: dict) -> dict:
        audits = [a for a in self._audits(analysis) if a["phase"] == Phase.INITIAL]
        if not audits:
            raise Conflict("INITIAL_AUDIT_MISSING", "배구의 최초 독립 감찰이 먼저 보존되어야 대조할 수 있습니다.")
        source = next(t for t in analysis["tasks"] if t["task_id"] in {a["task_id"] for a in analysis["audits"] if a["review_id"] == audits[-1]["review_id"]})
        # Without these the auditor cannot tell that both phases saw the same run, and asks for a manual check every time.
        return {**audits[-1], "run_id": source["run_id"], "input_snapshot_digest": source["input_snapshot_digest"]}

    def _require_step(self, run_id: str, agent_id: AgentId, phase: Phase) -> None:
        if not AGENTS[agent_id].supported:
            raise PolicyRejected("AGENT_NOT_SUPPORTED", "아직 지원하지 않는 역할입니다.")
        if (agent_id, phase) not in workflow_for(self._reader.stages(self._reader.run(run_id))):
            raise PolicyRejected("ROLE_NOT_ASSIGNABLE", "이 시나리오에 배정할 수 없는 역할 또는 단계입니다.")
        if phase is not Phase.ASSIGN and not self._repo.step_completed(run_id, AgentId.YANGGWANG, Phase.ASSIGN):
            raise Conflict("ASSIGNMENT_REQUIRED", "양광의 업무 배정이 통과해야 후속 분석을 진행할 수 있습니다.")

    # -- import -----------------------------------------------------------
    def accept(self, run_id: str, item: AnalysisImport) -> dict:
        task, output = item.task, item.output
        snap = self.snapshot(run_id)
        self._require_step(run_id, task.agent_id, task.phase)
        if self._repo.task_exists(task.task_id):
            raise Conflict("DUPLICATE_TASK", "이미 가져온 작업입니다.")
        analysis = self._reader.analysis(run_id)
        if any(t["agent_id"] == task.agent_id and t["phase"] == task.phase and t["state"] == TaskState.COMPLETED for t in analysis["tasks"]):
            raise Conflict("REVIEW_ALREADY_COMPLETED", "이 역할의 해당 단계는 이미 완료되었습니다.")
        if task.input_snapshot_digest != snap["input_snapshot_digest"]:
            raise ContractViolation("SNAPSHOT_MISMATCH", "분석에 사용한 스냅샷이 이 실행의 원본과 다릅니다.")
        if contains_secret(item.model_dump_json(by_alias=True)):
            raise ContractViolation("SECRET_IN_ANALYSIS", "민감한 형태의 값이 포함되어 저장하지 않았습니다.")
        observation = self._observation(run_id, task, output)

        payload: Any = None
        if output is None:
            if not task.error_reason:
                raise ContractViolation("MISSING_ERROR_REASON", "출력이 없는 작업에는 실패 사유가 필요합니다.")
            state = TaskState.FAILED
        else:
            self._check_header(run_id, snap, task, output)
            state = TaskState.COMPLETED if output.status == "COMPLETED" else TaskState.HELD
            if output.status != "BLOCKED":
                try:
                    payload = PAYLOADS[(task.agent_id, task.phase)].model_validate(output.payload)
                except ValidationError as exc:
                    fields = [".".join(map(str, e["loc"])) + ": " + e["type"] for e in exc.errors()][:10]
                    raise ContractViolation("PAYLOAD_INVALID", "역할별 출력 계약을 충족하지 않습니다.", fields) from None
                problems = _Checker(self, run_id, snap, analysis, task, output).run(payload)
                if problems:
                    raise ContractViolation("REFERENCE_INVALID", "원본 기록과 맞지 않는 참조 또는 주장이 있습니다.", problems[:10])
                if isinstance(payload, AssignPayload) and (payload.blockers or payload.approval_required):
                    state = TaskState.HELD  # the commander itself asks the administrator to decide first

        stored = None if output is None else {
            "status": output.status, "output": payload.model_dump(mode="json", by_alias=True) if payload else None, "limitations": output.limitations,
        }
        if observation:
            stored = {**(stored or {}), "observation": observation}
        if task.phase is not Phase.ASSIGN:
            stored = {**(stored or {}), "command_gate": COMMAND_GATE}
        rows: list[tuple[str, dict]] = [("agent_tasks", {
            "task_id": task.task_id, "run_id": run_id, "agent_id": task.agent_id, "role": AGENTS[task.agent_id].role, "phase": task.phase,
            "state": state, "source_type": task.source_type, "invocation_ref": task.invocation_ref, "input_snapshot_digest": task.input_snapshot_digest,
            "started_at": task.started_at, "finished_at": task.finished_at, "model_label": task.model_label, "usage": task.usage,
            "error_reason": task.error_reason if output is None else None, "payload": stored,
        })]
        # A None value for a JSON column must still use the *_json column name.
        rows[0] = ("agent_tasks", {(k + "_json" if k in ("usage", "payload") and v is None else k): v for k, v in rows[0][1].items()})
        created = self._records(run_id, task, payload, rows)
        self._repo.add_analysis(rows)
        return {"task_id": task.task_id, "state": state, "record_ids": created}

    def _observation(self, run_id: str, task: TaskMeta, output: AgentOutput | None) -> dict | None:
        """ACTUAL needs a locally observed call log that matches this input and output."""
        if task.source_type is not SourceType.ACTUAL:
            if task.invocation_ref is not None:
                raise ContractViolation("INVOCATION_NOT_ALLOWED", "실제 호출이 아닌 작업에는 호출 참조를 기록할 수 없습니다.")
            return None
        ref = task.invocation_ref or ""
        if not _SAFE_REF.match(ref) or not task.started_at or not task.finished_at:
            raise ContractViolation("ACTUAL_UNPROVEN", "실제 호출 참조와 시각이 없어 ACTUAL로 기록할 수 없습니다.")
        if self._repo.invocation_used(ref):
            raise Conflict("INVOCATION_REUSED", "이미 다른 작업에 사용된 호출입니다. 하나의 호출을 여러 역할로 기록할 수 없습니다.")
        try:
            seen = json.loads((self._observations / f"{ref}.json").read_text("utf-8"))
        except (OSError, ValueError):
            raise ContractViolation("ACTUAL_UNPROVEN", "관측된 호출 기록이 없어 ACTUAL로 기록할 수 없습니다.") from None
        expected_output = digest(output.model_dump(mode="json", by_alias=True)) if output else None
        expected_input = digest(self.role_input(run_id, task.agent_id, task.phase))
        if (
            seen.get("session_id") != ref or seen.get("agent_id") != task.agent_id or seen.get("phase") != task.phase
            or seen.get("task_id") != task.task_id or seen.get("output_digest") != expected_output or seen.get("input_digest") != expected_input
        ):
            raise ContractViolation("ACTUAL_UNPROVEN", "관측된 호출 기록이 제출한 작업과 일치하지 않습니다.")
        if output is not None and (seen.get("tools") != [] or seen.get("mcp_servers") != []):
            raise ContractViolation("AGENT_NOT_ISOLATED", "도구가 제거된 격리 세션임을 확인하지 못했습니다.")
        return {k: seen.get(k) for k in ("tools", "mcp_servers", "input_digest", "output_digest", "claude_code_version")}

    def _check_header(self, run_id: str, snap: dict, task: TaskMeta, output: AgentOutput) -> None:
        expected = {
            "task_id": task.task_id, "run_id": run_id, "agent_id": task.agent_id, "phase": task.phase, "role": AGENTS[task.agent_id].role,
            **{k: snap[k] for k in ("scenario_id", "scenario_version", "catalog_version", "input_snapshot_digest")},
        }
        wrong = [k for k, v in expected.items() if getattr(output, k) != v]
        if wrong:
            raise ContractViolation("HEADER_MISMATCH", "분석 결과가 이 실행 또는 작업과 일치하지 않습니다.", wrong)

    @staticmethod
    def _records(run_id: str, task: TaskMeta, payload: Any, rows: list) -> list[str]:
        base = {"run_id": run_id, "task_id": task.task_id}
        created: list[str] = []
        if isinstance(payload, ReviewPayload):
            for a in payload.assessments:
                created.append(new_id())
                rows.append(("agent_assessments", {
                    "assessment_id": created[-1], **base, "check_id": a.check_id, "assessment_summary": a.assessment_summary, "unknowns": a.unknowns,
                    "evidence_refs": a.evidence_refs, "confidence_basis": a.confidence_basis, "status": a.status}))
        elif isinstance(payload, AuditPayload):
            created.append(new_id())
            rows.append(("audit_reviews", {
                "review_id": created[-1], **base, "phase": task.phase, "initial_review_id": payload.initial_review_id,
                "referenced_assessments": payload.referenced_assessments, "consistency_status": payload.consistency_status,
                "discrepancy_reason": payload.discrepancy_reason, "evidence_refs": payload.evidence_refs}))
        elif isinstance(payload, DecisionPayload):
            created.append(new_id())
            rows.append(("command_decisions", {
                "decision_id": created[-1], **base, "proposed_status": payload.proposed_status, "reason": payload.reason,
                "evidence_refs": payload.evidence_refs, "source_audit_refs": payload.source_audit_refs,
                "approval_required": int(payload.approval_required), "approval_status": "NOT_GRANTED" if payload.approval_required else "NOT_REQUIRED"}))
        elif isinstance(payload, ReportPayload):
            created.append(new_id())
            body = payload.model_dump(mode="json", by_alias=True, exclude={"report_id", "source_refs", "caveats"})
            rows.append(("reports", {
                "report_id": created[-1], **base, "source_type": task.source_type, "source_refs": payload.source_refs, "summary": body,
                "caveats": payload.caveats, "created_at": utc_now()}))
        return created


class _Checker:
    """Checks every claim against stored originals and earlier reviews."""

    def __init__(self, exchange: AnalysisExchange, run_id: str, snap: dict, analysis: dict, task: TaskMeta, output: AgentOutput):
        self.x = exchange
        self.run_id = run_id
        self.analysis = analysis
        self.task = task
        self.complete = output.status == "COMPLETED"
        self.limitations = [t for t in output.limitations if t.strip()]
        self.records = {r["check_id"]: r for r in snap["records"]}
        self.stages = exchange._reader.plan(exchange._reader.run(run_id))
        self.plan = list(self.stages)
        self.evidence = {e["evidence_id"]: r["check_id"] for r in snap["records"] for e in r["evidence"]}
        self.assessments = {a["assessment_id"]: a for a in analysis["assessments"]}
        self.audits = {a["review_id"]: a for a in analysis["audits"]}
        self.with_unknowns = {a["check_id"] for a in analysis["assessments"] if a["unknowns"]}
        self.problems: list[str] = []

    def fail(self, condition: bool, message: str) -> None:
        if condition:
            self.problems.append(message)

    def run(self, payload: Any) -> list[str]:
        spec = AGENTS[self.task.agent_id]
        self.scope = [c for c, stage in self.stages.items() if spec.stage in (None, stage)]
        getattr(self, "_" + self.task.phase.lower())(payload)
        return self.problems

    def _refs(self, refs: list[str], where: str, check_id: str | None = None) -> None:
        for ref in refs:
            self.fail(ref not in self.evidence, f"{where}: 존재하지 않는 evidence_id")
            self.fail(check_id is not None and ref in self.evidence and self.evidence[ref] != check_id, f"{where}: 다른 항목의 evidence_id")

    def _item(self, item: Any, where: str) -> None:
        """An item about one check: in scope, right evidence, unchanged verdict."""
        self.fail(item.check_id not in self.scope, f"{where} {item.check_id}: 배정 범위 밖 항목")
        self._refs(item.evidence_refs, f"{where} {item.check_id}", item.check_id)
        verdict = getattr(item, "original_verdict", None)
        record = self.records.get(item.check_id)
        self.fail(verdict is not None and record is not None and record["original_verdict"] != verdict, f"{where} {item.check_id}: 원본 판정과 다름")

    def _covers(self, seen: list[str], where: str) -> None:
        self.fail(len(seen) != len(set(seen)), f"{where}: 중복 항목")
        self.fail(self.complete and set(seen) != set(self.scope), f"{where}: 배정된 항목을 모두 다루지 않음")

    def _known(self, refs: list[str], known: Any, where: str) -> None:
        self.fail(any(r not in known for r in refs), f"{where}: 존재하지 않는 참조")

    def _assign(self, p: AssignPayload) -> None:
        base = {(s["agent_id"], s["phase"]): s["check_ids"] for s in self.x._reader.base_steps(self.x._reader.run(self.run_id))}
        given: dict[tuple, set[str]] = {}
        for a in p.assignments:
            step = (a.agent_id, a.phase)
            self.fail(step not in base, f"{a.agent_id} {a.phase}: 배정할 수 없는 역할 또는 단계")
            self.fail(not set(a.check_ids) <= set(base.get(step, [])), f"{a.agent_id} {a.phase}: 승인 범위 밖 항목")
            given.setdefault(step, set()).update(a.check_ids)
            self.fail(a.phase is Phase.INITIAL and a.input_kind != "ORIGINAL_ONLY", "BAEGU INITIAL: 원본 외 자료 제공 불가")
        if self.complete and not p.blockers and not p.approval_required:
            for (agent, phase), checks in base.items():
                self.fail(phase in REQUIRED_PHASES and given.get((agent, phase)) != set(checks), f"{agent} {phase}: 필수 분석 또는 감찰 단계의 배정 누락")

    def _review(self, p: ReviewPayload) -> None:
        for a in p.assessments:
            self._item(a, "assessment")
            self.fail(a.status is AssessmentStatus.SUPPORTED and not a.evidence_refs, f"assessment {a.check_id}: 근거 없는 확정")
            allowed = self.x._scenarios.check(a.check_id).recommendation_id if a.check_id in self.x._scenarios.checks else None
            self.fail(any(r != allowed for r in a.recommendation_ids), f"assessment {a.check_id}: 카탈로그에 없는 권고")
        unsettled = bool(p.missing_check_ids) or any(a.status is not AssessmentStatus.SUPPORTED for a in p.assessments)
        self.fail(unsettled and not p.review_required, "assessments: 근거 부족, 이견 또는 누락이 있는데 review_required가 false")
        self._covers([a.check_id for a in p.assessments] + p.missing_check_ids, "assessments")

    def _audit(self, p: AuditPayload) -> None:
        self._refs(p.evidence_refs, "audit")
        for item in p.reviewed_items:
            self._item(item, "audit")
            self.fail(item.consistency_status is Consistency.CONSISTENT and not item.evidence_refs, f"audit {item.check_id}: 근거 없는 일치")
        self._covers([i.check_id for i in p.reviewed_items], "reviewed_items")
        states = {i.consistency_status for i in p.reviewed_items}
        worst = next((s for s in (Consistency.DISPUTED, Consistency.UNVERIFIED) if s in states), Consistency.CONSISTENT)
        rank = [Consistency.CONSISTENT, Consistency.UNVERIFIED, Consistency.DISPUTED]
        self.fail(rank.index(p.consistency_status) < rank.index(worst), "audit: 항목별 상태보다 낙관적인 전체 상태")
        self.fail(p.consistency_status is not Consistency.CONSISTENT and not p.discrepancy_reason, "audit: 불일치 사유 누락")
        # A disagreement carries its own reason; a request on a consistent audit has nowhere else to say what to check.
        self.fail(p.manual_review_required and not p.discrepancy_reason and not self.limitations, "audit: 관리자 확인을 요청했지만 limitations에 확인할 내용이 없음")
        self.fail(p.consistency_status is not Consistency.CONSISTENT and not p.manual_review_required, "audit: 불일치 또는 근거 부족인데 manual_review_required가 false")

    def _initial(self, p: AuditPayload) -> None:
        self.fail(p.initial_review_id is not None or bool(p.referenced_assessments), "INITIAL: 수행 의견을 참조한 감찰은 독립 검토가 아님")
        self._audit(p)

    def _cross_review(self, p: AuditPayload) -> None:
        self.fail(p.initial_review_id != self.x._initial_audit(self.analysis)["review_id"], "CROSS_REVIEW: 보존된 최초 감찰과 다름")
        self._known(p.referenced_assessments, self.assessments, "referenced_assessments")
        self.fail(p.consistency_status is Consistency.CONSISTENT and set(p.referenced_assessments) != set(self.assessments), "CROSS_REVIEW: 대조하지 않은 수행 의견이 있음")
        self._audit(p)

    def _decide(self, p: DecisionPayload) -> None:
        self._refs(p.evidence_refs, "decision")
        self._known(p.source_audit_refs, self.audits, "source_audit_refs")
        for ids in (p.disputed_check_ids, p.unverified_check_ids, p.pending_approved_check_ids):
            self.fail(not set(ids) <= set(self.plan), "decision: 승인 범위 밖 항목")
        self.fail(any(self.records.get(c, {}).get("original_verdict") not in (None, Verdict.SKIPPED) for c in p.pending_approved_check_ids),
                  "decision: 이미 점검한 항목을 남은 항목으로 표시")
        self._keeps_unknowns(p.unverified_check_ids, "unverified_check_ids")

    def _keeps_unknowns(self, listed: list[str], where: str) -> None:
        """What a reviewer could not tell must survive every later summary (FR-028)."""
        lost = sorted(self.with_unknowns - set(listed))
        self.fail(self.complete and bool(lost), f"{where}: 담당자가 미확인 사항(unknowns)을 남긴 항목 누락: {', '.join(lost)}")

    def _report(self, p: ReportPayload) -> None:
        decision = self.analysis["decisions"][-1] if self.analysis["decisions"] else None
        self.fail(p.decision_ref != (decision and decision["decision_id"]) or p.decision_status != (decision and decision["proposed_status"]), "report: 실제 지휘 제안과 다름")
        cross = next((a for a in reversed(self.x._audits(self.analysis)) if a["phase"] == Phase.CROSS_REVIEW), None)
        consistent = {i["check_id"] for i in cross["reviewed_items"] if i["consistency_status"] == Consistency.CONSISTENT} if cross else set()
        for name in ("original_items", "confirmed_items", "ai_opinions", "disputed_items", "skipped_or_error_items", "unverified_items", "recommendations"):
            for item in getattr(p, name):
                self._item(item, name)
                self._known(getattr(item, "audit_refs", []), self.audits, name)
                self._known(getattr(item, "assessment_refs", []), self.assessments, name)
        self._covers([i.check_id for i in p.original_items], "original_items")
        self.fail(any(i.check_id not in consistent for i in p.confirmed_items), "confirmed_items: 감찰로 확인되지 않은 주장")
        hidden = {c for c, r in self.records.items() if r["original_verdict"] in (Verdict.SKIPPED, Verdict.ERROR)}
        self.fail(self.complete and not hidden <= {i.check_id for i in p.skipped_or_error_items}, "skipped_or_error_items: 미실행·오류 항목 누락")
        self._keeps_unknowns([i.check_id for i in p.unverified_items], "unverified_items")
        for r in p.recommendations:
            record = self.records.get(r.check_id)
            self.fail(record is None or record["recommendation_id"] != r.recommendation_id, f"recommendations {r.check_id}: 연결된 권고가 아님")
        actual = self.x._reader.run(self.run_id)["summary"]
        given = p.counts.model_dump(by_alias=True)
        self.fail(any(v is not None and (actual[k] is None or abs(v - actual[k]) > 0.005) for k, v in given.items()), "counts: 원본 집계와 다름")
        comparison = self.x._reader.comparison(self.run_id)
        if p.comparison is not None:
            ok = comparison is not None and p.comparison.previous_run_id == comparison["previous_run_id"] and p.comparison.comparable == comparison["comparable"]
            self.fail(not ok or not set(p.comparison.confirmed_improvements) <= set(comparison["confirmed_improvements"]), "comparison: 실제 비교 결과와 다름")
        sources = {*self.evidence, *self.assessments, *self.audits, self.run_id, *(r["recommendation_id"] for r in self.records.values()),
                   *(t["task_id"] for t in self.analysis["tasks"])}
        if decision:
            sources.add(decision["decision_id"])
        if comparison:
            sources.add(comparison["previous_run_id"])
        self._known(p.source_refs, sources, "source_refs")
