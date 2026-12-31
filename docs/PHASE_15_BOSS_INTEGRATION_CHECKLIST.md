# ReverseLens Phase 15 — Boss child-agent conformance checklist

**Status:** NOT STARTED. This phase is additive to Phases 0–14; do not mark it complete until standalone engine/release tests pass.

## Goal

Expose ReverseLens as an independently usable, authorized software-intelligence capability that Boss can discover and invoke through a thin adapter. ReverseLens retains ownership of its engines, private workspaces, domain state and analysis logic.

## Deliverables

- [ ] Versioned CapabilityManifest: service ID/version, contract version, repo commit, lifecycle state, supported engine/capability IDs and resource class.
- [ ] Health/readiness distinguishing API liveness from engine, runtime, storage and required dependency readiness.
- [ ] Typed operations for authorized target registration, dry-run analysis plan, analysis execution, status/events, cancellation and evidence-pack retrieval.
- [ ] TaskEnvelope support: run/task/trace IDs, project scope, idempotency key, deadline, retry budget and cancellation signal.
- [ ] Explicit target authority, allowed engine, network zone, read/write side-effect class and approval requirement.
- [ ] ArtifactRef/EvidenceRef output with exact application/build identity, tool/version/config, source locator, hash, collection time, limitations and rights metadata.
- [ ] Structured terminal outcomes and stable error codes; no credentials or private headers in messages/logs.
- [ ] Contract fixtures for valid/invalid schema, unauthorized target, unsupported engine, stale target identity, checksum mismatch, deadline, cancel, duplicate request and worker crash.
- [ ] Boss adapter test that consumes only public contracts; no direct import of ReverseLens database tables or internal engine code.

## Safety and architecture invariants

- Only targets with explicit authorization can be analyzed.
- Browser/desktop interaction routes through Personal-SkyDive where appropriate; ReverseLens does not become a second OS permission authority.
- Each engine runs inside its declared workspace/network zone and cannot silently share mutable outputs.
- Media-forensics and software reverse-engineering policies remain distinct.
- Boss receives evidence/artifact references, not unrestricted raw private binaries by default.
- A result is not marked successful until required postconditions and artifact integrity checks pass.

## Exit criteria

- [ ] Clean standalone build and supported engine smoke tests pass.
- [ ] Authorization, isolation, cancellation, idempotency and artifact-integrity suites pass.
- [ ] Shared contract conformance passes on a clean environment.
- [ ] Operational setup, configuration, supported engines, resource limits, backup/recovery and known limitations are documented.
- [ ] Owner accepts the capability as BOSS_READY; otherwise retain SELF_TESTED or CONTRACT_TESTED status.

## Test evidence to retain

Record repository commit SHA, engine/tool versions, target build identity, fixture authority, exact commands, environment, PASS/FAIL/BLOCKED/NOT RUN/FLAKY, logs/traces, artifact hashes and reproduction steps. A generated manifest or mock response alone is not sufficient.
