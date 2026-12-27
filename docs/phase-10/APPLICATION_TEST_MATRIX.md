# Phase 10 — Desktop Application Test Matrix

Single source of truth: [`desktop-runner/config/desktop_targets.yaml`](../../desktop-runner/config/desktop_targets.yaml)
Test profiles: [`desktop-runner/config/test_profiles.yaml`](../../desktop-runner/config/test_profiles.yaml)

Existing WinGet package identifiers, publishers, and versions were checked via read-only `winget show --id <ID> --exact --source winget` on `2026-12-26`. OpenShot is a new WinGet-managed candidate: its package identity is catalogued, and the ReverseLens lifecycle repeats exact package/publisher verification on the test host before installation. Clipchamp is registered as preinstalled/Store-managed and is intentionally outside automatic install/uninstall.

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
| Microsoft Clipchamp | `clipchamp` | Microsoft Corporation | `preinstalled_only` (Windows/Store) | `null` (Store product ID `9P1J8S7CCWWT`; not ReverseLens-managed) | `Clipchamp` / — | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `video-editing` | Never | `not_tested` |
| OpenShot Video Editor | `openshot` | OpenShot Studios, LLC | `winget_or_preinstalled` | `OpenShot.OpenShot` (host verifies current version/publisher before install) | `openshot-qt` / `OpenShot` | `winapp-cli`, `pywinauto`, `pefile` | `sysinternals-procmon` | `video-editing` | Conditional* | `not_tested` |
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

## Expanded Desktop Engine Evidence and Quality Assessment

The new WinApp CLI adapter uses documented read-only UI Automation commands: process status, a depth-12 UI tree, interactive-element inspection, window enumeration, focused-element inspection, typed searches for Button/MenuItem/TabItem/Edit/Slider/Pane and scrollable elements, screenshot capture, and short MP4 recording with timestamped JPEG frames. It intentionally does not bulk-read editable field values or document text. This avoids copying project names, credentials or user-entered content into raw evidence.

The PE inventory records SHA-256, PE headers, section entropy, version-resource strings, imported DLLs and symbols, exports, resource-type counts, debug records and PDB paths when exposed by the binaries. It is static binary metadata—not recovered source code or a decompilation.

coverage-assessment.md distinguishes process discovery, visual evidence, semantic UIA coverage, loaded-binary metadata, profiled application workflow and optional runtime tracing. A tool command returning exit code 0 is not enough to call the application reverse-engineered. The overall session is partial if visual evidence or semantic UIA coverage is missing. Custom-drawn GPU canvases and some Electron/Flutter interfaces can remain semantically opaque; operator-profiled tests and screenshots are required for workflow claims.

### Additional Windows products to consider (manual/candidate tier)

These are valuable products for the Video Editor Agent's research matrix, but they are not all safe or appropriate for automatic WinGet lifecycle management. Add them to the target catalog only after exact package identity, publisher, install scope, process name and uninstall behavior are checked on the Windows host.

| Product | Category / role | Handling |
|---|---|---|
| LosslessCut | Lossless trim/remux utility | Candidate only; known WinGet manifest uses a portable ZIP installer. Do not put it on the auto-uninstall path until portable package purge semantics are explicitly handled. |
| Descript | Text-based video/audio editing | Vendor account and installer; manual-only. No sign-in or cloud uploads during audit. |
| Lightworks | Professional nonlinear editing | Vendor installer/licensing; manual-only. |
| VSDC Free Video Editor | Windows video editor | Vendor installer; manual-only until package identity/publisher is verified. |
| Avidemux | Basic editing/remuxing | Candidate; verify current WinGet package before catalog inclusion. |
| HandBrake | Transcoding / encoding pipeline | Separate media-processing target, not a nonlinear timeline editor; candidate package and workflow should be validated separately. |
| Final Cut Pro | macOS nonlinear editor | Research reference only; not a Windows desktop target. |
| Apple Motion / Compressor | macOS motion graphics / encoding | Research reference only; not Windows install targets. |

## Autonomous Engine Stack and Workflow Acceptance

