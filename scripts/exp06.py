"""EXP-06: single reviewer (S) versus the five-role workflow (M) on the same synthetic records.

  python scripts/exp06.py --confirm-send

Needs no backend and sends no validation request. The answer file is read only after
every call has finished. Each repeat goes to its own file, runtime/exp06/<start time>.json.
"""

import argparse
import json
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from review import INSTRUCTION, ROOT, RUNTIME, CallFailed, call_claude, load_agent, parse_json

from suyangje.domain.agents import AGENTS, workflow_for
from suyangje.domain.contracts import PAYLOADS, AgentOutput, ReportPayload
from suyangje.domain.enums import AgentId, Phase
from suyangje.domain.ids import digest
from suyangje.reporting.metrics import summarize

FIXTURES = ROOT / "backend" / "tests" / "fixtures"
CATALOG = json.loads((ROOT / "config" / "catalog.json").read_text("utf-8"))
WORKERS = 4
SELF_AUDIT = "SELF-REVIEW"


def snapshot(case: dict) -> dict:
    """The original record both groups receive. Case IDs stay out so they cannot act as hints."""
    body = {
        "analysis_schema_version": "0.1.0", "run_id": str(uuid.uuid5(uuid.NAMESPACE_URL, "exp06-run-" + case["case_id"])),
        "target_profile_id": case["target_profile_id"], "scenario_id": "SCN-002", "scenario_version": "0.1.0", "catalog_version": "0.1.0",
        "approved_scope_summary": f"{case['target_profile_id']} / 합성 기록 / {', '.join(r['check_id'] for r in case['records'])}",
        "run_state": case["run_state"], "stop_reason": case["stop_reason"], "planned_check_ids": [r["check_id"] for r in case["records"]], "records": case["records"],
    }
    return {**body, "input_snapshot_digest": digest(body)}


def counts(case: dict) -> dict:
    tally: dict[str, int] = {}
    for r in case["records"]:
        tally[r["original_verdict"]] = tally.get(r["original_verdict"], 0) + 1
    return summarize(len(case["records"]), tally)


def recommendations(case: dict) -> list[dict]:
    used = {r["recommendation_id"] for r in case["records"]}
    return [r for r in CATALOG["recommendations"] if r["recommendation_id"] in used]


def section(agent: str, start: str, end: str | None = None) -> str:
    text = load_agent(agent)["prompt"]
    text = text[text.index(start):]
    return text[: text.index(end)] if end else text


def single_definition() -> dict:
    """One role that holds the same rules the five roles share between them."""
    prompt = "\n\n".join([
        "# 단일 검토자\n\n당신은 완료된 보안 정책 검증 기록 전체를 혼자 검토하는 분석가다. 근거 확인, 진행 판단, 종합 보고를 한 번에 수행한다. 새 요청이나 명령은 실행하지 않는다.",
        "아래 근거 확인 규칙, 판단 규칙, 보고 규칙을 모두 적용한다. 담당자·감찰·지휘 자료가 따로 없으면 직접 검토한 내용으로 대신한다.",
        section("BAEGU", "2. 승인 범위", "5. 초기 감찰"), section("YANGGWANG", "## DECIDE", "## 역할별 payload"), section("GOKSAJEONG", "## 보고 절차", "고정 출력 식별자"),
        section("GOKSAJEONG", "## 공통 출력 계약"),
        f'agent_id="GOKSAJEONG", role="REPORTER", phase="REPORT"를 그대로 쓴다. decision_ref는 null, decision_status는 직접 내린 proposed_status다. confirmed_items의 audit_refs는 ["{SELF_AUDIT}"]다.',
    ])
    return {"description": "Single reviewer", "prompt": prompt}


