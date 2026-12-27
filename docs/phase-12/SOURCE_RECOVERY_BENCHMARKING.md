# Phase 12 — Additional Source-Recovery Engines and Benchmarking

## Objective

Extend the Phase 11 inventory/decompiler pipeline with six maintained or actively used open-source tools, and introduce reproducible run-level benchmarking. All engines are optional local adapters; none is downloaded or bundled automatically.

## Six additional engine integrations

| Engine | Upstream repository | Format | Role |
|---|---|---|---|
| Apktool | https://github.com/iBotPeaches/Apktool | Android APK | Decodes resources, binary XML, manifest and Smali |
| Procyon | https://github.com/mstrobel/procyon | JVM .class/JAR | Alternative Java decompiler |
| PyLingual | https://github.com/syssec-utd/pylingual | CPython .pyc | Alternative Python bytecode decompiler |
| pyinstxtractor-ng | https://github.com/pyinstxtractor/pyinstxtractor-ng | PyInstaller PE/ELF | Extracts packaged bytecode and assets |
| angr | https://github.com/angr/angr | Native PE/ELF/Mach-O | CFG recovery, function analysis and bounded pseudocode |
| Reko | https://github.com/uxmal/reko | Native executable formats | Independent multi-architecture decompiler |

The registry is desktop-runner/config/source_engines.yaml. It contains each tool's status, repository, license, commands, required environment variables, supported inputs, purpose and limitations.

### Why the tools are complementary

- Apktool is not a second JADX. Apktool reconstructs the resource/project layout, binary XML and Smali. JADX primarily presents DEX bytecode as Java-like output.
- Procyon adds a third independent JVM decompiler alongside Vineflower and CFR.
- PyLingual adds a separate Python bytecode translation pipeline alongside pycdc.
- pyinstxtractor-ng extracts the archive embedded in PyInstaller executables. ReverseLens copies the input executable to a disposable staging directory before running it, so the installed target is not changed. Extracted .pyc files are then passed to pycdc and PyLingual where those tools are installed.
- angr adds control-flow/function analysis and bounded decompiler pseudocode as an analysis framework, not a universal native source recovery engine.
- Reko adds an independent native decompiler and architecture/format implementation alongside Ghidra and Rizin.

## Tool setup

### Apktool

Install Java and the official Apktool CLI wrapper/JAR. Put the apktool command on PATH. The setup script checks availability but does not silently fetch or install it.

### Procyon

Download the upstream Procyon decompiler JAR and set:

    $env:REVERSE_LENS_PROCYON_JAR = "C:\Tools\procyon-decompiler.jar"

Java must be on PATH.

### PyLingual

Clone the upstream repository and install with uv:

    git clone https://github.com/syssec-utd/pylingual
    uv tool install .\pylingual

Or run scripts/setup-source-recovery.ps1 -InstallPyLingual. Its local CLI uses --out-dir and accepts .pyc inputs. Upstream documents support for released CPython bytecode versions starting at 3.6; its own README notes that local execution can have control-flow accuracy regressions relative to its hosted service. The setup may download or prepare model/runtime assets as part of the upstream tool's own installation/runtime.

### pyinstxtractor-ng

Install the official Windows or Linux release and put pyinstxtractor-ng on PATH. The adapter copies the target executable to a disposable output staging directory before running the extractor because the upstream CLI writes an adjacent extracted folder.

### angr

angr is a substantial dependency. Install it in a dedicated Python environment:

    py -m pip install -e ".\desktop-runner[native-analysis]"

The adapter runs analysis in a child Python process with a per-binary timeout, limits the function inventory and caps pseudocode exports. It does not execute the target binary.

### Reko

Install the upstream Windows package/CLI and put reko on PATH. The adapter invokes the CLI in a dedicated output directory and records emitted C/header files and its text transcript.

### RetDec

RetDec is recorded as a candidate, not integrated. The upstream repository explicitly reports limited-maintenance mode. It is not one of the six active integrations and is not included in automatic runs unless future benchmark evidence and a maintained release justify it.

## Commands

Check tool readiness:

    py -m reverselens_desktop source-engines

Run sequential multi-app discovery and benchmarking after the optional tools have been installed:


    py -m reverselens_desktop source-batch --all-installed --out "D:\ReverseLens-Reports\source-recovery-batch" --native --analysis --preinstalled-only

Override or supply explicit paths via `--path-map map.json` (JSON object mapping `application_id` to path or `{"path": "...", "version": "..."}`). Discovery uses `--path-map`, Windows Uninstall Registry keys, and Start Menu `.lnk` targets — paths are never guessed, and apps are never installed, uninstalled, launched, or modified. Each discovered app invokes `run_source_benchmark` once (no duplicate `source-extract` pass).

See [`VIDEO_EDITOR_AUDIT_AND_TOOLCHAIN.md`](VIDEO_EDITOR_AUDIT_AND_TOOLCHAIN.md) for the 17-application Video Editor Agent audit matrix and toolchain comparison study.

