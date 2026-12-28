# Phase 13 — Video Editor Deep Recovery, App Dissection and Windows Host Runbook

**State:** implementation/runbook proposal on the Phase 13 branch; not evidence of a completed local Windows run.  
**Host:** interactive Windows 10/11 desktop. Do not run UI automation from WSL, a Windows service session, or a locked desktop.

## 1. Objective and truth model

Build a reliable, repeatable local analysis pipeline for applications that may be used by the Video Editor Agent. The pipeline has three distinct workstreams:

1. **Static package and binary analysis:** enumerate installation files, package members, source maps, bytecode and PE/ELF/Mach-O modules; invoke only compatible optional engines.
2. **Application/project-format analysis:** inspect user-owned disposable project samples and documented interchange formats, without modifying installed applications or attempting to bypass protection.
3. **Interactive workflow validation:** use the existing WinCore/WinApp CLI/pywinauto automation, browser specialist and FFprobe assertions to verify actual editor operations.

These workstreams must never be conflated. File inventory, loaded-module metadata, UI screenshots, strings and decompiler pseudocode are useful evidence, but do not prove an editor can create/edit/save/export a project. A product reaches **L3 workflow-verified** only after a version-pinned scenario has passed its feature assertions, synthetic-media import, a real timeline operation, save/reopen, local export and FFprobe verification. A passive capture is L1/L2 and remains partial.

**Source categories**

- **Original packaged source:** text files shipped in the package or embedded in source maps. Preserve hashes and path provenance.
- **Extracted package content:** assets, resources, archives, manifests, bytecode and packaged web content. It is not necessarily source code.
- **Reconstructed source:** output produced by an appropriate decompiler from bytecode/managed assemblies.
- **Native pseudocode / analysis evidence:** Ghidra, Rizin, angr or Reko output derived from machine code. Never label it original C/C++/Rust/Go source.
- **Opaque/unavailable:** protected, encrypted, packed, stripped, cloud-managed or undocumented data which cannot be inspected safely or reliably.

Do not bypass DRM, license checks, anti-tamper, authentication, sandboxing, cloud access controls or encryption. Do not extract or publish vendor private keys, credentials, user data, paid assets or proprietary binaries. Use an authorized local install and disposable projects. Keep raw binary dumps, process logs, screenshots and project files local; publish only sanitized counts, engine versions, status, and redacted findings.

## 2. Priority application matrix

### Tier A — primary editing applications (run all that are installed or deliberately selected)

| Application ID | Product | Windows installation policy | Key inspection focus | Preferred integration surface |
|---|---|---|---|---|
| `capcut` | CapCut Desktop | WinGet exact ID `ByteDance.CapCut`; verify publisher before install | installed bundle, app resources, user-owned disposable draft metadata if locally available, media cache boundaries, export | WinCore + pywinauto; browser specialist only if a real WebView surface is exposed |
| `filmora` | Wondershare Filmora | WinGet exact ID `Wondershare.Filmora`; verify publisher before install | PE/module/dependency map, Qt/custom UI surface, user-owned `.wfp` sample format only where readable | WinCore + visual/OCR as evidence; never invent selectors if UIA exposes none |
| `premiere-pro` | Adobe Premiere Pro | Vendor/Creative Cloud installation; preinstalled-only | documented UXP/ExtendScript interfaces, `.prproj` project sample, FCPXML/AAF/EDL interchange | UI automation + supported scripting/API; vendor login is manual |
| `davinci-resolve` | DaVinci Resolve | Official Blackmagic installer; preinstalled-only | documented scripting API, `.drp` export and project database boundary, OTIO/FCPXML/AAF/EDL | Resolve scripting API where enabled + desktop UI automation |
| `blender` | Blender Video Sequence Editor | WinGet exact ID `BlenderFoundation.Blender`; verify publisher | `.blend` file structure through Blender Python API, sequencer strips, render settings, FFmpeg integration | `bpy` background scripting + WinCore |
| `shotcut` | Shotcut | WinGet exact ID `Meltytech.Shotcut`; verify publisher | MLT XML `.mlt`, melt render, filters/transitions, project metadata | direct MLT inspection + melt + WinCore |
| `kdenlive` | Kdenlive | WinGet exact ID `KDE.Kdenlive`; verify publisher; do not bypass TLS if source fails | `.kdenlive` MLT XML, effect/transition metadata, render profiles | MLT parsing + melt + WinCore |
| `openshot` | OpenShot | WinGet exact ID `OpenShot.OpenShot`; verify publisher | `.osp` JSON, libopenshot / Python bindings, timeline model | project JSON/parser + CLI/library + WinCore |
| `clipchamp` | Microsoft Clipchamp | Store/Windows managed; preinstalled-only; never auto-uninstall | WebView2 boundary, locally available app metadata only, no cloud account data | WinCore + WebView2/Playwright only where the browser context is explicitly accessible |
| `after-effects` | Adobe After Effects | Vendor/Creative Cloud installation; preinstalled-only | `.aepx` XML if supplied by operator, `.aep` opaque binary, ExtendScript and `aerender` | supported scripting/CLI + desktop automation |

