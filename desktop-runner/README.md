# ReverseLens Windows Desktop Runner

This component runs on the **Windows host**, not inside the Linux Docker worker. It attaches to the real interactive desktop and saves a structured local evidence bundle under `desktop-reports/<application-id>/<session-id>/`.

## Central Catalog & Profiles

- `config/desktop_targets.yaml` — single source of truth for **25 Windows desktop applications** across 5 categories (`video-editing`, `image-editing`, `media-audio-recording`, `development`, `utilities-engineering`).
- `config/test_profiles.yaml` — **10 application-specific test profiles**.
- Full verified matrix: [`../docs/phase-10/APPLICATION_TEST_MATRIX.md`](../docs/phase-10/APPLICATION_TEST_MATRIX.md).

## Desktop engine registry

The source of truth is `config/desktop_engines.yaml`. Use `py -m reverselens_desktop engines` to see which dependencies are installed and which adapters are ready.

| Engine | Role | When it is used |
|---|---|---|
| **Appium WinCore** | Primary interactive desktop automation: UIA3, MSAA fallback, HWND attach, screenshots, controls, keyboard and mouse actions | Required for automated native desktop workflow scenarios |
| **Microsoft WinApp CLI** | Independent passive UI Automation tree/search/recording observer | Baseline, additional UIA evidence and screenshots/frames |
| **pywinauto** | Independent Windows UIA/Win32 window and control inventory | Cross-check control coverage and Windows dialogs |
| **LIEF** | Independent PE parser: imports/exports/resources/sections/signatures | Bounded loaded-binary analysis |
| **pefile** | PE headers, import/export symbols, versions and debug metadata | Bounded loaded-binary analysis |
| **ILSpyCmd** | Decompiles managed .NET assemblies only | Optional when CLR assemblies are discovered |
| **Ghidra Headless** | Native disassembly and machine-code-derived function pseudocode | Heavy, explicit opt-in on the primary executable only |
| **Playwright CDP** | DOM/accessibility inspection of an app-owned Chromium/WebView2 endpoint | Optional; not a universal native desktop driver |
| **Tesseract OCR** | Text/coordinate hints from screenshots | Optional; OCR never authorizes a click by itself |
| **FFprobe** | Container, stream, codec, duration, dimensions and frame-rate validation | Required for an L3 local-export oracle |
| **Sysinternals Process Monitor** | Bounded process/file/registry runtime events | Explicit opt-in; sensitive paths must be reviewed |

FlaUI is catalogued as a candidate, not an executable adapter. Do not describe candidate tools as integrated.

### What the engines do not prove

- Appium/WinCore automates only controls exposed by UIA/MSAA or supported Chromium/WebView surfaces. Custom-drawn GPU timelines can still be opaque.
- Playwright CDP works only when the application exposes a local Chromium/WebView2 debugging endpoint; it does not inspect every native UI component.
- LIEF/pefile are static parsers. ILSpy reconstructs code from managed assemblies. Ghidra produces a machine-code interpretation. None recovers an application's original proprietary source tree or developer intent.
- More files, generated lines, UIA nodes or loaded DLLs do not increase evidence maturity by themselves.

## Automated setup

Run this in Windows PowerShell on an unlocked Windows desktop:

```powershell
.\scripts\setup-desktop-automation.ps1
```

The setup checks Node.js compatibility, verifies the OpenJS publisher before installing Node.js if needed, installs Appium 4 and the WinCore extension, and installs ReverseLens automation/static/webview Python extras. Optional tools:

```powershell
.\scripts\setup-desktop-automation.ps1 -InstallWinAppCli -InstallTesseract -InstallIlSpy -InstallMediaTools
```

`-InstallMediaTools` verifies and installs the exact WinGet package `Gyan.FFmpeg` from publisher Gyan, providing both `ffmpeg` and `ffprobe`. Its current WinGet manifest declares GPL-3.0; review redistribution obligations before bundling it.

