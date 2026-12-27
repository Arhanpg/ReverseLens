## Phase 5 — Architecture Explorer and Professional Dossier

Phase 5 adds a run-scoped workspace at `/runs/{runId}` with read-only Monaco artifact viewing, default secret masking, Cytoscape graph inspection, React Flow architecture views, links to hash-verified evidence, observation search and filtering, same-target build comparison, analyst annotations and JSON/Markdown/SARIF 2.1.0 dossier exports. SARIF includes only analyst-confirmed findings whose evidence hash is still valid. The editor remains read-only; reconstructed code and static graph edges are not treated as original source or runtime traces.

See [Phase 5 implementation](docs/phase-5/IMPLEMENTATION.md), [API](docs/phase-5/API.md), [testing](docs/phase-5/TESTING.md), and [review checklist](docs/PHASE_5_CHECKLIST.md).

## Phase 6 — Hardening, reproducibility and release

Phase 6 adds hardened ZIP/APKS handling, POSIX resource limits and process-tree cleanup, a restricted DNS-validating HTTPS egress proxy, internal-only static/browser worker networking, database-serialized execution/upload quotas, explicit deletion/revocation, opt-in retention, benchmark-publication safeguards, license audit and tagged release automation. Public web capture fails closed without the egress proxy; the browser worker itself is not connected to the public network.

The tagged release workflow generates a source archive, a direct-dependency CycloneDX inventory, release manifest and checksums. It does not establish legal clearance or generate fabricated performance results. Full transitive image SBOM and human review of APKiD/AGPL/GPL items remain release-maintainer responsibilities.

Read [implementation](docs/phase-6/IMPLEMENTATION.md), [deployment](docs/phase-6/DEPLOYMENT.md), [testing](docs/phase-6/TESTING.md), [benchmark publication rules](docs/phase-6/BENCHMARK_PUBLICATION.md), [license audit](docs/phase-6/LICENSE_AUDIT.md) and [review checklist](docs/PHASE_6_CHECKLIST.md).

## Phase 7 — End-to-end operational readiness

Phase 7 adds readiness-contract validation, safe static/local Compose smoke checks, a dedicated GitHub Actions matrix, an operations runbook and an acceptance matrix. The local smoke checks existing local services and deliberately does not run browser capture or upload an arbitrary artifact. Full UI-to-worker-to-evidence acceptance remains a maintainer-run task using a redistributable synthetic fixture in a controlled local lab.

See [Phase 7 implementation](docs/phase-7/IMPLEMENTATION.md), [operations runbook](docs/phase-7/OPERATIONS_RUNBOOK.md), [acceptance matrix](docs/phase-7/ACCEPTANCE_MATRIX.md) and [Phase 7 checklist](docs/PHASE_7_CHECKLIST.md).

## Phase 8 — Web intelligence and benchmark foundation

The first Phase 8 increment adds explicit opt-in lossy redacted HAR, local-only analysis of captured web assets (Wappalyzergo, Retire.js, Webcrack, Wakaru and Oxc), the fictional Conduit Mini source-known fixture, and repeated-run summary statistics. No analyzer is given a target URL.

See [Phase 8 implementation](docs/phase-8/IMPLEMENTATION.md), [benchmark protocol](docs/phase-8/BENCHMARK_PROTOCOL.md), [testing guide](docs/phase-8/TESTING.md) and [Phase 8 checklist](docs/PHASE_8_CHECKLIST.md).

## Phase 9 — End-to-end integration and remaining-work closure

Phase 9 adds durable browser-capture cancellation, target-revocation propagation, worker heartbeat polling, stale-run recovery and quota accounting while cancellation is pending. It also adds an internal-only Compose Conduit Mini fixture and an automated smoke script covering local capture, offline analysis, redacted HAR and cancellation during a slow route.

See [Phase 9 implementation](docs/phase-9/IMPLEMENTATION.md), [testing guide](docs/phase-9/TESTING.md), [Phase 9 checklist](docs/PHASE_9_CHECKLIST.md) and the [pinned source/license catalog](benchmarks/catalog/README.md). Full external corpus materialization, independently reviewed ground truth, Web-Check/Lighthouse, cloud firewall and VM acceptance, legal review, backup/restore and cross-machine benchmarking remain maintainer gates.



# ReverseLens

**Unified Android, Web & Windows Desktop Reverse Engineering Workbench**

ReverseLens is an open-source, local-first platform for authorized Android artifact, web client and Windows desktop application analysis. It orchestrates specialist open-source tools, preserves each tool's output independently, normalizes evidence and benchmarks tools against one another.

> **Core idea:** run multiple engines on the same authorized target, retain separate results, and measure what each engine actually recovers.

## Why ReverseLens?

