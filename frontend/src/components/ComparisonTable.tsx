import type { Comparison, Verdict } from "../types/api";
import { PolicyBadge } from "./PolicyPanel";
import { CHANGE_TONE, VERDICT, percent } from "./format";
import { Badge, Notice } from "./ui";

const cell = (v: Verdict | null) => (v ? <Badge of={VERDICT[v]} code={v} /> : "-");
const STATE = { COMPARABLE: "good", LIMITED: "warn", NOT_COMPARABLE: "bad" } as const;

export function ComparisonTable({ comparison: c }: { comparison: Comparison }) {
  return (
    <>
      <dl className="pairs">
        <dt>비교 가능 여부</dt><dd><Badge of={[c.comparability_label, STATE[c.comparability]]} code={c.comparability} /></dd>
        <dt>정책 버전</dt><dd className="inline"><PolicyBadge policy={c.previous_policy} /> → <PolicyBadge policy={c.current_policy} /></dd>
        {c.configuration_changed && <><dt>대상 구성</dt><dd>{c.previous_configuration_version} → {c.current_configuration_version}</dd></>}
        <dt>개선 확인율</dt><dd><strong>{percent(c.improvement_rate)}</strong> <span className="dim">이전 정책 위반 중 통과로 바뀐 비율</span></dd>
      </dl>
      {c.reason && <Notice tone="warn">{c.reason}</Notice>}
      <div className="scroll">
        <table>
          <thead><tr><th>검증 항목</th><th>이전 ({c.previous_target})</th><th>현재 ({c.current_target})</th><th>변화</th></tr></thead>
          <tbody>{c.items.map((i) => <tr key={i.check_id}><td title={i.check_id}>{i.name}</td><td>{cell(i.previous_verdict)}</td><td>{cell(i.current_verdict)}</td><td><Badge of={[i.change_label, c.comparability === "COMPARABLE" ? CHANGE_TONE[i.change] : "mute"]} code={i.change} /></td></tr>)}</tbody>
        </table>
      </div>
    </>
  );
}
