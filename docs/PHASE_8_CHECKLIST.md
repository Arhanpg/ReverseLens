# Phase 8 review checklist

This checklist records the first Phase 8 implementation increment. It does not claim that the entire product-expansion roadmap is complete.

## Delivered in this increment

- [x] Browser capture can opt into a minimal HAR; default remains disabled.
- [x] HAR is scrubbed before it is downloadable. URL credentials/query/fragment, all headers, cookies, query collections, request bodies, response bodies, server IPs and private fields are omitted.
- [x] Raw HAR is deleted after the scrub attempt; only a fixed redacted path is exposed by the API.
- [x] Web Lab exposes controls for offline analyzer execution and optional HAR export.
- [x] Wappalyzergo fingerprints locally captured document HTML and headers; it does not fetch a URL.
- [x] Retire.js scans saved JavaScript using a pinned local database revision; no run-time database update.
- [x] Webcrack and Wakaru run against captured JavaScript assets only.
- [x] Oxc parser emits local JavaScript/TypeScript module and syntax inventory.
- [x] Analyzer subprocesses run through the existing resource wrapper and have per-tool time limits.
- [x] Analyzer results retain per-tool status, hashes and limitations; candidates are not auto-promoted to verified findings.
- [x] Direct tool versions and the Retire.js database commit are pinned in the web-worker image.
- [x] Fictional Conduit Mini source-known fixture and corpus metadata added.
- [x] Repeated-run summary utility validates dataset/input/configuration identity, requires at least three successful attempts, retains failed attempts, and reports median/spread/bootstrap interval/Jaccard stability.
- [x] HAR privacy, offline-only behavior, safe input selection and benchmark-statistic unit tests added.
- [x] Registry, README, implementation docs and development plan updated.

## Required automated checks

- [x] Phase 0 schemas, engine registry and fixtures validate.
- [x] Worker pytest suite passes on the Phase 9 PR head.
- [x] Backend Maven verify passes on the Phase 9 PR head.
- [x] Frontend lint and production build pass on the Phase 9 PR head.
- [x] Web capture worker image builds with all pinned tools on the Phase 9 PR head.
- [x] Compose topology profile configuration and static readiness validation pass; the full multi-image acceptance job is still running.
- [ ] Review final PR CI matrix and resolve all failures.

## Remaining Phase 8 work (not delivered here)

- [ ] Full source-known Juice Shop and RealWorld web corpora with exact commits, deterministic builds, hashes, license review and independently verified labels.
- [ ] Android source-known benchmark corpus expansion and reviewed ground truth.
- [ ] Web-Check and Lighthouse adapters under a separate controlled live-network/measurement profile.
- [ ] End-to-end isolated Compose lab acceptance with evidence and download verification.
- [ ] Production browser-worker egress firewall and total-transfer policy acceptance for remote targets.
- [x] Authorization revocation during capture, active-job cancellation and stale-worker crash recovery are implemented and unit-tested; the E2E Compose smoke is pending.
- [ ] Expanded DNS rebinding, redirect, quota and retention integration tests.
- [ ] Controlled cold/warm cache and cross-machine benchmark execution; the current summary tool only summarizes supplied runs and records cache/hardware metadata.
- [ ] Large-workspace UX/accessibility/performance work and remote multi-tenant execution review.

## Manual acceptance

Maintainers should run the browser worker against a disposable, developer-controlled lab fixture with explicit scope and expiry. Verify:
1. no HAR is created unless explicitly requested;
2. the downloaded HAR contains no headers/cookies/query data/request or response bodies;
3. analyzer reports reference only files already under the run workspace;
4. no analyzer process can connect to the network;
5. the worker stays inside the configured Compose network and resource limits;
6. raw capture evidence and reconstructed code are treated as sensitive local artifacts.
