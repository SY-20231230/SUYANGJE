import { type ChangeEvent, useState } from "react";
import { useParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import { useApi } from "../api/useApi";
import { AgentChart } from "../components/AgentChart";
import { AUDIT, DECISION, PHASE, SOURCE, TASK_STATE, duration, kst, shortId } from "../components/format";
import { GuidePanel } from "../components/CopyCommand";
import { CommandPanel } from "../components/CommandPanel";
import { Badge, Empty, ErrorNotice, Loading, Notice, Panel, RunTabs } from "../components/ui";

export function AgentsPage() {
  const runId = useParams().runId!;
  const view = useApi(`agents:${runId}`, (s) => api.analysis(runId, s), () => 5000);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  const importFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setMessage(null);
    setError(null);
    try {
      const body: unknown = JSON.parse(await file.text());
      setMessage(`가져왔습니다. 작업 상태: ${(await api.importAnalysis(runId, body)).state}`);
      view.reload();
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError("INVALID_FILE", "JSON 파일을 읽을 수 없습니다."));
    }
  };

  if (!view.data) return view.error ? <ErrorNotice error={view.error} /> : <Loading />;
  const { agents, command, guide, tasks, audits, decisions, hold_reasons, decision_conflict } = view.data;
  const decision = decisions.at(-1);
  const names = Object.fromEntries(agents.map((a) => [a.agent_id, a.name]));

  return (
    <>
      <div className="page-head"><h1>에이전트 관제 <small className="mono">{shortId(runId)}</small></h1></div>
      <RunTabs runId={runId} active="agents" />
      <ErrorNotice error={view.error} />
      <GuidePanel guide={guide} runId={runId} started={tasks.length > 0} />
      <Panel title="지휘 체계"><AgentChart agents={agents} /></Panel>
      <CommandPanel command={command} />

      <Panel title="양광의 지휘 제안" aside={decision && <><Badge of={SOURCE[decision.source_type]} code={decision.source_type} /><Badge of={DECISION[decision.proposed_status]} code={decision.proposed_status} /></>}>
        {decision ? <p>{decision.reason}</p> : <Empty>아직 제안이 없습니다.</Empty>}
        {decision_conflict && <Notice tone="bad">프로그램이 확인한 보류 사유가 있어 이 제안을 결론으로 처리하지 않습니다.</Notice>}
        {hold_reasons.length > 0 && <Notice tone="warn"><strong>보류 사유</strong><ul>{hold_reasons.map((r) => <li key={r}>{r}</li>)}</ul></Notice>}
        <p className="dim">제안은 새 실행을 시작하지 않습니다. 추가 검증은 관리자가 따로 승인해야 합니다.</p>
      </Panel>

      <Panel title="배구의 감찰">
        {audits.length === 0 ? <Empty>감찰 미완료</Empty> : audits.map((a) => (
          <div key={a.review_id} className="opinion">
            <p><strong>{PHASE[a.phase]}</strong> <Badge of={AUDIT[a.consistency_status]} code={a.consistency_status} /> <Badge of={SOURCE[a.source_type]} code={a.source_type} /></p>
            <p>{a.discrepancy_reason ?? "불일치로 기록한 항목이 없습니다."}</p>
          </div>
        ))}
      </Panel>

      <Panel title="호출 기록">
        {tasks.length === 0 ? (
          <Empty>호출 기록이 없습니다.</Empty>
        ) : (
          <div className="scroll">
            <table>
              <thead><tr><th>역할</th><th>단계</th><th>출처</th><th>상태</th><th>호출 참조</th><th>모델</th><th>시작 (KST)</th><th className="num">시간</th><th className="num">출력 토큰</th><th className="num">도구</th></tr></thead>
              <tbody>
                {tasks.map((t) => (
                  <tr key={t.task_id}>
                    <td className="nowrap">{names[t.agent_id]}</td><td className="nowrap">{PHASE[t.phase]}</td>
                    <td><Badge of={SOURCE[t.source_type]} code={t.source_type} /></td>
                    <td><Badge of={TASK_STATE[t.state]} code={t.state} />{t.error_reason && <small className="block">{t.error_label} <code>{t.error_reason}</code></small>}</td>
                    <td className="mono" title={t.invocation_ref ?? undefined}>{t.invocation_ref ? shortId(t.invocation_ref) : "N/A"}</td>
                    <td className="nowrap">{t.model_label ?? "N/A"}</td><td className="nowrap">{kst(t.started_at)}</td>
                    <td className="num">{duration(t.usage?.duration_ms ?? null)}</td><td className="num">{t.usage?.output_tokens ?? "N/A"}</td>
                    <td className="num">{t.payload?.observation?.tools ? `${t.payload.observation.tools.length}개` : "N/A"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <label className="button file">분석 결과 파일 가져오기<input type="file" accept="application/json,.json" onChange={importFile} /></label>
        {message && <Notice tone="good">{message}</Notice>}
        <ErrorNotice error={error} />
      </Panel>
    </>
  );
}
