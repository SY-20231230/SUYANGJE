"""Run EXP-01/02/03/05 against the verified local lab and save the measurements.

  python scripts/experiments.py --approve

--approve is the administrator's approval for exactly the runs listed below. Each
run still needs its own server-side approval reference and a current isolation check.
"""

import argparse
import json
import sys
import time
from pathlib import Path

from review import RUNTIME, Api

A = {"CHECK-001": "PASS", "CHECK-002": "FINDING", "CHECK-003": "FINDING", "CHECK-004": "FINDING", "CHECK-005": "FINDING"}
EXPECTED = {"LAB-CONTROL-A": A, "LAB-CONTROL-B": dict.fromkeys(A, "PASS"), "LAB-JUICE": {}}  # fixed by TEST_PLAN before any run


def run(api: Api, target: str, previous: str | None = None) -> dict:
    scope = {"target_id": target, "scenario_id": "SCN-001" if target == "LAB-JUICE" else "SCN-002", "scenario_version": "0.1.0"}
    status, approval = api.call("POST", "/approvals", json={**scope, "previous_run_id": previous})
    if status != 201:
        raise SystemExit(f"승인 거부: {approval['error']['message']}")
    path = f"/runs/{previous}/revalidate" if previous else "/runs"
    status, started = api.call("POST", path, json={**scope, "approval_reference": approval["approval_reference"]})
    if status != 202:
        raise SystemExit(f"실행 거부: {started['error']['message']}")
    while (result := api.get(f"/runs/{started['run_id']}"))["state"] in ("REQUESTED", "RUNNING"):
        time.sleep(0.05)
    results = api.get(f"/runs/{started['run_id']}/results")["results"]
    verdicts = {r["check_id"]: r["verdict"] for r in results}
    expected = EXPECTED[target]
    row = {"run_id": result["run_id"], "target_id": target, "previous_run_id": previous, "state": result["state"], "duration_ms": result["duration_ms"],
           "request_count": result["request_count"], "verdicts": verdicts, "expected": expected or None,
           "matched": sum(verdicts[c] == v for c, v in expected.items()) if expected else None}
    print(f"{target:<14} {row['state']} {row['duration_ms']}ms 요청 {row['request_count']}건 {verdicts}" + (f" 기대 일치 {row['matched']}/{len(expected)}" if expected else ""))
    return row


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--repeat", type=int, choices=(1, 2, 3), default=3)
    args = parser.parse_args()
    if not args.approve:
        print(f"실행 예정: LAB-JUICE 1회, LAB-CONTROL-A와 B 각 {args.repeat}회. 승인하려면 --approve를 붙이세요.")
        return 2
    api = Api()
    rows = [run(api, "LAB-JUICE")]
    for _ in range(args.repeat):
        first = run(api, "LAB-CONTROL-A")
        rows += [first, run(api, "LAB-CONTROL-B", previous=first["run_id"])]
    comparison = api.get(f"/runs/{rows[2]['run_id']}/comparison")["comparison"]
    stable = {t: len({json.dumps(r["verdicts"], sort_keys=True) for r in rows if r["target_id"] == t}) == 1 for t in ("LAB-CONTROL-A", "LAB-CONTROL-B")}
    print(f"개선 확인 {comparison['confirmed_improvements']} / 개선 확인율 {comparison['improvement_rate']} / 반복 판정 동일 {stable}")
    out: Path = RUNTIME / "experiments.json"
    out.write_text(json.dumps({"runs": rows, "comparison": comparison, "repeat": args.repeat, "stable": stable}, ensure_ascii=False, indent=2), "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