### Tier B — supporting capture/audio/playback

| ID | Product | Purpose | Priority |
|---|---|---|---|
| `obs-studio` | OBS Studio | screen recording/capture, scenes, obs-websocket and scripted recording | High |
| `audacity` | Audacity | audio editing, noise reduction, loudness, mod-script-pipe | High |
| `vlc` | VLC | playback and audio/video/subtitle compatibility oracle | Medium |

### Tier C — asset preparation

| ID | Product | Purpose | Priority |
|---|---|---|---|
| `photoshop` | Adobe Photoshop | PSD layers/masks, title/thumbnail assets; Creative Cloud manual | Medium |
| `gimp` | GIMP | raster asset creation and batch scripting | High |
| `krita` | Krita | drawing/animation assets and Python scripting | Medium |
| `inkscape` | Inkscape | SVG title/lower-third/overlay generation | High |

**Additional candidates (do not automatically install in the first batch):** LosslessCut, HandBrake, Avidemux, Lightworks, VSDC, Descript, Final Cut Pro, Apple Motion and Compressor. Final Cut Pro/Motion/Compressor are macOS-only. Lightworks/VSDC/Descript are vendor-managed/licensed and require an operator decision. HandBrake/Avidemux are helpers, not full NLEs.

## 3. Engine strategy — add capability, not redundant names

The current code already includes optional adapters for ILSpyCmd, JADX, Vineflower, CFR, Procyon, Apktool, pycdc, PyLingual, PyInstaller extraction, Electron ASAR, Ghidra, Rizin + rz-ghidra, angr, Reko, Detect It Easy, FLOSS and capa. First repair readiness/configuration and measure output; do not add a duplicate decompiler just to increase the count.

### 3.1 Static package/decompiler engine families

| Format / runtime | Engines | Expected artifacts | Required checks |
|---|---|---|---|
| .NET CLR / PE | ILSpyCmd; PE metadata via pefile/LIEF | reconstructed C#, assembly refs, version/manifest metadata | only managed assemblies; output contains non-empty source files |
| JVM / Java | Vineflower, CFR, Procyon | reconstructed Java | Java runtime + JAR path set; per-class input/output and errors |
| Android bytecode | JADX + Apktool | Java-like source, resources, binary XML, Smali | DEX/APK/AAB routing; do not confuse Smali/resource files with Java |
| Python bytecode | pycdc + PyLingual | reconstructed Python | record Python bytecode version; non-empty, parsable source where possible |
| PyInstaller | pyinstxtractor-ng followed by pycdc/PyLingual | extracted bytecode/assets then reconstructed Python | detect PyInstaller cookie; staged copy; account for extracted bytecode separately |
| Electron | `@electron/asar` + source-map materializer | packaged JS/HTML/CSS/assets and embedded source | inspect ASAR package and adjacent `.map`; distinguish raw package files from recovered sources |
| Native PE/ELF/Mach-O | Ghidra, Rizin + rz-ghidra, angr, Reko | disassembly, CFG, symbols/strings, pseudocode | only selected primary binaries; bound time/functions/files; label pseudocode explicitly |
| Binary triage | Detect It Easy, FLOSS, capa | format/compiler/packer hints, strings, capability hypotheses | triage only; do not count as decompilation/source recovery |

Binary Ninja and other paid tools remain optional licensed adapters. RetDec remains candidate-only until current project maintenance, platform support, dependencies and licenses are re-verified. For each additional engine, require an upstream URL, license check, supported-format evidence, a synthetic fixture, timeout handling, output validation, and documented limitations before marking `integrated_optional`.

