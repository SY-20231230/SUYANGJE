import { Link } from "react-router-dom";
import type { Run } from "../types/api";
import { RUN_STATE, duration, kst, percent, shortId } from "./format";
import { Badge } from "./ui";

export function RunTable({ runs }: { runs: Run[] }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr><th>Run ID</th><th>시작 (KST)</th><th>대상</th><th>시나리오</th><th>상태</th><th className="num">통과</th><th className="num">위반</th><th className="num">미판정</th><th className="num">오류</th><th className="num">미실행</th><th className="num">완료율</th><th className="num">시간</th><th>AI 분석</th><th>정책</th><th>이전 실행</th></tr>
        </thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.run_id}>
              <td><Link to={`/runs/${r.run_id}`} className="mono" title={r.run_id}>{shortId(r.run_id)}</Link></td>
              <td className="nowrap">{kst(r.started_at)}</td>
              <td className="nowrap" title={r.target_id}>{r.display.target}</td>
              <td className="nowrap" title={r.scenario_id}>{r.display.scenario}</td>
              <td><Badge of={RUN_STATE[r.state]} code={r.state} /></td>
              <td className="num">{r.summary.pass}</td>
              <td className={`num ${r.summary.finding ? "text-bad" : ""}`}>{r.summary.finding}</td>
              <td className="num">{r.summary.inconclusive}</td><td className="num">{r.summary.error}</td>
              <td className="num">{r.summary.skipped}</td>
              <td className="num">{percent(r.summary.completion_rate)}</td>
              <td className="num">{duration(r.duration_ms)}</td>
              <td className="nowrap">{r.ai.label.replace("AI 분석 ", "")}</td><td className="nowrap">{r.policy.recorded ? r.policy.label : "미기록"}</td>
              <td>{r.previous_run_id ? <Link to={`/runs/${r.previous_run_id}`} className="mono">{shortId(r.previous_run_id)}</Link> : "-"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
