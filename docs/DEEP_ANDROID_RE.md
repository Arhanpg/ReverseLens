# Deep Android game analysis pipeline

This workflow upgrades the ten-game ReverseLens batch into a repeatable, evidence-preserving process. It runs the existing static engines, retains the full source/native outputs, indexes monetization and model candidates, and provides a separate ADB session recorder for observable UI and ad lifecycle evidence.

## What this workflow does

1. Runs APKiD, Androguard, APKLeaks, APKEditor, Apktool, JADX and Hermes detection.
2. Adds native specialists Ghidra and Blutter to the default requested engine set. Compatibility routing marks them **incompatible** when the APK does not contain the required runtime (for example, Blutter requires Flutter AOT ARM64 libapp.so and libflutter.so; Ghidra requires native ELF libraries).
3. Uses larger but bounded CPU/wall-clock budgets for JADX, APKLeaks, Apktool and Ghidra.
4. Raises the normalized observation budget to 500,000 by default for this deep run. The normalizer remains explicitly truncation-aware and configurable.
5. Retains full raw engine output in each raw-output.tar.gz, including JADX Java-like output, Apktool Smali/resources, logs, and Ghidra/Blutter output. This is the source of truth; normalized observations are an index, not a replacement for raw artifacts.
6. Runs a static triage pass that creates source indexes, ad-related call-site candidates, model artifact candidates, inference-runtime references and a native-function index.
7. Produces a readiness JSON and exits nonzero when a selected engine is failed, partial, timed out or truncated. Incompatible engines are reported distinctly and do not make a batch incomplete.

JADX reconstructs Java-like source from DEX; it cannot restore the original source tree, comments, source names or build files. Ghidra produces disassembly, references and C-like decompiler pseudocode, not original C/C++ source. Blutter is only applicable to supported Flutter AOT samples.

## Run the deep static batch

The recommended execution path is the repository's android-analysis Docker profile. It contains the pinned toolchain, including JDK 25, JADX, Apktool, APKEditor, Ghidra and Blutter.

From the repository root, place authorized APK files in input/, then run:

~~~bash
REVERSE_LENS_INPUT_DIR=./input \
REVERSE_LENS_OUTPUT_DIR=./outputs-deep \
REVERSE_LENS_SCRATCH_DIR=./scratch-deep \
docker compose --profile android-analysis run --rm \
  --entrypoint python android-analysis \
  scripts/run_deep_game_analysis.py \
  --source-dir /data/input \
  --output-dir /data/output \
  --scratch-dir /data/scratch
~~~

For a ZIP containing APKs, use --archives /data/input/your-apks.zip instead of --source-dir. You can provide both sources. For a targeted rerun, add --only exact-file-name.apk (the name must match the APK filename) and optionally --force. The default is resumable: clean, full-archive outputs are reused; truncated outputs are not considered reusable and are rerun.

The driver deliberately defaults to raw-output.tar.gz retention. Do not switch to compact when you need line-by-line JADX/Smali/native analysis. Directory retention also preserves complete output but may create a very large number of files.

### Tunable resource budgets

The driver sets these defaults only when the caller has not already supplied a value:

| Setting | Deep-run default | Purpose |
|---|---:|---|
| REVERSE_LENS_MAX_OBSERVATIONS | 500000 | Normalized evidence rows per engine |
| REVERSE_LENS_JADX_THREADS | 2 | JADX parallelism |
| REVERSE_LENS_JADX_CPU_SECONDS / ...WALL_TIMEOUT_SECONDS | 7200 / 9000 | JADX resource limits |
| REVERSE_LENS_APKTOOL_CPU_SECONDS / ...WALL_TIMEOUT_SECONDS | 5400 / 7200 | Apktool resource limits |
| REVERSE_LENS_APKLEAKS_CPU_SECONDS / ...WALL_TIMEOUT_SECONDS | 3600 / 5400 | APKLeaks resource limits |
| REVERSE_LENS_GHIDRA_CPU_SECONDS / ...WALL_TIMEOUT_SECONDS | 7200 / 9000 | Ghidra resource limits |
| REVERSE_LENS_GHIDRA_ANALYSIS_TIMEOUT_SECONDS | 1200 | Ghidra per-file analysis timeout |
| REVERSE_LENS_GHIDRA_MAX_FUNCTIONS | 10000 | Function index cap per binary |
| REVERSE_LENS_GHIDRA_MAX_CALL_EDGES | 100000 | Static call-reference cap per binary |
| REVERSE_LENS_GHIDRA_DECOMPILE_FUNCTIONS | 2500 | Prioritized functions decompiled to C-like pseudocode |
| REVERSE_LENS_GHIDRA_MAX_PSEUDOCODE_CHARS | 20000 | Per-function pseudocode length cap |
| REVERSE_LENS_BLUTTER_CPU_SECONDS / ...WALL_TIMEOUT_SECONDS | 7200 / 9000 | Blutter resource limits |

Use --overwrite-env only when you intentionally want the deep-run defaults to replace pre-existing REVERSE_LENS_* values. Resource limits are ceilings, not guarantees that every tool will finish on every APK. Large games can still require additional RAM/disk or per-engine tuning.

The normalizer accepts 1,000–2,000,000 observations. Values outside this range fail immediately rather than silently falling back.

## Static triage outputs

After the batch, each app output folder receives deep-analysis/:

| File | What it contains |
|---|---|
| REPORT.md | Per-app findings and limitations |
| summary.json | Machine-readable engine/evidence status |
| java-source-index.csv | JADX Java/Kotlin package and class inventory |
| ad-callsite-candidates.csv | Static ad SDK/load/show/reward-related source and pseudocode lines |
| model-artifact-candidates.csv | Candidate local model/weight files with SHA-256 |
| model-runtime-references.csv | Runtime references found in source and printable native strings |
| native-function-index.csv | Ghidra binary, function, call-edge and decompilation counts |

