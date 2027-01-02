-- SUYANGJE schema (ARCHITECTURE §7). Changing a table that already exists here also needs migration.REBUILT. agent_tasks.payload_json is the one
-- approved addition: it keeps validated role output that has no column of its own.
CREATE TABLE IF NOT EXISTS test_targets (
  target_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  configuration_version TEXT NOT NULL,
  scope_summary TEXT NOT NULL,
  enabled INTEGER NOT NULL CHECK (enabled IN (0, 1))
);
CREATE TABLE IF NOT EXISTS scenarios (
  scenario_id TEXT NOT NULL,
  version TEXT NOT NULL,
  name TEXT NOT NULL,
  catalog_version TEXT NOT NULL,
  PRIMARY KEY (scenario_id, version)
);
CREATE TABLE IF NOT EXISTS scenario_items (
  scenario_id TEXT NOT NULL,
  version TEXT NOT NULL,
  position INTEGER NOT NULL,
  check_id TEXT NOT NULL,
  stage INTEGER NOT NULL CHECK (stage IN (1, 2, 3, 4)),
  expected_behavior TEXT NOT NULL,
  PRIMARY KEY (scenario_id, version, position),
  FOREIGN KEY (scenario_id, version) REFERENCES scenarios (scenario_id, version)
);
CREATE TABLE IF NOT EXISTS recommendations (
  recommendation_id TEXT PRIMARY KEY,
  check_id TEXT NOT NULL,
  condition TEXT NOT NULL,
  description TEXT NOT NULL,
  catalog_version TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS validation_runs (
  run_id TEXT PRIMARY KEY,
  target_id TEXT NOT NULL REFERENCES test_targets (target_id),
  configuration_version TEXT NOT NULL,
  scenario_id TEXT NOT NULL,
  scenario_version TEXT NOT NULL,
  catalog_version TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('REQUESTED','REJECTED','RUNNING','COMPLETED','CANCELLED','LIMIT_REACHED','FAILED')),
  approved_scope_summary TEXT NOT NULL,
  approval_reference TEXT,
  planned_count INTEGER NOT NULL,
  request_count INTEGER NOT NULL DEFAULT 0,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  duration_ms INTEGER,
  previous_run_id TEXT REFERENCES validation_runs (run_id),
  stop_reason TEXT,
  FOREIGN KEY (scenario_id, scenario_version) REFERENCES scenarios (scenario_id, version)
);
CREATE TABLE IF NOT EXISTS validation_results (
  result_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES validation_runs (run_id),
  check_id TEXT NOT NULL,
  stage INTEGER NOT NULL,
  verdict TEXT NOT NULL CHECK (verdict IN ('PASS','FINDING','INCONCLUSIVE','SKIPPED','ERROR')),
  expected_behavior TEXT NOT NULL,
  observed_summary TEXT NOT NULL,
  reason TEXT NOT NULL,
  duration_ms INTEGER NOT NULL,
  recommendation_id TEXT REFERENCES recommendations (recommendation_id),
  UNIQUE (run_id, check_id)
);
CREATE TABLE IF NOT EXISTS evidence (
  evidence_id TEXT PRIMARY KEY,
  result_id TEXT NOT NULL REFERENCES validation_results (result_id),
  evidence_summary TEXT NOT NULL,
  evidence_digest TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_tasks (
  task_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES validation_runs (run_id),
  agent_id TEXT NOT NULL CHECK (agent_id IN ('YANGGWANG','MAEKCHEOLJANG','UMUNSUL','NAEHOA','UJUNGMUN','BAEGU','GOKSAJEONG')),
  role TEXT NOT NULL,
  phase TEXT NOT NULL CHECK (phase IN ('ASSIGN','REVIEW','INITIAL','CROSS_REVIEW','DECIDE','REPORT')),
  state TEXT NOT NULL CHECK (state IN ('COMPLETED','FAILED','HELD')),
  source_type TEXT NOT NULL CHECK (source_type IN ('ACTUAL','MANUAL','SIMULATED')),
  invocation_ref TEXT,
  input_snapshot_digest TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT,
  model_label TEXT,
  usage_json TEXT,
  error_reason TEXT,
  payload_json TEXT,
  CHECK (source_type <> 'ACTUAL' OR invocation_ref IS NOT NULL)
);
CREATE TABLE IF NOT EXISTS agent_assessments (
  assessment_id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES agent_tasks (task_id),
  run_id TEXT NOT NULL REFERENCES validation_runs (run_id),
  check_id TEXT NOT NULL,
  assessment_summary TEXT NOT NULL,
  unknowns_json TEXT NOT NULL,
  evidence_refs_json TEXT NOT NULL,
  confidence_basis TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('SUPPORTED','UNVERIFIED','DISPUTED'))
);
CREATE TABLE IF NOT EXISTS audit_reviews (
  review_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES validation_runs (run_id),
  task_id TEXT NOT NULL REFERENCES agent_tasks (task_id),
  phase TEXT NOT NULL CHECK (phase IN ('INITIAL','CROSS_REVIEW')),
  initial_review_id TEXT REFERENCES audit_reviews (review_id),
  referenced_assessments_json TEXT NOT NULL,
  consistency_status TEXT NOT NULL CHECK (consistency_status IN ('CONSISTENT','UNVERIFIED','DISPUTED')),
  discrepancy_reason TEXT,
  evidence_refs_json TEXT NOT NULL,
  CHECK ((phase = 'INITIAL') = (initial_review_id IS NULL))
);
CREATE TABLE IF NOT EXISTS command_decisions (
  decision_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES validation_runs (run_id),
  task_id TEXT NOT NULL REFERENCES agent_tasks (task_id),
  proposed_status TEXT NOT NULL CHECK (proposed_status IN ('PROPOSE_CONTINUE','HOLD','PROPOSE_REPORT','STOP','NEED_APPROVAL')),
  reason TEXT NOT NULL,
  evidence_refs_json TEXT NOT NULL,
  source_audit_refs_json TEXT NOT NULL,
  approval_required INTEGER NOT NULL CHECK (approval_required IN (0, 1)),
  approval_status TEXT NOT NULL CHECK (approval_status IN ('NOT_GRANTED','NOT_REQUIRED'))
);
CREATE TABLE IF NOT EXISTS reports (
  report_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES validation_runs (run_id),
  task_id TEXT REFERENCES agent_tasks (task_id),
  source_type TEXT NOT NULL,
  source_refs_json TEXT NOT NULL,
  summary_json TEXT NOT NULL,
  caveats_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_runs_target ON validation_runs (target_id, started_at);
CREATE INDEX IF NOT EXISTS ix_results_run ON validation_results (run_id);
CREATE INDEX IF NOT EXISTS ix_tasks_run ON agent_tasks (run_id, agent_id);
CREATE INDEX IF NOT EXISTS ix_audits_run ON audit_reviews (run_id);
CREATE INDEX IF NOT EXISTS ix_reports_run ON reports (run_id);
-- One finished review per role and phase; one platform invocation per task.
CREATE UNIQUE INDEX IF NOT EXISTS ux_tasks_completed ON agent_tasks (run_id, agent_id, phase) WHERE state = 'COMPLETED';
CREATE UNIQUE INDEX IF NOT EXISTS ux_tasks_invocation ON agent_tasks (invocation_ref) WHERE invocation_ref IS NOT NULL;

-- Original records are append-only, and closed once the run ends.
CREATE TRIGGER IF NOT EXISTS runs_final BEFORE UPDATE ON validation_runs
  WHEN OLD.state NOT IN ('REQUESTED','RUNNING') BEGIN SELECT RAISE(ABORT, 'finished run is immutable'); END;
CREATE TRIGGER IF NOT EXISTS runs_keep BEFORE DELETE ON validation_runs
  BEGIN SELECT RAISE(ABORT, 'runs cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS results_open BEFORE INSERT ON validation_results
  WHEN (SELECT state FROM validation_runs WHERE run_id = NEW.run_id) <> 'RUNNING'
  BEGIN SELECT RAISE(ABORT, 'run is not running'); END;
CREATE TRIGGER IF NOT EXISTS evidence_open BEFORE INSERT ON evidence
  WHEN (SELECT r.state FROM validation_runs r JOIN validation_results v USING (run_id) WHERE v.result_id = NEW.result_id) <> 'RUNNING'
  BEGIN SELECT RAISE(ABORT, 'run is not running'); END;
CREATE TRIGGER IF NOT EXISTS validation_results_no_update BEFORE UPDATE ON validation_results BEGIN SELECT RAISE(ABORT, 'validation_results is append-only'); END;
CREATE TRIGGER IF NOT EXISTS validation_results_no_delete BEFORE DELETE ON validation_results BEGIN SELECT RAISE(ABORT, 'validation_results is append-only'); END;
CREATE TRIGGER IF NOT EXISTS evidence_no_update BEFORE UPDATE ON evidence BEGIN SELECT RAISE(ABORT, 'evidence is append-only'); END;
CREATE TRIGGER IF NOT EXISTS evidence_no_delete BEFORE DELETE ON evidence BEGIN SELECT RAISE(ABORT, 'evidence is append-only'); END;
CREATE TRIGGER IF NOT EXISTS agent_tasks_no_update BEFORE UPDATE ON agent_tasks BEGIN SELECT RAISE(ABORT, 'agent_tasks is append-only'); END;
CREATE TRIGGER IF NOT EXISTS agent_tasks_no_delete BEFORE DELETE ON agent_tasks BEGIN SELECT RAISE(ABORT, 'agent_tasks is append-only'); END;
CREATE TRIGGER IF NOT EXISTS agent_assessments_no_update BEFORE UPDATE ON agent_assessments BEGIN SELECT RAISE(ABORT, 'agent_assessments is append-only'); END;
CREATE TRIGGER IF NOT EXISTS agent_assessments_no_delete BEFORE DELETE ON agent_assessments BEGIN SELECT RAISE(ABORT, 'agent_assessments is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_reviews_no_update BEFORE UPDATE ON audit_reviews BEGIN SELECT RAISE(ABORT, 'audit_reviews is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_reviews_no_delete BEFORE DELETE ON audit_reviews BEGIN SELECT RAISE(ABORT, 'audit_reviews is append-only'); END;
CREATE TRIGGER IF NOT EXISTS command_decisions_no_update BEFORE UPDATE ON command_decisions BEGIN SELECT RAISE(ABORT, 'command_decisions is append-only'); END;
CREATE TRIGGER IF NOT EXISTS command_decisions_no_delete BEFORE DELETE ON command_decisions BEGIN SELECT RAISE(ABORT, 'command_decisions is append-only'); END;
CREATE TRIGGER IF NOT EXISTS reports_no_update BEFORE UPDATE ON reports BEGIN SELECT RAISE(ABORT, 'reports is append-only'); END;
CREATE TRIGGER IF NOT EXISTS reports_no_delete BEFORE DELETE ON reports BEGIN SELECT RAISE(ABORT, 'reports is append-only'); END;

-- Schema version 1 (v0.1.1): what each run was judged by. Runs made before this table
-- existed have no row here, and none is ever created for them.
CREATE TABLE IF NOT EXISTS run_policy_records (
  run_id TEXT PRIMARY KEY REFERENCES validation_runs (run_id),
  policy_version TEXT,
  criteria_hash TEXT NOT NULL,
  target_config_hash TEXT NOT NULL,
  policy_snapshot_json TEXT NOT NULL,
  expected_json TEXT NOT NULL,
  engine_version TEXT NOT NULL,
  created_at TEXT NOT NULL
);
-- A policy record is written together with its run, before the run starts.
CREATE TRIGGER IF NOT EXISTS run_policy_records_open BEFORE INSERT ON run_policy_records
  WHEN (SELECT state FROM validation_runs WHERE run_id = NEW.run_id) NOT IN ('REQUESTED','REJECTED')
  BEGIN SELECT RAISE(ABORT, 'policy cannot be added to an earlier run'); END;
CREATE TRIGGER IF NOT EXISTS run_policy_records_no_update BEFORE UPDATE ON run_policy_records BEGIN SELECT RAISE(ABORT, 'run_policy_records is append-only'); END;
CREATE TRIGGER IF NOT EXISTS run_policy_records_no_delete BEFORE DELETE ON run_policy_records BEGIN SELECT RAISE(ABORT, 'run_policy_records is append-only'); END;

-- Schema version 2 (v0.2): scenario_items and agent_tasks accept levels 3 and 4, and the lab is
-- compared with the approved configuration once more when a run ends. Older runs have no row here.
CREATE TABLE IF NOT EXISTS run_lab_rechecks (
  run_id TEXT PRIMARY KEY REFERENCES validation_runs (run_id),
  outcome TEXT NOT NULL CHECK (outcome IN ('MATCHED','CHANGED','UNKNOWN')),
  approved_fingerprint TEXT NOT NULL,
  observed_fingerprint TEXT,
  checked_at TEXT NOT NULL
);
-- Written before the run is closed, never afterwards.
CREATE TRIGGER IF NOT EXISTS run_lab_rechecks_open BEFORE INSERT ON run_lab_rechecks
  WHEN (SELECT state FROM validation_runs WHERE run_id = NEW.run_id) <> 'RUNNING'
  BEGIN SELECT RAISE(ABORT, 'run is not running'); END;
CREATE TRIGGER IF NOT EXISTS run_lab_rechecks_no_update BEFORE UPDATE ON run_lab_rechecks BEGIN SELECT RAISE(ABORT, 'run_lab_rechecks is append-only'); END;
CREATE TRIGGER IF NOT EXISTS run_lab_rechecks_no_delete BEFORE DELETE ON run_lab_rechecks BEGIN SELECT RAISE(ABORT, 'run_lab_rechecks is append-only'); END;
