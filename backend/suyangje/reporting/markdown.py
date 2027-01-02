"""Masked Markdown export of a composed report (FR-014). Same data as the screen and the JSON export."""

from ..domain.display import PLANS, VERDICTS
from .compose import EFFECT_LABEL


def _pct(value: float | None) -> str:
    return "N/A" if value is None else f"{value * 100:.1f}%"


def _line(text: object) -> str:
    """Recorded text stays on one line, so it can never add a heading or a list item."""
    return " ".join(str(text).split())


def _cell(text: object) -> str:
    return _line(text).replace("|", "\\|")


def _table(head: list[str], rows: list[list[object]]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(_cell, r)) + " |" for r in rows]


def _section(title: str, lines: list[str], empty: str = "- 기록 없음") -> list[str]:
    return ["", f"## {title}", "", *(lines or [empty])]


def _named(name: str, code: str) -> str:
    return name if name == code else f"{name} ({code})"


def verdict(code: str | None) -> str:
    return "N/A" if code is None else _named(VERDICTS[code], code)


def policy_row(run: dict) -> list[object]:
    p = run["policy"]
    return [p["label"], p["criteria_hash"] or "N/A", p["target_config_hash"] or "N/A", p["engine_version"] or "N/A"]


def counts_line(m: dict) -> str:
    return (f"계획 {m['planned']} · 통과 {m['pass']} · 정책 위반 {m['finding']} · 미판정 {m['inconclusive']} · 미실행 {m['skipped']} · 오류 {m['error']}"
            f" · 완료율 {_pct(m['completion_rate'])} · 통과율 {_pct(m['pass_rate'])}")


def comparison_lines(c: dict) -> list[str]:
    return [
        f"- 이전 실행: `{c['previous_run_id']}` ({c['previous_configuration_version']} → {c['current_configuration_version']})",
        f"- 이전 정책: {c['previous_policy']['label']} / 현재 정책: {c['current_policy']['label']}",
        f"- 비교 가능 여부: {c['comparability_label']}{'. ' + _line(c['reason']) if c['reason'] else ''}", f"- 개선 확인율: {_pct(c['improvement_rate'])}", "",
        *_table(["검증 항목", "이전", "현재", "변화"], [[_named(i["name"], i["check_id"]), verdict(i["previous_verdict"]), verdict(i["current_verdict"]), i["change_label"]] for i in c["items"]])]


