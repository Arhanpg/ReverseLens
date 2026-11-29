# Phase 6 review checklist

## Implemented in the Phase 6 branch
- [x] ZIP archive count, byte, ratio, duplicate, encrypted, symlink and path checks.
- [x] Safer APKS extraction with exclusive writes and partial-failure cleanup.
- [x] Bounded artifact inventory and symlink omission.
- [x] POSIX analyzer CPU/file-size/open-file/process/core limits.
- [x] Bounded stdout/stderr capture and process-group cleanup.
- [x] HTTPS-only public browser capture through a separately networked egress gateway.
- [x] DNS answer validation and numeric-IP connection pinning at the gateway.
- [x] Per-job exact-host proxy authentication and tunnel limits.
- [x] Static Android worker remains on the internal backend network.
- [x] Database-serialized global/per-target admission quotas.
- [x] Explicit Android run/target and web capture deletion.
- [x] Web authorization revocation.
- [x] Opt-in retention sweep for terminal records.
- [x] Worker/proxy/backend/frontend hardening documentation.
- [x] Third-party notice consolidation and unresolved license audit.
- [x] Benchmark-publication validation and release artifact automation.
- [x] Phase 6 CI workflow and compose/release validator.

## Required maintainer / deployment acceptance
- [ ] Run Docker Compose locally with a new random proxy token and validate public HTTPS capture on an owned target.
- [ ] Confirm no direct public egress from static Android worker or browser worker.
- [ ] Validate metadata/IP firewall rules on the actual deployment platform; Compose networks are not a substitute for cloud egress policy.
- [ ] Test a deliberately malicious APK in a disposable VM, not only a container.
- [ ] Perform backup/restore before enabling retention in any valuable environment.
- [ ] Review APKiD, Hermes Decompiler, Exodus, MobSF and transitive dependency licenses for the intended redistribution/hosted model.
- [ ] Execute a source-known benchmark with at least three repetitions and independently reviewed ground truth before publishing scores.
- [x] Verify the Phase 6 release-artifacts job in GitHub Actions on the Phase 9 PR head (passed; full transitive/container SBOM and legal review remain separate).
- [ ] Review vulnerability disclosure/private reporting availability and production incident-response contact.

Phase 6 does not claim VM escape resistance, complete TLS URL-path inspection by the gateway, legal clearance of every optional tool, or ground-truth performance scores.