ReverseLens is not another wrapper around one decompiler. It is a multi-engine workbench and benchmarking environment.

- **Android:** APK, AAB and split package analysis; Java/Kotlin DEX; Flutter; React Native/Hermes; native ARM libraries.
- **Web:** authorized browser capture; DOM, JavaScript bundles, assets, routes and browser-visible network observations.
- **Desktop:** Windows host-side UI Automation, Win32/UIA control inventory, EXE/DLL metadata and optional process/file/registry event traces.
- **Many engines:** independently selectable adapters with compatibility-aware orchestration.
- **Separate outputs:** every engine has its own folder containing raw output, logs, version and metrics.
- **Benchmarking:** compare recovery coverage, precision/recall where ground truth exists, runtime, memory, output size, repeatability and evidence quality.
- **Interactive analysis:** code explorer, graphs, findings, provenance and reports.
- **Local-first:** run locally first; remote workers are a later optional extension.

## Project status

**Phases 0–8 are merged into `main`. Phase 9 — end-to-end integration and remaining-work closure — is under review.** The Phase 9 increment adds web-capture cancellation/revocation propagation, an internal-only Compose source-known target, an end-to-end local smoke test, and a pinned upstream-source/license catalog. Production firewall, VM, legal, representative APK and independently reviewed ground-truth acceptance remain maintainer tasks. Phase 1 includes the Spring Boot API, PostgreSQL/Flyway, Redis queue, isolated Python worker, independent JADX/Apktool/Androguard/APKiD jobs, bundletool AAB/APKS handling, SHA-256 artifact storage and the starter Next.js dashboard. The Phase 1 implementation and testing docs are [here](docs/phase-1/IMPLEMENTATION.md).

**Phase 2 — Benchmark engine and Android evidence reports — is merged into `main`.** It adds dataset/profile/ground-truth management, repeated independent engine experiments, capability-aware scoring, hashed normalized evidence, host/resource provenance, unique/shared recovery comparison, and JSON/Markdown/HTML reports. Open the [Phase 2 implementation](docs/phase-2/IMPLEMENTATION.md), [API guide](docs/phase-2/API.md), [testing guide](docs/phase-2/TESTING.md) and [review checklist](docs/PHASE_2_CHECKLIST.md).

**Phase 10 — Windows desktop application analysis — now has a separate autonomous-testing upgrade in review.** The 25-app catalog and 10 test profiles remain the discovery source. The new branch adds Appium WinCore native desktop automation, WinApp CLI/pywinauto observation, PE analysis with pefile/LIEF, optional ILSpy/Ghidra, Tesseract/Playwright specialists, synthetic media fixtures, a version-pinned YAML scenario runner, FFprobe export assertions, and an unattended sequential batch orchestrator. Capture-only runs are always `partial`; L3 is reserved for a real app/version workflow that verifies features, save/reopen and local export. See [`docs/phase-10/DESKTOP_AUTOMATION_ENGINE_ARCHITECTURE.md`](docs/phase-10/DESKTOP_AUTOMATION_ENGINE_ARCHITECTURE.md), [`docs/phase-10/ANTIGRAVITY_VIDEO_EDITOR_AUDIT_RUNBOOK.md`](docs/phase-10/ANTIGRAVITY_VIDEO_EDITOR_AUDIT_RUNBOOK.md), [`docs/phase-10/APPLICATION_TEST_MATRIX.md`](docs/phase-10/APPLICATION_TEST_MATRIX.md), and [`docs/phase-10/WEB_TEST_PROFILES.md`](docs/phase-10/WEB_TEST_PROFILES.md). The updated WinCore CI smoke tests the automation adapter against Notepad; actual CapCut/Filmora/Premiere/Resolve workflow acceptance still requires app-specific scenarios and a Windows desktop run.

The Phase 1 real APK integration run and Phase 2 representative benchmark run remain manual maintainer acceptance items. CI validates code/build/tests and the pinned worker image; it does not claim those local acceptance runs.

See [Desktop automation architecture](docs/phase-10/DESKTOP_AUTOMATION_ENGINE_ARCHITECTURE.md), [Desktop reverse-engineering guide](docs/DESKTOP_REVERSE_ENGINEERING.md), [Phase 10 implementation](docs/phase-10/IMPLEMENTATION.md), [Phase 10 testing](docs/phase-10/TESTING.md), [Phase 10 checklist](docs/PHASE_10_CHECKLIST.md), [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md), [benchmark methodology](docs/benchmark-methodology/README.md), [third-party notices](THIRD_PARTY_NOTICES_PHASE1.md), [contributing guide](CONTRIBUTING.md), [security policy](SECURITY.md), [code of conduct](CODE_OF_CONDUCT.md), [Phase 0 checklist](docs/PHASE_0_CHECKLIST.md), [Phase 1 checklist](docs/PHASE_1_CHECKLIST.md), [Phase 2 checklist](docs/PHASE_2_CHECKLIST.md), [architecture overview](docs/architecture/OVERVIEW.md), [authorization policy](docs/legal-and-authorization/POLICY.md), [threat model](docs/threat-model/THREAT_MODEL.md), and [engine registry](engines/registry.yaml).

