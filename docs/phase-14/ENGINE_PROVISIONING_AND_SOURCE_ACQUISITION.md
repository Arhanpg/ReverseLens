# Phase 14 — Engine Provisioning and Source Acquisition Strategy

**Baseline:** ReverseLens `main` at `1c095b53178c0dfea24aaa37552fa352d27a7f28`; Windows Phase 13 run ID `phase13-20261229-rerun-1c095b5`.

## 1. Verified diagnosis

The Phase 13 all-installed command completed as a process, but it did not perform source decompilation:

- 25 catalog targets requested; 8 discovered, 17 skipped, 0 process failures.
- Only `source-inventory` and `electron-asar` were ready.
- 19 optional/candidate engines were not ready.
- 0 applications reported decompiler-reconstructed source.
- Seven discovered apps were blocked by missing compatible tools; VS Code was correctly labelled `package_extracted`; Android Studio had a partial archive scan.
- The host baseline recorded Java 8 and .NET runtime only (no SDK).
- A separate Blender 5.3.0 headless `bpy` VSE workflow passed, including fresh-process reopen, local export and FFprobe. GUI/Appium L3 remains 0/25.

Do not repeat `source-batch --all-installed` unchanged. It will repeat inventory and skip the unavailable engines again.

## 2. Keep output categories separate

1. **Shipped text/source:** files already present in the install. Inventory can copy these with provenance and hashes.
2. **Source-map materialization:** source text embedded in JavaScript source maps.
3. **Package/archive extraction:** ASAR/JAR/ZIP members, assets, resources, manifests and packaged JS.
4. **Bytecode:** `.class`, `.pyc`, DEX; requires a compatible decompiler.
5. **Native machine code:** PE/DLL/ELF; Ghidra/Rizin/angr/Reko produce analysis and pseudocode, not the original C/C++/Rust/Go source.

Phase 13 examples:
- **VS Code 1.151.1:** 5,092 shipped text/source candidates copied of 5,622 detected; 910 source-map files copied and 624 embedded source files materialized; 10,226 non-empty ASAR files extracted, 4,184 source-like. Corrected decompiler reconstruction count is 0. ASAR/source-map files are not decompiler output.
- **Android Studio:** 637 shipped source candidates copied; 12,589 JAR members extracted from only 40/923 JARs; 12,349 JVM `.class` inputs detected. No Vineflower/CFR/Procyon ran.
- **OpenShot:** 426 shipped source candidates; 3,827 `.pyc` detected; 0 reconstructed.
- **CapCut:** 1,509 shipped source candidates; 155 `.pyc`; 372 native binaries; 0 reconstructed.
- **Blender:** 4,449 shipped source candidates; 155 native binaries; 0 decompiler-reconstructed (separate headless VSE proof passed).
- **Shotcut:** 1,071 shipped source candidates; 537 native binaries; 0 reconstructed.
- **Filmora:** 0 shipped source candidates; 736 native binaries; 0 reconstructed.
- **Clipchamp:** 0 shipped source candidates; 15 native binaries; 0 reconstructed.

The earlier pilot briefly labelled 4,184 VS Code ASAR source-like files as reconstruction output. The corrected full sweep deliberately removed this misclassification. The corrected metrics are authoritative.

## 3. Obtain official source for open-source projects first

Reverse-engineering installed binaries is the wrong first choice when the complete upstream source is public. Obtain source at the exact installed release tag (or clearly record a version mismatch):

| Product/component | Official source acquisition focus |
|---|---|
| Blender 5.3.0 | VSE, sequencer, Python API and render pipeline |
| OpenShot 4.3.0 | Python UI, timeline model, libopenshot integration |
| Shotcut 26.11.15 | Qt/QML UI, MLT integration, filters and export |
| Kdenlive | MLT project, effects, timeline and render integration |
| VS Code 1.151.1 | workbench, editor, extension host and webview |
| FFmpeg / MLT | media demux/mux, filters, timeline/render pipeline |
| OpenTimelineIO | timeline model and adapters |
| OBS, Audacity, VLC | capture, audio editing and playback integration |
| GIMP, Krita, Inkscape | asset creation and interchange workflows |

