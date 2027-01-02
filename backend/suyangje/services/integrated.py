"""Integrated report: one stored run per target, side by side.

Read-only. It selects runs and arranges what ReadService already reports for each of them.
Nothing is added up across targets, and nothing from one run is shown as another run's.
"""

from ..domain.display import CONTROL_NOTE, scenario_name, target_name
from ..domain.enums import REVIEWABLE_STATES, RunState
from ..domain.errors import Conflict, NotFound, PolicyRejected
from ..persistence.repository import Repository
from ..policy.registry import ScenarioCatalog
from .reading import ADMIN_REVIEW, ReadService

SLOTS = {"before": "LAB-CONTROL-A", "after": "LAB-CONTROL-B", "juice": "LAB-JUICE"}
# The control apps run several scenarios and the report shows one of them. Juice Shop only has its own.
CONTROL_SLOTS = ("before", "after")
DEFAULT_SCENARIO, JUICE_SCENARIO = "SCN-002", "SCN-001"
BASES = {
    "latest": "최근 완료 실행: 대상마다 정상 완료된 가장 최근 실행을 고릅니다. 선택한 보완 후 실행이 보완 전 실행의 재검증이면 그 이전 실행을 고릅니다.",
    "analyzed": "최근 AI 분석 완료 실행: 실제 AI 분석이 모두 끝난 가장 최근 실행을 고릅니다. 더 최근의 검증 실행이 있을 수 있습니다.",
}
CAVEATS = [
    CONTROL_NOTE,
    "대상마다 검증 기준과 시나리오가 다를 수 있어 결과를 합산하거나 전체 점수로 나타내지 않습니다.",
    "이 보고서는 저장된 기록만 사용했습니다. 새 검증이나 AI 호출을 하지 않았습니다.",
]
_HISTORY = 10_000  # selection looks at every stored run, not only the page the UI lists


