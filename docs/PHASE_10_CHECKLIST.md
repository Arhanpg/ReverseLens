# Phase 10 — Windows Desktop Analysis Checklist

## Product and architecture
- [x] Separate Windows host runner; do not run UI Automation from the Linux worker.
- [x] Register WinApp CLI, pywinauto, PE metadata and optional Procmon engines.
- [x] Add desktop target/session/evidence tables through Flyway V9.
- [x] Add authenticated desktop worker job polling and status callback.
- [x] Add Windows runner install/inspect/uninstall lab.
- [x] Add CapCut, Filmora and Blender as first test targets.
- [x] Add authorization-expiry and package allowlist checks.
- [x] Add a hashed evidence inventory and database metadata persistence.
- [ ] Run the Windows GitHub Actions unit/schema job and inspect its logs.
- [ ] Run the opt-in WinApp CLI smoke workflow against Notepad.
- [ ] Run the lab manually against CapCut, Filmora and Blender on Windows 10.
- [ ] Attach reviewed synthetic-project reports and screenshots to a follow-up issue or local acceptance record.
- [ ] Verify the exact current WinGet package IDs/publishers on the test host.
- [ ] Review Procmon license/EULA and decide whether to retain the adapter.
- [ ] Add process-scoped Procmon filter profiles before relying on PML output.
- [ ] Add secure upload endpoint if raw desktop evidence must be browsed from the web UI.
- [ ] Add cancellation, host heartbeat, stale desktop-session recovery and job requeue semantics.

## Manual acceptance matrix

| App | Minimum run | Expected result |
|---|---|---|
| CapCut | UIA inspect + screenshot + PE inventory | Main window/tree and binary inventory or honest partial status |
| Filmora | UIA inspect + pywinauto + screenshot + PE inventory | Editor panels and accessible control inventory |
| Blender | UIA inspect + PE inventory + short recording | Main window and Outliner/properties controls where exposed |

No engine should be marked integrated until each app's evidence bundle is reviewed. A screenshot alone is not successful reverse engineering.

## Definition of Done

- Python tests pass on Windows.
- Phase 0 schemas and registry pass.
- Backend Maven tests pass.
- Flyway V9 applies cleanly to a fresh database and a copy of the current test database.
- Authenticated host runner can poll, run, report, and persist metadata.
- App pre-installed before run is never uninstalled.
- App installed by the session is removed only when uninstall_after is true.
- Expired or unconfirmed target authorization prevents installation and analysis.
- Procmon is never started on Windows 10 or without explicit opt-in.
- Host-local evidence contains SHA-256, byte size and relative artifact name.
- Remaining gaps are recorded, not hidden.
