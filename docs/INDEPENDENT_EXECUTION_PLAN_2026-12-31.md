# ReverseLens — independent execution and Boss handoff plan

**Date:** 31 December 2026  
**Repository purpose:** Authorized multi-engine software/product analysis; owns static, dynamic and hypothesis-driven inspection results, not desktop permission authority.

**Plan status:** execution crosswalk only. Writing this document does not complete any phase. Existing phase documentation remains canonical where listed below.

## Canonical phase source

docs/PHASE_0_CHECKLIST.md through docs/PHASE_14_CHECKLIST.md, docs/PHASE_PLAN.md if present, ADRs and the 30 December 2026 tool benchmark.

## Dependencies and consumers

**Upstream dependencies:** Personal-SkyDive for browser/desktop interaction; Reverse-Engineering-Output- for immutable evidence; New-Architecture- contracts; Top-Open-Source for tool adoption.

**Downstream consumers:** App-Analysis-Final-, Core-App-Builder-Agent-, Boss-Agent and authorized research workflows.

## Repository-specific phase execution

### Phases 0–2 — audit and deterministic foundation

Complete repository/external-agent audit, engine registry and isolated output workspaces; validate contracts, auth, network zones and reproducibility.

**Exit gate:** one engine can be invoked in dry-run and produces a deterministic manifest.

### Phases 3–5 — engine adapters and authorized inspection

Implement each selected static/dynamic engine behind typed adapters; capture version/config, source/target authority, permissions and exact evidence locators.

**Exit gate:** supported analysis journeys pass positive, negative, timeout and cancellation tests.

### Phases 6–9 — analysis depth and cross-engine correlation

Extend Android/app/desktop/web analysis only where supported; correlate findings with exact build identity and provenance; retain contradictions.

**Exit gate:** no finding is promoted without evidence and confidence/status class.

### Phases 10–12 — desktop automation and source recovery

Use SkyDive/Playwright through approved adapters; source recovery requires authorization and clean-room boundaries.

**Exit gate:** actions are policy-gated, source recovery has audit manifests, and cleanup is tested.

### Phases 13–14 — provisioning, benchmark and release

Validate engine provisioning and acquisition policy; publish reproducible benchmark, licenses, supported versions and failure matrices.

**Exit gate:** clean-environment runs and release tests pass for declared engine support.

### Ecosystem integration extension — Boss capability adapter

Expose analyze, inspect-status, cancel and evidence-pack lookup; each operation declares target authority and side-effect class. Return content-addressed outputs, not raw private binaries by default.

**Exit gate:** shared contract, authorization, idempotency, cancellation and evidence provenance suites pass.

## Architecture locks and non-goals

Only authorized targets. Do not conflate software reverse engineering with media forensics or bypass protections. Keep per-engine output workspaces immutable and preserve engine-specific evidence.

## Standalone release gate

Before calling this repository independently usable, demonstrate:
- Clean checkout install/build and documented run/start/stop commands.
- Local domain workflow works without Boss; test fixtures and user data are isolated.
- Versioned inputs/outputs, configuration and health/diagnostic path are documented.
- Unit, integration, negative, security/rights and failure/retry/cancel tests pass for the declared capability.
- Backup/recovery, logs, limits and known unsupported cases are documented.
- No secrets, private account data or unlicensed artifacts are committed.

## Boss handoff gate

Do not start Boss integration until the repository provides:
- A versioned capability/service manifest and schema examples.
- Health/readiness and a bounded execute/status/events/cancel interface (CLI/library adapters are valid when more appropriate).
- Idempotency, deadline, retry, cancellation and stable error semantics.
- Permission/approval requirements and explicit read/write side-effect classes.
- Artifact/evidence references with checksum, source/provenance, rights and retention metadata.
- Passing shared contract tests, integration tests and a domain-specific evaluation report.
- A standalone operator/deployment runbook.

**Required handoff:** Run Phase 0 source audit on the current main commit, then select one supported engine and prove its adapter/manifest/fixture path before adding more engines.

## Phase tracking record

Track each phase with one of: **NOT STARTED, IN PROGRESS, BLOCKED, PASS, FAIL**. A phase can be marked PASS only with commit SHA, exact test commands, environment/tool versions and retained test evidence. Keep planned work separate from verified functionality.


### Phase 16 — SkillPack, engine-routing evaluation and capability registry

**Status:** PLANNED after Phase 15 Boss child-agent conformance.

Deliverables:
- Add SkillManifest for authorized software intelligence and engine-specific workflow overlays.
- Compose SkillPacks per target class (Android, web, Windows desktop, native binary) and analysis stage (static, dynamic, source recovery).
- Resolve actual engine capabilities, licence/runtime constraints, authorization and network-zone policies separately from the skill instructions.
- Add engine-selection positive/negative fixtures; unknown engine must not route to an unsupported or imported tool.
- Bind benchmark/evaluation results to exact tool, version, target build, test corpus and artifact hashes.
- Publish read-only skill/capability discovery for Boss after conformance.

Exit criteria:
- Skill selection is reproducible and cannot cross target-authority, workspace or network boundaries.
- Every invoked engine is live-ready, licensed for the use and explicitly permitted for the target.
- Capability and evaluation state are not inferred from the skill file.


## SkillPack and future architecture references

- [Repository phase SkillPack](../skill-packs/phase-skill-pack.v1.json)
- [Append-only post-roadmap architecture extensions](POST_ROADMAP_ARCHITECTURE_EXTENSIONS_2027.md)
- [Central skill adoption and governance programme](https://github.com/Arhanpg/Skills.md-/blob/main/docs/SKILL_ADOPTION_AND_PHASE_EXTENSION_2026-12-31.md)

The SkillPack is a phase-selection overlay, not proof of runtime skill loading or callable capability readiness. Preserve the canonical phase numbering above.
