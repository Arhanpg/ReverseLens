# Phase 9 — End-to-end integration and remaining-work closure

Phase 9 consolidates code-completable exit gaps found after reviewing the merged Phase 0–8 implementation. It does not replace maintainer, legal, cloud-deployment or independent ground-truth acceptance.

## Delivered in this branch

- [x] Add a durable `cancel_requested` lifecycle state with a database migration.
- [x] Revoke a web target and cancel queued captures immediately; request cancellation for running captures.
- [x] Add a user cancellation endpoint for an individual capture.
- [x] Add a worker-token-protected control endpoint with current run/authorization state.
- [x] Persist worker heartbeat timestamps and expose a token-protected heartbeat endpoint.
- [x] Recover stale queued/running/cancel_requested jobs, release quotas and remove abandoned workspaces after commit.
- [x] Poll controls in the browser worker and stop capture when cancelled, revoked or expired.
- [x] Ensure cancellation closes Playwright, still scrubs/deletes temporary raw HAR, skips offline analyzers and reports a terminal cancelled state.
- [x] Make cancellation acknowledgement idempotent and retain quota reservations until the worker acknowledges.
- [x] Add Web Lab revoke/cancel controls and cancellation status messaging.
- [x] Add a disposable, internal-network-only Conduit Mini Compose service.
- [x] Add a repeatable end-to-end smoke script for local capture, offline analysis, redacted HAR verification and an in-flight cancellation.
- [x] Add tests for lifecycle transitions, cancellation polling, cancellation-before-launch and temporary-HAR cleanup.
- [x] Add a pinned upstream-source catalog recording repository revisions, declared licenses, redistribution boundaries, and build/ground-truth gaps.

## Automated validation required on the Phase 9 PR head

- [ ] Phase 0 schema/registry/fixture validator and repository test suite.
- [ ] Worker pytest suite, including cancellation and HAR privacy tests.
- [ ] Backend Maven verification and migration startup.
- [ ] Frontend lint and production build.
- [ ] Browser-worker, static-worker and egress-proxy image builds.
- [ ] Compose topology validation.
- [ ] Disposable Compose Web Lab end-to-end smoke completes successfully.
- [ ] All earlier Phase 1–7 regression workflows pass.

## Maintainer / deployment acceptance — cannot be truthfully completed by repository code alone

- [ ] Configure and verify actual cloud/firewall egress-deny policy for loopback, private, link-local, reserved and metadata addresses. Compose networks are not proof of cloud firewall policy.
- [ ] Run hostile APK/parser cases in a disposable VM with no host credentials or mounts.
- [ ] Run source-known Android APK builds for APKEditor/APKLeaks, Blutter, Hermes, Ghidra and optional MobSF/Exodus; record exact tool, build and artifact hashes.
- [ ] Materialize and reproducibly build the pinned Juice Shop and OVAA candidates; verify each artifact hash and capability-specific expected labels.
- [ ] Obtain explicit license confirmation for RealWorld before materializing or redistributing it; do not redistribute sources with `NOASSERTION`.
- [ ] Review LGPL/GPL/AGPL, CC-BY-SA, transitive dependency and container-image obligations with the intended distribution/hosting model.
- [ ] Independently review ground-truth labels and run at least three repetitions (preferably five) before publishing accuracy or performance claims.
- [ ] Perform backup/restore and verify retention/deletion on the intended deployment.
- [ ] Review small-screen accessibility, large-workspace behavior and exported report compatibility on maintainer hardware.
- [ ] Configure private vulnerability reporting and an incident-response contact.

## Explicit project boundary

A green CI run proves the code paths exercised by that workflow. It does not prove a production network policy, VM boundary, legal clearance, external APK/website authorization, independent ground truth, or performance on a maintainer's hardware.
