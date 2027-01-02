"""Synthetic agent outputs. Always imported as SIMULATED or MANUAL, never as ACTUAL."""

import json
import uuid

from suyangje.domain.agents import WORKFLOW
from suyangje.domain.ids import digest

STEPS = [("YANGGWANG", "ASSIGN"), ("BAEGU", "INITIAL"), ("MAEKCHEOLJANG", "REVIEW"), ("UMUNSUL", "REVIEW"),
         ("BAEGU", "CROSS_REVIEW"), ("YANGGWANG", "DECIDE"), ("GOKSAJEONG", "REPORT")]


def _evidence(record):
    return [e["evidence_id"] for e in record["evidence"]]


def payload(inp, consistency="CONSISTENT", proposed="PROPOSE_REPORT"):
    agent, phase, records, m = inp["agent_id"], inp["phase"], inp["records"], inp["review_material"]
    all_ev = [e for r in records for e in _evidence(r)]
    reason = None if consistency == "CONSISTENT" else "합성 불일치"
    if phase == "ASSIGN":
        kinds = {"INITIAL": "ORIGINAL_ONLY", "REVIEW": "STAGE_RECORDS", "CROSS_REVIEW": "AUDIT_COMPARISON"}
        return {"assignments": [{**s, "input_kind": kinds.get(s["phase"], "VERIFIED_SUMMARY"), "reason": "기본 절차"} for s in m["assignable_steps"]],
                "skipped_roles": [], "blockers": [], "approval_required": False}
    if phase == "REVIEW":
        return {"assessments": [{"assessment_id": None, "check_id": r["check_id"], "original_verdict": r["original_verdict"], "assessment_summary": "합성 의견",
                                 "evidence_refs": _evidence(r), "unknowns": [], "status": "SUPPORTED", "confidence_basis": "합성 근거", "recommendation_ids": []} for r in records],
                "missing_check_ids": [], "review_required": False}
    if agent == "BAEGU":
        cross = phase == "CROSS_REVIEW"
        return {"audit_id": None, "initial_review_id": m["initial_audit"]["review_id"] if cross else None,
                "referenced_assessments": [a["assessment_id"] for a in m["assessments"]] if cross else [],
                "consistency_status": consistency, "discrepancy_reason": reason, "evidence_refs": all_ev,
                "reviewed_items": [{"check_id": r["check_id"], "original_verdict": r["original_verdict"], "consistency_status": consistency,
                                    "discrepancy_reason": reason, "evidence_refs": _evidence(r)} for r in records],
                "manual_review_required": consistency != "CONSISTENT", "independence_limit": "동일 증거 기반"}
    if phase == "DECIDE":
        return {"decision_id": None, "proposed_status": proposed, "reason": "합성 판단", "source_audit_refs": [a["review_id"] for a in m["audits"]],
                "evidence_refs": all_ev, "disputed_check_ids": [], "unverified_check_ids": sorted({a["check_id"] for a in m["assessments"] if a["unknowns"]}), "pending_approved_check_ids": [], "approval_required": proposed == "HOLD"}
    ok = {i["check_id"] for a in m["audits"] if a["phase"] == "CROSS_REVIEW" for i in a["reviewed_items"] if i["consistency_status"] == "CONSISTENT"}
    audits = [a["review_id"] for a in m["audits"]]
    base = [{"check_id": r["check_id"], "original_verdict": r["original_verdict"], "evidence_refs": _evidence(r), "reason": r["reason"]} for r in records]
    return {"report_id": None, "summary": "합성 요약", "decision_ref": m["decision"] and m["decision"]["decision_id"],
            "decision_status": m["decision"] and m["decision"]["proposed_status"], "original_items": base,
            "confirmed_items": [{"check_id": r["check_id"], "claim": "합성 사실", "evidence_refs": _evidence(r), "audit_refs": audits} for r in records if r["check_id"] in ok],
            "ai_opinions": [], "disputed_items": [], "skipped_or_error_items": [b for b in base if b["original_verdict"] in ("SKIPPED", "ERROR")],
            "unverified_items": [{"check_id": a["check_id"], "reason": " / ".join(a["unknowns"]), "evidence_refs": a["evidence_refs"]} for a in m["assessments"] if a["unknowns"]],
            "recommendations": [{"check_id": r["check_id"], "recommendation_id": r["recommendation_id"], "description": "합성", "evidence_refs": _evidence(r)}
                                                        for r in records if r["recommendation_id"]],
            "comparison": None, "counts": m["counts"], "source_refs": all_ev, "caveats": ["합성 자료"]}


def envelope(inp, *, source="SIMULATED", status="COMPLETED", ref=None, **kw):
    task_id = str(uuid.uuid4())
    head = {k: inp[k] for k in ("analysis_schema_version", "run_id", "scenario_id", "scenario_version", "catalog_version", "input_snapshot_digest", "agent_id", "role", "phase")}
    return {"task": {"task_id": task_id, "agent_id": inp["agent_id"], "phase": inp["phase"], "source_type": source, "invocation_ref": ref,
                     "started_at": "2026-01-01T00:00:00Z", "finished_at": "2026-01-01T00:00:01Z", "input_snapshot_digest": inp["input_snapshot_digest"]},
            "output": {**head, "task_id": task_id, "status": status, "payload": payload(inp, **kw), "limitations": []}}


def role_input(h, run_id, agent, phase, status=200):
    return h.get(f"/runs/{run_id}/analysis-input?agent_id={agent}&phase={phase}", status)


def submit(h, run_id, env, status=201):
    return h.post(f"/runs/{run_id}/analysis-import", env, status).json()


def assign(h, run_id):
    submit(h, run_id, envelope(role_input(h, run_id, "YANGGWANG", "ASSIGN")))


def review_all(h, run_id, steps=None, **per_phase):
    analysis = h.get(f"/runs/{run_id}/analysis")
    done = {(t["agent_id"], t["phase"]) for t in analysis["tasks"] if t["state"] == "COMPLETED"}
    unneeded = {(a["agent_id"], s["phase"]) for a in analysis["agents"] for s in a["steps"] if s["state"] == "NOT_APPLICABLE"}
    for agent, phase in steps or [s for s in WORKFLOW if s not in unneeded]:
        if (agent, phase) in done:
            continue
        submit(h, run_id, envelope(role_input(h, run_id, agent, phase), **per_phase.get(phase, {})))


def observe(h, env, inp, **changes):
    """Write a call log the way scripts/review.py does (test double for the ACTUAL checks)."""
    t = env["task"]
    folder = h.runtime / "observations"
    folder.mkdir(exist_ok=True)
    log = {"session_id": t["invocation_ref"], "agent_id": t["agent_id"], "phase": t["phase"], "task_id": t["task_id"], "tools": [], "mcp_servers": [],
           "input_digest": digest(inp), "output_digest": digest(env["output"]) if env["output"] else None, "claude_code_version": "test", **changes}
    (folder / f"{t['invocation_ref']}.json").write_text(json.dumps(log), "utf-8")
