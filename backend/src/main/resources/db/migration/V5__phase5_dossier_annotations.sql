CREATE TABLE dossier_annotations (
  id UUID PRIMARY KEY,
  run_id UUID NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
  engine_id VARCHAR(64) NOT NULL DEFAULT '',
  evidence_path VARCHAR(2048) NOT NULL,
  evidence_sha256 CHAR(64) NOT NULL CHECK(evidence_sha256 ~ '^[a-fA-F0-9]{64}$'),
  claim_type VARCHAR(24) NOT NULL CHECK(claim_type IN ('observation','hypothesis','finding')),
  severity VARCHAR(24) NOT NULL CHECK(severity IN ('informational','low','medium','high','critical','not_assessed')),
  title VARCHAR(300) NOT NULL,
  notes VARCHAR(4000) NOT NULL DEFAULT '',
  confidence VARCHAR(16) NOT NULL CHECK(confidence IN ('low','medium','high','unknown')),
  validation_status VARCHAR(32) NOT NULL CHECK(validation_status IN
    ('unreviewed','confirmed','false_positive','accepted_risk','needs_more_evidence')),
  reviewer VARCHAR(200) NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_dossier_annotations_run_updated ON dossier_annotations(run_id, updated_at DESC);
CREATE INDEX idx_dossier_annotations_run_status ON dossier_annotations(run_id, claim_type, validation_status);