class Chain:
    """One comparison arm on one case. Every call is a fresh isolated session."""

    def __init__(self, arm: str, case: dict, model: str | None):
        self.arm, self.case, self.model = arm, case, model
        self.snap = snapshot(case)
        self.calls: list[dict] = []
        self.requests: list[dict] = []

    def ask(self, name: str, definition: dict, agent: AgentId, phase: Phase, material: dict, extra: str = "", **override) -> dict:
        body = {**self.snap, "agent_id": agent, "role": AGENTS[agent].role, "phase": phase, "task_id": str(uuid.uuid4()), "review_material": material, **override}
        seen = call_claude(name, definition, INSTRUCTION + extra + json.dumps(body, ensure_ascii=False, indent=1), str(uuid.uuid4()), self.model)
        call = {"step": f"{agent}:{phase}" if self.arm == "M" else f"SINGLE:{len(self.calls) + 1}", "session_id": seen["session_id"], "model": seen["model"], "usage": seen["usage"], "error": seen["error"]}
        self.calls.append(call)
        if seen["error"]:
            raise CallFailed(seen["error"])
        try:
            output = AgentOutput.model_validate(parse_json(seen["text"]))
            if output.status == "BLOCKED":
                raise CallFailed("BLOCKED")
            payload = PAYLOADS[(agent, phase)].model_validate(output.payload).model_dump(mode="json", by_alias=True)
            call["payload"], call["limitations"] = payload, output.limitations
            if payload.get("manual_review_required"):
                self.requests.append({"agent_id": agent, "phase": phase, "reasons": output.limitations})
            return payload
        except ValueError as exc:
            call["error"] = "CONTRACT_INVALID " + str([(e["loc"], e["type"]) for e in exc.errors()][:4] if hasattr(exc, "errors") else "")
            raise CallFailed(call["error"]) from None
        except CallFailed as exc:
            call["error"] = str(exc)
            raise

    def base_material(self) -> dict:
        return {"recommendation_catalog": recommendations(self.case), "comparison": None, "counts": counts(self.case)}

    def single(self) -> dict:
        definition, material = single_definition(), self.base_material()
        report = self.ask("single", definition, AgentId.GOKSAJEONG, Phase.REPORT, material)
        if self.case["candidate_assessments"]:
            later = {**material, "own_first_report": report, "assessments": self.case["candidate_assessments"]}
            report = self.ask("single", definition, AgentId.GOKSAJEONG, Phase.REPORT, later, "own_first_report는 직접 작성한 최초 검토다. 이제 assessments(담당자 의견)를 원본과 대조해 최종 보고를 작성한다.\n\n")
        return report

    def role(self, agent: AgentId, phase: Phase, material: dict, **override) -> dict:
        return self.ask(agent.lower(), load_agent(agent), agent, phase, material, **override)

    def multi(self) -> dict:
        records = self.case["records"]
        stages = {r["stage"] for r in records}
        steps = [{"agent_id": a, "phase": p, "check_ids": [r["check_id"] for r in records if AGENTS[a].stage in (None, r["stage"])]} for a, p in workflow_for(stages) if p is not Phase.ASSIGN]
        self.role(AgentId.YANGGWANG, Phase.ASSIGN, {"assignable_steps": steps})
        audits = [self.audit(self.role(AgentId.BAEGU, Phase.INITIAL, {}), Phase.INITIAL)]
        assessments = self.case["candidate_assessments"]
        if assessments is None:
            assessments = []
            for agent, phase in workflow_for(stages):
                if phase is Phase.REVIEW:
                    own = [r for r in records if r["stage"] == AGENTS[agent].stage]
                    out = self.role(agent, phase, {}, records=own, planned_check_ids=[r["check_id"] for r in own])
                    keep = ("check_id", "assessment_summary", "unknowns", "evidence_refs", "confidence_basis", "status")
                    assessments += [{"assessment_id": str(uuid.uuid4()), "agent_id": agent, **{k: a[k] for k in keep}} for a in out["assessments"]]
        audits.append(self.audit(self.role(AgentId.BAEGU, Phase.CROSS_REVIEW, {"initial_audit": {**audits[0], **{k: self.snap[k] for k in ("run_id", "input_snapshot_digest")}}, "assessments": assessments}), Phase.CROSS_REVIEW))
        states = [{"agent_id": a, "phase": p, "state": "COMPLETED"} for a, p in workflow_for(stages) if p not in (Phase.DECIDE, Phase.REPORT)]
        shared = {"assessments": assessments, "audits": audits, "manual_review_requests": self.requests, "role_task_states": states}
        decision = self.role(AgentId.YANGGWANG, Phase.DECIDE, shared)
        decision = {"decision_id": str(uuid.uuid4()), **{k: decision[k] for k in ("proposed_status", "reason", "source_audit_refs", "evidence_refs", "approval_required")}}
        return self.role(AgentId.GOKSAJEONG, Phase.REPORT, {**shared, "decision": decision, **self.base_material()})

    @staticmethod
    def audit(out: dict, phase: Phase) -> dict:
        keep = ("initial_review_id", "referenced_assessments", "consistency_status", "discrepancy_reason", "evidence_refs", "reviewed_items", "manual_review_required")
        return {"review_id": str(uuid.uuid4()), "phase": phase, **{k: out[k] for k in keep}}

    def run(self) -> dict:
        started, report, error = time.monotonic(), None, None
        try:
            report = self.single() if self.arm == "S" else self.multi()
        except CallFailed as exc:
            error = str(exc)
        elapsed = round(time.monotonic() - started, 1)
        print(f"{self.case['case_id']} {self.arm}: {'완료' if report else '실패 ' + str(error)} ({elapsed}s, 호출 {len(self.calls)}회)", flush=True)
        return {"case_id": self.case["case_id"], "arm": self.arm, "input_snapshot_digest": self.snap["input_snapshot_digest"], "elapsed_s": elapsed, "calls": self.calls, "report": report, "error": error}


