# Phase 10 — Windows Desktop Application Analysis

## Overview

ReverseLens now has a separate Windows desktop analysis subsystem. It does not attempt to run desktop UI Automation from the Linux Docker worker. The desktop runner must execute on the actual Windows machine and attach to the logged-in interactive desktop.

The initial scope is authorized behavioral and binary-metadata inspection:
- accessible UI tree and control metadata;
- screenshots and short app-window recordings;
- process/window inventory;
- PE executable and DLL hashes, headers, sections and imports;
- optional process/filesystem/registry trace where supported.

This does not recover private source code or bypass DRM, payment, account controls or licensing restrictions.

## Engine selection

| Engine ID | Implementation | Output |
|---|---|---|
| winapp-cli | Microsoft WinApp CLI | UI status, UIA tree, accessible control details, screenshot, H.264 screen recording and command logs |
| pywinauto | Python UIA backend | Window inventory, AutomationIds, control types, labels and bounds |
| pefile | Python PE parser | EXE/DLL SHA-256, architecture, timestamp, subsystem, sections, entropy and import DLLs |
| sysinternals-procmon | Process Monitor | Optional short PML trace for file-system, registry and process/thread activity |

Default selection is WinApp CLI, pywinauto and pefile. Procmon must be explicitly requested. Current Process Monitor 4.21 docs list Windows 11+; on Windows 10 it returns unsupported_platform and does not launch.

WinApp CLI is public preview. The CLI is installed using WinGet and its version is recorded in the evidence manifest. UIA visibility depends on the application's accessibility provider. Some DirectX/WebGL/custom canvases expose only a generic pane, so the runner preserves partial status and screenshot/recording evidence.

## Data flow

~~~mermaid
flowchart TD
    A[ReverseLens API] --> B[Postgres desktop_targets]
    A --> C[Postgres desktop_analysis_sessions]
    C --> D[Redis desktop queue]
    D --> E[Windows host agent]
    E --> F[WinGet install if missing]
    F --> G[Launch or detect target app]
    G --> H[WinApp CLI UIA]
    G --> I[pywinauto UIA]
    G --> J[pefile EXE/DLL inventory]
    G --> K[Optional Procmon]
    H --> L[Local evidence bundle]
    I --> L
    J --> L
    K --> L
    L --> M[SHA-256 evidence manifest]
    M --> A
    A --> N[Postgres desktop_engine_executions and desktop_evidence]
    E --> O[WinGet uninstall only if this session installed the app and uninstall_after=true]
~~~

## Install the host runner

On Windows, from the repository root:

~~~powershell
winget install --id Microsoft.WinAppCLI --source winget --accept-source-agreements --accept-package-agreements
py -m pip install -e .\desktop-runner
py -m reverselens_desktop doctor
~~~

The Python dependencies install pywinauto, psutil and pefile. Procmon is an optional system tool and is not required for the default pipeline.

## Manual app test

Launch a test application and open a disposable project made from synthetic footage/assets. Then run:

~~~powershell
py -m reverselens_desktop inspect --app "CapCut" --process "CapCut" --out .\desktop-reports\capcut --duration 12
py -m reverselens_desktop inspect --app "Wondershare Filmora" --process "Filmora" --out .\desktop-reports\filmora --duration 12
py -m reverselens_desktop inspect --app "Blender" --process "blender" --out .\desktop-reports\blender --duration 12
~~~

For an opt-in Procmon run on Windows 11+ only:

~~~powershell
py -m reverselens_desktop inspect --app "CapCut" --process "CapCut" --out .\desktop-reports\capcut-procmon --duration 8 --procmon
~~~

## API-backed host agent

Set the host runner's environment variables. The API must be reachable from the Windows machine and the token must match the API's REVERSE_LENS_WORKER_TOKEN.

~~~powershell
$env:REVERSE_LENS_API_URL = "http://localhost:8080"
$env:REVERSE_LENS_WORKER_TOKEN = "<same local worker token configured for the API>"
$env:REVERSE_LENS_DESKTOP_WORKSPACE = "C:\ReverseLens\desktop-workspace"
py -m pip install -e .\desktop-runner
py -m reverselens_desktop.agent_cli
~~~

