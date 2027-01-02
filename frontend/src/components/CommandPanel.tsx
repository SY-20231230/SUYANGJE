import type { Command } from "../types/api";
import { COMMAND_TONE, PHASE, SOURCE, TASK_STATE, kst } from "./format";
import { Badge, Notice, Panel } from "./ui";

/** The fixed procedure next to what the commander proposed, so neither can be taken for the other. */
export function CommandPanel({ command }: { command: Command }) {
  const refused = command.attempts.filter((a) => a.state !== "COMPLETED");
  return (
    <Panel title="업무 배정과 기본 절차" aside={<Badge of={[command.label, COMMAND_TONE[command.state]]} code={command.state} />}>
      <Notice tone={COMMAND_TONE[command.state]}>{command.reason}</Notice>
      <div className="scroll"><table>
        <thead><tr><th>순서</th><th>기본 절차 (프로그램 고정)</th><th>대상 항목</th><th>양광의 배정</th><th>실행 상태</th></tr></thead>
        <tbody>{command.base_procedure.map((s, i) => (
          <tr key={`${s.agent_id}:${s.phase}`}>
            <td>{i + 1}</td><td className="nowrap">{s.name} {PHASE[s.phase]}</td><td className="names" title={s.check_ids.join(", ")}>{s.check_names.join(", ")}</td>
            <td><Badge of={s.proposed ? ["배정함", "info"] : ["없음", "mute"]} /></td><td><Badge of={TASK_STATE[s.state]} code={s.state} /></td>
          </tr>
        ))}</tbody>
      </table></div>
      {refused.length > 0 && <div><h4>통과하지 못한 배정</h4><ul className="plain">{refused.map((a) => (
        <li key={a.task_id}><Badge of={TASK_STATE[a.state]} code={a.state} /> <Badge of={SOURCE[a.source_type]} code={a.source_type} /> {kst(a.started_at)} {a.error_label} <code>{a.error_reason}</code></li>
      ))}</ul></div>}
      {command.state !== "LEGACY" && <p className="dim">기본 절차는 프로그램이 정합니다. 양광의 배정은 이 절차의 진행 여부만 정하며, 단계를 추가하거나 분석과 감찰을 생략할 수 없습니다.</p>}
    </Panel>
  );
}