No engine integration is complete until it meets the Definition of Done in the development plan.

## Phase 3 — Web capture milestone

Phase 3 now includes database-backed web-target registration with explicit authorization basis/reference/expiry and exact scope, expiry-bounded Redis capture jobs, worker status/manifest callbacks, and a Next.js Web Lab. Its separate Playwright worker captures browser-visible evidence and emits initial route, dependency-candidate and network-observation graphs. The Compose worker is opt-in on the internal-only backend network for local lab services; public egress is intentionally disabled. Phase 8 added safe redacted HAR export and offline analyzers. Phase 9 adds target revocation/cancellation propagation and a local end-to-end fixture. Production cloud egress firewall, Web-Check/Lighthouse and full source-known benchmark corpus acceptance remain open. See [implementation](docs/phase-3/IMPLEMENTATION.md), [security review](docs/phase-3/SECURITY.md), and [review checklist](docs/PHASE_3_CHECKLIST.md).

## Phase 4 — Specialist Android/native milestone

The Phase 4 branch adds APK runtime detection and specialist routing for Flutter ARM64, React Native Hermes and native ELF libraries. APKEditor and APKLeaks are added to the standard worker; Hermes Decompiler, Blutter, Ghidra, MobSF and Exodus are optional pre-provisioned adapters. Ghidra can export static function/call-reference graphs. Runtime-incompatible engines are stored as incompatible rather than failed and do not enter accuracy scoring. Optional tools have separate installation and license requirements. See [Phase 4 implementation](docs/phase-4/IMPLEMENTATION.md), [Phase 4 checklist](docs/PHASE_4_CHECKLIST.md), and [Phase 4 third-party notices](THIRD_PARTY_NOTICES_PHASE4.md).

## Workflow

1. Create a project and register an authorized target or user-supplied artifact.
2. Compute the input hash and identify its format/runtime.
3. Select one engine, a subset, or all compatible installed engines.
4. Run each engine in an isolated worker.
5. Preserve each engine's raw files, logs and metadata separately.
6. Normalize observations with evidence provenance.
7. Compare and benchmark results.
8. Explore code, components, call/dependency/network graphs and findings.
9. Export a technical report.

## Example workspace

```text
workspace/web/<target>/run-<id>/
├── input/
├── engines/
│   ├── 01-playwright/
│   ├── 02-web-check/
│   ├── 03-wappalyzergo/
│   ├── 04-webcrack/
│   ├── 05-wakaru/
│   ├── 06-oxc/
│   ├── 07-retirejs/
│   └── 08-lighthouse/
├── normalized/
├── graphs/
├── benchmark/
├── reports/
└── run-manifest.json
```

Android runs use the same structure with Android-specific tools such as JADX, Apktool, Androguard, APKiD, MobSF, Ghidra, Blutter and hermes-dec. Only selected, compatible or attempted tools are materialized; skipped and incompatible engines are explicitly marked, never shown as successful.

## Candidate engines

