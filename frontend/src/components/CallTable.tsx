import type { Call } from "../types/api";
import { PHASE, SOURCE, TASK_STATE, duration, kst, shortId } from "./format";
import { Badge } from "./ui";

export function CallTable({ calls }: { calls: Call[] }) {
  return (
    <div className="scroll"><table>
      <thead><tr><th>역할</th><th>단계</th><th>출처</th><th>상태</th><th>호출 참조</th><th>모델</th><th>시작 (KST)</th><th className="num">시간</th><th className="num">입력 토큰</th><th className="num">출력 토큰</th></tr></thead>
      <tbody>{calls.map((c) => (
        <tr key={c.task_id}>
          <td className="nowrap">{c.name}</td><td className="nowrap">{PHASE[c.phase]}</td><td><Badge of={SOURCE[c.source_type]} code={c.source_type} /></td>
          <td><Badge of={TASK_STATE[c.state]} code={c.state} />{c.error_label && <small className="block">{c.error_label} <code>{c.error_reason}</code></small>}</td>
          <td className="mono" title={c.invocation_ref ?? undefined}>{c.invocation_ref ? shortId(c.invocation_ref) : "N/A"}</td>
          <td className="nowrap">{c.model_label ?? "N/A"}</td><td className="nowrap">{kst(c.started_at)}</td><td className="num">{duration(c.duration_ms)}</td>
          <td className="num">{c.input_tokens ?? "N/A"}</td><td className="num">{c.output_tokens ?? "N/A"}</td>
        </tr>
      ))}</tbody>
    </table></div>
  );
}
