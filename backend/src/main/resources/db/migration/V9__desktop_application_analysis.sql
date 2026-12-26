-- Desktop application inspection executes on an authorized Windows host agent,
-- not inside the Linux Android/Web Docker workers.
CREATE TABLE desktop_targets (
  id UUID PRIMARY KEY,
  display_name VARCHAR(200) NOT NULL,
  package_id VARCHAR(128) NOT NULL CHECK (package_id IN ('ByteDance.CapCut','Wondershare.Filmora','BlenderFoundation.Blender')),
  process_names JSONB NOT NULL,
  authorization_basis VARCHAR(64) NOT NULL,
  authorization_reference VARCHAR(2000) NOT NULL,
  authorization_confirmed BOOLEAN NOT NULL CHECK (authorization_confirmed = TRUE),
  authorization_expires_at TIMESTAMPTZ NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_desktop_targets_created ON desktop_targets(created_at DESC);
CREATE INDEX idx_desktop_targets_expiry ON desktop_targets(authorization_expires_at);

CREATE TABLE desktop_analysis_sessions (
  id UUID PRIMARY KEY,
  desktop_target_id UUID NOT NULL REFERENCES desktop_targets(id) ON DELETE RESTRICT,
  status VARCHAR(24) NOT NULL CHECK (status IN ('queued','running','succeeded','partial','failed','cancelled')),
  requested_engine_ids JSONB NOT NULL,
  duration_seconds INTEGER NOT NULL CHECK (duration_seconds BETWEEN 1 AND 180),
  capture_procmon BOOLEAN NOT NULL DEFAULT FALSE,
  install_if_missing BOOLEAN NOT NULL DEFAULT TRUE,
  uninstall_after BOOLEAN NOT NULL DEFAULT TRUE,
  host_label VARCHAR(200),
  manifest_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  error_summary VARCHAR(4000),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  started_at TIMESTAMPTZ,
  finished_at TIMESTAMPTZ
);
CREATE INDEX idx_desktop_sessions_target ON desktop_analysis_sessions(desktop_target_id,created_at DESC);
CREATE INDEX idx_desktop_sessions_status ON desktop_analysis_sessions(status,created_at);

CREATE TABLE desktop_engine_executions (
  id UUID PRIMARY KEY,
  session_id UUID NOT NULL REFERENCES desktop_analysis_sessions(id) ON DELETE CASCADE,
  engine_id VARCHAR(64) NOT NULL,
  status VARCHAR(24) NOT NULL CHECK (status IN ('queued','running','succeeded','partial','failed','unavailable','unsupported_platform','not_requested')),
  manifest_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  started_at TIMESTAMPTZ,
  finished_at TIMESTAMPTZ,
  error_summary VARCHAR(4000),
  UNIQUE(session_id,engine_id)
);

CREATE TABLE desktop_evidence (
  id UUID PRIMARY KEY,
  session_id UUID NOT NULL REFERENCES desktop_analysis_sessions(id) ON DELETE CASCADE,
  engine_id VARCHAR(64) NOT NULL,
  evidence_type VARCHAR(64) NOT NULL,
  artifact_name VARCHAR(512) NOT NULL,
  artifact_sha256 CHAR(64) NOT NULL,
  size_bytes BIGINT NOT NULL CHECK (size_bytes >= 0),
  host_local_path VARCHAR(2048),
  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE(session_id,engine_id,artifact_name)
);
CREATE INDEX idx_desktop_evidence_session ON desktop_evidence(session_id,engine_id);
