# Phase 10 — Implementation Summary

## Architecture

ReverseLens Windows Desktop Analysis runs on the operator's Windows host in an interactive session, isolated from the Linux Docker Android/Web workers.

### Core components

1. **Central Catalog & Profiles (`desktop-runner/config/`)**
   - `desktop_targets.yaml`: Single source of truth for 25 Windows desktop applications across 5 categories (`video-editing`, `image-editing`, `media-audio-recording`, `development`, `utilities-engineering`).
   - `test_profiles.yaml`: 10 application-specific profiles (`video-editing`, `image-editing`, `screen-recording`, `audio-editing`, `media-player`, `code-editor`, `android-ide`, `game-engine`, `archive-manager`, `cad-engineering`).
   - Validated by `schemas/desktop-target-catalog.schema.json`, `schemas/desktop-test-profiles.schema.json`, `scripts/validate_phase0.py`, and `reverselens_desktop validate-registry`.

2. **Host Runner Package (`desktop-runner/reverselens_desktop/`)**
   - `registry.py`: Schema/constraint validator, case-insensitive lookup with aliases, dynamic package allowlist.
   - `discovery.py`: Registry-driven multi-process discovery supporting primary/secondary names, executable-stem exact matching, recursive child process tree collection, safe `AccessDenied` handling, delayed startup polling, and ambiguous-root detection.
   - `lifecycle.py`: Explicit installation states, `winget show` publisher verification before install, ownership tracking, graceful UIA close (checks absent PIDs before importing `pywinauto`; never force-kills), and six-condition conditional uninstall.
   - `evidence.py`: Standardized session folder layout (`manifest.json`, `desktop-session.json` mirror, `application.json`, `process-inventory.json`, per-engine dirs, `logs/`, `reports/*.md`), SHA-256 hashing, byte sizes, and zero fabricated files.
   - `core.py`: Enhanced adapters for `winapp-cli` (`status.json`, `ui-tree.json`, `screenshot.png`, `recording.mp4`, `logs/`, version), `pywinauto` (`windows.json`, `controls.json`), `pefile` (`pe-inventory.json` with architecture, headers, sections, entropy, imports, errors), and optional Windows 11+ `sysinternals-procmon` (`capture.pml`).
   - `cli.py`: Commands `doctor`, `validate-registry`, `list [--category]`, `info --app`, `inspect`, and `run`.
   - `agent.py`: API worker polling authenticated `/internal/v1/desktop/jobs/next`, resolving targets dynamically from `desktop_targets.yaml`, rechecking authorization expiry, supporting `preinstalled_only`, and performing `try/finally` safe cleanup.

3. **Universal Wrappers (`scripts/`)**
   - `desktop-app-lab.ps1` and `desktop-app-lab.sh`: Zero hardcoded app tables; delegate directly to `reverselens_desktop` for all 23 registered applications and flags (`--list`, `--category`, `--keep`, `--procmon`, `--duration`, `--preinstalled-only`, `--install-if-missing`, `--non-interactive`, `--help`).

4. **Backend & Database**
   - `backend/src/main/resources/db/migration/V10__desktop_application_registry.sql`: Non-destructive expansion of V9 dropping the 3-app CHECK constraint, allowing nullable `package_id` for `preinstalled_only` apps, and adding `application_id`, `category`, `installation_mode`, `test_profile_id`, and `preinstalled_only`.
   - `backend/src/main/java/io/reverselens/api/DesktopControllers.java`: `DesktopCatalogLoader` parses `desktop-runner/config/desktop_targets.yaml` via SnakeYAML; exposes `GET /api/v1/desktop/catalog`; validates `applicationId`, `packageId`, `installationMode`, `processNames`, and `engineIds` against the trusted catalog; enforces `preinstalledOnly` on server side; preserves `X-ReverseLens-Worker-Token` authentication.

5. **Security & Privacy Controls**
   - No arbitrary package IDs, executable paths, or shell commands accepted from API callers.
   - Pre-existing installations and vendor-managed tools are never uninstalled.
   - Shared runtimes, Creative Cloud, WinApp CLI, Python, pywinauto, and Procmon are never removed.
   - Raw UI trees, screenshots, recordings, and PML files remain host-local by default.
   - Procmon requires Windows 11 build 22000+ and explicit opt-in, and is clearly documented as unfiltered unless operator filters are applied.
