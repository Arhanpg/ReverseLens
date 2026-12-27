# Phase 11 — Application Source Inventory and Code Recovery

## Goal

Give ReverseLens a code-oriented view of installed desktop applications, similar to browsing Java/Kotlin source recovered from an APK. This is separate from UI automation and loaded-module telemetry.

## Execution

    py -m pip install -e ".\desktop-runner[test]"
    py -m reverselens_desktop source-engines
    py -m reverselens_desktop source-extract --path "C:\Program Files\Vendor\App" --out "D:\ReverseLens\Vendor-App"

For native pseudocode and binary triage:

    py -m reverselens_desktop source-extract --path "C:\Program Files\Vendor\App" --out "D:\ReverseLens\Vendor-App" --native --analysis

The output path must be outside the application directory. The target is not launched or modified. Symlinks are skipped, archive paths validated, archive member count and expanded bytes bounded, and subprocesses use argument arrays with shell=False and timeouts.

## Output layout

    ReverseLens-App/
      manifest.json
      file-inventory.json
      source-recovery.md
      source-browser.html
      source-recovery.code-workspace
      recovered/source-files/       exact source files shipped with the app
      extracted/                    safe ZIP-compatible package contents
      decompiled/
        ilspy/                      reconstructed C#
        jadx/                       reconstructed Android Java
        vineflower/                 reconstructed Java
        cfr/                        alternate reconstructed Java
        pycdc/                      reconstructed Python from pyc
        ghidra/                     native pseudocode
        rizin/                      native pseudocode
      asar/                         Electron package files
      decompiled/additional/
        apktool/                    Android resources and Smali
        procyon/                    alternate Java reconstruction
        pylingual/                  alternate Python reconstruction
        pyinstxtractor-ng/          PyInstaller payloads and bytecode
        angr/                       native CFG / bounded pseudocode
        reko/                       native C-like reconstruction
      analysis/                     DIE/FLOSS/capa reports
      engine-benchmark.json         runtime / output coverage metrics

## Engine selection

| Runtime/package | Engine | Phase status | Output |
|---|---|---|---|
| .NET CLR assemblies | ILSpyCmd | Integrated optional | Reconstructed C# |
| Android DEX/APK/AAB | JADX | Integrated optional | Reconstructed Java-like code |
| JVM class/JAR | Vineflower | Integrated optional | Reconstructed Java |
| JVM class/JAR | CFR | Integrated optional | Alternate reconstructed Java |
| Python pyc | pycdc | Integrated optional | Reconstructed Python |
| Electron ASAR | @electron/asar | Integrated optional | Original packaged JS/HTML/assets |
| Native PE/ELF/Mach-O | Ghidra Headless | Integrated opt-in | Disassembly and pseudocode |
| Native PE/ELF/Mach-O | Rizin + rz-ghidra | Integrated opt-in | Best-effort function pseudocode |
| Binary triage | Detect It Easy | Integrated optional | Compiler/packer/format hints |
| Binary triage | FLOSS | Integrated optional | Static and obfuscated strings |
| Binary triage | capa | Integrated optional | Rule-based capability hypotheses |

The full machine-readable registry is desktop-runner/config/source_engines.yaml. Six additional optional adapters are active: Apktool, Procyon, PyLingual, pyinstxtractor-ng, angr and Reko. RetDec remains candidate-only because its upstream repository reports limited-maintenance mode. Recaf and Binary Ninja are also catalogue candidates, not executable adapters.

## Exact source vs reconstructed source

- recovered/source-files contains exact text source files found inside the application package; SHA-256 hashes are recorded.
- JavaScript source-map JSON files are copied and parsed. When sourcesContent contains embedded code, ReverseLens writes each embedded source file under recovered/source-maps/ while sanitizing every path component and enforcing an overall extraction-size limit.
- ZIP-compatible packages (JAR, APK, AAB, WAR, EAR, AAR, MSIX, etc.) are extracted with traversal and symlink protections.
- ILSpy/JADX/Vineflower/CFR/pycdc reconstruct code from compiled artifacts. Original comments, variable names, project files, formatting and intent cannot be guaranteed.
- Ghidra/Rizin pseudocode is an interpretation of native machine code, not original C/C++/Rust/Go code.
- Protected, packed, encrypted, obfuscated, stripped, AOT-compiled or inaccessible components may remain unrecoverable.

## Setup

    .\scripts\setup-source-recovery.ps1 -InstallILSpy -InstallElectronAsar

Install optional tools from their official project releases. Java decompilers require Java and locally supplied JAR paths:

    $env:REVERSE_LENS_VINEFLOWER_JAR = "C:\Tools\vineflower.jar"
    $env:REVERSE_LENS_CFR_JAR = "C:\Tools\cfr.jar"
    $env:GHIDRA_HOME = "C:\Tools\ghidra"

Install Rizin with rz-ghidra for native pseudocode. pycdc, JADX and binary-triage tools are discovered from PATH.

## Verification

