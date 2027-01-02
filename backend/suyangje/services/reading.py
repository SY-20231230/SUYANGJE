"""Read models for the dashboard: run, results, analysis status and composed report."""

from ..domain.agents import AGENTS, workflow_for
from ..domain.display import AI_STATES, LAB_RECHECKS, VERDICTS, check_name, failure_label, scenario_name, target_name
from ..domain.enums import ACTIVE_STATES, REVIEWABLE_STATES, AgentId, Consistency, Phase, ProposedStatus, RunState, SourceType, TaskState, Verdict
from ..domain.errors import Conflict, NotFound
from ..persistence.repository import Repository
from ..policy.limits import limits_for
from ..policy.registry import ScenarioCatalog
from ..reporting.compose import LAB_DOUBT, check_effects, open_items, status
from ..reporting.metrics import compare, summarize

CAVEATS = [
    "이 결과는 승인된 고정 점검 항목에 대한 관측이며 전체 보안 수준이나 침투 가능성을 뜻하지 않습니다.",
    "AI 의견과 감찰은 같은 최소 증거를 해석한 것이며 별도로 수집한 증거가 아닙니다.",
    "SUYANGJE는 대상을 수정하지 않습니다. 권고는 관리자가 직접 적용한 뒤 재검증해야 합니다.",
]
ADMIN_REVIEW = {"code": "NOT_RECORDED", "label": "검토 기록 없음", "detail": "이번 버전은 관리자 검토 결과를 저장하지 않습니다."}
NO_POLICY_HISTORY = "정책 이력 미기록"
# Results stored by v0.1.0 said the configuration had been matched even where it was not checked.
STATUS_ONLY_NOTE = "당시 증거에는 상태 코드만 있습니다. 대상 구성이 등록 정보와 일치하는지는 확인한 기록이 없습니다."
REVIEW_COMMAND = r'.\.venv\Scripts\python.exe scripts\review.py run "{run_id}" --confirm-send'


def _public_policy(row: dict | None) -> dict:
    keys = ("policy_version", "criteria_hash", "target_config_hash", "engine_version")
    if row is None:
        return {"recorded": False, "label": NO_POLICY_HISTORY, **dict.fromkeys(keys)}
    return {"recorded": True, "label": row["policy_version"] or "버전 미선언", **{k: row[k] for k in keys}}


def _public_recheck(row: dict | None) -> dict:
    outcome = row and row["outcome"]
    label, detail = LAB_RECHECKS[outcome]
    return {"outcome": outcome, "label": label, "detail": detail}


