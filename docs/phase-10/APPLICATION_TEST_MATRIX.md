# Phase 10 — Desktop Application Test Matrix

Single source of truth: [`desktop-runner/config/desktop_targets.yaml`](../../desktop-runner/config/desktop_targets.yaml)
Test profiles: [`desktop-runner/config/test_profiles.yaml`](../../desktop-runner/config/test_profiles.yaml)

All WinGet package identifiers, publishers, and versions listed below were verified via read-only `winget show --id <ID> --exact --source winget` on `2026-12-26`. Applications with no official standalone WinGet package are marked `preinstalled_only`.

> **Honesty policy:** No application is marked `passed_local_acceptance` or `integrated` merely because its registry entry exists. Unit tests mock Windows UI/WinGet behavior. Real desktop acceptance requires reviewed evidence bundles from a real Windows host.

## Status legend

| Status | Meaning |
|---|---|
| `not_tested` | Registry entry and unit tests exist; real Windows app inspection has not yet been executed and reviewed. |
| `manual_only` | Vendor-managed/licensed installer required (`preinstalled_only`); automatic install/uninstall is disabled. |
| `passed_local_acceptance` | Real local Windows session completed and evidence bundle reviewed. |
| `failed_local_acceptance` | Real local Windows session executed and failed acceptance criteria. |
| `candidate` / `prototype` / `integrated` | Engine/integration lifecycle states. |

## Category A — Video Editing and Video Production

| Application | ID | Publisher | Install Mechanism | Verified WinGet ID (v on 2026-12-26) | Processes (Primary / Secondary) | Required Engines | Optional Engine | Profile | Auto Uninstall | Testing Status |
|---|---|---|---|---|---|---|---|---|---|---|
| CapCut Desktop | `capcut` | Bytedance Pte. Ltd. | `winget_or_preinstalled` | `ByteDance.CapCut` (`10.1.0.4336`) | `CapCut` / `CapCutHelper`, `VECrashHandler` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `video-editing` | Conditional* | `not_tested` |
| Wondershare Filmora | `filmora` | Wondershare Software | `winget_or_preinstalled` | `Wondershare.Filmora` (`16.2.11.23778`) | `Filmora` / `Wondershare Filmora`, `WsToastNotification` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `video-editing` | Conditional* | `not_tested` |
| Adobe Premiere Pro | `premiere-pro` | Adobe Inc. | `preinstalled_only` (Adobe Creative Cloud) | `null` | `Adobe Premiere Pro` / `GPUSniffer`, `dynamiclinkmanager` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `video-editing` | Never | `manual_only` |
| DaVinci Resolve | `davinci-resolve` | Blackmagic Design | `preinstalled_only` (Blackmagic installer) | `null` | `Resolve` / `fuscript`, `DPDecoder` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `video-editing` | Never | `manual_only` |
| Adobe After Effects | `after-effects` | Adobe Inc. | `preinstalled_only` (Adobe Creative Cloud) | `null` | `AfterFX` / `aerender`, `dynamiclinkmanager` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `video-editing` | Never | `manual_only` |
| Shotcut | `shotcut` | Meltytech | `winget_or_preinstalled` | `Meltytech.Shotcut` (`26.11.15`) | `shotcut` / `melt` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `video-editing` | Conditional* | `not_tested` |
| Kdenlive | `kdenlive` | KDE e.V. | `winget_or_preinstalled` | `KDE.Kdenlive` (`26.12.0`) | `kdenlive` / `melt` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `video-editing` | Conditional* | `not_tested` |
| Blender | `blender` | Blender Foundation | `winget_or_preinstalled` | `BlenderFoundation.Blender` (`5.3.1`) | `blender` / `blender-launcher` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `video-editing` | Conditional* | `passed_local_acceptance` |

## Category B — Image Editing, Graphic Design and Digital Art

| Application | ID | Publisher | Install Mechanism | Verified WinGet ID (v on 2026-12-26) | Processes (Primary / Secondary) | Required Engines | Optional Engine | Profile | Auto Uninstall | Testing Status |
|---|---|---|---|---|---|---|---|---|---|---|
| Adobe Photoshop | `photoshop` | Adobe Inc. | `preinstalled_only` (Adobe Creative Cloud) | `null` | `Photoshop` / `AdobeSpacesHelper` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `image-editing` | Never | `manual_only` |
| GIMP | `gimp` | The GIMP Team | `winget_or_preinstalled` | `GIMP.GIMP.3` (`3.2.8.0`) | `gimp-3`, `gimp-3.0`, `gimp-2.10`, `gimp` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `image-editing` | Conditional* | `not_tested` |
| Krita | `krita` | Krita Foundation | `winget_or_preinstalled` | `KDE.Krita` (`5.3.5.0`) | `krita` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `image-editing` | Conditional* | `not_tested` |
| Inkscape | `inkscape` | Inkscape | `winget_or_preinstalled` | `Inkscape.Inkscape` (`1.4.4`) | `inkscape` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `image-editing` | Conditional* | `not_tested` |

## Category C — Screen Recording, Audio and Media Applications

| Application | ID | Publisher | Install Mechanism | Verified WinGet ID (v on 2026-12-26) | Processes (Primary / Secondary) | Required Engines | Optional Engine | Profile | Auto Uninstall | Testing Status |
|---|---|---|---|---|---|---|---|---|---|---|
| OBS Studio | `obs-studio` | OBS Project | `winget_or_preinstalled` | `OBSProject.OBSStudio` (`33.0.3`) | `obs64` / `obs-browser-page` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `screen-recording` | Conditional* | `not_tested` |
| Audacity | `audacity` | Audacity | `winget_or_preinstalled` | `Audacity.Audacity` (`4.0.2.263060742`) | `Audacity` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `audio-editing` | Conditional* | `not_tested` |
| VLC Media Player | `vlc` | VideoLAN | `winget_or_preinstalled` | `VideoLAN.VLC` (`3.0.24`) | `vlc` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `media-player` | Conditional* | `not_tested` |