The scanner can read raw archives in place and does not unpack archive paths to the filesystem. It limits per-file reads and flags files that were truncated by scanner limits. A model extension or magic header is a candidate, not proof a game uses the file. Likewise, an inference-runtime string is not proof inference was executed. A local-model conclusion needs a connected chain: model payload/hash → runtime library → model load site → feature construction → inference invocation → result consumed by gameplay. Remote config, downloaded code/models and server-side inference require runtime/network evidence.

## Capture UI placement and observed ad frequency

Static SDKs and code call sites cannot prove which screen actually displayed an ad, how often a request/impression occurred, or which mediation network won. Use a separate, authorized Android device/emulator session to record screens and lifecycle logs.

Install platform-tools on the host, enable USB debugging, connect one test device, and confirm it appears as device (not unauthorized) in adb devices. The capture script is run on the host because it needs access to that host's ADB server; it is not run inside the isolated analysis container.

~~~bash
python scripts/adb_capture_session.py \
  --package com.block.juggle \
  --output-dir outputs-runtime/Block_Blast/session-01
~~~

The script launches the package when --package is supplied, then waits for the operator to manually navigate. At each state, enter a short label such as home, gameplay, failed, rewarded_offer, rewarded_watched, store, or interstitial. Enter done to finish. Repeat the session on a clean/test account and note the country, build, device, OS, network, consent state and session conditions separately.

Outputs include:
- screenshots/ — screen image at each labeled checkpoint.
- ui-hierarchy/ — UIAutomator XML, when the screen exposes an accessibility hierarchy.
- timeline.csv / timeline.json — state, timestamp, resumed activity and screenshot/XML path.
- ad-ui-elements.csv / placement-summary.json — candidate ad/reward text, resource ID, clickable flag and UI bounds from the XML. Verify every candidate against the paired screenshot.
- ad-events.csv / ad-events.json — only ad-related lifecycle lines matched from logcat, with likely sensitive strings redacted.
- frequency-summary.json — count and inter-event intervals grouped by manually labeled state and callback type.

UI bounds are in device screen coordinates (from the UI hierarchy). Custom-rendered game surfaces may not expose meaningful accessibility nodes, so a missing XML match does not mean an ad was absent. Likewise, SDKs may emit no logcat callback, so a missing log line is not proof no ad was shown. Distinguish request, loaded, show, impression, reward_earned, and load_failed; do not treat requests/loads as impressions. Do not click live ads or buy items for this exercise. Use test accounts and obey the app/store's consent requirements.

For actual frequency estimates, collect repeated sessions and compare event counts per active minute, per completed level/match, and per state transition. The included report intentionally gives raw counts/intervals only; the analyst decides the correct denominator and cohort. Do not extrapolate one short test session into population frequency or revenue.

## How to resolve the known prior batch issues

| Prior issue | Implemented handling | What to check after your next run |
|---|---|---|
| JADX reached CPU limit or returned tool errors | Longer bounded CPU/wall budgets; full raw Java-like output retained in archive mode | engines/jadx/engine-result.json, logs/, and raw/decompiled/ inside archive |
| Apktool normalized at 100,000 rows | Configurable normalizer; deep driver sets 500,000; resume logic reruns truncated normalization | normalization.truncated must be false, or increase the budget and rerun |
| APKLeaks CPU limit on one app | Higher bounded budget and preserved logs/raw output | engine-result.json exit/termination and raw/apkleaks/results.json |
| Ghidra was not selected | Included in deep driver's default engine set; compatibility checked per APK | Ghidra result for apps with native ELF libraries; other apps may be incompatible |
| Blutter was not selected | Included in deep driver's default engine set; strict Flutter ARM64 compatibility gate | Only a valid Flutter AOT APK should run Blutter; others should be incompatible |
| Source/native trees were pruned under compact retention | Driver forces complete raw archive retention | Confirm raw-output.tar.gz exists and its index in raw-output-index.json |
| Every run manifest was marked incomplete | Manifest readiness distinguishes succeeded, incompatible, partial, failure and truncation | deep-batch-readiness.json; only selected engines that succeeded or were inapplicable count clean |
| Runtime ad placement/frequency unknown | Added manual ADB screen/UI/logcat capture | Correlate screenshots, view bounds, app state and SDK callbacks |
| Local model identity unknown | Added file-signature/name scan plus Java/native inference-runtime reference scan | Inspect candidates, decompile load/use paths, then validate local inference at runtime |

## Evidence and reproducibility rules

- Preserve the exact APK SHA-256, package/version, run ID, engine versions, environment limits and raw artifact hashes.
- Static code/call references are not proof the code path ran.
- Packaged mediation SDKs are not proof an impression occurred or that each adapter is active.
- A rewarded callback is not necessarily a billable impression; distinguish callback types.
- A UI text/resource match is a candidate until visually verified.
- A native function name or binary string is not proof of its runtime role.
- Never commit account IDs, advertising IDs, auth tokens, API keys, raw traffic with personal data, or test-account credentials.
- The tools do not attempt to defeat certificate pinning, bypass app permissions/consent, click ads, make purchases, or evade access controls.

## Known limitations

The workflow is designed to minimize known truncation and orchestration problems, not to guarantee zero tool failures. JADX and Ghidra can still fail on obfuscation, unusual bytecode, resource constraints or unsupported binary formats. APKs can contain downloaded logic/assets not present in the package. Android runtime access and UIAutomator coverage depend on the device, OS, app state and account. A tool result with partial, timed_out, failed or truncated=true must be treated as incomplete and rerun/inspected before drawing conclusions.