Register a target (PowerShell example):

~~~powershell
$expiry = (Get-Date).ToUniversalTime().AddHours(2).ToString("o")
$targetBody = @{
  displayName = "CapCut Desktop disposable lab"
  packageId = "ByteDance.CapCut"
  processNames = @("CapCut")
  authorizationBasis = "local_training_lab"
  authorizationReference = "Disposable CapCut installation and synthetic-media test project"
  authorizationConfirmed = $true
  authorizationExpiresAt = $expiry
} | ConvertTo-Json -Depth 5
$target = Invoke-RestMethod -Method Post -Uri "http://localhost:8080/api/v1/desktop/targets" -ContentType "application/json" -Body $targetBody
$target.id
~~~

Queue the default three-engine session. The default policy installs the target app if missing and removes it after the session only when the host agent itself installed it:

~~~powershell
$sessionBody = @{
  engineIds = @("winapp-cli","pywinauto","pefile")
  durationSeconds = 12
  captureProcmon = $false
  installIfMissing = $true
  uninstallAfter = $true
} | ConvertTo-Json -Depth 5
$session = Invoke-RestMethod -Method Post -Uri "http://localhost:8080/api/v1/desktop/targets/$($target.id)/sessions" -ContentType "application/json" -Body $sessionBody
$session.id
~~~

Poll the session:

~~~powershell
Invoke-RestMethod -Method Get -Uri "http://localhost:8080/api/v1/desktop/sessions/$($session.id)" | ConvertTo-Json -Depth 10
~~~

The session's manifest includes engine results and evidence metadata. Initial Phase 10 stores host-local artifact paths, SHA-256 and byte sizes in Postgres; it does not copy the raw PNG/MP4/PML files to Docker storage or the web browser.

## Install → inspect → uninstall workflow

For a self-contained manual flow that doesn't require the API, use the PowerShell lab wrapper:

~~~powershell
.\scripts\desktop-app-lab.ps1 -App CapCut
.\scripts\desktop-app-lab.ps1 -App Filmora
.\scripts\desktop-app-lab.ps1 -App Blender
~~~

Git Bash / WSL entry point (executes the native PowerShell wrapper; Windows Python performs UI Automation):
~~~bash
bash scripts/desktop-app-lab.sh CapCut
bash scripts/desktop-app-lab.sh Filmora
bash scripts/desktop-app-lab.sh Blender
~~~

The wrapper:
1. Checks whether the WinGet package is already installed.
2. Installs the application only if missing.
3. Installs WinApp CLI and the ReverseLens Python host runner.
4. Prompts the operator to open the app and a throwaway project.
5. Executes the selected local inspection engines.
6. Writes reports under desktop-reports/<app>.
7. Prompts you to close the app, then uninstalls only an app package installed by that test run. Pre-existing installs are never removed.

Use -KeepApplicationInstalled to leave a package installed after inspection. The ReverseLens runner and WinApp CLI are tooling dependencies and stay installed. The wrapper does not forcibly terminate the application; it prompts for a normal close before uninstall. The API host agent sends a graceful UIA close request only to apps launched by that session. If the app blocks uninstall (for example, a save dialog is open), close it manually and rerun winget uninstall.

## Security and privacy controls

- Allowlist only the three declared desktop packages in the initial host agent.
- Require authorization basis, reference, confirmation and expiry.
- Recheck expiry on the Windows machine before installation and inspection.
- Do not interpolate arbitrary prompts into shell commands. All host process calls use argument arrays; the PowerShell Start Apps lookup uses an escaped app display name.
- Do not store screenshots, recordings, PML captures or user projects in Git.
- PML is system-wide unless filters are configured and may contain unrelated app activity.
- Do not automate subscription purchase, authentication, content publication or account workflows.
- Do not kill target application processes. Existing installations are not uninstalled.
