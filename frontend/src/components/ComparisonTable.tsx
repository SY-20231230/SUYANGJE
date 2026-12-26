import type { Comparison, Verdict } from "../types/api";
import { CHANGE, VERDICT, percent } from "./format";
import { Badge, Notice } from "./ui";

const cell = (v: Verdict | null) => (v ? <Badge of={VERDICT[v]} code={v} /> : "-");

export function ComparisonTable({ comparison: c }: { comparison: Comparison }) {
  return (
    <>
      {!c.comparable && <Notice tone="warn">{c.reason}</Notice>}
      {c.configuration_changed && <p className="dim">대상 구성이 {c.previous_configuration_version}에서 {c.current_configuration_version}으로 바뀌었습니다.</p>}
      <div className="scroll">
        <table>
          <thead><tr><th>Check ID</th><th>이전</th><th>현재</th><th>변화</th></tr></thead>
          <tbody>{c.items.map((i) => <tr key={i.check_id}><td className="mono">{i.check_id}</td><td>{cell(i.previous_verdict)}</td><td>{cell(i.current_verdict)}</td><td><Badge of={CHANGE[i.change]} code={i.change} /></td></tr>)}</tbody>
        </table>
      </div>
      <p>개선 확인율 <strong>{percent(c.improvement_rate)}</strong> <span className="dim">이전 정책 위반 중 통과로 바뀐 비율</span></p>
    </>
  );
}
