"""Report parts built only from stored records.

Nothing here depends on the reporter agent's free text. The screen, the Markdown file
and the JSON file all render what this module returns.
"""

import re

from ..domain.agents import AGENTS
from ..domain.display import VERDICTS, check_name
from ..domain.enums import AgentId, AssessmentStatus, Consistency, Phase, ProposedStatus, RunState, TaskState, Verdict

# An open item blocks the conclusion, narrows it, or only asks the administrator to look (FR-028).
HOLD, LIMIT, REVIEW = "HOLD", "LIMIT", "REVIEW"
EFFECT_LABEL = {HOLD: "결론 보류", LIMIT: "적용 범위 제한", REVIEW: "관리자 확인 요청", None: "없음"}
LAB_DOUBT = frozenset({"CHANGED", "UNKNOWN"})  # the verdicts stay, but not as proof about the approved lab
LAB_KIND = "랩 재대조"
_PHASES = {Phase.REVIEW: "결과 분석", Phase.INITIAL: "최초 감찰", Phase.CROSS_REVIEW: "후속 대조"}
_CLAIMS_NONE = re.compile(r"미(?:검증|확인)\s*(?:항목|사항|내용)?\s*(?:은|는|이|가|도)?\s*(?:없(?:음|다|습니다|으며|고|으므로)|0\s*건)")

_EXECUTION = {
    RunState.REQUESTED: "검증 대기", RunState.RUNNING: "검증 중", RunState.REJECTED: "검증 거부됨", RunState.COMPLETED: "검증 완료",
    RunState.CANCELLED: "검증 중지됨", RunState.LIMIT_REACHED: "한도 도달로 중단", RunState.FAILED: "검증 실패",
}
_ANALYSIS = {"NOT_STARTED": "분석 전", "STOPPED": "업무 배정에서 중단", "INCOMPLETE": "분석 미완료", "COMPLETE": "분석 완료"}
_AUDIT = {"NOT_DONE": "감찰 미완료", Consistency.CONSISTENT: "감찰 일치", Consistency.UNVERIFIED: "감찰 근거 부족", Consistency.DISPUTED: "감찰 불일치"}
_CONCLUSION = {"NOT_AVAILABLE": "결론 없음", "PROGRAM_ONLY": "프로그램 판정만 있음", "HELD": "결론 보류", "REVIEWABLE": "관리자 검토 전"}
_SEVERITY = [Consistency.CONSISTENT, Consistency.UNVERIFIED, Consistency.DISPUTED]


def _name(agent_id: str) -> str:
    return AGENTS[AgentId(agent_id)].name


def _item(effect: str, source: str, kind: str, text: str, check_id: str | None = None, source_type: str | None = None) -> dict:
    return {"effect": effect, "check_id": check_id, "check_name": check_name(check_id), "source": source, "source_type": source_type, "kind": kind, "text": text}


def review_requests(tasks: list[dict]) -> list[dict]:
    """Roles that asked for a manual check. The flag alone never holds the conclusion."""
    out = []
    for t in tasks:
        payload = t["payload"] or {}
        output = payload.get("output") or {}
        if output.get("manual_review_required") or output.get("review_required"):
            out.append({"agent_id": t["agent_id"], "phase": t["phase"], "source_type": t["source_type"], "limitations": payload.get("limitations") or []})
    return out


def open_items(run: dict, results: list[dict], analysis: dict, audits: list[dict], decision: dict | None, has_report: bool) -> list[dict]:
    """Every recorded gap, with who recorded it and what it does to the conclusion."""
    out = []
    if run["state"] != RunState.COMPLETED:
        out.append(_item(HOLD, "프로그램", "실행", f"실행이 정상 완료되지 않았습니다 ({run['state']}, {run['stop_reason']})."))
    if run["lab_recheck"]["outcome"] in LAB_DOUBT:
        out.append(_item(HOLD, "프로그램", LAB_KIND, run["lab_recheck"]["detail"]))
    for r in results:
        if r["verdict"] in (Verdict.ERROR, Verdict.INCONCLUSIVE):
            out.append(_item(HOLD, "프로그램", "원본 판정", f"{VERDICTS[r['verdict']]}: {r['reason']}", r["check_id"]))
        elif r["verdict"] == Verdict.SKIPPED:
            out.append(_item(LIMIT, "프로그램", "원본 판정", f"{VERDICTS[r['verdict']]}: {r['reason']}", r["check_id"]))
    if not analysis["tasks"]:
        return out
    command = analysis["command"]
    if command["state"] == "STOPPED":
        out.append(_item(HOLD, "프로그램", "업무 배정", command["reason"]))
    missing = [f"{_name(s['agent_id'])} {s['phase']}" for s in command["base_procedure"] if s["state"] != TaskState.COMPLETED]
    if missing:
        out.append(_item(HOLD, "프로그램", "분석 미완료", f"완료되지 않은 단계: {', '.join(missing)}"))
    for a in analysis["assessments"]:
        who = (a["check_id"], a["source_type"])
        if a["status"] != AssessmentStatus.SUPPORTED:
            out.append(_item(HOLD, _name(a["agent_id"]), "근거 부족" if a["status"] == AssessmentStatus.UNVERIFIED else "이견", a["confidence_basis"], *who))
        out += [_item(LIMIT, _name(a["agent_id"]), "미확인", u, *who) for u in a["unknowns"]]
    for audit in audits:
        kind = "최초 감찰" if audit["phase"] == Phase.INITIAL else "후속 대조"
        flagged = [i for i in audit["reviewed_items"] if i["consistency_status"] != Consistency.CONSISTENT]
        out += [_item(HOLD, "배구", kind, f"{i['consistency_status']}: {i['discrepancy_reason'] or audit['discrepancy_reason']}", i["check_id"], audit["source_type"]) for i in flagged]
        if not flagged and audit["consistency_status"] != Consistency.CONSISTENT:
            out.append(_item(HOLD, "배구", kind, f"{audit['consistency_status']}: {audit['discrepancy_reason']}", None, audit["source_type"]))
    if decision and decision["proposed_status"] != ProposedStatus.PROPOSE_REPORT:
        out.append(_item(HOLD, "양광", "진행 제안", f"{decision['proposed_status']}: {decision['reason']}", None, decision["source_type"]))
    if not has_report and not missing:
        out.append(_item(HOLD, "프로그램", "분석 미완료", "곡사정의 보고가 완료되지 않았습니다."))
    for request in review_requests(analysis["tasks"]):
        count = len(request["limitations"])
        why = f"이유는 개별 보고서의 '역할별로 남긴 한계' {count}건에서 확인하세요." if count else "이유를 따로 남기지 않았습니다."
        out.append(_item(REVIEW, _name(request["agent_id"]), _PHASES[request["phase"]], f"관리자가 직접 확인하도록 요청했습니다. {why}", None, request["source_type"]))
    unknowns = sum(len(a["unknowns"]) for a in analysis["assessments"])
    if decision and unknowns and _CLAIMS_NONE.search(decision["reason"]):
        out.append(_item(REVIEW, "프로그램", "진행 제안", f"양광의 이유에는 미검증이 없다고 적혀 있지만 담당자가 남긴 미확인 사항이 {unknowns}건 있습니다.", None, decision["source_type"]))
    return out


