import { useState } from "react";
import { api } from "../api/client";
import { useApi } from "../api/useApi";
import { RunTable } from "../components/RunTable";
import { Empty, ErrorNotice, Loading, Panel } from "../components/ui";

export function HistoryPage() {
  const runs = useApi("runs", api.runs);
  const [target, setTarget] = useState("");
  const [scenario, setScenario] = useState("");
  const shown = runs.data?.filter((r) => (!target || r.target_id === target) && (!scenario || r.scenario_id === scenario));
  const scenarios = [...new Map(runs.data?.map((r) => [r.scenario_id, r.display.scenario])).entries()].sort();
  const names = [...new Map(runs.data?.map((r) => [r.target_id, r.display.target])).entries()].sort();
  return (
    <>
      <div className="page-head"><h1>검증 이력</h1></div>
      <ErrorNotice error={runs.error} />
      <Panel title="실행 기록" aside={<>
        <label>대상 <select value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="">전체</option>{names.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select></label>
        <label>시나리오 <select value={scenario} onChange={(e) => setScenario(e.target.value)}>
          <option value="">전체</option>{scenarios.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select></label>
      </>}>
        {!shown ? !runs.error && <Loading /> : shown.length ? <RunTable runs={shown} /> : <Empty>조건에 맞는 실행이 없습니다.</Empty>}
        <p className="dim">최근 100건을 표시합니다. 실행을 열면 결과를 확인하고 재검증할 수 있습니다.</p>
      </Panel>
    </>
  );
}