class ReadService:
    def __init__(self, repo: Repository, scenarios: ScenarioCatalog):
        self._repo = repo
        self._scenarios = scenarios
        self._plans: dict[tuple[str, str], dict[str, int]] = {}

    def run(self, run_id: str) -> dict:
        run = self._repo.get_run(run_id)
        if run is None:
            raise NotFound("RUN_NOT_FOUND", "실행을 찾을 수 없습니다.")
        return self._with_summary([run])[0]

    def _with_summary(self, rows: list[dict]) -> list[dict]:
        ids = [r["run_id"] for r in rows]
        counts, policies, steps = self._repo.verdict_counts(ids), self._repo.policies(ids), self._repo.finished_steps(ids)
        rechecks = self._repo.lab_rechecks(ids)
        out = []
        for run in rows:
            run.pop("approval_reference", None)  # spent, but no reason to expose it
            run_id = run["run_id"]
            out.append({
                **run, "summary": summarize(run["planned_count"], counts.get(run_id, {})),
                "display": {"target": target_name(run["target_id"]), "scenario": scenario_name(run["scenario_id"])},
                "policy": _public_policy(policies.get(run_id)), "ai": self._ai_state(run, steps.get(run_id)),
                "lab_recheck": _public_recheck(rechecks.get(run_id)), "max_requests": limits_for(run["scenario_id"]).max_requests,
            })
        return out

    def _ai_state(self, run: dict, done: dict | None) -> dict:
        """Whether this run itself was analysed. Another run's analysis never counts."""
        if done is None:
            code = "NOT_RUN"
        elif not set(workflow_for(self.stages(run))) <= set(done):
            code = "INCOMPLETE"
        else:
            code = "COMPLETE" if set(done.values()) == {SourceType.ACTUAL} else "COMPLETE_NOT_ACTUAL"
        return {"code": code, "label": AI_STATES[code]}

    def runs(self, limit: int, target_id: str | None = None) -> list[dict]:
        return self._with_summary(self._repo.list_runs(limit, target_id))

    def results(self, run_id: str) -> list[dict]:
        self.run(run_id)
        rows = self._repo.results(run_id)
        for row in rows:
            rec = self._scenarios.recommendations.get(row["recommendation_id"] or "")
            row["name"], row["verdict_label"] = check_name(row["check_id"]), VERDICTS[row["verdict"]]
            overstated = row["check_id"] == "CHECK-001" and row["verdict"] == Verdict.PASS and "구성이 등록 정보와 일치" in row["expected_behavior"]
            row["note"] = STATUS_ONLY_NOTE if overstated and not any("등록 구성 일치" in e["evidence_summary"] for e in row["evidence"]) else None
            row["recommendation"] = rec.model_dump() if rec else None
        return rows

    def comparison(self, run_id: str) -> dict | None:
        current = self.run(run_id)
        if current["previous_run_id"] is None:
            return None
        if current["state"] in ACTIVE_STATES:
            raise Conflict("RUN_NOT_FINISHED", "실행이 끝난 뒤 비교할 수 있습니다.")
        previous = self.run(current["previous_run_id"])
        policies = self._repo.policies([previous["run_id"], run_id])
        result = compare(previous, self._repo.results(previous["run_id"]), current, self._repo.results(run_id), policies.get(previous["run_id"]), policies.get(run_id),
                         [name for name, r in (("이전", previous), ("현재", current)) if r["lab_recheck"]["outcome"] in LAB_DOUBT])
        return {**result, "previous_target": previous["display"]["target"], "current_target": current["display"]["target"],
                "previous_policy": previous["policy"], "current_policy": current["policy"]}

    def stages(self, run: dict) -> set[int]:
        return set(self.plan(run).values())

    def plan(self, run: dict) -> dict[str, int]:
        """Check ID to level, in order, as registered for the run's own scenario version."""
        key = (run["scenario_id"], run["scenario_version"])
        if key not in self._plans:
            self._plans[key] = dict(self._repo.scenario_plan(*key))
        return self._plans[key]

    def base_steps(self, run: dict) -> list[dict]:
        """The fixed procedure after ASSIGN, with the checks each role may see."""
        plan = self.plan(run)
        return [
            {"agent_id": a, "phase": p, "check_ids": [c for c, stage in plan.items() if AGENTS[a].stage in (None, stage)]}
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
            cause = (last["error_reason"] and f"{failure_label(last['state'], last['error_reason'])} ({last['error_reason']})") or "; ".join(blockers) or "배정이 완료되지 않음"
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
                 "check_names": [check_name(c) for c in s["check_ids"]],
                 "state": states.get((s["agent_id"], s["phase"]), TaskState.NOT_CALLED)}
                for s in self.base_steps(run)
            ],
            "attempts": [{k: t[k] for k in ("task_id", "state", "source_type", "started_at", "error_reason", "error_label")} for t in attempts],
        }

    def _guide(self, run: dict, applicable: list, tasks: list[dict]) -> dict:
        """The command an administrator may copy. Reading or copying it calls nothing."""
        done = {(t["agent_id"], t["phase"]) for t in tasks if t["state"] == TaskState.COMPLETED}
        remaining = [step for step in applicable if step not in done]
        available = run["state"] in REVIEWABLE_STATES and bool(remaining)
        return {
            "available": available, "expected_calls": len(remaining) if available else 0,
            "command": REVIEW_COMMAND.format(run_id=run["run_id"]) if available else None,
            "steps": [f"{AGENTS[a].name} {p}" for a, p in remaining] if available else [],
        }

    @staticmethod
    def _calls(tasks: list[dict]) -> list[dict]:
        keys = ("task_id", "agent_id", "phase", "state", "source_type", "invocation_ref", "model_label", "started_at", "finished_at", "error_reason")
        return [
            {**{k: t[k] for k in keys}, "name": AGENTS[AgentId(t["agent_id"])].name, "error_label": failure_label(t["state"], t["error_reason"]),
             **{k: (t["usage"] or {}).get(k) for k in ("duration_ms", "input_tokens", "output_tokens")}}
            for t in tasks
        ]

    def analysis(self, run_id: str) -> dict:
        run = self.run(run_id)
        data = self._repo.analysis(run_id)
        tasks = data["agent_tasks"]
        by_task = {t["task_id"]: t for t in tasks}
        for t in tasks:
            t["error_label"] = failure_label(t["state"], t["error_reason"])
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
                "stage": spec.stage, "supported": spec.supported, "steps": steps,
            })
        hold = self._hold_reasons(run, applicable, tasks, data)
        decision = data["command_decisions"][-1] if data["command_decisions"] else None
        return {
            "run_id": run_id,
            "agents": agents,
            "tasks": tasks,
            "command": self._command(run, tasks),
            "guide": self._guide(run, applicable, tasks),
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
        if run["lab_recheck"]["outcome"] in LAB_DOUBT:
            reasons.append(run["lab_recheck"]["detail"])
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
        audits = [{**a, "reviewed_items": [
            {**i, "check_name": check_name(i["check_id"])} for i in (outputs[a["task_id"]].get("output") or {}).get("reviewed_items", [])]} for a in analysis["audits"]]
        items = [] if state == "NOT_AVAILABLE" else open_items(run, results, analysis, audits, decision, agent_report is not None)
        stored = self._repo.policies([run_id]).get(run_id)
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
            "policy_plan": [{**e, "name": check_name(e["check_id"])} for e in stored["expected"]] if stored else [],
            "results": results,
            "calls": self._calls(analysis["tasks"]),
            "admin_review": ADMIN_REVIEW,
            "ai_opinions": [{**a, "check_name": check_name(a["check_id"])} for a in analysis["assessments"]],
            "audits": audits,
            "decision": decision,
            "decision_conflict": analysis["decision_conflict"],
            "hold_reasons": analysis["hold_reasons"],
            "recommendations": [{**r["recommendation"], "check_name": r["name"]} for r in results if r["recommendation"]],
            "comparison": None if run["state"] in ACTIVE_STATES else self.comparison(run_id),
            "agent_report": agent_report,
            "caveats": CAVEATS,
        }