class IntegratedService:
    def __init__(self, repo: Repository, reader: ReadService, scenarios: ScenarioCatalog):
        self._repo = repo
        self._reader = reader
        self._scenarios = scenarios

    def _options(self) -> list[dict]:
        """Registered scenarios that apply to both control apps, so before and after can be paired."""
        needed = {SLOTS[s] for s in CONTROL_SLOTS}
        ids = sorted({s.scenario_id for s in self._scenarios.scenarios.values() if needed <= set(s.target_ids)})
        return [{"scenario_id": i, "label": scenario_name(i)} for i in ids]

    def _linked(self, slot: str, picked: dict[str, dict | None]) -> str | None:
        """The run that the selected 'after' run actually re-validated, if it was a 'before' run."""
        after = picked.get("after")
        return after["previous_run_id"] if slot == "before" and after else None

    def _select(self, basis: str, chosen: dict[str, str | None], scenario_id: str) -> tuple[dict[str, dict | None], list[dict]]:
        picked: dict[str, dict | None] = {}
        rows = {}
        for slot in ("after", "before", "juice"):  # 'before' depends on 'after'
            wanted_scenario = scenario_id if slot in CONTROL_SLOTS else JUICE_SCENARIO
            everything = self._reader.runs(_HISTORY, SLOTS[slot])
            history = [r for r in everything if r["scenario_id"] == wanted_scenario]
            completed = [r for r in history if r["state"] == RunState.COMPLETED]
            analyzed = [r for r in completed if r["ai"]["code"] == "COMPLETE"]
            pool = completed if basis == "latest" else analyzed
            linked = next((r for r in pool if r["run_id"] == self._linked(slot, picked)), None)
            automatic = linked or (pool[0] if pool else None)
            wanted = chosen.get(slot)
            run = automatic if wanted is None else self._chosen(slot, wanted, everything, wanted_scenario)
            picked[slot] = run
            if run is None:
                rule, label = "NONE", "조건에 맞는 실행 없음"
            elif automatic is None or run["run_id"] != automatic["run_id"]:
                rule, label = "MANUAL", "직접 선택"
            elif linked:
                rule, label = "LINKED", "보완 후 실행이 재검증한 이전 실행"
            else:
                rule, label = ("LATEST", "최근 완료 실행") if basis == "latest" else ("ANALYZED", "최근 AI 분석 완료 실행")
            notes = []
            if run and completed and run["run_id"] != completed[0]["run_id"]:
                notes.append("더 최근에 완료된 실행이 있습니다.")
            if run and history[0]["state"] not in (RunState.COMPLETED, RunState.REJECTED) and history[0]["run_id"] != run["run_id"]:
                notes.append(f"가장 최근 실행은 정상 완료되지 않았습니다 ({history[0]['state']}).")
            if run and run["ai"]["code"] != "COMPLETE" and analyzed:
                notes.append("AI 분석이 완료된 실행은 따로 있습니다. 그 의견은 이 실행의 분석이 아니므로 여기에 표시하지 않습니다.")
            others = sum(r["scenario_id"] != wanted_scenario and r["state"] == RunState.COMPLETED for r in everything)
            if others:
                notes.append(f"다른 시나리오로 완료된 실행이 {others}건 있습니다. 이 보고서에는 섞지 않습니다.")
            rows[slot] = {
                "scenario_id": wanted_scenario, "scenario_label": scenario_name(wanted_scenario),
                "slot": slot, "label": target_name(SLOTS[slot]), "target_id": SLOTS[slot], "run_id": run and run["run_id"], "rule": rule, "rule_label": label,
                "latest_run_id": completed[0]["run_id"] if completed else None, "latest_analyzed_run_id": analyzed[0]["run_id"] if analyzed else None, "notes": notes,
            }
        return picked, [rows[s] for s in SLOTS]

    @staticmethod
    def _chosen(slot: str, run_id: str, history: list[dict], scenario_id: str) -> dict:
        run = next((r for r in history if r["run_id"] == run_id), None)
        if run is None:
            raise NotFound("RUN_NOT_IN_TARGET", f"{target_name(SLOTS[slot])}에서 선택한 실행을 찾을 수 없습니다.")
        if run["scenario_id"] != scenario_id:
            raise Conflict("SCENARIO_MISMATCH", f"{scenario_name(scenario_id)} 시나리오의 실행만 고를 수 있습니다. 시나리오가 다른 실행은 한 보고서에 섞지 않습니다.")
        if run["state"] not in REVIEWABLE_STATES:
            raise Conflict("REPORT_NOT_AVAILABLE", "종료된 실행만 통합 보고서에 넣을 수 있습니다.")
        return run

    @staticmethod
    def _entry(slot: str, report: dict | None) -> dict:
        base = {"slot": slot, "label": target_name(SLOTS[slot]), "target_id": SLOTS[slot]}
        if report is None:
            return {**base, "run": None}
        effects = {c["check_id"]: c["effect_label"] for c in report["check_effects"]}
        calls = report["calls"]
        return {
            **base,
            "run": report["run"], "status": report["status"], "decision_conflict": report["decision_conflict"],
            "results": [
                {**{k: r[k] for k in ("check_id", "name", "verdict", "verdict_label", "reason", "note")}, "effect_label": effects[r["check_id"]],
                 "evidence": [{k: e[k] for k in ("evidence_id", "evidence_summary")} for e in r["evidence"]]}
                for r in report["results"]
            ],
            "open_items": report["open_items"], "recommendations": report["recommendations"],
            "agent_calls": {
                **{k: sum(c["state"] == s for c in calls) for k, s in (("completed", "COMPLETED"), ("failed", "FAILED"), ("held", "HELD"))},
                "actual": sum(c["source_type"] == "ACTUAL" for c in calls), "total": len(calls),
            },
        }

    def build(self, basis: str, chosen: dict[str, str | None], scenario_id: str = DEFAULT_SCENARIO) -> dict:
        options = self._options()
        if scenario_id not in {o["scenario_id"] for o in options}:
            raise PolicyRejected("SCENARIO_NOT_SUPPORTED", "통합 보고서에서 지원하지 않는 시나리오입니다.")
        picked, selection = self._select(basis, chosen, scenario_id)
        reports = {slot: self._reader.report(run["run_id"]) if run else None for slot, run in picked.items()}
        return {
            "selection": {"basis": basis, "rule": BASES[basis], "scenario_id": scenario_id, "scenario_label": scenario_name(scenario_id), "scenarios": options, "targets": selection},
            "targets": [self._entry(slot, reports[slot]) for slot in SLOTS],
            "comparison": self._comparison(picked, reports["after"]),
            "admin_review": ADMIN_REVIEW,
            "caveats": CAVEATS,
        }

    @staticmethod
    def _comparison(picked: dict[str, dict | None], after: dict | None) -> dict:
        """Two separate answers: is this a real re-validation, and may the results be compared?"""
        old, new = picked["before"], picked["after"]
        if not old or not new:
            return {"linked": False, "relation_label": "비교할 실행 없음", "relation_detail": "보완 전과 보완 후 실행이 모두 있어야 합니다.", "result": None}
        if new["previous_run_id"] != old["run_id"]:
            return {"linked": False, "relation_label": "재검증 관계 아님",
                    "relation_detail": "선택한 보완 후 실행은 선택한 보완 전 실행을 재검증한 기록이 아닙니다. 두 결과를 비교하지 않습니다.", "result": None}
        return {"linked": True, "relation_label": "실제 재검증 관계", "relation_detail": "보완 후 실행이 보완 전 실행을 이전 실행으로 참조해 만들어졌습니다.",
                "result": after["comparison"]}


def has_runs(report: dict) -> bool:
    return any(t["run"] for t in report["targets"])
