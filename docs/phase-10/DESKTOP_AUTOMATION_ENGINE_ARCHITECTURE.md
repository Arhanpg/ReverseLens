# ReverseLens Autonomous Desktop Analysis Architecture

**Status:** implementation branch: \`feat/autonomous-desktop-testing-20261227\`  
**Scope:** Windows desktop software analysis, unattended application workflows and evidence-grade conclusions.

## 1. Problem statement

The previous desktop analysis was primarily a passive observer. It captured a process tree, UI Automation tree, screenshot/recording and loaded PE modules. It could not exercise a real application workflow. That is why an output tree with hundreds of DLL entries or tens of thousands of lines did not establish that an editor can import a clip, trim it, save a project or export a playable file.

The upgraded system separates four tasks:

1. **Observation:** acquire actual app/window/process/UI evidence.
2. **Automation:** attach to an application window and run deterministic app/version-specific scenarios.
3. **Static/runtime analysis:** inspect a bounded set of loaded executable modules and optional runtime events.
4. **Verification:** assert exact workflow states, saved-project persistence and local media output with measurable oracles.

File count, line count, DLL count and UIA node count are metadata—not quality scores.

## 2. Engine selection

| Layer | Engine | Purpose | Availability |
|---|---|---|---|
| Native desktop UI automation | [Appium WinCore](https://appium.github.io/appium-wincore-driver/latest/) | UIA3, MSAA fallback, HWND attach, native controls, keyboard/mouse and WebView support | Primary; required for unattended Windows UI scenarios |
| Passive UI observation | Microsoft WinApp CLI | UIA trees/searches, screenshots, recordings, frames | Integrated |
| Independent UI observer | pywinauto | UIA/Win32 window/control enumeration | Integrated |
| Binary parsing | pefile | PE headers, imports/exports, versions, debug data | Integrated |
| Independent PE parsing | [LIEF](https://lief.re/) | Alternative structured PE parser | Optional |
| Managed-code reconstruction | [ILSpyCmd](https://github.com/icsharpcode/ILSpy) | Decompile .NET assemblies only | Optional |
| Native-code reconstruction | [Ghidra](https://github.com/NationalSecurityAgency/ghidra) Headless | Analyze primary EXE and export bounded machine-code pseudocode | Heavy, explicit opt-in |
| Text-location hints | [Tesseract](https://github.com/tesseract-ocr/tesseract) | Screenshot OCR with bounding boxes/confidence | Optional |
| WebView/Chromium specialist | [Playwright](https://playwright.dev/) CDP | Inspect an app-owned Chromium/WebView2 endpoint | Optional; not native desktop automation |
| Runtime observation | Sysinternals Process Monitor | Bounded process/file/registry trace | Explicit opt-in |
| Media oracle | FFprobe | Check local export container, codecs, duration, dimensions, frame rate, streams | Required for L3 |
| Media fixtures | FFmpeg | Generate synthetic test video/audio/image/SRT inputs | Required for full editing workflow tests |

### Why Appium WinCore, not Playwright alone

WinCore is the native desktop driver. It can attach to an existing HWND through \`appium:appTopLevelWindow\`, and it uses UI Automation with MSAA fallback. Playwright is appropriate only for browser/Chromium content exposed through a local CDP endpoint. It cannot reliably drive arbitrary Win32/WPF/WinForms owner-drawn controls or GPU-rendered timelines on its own.

### Host requirements

- Windows 10/11 on the same machine as the desktop app.
- Node.js 24.15+ (or a supported 26+ line), Appium 4 and the WinCore extension.
- Appium Python client 6.x and Selenium.
- An unlocked, interactive desktop session. UIA input synthesis cannot run in a locked desktop/service session.
- Appium server restricted to loopback (127.0.0.1). No remote public Appium endpoint.

Official install commands:

    npm install --global appium@latest
    appium driver install wincore
    py -m pip install -e "desktop-runner[automation,static-analysis,webview,test]"

Use \`scripts/setup-desktop-automation.ps1\` for checked setup and diagnostics.

## 3. Runtime flow

    Pre-test WinGet inventory
       |
       v
    Exact publisher/package verification
       |
       v
    Install only when absent and policy permits
       |
       v
    Launch app -> process/HWND discovery
       |
       v
    Appium WinCore attach (shouldCloseApp=false)
       |
       +--> UIA/MSAA page source + screenshot + control summary
       +--> WinApp CLI trees/searches/recording/frame captures
       +--> pywinauto independent windows/controls
       +--> pefile + LIEF loaded module metadata
       +--> ILSpy only on managed assemblies
       +--> Ghidra only on primary executable (explicit opt-in)
       +--> OCR/WebView/Procmon optional specialist layers
       |
       v
    Synthetic fixture pack in session/test-workspace/
       |
       v
    Version-specific scenario YAML exists?
       |                        |
      No                        Yes
       |                         |
       v                         v
    Scenario authoring brief   Attach WinCore driver
    (real app UI evidence)       |
       |                         v
       |                      Execute declared steps
       |                         |
       +---- AntiGravity --------+
                |
                v
      Feature evidence matrix + before/after captures
                |
                v
      Save/reopen assertion + local export
                |
                v
      FFprobe oracle + optional frame/audio QC
                |
                v
      L0/L1/L2/L3 evidence maturity
                |
                v
      Hashed reports + batch readiness summary
                |
                v
      Same-session ownership-aware cleanup

The scenario runner never evaluates arbitrary shell or PowerShell strings from YAML. Appium sessions are closed with \`shouldCloseApp=false\`; target application lifetime is controlled by the ReverseLens lifecycle ownership rules, not by driver.quit().

## 4. Scenario contract

Scenarios live under:

    desktop-runner/config/generated_scenarios/<application-id>.yaml

They are version-pinned. Each scenario declares:
- app ID/version, scenario ID, workflow class;
- typed UI locators derived from observed Appium page-source XML and screenshot;
- required feature IDs and feature evidence step IDs;
- explicit safety settings for scratch workspace and synthetic input;
- actions from a finite allowlist (capture/wait/wait_for_control/assert_control/assert_count/click/send_keys/press_shortcut/assert_file_exists/assert_media);
- workflow assertions for project creation, synthetic media import, timeline operation, save/reopen and export verification.

The runner:
- fails closed if a version pin is unknown or mismatched;
- rejects duplicate/ambiguous selectors rather than clicking an arbitrary match;
- refuses hidden/disabled mutation targets;
- restricts file assertions to the disposable workspace;
- records screenshot + XML before/after actions and per-step results;
- validates exported media with ffprobe.

If no scenario exists, the capture pass creates \`automation/scenario-authoring-brief.md\`. AntiGravity must inspect the real app evidence, author the YAML test, and rerun it. The system does not invent selectors or award a pass for an untested product.

## 5. Standard video-editor workflow

The video-editing profile describes a version-specific scenario around generated fixtures:
- 1280x720/30fps synthetic test video with synthetic audio;
- separate synthetic WAV tone;
- synthetic PNG colour card;
- short generated SRT captions.

A full product scenario should test:
1. create a disposable local project and set project profile;
2. import synthetic media and verify source metadata;
3. place clips/audio on timeline tracks;
4. trim/split/move and verify resulting timeline state;
5. apply one transition/effect and inspect its parameters;
6. inspect transform/audio/title/caption controls where supported;
7. save project, close and reopen;
8. export locally, then validate stream metadata/duration/dimensions/fps/audio via ffprobe.

A product may legitimately lack a specific feature. Record \`unsupported_by_product\` only when verified; use \`not_observed\` or \`blocked\` when there is insufficient evidence.

## 6. Evidence maturity

| Level | Requirement | Permitted statement |
|---|---|---|
| L0 — discovered | Package/process/window match | App found |
| L1 — observed | Visual/process/binary observations | App observed; workflow not proved |
| L2 — semantically mapped | Actionable controls, menus and opaque regions documented | Listed controls/panels mapped |
| L3 — workflow-profiled | Version-pinned scenario, required feature evidence, save/reopen and FFprobe-validated local export | Only the named workflow is demonstrated for that app/version |
| L4 — source-correlated | L3 plus lawful correlation to original source or documented project interchange | Claims limited to correlated components |

A capture-only run always returns \`overall_status=partial\`, \`workflow_suite_status=not_run\`, and \`conclusion_allowed=false\`. A UI smoke test cannot award L3.

## 7. Output quality and size controls

- PE inventory is capped to loaded modules and bounded symbols per image.
- LIEF and ILSpy operate on bounded files/counts.
- Ghidra is opt-in and processes the primary executable, not every DLL.
- Raw UI page source, logs and OCR may contain private names/paths; they remain local and must be redacted before publication.
- Scenario output is structured per step. Reports link feature claims to evidence artifact paths/IDs.
- Readiness summaries report session maturity and verified workflow count, not total generated lines or total files.

## 8. Failure states

| State | Meaning | Required response |
|---|---|---|
| unavailable | Driver/package/dependency missing | Install exact supported dependency or mark blocked |
| not_found | App/window/process not detected | Correct process aliases/Start Menu launcher; do not pretend run occurred |
| limited_or_unavailable UIA | Custom canvas or unsupported accessibility provider | Record visual evidence; no fake semantic controls |
| scenario missing | App/version has not yet been automated | Generate brief, author scenario from observed tree, rerun |
| blocked | Licence, version, dependency, safety or UI state prevents test | Preserve evidence; do not bypass a security/licence prompt |
| failed | A concrete assertion failed | Preserve before/after evidence and fix regression |
| partial | Capture or workflow lacks required evidence | No full reverse-engineering conclusion |

## 9. Reproducibility

Every app test must retain:
- app version and host OS/build;
- package/publisher and installation state before the run;
- engine versions/dependency availability;
- scenario YAML hash and scenario ID;
- synthetic fixture hashes;
- exact per-step results and screenshot/XML artifacts;
- project and export hashes;
- ffprobe metadata;
- cleanup ownership and result.

This allows the same app/version/scenario/fixture combination to be rerun and compared without inflating the output directory with unverified source dumps.