def render(report: dict) -> str:
    run, m, command = report["run"], report["run"]["summary"], report["command"]
    effects = {c["check_id"]: c["effect_label"] for c in report["check_effects"]}
    out = [
        "# SUYANGJE 보안 정책 검증 보고서", "",
        f"- Run ID: `{run['run_id']}`", f"- 대상: {_named(run['display']['target'], run['target_id'])}",
        f"- 시나리오: {_named(run['display']['scenario'], run['scenario_id'])} v{run['scenario_version']}", f"- 승인 범위: {_line(run['approved_scope_summary'])}", f"- 실행 상태: {run['state']}",
        f"- 시작(UTC): {run['started_at']} / 소요: {run['duration_ms']}ms / 요청: {run['request_count']}건",
        f"- 실행 직후 랩 재대조: {run['lab_recheck']['label']}. {run['lab_recheck']['detail']}",
        f"- 관리자 검토 상태: {report['admin_review']['label']}",
    ]
    axes = [("검증 실행", "execution"), ("AI 분석", "analysis"), ("감찰", "audit"), ("결론", "conclusion")]
    out += _section("1. 상태", _table(["구분", "상태", "설명"], [[name, report["status"][k]["label"], report["status"][k]["detail"]] for name, k in axes]))
    out += _section("2. 확인된 사실 (프로그램 원본 판정)", [
        counts_line(m), "",
        *_table(["검증 항목", "판정", "결론 영향", "이유", "최소 증거", "Evidence ID"], [
            [_named(r["name"], r["check_id"]), verdict(r["verdict"]), effects[r["check_id"]], r["reason"] + (f" 주의: {r['note']}" if r["note"] else ""), "; ".join(e["evidence_summary"] for e in r["evidence"]),
             ", ".join(e["evidence_id"] for e in r["evidence"])] for r in report["results"]]),
    ])
    out += _section("3. 미검증·미확인 사항과 결론 영향", _table(["결론 영향", "항목", "출처", "구분", "내용"], [
        [EFFECT_LABEL[i["effect"]], i["check_name"], i["source"] + (f" ({i['source_type']})" if i["source_type"] else ""), i["kind"], i["text"]]
        for i in report["open_items"]]) if report["open_items"] else [], "- 없음")
    out += _section("4. AI 분석 의견 (원본 사실과 구분)", [
        f"- {_named(a['check_name'], a['check_id'])} [{a['status']}, {a['agent_id']}, {a['source_type']}] {_line(a['assessment_summary'])}" for a in report["ai_opinions"]])
    audits = []
    for a in report["audits"]:
        audits.append(f"- {a['phase']} [{a['consistency_status']}, {a['source_type']}] {_line(a['discrepancy_reason'] or '불일치 없음')}")
        audits += [f"  - {_named(i['check_name'], i['check_id'])} {i['consistency_status']}" for i in a["reviewed_items"]]
    out += _section("5. 독립 감찰", audits, "- 감찰 미완료")
    out += _section("6. 업무 배정과 지휘 제안", [
        f"- 배정 상태: {command['label']}. {_line(command['reason'])}",
        *(f"- 배정 시도 {t['started_at'] or 'N/A'} [{t['state']}, {t['source_type']}] {_line(' '.join(filter(None, (t['error_label'], t['error_reason']))))}".rstrip() for t in command["attempts"]),
        "", *_table(["기본 절차", "단계", "대상 항목", "양광의 배정", "실행 상태"], [
            [s["name"], s["phase"], ", ".join(s["check_names"]), "배정함" if s["proposed"] else "없음", s["state"]] for s in command["base_procedure"]]),
        "", *([f"- 양광의 제안: {report['decision']['proposed_status']} [{report['decision']['source_type']}] {_line(report['decision']['reason'])}"]
              if report["decision"] else ["- 양광의 제안: 기록 없음"]),
    ])
    c = report["comparison"]
    if c:
        out += _section("7. 보완 전후 비교", comparison_lines(c))
    else:
        out += _section("7. 보완 전후 비교", ["- 해당 없음 (재검증 실행이 아님)"])
    out += _section("8. 개선 권고 (직접 보완 후 재검증)", [f"- {r['recommendation_id']} ({_named(r['check_name'], r['check_id'])}): {_line(r['description'])}" for r in report["recommendations"]], "- 없음")
    text = report["agent_report"]
    out += _section("9. 곡사정의 종합 요약 (참고용 AI 문장)", [
        _line(text["summary"]["summary"]), "", *(f"- {_line(x)}" for x in text["caveats"])] if text else [], "- 보고가 완료되지 않음")
    out += _section("10. 역할별로 남긴 한계", [f"- {x['name']} {x['phase']}: {_line(t)}" for x in report["role_limitations"] for t in x["limitations"]])
    out += _section("11. 검증 한계", [f"- {_line(x)}" for x in report["caveats"]])
    out += _section("12. 정책 이력", [
        *_table(["정책 버전", "판정 기준 해시", "대상 구성 해시", "엔진 버전"], [policy_row(run)]), "",
        *(_table(["검증 항목", "실행 계획", "기대 동작"], [[_named(p["name"], p["check_id"]), PLANS[p["status"]], p["expected_behavior"]] for p in report["policy_plan"]])
          if report["policy_plan"] else ["- 실행 당시의 정책이 기록되지 않았습니다."])])
    out += _section("13. 에이전트 호출 기록", _table(["역할", "단계", "출처", "상태", "호출 참조", "모델", "시작(UTC)", "시간(ms)", "입력 토큰", "출력 토큰", "오류"], [
        [t["name"], t["phase"], t["source_type"], t["state"], *(("N/A" if t[k] is None else t[k]) for k in
         ("invocation_ref", "model_label", "started_at", "duration_ms", "input_tokens", "output_tokens")), " ".join(filter(None, (t["error_label"], t["error_reason"])))]
        for t in report["calls"]]) if report["calls"] else [], "- AI 분석 미실행")
    return "\n".join(out) + "\n"