Run extraction and recovery:

    py -m reverselens_desktop source-extract --path "C:\Program Files\Vendor\App" --out "D:\ReverseLens\App"

Include native engines and binary triage:

    py -m reverselens_desktop source-extract --path "C:\Program Files\Vendor\App" --out "D:\ReverseLens\App" --native --analysis

## Benchmark design

Run a source-recovery benchmark:

    py -m reverselens_desktop source-benchmark --path "C:\Program Files\Vendor\App" --out "D:\ReverseLens\App-Benchmark"

Include native engines:

    py -m reverselens_desktop source-benchmark --path "C:\Program Files\Vendor\App" --out "D:\ReverseLens\App-Benchmark" --native --analysis

When a licensed original-source tree is available, pass it as ground truth:

    py -m reverselens_desktop source-benchmark --path "D:\Fixtures\sample.exe" --out "D:\ReverseLens\Sample-Benchmark" --native --ground-truth "D:\Fixtures\original-source"

Artifacts:

- engine-benchmark.json — machine-readable results, including source commit/branch/dirty-tree provenance.
- engine-benchmark.md — concise engine comparison table.
- source-recovery/ — normal source-recovery output and tool-specific logs.

Metrics include:
- per-engine status and supported input count;
- elapsed wall-clock time when the adapter measured it;
- source files emitted and source bytes;
- all extracted/produced files and bytes where exposed by the adapter;
- optional token-multiset precision, recall and F1 against matching source extensions in the ground-truth directory.

The token score is a lexical similarity proxy. It is not semantic equivalence, compile success, runtime equivalence or proof that original source has been recovered. When no ground truth is supplied, the benchmark explicitly marks similarity as not measured. For engines without individual timing telemetry, it reports time as unavailable rather than fabricating zero.

For defensible comparisons, use the same corpus, tool releases, tool settings, machine, power mode and timeouts. Compare engines only on inputs they both support. Do not rank Apktool, Procyon and angr together as if they perform the same task: they target different formats and provide different classes of output.

## Validation

New tests verify:
- the six integrations are present and marked integrated_optional;
- unavailable optional tools return an unavailable state instead of raising;
- PyInstaller extraction is wired to subsequent Python decompilers;
- token similarity handles whitespace differences;
- unmeasured timing and absent ground truth are reported honestly.

The CI suite uses synthetic fixtures and does not install every third-party engine. Real vendor application decompilation remains an environment-dependent acceptance test.

## Reading results and deciding what to test next

A batch may legitimately report `source_recovery_status=succeeded` while `reconstructed_source_files=0`. That means inventory or package extraction succeeded; it does **not** mean a decompiler reconstructed code.

Use the following explicit report fields:

- `reconstruction_status`: `blocked_missing_dependencies`, `no_compatible_inputs`, `not_requested`, `not_run`, `attempted_no_output`, `output_generated`, or `partial_output`.
- `reconstruction.engines_applicable`, `engines_ready`, `engines_unavailable`, `engines_not_requested`, `engines_attempted`, `engines_failed`, and `engines_timed_out`.
- `scan_completeness.status`: `complete` or `partial`, with the limit markers and archive truncation count.
- `archive_files_extracted` and `archive_bytes_extracted` describe package extraction, not reconstructed source.

ZIP/JAR members are inventoried after extraction and routed to compatible engines. Extracted members consume the same aggregate file and uncompressed-byte budgets as the original application scan. The scan explicitly opts into reading the extracted report subtree; the ordinary application scan still excludes generated report content.

### Recommended staged pilot

Do not add more applications or decompiler integrations merely to increase the number of benchmark rows. First configure the existing tools and run a small set of applications with distinct, useful format coverage:

1. **Visual Studio Code:** test Electron ASAR extraction when an `app.asar` package is actually discovered.
2. **Android Studio:** test Vineflower, CFR and Procyon against JVM JAR/class inputs. Use JADX and Apktool only on a separately supplied, authorized APK/AAB/DEX; Android Studio itself is not an Android app package.
3. **OpenShot:** test compatible Python bytecode and native binaries after the extracted-archive routing fix.
4. **Filmora or CapCut:** test native analysis/decompilation with Ghidra, Rizin, angr or Reko and the separate DIE/FLOSS/capa triage tools.
5. **Blender:** add as a follow-on native/Python target if the first four do not exercise a needed package family.

Only introduce another application after the pilot demonstrates a missing runtime, package format or workflow. Only introduce another engine after an actual compatible input shows that the installed integrations cannot recover the required evidence.

For every pilot, verify the tool version, real input count, process exit code, logs, non-empty output, syntactic/readability checks and—where you own the source—ground-truth comparison. Compare only engines within the same format family. Exact shipped source, reconstructed source and native pseudocode must remain separate evidence categories.

The all-applications scan should be run after the pilot confirms the tools are ready; use a fresh output directory and increase scan limits only where the report explicitly says coverage was truncated.

