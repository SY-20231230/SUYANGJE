"""Markdown form of the integrated report. Same data as the screen and the JSON file."""

from .compose import EFFECT_LABEL
from .markdown import _line, _named, _pct, _section, _table, comparison_lines, counts_line, policy_row, verdict


def render_integrated(data: dict) -> str:
    chosen = {s["slot"]: s for s in data["selection"]["targets"]}
    present = [t for t in data["targets"] if t["run"]]
    out = ["# SUYANGJE 통합 보안 검증 보고서", "", f"- 실행 선택 기준: {data['selection']['rule']}",
           f"- 보완 전후 시나리오: {_named(data['selection']['scenario_label'], data['selection']['scenario_id'])}",
           f"- 관리자 검토 상태: {data['admin_review']['label']}. {data['admin_review']['detail']}"]

    lines = _table(["대상", "Run ID", "선택 이유", "검증 실행", "AI 분석", "감찰", "결론"], [
        [_named(t["label"], t["target_id"]), chosen[t["slot"]]["run_id"] or "N/A", chosen[t["slot"]]["rule_label"],
         *([t["status"][k]["label"] for k in ("execution", "analysis", "audit", "conclusion")] if t["run"] else ["N/A"] * 4)] for t in data["targets"]])
    notes = [f"- {s['label']}: {_line(n)}" for s in data["selection"]["targets"] for n in s["notes"]]
    out += _section("1. 대상별 상태", lines + (["", *notes] if notes else []))

    results: list[str] = []
    for t in present:
        run, calls = t["run"], t["agent_calls"]
        results += ["", f"### {t['label']}", "", f"- 시나리오: {_named(run['display']['scenario'], run['scenario_id'])} v{run['scenario_version']}", f"- {counts_line(run['summary'])}",
                    f"- 시작(UTC): {run['started_at']} / 소요: {'N/A' if run['duration_ms'] is None else str(run['duration_ms']) + 'ms'}",
                    f"- 실행 직후 랩 재대조: {run['lab_recheck']['label']}",
                    f"- {run['ai']['label']} / 호출 기록 {calls['total']}건 (실제 호출 {calls['actual']}, 완료 {calls['completed']}, 실패 {calls['failed']}, 보류 {calls['held']})",
                    f"- 결론: {_line(t['status']['conclusion']['detail'])}", "",
                    *_table(["검증 항목", "판정", "결론 영향", "이유", "최소 증거", "Evidence ID"], [
                        [_named(r["name"], r["check_id"]), verdict(r["verdict"]), r["effect_label"], r["reason"] + (f" 주의: {r['note']}" if r["note"] else ""),
                         "; ".join(e["evidence_summary"] for e in r["evidence"]), ", ".join(e["evidence_id"] for e in r["evidence"])] for r in t["results"]])]
        if t["decision_conflict"]:
            results += ["", "- 프로그램이 확인한 보류 사유와 양광의 제안이 달라 결론을 보류합니다."]
    out += _section("2. 대상별 검증 결과", results[1:])

    items = [[t["label"], EFFECT_LABEL[i["effect"]], i["check_name"], i["source"] + (f" ({i['source_type']})" if i["source_type"] else ""), i["kind"], i["text"]]
             for t in present for i in t["open_items"]]
    out += _section("3. 미확인 사항과 결론 영향", _table(["대상", "결론 영향", "항목", "출처", "구분", "내용"], items) if items else [], "- 없음")

    c = data["comparison"]
    out += _section("4. 보완 전후 비교", [f"- 실행 관계: {c['relation_label']}. {c['relation_detail']}", *(comparison_lines(c["result"]) if c["result"] else [f"- 개선 확인율: {_pct(None)}"])])
    out += _section("5. 개선 권고 (직접 보완 후 재검증)", [
        f"- {t['label']}: {r['recommendation_id']} ({_named(r['check_name'], r['check_id'])}) {_line(r['description'])}" for t in present for r in t["recommendations"]], "- 없음")
    out += _section("6. 사용한 실행과 정책 버전", _table(["대상", "Run ID", "구성 버전", "시나리오 버전", "정책 버전", "판정 기준 해시", "대상 구성 해시", "엔진 버전"], [
        [t["label"], t["run"]["run_id"], t["run"]["configuration_version"], t["run"]["scenario_version"], *policy_row(t["run"])] for t in present]))
    out += _section("7. 범위와 한계", [f"- {_line(x)}" for x in data["caveats"]])
    return "\n".join(out) + "\n"
