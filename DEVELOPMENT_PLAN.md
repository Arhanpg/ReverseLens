# ReverseLens — Master Development Plan

> Plan version: 1.5 · Updated: 2026-11-29
> Status: Phases 0–6 merged into main; Phase 7 is on a dedicated review branch.
> Product: local-first, authorization-first Android and web reverse-engineering workbench.

## Product vision
ReverseLens orchestrates independent specialist analyzers against authorized Android artifacts and web targets. It preserves raw engine outputs, normalizes evidence, supports reproducible benchmarking, provides evidence-linked analysis workspaces, and generates technical dossiers. It is not a promise of perfect source recovery and cannot reveal server-side source code, private databases, or hidden infrastructure from client artifacts.

## Core product invariants
1. Engines execute independently; unsupported runtimes are explicitly incompatible.
2. Raw engine output remains separate per run/engine.
3. Every normalized claim traces to a specific artifact and hash.
4. Benchmark scores are capability-aware and use independently verified ground truth only.
5. Analyze only user-owned artifacts, authorized targets, and controlled local labs.
6. Untrusted parsing and browser execution run in bounded, isolated workers.
7. Uncertainty, missing data, obfuscation, partial results, and limitations remain visible.
8. Local deployment is the default; remote services must preserve the security boundaries.
9. CI never claims real-device, hostile-sample, public-egress, legal, or benchmark acceptance without independent evidence.

## Roadmap
| Phase | Name | Status | Remaining work |
|---|---|---|---|
| 0 | Research, contracts, threat model and repository foundation | Merged | Registry/license maintenance |
| 1 | Core platform and Android static MVP | Merged | Authorized APK integration on maintainer hardware |
| 2 | Benchmark engine and Android evidence reports | Merged | Source-known APK benchmark and ground-truth review |
| 3 | Authorized web capture and JavaScript evidence | Merged | More web adapters, safe HAR export, local-lab acceptance and firewall verification |
| 4 | Runtime-aware Android/native specialists | Merged | Real Flutter/Hermes/Ghidra/MobSF/Exodus fixtures and license review |
| 5 | Architecture Explorer and professional dossier | Merged | Real multi-engine workspace, large-workspace UX, redaction and downstream export acceptance |
| 6 | Hardening, reproducibility and release | Merged | Firewall, disposable-VM, backup/restore, full SBOM/license and benchmark sign-off |
| 7 | End-to-end operational readiness | In progress on this PR | Deterministic readiness checks, safe local smoke, CI matrix, runbooks and human sign-off ledger |
| 8 | Product expansion and research-grade benchmark corpus | Planned | Advanced adapters, source-known corpus, richer protocols, formats and deployment integrations |

**Phases remaining after Phase 7: one planned phase (Phase 8).**

## Phase 7 — End-to-end operational readiness
**Goal:** prove that existing Phase 0–6 components can be assembled, started, exercised and diagnosed as a coherent local product using synthetic fixtures and an isolated training lab.

Deliverables:
- Deterministic readiness validator for repository files, workflows, Compose topology and operational boundaries.
- CI workflow covering contracts, worker/security tests, backend verification, frontend checks/build, Compose topology/image builds, and static smoke.
- Local-stack smoke harness with clear Docker/service/health diagnostics and hard refusal if public capture is active.
- Deployment runbook for setup, startup, health checks, logs, diagnosis, backup/restore, upgrades, retention and shutdown.
- Evidence-oriented acceptance matrix separating automated proof from mandatory maintainer sign-off.
- Phase 7 checklist and roadmap/README update.

Exit criteria:
- Phase 0/6/7 validation, unit suites, worker suite, Maven, frontend and container checks pass on PR head.
- Smoke checks fail closed with clear messages when local dependencies are missing.
- Synthetic data is fictional and never presented as real-world analysis or ground truth.
- CI smoke does not enable public egress.
- Human-only operational/legal obligations remain open until evidence is attached.

Non-goals:
- No malware, hostile/commercial APKs, third-party captures or external production targets in CI.
- No claims of cloud firewall, VM boundary, legal clearance, complete transitive SBOM, backup success or verified benchmark without independent evidence.
- No accuracy/performance claims from fictional fixtures.

## Phase 8 — Product expansion and research-grade corpus (planned)
- Expand web analyzers for technology detection, JS parsing/recovery, dependency inventory and performance measurements behind isolated/license-reviewed adapters.
- Complete safe opt-in HAR support with header/cookie redaction.
- Curate redistribution-compatible source-known Android/web corpora with exact revisions, hashes, build recipes and independently reviewed labels.
- Add cold/warm cache policies, repeated measurements, confidence intervals and cross-machine normalization.
- Add XAPK/APKM only after parser-safety and provenance review.
- Improve local packaging/installers, observability, accessibility and large-workspace performance.
- Evaluate remote execution only with an explicit tenant identity model and independently enforced egress controls.

Phase 8 must be split into reviewable increments; the candidate-engine list is not a single release promise.

## Definition of Done for every engine
An engine is not integrated merely because its CLI launches. It must document inputs/capabilities; use a pinned runtime; invoke subprocesses with argument arrays; enforce time/resource limits; preserve stdout/stderr/exit status/raw outputs; emit manifest and inventory; normalize supported observations with evidence provenance; include fixtures and expected-output tests; record a known-data benchmark before performance/accuracy claims; document limitations and license; support retry/cancellation; and visibly mark empty, invalid, partial or incompatible output.

## Governance
This living plan does not claim every candidate integration is mature. Re-check canonical projects, releases, issues, platforms, CLI/API contracts and licenses before adoption. Maintain authorization policy, threat model, dependency inventory and maintainer acceptance evidence as the project changes.