For every upstream checkout record canonical URL, version/tag, exact commit SHA, license, submodules and build prerequisites. A source clone is **upstream source acquisition**, not code recovered from the installed binary. Do not silently claim an exact version match. Follow license and attribution requirements; do not republish third-party source into the output repo unless its license permits it.

Commercial apps such as Filmora, CapCut, Premiere, Resolve, After Effects and Clipchamp may not expose their original application source. Use documented SDKs, scripting APIs, project formats and observable workflow behavior. Do not promise original source recovery from stripped native binaries.

## 4. Provision engines by input family

### A. JVM / Java — first priority
- Install a supported JDK; Phase 13 had Java 8, so check the current decompiler runtime requirements.
- Obtain official Vineflower, CFR and Procyon JAR releases.
- Set `REVERSE_LENS_VINEFLOWER_JAR`, `REVERSE_LENS_CFR_JAR` and `REVERSE_LENS_PROCYON_JAR` to real paths.
- Test a known `.class`/JAR fixture before the Android Studio pilot.
- Inventory the 923 JARs and prioritize application-owned components over runtime/third-party libraries. Report selected and omitted JARs.

### B. Python bytecode / PyInstaller
- Install/build pycdc from upstream.
- Install PyLingual in its isolated documented environment using the explicit `-InstallPyLingual` setup option; check bytecode version support, models and GPL-3.0 obligations.
- Install pyinstxtractor-ng only when a PyInstaller bundle is identified.
- Inspect each `.pyc` magic/version before selecting an engine. Validate emitted Python with parse/compile checks.

### C. .NET
- Install an official .NET SDK, not runtime-only, only if CLR assemblies are detected.
- Run `scripts/setup-source-recovery.ps1 -InstallILSpy`; verify `dotnet --list-sdks` and `ilspycmd --version`.
- Do not run ILSpy against every PE/DLL; verify CLR metadata first.

### D. Android packages
- Install official JADX and Apktool only for a real APK/DEX/AAB/APKS/APKM/XAPK/AAR.
- JADX reconstructs Java-like DEX source; Apktool focuses on resources, binary XML and Smali.
- Do not use JADX as a substitute for Vineflower/CFR/Procyon on JVM JARs. Android Studio is an IDE, not an APK.

### E. Native analysis — last
- Install Ghidra with a compatible JDK; set `GHIDRA_HOME` and verify `analyzeHeadless`.
- Install Rizin plus its matching rz-ghidra plugin; install angr in an isolated environment; install Reko CLI.
- Add DIE/FLOSS/capa for triage only.
- Keep native analysis bounded to 12 selected primary binaries per engine initially. Do not run all engines on every helper DLL.
- Label all native output as pseudocode/analysis, never original source.

For all engines: install only from canonical upstream releases, verify versions and checksums/signatures where provided, record licenses, configure expected PATH/JAR/module variables, and test synthetic fixtures. An installer exit code is not readiness.

## 5. Clean checkout and staged execution

The old checkout `F:\Reverse Engineering\ReverseLens` on `feat/games-batch-outputs` was dirty and deliberately left untouched. Do not reset, clean, overwrite or switch it. Use a new clone:

```powershell
$work = "F:\Reverse Engineering\ReverseLens-Phase14"
git clone https://github.com/Arhanpg/ReverseLens.git $work
Set-Location $work
git switch main
git pull --ff-only origin main
git switch -c phase14/engine-provisioning-20261229

py --version
java -version
dotnet --list-sdks
node --version
winget --version
py -m pip install -e ".\desktop-runner[test]"
py -m reverselens_desktop doctor
py -m reverselens_desktop validate-registry
py -m reverselens_desktop source-engines
```

Use the existing setup helper only for its supported explicit options:

```powershell
.\scripts\setup-source-recovery.ps1 -InstallILSpy -InstallElectronAsar -InstallPyLingual
py -m reverselens_desktop source-engines
```

This helper does not install every optional engine. Vineflower/CFR/Procyon, JADX/Apktool, pycdc, Ghidra/Rizin/angr/Reko and triage tools still require explicit official installation and configuration.