### 3.2 Video/media specialist engines

These are additional to general-purpose app reverse engineering and are more relevant to the agent's deliverable:

- **FFmpeg + FFprobe:** required media fixture generation and export validation; inspect streams, codec, duration, frame rate, dimensions, sample rate, channel count and container.
- **OpenTimelineIO (OTIO):** canonical vendor-neutral timeline representation; write/read interchange tests and adapter metadata.
- **MLT / melt:** render and inspect Shotcut/Kdenlive-compatible MLT projects. Do not assume an arbitrary MLT XML is compatible; validate a generated project with the installed app/version and render.
- **Blender Python API:** inspect and create disposable VSE projects through Blender's official `bpy` interface. Do not use Ghidra output as a substitute for bpy.
- **OpenShot libopenshot / project JSON:** inspect versioned `.osp` project samples and test library availability. Do not treat hand-edited JSON as validated until OpenShot reopens it.
- **Adobe Premiere / After Effects scripting:** use documented UXP/ExtendScript APIs and `aerender` where available. Do not scrape or patch internal application state.
- **DaVinci Resolve scripting API:** use the vendor-provided Python/Lua interface; record whether scripting is enabled and the installed version. Never edit its database directly.
- **WebView2 / Playwright:** browser automation only for the actual web-backed surface or a locally exposed debugging endpoint. Do not inject into unrelated browser sessions or collect cookies.
- **OpenCV + PySceneDetect:** frame/contact-sheet analysis, scene-cut detection, blur/black-frame and visual QC.
- **MediaInfo + ExifTool:** independent media metadata and file/container validation.
- **SRT / ASS parsing:** caption timing and style validation; test subtitle burn-in with FFmpeg `libass`.

## 4. Output validation contract

Every engine/input row must record:

- engine id, adapter version, executable/tool version and command digest;
- input kind, input basename (not full local path in shared reports), detected/attempted count;
- start/end/duration, exit code, timeout flag;
- output directory and artifact inventory (non-empty file count/bytes);
- source-like outputs, evidence-only outputs, zero-byte outputs, and missing expected outputs;
- status per input: `unavailable`, `not_applicable`, `not_requested`, `timed_out`, `failed`, `empty`, `evidence_only`, `succeeded` or `partial`;
- error category and bounded stderr tail.

**Pass criteria:** a successful exit code with an empty output directory is `empty`, not success. An output consisting of JSON/strings/CFG/manifest files is `evidence_only`, not source recovery. If one of three input files yields source and two do not, the engine is `partial_output`, even if the process-level status says succeeded. Do not count a log file, manifest, archive copy or zero-byte placeholder as reconstructed code. Track all outputs and source output separately.

Native engine results can pass a binary-analysis criterion with meaningful functions/CFG/pseudocode, but remain separate from recovered-source totals. A successful run of Ghidra/angr/Reko is not an original source retrieval.

## 5. Baseline pilot order

Keep the first host batch small enough to diagnose errors and avoid saturating the laptop. Run this sequence, one application at a time:

1. VS Code (Electron/ASAR/source maps; a control case for JS source extraction).
2. Android Studio (JAR/class archives, JVM decompilers; a control case for Java).
3. OpenShot (Python/native/library mix; project format and actual export).
4. Filmora (native/Qt/custom UI; target opaque UIA path).
5. Shotcut or Kdenlive (MLT project parsing/render).
6. CapCut (app packaging + locally stored disposable draft; launcher first-run must be completed by operator).
7. Blender VSE (scriptable reference editor, `bpy` + FFmpeg).
8. Premiere Pro, Resolve and After Effects only when already installed and the operator has licensed access and has manually completed first-run setup.

Then test Clipchamp, OBS, Audacity, VLC and asset apps in separate profile batches. Avoid running all heavy decompilers against every helper DLL. Prefer the primary process executable, managed assemblies, relevant archives and a small dependency sample; use a bounded “deep native” pass only after static inventory identifies which PE modules are application-owned and relevant.

## 6. Windows host setup and commands

Use a normal interactive PowerShell terminal, preferably Windows Terminal, on the laptop. Keep the desktop unlocked during UI automation. Do not run this in WSL.

### 6.1 Checkout and preflight

