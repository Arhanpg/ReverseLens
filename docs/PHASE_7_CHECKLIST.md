# Phase 7 — End-to-end operational readiness checklist

**Status:** Implementation delivered on the Phase 7 branch; CI and maintainer acceptance are tracked separately.

## Implementation
- [x] Define Phase 7 against the merged Phase 0–6 baseline.
- [x] Document current architecture and operational boundaries.
- [x] Add deterministic Phase 7 repository/configuration validator.
- [x] Add unit tests for success and failure paths in the validator.
- [x] Add local-stack smoke harness that refuses public capture.
- [x] Add dedicated Phase 7 GitHub Actions workflow.
- [x] Add setup, readiness, troubleshooting, backup/restore and shutdown runbook.
- [x] Add evidence-oriented acceptance matrix.
- [x] Update master roadmap and README to identify Phase 8 as the only remaining planned phase.

## CI acceptance — verify on the PR head
- [x] Phase 0 contracts and repository tests pass.
- [ ] Phase 6 Compose topology/release/hygiene validator passes.
- [x] Phase 7 readiness validator and tests pass.
- [x] Worker security suite passes.
- [x] Maven backend verification passes.
- [x] Frontend TypeScript check and production build pass.
- [ ] Compose topology and worker-image builds pass (profile configuration passed; full container matrix is still running on the Phase 9 PR).
- [x] Safe static smoke suite passes.

## Maintainer/deployment acceptance — not claimed by CI
- [ ] Run Compose locally using non-default cryptographically random secrets.
- [ ] Verify health endpoints and complete an authorized synthetic/local-lab workflow from UI/API/worker/database to evidence workspace.
- [ ] Verify external firewall policy and no direct public egress from API, static worker or browser worker.
- [ ] Test untrusted samples only in disposable VMs with no host credentials/mounts.
- [ ] Exercise backup/restore and verify deletion/retention behavior with recoverable test data.
- [ ] Review full transitive/container SBOM and third-party licenses for intended distribution/hosting.
- [ ] Execute source-known benchmark with independently reviewed ground truth and at least three repetitions.
- [ ] Validate accessibility, small-screen UX, large workspaces and report exports.
- [ ] Configure private vulnerability reporting and incident-response contact.

A checked implementation box means code/documentation exists. It does not mean GitHub Actions passed or human acceptance was performed.
