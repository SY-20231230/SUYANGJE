import type { PlanItem, PlanStatus } from "../types/api";
import type { Tone } from "./format";
import { Badge } from "./ui";

const TONE: Record<PlanStatus, Tone> = { RUN: "info", UNDEFINED: "warn", OUT_OF_SCOPE: "mute" };
const ORDER: PlanStatus[] = ["RUN", "UNDEFINED", "OUT_OF_SCOPE"];

/** What the server will and will not check, before anything is approved. */
export function PlanList({ plan }: { plan: PlanItem[] }) {
  return (
    <div className="plan">
      {ORDER.map((status) => {
        const items = plan.filter((p) => p.status === status);
        return items.length > 0 && (
          <section key={status}>
            <h3><Badge of={[items[0].status_label, TONE[status]]} code={status} /> <small>{items.length}건</small></h3>
            <ul className="plain">{items.map((p) => (
              <li key={p.check_id}><strong title={p.check_id}>{p.name}</strong> <small>{p.check_id}</small>{status === "RUN" && <small className="block">{p.expected_behavior}</small>}</li>
            ))}</ul>
          </section>
        );
      })}
    </div>
  );
}