Run in order: JVM fixture and targeted JAR pilot; Python bytecode fixture and OpenShot/CapCut pilot; ILSpy only for CLR inputs; JADX/Apktool only for actual Android package inputs; then bounded native analysis. Use fresh output directories outside the application and repository. Do not rerun the entire catalog until selected engines show ready and their fixtures produce non-empty expected outputs.

## 6. AntiGravity task prompt

> You are the Windows-host ReverseLens Phase 14 integration engineer. Baseline: ReverseLens `main @ 1c095b53178c0dfea24aaa37552fa352d27a7f28`; sanitized output repo `main @ c120245d4a65dd00009f9e349da8966fc64f11c77bcab744d0716390b6781519`. Read this document and the Phase 13 reports first.
>
> **Do not repeat the previous all-installed scan unchanged.** Only source-inventory and electron-asar were ready; 19 optional engines were not ready; no decompiler inputs were attempted. This was an engine readiness failure, not a GitHub upload failure.
>
> Protect the dirty checkout at `F:\Reverse Engineering\ReverseLens` on `feat/games-batch-outputs`. Work only in a new clean clone at `F:\Reverse Engineering\ReverseLens-Phase14`. Never reset or clean the old checkout.
>
> 1. Record host/OS, Git branch, commit, dirty state, Java/.NET/Python/Node/WinGet versions and a baseline of installed applications. Run doctor, registry validation and source-engine readiness.
> 2. Obtain official source for Blender 5.3.0, OpenShot 4.3.0, Shotcut 26.11.15, VS Code 1.151.1, FFmpeg, MLT and OTIO from canonical upstream repositories at exact release tags. Record source URL, tag, commit SHA, license, submodules and exact-match status. Do not label this as decompilation.
> 3. Provision JVM tools first: supported JDK, Vineflower, CFR and Procyon; set all three ReverseLens JAR variables; pass a synthetic JVM fixture and decompile a small prioritized set of Android Studio JARs.
> 4. Provision Python tools next: pycdc and PyLingual in an isolated environment; use pyinstxtractor-ng only for identified PyInstaller binaries; check each `.pyc` magic/version and validate non-empty Python output.
> 5. Install .NET SDK + ILSpy only if CLR assemblies are present. Install JADX/Apktool only for actual APK/DEX/AAB packages, not generic JARs.
> 6. Finally install Ghidra, Rizin + rz-ghidra, angr and Reko, plus DIE/FLOSS/capa for triage. Test a native fixture. Analyze only a bounded list of primary app binaries; default 12 per engine.
> 7. Fix adapter, PATH/JAR/env and report issues. An engine is ready only when ReverseLens detects the actual executable/version or configured JAR/module and a synthetic fixture returns non-empty expected artifacts. Never equate installer success with engine readiness.
> 8. Target actual app inputs by type: Android Studio application-owned JVM JARs; OpenShot/CapCut compatible Python bytecode; confirmed CLR assemblies; an actual APK/DEX/AAB; selected native executables. Inventory all 923 Android Studio JARs and prioritize application-owned JARs; preserve selected/omitted counts and scan limits.
> 9. Keep original source, source maps, package contents, decompiled bytecode source, native pseudocode, resources and logs in separate output classes. Verify parse/compile where practical. Report detected/attempted/omitted/failed/timed-out inputs per engine. Native pseudocode is never original source.
> 10. Raw source, proprietary decompiler output, binaries, user media, screenshots and full local logs stay outside Git. Commit code, tests, upstream references/licenses and sanitized reports only. Push to this feature branch and open a PR; do not merge. Preserve the old dirty checkout and do not re-authenticate unnecessarily.
>
> Stop instead of repeating a scan if an engine remains unavailable. Final report must prove fixture readiness and real per-input output, list engine versions/licenses, report source counts by category and explain every omission/failure.

## 7. Completion gate

Do not call Phase 14 complete until each enabled engine has a passing synthetic fixture, readiness output agrees with installed tools, selected real inputs produce non-empty expected output, omitted/partial inputs are explicit, source provenance/licenses are recorded, tests pass, and a PR is open with only sanitized evidence.