def check_effects(results: list[dict], items: list[dict]) -> list[dict]:
    """One row per check: how many gaps it has and how far its verdict can be used."""
    rows = []
    for r in results:
        own = [i for i in items if i["check_id"] == r["check_id"]]
        effect = next((e for e in (HOLD, LIMIT, REVIEW) if any(i["effect"] == e for i in own)), None)
        rows.append({"check_id": r["check_id"], "name": check_name(r["check_id"]), "verdict": r["verdict"], "open_items": len(own), "effect": effect, "effect_label": EFFECT_LABEL[effect]})
    return rows


def _axis(labels: dict, code: str, detail: str) -> dict:
    return {"code": code, "label": labels[code], "detail": detail}


def status(run: dict, analysis: dict, items: list[dict], report_state: str) -> dict:
    """Four separate answers. None of them implies another."""
    steps = analysis["command"]["base_procedure"]
    done = sum(s["state"] == TaskState.COMPLETED for s in steps)
    if not analysis["tasks"]:
        stage = "NOT_STARTED"
    elif analysis["command"]["state"] == "STOPPED":
        stage = "STOPPED"
    else:
        stage = "COMPLETE" if done == len(steps) else "INCOMPLETE"
    phases = {a["phase"]: a["consistency_status"] for a in analysis["audits"] if a["task_state"] == TaskState.COMPLETED}
    both = {Phase.INITIAL, Phase.CROSS_REVIEW} <= set(phases)
    audit = max(phases.values(), key=lambda s: _SEVERITY.index(Consistency(s))) if both else "NOT_DONE"
    m = run["summary"]
    judged = m["pass"] + m["finding"]
    return {
        "execution": _axis(_EXECUTION, run["state"], f"계획 {m['planned']}건 중 {judged}건을 판정했습니다."),
        "analysis": _axis(_ANALYSIS, stage, f"배정 이후 {len(steps)}단계 중 {done}단계를 완료했습니다."),
        "audit": _axis(_AUDIT, audit, "최초 감찰과 후속 대조 중 더 신중한 결과입니다. 감찰 의견과 기록이 맞는지를 뜻하며, 대상이 안전하다는 뜻이 아닙니다." if both else "최초 감찰과 후속 대조가 모두 끝나야 합니다."),
        "conclusion": _axis(_CONCLUSION, *_conclusion(items, report_state)),
    }


def _conclusion(items: list[dict], report_state: str) -> tuple[str, str]:
    holds = [i for i in items if i["effect"] == HOLD]
    limits = [i for i in items if i["effect"] == LIMIT]
    checks = ", ".join(check_name(c) for c in sorted({i["check_id"] for i in limits if i["check_id"]}))
    narrowed = f" {checks}에 범위를 제한하는 사항이 {len(limits)}건 있어, 이 항목의 판정은 관측한 조건에만 적용됩니다." if limits else ""
    if report_state == "NOT_AVAILABLE":
        return "NOT_AVAILABLE", "종료된 검증 기록이 없습니다."
    asks = sum(i["effect"] == REVIEW for i in items)
    asked = f" 관리자 확인 요청이 {asks}건 있습니다." if asks else ""
    doubt = any(i["kind"] == LAB_KIND for i in holds)
    kept = "프로그램의 원본 판정은 기록된 그대로 두지만, 승인한 랩 구성에서 나온 결과인지 확정할 수 없습니다." if doubt else "프로그램의 원본 판정은 그대로 유효합니다."
    if report_state == "PROGRAM_ONLY" and not doubt:
        held = f" 판정하지 못한 사유가 {len(holds)}건 있습니다." if holds else ""
        return "PROGRAM_ONLY", "AI 분석과 감찰 없이 프로그램 판정만 있습니다." + held + narrowed
    if holds:
        return "HELD", f"보류 사유가 {len(holds)}건 있어 결론을 내리지 않습니다. {kept}" + narrowed + asked
    return "REVIEWABLE", "보류 사유는 없지만 확정된 결론이 아닙니다. 관리자가 검토해야 합니다." + narrowed + asked
