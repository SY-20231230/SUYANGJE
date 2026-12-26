"""Read models for the dashboard: run, results, analysis status and composed report."""

from ..domain.agents import AGENTS, workflow_for
from ..domain.enums import ACTIVE_STATES, AgentId, Consistency, Phase, ProposedStatus, RunState, TaskState, Verdict
from ..domain.errors import Conflict, NotFound
from ..persistence.repository import Repository
from ..policy.registry import ScenarioCatalog
from ..reporting.compose import check_effects, open_items, status
from ..reporting.metrics import compare, summarize

CAVEATS = [
    "이 결과는 고정된 CHECK-001~005 정책에 대한 관측이며 전체 보안 수준이나 침투 가능성을 뜻하지 않습니다.",
    "AI 의견과 감찰은 같은 최소 증거를 해석한 것이며 별도로 수집한 증거가 아닙니다.",
    "SUYANGJE는 대상을 수정하지 않습니다. 권고는 관리자가 직접 적용한 뒤 재검증해야 합니다.",
]


class ReadService:
    def __init__(self, repo: Repository, scenarios: ScenarioCatalog):
        self._repo = repo
        self._scenarios = scenarios

    def run(self, run_id: str) -> dict:
        run = self._repo.get_run(run_id)
        if run is None:
            raise NotFound("RUN_NOT_FOUND", "실행을 찾을 수 없습니다.")
        return self._with_summary(run, self._repo.verdict_counts([run_id]))

    @staticmethod
    def _with_summary(run: dict, counts: dict) -> dict:
        run.pop("approval_reference", None)  # spent, but no reason to expose it
        return {**run, "summary": summarize(run["planned_count"], counts.get(run["run_id"], {}))}

    def runs(self, limit: int) -> list[dict]:
        rows = self._repo.list_runs(limit)
        counts = self._repo.verdict_counts([r["run_id"] for r in rows])
        return [self._with_summary(r, counts) for r in rows]

    def results(self, run_id: str) -> list[dict]:
        self.run(run_id)
        rows = self._repo.results(run_id)
        for row in rows:
            check = self._scenarios.checks[row["check_id"]]
            rec = self._scenarios.recommendations.get(row["recommendation_id"] or "")
            row["name"] = check.name
            row["recommendation"] = rec.model_dump() if rec else None
        return rows

    def comparison(self, run_id: str) -> dict | None:
        current = self.run(run_id)
        if current["previous_run_id"] is None:
            return None
        if current["state"] in ACTIVE_STATES:
            raise Conflict("RUN_NOT_FINISHED", "실행이 끝난 뒤 비교할 수 있습니다.")
        previous = self.run(current["previous_run_id"])
        return compare(previous, self._repo.results(previous["run_id"]), current, self._repo.results(run_id))

    def stages(self, run: dict) -> set[int]:
        scenario = self._scenarios.get(run["scenario_id"], run["scenario_version"])
        return {self._scenarios.check(c).stage for c in scenario.check_ids}

    def base_steps(self, run: dict) -> list[dict]:
        """The fixed procedure after ASSIGN, with the checks each role may see."""
        plan = self._scenarios.get(run["scenario_id"], run["scenario_version"]).check_ids
        return [
            {"agent_id": a, "phase": p, "check_ids": [c for c in plan if AGENTS[a].stage in (None, self._scenarios.check(c).stage)]}
            for a, p in workflow_for(self.stages(run)) if p is not Phase.ASSIGN
        ]

    def _command(self, run: dict, tasks: list[dict]) -> dict:
        """Fixed procedure next to the commander's proposal, and whether the proposal was used as a gate."""
        attempts = [t for t in tasks if t["phase"] == Phase.ASSIGN]
        later = [t for t in tasks if t["phase"] != Phase.ASSIGN]
        passed = next((t for t in attempts if t["state"] == TaskState.COMPLETED), None)
        output = ((passed or {}).get("payload") or {}).get("output") or {}
        proposed = {(a["agent_id"], a["phase"]) for a in output.get("assignments", [])}
        if any("command_gate" not in (t["payload"] or {}) for t in later):
            state, label = "LEGACY", "이전 절차"
            reason = "배정을 통과 조건으로 쓰기 전에 만든 기록입니다. 고정 절차대로 호출했으며, 양광의 배정은 호출 여부나 순서에 반영되지 않았습니다."
        elif passed:
            state, label, reason = "PASSED", "배정 통과", "양광의 배정이 계약 검증을 통과해 고정 절차의 후속 분석을 허용했습니다."
        elif attempts:
            last = attempts[-1]
            blockers = ((last["payload"] or {}).get("output") or {}).get("blockers", [])
            cause = last["error_reason"] or "; ".join(blockers) or "배정이 완료되지 않음"
            state, label = "STOPPED", "후속 분석 중단"
            reason = f"양광의 배정이 통과하지 못해 후속 분석을 호출하지 않았습니다. 원인: {cause}"
        else:
            state, label, reason = "NOT_CALLED", "배정 전", "아직 업무 배정을 호출하지 않았습니다."
        states = {(t["agent_id"], t["phase"]): t["state"] for t in later}
        states |= {k: TaskState.COMPLETED for k in {(t["agent_id"], t["phase"]) for t in later if t["state"] == TaskState.COMPLETED}}
        return {
            "state": state, "label": label, "reason": reason,
            "base_procedure": [
                {**s, "name": AGENTS[s["agent_id"]].name, "proposed": (s["agent_id"], s["phase"]) in proposed,
                 "state": states.get((s["agent_id"], s["phase"]), TaskState.NOT_CALLED)}
                for s in self.base_steps(run)
            ],
            "attempts": [{k: t[k] for k in ("task_id", "state", "source_type", "started_at", "error_reason")} for t in attempts],
        }

    def analysis(self, run_id: str) -> dict:
        run = self.run(run_id)
        data = self._repo.analysis(run_id)
        tasks = data["agent_tasks"]
        by_task = {t["task_id"]: t for t in tasks}
        for table in ("agent_assessments", "audit_reviews", "command_decisions", "reports"):
            for row in data[table]:
                task = by_task.get(row["task_id"])
                if task:
                    row["agent_id"], row["source_type"], row["task_state"] = task["agent_id"], task["source_type"], task["state"]
        applicable = workflow_for(self.stages(run))
        agents = []
        for spec in AGENTS.values():
            steps = []
            for phase in spec.phases:
                latest = next((t for t in reversed(tasks) if t["agent_id"] == spec.agent_id and t["phase"] == phase), None)
                if (spec.agent_id, phase) not in applicable:
                    state = TaskState.NOT_APPLICABLE
                else:
                    state = TaskState(latest["state"]) if latest else TaskState.NOT_CALLED
                steps.append({"phase": phase, "state": state, "task": latest})
            agents.append({
                "agent_id": spec.agent_id, "name": spec.name, "romanized": spec.romanized, "role": spec.role, "duty": spec.duty,
                "supported": spec.supported, "steps": steps,
            })
        hold = self._hold_reasons(run, applicable, tasks, data)
        decision = data["command_decisions"][-1] if data["command_decisions"] else None
        return {
            "run_id": run_id,
            "agents": agents,
            "tasks": tasks,
            "command": self._command(run, tasks),
            "assessments": data["agent_assessments"],
            "audits": data["audit_reviews"],
            "decisions": data["command_decisions"],
            "reports": data["reports"],
            "hold_reasons": hold,
            # The program does not rewrite an agent's proposal; it flags one its own rules contradict.
            "decision_conflict": bool(decision and hold and decision["proposed_status"] in (ProposedStatus.PROPOSE_REPORT, ProposedStatus.PROPOSE_CONTINUE)),
        }

    def _hold_reasons(self, run: dict, applicable: list, tasks: list[dict], data: dict) -> list[str]:
        reasons = []
        if run["state"] in ACTIVE_STATES:
            return ["검증 실행이 아직 끝나지 않았습니다."]
        if run["state"] != RunState.COMPLETED:
            reasons.append(f"실행이 정상 완료되지 않았습니다 ({run['state']}, {run['stop_reason']}).")
        for r in self._repo.results(run["run_id"]):
            if r["verdict"] in (Verdict.ERROR, Verdict.INCONCLUSIVE):
                reasons.append(f"{r['check_id']}의 원본 판정이 {r['verdict']}입니다.")
        done = {(t["agent_id"], t["phase"]) for t in tasks if t["state"] == TaskState.COMPLETED}
        before_decision = [s for s in applicable if s[1] not in (Phase.DECIDE, Phase.REPORT)]
        missing = [f"{AGENTS[a].name} {p}" for a, p in before_decision if (a, p) not in done]
        if missing and tasks:
            reasons.append(f"AI 분석이 완료되지 않았습니다: {', '.join(missing)}.")
        for audit in data["audit_reviews"]:
            if audit["consistency_status"] != Consistency.CONSISTENT:
                reasons.append(f"배구의 {audit['phase']} 감찰 상태가 {audit['consistency_status']}입니다.")
        for a in data["agent_assessments"]:
            if a["status"] != "SUPPORTED":
                reasons.append(f"{AGENTS[AgentId(a['agent_id'])].name}의 {a['check_id']} 의견이 {a['status']}입니다.")
        return reasons

    def report(self, run_id: str) -> dict:
        run = self.run(run_id)
        results = self.results(run_id)
        analysis = self.analysis(run_id)
        decision = analysis["decisions"][-1] if analysis["decisions"] else None
        agent_report = next((r for r in reversed(analysis["reports"]) if r["task_state"] == TaskState.COMPLETED), None)
        if run["state"] in ACTIVE_STATES or run["state"] == RunState.REJECTED:
            state = "NOT_AVAILABLE"
        elif not analysis["tasks"]:
            state = "PROGRAM_ONLY"
        elif agent_report is None or decision is None:
            state = "AI_INCOMPLETE"
        elif analysis["hold_reasons"] or decision["proposed_status"] != ProposedStatus.PROPOSE_REPORT:
            state = "ON_HOLD"
        else:
            state = "AI_COMPLETE"
        outputs = {t["task_id"]: t["payload"] or {} for t in analysis["tasks"]}
        audits = [{**a, "reviewed_items": (outputs[a["task_id"]].get("output") or {}).get("reviewed_items", [])} for a in analysis["audits"]]
        items = [] if state == "NOT_AVAILABLE" else open_items(run, results, analysis, audits, decision, agent_report is not None)
        return {
            "report_state": state,
            "status": status(run, analysis, items, state),
            "open_items": items,
            "check_effects": check_effects(results, items),
            "command": analysis["command"],
            "role_limitations": [
                {"agent_id": t["agent_id"], "name": AGENTS[AgentId(t["agent_id"])].name, "phase": t["phase"], "limitations": outputs[t["task_id"]]["limitations"]}
                for t in analysis["tasks"] if outputs[t["task_id"]].get("limitations")
            ],
            "run": run,
            "results": results,
            "ai_opinions": analysis["assessments"],
            "audits": audits,
            "decision": decision,
            "decision_conflict": analysis["decision_conflict"],
            "hold_reasons": analysis["hold_reasons"],
            "recommendations": [r["recommendation"] for r in results if r["recommendation"]],
            "comparison": None if run["state"] in ACTIVE_STATES else self.comparison(run_id),
            "agent_report": agent_report,
            "caveats": CAVEATS,
        }
