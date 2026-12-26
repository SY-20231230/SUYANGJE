import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useApi } from "../api/useApi";
import { AgentChart } from "../components/AgentChart";
import { RUN_STATE, isActive, kst, shortId } from "../components/format";
import { RunTable } from "../components/RunTable";
import { Badge, Empty, ErrorNotice, Loading, Panel, RunFigures, VerdictBar } from "../components/ui";

export function DashboardPage() {
  const runs = useApi("runs", api.runs, (data) => (data.some(isActive) ? 700 : null));
  const latest = runs.data?.find((r) => r.state !== "REJECTED");
  const analysis = useApi(`analysis:${latest?.run_id}:${latest?.state}`, (s) => (latest ? api.analysis(latest.run_id, s) : Promise.resolve(null)));

  return (
    <>
      <div className="page-head"><h1>관제 현황</h1><div className="actions"><Link className="button" to="/reports">통합 보고서</Link><Link className="button primary" to="/execute">새 검증 실행</Link></div></div>
      <ErrorNotice error={runs.error} />
      {!runs.data && !runs.error && <Loading />}
      {runs.data && !latest && <Panel title="최근 검증"><Empty>아직 실행한 검증이 없습니다. 랩 격리를 확인한 뒤 새 검증을 시작하세요.</Empty></Panel>}
      {latest && (
        <Panel title="최근 검증" aside={<><Badge of={RUN_STATE[latest.state]} code={latest.state} /><Link to={`/runs/${latest.run_id}`}>상세 보기</Link></>}>
          <p className="lead"><strong>{latest.display.target}</strong> {latest.display.scenario} <span className="mono">{shortId(latest.run_id)}</span> <span className="dim">{kst(latest.started_at)}, {latest.ai.label}</span></p>
          <RunFigures run={latest} />
          <VerdictBar summary={latest.summary} />
        </Panel>
      )}
      {latest && analysis.data && (
        <Panel title="지휘 체계" aside={<Link to={`/runs/${latest.run_id}/agents`}>에이전트 관제</Link>}><AgentChart agents={analysis.data.agents} /></Panel>
      )}
      {runs.data && runs.data.length > 0 && (
        <Panel title="최근 실행 기록" aside={<Link to="/history">전체 이력</Link>}><RunTable runs={runs.data.slice(0, 6)} /></Panel>
      )}
    </>
  );
}