```powershell
git clone https://github.com/Arhanpg/ReverseLens.git
Set-Location .\ReverseLens
git fetch origin
git checkout feat/video-editor-deep-recovery-20261229

git status --short
git branch --show-current
py --version
node --version
winget --version
py -m pip install -e ".\desktop-runner[test]"
py -m reverselens_desktop doctor
py -m reverselens_desktop validate-registry
py -m reverselens_desktop source-engines
py -m reverselens_desktop engines
```

Record the current install baseline before installing anything:

```powershell
$reportRoot = Join-Path $env:USERPROFILE "ReverseLens-VideoEditor-Reports"
New-Item -ItemType Directory -Force -Path $reportRoot | Out-Null
winget list | Out-File (Join-Path $reportRoot "winget-before.txt") -Encoding utf8
Get-AppxPackage | Select-Object Name,Version,Publisher,PackageFamilyName |
  Export-Csv (Join-Path $reportRoot "appx-before.csv") -NoTypeInformation
```

### 6.2 Optional WinGet installation

ReverseLens' registry supports verified WinGet installation for selected IDs. Do **not** run a blanket install for every app. For each missing target, inspect exact package metadata first:

```powershell
winget show --id ByteDance.CapCut --exact --source winget
winget show --id Wondershare.Filmora --exact --source winget
winget show --id OpenShot.OpenShot --exact --source winget
winget show --id Meltytech.Shotcut --exact --source winget
winget show --id KDE.Kdenlive --exact --source winget
winget show --id BlenderFoundation.Blender --exact --source winget
```

Install only if the package ID and publisher match the allowlisted target in `desktop-runner/config/desktop_targets.yaml`, the operator accepts the prompt, and the machine has enough disk space. The host runner can install missing `winget_or_preinstalled` targets when `--install-if-missing` is enabled; the preinstalled baseline protects pre-existing applications from cleanup. Never run unattended installs of Adobe Creative Cloud, Premiere Pro, After Effects or DaVinci Resolve. Clipchamp is Store-managed/preinstalled-only. Do not disable TLS validation to fix Kdenlive source failures; stop and report the CA error.

### 6.3 Repair/install the optional static engines

First inspect `source-engines` output and `config/source_engines.yaml`. Install only the compatible tools for the pilot sample. Recommended groups:

- JVM: Java runtime + Vineflower, CFR and Procyon JARs with environment variables set to real local file paths.
- .NET: `ilspycmd` available on PATH.
- Electron: Node.js + `asar` CLI; source maps are handled by ReverseLens.
- Android: Java + JADX + Apktool.
- Python bytecode: pycdc; PyLingual in a separately managed environment, and pyinstxtractor-ng only when a PyInstaller cookie is detected.
- Native: Ghidra (manual official release, `GHIDRA_HOME` set to an extracted install); Rizin with rz-ghidra plugin; angr in its optional Python extra; Reko CLI.
- Triage: DIE, FLOSS and capa. These do not create source.

Example environment configuration (replace with actual installed locations; do not leave placeholder paths):

```powershell
$env:REVERSE_LENS_VINEFLOWER_JAR = "C:\Tools\vineflower.jar"
$env:REVERSE_LENS_CFR_JAR = "C:\Tools\cfr.jar"
$env:REVERSE_LENS_PROCYON_JAR = "C:\Tools\procyon-decompiler.jar"
$env:GHIDRA_HOME = "C:\Tools\ghidra"
py -m reverselens_desktop source-engines
```

Then run the repository setup script only with selected switches:

```powershell
.\scripts\setup-source-recovery.ps1 -InstallILSpy -InstallElectronAsar
```

Do not ask the setup helper to install a paid, vendor-licensed or unknown-source tool. Review licenses before redistributing tool binaries or integrating them into a product.

### 6.4 Static source recovery pilot

