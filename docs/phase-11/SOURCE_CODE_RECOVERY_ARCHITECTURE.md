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
      analysis/                     DIE/FLOSS/capa reports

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

The full machine-readable registry is desktop-runner/config/source_engines.yaml. Candidate-only projects include Apktool, pyinstxtractor, PyLingual, Recaf, Binary Ninja and Reko; they are not invoked by the current orchestrator.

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

Tests create synthetic source files and a JAR containing a traversal attempt. They verify source copy, output manifests/browser, safe extraction and output-root restrictions. CI test success does not assert that a specific proprietary application can be decompiled. Real application results are reported per engine with unavailable, not_applicable, partial or succeeded statuses.
