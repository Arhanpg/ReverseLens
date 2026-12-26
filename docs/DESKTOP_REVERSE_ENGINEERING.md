# ReverseLens Desktop Application Analysis

## Why a Windows host runner is required

The Android engines run in the Linux analysis worker; the web engines run in an isolated Playwright worker. Neither can inspect the actual Windows desktop UI Automation tree. Desktop UI inspection must execute on the Windows machine and in the operator's interactive session.

The host runner is a separate execution boundary and must not be moved into the Linux worker container.

## Central application catalog

ReverseLens uses a single source of truth for desktop targets and test profiles:

- **Application catalog:** `desktop-runner/config/desktop_targets.yaml` (23 applications across 5 categories)
- **Test profiles:** `desktop-runner/config/test_profiles.yaml` (10 specialized profiles)
- **JSON Schemas:** `schemas/desktop-target-catalog.schema.json` and `schemas/desktop-test-profiles.schema.json`

The Python CLI, PowerShell wrapper, Bash wrapper, Windows host agent, and Spring Boot backend (`DesktopCatalogLoader`) all consume this central catalog instead of maintaining duplicate hardcoded allowlists.

See the complete verified matrix in [`docs/phase-10/APPLICATION_TEST_MATRIX.md`](phase-10/APPLICATION_TEST_MATRIX.md) and separate web testing profiles in [`docs/phase-10/WEB_TEST_PROFILES.md`](phase-10/WEB_TEST_PROFILES.md).

## Integrated engines

| Engine ID | Tool | Purpose | Compatibility |
|---|---|---|---|
| `winapp-cli` | Microsoft WinApp CLI | UIA status, semantic tree (`status.json`, `ui-tree.json`), `screenshot.png`, `recording.mp4`, command logs & version | Windows 10+; public preview |
| `pywinauto` | pywinauto | Independent UIA/Win32 window (`windows.json`) and control (`controls.json`) inventory | Windows host |
| `pefile` | pefile | PE headers, architecture, subsystem, image base, entry point, sections/entropy, import DLL names and SHA-256 hashes | Windows host |
| `sysinternals-procmon` | Sysinternals Process Monitor | Optional bounded system-wide file/registry/process/thread trace (`capture.pml`) | Current 4.21 docs list Windows 11 build 22000+; disabled on Windows 10 |

GPU-rendered canvas and custom-drawn timeline surfaces may expose little semantic UIA structure. Retain visual evidence and report `partial` coverage honestly rather than fabricating controls.

## Universal CLI commands

### Native PowerShell

```powershell
# List applications
.\scripts\desktop-app-lab.ps1 -List
.\scripts\desktop-app-lab.ps1 -List -Category video-editing

# Inspect a preinstalled application (safe default; no WinGet install)
.\scripts\desktop-app-lab.ps1 -App blender -PreinstalledOnly
.\scripts\desktop-app-lab.ps1 -App premiere-pro -PreinstalledOnly
.\scripts\desktop-app-lab.ps1 -App vscode -PreinstalledOnly

# Allow verified WinGet install if absent and keep installed after test
.\scripts\desktop-app-lab.ps1 -App capcut -InstallIfMissing -KeepApplicationInstalled

# Longer capture duration and optional Procmon (Windows 11+)
.\scripts\desktop-app-lab.ps1 -App capcut -DurationSeconds 30 -CaptureProcmon
```

### Git Bash / WSL wrapper (delegates to native Windows PowerShell)

```bash
bash scripts/desktop-app-lab.sh --list
bash scripts/desktop-app-lab.sh --list --category video-editing
bash scripts/desktop-app-lab.sh --list --category image-editing
bash scripts/desktop-app-lab.sh --list --category development

bash scripts/desktop-app-lab.sh capcut
bash scripts/desktop-app-lab.sh filmora
bash scripts/desktop-app-lab.sh blender
bash scripts/desktop-app-lab.sh premiere-pro --preinstalled-only
bash scripts/desktop-app-lab.sh blender --keep
bash scripts/desktop-app-lab.sh capcut --duration 30
bash scripts/desktop-app-lab.sh capcut --procmon
```

### Direct Python CLI

```powershell
py -m reverselens_desktop doctor
py -m reverselens_desktop validate-registry
py -m reverselens_desktop list --category media-audio-recording
py -m reverselens_desktop info --app obs-studio
py -m reverselens_desktop inspect --app blender --out .\desktop-reports\blender\manual --duration 12
```

## Safe install & uninstall lifecycle

Installation states tracked per session: `already_installed`, `installed_by_runner`, `manual_install_required`, `install_unavailable`, `install_failed`, `installed_launch_failed`.

Automatic uninstall runs **only** when all six conditions hold:
1. Application was absent before the current test.
2. ReverseLens installed that exact package during the current session.
3. Registry `uninstall_policy` permits uninstall.
4. `--keep` / `-KeepApplicationInstalled` was not requested.
5. Application closed gracefully via UIA (never force-killed).
6. Recorded package ID matches the target registry entry.

## Evidence bundle layout

Each session writes to `desktop-reports/<application-id>/<session-id>/` with `manifest.json`, `desktop-session.json` (compatibility mirror), `application.json`, `process-inventory.json`, per-engine folders (`winapp-cli/`, `pywinauto/`, `pefile/`, `procmon/` only when selected), `logs/`, and `reports/*.md`. Raw screenshots, recordings, UI trees, and PML traces remain local and must never be committed to Git.

## Privacy and security controls

- `preinstalled_only` apps never trigger WinGet install or uninstall.
- WinGet installs verify package publisher via `winget show --id <ID> --exact --source winget` before installing.
- Procmon is disabled by default, bounded (3–60 s), gated to Windows 11 build 22000+, and flagged as unfiltered/system-wide.
- Process command lines, credentials, tokens, and environment variables are excluded from evidence manifests.
- All subprocess calls use argument arrays with `shell=False`.
