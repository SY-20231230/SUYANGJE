import type { PlanItem, Run, RunPolicy } from "../types/api";
import { Badge, Notice, Panel } from "./ui";

export const Hash = ({ value }: { value: string | null }) => <code title={value ?? undefined}>{value ? `${value.replace("sha256:", "").slice(0, 12)}…` : "N/A"}</code>;
export const PolicyBadge = ({ policy }: { policy: RunPolicy }) => <Badge of={[policy.label, policy.recorded ? "info" : "warn"]} />;

export function PolicyPanel({ run, plan }: { run: Run; plan: Pick<PlanItem, "check_id" | "name" | "status" | "expected_behavior">[] }) {
  const p = run.policy;
  return (
    <Panel title="정책 이력" aside={<PolicyBadge policy={p} />}>
      {!p.recorded ? <Notice tone="warn">이 실행에는 당시의 정책이 기록되지 않았습니다. 현재 정책으로 대신 채우지 않습니다.</Notice> : (
        <details>
          <summary>정책 해시와 항목별 기대 동작</summary>
          <dl className="pairs">
            <dt>판정 기준</dt><dd><code>{p.criteria_hash}</code></dd><dt>대상 구성</dt><dd><code>{p.target_config_hash}</code></dd><dt>엔진 버전</dt><dd>{p.engine_version}</dd>
            {plan.map((e) => <div key={e.check_id} className="contents"><dt title={e.check_id}>{e.name}</dt><dd>{e.expected_behavior}</dd></div>)}
          </dl>
        </details>
      )}
    </Panel>
  );
}