Use a fresh output directory outside both the app installation and the Git repository:

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$pilotOut = Join-Path $reportRoot "source-pilot-$stamp"
py -m reverselens_desktop source-batch --apps vscode,android-studio,openshot,filmora --out $pilotOut --native --analysis --preinstalled-only --max-files 20000 --max-total-mb 4096 --max-engine-inputs 1000 --max-native-inputs 12
```

If some of these applications are absent and should be installed, run a separate opt-in batch only after confirming their package IDs/publishers. Do not add `--preinstalled-only` to that run only if the operator deliberately intends the host runner to install the supported WinGet targets. Always inspect per-target install records and preserve the before/after baseline. For the next batch use only `capcut,shotcut,kdenlive,blender` where present/approved.

For a single focused target:

```powershell
py -m reverselens_desktop source-extract --path "C:\Program Files\Wondershare\Wondershare Filmora" --out "$pilotOut\filmora" --native --analysis --max-engine-inputs 1000 --max-native-inputs 12
```

Use the actual installation path discovered locally. The output must be outside the application root. Do not point this command at an entire drive or a Windows/system directory.

### 6.5 Full installed-application source sweep

After the pilot is reviewed and its output/engine budgets are stable, run the source engines across **every installed application represented in `desktop-runner/config/desktop_targets.yaml`**. The batch runner discovers installed targets and skips absent targets with an explicit status; `--preinstalled-only` ensures this sweep does not install or uninstall anything.

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$allInstalledOut = Join-Path $reportRoot "source-all-installed-$stamp"
py -m reverselens_desktop source-batch --all-installed --out $allInstalledOut --native --analysis --preinstalled-only --max-files 20000 --max-total-mb 4096 --max-engine-inputs 1000 --max-native-inputs 12
```

This is a sequential pass across the current ReverseLens target catalog, not a claim that it discovers every arbitrary Windows program. Expand the catalog first for any additional application you want included. Each app's manifest must show install/discovery status, engines applicable/ready/attempted, per-input results, omitted counts, scan completeness and source-vs-evidence totals. Preserve the pilot and full-sweep outputs in separate fresh directories.

### 6.6 Interactive app and browser tests

Install desktop automation dependencies:

```powershell
.\scripts\setup-desktop-automation.ps1 -InstallWinAppCli -InstallTesseract -InstallMediaTools
py scripts/run_desktop_deep_analysis.py --apps capcut filmora openshot shotcut kdenlive
```

The above run will create a `scenario-authoring-brief.md` where there is no version-pinned scenario. AntiGravity must read the app/version and captured tree, then author selectors only from actual evidence.

For already installed vendor/Store-managed applications:

```powershell
py scripts/run_desktop_deep_analysis.py --apps premiere-pro davinci-resolve after-effects clipchamp blender --preinstalled-only
```

For each application, generate/inspect the scenario authoring brief and create a dedicated version-specific YAML under `desktop-runner/config/generated_scenarios/`. Re-run the actual scenario:

```powershell
py -m reverselens_desktop auto-test --app <application-id> --scenario desktop-runner/config/generated_scenarios/<application-id>.yaml --strict-l3
```

Browser tests remain on the Playwright profile for genuine browser/web experiences and accessible WebView2 surfaces. Do not substitute a browser test for a native desktop editor timeline. If WebView2 remote debugging is not explicitly available on the target process, record browser automation as unavailable and continue only through supported desktop controls or operator-driven testing.

### 6.6 L3 editing acceptance requirements

Create only disposable local projects and use ReverseLens-generated fixtures. At a minimum each app profile should record:

1. App launch and exact version; main window and workspace evidence.
2. New blank project creation; project settings and saved path.
3. Import of synthetic video, image, audio and SRT; media-bin count or equivalent assertion.
4. One timeline edit (place/trim/split) with a verifiable before/after state.
5. One transition/effect and one text/caption action where product supports them.
6. Audio gain/fade and track assignment where supported.
7. Save, close normally, reopen the same project and verify timeline persistence.
8. Local export with selected codec/container/resolution/fps.
9. FFprobe assertions: file exists and is non-empty; duration within tolerance; correct video/audio streams; dimensions/fps; codec/container; audio sample rate/channels where relevant.
10. Evidence links for each required feature step; failed/unsupported/opaque features stay explicit.

Do not perform purchases, publish/upload, use stock asset marketplaces, sign in, sync cloud libraries, access another user's project, or open real personal footage. Use an operator to complete first-run setup or any manual license prompts.

## 7. Application-specific project-format probes

Use the new read-only project inspector on disposable project samples. It parses selected XML/JSON/text structures, recognizes Blender headers, identifies ZIP/GZIP/SQLite containers without editing them, and marks opaque formats explicitly. It does not extract archives or open project databases.

```powershell
py -m reverselens_desktop project-inspect --path "$pilotOut\disposable-projects" --out "$pilotOut\project-format-report"
```

