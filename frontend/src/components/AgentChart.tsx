import type { Agent, TaskState } from "../types/api";
import { PHASE, SOURCE, TASK_STATE } from "./format";
import { Badge } from "./ui";

function Card({ agent }: { agent: Agent }) {
  const states = new Set<TaskState>(agent.steps.map((s) => s.state));
  const tone = !agent.supported ? "off" : states.has("FAILED") ? "bad" : states.has("HELD") ? "warn" : states.size === 1 && states.has("COMPLETED") ? "good" : "idle";
  return (
    <article className={`agent ${tone}`}>
      <h3>{agent.name}<small>{agent.romanized}</small></h3>
      <p>{agent.duty}</p>
      {agent.supported ? (
        <ul>
          {agent.steps.map((s) => (
            <li key={s.phase}>
              <span>{PHASE[s.phase]}</span>
              <span className="badges">{s.task && <Badge of={SOURCE[s.task.source_type]} code={s.task.source_type} />}<Badge of={TASK_STATE[s.state]} code={s.state} /></span>
            </li>
          ))}
        </ul>
      ) : <ul><li><span>이번 버전에서 실행 불가</span><Badge of={TASK_STATE.UNSUPPORTED} code="UNSUPPORTED" /></li></ul>}
    </article>
  );
}

/** Chain of command: commander, then level reviewers beside the independent auditor, then the reporter. */
export function AgentChart({ agents }: { agents: Agent[] }) {
  const by = Object.fromEntries(agents.map((a) => [a.agent_id, a]));
  const card = (id: string) => by[id] && <Card key={id} agent={by[id]} />;
  const reviewers = agents.filter((a) => a.stage !== null).sort((a, b) => a.stage! - b.stage!);
  return (
    <div className="chart">
      <div className="rank top">{card("YANGGWANG")}</div>
      <div className="rank middle">
        <div className="line"><h4>단계별 분석</h4><div className="cards">{reviewers.map((a) => card(a.agent_id))}</div></div>
        <div className="line audit"><h4>독립 감찰</h4><div className="cards">{card("BAEGU")}</div></div>
      </div>
      <div className="rank bottom">{card("GOKSAJEONG")}</div>
    </div>
  );
}
