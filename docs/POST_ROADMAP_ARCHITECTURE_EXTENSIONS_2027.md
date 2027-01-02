# ReverseLens — post-roadmap architecture extensions (2027)

**Status:** PROPOSED, append-only architecture horizon.  
**Current canonical roadmap:** the repository's existing roadmap and `docs/INDEPENDENT_EXECUTION_PLAN_2026-12-31.md`.  
**Current programme scope:** Authorized multi-engine software and product intelligence.

## 1. Preservation rule

Do not renumber, delete, reorder or silently redefine any existing phase. The additions below are proposed after the current canonical phase sequence (ending at Phase 14 where numbered) and must be approved as the next roadmap increment before implementation. They do not mark any phase complete. Existing architecture decisions remain binding unless changed through a new ADR with evidence and owner approval.

The companion `skill-packs/phase-skill-pack.v1.json` is a workflow overlay. Its `PHASE_AUDIT`, `PHASE_DESIGN`, `PHASE_IMPLEMENTATION`, `PHASE_VERIFICATION`, `PHASE_RELEASE` and `BOSS_HANDOFF_READINESS` identifiers are lifecycle steps, not replacements for these numeric phases.

## 2. Proposed append-only horizon

### Phase 15 — Evidence graph and build identity

Bind every observation to exact app/build/version, tool version, environment, target authorization and immutable evidence reference.

**Exit evidence:** versioned design/contract where relevant, implementation or governance artifact, positive and negative tests, failure/recovery checks, exact commit and reproducible verification record.

### Phase 16 — Reproducible analysis harness

Create deterministic replay fixtures for static/dynamic inspection, parser outputs and analysis hypotheses. Separate observations, tool inferences and analyst conclusions.

**Exit evidence:** versioned design/contract where relevant, implementation or governance artifact, positive and negative tests, failure/recovery checks, exact commit and reproducible verification record.

### Phase 17 — Sandbox and authorization boundary

Harden target isolation, filesystem/network restrictions, credential handling, sensitive-data redaction and proof of authorized scope. No stealth, persistence or unauthorized access.

**Exit evidence:** versioned design/contract where relevant, implementation or governance artifact, positive and negative tests, failure/recovery checks, exact commit and reproducible verification record.

### Phase 18 — Bounded multi-engine execution

Add task manifests, checkpoints, idempotent tool calls, resource isolation, cancellation and clear partial-failure semantics across inspection engines.

**Exit evidence:** versioned design/contract where relevant, implementation or governance artifact, positive and negative tests, failure/recovery checks, exact commit and reproducible verification record.

### Phase 19 — Evaluation and drift telemetry

Measure parser accuracy, false inference rate, evidence coverage, engine drift, latency and reproducibility across pinned benchmark builds.

**Exit evidence:** versioned design/contract where relevant, implementation or governance artifact, positive and negative tests, failure/recovery checks, exact commit and reproducible verification record.

### Phase 20 — Versioned research capability adapter

Publish only tested analysis operations with declared scopes, input/output schemas, artifact lineage and cancellation. The owner repository remains the execution authority.

**Exit evidence:** versioned design/contract where relevant, implementation or governance artifact, positive and negative tests, failure/recovery checks, exact commit and reproducible verification record.

## 3. Execution protocol

For each proposed phase:
1. Audit the latest commit, canonical roadmap, source tree and actual test/runtime evidence.
2. Confirm prerequisites, phase scope, ownership and compatibility impact.
3. Load required skills from the local SkillPack and verify the exact SkillManifest version and owner path.
4. Design the change and acceptance matrix before implementation.
5. Implement in the repository's existing architecture; avoid adding a new service when a library, CLI, schema or worker is sufficient.
6. Run unit, integration, contract, negative, security/rights, cancellation/recovery and domain evaluation tests appropriate to the change.
7. Update status, architecture decisions, migration/rollback, runbooks and evidence.
8. Evaluate Boss readiness separately. A successful standalone phase does not imply `BOSS_READY`.

