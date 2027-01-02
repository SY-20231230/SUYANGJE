import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { useApi } from "../api/useApi";
import { AgentChart } from "../components/AgentChart";
import { GuidePanel } from "../components/CopyCommand";
import { IntegratedView } from "../components/IntegratedView";
import { ReportView } from "../components/ReportView";
import { RunTable } from "../components/RunTable";
import { RUN_STATE, kst, shortId } from "../components/format";
import { SLOTS, TABS, readView, withBasis, withRun, withScenario, writeView } from "../components/reports";
import { Empty, ErrorNotice, Loading, Notice, Panel } from "../components/ui";
import type { Basis, Run, SelectedRun } from "../types/api";

const BASES: [Basis, string][] = [["latest", "최근 완료 실행"], ["analyzed", "최근 AI 분석 완료 실행"]];
const selectable = (r: Run) => !["REQUESTED", "RUNNING", "REJECTED"].includes(r.state);
const optionLabel = (r: Run) => `${kst(r.started_at)}  ${shortId(r.run_id)}  ${r.state === "COMPLETED" ? `통과 ${r.summary.pass}, 위반 ${r.summary.finding}` : RUN_STATE[r.state][0]}  ${r.ai.label}`;

/** One target: its history, and the stored report of exactly the selected run. */
function TargetTab({ selected, runs }: { selected: SelectedRun; runs: Run[] }) {
  const runId = selected.run_id;
  const view = useApi(`target:${runId}`, async (s) => (runId ? { report: await api.report(runId, s), analysis: await api.analysis(runId, s) } : null));
  return (
    <>
      <ErrorNotice error={view.error} />
      {!runId ? <Panel title={selected.label}><Empty>{selected.rule_label}. 다른 선택 기준을 고르거나 직접 실행을 선택하세요.</Empty></Panel> : !view.data ? !view.error && <Loading /> : (
        <>
          <GuidePanel guide={view.data.analysis.guide} runId={runId} started={view.data.analysis.tasks.length > 0} />
          <ReportView report={view.data.report} />
          <Panel title="지휘 체계" aside={<Link to={`/runs/${runId}/agents`}>에이전트 관제</Link>}><AgentChart agents={view.data.analysis.agents} /></Panel>
        </>
      )}
      <Panel title={`${selected.label} 실행 이력`} aside={<span className="dim">최근 {runs.length}건</span>}>{runs.length ? <RunTable runs={runs} /> : <Empty>실행 기록이 없습니다.</Empty>}</Panel>
    </>
  );
}

export function ReportsPage() {
  const view = readView(useSearchParams()[0]);
  const navigate = useNavigate();
  const key = JSON.stringify([view.basis, view.scenario, view.chosen]);
  const report = useApi(`integrated:${key}`, (s) => api.integrated(view.basis, view.scenario, view.chosen, s));
  const history = useApi("reports:runs", async (s) => Object.fromEntries(await Promise.all(["LAB-CONTROL-A", "LAB-CONTROL-B", "LAB-JUICE"].map(async (t, n) => [SLOTS[n], await api.targetRuns(t, s)] as const))));
  const rows = report.data?.selection.targets ?? [];
  const shown = view.tab === "all" ? rows : rows.filter((r) => r.slot === view.tab);
  const single = view.tab === "all" ? undefined : shown[0];
  // Downloads name the runs on screen, so a run that finishes meanwhile cannot change the file.
  const pinned = Object.fromEntries(rows.filter((r) => r.run_id).map((r) => [r.slot, r.run_id!]));
  const url = (format: "markdown" | "json") => (single ? single.run_id && api.exportUrl(single.run_id, format) : rows.some((r) => r.run_id) && api.integratedExportUrl(view.basis, view.scenario, pinned, format));

  return (
    <>
      <div className="page-head">
        <h1>통합 보고서</h1>
        {url("markdown") && <div className="actions"><a className="button" href={url("markdown") || undefined}>{single ? "개별" : "통합"} Markdown 받기</a><a className="button" href={url("json") || undefined}>{single ? "개별" : "통합"} JSON 받기</a></div>}
      </div>
      <nav className="tabs" aria-label="보고서 대상">{TABS.map(([tab, label]) => <Link key={tab} to={writeView({ ...view, tab })} aria-current={view.tab === tab ? "page" : undefined}>{label}</Link>)}</nav>
      <section className="selection" aria-label="실행 선택">
        <div className="segments" role="group" aria-label="기본 선택 기준">{BASES.map(([basis, label]) => (
          <button key={basis} type="button" className="button small" aria-pressed={view.basis === basis} onClick={() => navigate(writeView(withBasis(view, basis)))}>{label}</button>
        ))}</div>
        {report.data && report.data.selection.scenarios.length > 1 && (
          <label>보완 전후 시나리오
            <select value={view.scenario} onChange={(e) => navigate(writeView(withScenario(view, e.target.value)))}>
              {report.data.selection.scenarios.map((s) => <option key={s.scenario_id} value={s.scenario_id}>{s.label}</option>)}
            </select>
          </label>
        )}
        {shown.map((row) => (
          <label key={row.slot}>{row.label} <small>{row.scenario_label}</small>
            <select value={view.chosen[row.slot] ?? ""} onChange={(e) => navigate(writeView(withRun(view, row.slot, e.target.value)))}>
              <option value="">자동 선택{row.run_id && !view.chosen[row.slot] ? `: ${shortId(row.run_id)} (${row.rule_label})` : ""}</option>
              {(history.data?.[row.slot] ?? []).filter((r) => selectable(r) && r.scenario_id === row.scenario_id).map((r) => <option key={r.run_id} value={r.run_id}>{optionLabel(r)}</option>)}
            </select>
          </label>
        ))}
        {report.data && <p className="dim">{report.data.selection.rule}</p>}
      </section>
      <ErrorNotice error={report.error ?? history.error} />
      {report.error && Object.keys(view.chosen).length > 0 && <Notice><Link to={writeView(withBasis(view, view.basis))}>자동 선택으로 되돌리기</Link></Notice>}
      {single && single.notes.length > 0 && <Notice>{single.notes.map((n) => <p key={n}>{n}</p>)}</Notice>}
      {!report.data ? !report.error && <Loading /> : single ? <TargetTab key={single.slot} selected={single} runs={history.data?.[single.slot] ?? []} />
        : <IntegratedView report={report.data} linkTo={(slot) => writeView({ ...view, tab: slot })} />}
    </>
  );
}
