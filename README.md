<div align="center">

# ReverseLens

### An evidence-led workbench for understanding, analysing and validating software

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Local-first](https://img.shields.io/badge/Workflow-local--first-2f855a.svg)](docs/architecture/OVERVIEW.md)
[![Security policy](https://img.shields.io/badge/Security-policy-informational.svg)](SECURITY.md)

**Android · Web · Windows Desktop · Native Binaries · Media Projects**

ReverseLens brings specialist analysis tools together, preserves their evidence independently,
and turns the results into traceable observations, comparisons and reproducible workflows.

[Architecture](docs/architecture/OVERVIEW.md) · [Development Plan](DEVELOPMENT_PLAN.md) ·
[Desktop Runner](desktop-runner/README.md) · [Contributing](CONTRIBUTING.md) ·
[Security](SECURITY.md)

</div>

---

## What is ReverseLens?

ReverseLens is an open-source, local-first workbench for **authorised software analysis**.
It helps engineers inspect user-owned application artifacts and local installations, compare
specialist tools, understand project formats, and verify application workflows with concrete
evidence.

ReverseLens is designed around one principle: **an analysis result is only useful when its
origin, tool, input, limitations and verification status are clear.** A package extraction is
not decompilation; decompiler output is not necessarily original source; native pseudocode is
not original C/C++; and a screenshot is not proof that an application workflow succeeded.

## Capabilities

| Area | What ReverseLens helps inspect |
|---|---|
| **Android** | APK, AAB and split packages; DEX; Java/Kotlin-like output; Flutter, React Native/Hermes and native libraries |
| **Web** | Authorised browser-visible DOM, routes, JavaScript bundles, assets and network observations |
| **Windows desktop** | Installed application discovery, UI Automation, process/module metadata, PE analysis and bounded local traces |
| **Source and binary analysis** | Compatible decompilers, native analysis, package inspection, source maps and engine benchmarking |
| **Project intelligence** | Video-editor project structures, timeline/interchange formats, media metadata and export validation |
| **Evidence and reporting** | Hashes, provenance, normalized observations, call/dependency graphs, findings and technical reports |

## How it works

```mermaid
flowchart LR
    A[Authorised target or local fixture] --> B[Discover and fingerprint]
    B --> C[Select compatible engines]
    C --> D[Run isolated analysis]
    D --> E[Preserve raw outputs and logs]
    E --> F[Normalize evidence and provenance]
    F --> G[Compare, benchmark and inspect]
    G --> H[Reports and verified workflows]
```

Each engine has its own result area and execution metadata. ReverseLens records which engines were
applicable, ready, attempted, skipped or failed. It does not convert an unavailable or incompatible
engine into a success, and it does not score unrelated tool categories as failed decompilers.

## Project status

ReverseLens is actively developed. Its major milestones cover Android analysis, web capture,
evidence normalization, benchmarking, desktop discovery and local video-editor workflows.

The **Phase 14 Windows baseline** recorded 18 integrated or optional analysis engines as ready and
fixture-verified on its test host. The same phase completed bounded real-application pilots for
Android Studio, OpenShot, CapCut and Filmora. These results have different meanings by engine:
Java/Python/.NET decompilers produce reconstructed language-level output, while Ghidra, angr and
Reko produce native analysis or pseudocode—not the original native source.

Desktop workflow coverage is still maturing. A headless Blender VSE proof successfully created,
saved, reopened and exported a synthetic project, but this is not equivalent to a completed
interactive GUI workflow for every supported editor. Read the [Phase 14 execution report](docs/phase-14/PHASE14_EXECUTION_RESULTS.md)
for exact counts, tested inputs, limitations and remaining work.

## Official upstream source integrations

ReverseLens pins selected **official upstream repositories** as Git submodules. These are source
acquisitions from their original maintainers—not code recovered from installed binaries. Each
submodule is pinned to a reviewed commit and keeps its own licence and notices.

| Upstream project | Pinned release | Why it is used |
|---|---|---|
| [Blender](https://github.com/blender/blender) | `v5.3.0` | VSE, `bpy`, project model and rendering |
| [OpenShot](https://github.com/OpenShot/openshot-qt) | `v4.3.0` | Python editor, timeline and `.osp` project model |
| [Shotcut](https://github.com/mltframework/shotcut) | `v26.11.15` | Timeline, filters and MLT workflows |
| [FFmpeg](https://github.com/FFmpeg/FFmpeg) | `n8.1.2` | Media processing, fixture creation and export validation |
| [MLT](https://github.com/mltframework/mlt) | `v7.42.0` | Timeline and rendering engine |
| [OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO) | `v0.18.1` | Vendor-neutral timeline model and interchange |
| [Visual Studio Code](https://github.com/microsoft/vscode) | `1.151.1` | Electron package, source-map and workbench study |

The normal repository checkout does not download every upstream source tree. Fetch only the project
you need:

```bash
# From the repository root; this fetches the exact pinned Blender source.
git submodule update --init --depth 1 -- third_party/upstream/blender

# Or use the registry-aware helper after installing the desktop runner.
python -m reverselens_desktop.upstream_sources list
python -m reverselens_desktop.upstream_sources init blender
python -m reverselens_desktop.upstream_sources verify
```

Use `init --all` only when you intentionally want all seven upstream trees. Blender, FFmpeg and
VS Code are substantial repositories; selective shallow checkout is the recommended workflow.
See [Third-party upstream notices](THIRD_PARTY_UPSTREAMS.md), the
[upstream checkout guide](third_party/upstream/README.md), and the
[adapter integration guide](docs/upstream-sources/INTEGRATION_GUIDE.md).

## Quick start

### Validate the repository contracts

```bash
python -m pip install -r requirements-dev.txt
python scripts/validate_phase0.py
python -m pytest
```

### Install the Windows desktop runner

Use Python 3.10 or later. On Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -e ".\desktop-runner[test]"
py -m reverselens_desktop doctor
py -m reverselens_desktop validate-registry
py -m reverselens_desktop source-engines
```

The desktop runner is host-side tooling. Interactive UI automation requires an unlocked interactive
Windows desktop; it should not be run as a Windows service or from WSL. Optional analysis tools have
separate installation, runtime, version and licensing requirements.

For the complete platform stack, service dependencies and worker setup, follow the
[Architecture Overview](docs/architecture/OVERVIEW.md) and [Development Plan](DEVELOPMENT_PLAN.md).

## Design principles

- **Evidence before conclusions.** Preserve input hashes, engine versions, commands, output hashes,
  timing, warnings and provenance.
- **Capability-aware orchestration.** Run only tools compatible with the detected input and runtime.
- **Independent results.** Keep raw outputs separate; normalize them without destroying provenance.
- **Honest recovery labels.** Distinguish shipped source, source-map materialization, archive/package
  extraction, bytecode decompilation, native pseudocode and opaque data.
- **Reproducibility.** Pin engine versions, source commits, fixtures and application scenarios.
- **Local-first handling.** Keep private targets, user media, credentials and raw captures local.
- **Upstream respect.** Prefer official source, documented APIs and supported interchange; preserve each
  third-party project's licence and notices.

## Safety and authorization

ReverseLens is intended for user-owned artifacts, authorised assessments and local test labs.

- Do not bypass authentication, DRM, licensing, anti-tamper controls, paywalls, rate limits or other
  technical access controls.
- Do not collect credentials, browser cookies, private keys or another user's data.
- Treat APKs, archives, binaries and web responses as untrusted input; use isolation and resource limits.
- Do not commit commercial APKs, proprietary binaries, private captures, personal project files,
  credentials or unredacted decompiler output.
- Respect applicable law, upstream licences, platform terms and assessment scope.
- ReverseLens analyses client-visible artifacts. It cannot recover server-only source code, private
  databases, hosted model weights or internal backend logic merely from an APK or web browser.

## Documentation map

| Resource | Description |
|---|---|
| [Architecture overview](docs/architecture/OVERVIEW.md) | System components and data flow |
| [Master development plan](DEVELOPMENT_PLAN.md) | Milestones, dependencies and acceptance gates |
| [Desktop runner](desktop-runner/README.md) | Windows discovery and automation workflows |
| [Phase 10 desktop architecture](docs/phase-10/DESKTOP_AUTOMATION_ENGINE_ARCHITECTURE.md) | Desktop automation design |
| [Phase 13 video-editor matrix](docs/phase-13/VIDEO_EDITOR_PROJECT_FORMATS_AND_ENGINE_MATRIX.md) | Editor formats, specialist tools and L3 criteria |
| [Phase 14 execution results](docs/phase-14/PHASE14_EXECUTION_RESULTS.md) | Engine readiness and real application pilot evidence |
| [Upstream adapter guide](docs/upstream-sources/INTEGRATION_GUIDE.md) | How official source becomes tested ReverseLens adapters |
| [Benchmark methodology](docs/benchmark-methodology/README.md) | Comparing tools and recovery quality |
| [Authorization policy](docs/legal-and-authorization/POLICY.md) | Permitted use and scope |
| [Threat model](docs/threat-model/THREAT_MODEL.md) | Security boundaries and risks |
| [Adding an engine](docs/engine-registry/ADDING_AN_ENGINE.md) | Engine integration contract |
| [Contributing](CONTRIBUTING.md) | Contribution workflow |
| [Security policy](SECURITY.md) | Reporting security issues |

## Contributing

Contributions are welcome in tested engine adapters, project-format parsers, synthetic fixtures,
normalized evidence types, benchmark datasets, automation scenarios and documentation. Before adding
an integration, document its upstream URL, release/commit, licence, supported inputs, execution
isolation, output semantics, test fixture and known limitations. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

ReverseLens is licensed under [Apache-2.0](LICENSE). Third-party tools and upstream submodules retain
their own licences. The parent-project licence does not relicense or replace those terms; see
[THIRD_PARTY_UPSTREAMS.md](THIRD_PARTY_UPSTREAMS.md) and the licence files in each initialized
submodule.


## Ecosystem architecture alignment

See [the research-backed ecosystem alignment](docs/ECOSYSTEM_ALIGNMENT_2026-12.md) for cross-repository interfaces, governance and validation gates.


## Research-grade product-intelligence architecture

The target evidence system combines five methods: package metadata, multi-tool static inspection, authorized runtime testing, a linked evidence graph and hypothesis-driven reproduction. Static reconstruction is never described as original source; a screenshot is not proof of an entire workflow; and a tool-derived finding retains tool/version and limitations.

The dossier flow freezes app/build identity and hashes, separates static/runtime/vendor/analyst claims, reproduces high-impact findings where feasible and publishes only authorized, sanitized artifacts. Third-party binaries/builds are isolated and treated as untrusted.

See [Authorized product intelligence and tool benchmark architecture](docs/AUTHORIZED_PRODUCT_INTELLIGENCE_AND_TOOL_BENCHMARK_ARCHITECTURE_2026-12-30.md).


## Shared ecosystem contract schemas

This repository's future cross-agent handoffs should adopt these contracts as appropriate: Authorized analysis and provenance: TaskEnvelope, EvidenceRecord, ArtifactRef, RightsEnvelope, EvaluationRun. See the [v1.0.0 JSON Schemas](https://github.com/Arhanpg/New-Architecture-/tree/main/schemas/ecosystem/v1), the [repository adoption matrix](https://github.com/Arhanpg/New-Architecture-/blob/main/docs/SHARED_CONTRACT_ADOPTION_MATRIX_2026-12-30.md), and [validation status](https://github.com/Arhanpg/New-Architecture-/blob/main/docs/CONTRACT_VALIDATION_STATUS_2026-12-30.md). **Schema publication is not runtime integration**; this repository is not contract-ready until it implements and passes its own consumer tests.


## Repository execution plan

Follow the [Independent execution plan](docs/INDEPENDENT_EXECUTION_PLAN_2026-12-31.md) for phase-by-phase standalone development, prerequisites, exit criteria and Boss integration readiness.


## Ecosystem execution plan

Follow the [Independent execution plan](docs/INDEPENDENT_EXECUTION_PLAN_2026-12-31.md) for standalone phase ordering and Boss readiness. The additive [Phase 15 Boss integration checklist](docs/PHASE_15_BOSS_INTEGRATION_CHECKLIST.md) is not started until standalone phases pass.


## Project-owned skill

- [skills/authorized-software-intelligence/SKILL.md](skills/authorized-software-intelligence/SKILL.md) — Authorized software intelligence skill.
- [SkillManifest](skills/authorized-software-intelligence/skill-manifest.json) — draft metadata; implementation/evaluation state remains documented/planned until tested.
- Generic skill dependencies and cross-repository routing are documented in [the ecosystem skill matrix](https://github.com/Arhanpg/Skills.md-/blob/main/docs/ECOSYSTEM_SKILL_ROUTING_MATRIX_2026-12-31.md).


## Skills and future phase architecture

- [Repository phase SkillPack](skill-packs/phase-skill-pack.v1.json)
- [Proposed append-only post-roadmap phases](docs/POST_ROADMAP_ARCHITECTURE_EXTENSIONS_2027.md)

The SkillPack is a selection proposal, not proof of runtime installation or capability readiness. Preserve this repository's current architecture and phase numbering.