### Android
- [JADX](https://github.com/skylot/jadx) — DEX to Java-like source
- [Apktool](https://github.com/iBotPeaches/Apktool) — resources, manifest and Smali
- [Androguard](https://github.com/androguard/androguard) — APK/DEX parsing and analysis
- [APKiD](https://github.com/rednaga/APKiD) — compiler/packer/protector fingerprinting
- [MobSF](https://github.com/MobSF/Mobile-Security-Framework-MobSF) — mobile application security analysis
- [Ghidra](https://github.com/NationalSecurityAgency/ghidra) — native binary reverse engineering
- [bundletool](https://github.com/google/bundletool) — Android App Bundle processing
- [Blutter](https://github.com/worawit/blutter) — Flutter AOT analysis
- [hermes-dec](https://github.com/P1sec/hermes-dec) — React Native Hermes bytecode
- [APKEditor](https://github.com/REAndroid/APKEditor) — APK processing
- [APKLeaks](https://github.com/dwisiswant0/apkleaks) — URI/endpoint/secret-pattern triage

### Web
- [Playwright](https://github.com/microsoft/playwright) — browser capture and automation
- [Web-Check](https://github.com/lissy93/web-check) — website configuration/OSINT checks
- [Wappalyzergo](https://github.com/projectdiscovery/wappalyzergo) — technology fingerprinting
- [Webcrack](https://github.com/j4k0xb/webcrack) — JS deobfuscation and unpacking
- [Wakaru](https://github.com/pionxzh/wakaru) — modern JS bundle reconstruction
- [Oxc](https://github.com/oxc-project/oxc) — JavaScript/TypeScript AST tools
- [Retire.js](https://github.com/RetireJS/retire.js) — vulnerable frontend dependency detection
- [Lighthouse](https://github.com/GoogleChrome/lighthouse) — performance and quality auditing

These are candidate integrations, not a guarantee of equal suitability or maintenance. Verify versions, licenses, CLI contracts and compatibility before integration.

## Benchmarking philosophy

Compare tools only on relevant capabilities. A technology fingerprinting tool should not be scored as a failed decompiler. Record input SHA-256, engine/adapter versions, configuration, exit status, runtime, peak memory, output size, warnings, output hashes and ground-truth metrics where available. Repeat performance runs and report median and spread.

Use source-known sample apps, OWASP demos and local labs. Commercial websites do not provide ground truth for their private backend and must not be treated as complete source-recovery benchmarks.

## Architecture direction

- Frontend: Next.js + TypeScript
- Control plane: Java / Spring Boot
- Metadata: PostgreSQL
- Queue: Redis
- Execution: isolated Docker workers with Python, Node.js and Java adapters
- Artifact storage: local filesystem initially; optional MinIO
- Code/graphs: Monaco, Cytoscape.js and React Flow

## Safety and authorization

ReverseLens is designed for user-owned artifacts, authorized assessments and local test labs.

- Do not bypass authentication, paywalls, anti-bot systems, rate limits or technical access controls.
- Website capture requires target authorization and scope, strict allowlisting, DNS/IP/redirect validation, network egress restrictions and bounded request rates.
- Do not import browser cookies or collect credentials by default.
- Treat APKs, archives, binaries and web responses as untrusted; isolate workers and enforce resource limits.
- Do not commit commercial APKs, proprietary source, private traffic captures, cookies, tokens or credentials.
- Respect applicable law, licenses, platform terms and bug bounty scope.

ReverseLens analyzes client-visible artifacts. It cannot recover server-only source code, private databases, model weights or internal backend logic merely from a browser or APK.

## Phase 0 validation

Run locally after installing the development requirements:

```bash
python -m pip install -r requirements-dev.txt
python scripts/validate_phase0.py
python -m pytest
```

The validator checks JSON Schema contracts, registry entries, dependency references, sample fixtures and cross-record references. It does not install or execute reverse-engineering engines.

## Documentation

- [Master Development Plan](DEVELOPMENT_PLAN.md)
- [Phase 0 completion checklist](docs/PHASE_0_CHECKLIST.md)
- [Architecture overview](docs/architecture/OVERVIEW.md)
- [Benchmark methodology](docs/benchmark-methodology/README.md)
- [Authorization policy](docs/legal-and-authorization/POLICY.md)
- [Threat model](docs/threat-model/THREAT_MODEL.md)
- [How to add an engine](docs/engine-registry/ADDING_AN_ENGINE.md)
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Code of conduct](CODE_OF_CONDUCT.md)
- [Engine registry](engines/registry.yaml)
- [OWASP Mobile Application Security Testing Guide](https://mas.owasp.org/MASTG/)
- [OWASP Web Security Testing Guide](https://owasp.org/www-project-web-security-testing-guide/)

## Contributing

Contributions should add tested adapters, fixtures, normalized evidence types, benchmark datasets, documentation or UI improvements. Every engine integration must document its license, version, supported inputs, isolation needs, raw outputs, normalized mapping, benchmark and known limitations.

## License

See [LICENSE](LICENSE). Third-party engines retain their own licenses; integration does not relicense them. Review compatibility and attribution requirements before redistribution or hosted deployment.

## Role in the internal agent ecosystem

ReverseLens is an internal authorised reverse-engineering and QA workbench, not a product planned for external launch. Its acceptance is based on evidence integrity, engine accuracy, reproducibility, security, authorization, resource use and downstream integration—not external market validation or customer acquisition. Its findings can inform target products, but must never be treated as permission to clone competitor code or protected assets.

See the [Agent Ecosystem Operating Model](https://github.com/Arhanpg/BUSINESS-/blob/main/AGENT_ECOSYSTEM_OPERATING_MODEL.md).


## Testing and quality gates

See [ReverseLens validation, evidence and engine QA guide](docs/TESTING_GUIDE.md) for domain-specific scenarios, regression and phase-end evidence. Follow the phase/workflow plan and [ecosystem testing governance](https://github.com/Arhanpg/BUSINESS-/blob/main/AGENT_TESTING_GOVERNANCE.md).
