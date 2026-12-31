---
name: authorized-software-intelligence
description: Plan and conduct authorized static, dynamic and hypothesis-driven software/app analysis through ReverseLens engines with immutable evidence, exact build identity, isolated workspaces and reproducible findings.
---

# Authorized Software Intelligence

## Purpose
Turn authorized application inputs into a defensible technical dossier. Distinguish static code evidence, dynamic observation, publisher claims, external facts, inference and unknowns.

## When to use
Use for authorized APK/app, web, desktop or software-engine analysis, component/call-path reconstruction, API/data-flow inspection, supported runtime validation and comparative technical research. Do not use to bypass access controls, defeat DRM/anti-cheat, access private systems without authorization or extract confidential third-party data.

## Preflight
1. Verify target authorization and permitted techniques.
2. Resolve exact package/app ID, publisher, build/version, hash, platform and test account/device.
3. Inspect ReverseLens phase checklists, engine registry, ADRs, network zones and source recovery rules.
4. Select only installed/supported engines and verify version, license, dependencies and readiness.
5. Create isolated per-engine output workspace and immutable source manifest.

## Analysis workflow
- Start with metadata and source identity.
- Select static analysis only where the target format and engine support it.
- Trace high-impact findings through exact symbols, references, resources and call sites.
- Use dynamic testing only on an explicitly authorized build/account and bounded test scenario.
- Preserve source/runtime evidence independently and link with timestamps/build identity.
- Record tool versions, config, hashes, commands, stdout/stderr, limitations and failure state.
- Distinguish package presence from initialized, reachable or runtime-executed behavior.
- Preserve contradictory or unavailable evidence; do not fill gaps with model assumptions.
- Produce claim/evidence records and a sanitized report/diff.
- Revalidate all claims against exact artifacts before publication.

## Isolation and policy
Each engine has a declared workspace and network zone. Untrusted APKs/source packages are treated as hostile input and sandboxed. Never reuse host credentials. Do not cross-contaminate two builds or apps. A successful parser run is not proof of runtime behavior. Do not mutate the original package or overwrite evidence.

## Verification
Test authorized and unauthorized fixtures, corrupt/partial archives, wrong package ID, multiple versions, incompatible engine, tool timeout/crash, network-zone denial, duplicate inputs, source hash mismatch, stale session, runtime-only vs static-only claims, cancellation and output integrity. Every finding locator must resolve to the retained artifact.

## Deliverables
Target authority, exact build identity, engine manifest, analysis plan, artifacts/evidence, findings/claims, source locators, limitations, test output and sanitized dossier.

## Future skill architecture phases
Add a SkillManifest for each analysis capability, SkillPacks per target platform/engine family, and a compatibility evaluator that confirms engine readiness, licenses and permissions before execution.