The default input budgets are 1,000 inputs for managed/bytecode/package engines and 12 primary binaries for expensive native analysis. Both are configurable (up to 10,000 and 1,000 respectively). The report records `inputs_detected`, `inputs_attempted`, `inputs_omitted` and `input_limit`; any omissions must be treated as partial coverage. Increase native budgets deliberately, not indiscriminately across every helper DLL.

Project files should be inspected only when generated by the disposable test scenario or supplied by the operator for authorized local review.

| App | Candidate project/interchange | Safe probe | Do not assume |
|---|---|---|---|
| CapCut | app-version-specific draft JSON | record schema/version, clip/track/resource counts, references, duration; validate read-only JSON first | undocumented folder structure is stable, or cloud projects are local |
| Filmora | `.wfp` | identify magic/container; test whether the sample is text/XML/ZIP/SQLite before parsing; hash input; emit schema summary only | a `.wfp` always uses a public format |
| Premiere Pro | `.prproj`, FCPXML, AAF, EDL | test gzip signature / XML only on generated project copy; prefer documented interchange and UXP/ExtendScript | proprietary project internals are a stable public API |
| DaVinci Resolve | `.drp`, project database, OTIO/FCPXML/AAF | export a disposable project through Resolve UI/API; inspect archive listing and documented API metadata | direct DB writes are safe |
| Blender VSE | `.blend` | inspect via Blender background `bpy` script; query sequences/strips and render settings | generic binary parsing is equivalent to Blender's data model |
| Shotcut / Kdenlive | `.mlt`, `.kdenlive` | parse XML read-only; enumerate producers, playlists, tracks, transitions, filters; test render through `melt` and reopen in app | all filters/plugins exist across versions |
| OpenShot | `.osp` | JSON schema/version, clips, layers, effects, keyframes, media references; reopen with OpenShot | unversioned project JSON is guaranteed |
| Clipchamp | WebView2/cloud project state | inspect local package/static assets and UI only; record cloud data as unavailable | local files expose full project or account data |
| After Effects | `.aepx`, `.aep` | inspect `.aepx` XML only; use ExtendScript/`aerender` for workflow | binary `.aep` is parseable without vendor support |

If a format is opaque or encrypted, record the format identification and stop at that boundary. The user can provide an exported interchange project if deeper, standards-based parsing is needed.

## 8. AntiGravity task prompt (copy the entire block)