The desktop runner now has a separate engine catalog at \`desktop-runner/config/desktop_engines.yaml\`. The primary interactive engine is Appium WinCore; the passive WinApp CLI/pywinauto adapters remain complementary. LIEF/pefile, ILSpyCmd, optional Ghidra, Tesseract, Playwright CDP, Procmon and FFprobe each have separate roles. Use \`py -m reverselens_desktop engines\` to inspect availability and exact adapter status.

| Engine | Primary purpose | Does this prove editor behavior? |
|---|---|---|
| Appium WinCore | Native UIA3/MSAA automation and scenario execution | Only when a declared workflow scenario and its assertions pass |
| WinApp CLI | Passive UI tree, typed searches, screenshots and recording | No |
| pywinauto | Independent UIA/Win32 control inventory | No |
| pefile + LIEF | Loaded PE metadata, dependencies, symbols and resources | No |
| ILSpyCmd | Managed .NET decompilation | Only for the managed components it reconstructs |
| Ghidra Headless | Bounded native disassembly/decompiler pseudocode | Only for the functions actually analyzed; not original source |
| Playwright CDP | DOM/WebView2/Chromium content | Only for the tested webview workflow |
| Tesseract | Screenshot text coordinates/confidence | No; OCR is only a locator hypothesis |
| FFprobe | Export media stream/codec/duration/dimensions/fps | Verifies media properties, not visual/editor intent |

### Unattended app/version scenarios

- Scenarios belong in \`desktop-runner/config/generated_scenarios/<app-id>.yaml\` and are pinned to a detected application version.
- The first \`auto-test\` pass may generate a scenario-authoring brief instead of passing the app. AntiGravity must inspect the actual page-source XML/screenshot, author selectors for that app/version, and rerun.
- The finite scenario interpreter does not execute arbitrary shell/PowerShell. It fails closed on ambiguous locators and rejects file assertions outside the disposable workspace.
- A mutating scenario must declare all scratch/synthetic/no-upload/no-publish safety flags.
- The default batch command is \`scripts/desktop-video-editor-batch.ps1\`; it calls \`auto-test\` with no manual Enter prompt and records session IDs, maturity, conclusion flag and cleanup ownership.
- Only an \`editing_workflow\` scenario with all required feature evidence, synthetic import, a timeline operation, save/reopen and a successful local FFprobe export can reach L3. A capture-only or UI-smoke result always remains below L3.

See [Desktop automation engine architecture](DESKTOP_AUTOMATION_ENGINE_ARCHITECTURE.md) and [AntiGravity unattended audit runbook](ANTIGRAVITY_VIDEO_EDITOR_AUDIT_RUNBOOK.md).

## Reliability Rules for Real Desktop Reverse Engineering

The goal of a desktop audit is not to maximize line counts or dump every UI node. The goal is to create a traceable evidence set from which an analyst can independently verify application capabilities and workflows.

| Evidence level | Meaning | Can we claim product workflow understanding? |
|---|---|---|
| 0 — discovered | Process/window/package was detected | No |
| 1 — observed | Screenshots, UI tree, recording and loaded modules were captured | No; only passive observation |
| 2 — semantically mapped | UI controls, menus, tabs, sliders, state and process modules were mapped with explicit coverage counts | Limited; describe only observed controls |
| 3 — workflow-profiled | Synthetic project workflows were manually exercised with before/after evidence and reopen/export verification | Yes, but only for the tested workflow and app version |
| 4 — source-correlated | Observed workflow is correlated with legally available symbols, documented file formats or open-source source code | Only for the correlated components; do not infer proprietary source |

Do not use a count such as "100,000 lines generated" as a quality metric. For a proprietary Windows executable, UI Automation and PE metadata do not reconstruct original source code. Treat a large output without provenance, hashes, parser/version details and successful workflow checks as unverified noise.


## Recorded PR #30 Deep-Evidence Video Editor Runs (Windows 11 build 26300, `2026-12-27`)

Executed via `scripts/desktop-video-editor-batch.ps1` (`dab28af`, `winapp-cli 0.9.0`, `pywinauto`, `pefile`, `-DurationSeconds 20 -NonInteractive`). These are **passive non-interactive baseline captures** (L1/L2 observation), not interactive timeline/export workflow audits (L3). Sanitized manifests and summary Markdown reports are published in [`Arhanpg/Reverse-Engineering-Output-`](https://github.com/Arhanpg/Reverse-Engineering-Output-/tree/main/desktop-analysis).

| Application | Session ID | Overall | Procs | WinApp UIA (tree / interactive / typed) | `pywinauto` (win / ctrl / meaningful) | PE Files | Visual | Artifacts | Cleanup / Status |
|---|---|---|---:|---:|---:|---:|---|---:|---|
| `shotcut` | `shotcut-20261227T122827Z` | `succeeded` | `2→2` | 244 / 242 / 112 | `1w / 242c / 133m` | 73 | `observed` | 60 | `kept_by_request` |
| `openshot` | `openshot-20261227T122404Z` | `succeeded` | `1→1` | 185 / 184 / 48 | `1w / 179c / 126m` | 27 | `observed` | 72 | `kept_by_request` |
| `clipchamp` | `clipchamp-20261227T123230Z` | `succeeded` | `7→7` | 27 / 8 / 7 | `1w / 177c / 74m` | 35 | `observed` | 183 | `not_owned_by_session` |
| `blender` | `blender-20261227T123343Z` | `succeeded` | `2→2` | 7 / 5 / 4 | `1w / 6c / 4m` | 21 | `observed` | 59 | `not_owned_by_session` |
| `filmora` | `filmora-20261227T121918Z` | `partial` | `2→2` | 1 / 0 / 0 | `1w / 0c / 0m` | 80 | `observed` (149 frames) | 207 | `kept_by_request` (`semantic_uia_limited_or_unavailable`) |
| `capcut` | `capcut-20261227T121606Z` | `partial` | `1→0` | 0 / 0 / 0 | `0w / 0c / 0m` | 0 | `incomplete` | 53 | `kept_by_request` (first-run launcher exited mid-run) |
| `kdenlive` | `kdenlive-20261227T123112Z` | `install_failed` | — | — | — | — | — | 0 | WinGet TLS CA error `0x80072f0d` on `download.kde.org` |

## Recorded Local Acceptance Runs (Windows 11 build 26300, `2026-12-26`)

> **Historical baseline, not a new-engine acceptance result.** These three sessions were produced by the original capture adapter before the evidence-quality changes in this branch. Their `succeeded` labels mean that the old runner completed its capture commands; they do not prove workflow profiling or complete semantic UI coverage. The output repository now documents them as L1 (observed) only. Rerun each application on the updated branch and review `coverage-assessment.md` before changing any testing status.


| Application | Session ID | Overall | Processes | `winapp-cli` | `pywinauto` | `pefile` | Cleanup | Notes |
|---|---|---|---|---|---|---|---|---|
| `blender` | `blender-20261226T135036Z` | `succeeded` | 2 | `succeeded` (all 4 files) | `succeeded` (1 window, 6 controls) | `succeeded` (15 files) | `not_owned_by_session` | GPU-rendered viewport exposes limited UIA tree, as expected. |
| `vscode` | `vscode-20261226T135308Z` | `succeeded` | 11 | `succeeded` (`v0.9.0`, all 4 files) | `succeeded` (1 window, 165 controls) | `succeeded` (259 files) | `not_owned_by_session` | Rich Electron UIA exposure and multi-process discovery. |
| `android-studio` | `android-studio-20261226T135826Z` | `succeeded` | 3 | `succeeded` (`v0.9.0`, all 4 files) | `succeeded` (1 window, 7 controls) | `succeeded` (41 files) | `not_owned_by_session` | JetBrains/Swing window exposes limited UIA depth; `studio64.exe` + `fsnotifier.exe` captured. |

Raw screenshots, recordings, frame bundles, UI trees, search output and PE inventories remain local under `desktop-reports/` (gitignored). Generated reports include coverage-assessment.md and binary-analysis.md; the final manifest hashes the generated reports, and test-results.md counts existing evidence before its own report files are emitted.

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
        recording.mp4.frames/  # timestamped JPEGs + frame manifest
        interactive-elements.json
        focused-element.json
        search-*.json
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
        coverage-assessment.md
        binary-analysis.md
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
