# Phase 10 — Windows Desktop Analysis Checklist

## Product and architecture
- [x] Separate Windows host runner; do not run UI Automation from the Linux worker.
- [x] Register WinApp CLI, pywinauto, PE metadata and optional Procmon engines.
- [x] Expand central single-source-of-truth catalog to 25 desktop targets across 5 categories (`desktop-runner/config/desktop_targets.yaml`).
- [x] Add 10 specialized test profiles (`desktop-runner/config/test_profiles.yaml`).
- [x] Add JSON schemas for catalog and test profiles and integrate them into `validate_phase0.py`.
- [x] Replace hardcoded 3-app CLI wrappers (`desktop-app-lab.ps1` / `.sh`) with universal registry-driven interface.
- [x] Add registry-driven multi-process discovery with process-tree collection and ambiguity detection.
- [x] Add WinGet publisher verification (`winget show --id ... --exact`), explicit install states, and 6-condition conditional uninstall.
- [x] Fix baseline graceful close bug (check empty PIDs before importing `pywinauto`).
- [x] Standardize session evidence layout (`manifest.json`, `application.json`, `process-inventory.json`, per-engine artifacts, `logs/`, `reports/*.md`).
- [x] Add non-destructive Flyway migration `V10__desktop_application_registry.sql`.
- [x] Update Spring Boot `DesktopControllers.java` to load and validate against `desktop_targets.yaml` and expose `GET /api/v1/desktop/catalog`.
- [x] Document separate web application testing profiles (`docs/phase-10/WEB_TEST_PROFILES.md`).
- [x] Add comprehensive unit tests (`test_registry`, `test_discovery`, `test_lifecycle`, `test_evidence`, `test_cli`, `test_core`, `test_agent`, `test_phase0_contracts`).
- [x] Expand `.github/workflows/desktop-runner-validation.yml` with registry validation, PowerShell/Bash syntax checks, and Phase 0 contracts.
- [x] Retain 16 previously checked WinGet packages; add OpenShot as a WinGet-managed candidate whose exact publisher is rechecked before install; classify 8 vendor/Store-managed targets as `preinstalled_only`.
- [ ] Run backend Maven tests (`mvn -B -f backend/pom.xml test`) in an environment with Java 21 + Maven (CI workflow covers this).
- [ ] Run GitHub Actions `desktop-runner-validation`, `winapp-cli-smoke` and `wincore-automation-smoke` on the pull request branch.
- [ ] Run real interactive Windows acceptance tests on disposable projects for target applications and review evidence bundles before updating `testing_status`.
- [ ] Run `scripts/setup-desktop-automation.ps1` on an unlocked Windows host to install Appium 4/WinCore and Python extras before real desktop automation.
- [ ] Review Procmon license/EULA and add process-scoped filter profiles before relying on PML output.
- [ ] Add secure upload endpoint if raw desktop evidence must be browsed from the web UI.
- [ ] Add cancellation, host heartbeat, stale desktop-session recovery and job requeue semantics.

## Autonomous desktop testing upgrade

- [x] Add central desktop engine catalog with Appium WinCore, WinApp CLI, pywinauto, pefile, LIEF, ILSpyCmd, Ghidra, Tesseract, Playwright CDP, Procmon and FFprobe roles.
- [x] Add Appium WinCore HWND attach adapter with loopback-only server, protected target-app lifetime, UIA/MSAA control tree and screenshot evidence.
- [x] Add declarative scenario interpreter with exact locators, bounded waits, explicit safety block, per-step screenshots/XML, file/media assertions and feature evidence matrix.
- [x] Add synthetic video/audio/image/SRT fixture pack with SHA-256 manifest and FFprobe validation.
- [x] Add app-version detection from PE version resources and executable file version metadata.
- [x] Add unattended \`auto-test\` lifecycle and sequential five-app batch orchestration.
- [x] Add L0/L1/L2/L3 maturity, workflow-results.md, and a strict rule that passive capture never permits a full conclusion.
- [x] Add bounded LIEF/ILSpy/Ghidra static-analysis adapters and a deep-batch readiness report.
- [x] Add AntiGravity scenario-authoring instructions derived from actual UIA tree/screenshots.
- [ ] Pass Windows Python desktop-runner and scenario unit tests on the new branch.
- [ ] Pass the real Appium WinCore Notepad HWND attach smoke on a Windows interactive runner.
- [ ] Complete app/version-specific generated scenarios and verify at least one real local editor export per target before changing any application testing status.
- [ ] Review redacted output bundles and update Reverse-Engineering-Output only with verified run evidence, never placeholder or synthesized results.

## Definition of Done

- Python unit, registry, lifecycle, discovery, evidence, and CLI tests pass.
- Phase 0 schemas, engine registry, desktop catalog, and test profiles validate.
- PowerShell and Bash wrapper syntax validate cleanly.
- Pre-installed applications are never uninstalled.
- Newly installed applications are removed only when all 6 ownership/policy/close gates hold.
- Procmon is never started on Windows 10 or without explicit opt-in.
- Evidence manifests contain SHA-256, byte size, relative paths, and zero raw secrets or command lines.
- All local acceptance gaps are recorded honestly.