> You are the Windows-host integration engineer for ReverseLens Phase 13 and the Video Editor Agent. Work only on the checked-out branch `feat/video-editor-deep-recovery-20261229`. Read this runbook, `desktop-runner/README.md`, `docs/phase-10/APPLICATION_TEST_MATRIX.md`, `docs/phase-10/ANTIGRAVITY_AUTONOMOUS_DESKTOP_TEST_TASK.md`, `docs/phase-12/VIDEO_EDITOR_AUDIT_AND_TOOLCHAIN.md`, and `docs/phase-12/SOURCE_RECOVERY_BENCHMARKING.md` before running anything.
>
> **Goal:** repair missing/incorrectly configured engine dependencies; execute compatible engines against all selected installed applications; collect deep static and workflow evidence; generate app-specific test scenarios; and commit sanitized, reproducible results to the existing reports/output repository. Do not claim all source code is recoverable.
>
> **Safety/handling:** use only the current interactive Windows desktop. No WSL. Do not bypass DRM/licensing/authentication/anti-tamper/security controls; do not decrypt protected files; do not access cloud accounts or collect cookies/tokens; do not use user's media/projects; do not publish vendor binaries, decompiled proprietary source, raw screenshots or full process logs. Generate test files locally and keep sensitive evidence outside Git. Vendor-managed products and logins require operator action. Do not close the user's terminal, re-authenticate unnecessarily, or use top-level `exit`, `set -e`, or other shell-terminating constructs in interactive command blocks.
>
> **Step 1 — establish baseline:** record Git branch/dirty status, OS/build, Python/Node/Java/WinGet/FFmpeg versions, installed app list and AppX list under a local report root. Run `doctor`, `validate-registry`, `source-engines` and `engines`. Save full logs locally; sanitize only the summary for Git.
>
> **Step 2 — engine readiness:** for every source engine, show expected formats, command discovery, exact tool version, license, environment/JAR path checks, timeout and fixture readiness. Repair broken adapters and PATH/JAR/env config rather than adding duplicate decompilers. Install only tools from their canonical upstream release/repository and review their license. Do not install paid tools or bypass warnings.
>
> **Step 3 — project-format specialists:** validate each parser/adapter with a generated sample or fixture. Support the safe project probes in section 7; do not invent undocumented formats. For MLT/Shotcut/Kdenlive, OpenShot JSON, Blender bpy, Premiere UXP/ExtendScript, Resolve scripting and FFmpeg/FFprobe, use documented interfaces and version-aware adapters. Add fixture tests and exact expected outputs.
>
> **Step 4 — run static pilot:** use VS Code, Android Studio, OpenShot and Filmora first; then CapCut, Shotcut, Kdenlive and Blender after the first batch is inspected. Select only compatible engines. Inventory first, source maps/archives/ASAR next, managed/bytecode decompilers next, native Ghidra/Rizin/angr/Reko last. Keep file, byte and time budgets explicit. Do not run all native decompilers over every DLL.
>
> **Step 5 — full app discovery:** use the target catalog for all 10 NLE/motion apps, 3 production companions and 4 asset apps. WinGet-enabled apps can be installed only after exact package ID/publisher verification and operator approval. Adobe, Resolve, Clipchamp and After Effects remain manual/preinstalled-only. Track pre-existing installations and uninstall nothing that existed before the run.
>
> **Step 6 — UI and web testing:** run WinCore/WinApp CLI/pywinauto for native UI and Playwright only for actual browser/WebView2 contexts. For each app read the capture's real scenario-authoring brief and build a version-specific YAML. No guessed selectors or blind coordinates. A custom-drawn timeline with no safe control interface is documented as opaque/partial, not force-clicked.
>
> **Step 7 — L3 functional workflow:** using synthetic fixtures, create project, import media, edit timeline, add a title/caption and audio operation where supported, save, close normally, reopen, export locally and verify with FFprobe. Attach evidence to each required feature. Use `--strict-l3`; an app without a scenario remains below L3.
>
> **Step 8 — verify outputs:** check every engine/input row. Exit code 0 with an empty directory is empty. JSON/strings/CFG alone is evidence-only. Count non-empty source-like files separately from archive members, resources, logs and pseudocode. Any partial input success must produce a partial aggregate quality status. Check no stale output directory was reused and scan completeness is complete or explicitly partial.
>
> **Step 9 — report:** create an application-by-application matrix showing version, install state, applicable/ready/attempted/failed/timed-out engines, source copies, package extraction, source maps, reconstructed source, evidence-only outputs, UIA coverage, L3 features, FFprobe result and limitations. Keep raw artifacts local and only publish sanitized summaries. Never say an app was fully dissected if any relevant area was not inspected.
>
> **Step 10 — tests and delivery:** run the full desktop-runner pytest suite, schema/registry checks, Playwright tests and the workflow validations. Fix regressions. Commit all implementation and docs to this feature branch, push it, and open a PR; do not merge. Record real Windows test results separately from CI/unit-test results. Provide a short gap list for blocked vendor APIs or opaque formats.

## 9. Required deliverables from the Windows run

- `environment-baseline.json` (sanitized; tool/app versions only).
- `engine-readiness.json` and `engine-readiness.md`.
- One static `source-extract` result folder per app, outside Git.
- One scenario/evidence folder per app/version.
- `engine-benchmark.json` with per-input quality outcomes, non-empty source count, evidence-only count and timings.
- `video-editor-coverage.csv` and `video-editor-coverage.md` with all requested applications and honest maturity levels.
- `project-format-probes.json` for disposable examples only.
- FFprobe export validation records and hashes of synthetic fixtures/exports.
- Sanitized findings under `Reverse-Engineering-Output-` only after review.

## 10. Merge gate

Do not merge until:
- source benchmark tests cover empty, evidence-only, partial and usable output;
- engine registry validation passes;
- all added adapters have deterministic synthetic fixture tests;
- Windows desktop automation has a real interactive run;
- each promoted app has a version-specific L3 scenario and FFprobe-verified local export;
- Playwright tests for existing browser surfaces still pass;
- raw proprietary artifacts are excluded from tracked changes;
- the PR documents any remaining vendor-managed or opaque limitations.