## 4. Release and stop conditions

A phase remains `PLANNED` until the owner approves it. It can become `PASS` only with the exact commit SHA, environment/toolchain, test commands, outputs and retained evidence. Stop on an unresolved authorization/rights issue, schema incompatibility, destructive migration without rollback, unbounded retry/resource use, missing approval, or a material regression.

**No automatic deployment, publication, spend, merge or destructive data action is authorized by this proposal.**

## 5. Relationship to ecosystem architecture

Use the shared SkillManifest and SkillPack definitions in [New-Architecture-](https://github.com/Arhanpg/New-Architecture-/tree/main/schemas/skills/v1), the shared domain contracts in [schemas/ecosystem/v1](https://github.com/Arhanpg/New-Architecture-/tree/main/schemas/ecosystem/v1), and the ecosystem adoption guide in [Skills.md-](https://github.com/Arhanpg/Skills.md-/blob/main/docs/SKILL_ADOPTION_AND_PHASE_EXTENSION_2026-12-31.md). Keep this repository's domain algorithms and data authoritative here; Boss only orchestrates the verified interface.



## 6. MoneyPrinterTurbo and Monid system-analysis extension (proposed)

For MoneyPrinterTurbo trace typed input → provider registry → stock/generated asset/TTS → task manager → download/validation → renderer → artifact. For Monid trace agent skill/MCP/CLI → Discover → Inspect → Run → run ID/status → normalized output/cost. Public sources confirm this gateway loop but do not reveal every underlying scraper's browser/API extraction internals.

### ReverseLens phases 21–26 (append-only)
- **Phase 21:** Map endpoint catalogue and provider adapters, schemas, docs, auth and price source for social collection.
- **Phase 22:** Trace provider run lifecycle, sync/async paths, external IDs, idempotency, output retrieval and error taxonomy.
- **Phase 23:** Inspect normalization, deduplication, timestamp semantics, comment/transcript retrieval and engagement metric quality.
- **Phase 24:** Analyze media-generation flow, asset selection, duration/aspect validation, subtitle/audio composition and renderer bottlenecks.
- **Phase 25:** Threat-model provider credentials, signed download URLs, path handling, rights provenance, prompt injection and unbounded collection.
- **Phase 26:** Produce reproducible performance/security findings and owner-specific implementation proposals with file/line/source evidence.


## ReverseLens phases 27–28 — authorized web-security research and evidence

### Phase 27 — Passive-first web security evidence workflow

For authorized web targets, distinguish passive observation, configuration checks, authenticated functional testing and active security testing as separate operation classes. Require a current authorization record with exact host/path/method scope, environment, time window, request budget and prohibited actions. Begin with passive capture and static analysis. Any active scanner must be explicitly selected, version-pinned, isolated and bounded; no tool may infer authorization from target reachability.

**Source reference:** Shannon (AGPL-3.0) was inspected only as a web security testing architecture reference. No source code, exploit payload library, scripts or agent prompts are copied or installed.

### Phase 28 — Security finding evidence and reproducibility

Separate raw request/response or scan output from normalized observations, triaged findings and confirmed vulnerabilities. Every finding retains target authorization ID, tool/adapter/version, request method/path, timestamp, evidence artifact/hash, reproduction preconditions, severity rationale, confidence, reviewer status and remediation guidance. Unknown or unverified findings stay observations, not confirmed vulnerabilities. Preserve redaction and secret-handling boundaries.

**Exit evidence:** scope deny/allow cases, redirects/SSRF/private-IP tests, request budget and timeout enforcement, non-destructive default behavior, reproducible finding fixtures, evidence hash validation and false-positive review.

The phases are planned extensions of the existing authorized software-intelligence roadmap. They do not authorize intrusive scans, exploitation, persistence, credential attacks, production testing or destructive payloads.
