import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import { useApi } from "../api/useApi";
import { GuidePanel } from "../components/CopyCommand";
import { ComparisonTable } from "../components/ComparisonTable";
import { AUDIT, OPINION, PHASE, RUN_STATE, SOURCE, VERDICT, duration, isActive, kst, recheckTone, stopReason } from "../components/format";
import { Badge, Empty, ErrorNotice, Loading, Notice, Panel, RunFigures, RunTabs, VerdictBar } from "../components/ui";
import type { Analysis, Result } from "../types/api";

function ResultCard({ result: r, analysis }: { result: Result; analysis: Analysis | null }) {
  const opinions = analysis?.assessments.filter((a) => a.check_id === r.check_id) ?? [];
  const audits = (analysis?.audits ?? []).flatMap((a) => {
    const item = analysis!.tasks.find((t) => t.task_id === a.task_id)?.payload?.output?.reviewed_items?.find((i) => i.check_id === r.check_id);
    return item ? [{ audit: a, item }] : [];
  });
  return (
    <article className="result">
      <header><h3>{r.name}</h3><small>{r.check_id}, LEVEL {r.stage}</small><span className="push">{duration(r.duration_ms)}</span><Badge of={VERDICT[r.verdict]} code={r.verdict} /></header>
      <div className="columns">
        <section>
          <h4>프로그램 원본 판정</h4>
          <dl className="pairs">
            <dt>기대</dt><dd>{r.expected_behavior}</dd>
            <dt>관측</dt><dd>{r.observed_summary}</dd>
            <dt>이유</dt><dd>{r.reason}</dd>
            {r.note && <><dt>주의</dt><dd>{r.note}</dd></>}
            {r.evidence.map((e) => <div key={e.evidence_id} className="contents"><dt>증거</dt><dd>{e.evidence_summary}<br /><code className="dim">{e.evidence_id}</code></dd></div>)}
            {r.recommendation && <><dt>권고</dt><dd><code>{r.recommendation.recommendation_id}</code> {r.recommendation.description}</dd></>}
          </dl>
        </section>
        <section className="ai">
          <h4>AI 의견과 감찰</h4>
          {opinions.length + audits.length === 0 && <Empty>분석 기록이 없습니다.</Empty>}
          {opinions.map((o) => (
            <div key={o.assessment_id} className="opinion">
              <p><strong>{analysis!.agents.find((a) => a.agent_id === o.agent_id)?.name}</strong> <Badge of={OPINION[o.status]} code={o.status} /> <Badge of={SOURCE[o.source_type]} code={o.source_type} /></p>
              <p>{o.assessment_summary}</p>
              {o.unknowns.length > 0 && <ul>{o.unknowns.map((u) => <li key={u}>{u}</li>)}</ul>}
            </div>
          ))}
          {audits.map(({ audit, item }) => (
            <div key={audit.review_id} className="opinion">
              <p><strong>배구</strong> {PHASE[audit.phase]} <Badge of={AUDIT[item.consistency_status]} code={item.consistency_status} /> <Badge of={SOURCE[audit.source_type]} code={audit.source_type} /></p>
              {item.discrepancy_reason && <p>{item.discrepancy_reason}</p>}
            </div>
          ))}
        </section>
      </div>
    </article>
  );
}

export function RunPage() {
  const runId = useParams().runId!;
  const [cancelError, setCancelError] = useState<ApiError | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const view = useApi(`run:${runId}`, async (s) => {
    const run = await api.run(runId, s);
    const [results, analysis] = await Promise.all([api.results(runId, s), isActive(run) ? null : api.analysis(runId, s)]);
    return { run, results, analysis };
  }, (d) => (isActive(d.run) ? 400 : null));
  const finished = !!view.data && !isActive(view.data.run);
  const comparison = useApi(`comparison:${runId}:${finished}`, (s) => (finished && view.data!.run.previous_run_id ? api.comparison(runId, s) : Promise.resolve(null)));

  if (!view.data) return view.error ? <ErrorNotice error={view.error} /> : <Loading />;
  const { run, results, analysis } = view.data;
  const active = isActive(run);
  const cancel = async () => {
    setCancelling(true);
    setCancelError(null);
    try {
      await api.cancel(runId);
    } catch (e) {
      setCancelError(e instanceof ApiError ? e : new ApiError("UNKNOWN", "중지 요청을 처리하지 못했습니다."));
      setCancelling(false);
    }
  };

  return (
    <>
      <div className="page-head">
        <h1>{run.display.target} <small>{run.display.scenario}</small></h1>
        {active ? <button className="button danger" onClick={cancel} disabled={cancelling}>{cancelling ? "중지 중" : "실행 중지"}</button>
          : run.state !== "REJECTED" && <Link className="button" to={`/execute?previous=${run.run_id}`}>재검증</Link>}
      </div>
      <RunTabs runId={runId} active="detail" />
      <ErrorNotice error={view.error ?? cancelError} />
      <Panel title="실행 요약" aside={<Badge of={RUN_STATE[run.state]} code={run.state} />}>
        <p className="lead"><code>{run.run_id}</code> <span className="dim">{kst(run.started_at)} 시작, 구성 {run.configuration_version}, {run.policy.recorded ? `정책 ${run.policy.label}` : run.policy.label}</span></p>
        <p className="dim">내부 식별자 {run.target_id}, {run.scenario_id} v{run.scenario_version}, 카탈로그 v{run.catalog_version}</p>
        {run.stop_reason && <Notice tone="warn">{stopReason(run.stop_reason)} <code>{run.stop_reason}</code></Notice>}
        <RunFigures run={run} />
        <VerdictBar summary={run.summary} />
        {!active && run.state !== "REJECTED" && <p><Badge of={[`실행 직후 랩 재대조: ${run.lab_recheck.label}`, recheckTone(run.lab_recheck.outcome)]} code={run.lab_recheck.outcome ?? undefined} /> <span className="dim">{run.lab_recheck.detail}</span></p>}
      </Panel>
      {analysis && <GuidePanel guide={analysis.guide} runId={runId} started={analysis.tasks.length > 0} />}
      {comparison.data && <Panel title="이전 실행과 비교" aside={<Link to={`/runs/${comparison.data.previous_run_id}`}>이전 실행 보기</Link>}><ComparisonTable comparison={comparison.data} /></Panel>}
      <Panel title="항목별 결과" aside={active ? <span className="dim">{results.length} / {run.planned_count} 기록됨</span> : undefined}>
        {results.length === 0 ? <Empty>{active ? "첫 항목을 점검하고 있습니다." : "점검한 항목이 없습니다."}</Empty> : results.map((r) => <ResultCard key={r.result_id} result={r} analysis={analysis} />)}
      </Panel>
    </>
  );
}
