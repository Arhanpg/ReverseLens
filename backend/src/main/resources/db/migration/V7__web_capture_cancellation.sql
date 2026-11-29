-- A running browser worker needs a durable intermediate cancellation state.
-- The worker acknowledges it as cancelled after closing its browser context.
ALTER TABLE web_capture_runs
  DROP CONSTRAINT IF EXISTS web_capture_runs_status_check;

ALTER TABLE web_capture_runs
  ADD CONSTRAINT web_capture_runs_status_check
  CHECK (status IN (
    'queued', 'running', 'cancel_requested',
    'succeeded', 'partial', 'failed', 'cancelled'
  ));

CREATE INDEX idx_web_capture_runs_cancel_requested
  ON web_capture_runs(status, created_at)
  WHERE status = 'cancel_requested';