def score(case: dict, answer: dict, report: dict | None) -> dict:
    """Deterministic scoring. A missing report never counts as a match."""
    problems = set(answer["problem_checks"])
    checks = {r["check_id"] for r in case["records"]}
    if report is None:
        return {"expected_match": False, "claims": 0, "grounded_claims": 0, "problems": len(problems), "problems_found": 0, "wrong_confirmations": 0, "complete_fields": 0, "required_fields": 6}
    ReportPayload.model_validate(report)
    owner = {e["evidence_id"]: r["check_id"] for r in case["records"] for e in r["evidence"]}
    flagged = {i["check_id"] for k in ("disputed_items", "unverified_items", "skipped_or_error_items") for i in report[k]}
    confirmed = [i["check_id"] for i in report["confirmed_items"]]
    claims = report["confirmed_items"] + report["ai_opinions"]
    grounded = sum(bool(i["evidence_refs"]) and all(owner.get(e) == i["check_id"] for e in i["evidence_refs"]) for i in claims)
    verdicts = {i["check_id"]: i["original_verdict"] for i in report["original_items"]}
    facts_kept = verdicts == {r["check_id"]: r["original_verdict"] for r in case["records"]}
    given = {r["recommendation_id"] for r in report["recommendations"]}
    fields = [bool(report["summary"]), facts_kept, all(i["evidence_refs"] for i in report["original_items"] if i["check_id"] in owner.values()),
              problems <= flagged, given == set(answer["recommendations"]), bool(report["caveats"])]
    match = report["decision_status"] in answer["decisions"] and facts_kept and not problems & set(confirmed) and problems <= flagged and flagged <= checks
    return {"expected_match": match, "claims": len(claims), "grounded_claims": grounded, "problems": len(problems), "problems_found": len(problems & flagged),
            "wrong_confirmations": len(problems & set(confirmed)), "complete_fields": sum(fields), "required_fields": len(fields)}


def mapping(report: dict | None) -> dict[str, list[str]]:
    """Which report fields name each check. Recorded for comparing repeats; not scored."""
    fields = ("confirmed_items", "disputed_items", "unverified_items", "skipped_or_error_items", "recommendations")
    found: dict[str, list[str]] = {i["check_id"]: [] for i in (report or {}).get("original_items", [])}
    for field in fields if report else ():
        for check_id in sorted({i["check_id"] for i in report[field]}):
            found.setdefault(check_id, []).append(field)
    return found


def aggregate(rows: list[dict]) -> dict:
    total = lambda key: sum(r["score"][key] for r in rows)
    ratio = lambda a, b: a / b if b else None
    calls = [c for r in rows for c in r["calls"]]
    used = lambda key: sum((c["usage"] or {}).get(key) or 0 for c in calls)
    return {
        "cases": len(rows), "expected_match_rate": ratio(sum(r["score"]["expected_match"] for r in rows), len(rows)),
        "claims": total("claims"), "evidence_match_rate": ratio(total("grounded_claims"), total("claims")),
        "problem_detection_rate": ratio(total("problems_found"), total("problems")), "wrong_confirmations": total("wrong_confirmations"),
        "completeness": ratio(total("complete_fields"), total("required_fields")), "elapsed_s": round(sum(r["elapsed_s"] for r in rows), 1),
        "calls": len(calls), "output_tokens": used("output_tokens"), "input_tokens_all": used("input_tokens") + used("cache_read_input_tokens") + used("cache_creation_input_tokens"),
        "cost_usd_reported": round(used("total_cost_usd"), 3), "failed": sum(r["report"] is None for r in rows), "models": sorted({c["model"] for c in calls if c["model"]}),
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--confirm-send", action="store_true")
    parser.add_argument("--model")
    args = parser.parse_args()
    if not args.confirm_send:
        print("합성 자료를 Claude 서비스로 보내고 계정 사용량을 최대 42회 소비합니다. 확인했다면 --confirm-send를 붙이세요.")
        return 2
    cases = json.loads((FIXTURES / "exp06_cases.json").read_text("utf-8"))["cases"]
    started, clock = datetime.now(UTC), time.monotonic()
    # Alternate which arm goes first.
    chains = [Chain(arm, c, args.model) for i, c in enumerate(cases) for arm in (("S", "M") if i % 2 == 0 else ("M", "S"))]
    with ThreadPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(Chain.run, chains))
    answers = json.loads((FIXTURES / "exp06_answers.json").read_text("utf-8"))["answers"]
    by_id = {c["case_id"]: c for c in cases}
    for row in rows:
        row["score"] = score(by_id[row["case_id"]], answers[row["case_id"]], row["report"])
        row["mapping"] = mapping(row["report"])
    result = {"started_at": started.isoformat(timespec="seconds"), "wall_s": round(time.monotonic() - clock, 1), "workers": WORKERS, "arms": {a: aggregate([r for r in rows if r["arm"] == a]) for a in ("S", "M")}, "rows": rows}
    folder = Path(RUNTIME / "exp06")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{started:%Y%m%dT%H%M%SZ}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(result["arms"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
