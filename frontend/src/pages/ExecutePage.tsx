import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import { useApi } from "../api/useApi";
import { Command, LAB_VERIFY_COMMAND } from "../components/CopyCommand";
import { PlanList } from "../components/PlanList";
import { isActive, kst, shortId } from "../components/format";
import { currentScenario, levels, scenarioChoices } from "../components/scenarios";
import { Badge, ErrorNotice, Loading, Notice, Panel } from "../components/ui";
import type { Approval, PlanStatus } from "../types/api";

const asError = (e: unknown) => (e instanceof ApiError ? e : new ApiError("UNKNOWN", "요청을 처리하지 못했습니다."));

export function ExecutePage() {
  const navigate = useNavigate();
  const previousId = useSearchParams()[0].get("previous");
  const targets = useApi("targets", api.targets);
  const scenarios = useApi("scenarios", api.scenarios);
  const runs = useApi("runs", api.runs);
  const previous = useApi(`previous:${previousId}`, (s) => (previousId ? api.run(previousId, s) : Promise.resolve(null)));
  const [targetId, setTargetId] = useState("");
  const [scenarioId, setScenarioId] = useState("");
  const [approval, setApproval] = useState<Approval | null>(null);
  const [secondsLeft, setSecondsLeft] = useState(0);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!approval) return;
    const end = Date.now() + approval.expires_in_s * 1000;
    const update = () => setSecondsLeft(Math.max(0, Math.ceil((end - Date.now()) / 1000)));
    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [approval]);

  const loadError = targets.error ?? scenarios.error ?? previous.error;
  if (loadError) return <><h1>검증 실행</h1><ErrorNotice error={loadError} /></>;
  if (!targets.data || !scenarios.data || (previousId && !previous.data)) return <Loading />;

  // Mirrors the server rule for the choices shown; the server still decides.
  const allowed = previous.data
    ? targets.data.targets.filter((t) => t.target_id === previous.data!.target_id || (previous.data!.target_id === "LAB-CONTROL-A" && t.target_id === "LAB-CONTROL-B"))
    : targets.data.targets;
  const target = allowed.find((t) => t.target_id === targetId);
  const choices = target ? scenarioChoices(scenarios.data.scenarios, target.target_id, previous.data) : [];
  const scenario = currentScenario(choices, scenarioId);
  const active = runs.data?.find(isActive);

  const act = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(asError(e));
      setApproval(null);
    } finally {
      setBusy(false);
    }
  };
  const count = (status: PlanStatus) => approval?.plan.filter((p) => p.status === status).length ?? 0;
  const review = () => act(async () => {
    if (target && scenario) setApproval(await api.approve({ target_id: target.target_id, scenario_id: scenario.scenario_id, scenario_version: scenario.version }, previousId));
  });
  const start = () => act(async () => {
    if (approval) navigate(`/runs/${(await api.start(approval)).run_id}`);
  });

  return (
    <>
      <div className="page-head"><h1>{previousId ? "재검증 실행" : "검증 실행"}</h1></div>
      {previous.data && <Notice>이전 실행 <Link to={`/runs/${previous.data.run_id}`} className="mono">{shortId(previous.data.run_id)}</Link>({previous.data.display.target})과 같은 조건으로 새 실행을 만듭니다. 이전 기록은 바뀌지 않습니다.</Notice>}
      {active && <Notice tone="warn">다른 검증이 실행 중입니다. <Link to={`/runs/${active.run_id}`}>진행 상태 보기</Link></Notice>}
      <ErrorNotice error={error} />

      <Panel title="1. 검증 대상">
        <div className="choices" role="radiogroup" aria-label="검증 대상">
          {allowed.map((t) => (
            <label key={t.target_id} className={`choice ${targetId === t.target_id ? "on" : ""}`}>
              <input type="radio" name="target" value={t.target_id} checked={targetId === t.target_id} disabled={!t.enabled || busy} onChange={() => { setTargetId(t.target_id); setApproval(null); setError(null); }} />
              <span><strong>{t.display_name}</strong><small>{t.target_id}, 구성 {t.configuration_version}</small>
                <span className="badges"><Badge of={t.isolation.verified ? ["격리 확인", "good"] : ["격리 미확인", "bad"]} /><small>{t.isolation.verified ? `${kst(t.isolation.expires_at ?? null)}까지 유효` : t.isolation.reason}</small></span>
              </span>
            </label>
          ))}
        </div>
        {allowed.some((t) => !t.isolation.verified) && <Notice tone="warn">랩 격리를 확인하지 않은 대상은 실행할 수 없습니다. SUYANGJE 폴더의 PowerShell에서 아래 명령을 실행한 뒤 새로고침하세요.<Command text={LAB_VERIFY_COMMAND} /></Notice>}
        <p className="dim">{targets.data.control_note}</p>
      </Panel>

      <Panel title="2. 시나리오와 실행 예정 항목">
        {scenario && target ? (
          <>
            {choices.length > 1 && (
              <div className="choices" role="radiogroup" aria-label="시나리오">
                {choices.map((s) => (
                  <label key={s.scenario_id} className={`choice ${scenario.scenario_id === s.scenario_id ? "on" : ""}`}>
                    <input type="radio" name="scenario" value={s.scenario_id} checked={scenario.scenario_id === s.scenario_id} disabled={busy} onChange={() => { setScenarioId(s.scenario_id); setApproval(null); setError(null); }} />
                    <span><strong>{s.display_name}</strong><small>{s.scenario_id}, {levels(s)}, 점검 {s.checks.length}개, 요청 한도 {s.max_requests}건</small></span>
                  </label>
                ))}
              </div>
            )}
            <p className="lead"><strong>{scenario.display_name}</strong> <span className="dim">{scenario.scenario_id} v{scenario.version}, 카탈로그 v{scenario.catalog_version}</span></p>
            <PlanList plan={target.plans[scenario.scenario_id]} />
          </>
        ) : <p className="empty">대상을 선택하면 적용할 시나리오가 표시됩니다.</p>}
        {scenarios.data.unsupported_levels.length > 0 && <p className="dim">{scenarios.data.unsupported_levels.map((l) => `LEVEL ${l.level} ${l.name}(${l.agent})`).join(", ")}는 이번 버전에서 지원하지 않습니다.</p>}
      </Panel>

      <Panel title="3. 범위 확인과 승인">
        {!approval && <button className="button" disabled={!target?.isolation.verified || !scenario || !!active || busy} onClick={review}>{busy ? "랩 구성 확인 중" : "실행 범위 확인"}</button>}
        {approval && (
          <div className="approval">
            <dl className="pairs">
              <dt>승인 범위</dt><dd><strong>{approval.display.target}</strong>, {approval.display.scenario}<small className="block">{approval.scope_summary}</small></dd>
              <dt>항목</dt><dd>실행 예정 {count("RUN")}건, 정책 미정의로 미실행 예정 {count("UNDEFINED")}건, 시나리오 범위 밖 {count("OUT_OF_SCOPE")}건</dd>
              <dt>정책</dt><dd>{approval.policy.policy_version ?? "버전 미선언"}<small className="block" title={approval.policy.criteria_hash ?? undefined}>판정 기준 {approval.policy.criteria_hash}</small></dd>
              <dt>실행 한도</dt><dd>요청당 {approval.limits.request_timeout_s}초, 전체 {approval.limits.run_timeout_s}초, 최대 {approval.limits.max_requests}건(이 시나리오는 최대 {approval.planned_requests}건), 동시 {approval.limits.max_concurrent_runs}건, 자동 재시도 없음</dd>
              <dt>대상 변경</dt><dd>없음 (읽기 요청만 전송)</dd>
              <dt>재확인</dt><dd>실행 직전에 랩 구성과 정책 설정을 다시 확인합니다. 승인한 뒤 바뀌었으면 실행하지 않습니다. 실행이 끝난 직후에도 랩 구성을 다시 대조해 기록합니다.</dd>
            </dl>
            <div className="actions">
              <button className="button primary" disabled={busy || secondsLeft === 0} onClick={start}>{busy ? "랩 구성 확인 중" : "승인하고 실행"}</button>
              <button className="button" disabled={busy} onClick={() => setApproval(null)}>취소</button>
              <span className="dim">{secondsLeft ? `승인 유효 시간 ${secondsLeft}초` : "승인이 만료되었습니다. 범위를 다시 확인하세요."}</span>
            </div>
          </div>
        )}
      </Panel>
    </>
  );
}
