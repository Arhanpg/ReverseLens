CREATE TABLE phase6_quota_lock (
  singleton_id SMALLINT PRIMARY KEY CHECK (singleton_id=1),
  touched_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
INSERT INTO phase6_quota_lock(singleton_id) VALUES(1);
CREATE INDEX idx_engine_executions_active_target
  ON engine_executions(run_id, status) WHERE status IN ('queued','running');
CREATE INDEX idx_web_capture_runs_retention
  ON web_capture_runs(finished_at) WHERE status IN ('succeeded','partial','failed','cancelled');

-- Benchmark provenance rows must not prevent an owner from deleting an artifact.
-- Aggregate experiment records remain; target-scoped attempts/results/ground truth cascade.
ALTER TABLE benchmark_ground_truth
  DROP CONSTRAINT benchmark_ground_truth_target_id_fkey;
ALTER TABLE benchmark_ground_truth
  ADD CONSTRAINT benchmark_ground_truth_target_id_fkey
  FOREIGN KEY (target_id) REFERENCES targets(id) ON DELETE CASCADE;

ALTER TABLE benchmark_attempts
  DROP CONSTRAINT benchmark_attempts_target_id_fkey;
ALTER TABLE benchmark_attempts
  ADD CONSTRAINT benchmark_attempts_target_id_fkey
  FOREIGN KEY (target_id) REFERENCES targets(id) ON DELETE CASCADE;

ALTER TABLE benchmark_results
  DROP CONSTRAINT benchmark_results_target_id_fkey;
ALTER TABLE benchmark_results
  ADD CONSTRAINT benchmark_results_target_id_fkey
  FOREIGN KEY (target_id) REFERENCES targets(id) ON DELETE CASCADE;
