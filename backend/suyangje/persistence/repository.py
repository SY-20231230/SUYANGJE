"""SQLite repository. Explicit transactions, foreign keys on, no update or delete API."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ..domain.enums import RunState, Verdict
from ..domain.ids import digest, new_id, utc_now
from ..policy.fingerprint import PolicyRecord
from ..policy.registry import ScenarioCatalog, TargetRegistry
from .migration import MigrationError, upgrade

_JSON_SUFFIX = "_json"


def _row(row: sqlite3.Row) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in row.keys():
        value = row[key]
        if key.endswith(_JSON_SUFFIX):
            out[key.removesuffix(_JSON_SUFFIX)] = None if value is None else json.loads(value)
        else:
            out[key] = value
    return out


class Repository:
    def __init__(self, path: Path):
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._path, isolation_level=None, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def _query(self, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
        conn = sqlite3.connect(self._path, timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            return [_row(r) for r in conn.execute(sql, args)]
        finally:
            conn.close()

    # -- setup ------------------------------------------------------------
    def initialize(self, targets: TargetRegistry, scenarios: ScenarioCatalog) -> None:
        self.migration_backup = upgrade(self._path, Path(__file__).with_name("schema.sql").read_text("utf-8"))
        with self._tx() as c:
            for t in targets.all():
                c.execute(
                    "INSERT INTO test_targets VALUES (?,?,?,?,?) ON CONFLICT (target_id) DO UPDATE SET name=excluded.name,"
                    " configuration_version=excluded.configuration_version, scope_summary=excluded.scope_summary, enabled=excluded.enabled",
                    (t.target_id, t.name, t.configuration_version, t.scope_summary, int(t.enabled)),
                )
            for r in scenarios.recommendations.values():
                c.execute("INSERT INTO recommendations VALUES (?,?,?,?,?) ON CONFLICT (recommendation_id) DO NOTHING",
                          (r.recommendation_id, r.check_id, r.condition, r.description, scenarios.version))
            for s in scenarios.scenarios.values():
                c.execute("INSERT INTO scenarios VALUES (?,?,?,?) ON CONFLICT (scenario_id, version) DO NOTHING", (s.scenario_id, s.version, s.name, s.catalog_version))
                for pos, check_id in enumerate(s.check_ids, 1):
                    check = scenarios.check(check_id)
                    c.execute("INSERT INTO scenario_items VALUES (?,?,?,?,?,?) ON CONFLICT (scenario_id, version, position) DO NOTHING",
                              (s.scenario_id, s.version, pos, check_id, check.stage, check.expected_behavior))
                # Runs are read back against the stored plan, so one version may never mean two plans.
                stored = c.execute("SELECT check_id, stage FROM scenario_items WHERE scenario_id=? AND version=? ORDER BY position", (s.scenario_id, s.version))
                if [tuple(r) for r in stored] != [(i, scenarios.check(i).stage) for i in s.check_ids]:
                    raise MigrationError(f"{s.scenario_id} v{s.version}의 점검 항목이 저장된 계획과 다릅니다. 항목을 바꾸려면 시나리오 버전을 올려야 합니다.")

    def scenario_plan(self, scenario_id: str, version: str) -> list[tuple[str, int]]:
        """Checks and levels as registered for that version, even if the current files no longer list it."""
        rows = self._query("SELECT check_id, stage FROM scenario_items WHERE scenario_id=? AND version=? ORDER BY position", (scenario_id, version))
        return [(r["check_id"], r["stage"]) for r in rows]

    def close_interrupted(self) -> int:
        """Runs left open by a crash become FAILED. They are never restarted."""
        rows = self._query("SELECT run_id FROM validation_runs WHERE state IN ('REQUESTED','RUNNING')")
        for row in rows:
            run_id = row["run_id"]
            with self._tx() as c:
                c.execute("UPDATE validation_runs SET state='RUNNING' WHERE run_id=?", (run_id,))
                stored = c.execute("SELECT expected_json FROM run_policy_records WHERE run_id=?", (run_id,)).fetchone()
                expected = {e["check_id"]: e["expected_behavior"] for e in json.loads(stored[0])} if stored else {}
                for item in self._missing_items(c, run_id):
                    self._insert_result(c, run_id, item["check_id"], item["stage"], Verdict.SKIPPED, expected.get(item["check_id"], item["expected_behavior"]),
                                        "점검하지 않음", "서비스가 중단되어 실행하지 못함", 0, None, "요청 결과 없음. 사유: SERVICE_INTERRUPTED")
                c.execute("UPDATE validation_runs SET state=?, finished_at=?, stop_reason=? WHERE run_id=?",
                          (RunState.FAILED, utc_now(), "SERVICE_INTERRUPTED", run_id))
        return len(rows)

    @staticmethod
    def _missing_items(c: sqlite3.Connection, run_id: str) -> list[sqlite3.Row]:
        return c.execute(
            "SELECT i.check_id, i.stage, i.expected_behavior FROM scenario_items i JOIN validation_runs r"
            " ON r.scenario_id=i.scenario_id AND r.scenario_version=i.version WHERE r.run_id=?"
            " AND i.check_id NOT IN (SELECT check_id FROM validation_results WHERE run_id=?) ORDER BY i.position",
            (run_id, run_id),
        ).fetchall()

    # -- original records -------------------------------------------------
    def create_run(self, *, target_id: str, configuration_version: str, scenario_id: str, scenario_version: str,
                   catalog_version: str, scope_summary: str, planned_count: int, approval_reference: str | None,
                   previous_run_id: str | None, policy: PolicyRecord, rejected_reason: str | None = None) -> str:
        run_id, now = new_id(), utc_now()
        rejected = rejected_reason is not None
        with self._tx() as c:
            c.execute(
                "INSERT INTO validation_runs (run_id,target_id,configuration_version,scenario_id,scenario_version,catalog_version,"
                "state,approved_scope_summary,approval_reference,planned_count,started_at,finished_at,duration_ms,previous_run_id,stop_reason)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, target_id, configuration_version, scenario_id, scenario_version, catalog_version,
                 RunState.REJECTED if rejected else RunState.REQUESTED, scope_summary, approval_reference, planned_count,
                 now, now if rejected else None, 0 if rejected else None, previous_run_id, rejected_reason),
            )
            c.execute("INSERT INTO run_policy_records VALUES (?,?,?,?,?,?,?,?)",
                      (run_id, policy.policy_version, policy.criteria_hash, policy.target_config_hash, json.dumps(policy.snapshot, ensure_ascii=False),
                       json.dumps(policy.expected, ensure_ascii=False), policy.engine_version, now))
        return run_id

    def mark_running(self, run_id: str) -> None:
        with self._tx() as c:
            c.execute("UPDATE validation_runs SET state='RUNNING', started_at=? WHERE run_id=?", (utc_now(), run_id))

    def set_request_count(self, run_id: str, count: int) -> None:
        with self._tx() as c:
            c.execute("UPDATE validation_runs SET request_count=? WHERE run_id=?", (count, run_id))

    def finish_run(self, run_id: str, state: RunState, duration_ms: int, request_count: int, stop_reason: str | None) -> None:
        with self._tx() as c:
            c.execute("UPDATE validation_runs SET state=?, finished_at=?, duration_ms=?, request_count=?, stop_reason=? WHERE run_id=?",
                      (state, utc_now(), duration_ms, request_count, stop_reason, run_id))

    def add_lab_recheck(self, run_id: str, outcome: str, approved: str, observed: str | None) -> None:
        with self._tx() as c:
            c.execute("INSERT INTO run_lab_rechecks VALUES (?,?,?,?,?)", (run_id, outcome, approved, observed, utc_now()))

    @staticmethod
    def _insert_result(c: sqlite3.Connection, run_id: str, check_id: str, stage: int, verdict: Verdict, expected: str,
                       observed: str, reason: str, duration_ms: int, recommendation_id: str | None, evidence: str) -> None:
        result_id = new_id()
        c.execute("INSERT INTO validation_results VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (result_id, run_id, check_id, stage, verdict, expected, observed, reason, duration_ms, recommendation_id))
        c.execute("INSERT INTO evidence VALUES (?,?,?,?,?)", (new_id(), result_id, evidence, digest(evidence), utc_now()))

    def add_result(self, *args: Any) -> None:
        with self._tx() as c:
            self._insert_result(c, *args)

    # -- reads ------------------------------------------------------------
    def list_runs(self, limit: int, target_id: str | None = None) -> list[dict]:
        return self._query("SELECT * FROM validation_runs WHERE ? IS NULL OR target_id=? ORDER BY started_at DESC, rowid DESC LIMIT ?", (target_id, target_id, limit))

    def policies(self, run_ids: list[str]) -> dict[str, dict]:
        marks = ",".join("?" * len(run_ids))
        return {r["run_id"]: r for r in self._query(f"SELECT * FROM run_policy_records WHERE run_id IN ({marks})", tuple(run_ids))}

    def lab_rechecks(self, run_ids: list[str]) -> dict[str, dict]:
        marks = ",".join("?" * len(run_ids))
        return {r["run_id"]: r for r in self._query(f"SELECT * FROM run_lab_rechecks WHERE run_id IN ({marks})", tuple(run_ids))}

    def finished_steps(self, run_ids: list[str]) -> dict[str, dict]:
        """Per run: source of each completed agent step, and whether any task exists at all."""
        out: dict[str, dict] = {}
        marks = ",".join("?" * len(run_ids))
        for r in self._query(f"SELECT run_id, agent_id, phase, state, source_type FROM agent_tasks WHERE run_id IN ({marks})", tuple(run_ids)):
            steps = out.setdefault(r["run_id"], {})
            if r["state"] == "COMPLETED":
                steps[(r["agent_id"], r["phase"])] = r["source_type"]
        return out

    def get_run(self, run_id: str) -> dict | None:
        rows = self._query("SELECT * FROM validation_runs WHERE run_id=?", (run_id,))
        return rows[0] if rows else None

    def results(self, run_id: str) -> list[dict]:
        rows = self._query("SELECT * FROM validation_results WHERE run_id=? ORDER BY check_id", (run_id,))
        evidence = self._query("SELECT e.* FROM evidence e JOIN validation_results r USING (result_id) WHERE r.run_id=? ORDER BY e.rowid", (run_id,))
        for row in rows:
            row["evidence"] = [e for e in evidence if e["result_id"] == row["result_id"]]
        return rows

    def verdict_counts(self, run_ids: list[str]) -> dict[str, dict[str, int]]:
        if not run_ids:
            return {}
        marks = ",".join("?" * len(run_ids))
        out: dict[str, dict[str, int]] = {}
        for r in self._query(f"SELECT run_id, verdict, COUNT(*) AS n FROM validation_results WHERE run_id IN ({marks}) GROUP BY run_id, verdict", tuple(run_ids)):
            out.setdefault(r["run_id"], {})[r["verdict"]] = r["n"]
        return out

    # -- AI records (separate, append-only) -------------------------------
    def analysis(self, run_id: str) -> dict[str, list[dict]]:
        return {
            table: self._query(f"SELECT * FROM {table} WHERE run_id=? ORDER BY rowid", (run_id,))
            for table in ("agent_tasks", "agent_assessments", "audit_reviews", "command_decisions", "reports")
        }

    def task_exists(self, task_id: str) -> bool:
        return bool(self._query("SELECT 1 AS x FROM agent_tasks WHERE task_id=?", (task_id,)))

    def step_completed(self, run_id: str, agent_id: str, phase: str) -> bool:
        return bool(self._query("SELECT 1 AS x FROM agent_tasks WHERE run_id=? AND agent_id=? AND phase=? AND state='COMPLETED'", (run_id, agent_id, phase)))

    def invocation_used(self, invocation_ref: str) -> bool:
        return bool(self._query("SELECT 1 AS x FROM agent_tasks WHERE invocation_ref=?", (invocation_ref,)))

    def add_analysis(self, rows: list[tuple[str, dict[str, Any]]]) -> None:
        """Insert one task and its records atomically. Lists and dicts go to *_json columns."""
        with self._tx() as c:
            for table, values in rows:
                cols, args = [], []
                for key, value in values.items():
                    is_json = isinstance(value, (list, dict))
                    cols.append(key + _JSON_SUFFIX if is_json else key)
                    args.append(json.dumps(value, ensure_ascii=False) if is_json else value)
                c.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", args)
