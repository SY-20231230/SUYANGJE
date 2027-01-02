import { Link } from "react-router-dom";
import type { Integrated, IntegratedTarget, SelectedRun } from "../types/api";
import { ComparisonTable } from "./ComparisonTable";
import { Hash, PolicyBadge } from "./PolicyPanel";
import { EFFECT, SOURCE, VERDICT, duration, effectTone, kst, percent, recheckTone, shortId, statusTone } from "./format";
import { Badge, Empty, Notice, Panel, VerdictBar } from "./ui";

function TargetCard({ target: t, selected: s, link }: { target: IntegratedTarget; selected: SelectedRun; link: string }) {
  if (!t.run) return <article className="target"><h3>{t.label}</h3><Empty>{s.rule_label}</Empty></article>;
  const calls = t.agent_calls;
  return (
    <article className="target">
      <header><h3 title={t.target_id}>{t.label}</h3><Link to={link}>자세히</Link></header>
      <p className="dim">{t.run.display.scenario} · {kst(t.run.started_at)} · <Link className="mono" to={`/runs/${t.run.run_id}`} title={t.run.run_id}>{shortId(t.run.run_id)}</Link></p>
      <VerdictBar summary={t.run.summary} />
      <dl className="mini">
        <div><dt>완료율</dt><dd>{percent(t.run.summary.completion_rate)}</dd></div><div><dt>통과율</dt><dd>{percent(t.run.summary.pass_rate)}</dd></div><div><dt>실행 시간</dt><dd>{duration(t.run.duration_ms)}</dd></div>
      </dl>
      <dl className="pairs">
        <dt>AI 분석</dt><dd>{t.run.ai.label}<small className="block">실제 호출 {calls.actual}건, 완료 {calls.completed}, 실패 {calls.failed}, 보류 {calls.held}</small></dd>
        <dt>랩 재대조</dt><dd title={t.run.lab_recheck.detail}><Badge of={[t.run.lab_recheck.label, recheckTone(t.run.lab_recheck.outcome)]} code={t.run.lab_recheck.outcome ?? undefined} /></dd>
        <dt>독립 감찰</dt><dd><Badge of={[t.status.audit.label, statusTone(t.status.audit.code)]} code={t.status.audit.code} /></dd>
        <dt>결론</dt><dd><Badge of={[t.status.conclusion.label, statusTone(t.status.conclusion.code)]} code={t.status.conclusion.code} /></dd>
      </dl>
      {t.decision_conflict && <Notice tone="bad">보류 사유와 양광의 제안이 달라 결론을 보류합니다.</Notice>}
      <p className="dim">선택: {s.rule_label}</p>
      {s.notes.length > 0 && <ul className="dim">{s.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
    </article>
  );
}

/** Renders the server's integrated report as is. Nothing is added up or judged here. */
export function IntegratedView({ report: r, linkTo }: { report: Integrated; linkTo: (slot: IntegratedTarget["slot"]) => string }) {
  const present = r.targets.filter((t) => t.run !== null);
  const items = present.flatMap((t) => t.open_items.map((item) => ({ t, item })));
  const checks = [...new Map(present.flatMap((t) => t.results.map((x) => [x.check_id, x.name] as const))).entries()].sort(([a], [b]) => a.localeCompare(b));
  const c = r.comparison;
  return (
    <>
      <div className="targets">{r.targets.map((t, n) => <TargetCard key={t.slot} target={t} selected={r.selection.targets[n]} link={linkTo(t.slot)} />)}</div>
      <Notice>{r.caveats[0]}</Notice>

      <Panel title="항목별 판정" aside={<span className="dim">프로그램 원본 판정</span>}>
        {checks.length === 0 ? <Empty>표시할 실행이 없습니다.</Empty> : (
          <div className="scroll"><table>
            <thead><tr><th>검증 항목</th>{present.map((t) => <th key={t.slot}>{t.label}</th>)}</tr></thead>
            <tbody>{checks.map(([id, name]) => (
              <tr key={id}><td title={id}>{name}</td>{present.map((t) => {
                const x = t.results.find((q) => q.check_id === id);
                return <td key={t.slot}>{x ? <details><summary><Badge of={VERDICT[x.verdict]} code={x.verdict} /></summary><small className="block">{x.reason}</small>{x.note && <small className="block">주의: {x.note}</small>}{x.evidence.map((e) => <small key={e.evidence_id} className="block" title={e.evidence_id}>증거: {e.evidence_summary}</small>)}</details> : <span className="dim">범위 밖</span>}</td>;
              })}</tr>
            ))}</tbody>
          </table></div>
        )}
      </Panel>

      <Panel title="보완 전후 비교" aside={<Badge of={[c.relation_label, c.linked ? "info" : "mute"]} />}>
        <p className="dim">{c.relation_detail}</p>
        {c.result && <ComparisonTable comparison={c.result} />}
      </Panel>

      <Panel title="미확인 사항과 결론 영향" aside={<span className="dim">{items.length}건</span>}>
        {items.length === 0 ? <Empty>기록된 미확인 사항이 없습니다.</Empty> : present.map((t) => t.open_items.length > 0 && (
          <details key={t.slot} open={t.open_items.some((i) => i.effect === "HOLD")}>
            <summary>{t.label} {t.open_items.length}건 <small>결론 보류 {t.open_items.filter((i) => i.effect === "HOLD").length}, 적용 범위 제한 {t.open_items.filter((i) => i.effect === "LIMIT").length}, 관리자 확인 요청 {t.open_items.filter((i) => i.effect === "REVIEW").length}</small></summary>
            <p className="dim">{t.status.conclusion.detail}</p>
            <div className="scroll"><table>
              <thead><tr><th>결론 영향</th><th>항목</th><th>출처</th><th>내용</th></tr></thead>
              <tbody>{t.open_items.map((i, n) => (
                <tr key={n}><td className="nowrap"><Badge of={[EFFECT[i.effect], effectTone(i.effect)]} code={i.effect} /></td><td className="nowrap" title={i.check_id ?? undefined}>{i.check_name}</td>
                  <td className="nowrap">{i.source} {i.source_type && <Badge of={SOURCE[i.source_type]} code={i.source_type} />}<small className="block">{i.kind}</small></td><td className="wide">{i.text}</td></tr>
              ))}</tbody>
            </table></div>
          </details>
        ))}
      </Panel>

      <Panel title="개선 권고" aside={<span className="dim">관리자가 직접 적용한 뒤 재검증</span>}>
        {present.every((t) => t.recommendations.length === 0) ? <Empty>연결된 권고가 없습니다.</Empty> : (
          <ul className="plain">{present.flatMap((t) => t.recommendations.map((x) => <li key={t.slot + x.recommendation_id}><Badge of={[t.label, "mute"]} /> <strong title={x.check_id}>{x.check_name}</strong> {x.description}</li>))}</ul>
        )}
      </Panel>

      <Panel title="사용한 실행과 정책 버전" aside={<Badge of={[`관리자 검토: ${r.admin_review.label}`, "mute"]} code={r.admin_review.code} />}>
        <div className="scroll"><table>
          <thead><tr><th>대상</th><th>Run ID</th><th>구성 버전</th><th>시나리오</th><th>정책 버전</th><th>판정 기준 해시</th><th>대상 구성 해시</th><th>엔진</th></tr></thead>
          <tbody>{present.map((t) => (
            <tr key={t.slot}><td className="nowrap" title={t.target_id}>{t.label}</td><td><Link className="mono" to={`/runs/${t.run.run_id}`} title={t.run.run_id}>{shortId(t.run.run_id)}</Link></td><td className="nowrap">{t.run.configuration_version}</td>
              <td className="nowrap" title={t.run.scenario_id}>{t.run.display.scenario} v{t.run.scenario_version}</td><td><PolicyBadge policy={t.run.policy} /></td>
              <td><Hash value={t.run.policy.criteria_hash} /></td><td><Hash value={t.run.policy.target_config_hash} /></td><td>{t.run.policy.engine_version ?? "N/A"}</td></tr>
          ))}</tbody>
        </table></div>
        <p className="dim">{r.admin_review.detail}</p>
        <ul className="dim">{r.caveats.slice(1).map((x) => <li key={x}>{x}</li>)}</ul>
      </Panel>
    </>
  );
}
