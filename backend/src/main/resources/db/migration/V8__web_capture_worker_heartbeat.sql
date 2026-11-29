-- A durable heartbeat distinguishes an active browser worker from a lost process.
ALTER TABLE web_capture_runs
  ADD COLUMN heartbeat_at TIMESTAMPTZ;

CREATE INDEX idx_web_capture_runs_worker_heartbeat
  ON web_capture_runs(status, heartbeat_at)
  WHERE status IN ('running', 'cancel_requested');
