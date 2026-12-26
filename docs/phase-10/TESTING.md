# Phase 10 — Testing Guide

## Automated tests

Run on Windows PowerShell:

~~~powershell
py -m pip install -e .\desktop-runner[test]
py -m pytest .\desktop-runner\tests -q
py -m compileall -q .\desktop-runner\reverselens_desktop
py .\scripts\validate_phase0.py
~~~

Run backend tests:

~~~powershell
cd backend
.\mvnw.cmd test
cd ..
~~~

The repository currently uses Maven; if the wrapper is absent, install Maven and run mvn test from backend.

Run the three-app test matrix using the native PowerShell lab:
~~~powershell
.\scripts\desktop-app-lab.ps1 -App CapCut
.\scripts\desktop-app-lab.ps1 -App Filmora
.\scripts\desktop-app-lab.ps1 -App Blender
~~~

Equivalent Git Bash/WSL wrapper (still delegates all desktop work to native Windows PowerShell):
~~~bash
bash scripts/desktop-app-lab.sh CapCut
bash scripts/desktop-app-lab.sh Filmora
bash scripts/desktop-app-lab.sh Blender
~~~

## GitHub Actions

- Push/pull request path filter runs the Windows Python unit/schema validation job.
- workflow_dispatch also runs the separate WinApp CLI smoke job.
- The smoke job installs WinApp CLI from WinGet, starts Notepad, then checks WinApp status and UI tree inspection.
- CI validation does not claim CapCut, Filmora or Blender have been manually inspected.

## Desktop target matrix

| Test ID | Target | Required checks |
|---|---|---|
| APP-001 | CapCut Desktop | WinApp CLI status/tree, screenshot, pywinauto controls, PE hash and imports |
| APP-002 | Filmora Desktop | WinApp CLI status/tree, screenshot, pywinauto controls, PE hash and imports |
| APP-003 | Blender Desktop | WinApp CLI status/tree, Outliner/properties controls if exposed, short recording, PE hash |
| WEB-001 | Conduit Mini | Existing Playwright capture and offline analyzer regression |
| WEB-002 | Local React/Vite sample | DOM, routes, forms, lazy-loaded bundles, console events and local network observations |
| WEB-003 | Local Electron sample | Browser capture of local renderer plus Windows UIA inspection of the Electron desktop window |
| WEB-004 | Authorized staging sample | Explicit scope, host/path allowlist, short request cap, no login automation or private data extraction |

Web apps are tested through existing Playwright/Web Lab engines; they are not installed with WinGet.

## Expected output bundle

For every app session, inspect:
- desktop-session.json;
- winapp-cli command logs, PNG and MP4 where the environment supports them;
- pywinauto-uia.json;
- pe-inventory.json;
- optional procmon-capture.pml (Windows 11+ and explicit opt-in);
- evidence metadata with engine ID, relative path, SHA-256 and byte size.

A command returning partial/unavailable/unsupported_platform is not treated as engine success. Review the actual tree and output files before updating registry integration_status to integrated.

## Key negative tests

1. Runner refuses Linux/WSL/Docker execution.
2. Unknown package ID is rejected before WinGet.
3. Expired authorization is rejected before install/launch.
4. No matching app process returns a helpful message.
5. Procmon is unsupported on Windows 10.
6. Procmon does not run unless captureProcmon=true.
7. A preinstalled package is not removed.
8. A package installed by the current run is removed only when uninstallAfter=true and after the app closes gracefully; no process is force-killed.
9. Process command lines are not stored in the session manifest.
10. Evidence paths containing absolute or parent traversal segments are rejected by the backend.