Tests create synthetic source files and a JAR containing a traversal attempt. They verify source copy, output manifests/browser, safe extraction and output-root restrictions. Additional tests cover APK/DEX, JAR/CLASS, .NET, Python `.pyc`, PyInstaller chaining, Electron ASAR, PE/ELF/Mach-O and extensionless native binaries, primary executable prioritization, timeout/empty/stale output handling, missing JARs/invalid env vars, and `source-batch` multi-app discovery and failure isolation. CI test success does not assert that a specific proprietary application can be decompiled. Real application results are reported per engine with `unavailable`, `not_applicable`, `empty`, `failed`, `timed_out`, `partial` or `succeeded` statuses.

## Adapter hardening (Phase 12 audit)

- Windows `.bat`/`.cmd` wrappers (`jadx.bat`, `asar.cmd`, `apktool.bat`, `analyzeHeadless.bat`) are explicitly executed via `cmd.exe /d /s /c` with `shell=False` in both `source_recovery.py` and `source_recovery_addons.py`.
- Per-invocation stdout/stderr logs are saved under `decompiled/_logs/<engine>/`.
- `pycdc` no longer emits empty 0-byte `.py` files on failure.
- Native binary selection (`prioritize_native_binaries`) prioritizes primary app executables matching `desktop_targets.yaml` and skips uninstallers (`unins*`, `vc_redist*`) when real executables exist.
- `pyinstxtractor-ng` prioritizes executables containing the PyInstaller `MEI` cookie.
- `check_source_engines()` is shared between `source-engines` and `source-batch` and flags missing JAR files and invalid `GHIDRA_HOME` paths explicitly.
- Reconstructed source counts exclude raw extracted archive copies and `_logs/`.
- `source-browser.html` links `recovered/`, `decompiled/`, `extracted/`, and `analysis/` (including `source-maps/`).

## Phase 12 — six additional engines and benchmarking

The following six optional engines are invoked by the source-recovery orchestrator when their dependencies are present:

| Engine | Input class | Capability |
|---|---|---|
| Apktool | Android APK | Resource tables, binary XML, manifest and Smali output; complements JADX |
| Procyon | Java class/JAR | Alternative JVM Java decompiler, independent of Vineflower and CFR |
| PyLingual | CPython bytecode | Alternative Python source reconstruction |
| pyinstxtractor-ng | PyInstaller PE/ELF | Extracts bundled Python bytecode and resources; extracted bytecode is then sent to pycdc and PyLingual where available |
| angr | Native PE/ELF/Mach-O | CFG recovery, function inventory and bounded decompiler pseudocode |
| Reko | Native executable formats | Independent multi-architecture disassembly/decompilation pipeline |

The tool registry includes repository URLs, licenses, required commands/environment and explicit limitations. These tools are optional and are not bundled into ReverseLens. Upstream licenses differ: Apktool and Procyon Apache-2.0, angr BSD-2-Clause, PyLingual and pyinstxtractor-ng GPL-3.0, and Reko GPL-2.0. Review each project's current license and dependency notices before distributing binaries or incorporating code.

### Install / configure optional tools

- Apktool: install Java and the official Apktool CLI wrapper/JAR; ensure apktool is on PATH.
- Procyon: download the upstream decompiler JAR and set REVERSE_LENS_PROCYON_JAR.
- PyLingual: clone its upstream repository, then run uv tool install ./pylingual. Its local CLI accepts .pyc files and writes output with --out-dir; the local pipeline may differ in control-flow quality from the hosted service.
- pyinstxtractor-ng: install its Windows/Linux release executable and put pyinstxtractor-ng on PATH. ReverseLens stages a copy of the input executable before extraction to keep the installed application untouched.
- angr: install the optional Python dependency in an isolated environment with py -m pip install -e ".\desktop-runner[native-analysis]". It is heavyweight and is not a required desktop-runner dependency.
- Reko: install the upstream command-line package/MSI and put the reko command on PATH.

Verify availability:

    py -m reverselens_desktop source-engines

### Benchmark runs

Run against a local application directory, package or executable:

    py -m reverselens_desktop source-benchmark --path "C:\Program Files\Vendor\App" --out "D:\ReverseLens\App-Benchmark"

Include native engines and supporting binary triage:

    py -m reverselens_desktop source-benchmark --path "C:\Program Files\Vendor\App" --out "D:\ReverseLens\App-Benchmark" --native --analysis

When original source is available (for example, a vendor-provided sample corpus you are licensed to use), supply it as a ground-truth directory:

    py -m reverselens-desktop source-benchmark --path "D:\ReverseLens\Fixtures\sample.exe" --out "D:\ReverseLens\Sample-Benchmark" --native --ground-truth "D:\ReverseLens\Fixtures\original-source"

The benchmark writes engine-benchmark.json and engine-benchmark.md. It reports per-engine status, measured wall-clock time where available, input count, generated source file count and bytes. When ground truth is supplied, it computes token-multiset precision, recall and F1 for matching file extensions. The token score is a lexical similarity proxy, not semantic correctness, compile success or proof that recovered code is identical.

For defensible comparisons, use the same input corpus, tool releases, configuration, hardware, power mode and timeouts. Compare only engines that support the same input format. The six engines cover different formats, so one aggregate ranking across all applications would be misleading.

### RetDec decision

RetDec is documented as a native decompiler and remains listed as a candidate, but it is not part of the six integrations. Its upstream repository explicitly says development is in limited-maintenance mode. Re-evaluate it only if a maintained release/toolchain becomes available and an acceptance benchmark demonstrates a benefit over Ghidra and Reko.

