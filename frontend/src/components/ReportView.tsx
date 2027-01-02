import type { Report, StatusAxis } from "../types/api";
import { CallTable } from "./CallTable";
import { CommandPanel } from "./CommandPanel";
import { ComparisonTable } from "./ComparisonTable";
import { PolicyPanel } from "./PolicyPanel";
import { AUDIT, DECISION, EFFECT, OPINION, PHASE, SOURCE, VERDICT, effectTone, kst, recheckTone, statusTone } from "./format";
import { Badge, Empty, Notice, Panel, RunFigures } from "./ui";

const AXES: [StatusAxis, string][] = [["execution", "검증 실행"], ["analysis", "AI 분석"], ["audit", "감찰"], ["conclusion", "결론"]];

/** Renders the server's report as is. No status, count or gap is worked out here. */
export function ReportView({ report: r }: { report: Report }) {
  const effects = Object.fromEntries(r.check_effects.map((c) => [c.check_id, c]));
  return (
    <>
      <Panel title="상태" aside={<Badge of={[`관리자 검토: ${r.admin_review.label}`, "mute"]} code={r.admin_review.code} />}>
        <dl className="status-axes">{AXES.map(([key, name]) => (
          <div key={key}><dt>{name}</dt><dd><Badge of={[r.status[key].label, statusTone(r.status[key].code)]} code={r.status[key].code} /></dd>{key !== "conclusion" && <p>{r.status[key].detail}</p>}</div>
        ))}</dl>
        <Notice tone={statusTone(r.status.conclusion.code)}>{r.status.conclusion.detail}</Notice>
        {r.decision_conflict && <Notice tone="bad">프로그램이 확인한 보류 사유와 양광의 제안이 달라 결론을 보류합니다.</Notice>}
      </Panel>

      <Panel title="검증 범위" aside={<code title="Run ID">{r.run.run_id}</code>}>
        <p className="lead"><strong>{r.run.display.target}</strong> {r.run.display.scenario} <span className="dim">{kst(r.run.started_at)} 시작</span></p>
        <RunFigures run={r.run} />
        <p><Badge of={[`실행 직후 랩 재대조: ${r.run.lab_recheck.label}`, recheckTone(r.run.lab_recheck.outcome)]} code={r.run.lab_recheck.outcome ?? undefined} /> <span className="dim">{r.run.lab_recheck.detail}</span></p>
        <details><summary>승인 범위 원문</summary><p className="dim">{r.run.approved_scope_summary}</p></details>
      </Panel>

      <Panel title="확인된 사실" aside={<span className="dim">프로그램 원본 판정</span>}>
        {r.results.length === 0 ? <Empty>점검 기록이 없습니다.</Empty> : (
          <div className="scroll"><table>
            <thead><tr><th>검증 항목</th><th>판정</th><th>결론 영향</th><th>이유</th><th>최소 증거</th></tr></thead>
            <tbody>{r.results.map((x) => (
              <tr key={x.check_id}>
                <td className="nowrap" title={x.check_id}>{x.name}</td><td><Badge of={VERDICT[x.verdict]} code={x.verdict} /></td>
                <td className="nowrap"><Badge of={[effects[x.check_id].effect_label, effectTone(effects[x.check_id].effect)]} />{effects[x.check_id].open_items > 0 && <small> {effects[x.check_id].open_items}건</small>}</td>
                <td>{x.reason}{x.note && <small className="block">주의: {x.note}</small>}</td><td>{x.evidence.map((e) => <span key={e.evidence_id} title={e.evidence_id}>{e.evidence_summary}</span>)}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </Panel>

      <Panel title="미검증·미확인 사항과 결론 영향" aside={<span className="dim">{r.open_items.length}건</span>}>
        {r.open_items.length === 0 ? <Empty>기록된 미검증 또는 미확인 사항이 없습니다.</Empty> : (
          <div className="scroll"><table>
            <thead><tr><th>결론 영향</th><th>항목</th><th>출처</th><th>구분</th><th>내용</th></tr></thead>
            <tbody>{r.open_items.map((i, n) => (
              <tr key={n}>
                <td className="nowrap"><Badge of={[EFFECT[i.effect], effectTone(i.effect)]} code={i.effect} /></td><td className="nowrap" title={i.check_id ?? undefined}>{i.check_name}</td>
                <td className="nowrap">{i.source} {i.source_type && <Badge of={SOURCE[i.source_type]} code={i.source_type} />}</td><td className="nowrap">{i.kind}</td><td className="wide">{i.text}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </Panel>

      <Panel title="AI 분석 의견">
        {r.ai_opinions.length === 0 ? <Empty>분석 기록이 없습니다.</Empty> : <ul className="plain">{r.ai_opinions.map((o) => <li key={o.assessment_id}><strong title={o.check_id}>{o.check_name}</strong> <Badge of={OPINION[o.status]} code={o.status} /> <Badge of={SOURCE[o.source_type]} code={o.source_type} /> {o.assessment_summary}</li>)}</ul>}
      </Panel>

      <Panel title="독립 감찰">
        {r.audits.length === 0 ? <Empty>감찰 미완료</Empty> : <ul className="plain">{r.audits.map((a) => (
          <li key={a.review_id}><strong>배구 {PHASE[a.phase]}</strong> <Badge of={AUDIT[a.consistency_status]} code={a.consistency_status} /> <Badge of={SOURCE[a.source_type]} code={a.source_type} /> {a.discrepancy_reason ?? "불일치 없음"}
            <small className="block">{a.reviewed_items.map((i) => `${i.check_name} ${AUDIT[i.consistency_status][0]}`).join(", ")}</small></li>
        ))}</ul>}
      </Panel>

      <CommandPanel command={r.command} />
      <Panel title="양광의 진행 제안" aside={r.decision && <><Badge of={SOURCE[r.decision.source_type]} code={r.decision.source_type} /><Badge of={DECISION[r.decision.proposed_status]} code={r.decision.proposed_status} /></>}>
        {r.decision ? <p>{r.decision.reason}</p> : <Empty>기록이 없습니다.</Empty>}
      </Panel>

      {r.comparison && <Panel title="보완 전후 비교"><ComparisonTable comparison={r.comparison} /></Panel>}
      <Panel title="개선 권고" aside={<span className="dim">관리자가 직접 적용한 뒤 재검증</span>}>
        {r.recommendations.length === 0 ? <Empty>연결된 권고가 없습니다.</Empty> : <ul className="plain">{r.recommendations.map((x) => <li key={x.recommendation_id}><strong title={`${x.check_id}, ${x.recommendation_id}`}>{x.check_name}</strong> {x.description}</li>)}</ul>}
      </Panel>

      <Panel title="곡사정의 종합 요약" aside={<>{r.agent_report && <><Badge of={SOURCE[r.agent_report.source_type]} code={r.agent_report.source_type} /><span className="dim">{kst(r.agent_report.created_at)}</span></>}<span className="dim">참고용 AI 문장</span></>}>
        {r.agent_report ? <><p>{r.agent_report.summary.summary}</p>{r.agent_report.caveats.length > 0 && <ul>{r.agent_report.caveats.map((c) => <li key={c}>{c}</li>)}</ul>}</> : <Empty>곡사정의 보고가 완료되지 않았습니다.</Empty>}
      </Panel>
      {r.role_limitations.length > 0 && (
        <Panel title="역할별로 남긴 한계">{r.role_limitations.map((x, n) => (
          <details key={n}><summary>{x.name} {PHASE[x.phase]} ({x.limitations.length}건)</summary><ul>{x.limitations.map((t) => <li key={t}>{t}</li>)}</ul></details>
        ))}</Panel>
      )}
      <Panel title="에이전트 호출 기록" aside={<span className="dim">{r.run.ai.label}</span>}>{r.calls.length === 0 ? <Empty>호출 기록이 없습니다.</Empty> : <CallTable calls={r.calls} />}</Panel>
      <PolicyPanel run={r.run} plan={r.policy_plan} />
      <Panel title="검증 한계"><ul>{r.caveats.map((c) => <li key={c}>{c}</li>)}</ul></Panel>
    </>
  );
}
