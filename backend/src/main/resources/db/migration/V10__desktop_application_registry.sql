-- Non-destructive migration expanding Phase 10 desktop_targets to support
-- the central desktop_targets.yaml registry and preinstalled-only applications.
ALTER TABLE desktop_targets DROP CONSTRAINT IF EXISTS desktop_targets_package_id_check;
ALTER TABLE desktop_targets ALTER COLUMN package_id DROP NOT NULL;

ALTER TABLE desktop_targets ADD COLUMN IF NOT EXISTS application_id VARCHAR(64);
ALTER TABLE desktop_targets ADD COLUMN IF NOT EXISTS category VARCHAR(64);
ALTER TABLE desktop_targets ADD COLUMN IF NOT EXISTS installation_mode VARCHAR(32) NOT NULL DEFAULT 'winget_or_preinstalled';
ALTER TABLE desktop_targets ADD COLUMN IF NOT EXISTS test_profile_id VARCHAR(64);

CREATE INDEX IF NOT EXISTS idx_desktop_targets_application_id ON desktop_targets(application_id);

ALTER TABLE desktop_analysis_sessions ADD COLUMN IF NOT EXISTS preinstalled_only BOOLEAN NOT NULL DEFAULT FALSE;