Ghidra remains a manual opt-in. Install it from its official distribution after checking system requirements and set `GHIDRA_HOME`.

Verify:

```powershell
py -m reverselens_desktop doctor
py -m reverselens_desktop engines
```

Appium/WinCore requires Windows, Node.js 24.15+ (or a supported 26+ release), Appium 4, the WinCore extension and an unlocked interactive session. Appium binds to loopback only. See [the Appium WinCore guide](https://appium.github.io/appium-wincore-driver/latest/getting-started/).

## AntiGravity autonomous end-to-end task

Use [ANTIGRAVITY_AUTONOMOUS_DESKTOP_TEST_TASK.md](../docs/phase-10/ANTIGRAVITY_AUTONOMOUS_DESKTOP_TEST_TASK.md) as the complete IDE-agent instruction. It runs discovery for each app, authors a version-pinned YAML workflow from the real UIA tree/screenshot, executes the scenario unattended, performs up to three evidence-led repairs, and reports L3/blocked/failed/not-run per app. It must never invent controls or declare success from passive capture.

## Unattended automated tests

The old `run` command is a lifecycle/passive-capture mode. Use `auto-test` for unattended scenarios:

```powershell
py -m reverselens_desktop auto-test --app capcut --duration 30
```

It installs a verified WinGet app only when absent (unless preinstalled-only), launches it, captures UI/binary evidence, generates synthetic media in a disposable session workspace, and looks for a version-pinned YAML scenario at `config/generated_scenarios/<application-id>.yaml`.

When no scenario exists, it writes `automation/scenario-authoring-brief.md` containing the real UIA tree, screenshot, app version and video-editor profile objectives. AntiGravity/Codex should use that evidence to author a version-specific scenario, save it under `config/generated_scenarios/`, then rerun `auto-test`. This is intentional: selectors are learned from the actual app/version rather than invented.

Mutating scenarios are declarative YAML (no arbitrary shell or PowerShell execution), require a disposable-workspace safety block, and fail closed if a locator matches zero or multiple controls. They can assert controls, click, send keys/shortcuts, wait for UI states, verify project files and run FFprobe assertions on local exports.

For an editing workflow to reach **L3**, the scenario must pass required feature evidence, synthetic-media import, a timeline operation, project save/reopen and an exported local media file that passes FFprobe. A missing scenario, blocked selector, missing FFmpeg, UIA-only capture or unverified export remains below L3.

### Batch test five applications with no manual Enter prompts

```powershell
.\scripts\desktop-video-editor-batch.ps1
```

Default apps: CapCut, Filmora, OpenShot, Shotcut and Kdenlive. For each app the batch records the pre-test WinGet inventory, runs `auto-test`, captures session ownership and workflow result, and writes CSV/JSON/Markdown readiness summaries. It runs one app at a time.

For apps already licensed/installed:

```powershell
.\scripts\desktop-video-editor-batch.ps1 -PreinstalledOnly -Applications @("premiere-pro", "davinci-resolve", "after-effects", "clipchamp", "blender")
```

To make the batch fail unless every app reaches L3:

```powershell
.\scripts\desktop-video-editor-batch.ps1 -StrictL3
```

A first pass with no app-specific scenario is expected to be `not_run`/partial; it generates the scenario-authoring brief. AntiGravity then authors and validates the scenario from the observed app/version and reruns that target. Do not change the app's testing status to passed just because the capture job succeeded.

The Python orchestrator is also available:

```powershell
py scripts/run_desktop_deep_analysis.py --apps capcut filmora openshot shotcut kdenlive
py scripts/run_desktop_deep_analysis.py --apps premiere-pro davinci-resolve --preinstalled-only
```

Use `--strict-l3` to return nonzero if any requested session does not reach L3. Ghidra is opt-in via `--ghidra` because it can take substantially longer.

## Quick Start

```powershell
# Install runner package and optional desktop deps
py -m pip install -e ".\desktop-runner[test]"

# Inspect host and registry health
py -m reverselens_desktop doctor
py -m reverselens_desktop validate-registry

# List registered applications
.\scripts\desktop-app-lab.ps1 -List
.\scripts\desktop-app-lab.ps1 -List -Category video-editing

# Inspect a preinstalled app safely (never invokes WinGet)
.\scripts\desktop-app-lab.ps1 -App blender -PreinstalledOnly
```

Git Bash / WSL equivalent:

```bash
bash scripts/desktop-app-lab.sh --list
bash scripts/desktop-app-lab.sh --list --category video-editing
bash scripts/desktop-app-lab.sh blender --preinstalled-only
bash scripts/desktop-app-lab.sh premiere-pro --preinstalled-only
bash scripts/desktop-app-lab.sh capcut --duration 30 --keep
bash scripts/desktop-app-lab.sh capcut --preinstalled-only --procmon
```

## Video editor batch runner

For a sequential CapCut/Filmora/OpenShot/Shotcut/Kdenlive pass with WinGet preflight and same-session ownership-aware cleanup, run from the repository root:

    .\\scripts\\desktop-video-editor-batch.ps1

See [the AntiGravity audit runbook](../docs/phase-10/ANTIGRAVITY_VIDEO_EDITOR_AUDIT_RUNBOOK.md) for the manual/preinstalled-only batch, multi-stage capture and cleanup ownership details.

## Evidence Quality and Reports

Every session separates tool execution from analytical completeness. Review manifest.json and reports/coverage-assessment.md for process discovery, visual capture, semantic UI Automation coverage, loaded binary metadata, profiled workflow coverage and quality gaps. reports/binary-analysis.md explains the limits of PE metadata. A successful WinApp/pywinauto/PE command is not proof that an editor's timeline, effects, project format or export behavior was reverse-engineered.

The generic capture pass is read-only. It does not click controls, type into applications, export, sign in, or publish. Product workflows (trim/split, transitions, effects, captions, audio, save/reopen and export) must be performed manually against a disposable project according to the video-editing test profile. Custom-drawn GPU surfaces can remain semantically inaccessible; record that limitation instead of generating unverified output.

## Tests

```powershell
py -m pytest .\desktop-runner\tests -q
py -m compileall -q .\desktop-runner\reverselens_desktop
```

## Safety & Privacy

- Pre-existing installations and vendor-managed apps (`preinstalled_only`) are never uninstalled.
- Automatic uninstall runs only when all six ownership, policy, `--keep`, graceful-close, and package-match checks pass.
- No process is ever force-killed.
- Keep screenshots, recordings, raw UI trees, and PML files local; never commit them to Git.


## Application source extraction and code recovery

Use the source-recovery pipeline to inspect the **files and code shipped inside an installed app**, rather than only its UI or currently loaded modules.

    py -m reverselens_desktop source-engines
    py -m reverselens_desktop source-extract --path "C:\Program Files\Vendor\App" --out "D:\ReverseLens\App"

Add --native for opt-in Ghidra/Rizin pseudocode and --analysis for Detect It Easy, FLOSS and capa triage. Output includes a SHA-256 file inventory, copied original source files, extracted packages, per-engine decompilation folders, manifest.json, searchable source-browser.html and a VS Code workspace file.

Integrated optional engines: ILSpyCmd (.NET), JADX (Android DEX/APK), Vineflower and CFR (JVM), pycdc (Python bytecode), @electron/asar (Electron packages), Ghidra and Rizin/rz-ghidra (native pseudocode). Detect It Easy, FLOSS and capa provide supporting triage, not source reconstruction. Candidate integrations are listed in config/source_engines.yaml.

Exact source is copied only when the application ships source files or source maps. Decompiled output is reconstructed and can lose comments, names, project files or formatting. Native pseudocode is not original C/C++/Rust/Go. The target is not launched or modified.

See the Phase 11 Source Recovery Architecture document and run scripts/setup-source-recovery.ps1 to install the optional ILSpyCmd and Electron ASAR CLIs.

## Phase 12 — six additional source-recovery engines

The following optional engines complement ILSpy, JADX, Vineflower, CFR, pycdc, Ghidra and Rizin:

| Engine | Runtime / package | Output |
|---|---|---|
| Apktool | Android APK | Resources, binary XML, manifest and Smali; complements JADX |
| Procyon | JVM class/JAR | Alternative Java reconstruction |
| PyLingual | CPython .pyc | Alternative Python reconstruction |
| pyinstxtractor-ng | PyInstaller PE/ELF | Extracts packaged Python bytecode; then pycdc/PyLingual can run on extracted .pyc |
| angr | Native PE/ELF/Mach-O | CFG, function inventory and bounded pseudocode |
| Reko | Native executable formats | Independent multi-architecture disassembly/decompilation |

The machine-readable registry is config/source_engines.yaml. It includes exact upstream repository URLs, license labels, expected commands/environment and per-engine limitations. All six are optional and are not bundled. RetDec is kept as a candidate only because its upstream repository reports limited-maintenance mode.

### Configure tools

- Apktool: install Java and the official Apktool CLI wrapper/JAR; place apktool on PATH.
- Procyon: download its upstream decompiler JAR and set REVERSE_LENS_PROCYON_JAR.
- PyLingual: clone https://github.com/syssec-utd/pylingual, then run uv tool install ./pylingual from the cloned directory. The local command uses --out-dir and accepts .pyc files. Its local pipeline may have control-flow quality regressions relative to the hosted service.
- pyinstxtractor-ng: install its Windows or Linux release and place pyinstxtractor-ng on PATH. ReverseLens copies the target executable to a disposable staging directory before invoking the extractor.
- angr: install in an isolated runner environment with py -m pip install -e ".\desktop-runner[native-analysis]". This is a heavyweight optional dependency.
- Reko: install the upstream Windows package/CLI and place reko on PATH.

Check which adapters are ready:

    py -m reverselens_desktop source-engines

### Sequential multi-application source batch (`source-batch`)

Discover installed applications from `config/desktop_targets.yaml` using Windows Uninstall Registry entries, Start Menu shortcut targets, and optional explicit `--path-map` overrides — then run `source-benchmark` once per discovered application (sequentially, read-only, never installing/uninstalling/launching apps):

    py -m reverselens_desktop source-batch `
      --all-installed `
      --out "D:\ReverseLens-Reports\source-recovery-batch" `
      --native `
      --analysis `
      --preinstalled-only

Optional flags: `--apps blender,vscode`, `--path-map path-map.json`, `--max-files 20000`, `--max-total-mb 4096`.

Outputs written to `--out`:
- `engine-availability.json` — current readiness of all engines in `config/source_engines.yaml`
- `batch-summary.json` & `batch-summary.md` — per-app discovery, versions, executed/unsupported/unavailable/failed/timed-out engines, source vs reconstructed counts, and durations
- `<app-id>/engine-benchmark.json`, `<app-id>/engine-benchmark.md`, and `<app-id>/source-recovery/`

Safety gates: `--preinstalled-only` is required. The command is always read-only: it never installs, launches, uninstalls or modifies target applications. The report directory must be empty, outside the ReverseLens checkout, and must not overlap any discovered installation path. Use a fresh report directory for every batch so prior artifacts cannot contaminate metrics. Duplicate application aliases are collapsed to one canonical target.
Per-application `engines_unavailable` lists engines that reported unavailable for that input. Global dependencies not ready at startup are recorded separately in `engines_not_ready` and in `engine-availability.json`, so a missing unrelated engine does not inflate an application's unsupported/unavailable counts.
Each source-recovery manifest, engine benchmark and batch summary records `source_revision` (Git commit, branch and whether the working tree was dirty, without publishing changed filenames or local repository paths). Runs performed outside a Git checkout are explicitly marked `not_git_checkout`; a failed Git metadata probe is marked `unavailable`.

The report distinguishes three different outcomes:

- `benchmark_status` describes the static inventory/package pass. It can be `succeeded` while no source decompiler has run.
- `reconstruction_status` states the source-recovery outcome: `blocked_missing_dependencies`, `no_compatible_inputs`, `not_requested`, `not_run`, `attempted_no_output`, `output_generated`, or `partial_output`.
- `scan_completeness.status` is `complete` or `partial`; the JSON records file/byte/ archive limits and the truncation reason.

ZIP/JAR package members are extracted to the report workspace, inventoried from that explicit subtree, and routed to compatible engines. Extracted members consume the same aggregate `--max-files` and `--max-total-mb` budgets as installed application files. The extractor reports per-archive truncation and never treats an extraction count as decompiler output.

**Recommended evaluation sequence:** first install and verify the existing engines, then run a small format-aware pilot (VS Code/Electron, Android Studio/JVM or a separately supplied APK/DEX, OpenShot/Python/native, and one native-heavy editor such as Filmora or CapCut). Do not expand the application catalog or add more decompilers until this pilot demonstrates a format family that the current integrations cannot handle.

### Benchmark all engines against an application

    py -m reverselens_desktop source-benchmark --path "C:\Program Files\Vendor\App" --out "D:\ReverseLens\App-Benchmark"

Include native analysis and binary triage:

    py -m reverselens_desktop source-benchmark --path "C:\Program Files\Vendor\App" --out "D:\ReverseLens\App-Benchmark" --native --analysis

To compare recovered output against original source that you have permission to use:

    py -m reverselens_desktop source-benchmark --path "D:\ReverseLens\Fixtures\sample.exe" --out "D:\ReverseLens\Sample-Benchmark" --native --ground-truth "D:\ReverseLens\Fixtures\original-source"

The output includes engine-benchmark.json and engine-benchmark.md. Metrics include status, elapsed time where measured, input count, generated source files and output bytes. With ground truth, a token-multiset precision/recall/F1 score is calculated for matching language extensions. It is a lexical similarity proxy, not semantic correctness or proof of exact source recovery.

For defensible comparisons, use the same input corpus, engine versions, settings, hardware, power mode and timeouts. Only compare engines that support the same input format; an Android resource decoder and a native decompiler are not competing on the same task.

## Blender VSE Reference Editor Adapter (Phase 16)

`reverselens_desktop.blender_vse` implements the shared `VideoEditorAdapter` contract (`reverselens_desktop.editor_adapter`) through an installed Blender executable and its documented `bpy` API (`--disable-autoexec` on reopen/inspect). It reuses `blender_project.inspect_blend_project()`, `media.generate_synthetic_fixtures()`, and `media.probe_media()`.

    py -m reverselens_desktop blender-check
    py -m reverselens_desktop blender-inspect --project "C:\Temp\demo.blend"
    py -m reverselens_desktop blender-create --project "C:\Temp\demo.blend" --width 1280 --height 720 --fps 30
    py -m reverselens_desktop blender-run --project "C:\Temp\demo.blend" --plan "C:\Temp\plan.json" --render "C:\Temp\out.mp4" --overwrite
    py -m reverselens_desktop blender-render --project "C:\Temp\demo.blend" --output "C:\Temp\out.mp4" --duration 4.0
    py -m reverselens_desktop blender-e2e --workspace "C:\Temp\rl-blender-e2e" --out-json "C:\Temp\rl-blender-e2e\result.json"

Full feature matrix, compatibility notes, and gated live integration test instructions: [`../docs/upstream-sources/BLENDER_VSE_INTEGRATION.md`](../docs/upstream-sources/BLENDER_VSE_INTEGRATION.md).