## Category D — Development Environments and Game Engines

| Application | ID | Publisher | Install Mechanism | Verified WinGet ID (v on 2026-12-26) | Processes (Primary / Secondary) | Required Engines | Optional Engine | Profile | Auto Uninstall | Testing Status |
|---|---|---|---|---|---|---|---|---|---|---|
| Visual Studio Code | `vscode` | Microsoft Corporation | `winget_or_preinstalled` | `Microsoft.VisualStudioCode` (`1.151.1`) | `Code` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `code-editor` | Conditional* | `passed_local_acceptance` |
| Android Studio | `android-studio` | Google LLC | `winget_or_preinstalled` | `Google.AndroidStudio` (`2026.2.3.7`) | `studio64` / `fsnotifier` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `android-ide` | Conditional* | `passed_local_acceptance` |
| Unity Editor | `unity` | Unity Technologies Inc. | `preinstalled_only` (Unity Hub) | `null` (hub package: `Unity.UnityHub` `4.0.4.65535`) | `Unity` / `UnityPackageManager`, `UnityShaderCompiler` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `game-engine` | Never | `manual_only` |
| Unreal Engine Editor | `unreal-engine` | Epic Games | `preinstalled_only` (Epic Games Launcher) | `null` | `UnrealEditor`, `UE4Editor` / `ShaderCompileWorker`, `CrashReportClientEditor` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `game-engine` | Never | `manual_only` |

## Category E — Utilities, Productivity and Engineering Software

| Application | ID | Publisher | Install Mechanism | Verified WinGet ID (v on 2026-12-26) | Processes (Primary / Secondary) | Required Engines | Optional Engine | Profile | Auto Uninstall | Testing Status |
|---|---|---|---|---|---|---|---|---|---|---|
| Notepad++ | `notepad-plus-plus` | Notepad++ Team | `winget_or_preinstalled` | `Notepad++.Notepad++` (`8.9.9.1`) | `notepad++` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `code-editor` | Conditional* | `not_tested` |
| 7-Zip File Manager | `7zip` | Igor Pavlov | `winget_or_preinstalled` | `7zip.7zip` (`26.06`) | `7zFM` / `7zG` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `archive-manager` | Conditional* | `not_tested` |
| AutoCAD | `autocad` | Autodesk | `preinstalled_only` (Autodesk installer) | `null` | `acad` / `AcCefSubprocess` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `cad-engineering` | Never | `manual_only` |
| FreeCAD | `freecad` | FreeCAD Team | `winget_or_preinstalled` | `FreeCAD.FreeCAD` (`26.3`) | `FreeCAD`, `freecad` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `cad-engineering` | Conditional* | `not_tested` |

*\*Conditional auto-uninstall only triggers when ALL six conditions hold: (1) absent before test, (2) installed by ReverseLens during current session, (3) registry permits uninstall, (4) `--keep` not set, (5) graceful UIA close succeeded, and (6) package ID matches recorded installation.*

## Recorded Local Acceptance Runs (Windows 11 build 26300, `2026-12-26`)

| Application | Session ID | Overall | Processes | `winapp-cli` | `pywinauto` | `pefile` | Cleanup | Notes |
|---|---|---|---|---|---|---|---|---|
| `blender` | `blender-20261226T135036Z` | `succeeded` | 2 | `succeeded` (all 4 files) | `succeeded` (1 window, 6 controls) | `succeeded` (15 files) | `not_owned_by_session` | GPU-rendered viewport exposes limited UIA tree, as expected. |
| `vscode` | `vscode-20261226T135308Z` | `succeeded` | 11 | `succeeded` (`v0.9.0`, all 4 files) | `succeeded` (1 window, 165 controls) | `succeeded` (259 files) | `not_owned_by_session` | Rich Electron UIA exposure and multi-process discovery. |
| `android-studio` | `android-studio-20261226T135826Z` | `succeeded` | 3 | `succeeded` (`v0.9.0`, all 4 files) | `succeeded` (1 window, 7 controls) | `succeeded` (41 files) | `not_owned_by_session` | JetBrains/Swing window exposes limited UIA depth; `studio64.exe` + `fsnotifier.exe` captured. |

Raw screenshots, recordings, UI trees, and PE inventories remain local under `desktop-reports/` (gitignored).

## Expected Evidence Bundle Structure

```text
desktop-reports/
  <application-id>/
    <session-id>/
      manifest.json
      desktop-session.json   # backward-compatible mirror
      application.json
      process-inventory.json
      winapp-cli/            # created only when winapp-cli selected
        status.json
        ui-tree.json
        screenshot.png
        recording.mp4
        logs/
      pywinauto/             # created only when pywinauto selected
        windows.json
        controls.json
      pefile/                # created only when pefile selected
        pe-inventory.json
      procmon/               # created only when --procmon selected on Windows 11+
        capture.pml
      logs/
        installation.log
        launch.log
        inspection.log
        cleanup.log
      reports/
        application-analysis.md
        accessibility-analysis.md
        process-analysis.md
        limitations.md
        test-results.md
```

## Manual Steps Overview

1. Launch the application on an unlocked interactive Windows desktop.
2. Load only disposable synthetic media/projects (no personal files, credentials, or production repositories).
3. Run the corresponding CLI command (`bash scripts/desktop-app-lab.sh <app-id> --preinstalled-only` or PowerShell equivalent).
4. Review `manifest.json`, `reports/*.md`, and local raw artifacts before updating `testing_status`.
5. Never automate subscriptions, licensing, logins, cloud uploads, or publication workflows.
