# ReverseLens Desktop Application Analysis

## Why a Windows host runner is required

The Android engines run in the Linux analysis worker; the web engines run in an isolated Playwright worker. Neither can inspect the actual Windows desktop UI Automation tree. Desktop UI inspection must execute on the Windows machine and in the operator's interactive session.

The host runner is a separate execution boundary. It must not be moved into the Linux worker container.

## Integrated engines

| Engine ID | Tool | Purpose | Compatibility |
|---|---|---|---|
| winapp-cli | Microsoft WinApp CLI | UIA status, semantic tree, properties, screenshots and recording | Core UIA features support Windows 10; public preview |
| pywinauto | pywinauto | Independent UIA/Win32 control inventory | Windows host |
| pefile | pefile | PE headers, sections, import DLL metadata and hashes | Windows host |
| sysinternals-procmon | Sysinternals Process Monitor | Optional file/registry/process/thread trace | Current 4.21 docs list Windows 11+; disabled on Windows 10 |

WinApp CLI supports Win32, WPF, WinForms, WinUI 3 and Electron apps when their controls expose UI Automation metadata. UIA metadata is not source code. GPU-rendered canvas surfaces may expose only a generic pane. Combine screenshots, recordings, process metadata and PE inspection, and mark UIA coverage limitations explicitly.

### Procmon privacy and compatibility

PML capture is system-wide unless a filter profile is applied. This integration does not pretend the initial trace is process-filtered. It is disabled by default, bounded to a short capture, and requires explicit --procmon. PML files can contain unrelated app activity, usernames, local paths and network endpoints. Review locally before sharing. Current Process Monitor 4.21 documentation states Windows 11+; Windows 10 is intentionally marked unsupported for this adapter.

## Target application matrix

### Desktop applications

1. CapCut Desktop — Winget ID ByteDance.CapCut; process CapCut.
2. Wondershare Filmora — Winget ID Wondershare.Filmora; process normally Filmora.
3. Blender — Winget ID BlenderFoundation.Blender; process blender.

Use disposable source media and a throwaway project. Do not automate payment, login, publishing or cloud upload. Confirm current WinGet package manifests and publisher metadata before installing.

### Web applications

Test the existing Playwright/Web Lab separately with:
- the fictional Conduit Mini fixture already included in the repository;
- an operator-owned local React/Vite demo with routes, forms, dynamic chunks and canvas;
- a local Electron renderer test app;
- an operator-owned staging application that has an explicit authorization record and exact host/path scope.

Optional manual compatibility checks may include Canva Web and CapCut Web while the operator signs in manually and remains within the service terms and authorized scope. Do not automate logins, harvest private content or inspect third-party infrastructure without authorization. For desktop Electron apps, prefer WinApp CLI UIA. Use browser DevTools only when the app intentionally exposes a documented debugging port.

## Install → inspect → uninstall workflow

From PowerShell at the repository root:

~~~powershell
.\scripts\desktop-app-lab.ps1 -App CapCut
.\scripts\desktop-app-lab.ps1 -App Filmora
.\scripts\desktop-app-lab.ps1 -App Blender
~~~

For Git Bash or WSL, use the thin wrapper that hands off to native Windows PowerShell. The actual WinGet installs and UI Automation run on the Windows host, not inside WSL:
~~~bash
bash scripts/desktop-app-lab.sh CapCut
bash scripts/desktop-app-lab.sh Filmora
bash scripts/desktop-app-lab.sh Blender
~~~

The script checks whether the application was already installed; installs it with WinGet only if missing; installs WinApp CLI and the ReverseLens runner; prompts the operator to open the app and a disposable project; runs inspection; saves a local evidence bundle; then uninstalls the application only if the current script installed it. Existing installations are never removed. Use -KeepApplicationInstalled to retain a newly installed app.

## Functional test cases

| ID | Test | Expected result |
|---|---|---|
| DSK-001 | Runner doctor | Reports OS version and installed tools |
| DSK-002 | CapCut UIA inspect | Captures status and semantic tree; distinguishes empty tree from command failure |
| DSK-003 | Filmora screenshot | Saves app window/owned-dialog PNG |
| DSK-004 | Blender inspection | Captures accessible main window, Outliner and properties controls |
| DSK-005 | pywinauto fallback | Writes PID, title, control type, AutomationId and bounds |
| DSK-006 | PE inventory | Hashes executable and accessible EXE/DLL modules and records PE metadata |
| DSK-007 | UI recording | Saves a short H.264 recording with a bounded duration |
| DSK-008 | Procmon on Windows 10 | Returns unsupported_platform; no Procmon process starts |
| DSK-009 | Procmon opt-in on Windows 11+ | Saves PML and always terminates capture |
| DSK-010 | Application pre-installed | Lab script leaves it installed |
| DSK-011 | App installed by lab script | Lab script uninstalls it in finally unless KeepApplicationInstalled |
| DSK-012 | App not running | Runner reports a clear launch instruction rather than empty success |
| DSK-013 | Canvas-heavy app | Partial coverage is documented and screenshot/recording evidence is preserved |
| DSK-014 | Session output | desktop-session.json records engine statuses, host facts and artifact paths |

## Exact test commands

~~~powershell
py -m pip install -e .\desktop-runner[test]
py -m pytest .\desktop-runner\tests -q
py -m reverselens_desktop doctor

py -m reverselens_desktop inspect --app "CapCut" --process "CapCut" --out .\desktop-reports\capcut --duration 12
py -m reverselens_desktop inspect --app "Wondershare Filmora" --process "Filmora" --out .\desktop-reports\filmora --duration 12
py -m reverselens_desktop inspect --app "Blender" --process "blender" --out .\desktop-reports\blender --duration 12

# Windows 11+ only; explicit opt-in, system-wide capture:
py -m reverselens_desktop inspect --app "CapCut" --process "CapCut" --out .\desktop-reports\capcut-procmon --duration 8 --procmon
~~~

## Acceptance gates

- Do not mark an engine integrated merely because its executable exists; a matching application process and meaningful output are required.
- Preserve failed command output and return partial/failed states honestly.
- Do not kill target application processes as part of inspection.
- Uninstall only an app installed by the current test run.
- Do not commit screenshots, recordings, PML traces, personal projects, proprietary assets or application binaries.
