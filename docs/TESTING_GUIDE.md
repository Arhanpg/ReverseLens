# ReverseLens — Testing Guide

**Scope:** authorized Android, web and Windows desktop reverse-engineering, static/dynamic tool adapters, benchmark evidence, architecture explorer, dossier and release readiness.

## 1. Per-phase gate and evidence model

Every phase in DEVELOPMENT_PLAN.md must start with test-case design and finish with phase-specific execution, regression and review. Use exact target identity, file hashes and authorization. Keep fixture-only CI distinct from maintainer acceptance on a real authorized artifact. A schema test does not prove a tool ran; a successful engine exit does not prove its observations are accurate.

Each case records ID, target/build hash, authorization/scope, requirement/risk, engine/version, preconditions, fixture, steps, expected and prohibited outcomes, raw/normalized evidence paths, hashes, status, environment, exit code, warnings, cleanup and replay.

## 2. Core test matrix

### Intake and archive safety
- Valid APK, AAB, APKS, split APK set, web bundle and Windows executable/DLL fixtures.
- Wrong extension/header, truncated archive, corrupt manifest, duplicate paths, case-sensitive collisions, symlink, traversal, nested archive, zip bomb, extreme count/ratio/size, encrypted member and unsupported format.
- Missing/expired/wrong target authorization, package/build identity mismatch, changed input during run and reused artifact ID.
- Verify immutable source hashes, bounded extraction, per-run snapshot, no path escape and no private fixture tracked in Git.

### Engine routing and tool correctness
- Compatible/incompatible/unknown runtime, engine missing, dependency unavailable, timeout, crash, killed process, partial output, empty output, malformed output and tool-version drift.
- APKiD false signature, JADX decompiler partiality, Apktool resource/Smali limits, Ghidra native symbol gaps, Flutter/Hermes incompatibility, optional MobSF/Blutter unavailable.
- Check selection rationale, applicability, stdout/stderr, exit code, output count/bytes, limits, truncation and exact status. not_selected, incompatible, partial, failed and succeeded must never collapse into one status.

### Static and runtime evidence
- Manifest permission vs actual runtime request; SDK present but never initialized; string present but no call site; model file exists but isn't loaded; native method declaration but no invocation; screenshot without navigation trace.
- Cross-reference resource→symbol→call site; dead code vs reachable path; obfuscation; JNI; dynamic loading; remote config; version changes; duplicate symbols.
- Authorized test build: first-run, permissions, offline, background/foreground, crash/retry, network response and sandbox ad/billing states. No bypass of auth, pinning, paywall or production controls.
- Assert a finding is only as strong as its evidence; static code never proves that a runtime UI/transaction occurred.

### Benchmark validity and fairness
- Exact compatible engine × target × repeated run matrix; cold and warm caches; CPU/RAM/disk/timeout limits; same hardware/environment where comparisons are claimed.
- Ground truth: correct labels, known source builds and independently reviewed findings. Test zero/unknown ground truth, wrong build, incomplete labels, duplicate observations and skewed sample.
- Repeat runs and calculate median/variance/percentile where sample supports it. Missing or incompatible result cannot be scored as zero. Never publish accuracy/performance from synthetic fixtures as real-app benchmarks.

### Web capture and browser-worker safety
- Synthetic/local web site, approved host, expired scope, private IP/forbidden host, redirect to forbidden host, DNS rebinding, proxy unavailable, external resource and long redirect chain.
- Playwright Chromium tests: routes, DOM, scripts, network requests, HAR redaction, browser process tree, cancellation, navigation, stale state, wrong tab, login challenge and prompt injection.
- Assert the browser's network egress is allowlisted and all external network access fails closed when proxy/gates are absent.

### Desktop application analysis
- Registry fixtures for installed, not-installed, preinstalled-only, unsupported and version drift. Test application launch, process ownership, UIA tree, window focus, screenshots, local logs and optional telemetry.
- Installer/uninstaller refusal, app already running, user app process, permission denial, non-admin, path with spaces/Unicode, DPI/multi-monitor and resolution changes.
- Never forcibly close unrelated user apps. Run destructive/uninstall tests only in disposable VM/user profile.

### Dossier, SARIF and publication
- Markdown/JSON/SARIF valid and invalid; missing field, wrong schema version, malformed evidence reference, stale evidence hash, broken image, wrong source path, duplicate finding and unsupported claim.
- Verify finding→raw output→engine/version→target/build/run traceability. SARIF must include only analyst-confirmed findings whose current evidence hash still matches.
- Secret, token, cookie, private APK, personal data, copyrighted asset and private network URL must be redacted/excluded. Test report links and generated files.
- Delete/revoke/retention tests must ensure only the authorized run's artifacts are removed.

## 3. Bounded hard testing

Use property-based tests on parsers/state contracts; mutation tests for security gates; corpus-based fuzzing with fixed seeds and caps on archive bytes/count/ratio, parser time, memory and worker count; pairwise engine/configuration combinations; and model-based workflow exploration with finite states/actions. Preserve every failing seed. No uncontrolled scanning of public hosts, no arbitrary production APKs, and no unapproved network requests.

## 4. Phase report and acceptance

Report automated CI, synthetic fixture, manual local-lab, real authorized runtime and blocked tool results separately. Include source/build hashes, engine versions, exact commands, OS/hardware, run IDs, output manifests, metrics, logs, raw and normalized artifact paths, known false positives/negatives, rights/license gates, defects and regression results. P0/P1 security, data-integrity, authorization or evidence-provenance defects block phase closure. Follow [Agent Testing Governance](https://github.com/Arhanpg/BUSINESS-/blob/main/AGENT_TESTING_GOVERNANCE.md).
