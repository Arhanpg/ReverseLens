# Phase 6 — Hardening, reproducibility and release

## Scope and status

Phase 6 hardens the local-first platform established in Phases 0–5. It improves archive inspection/extraction, process supervision, browser egress, database admission quotas, explicit deletion, optional retention, release provenance and deployment guidance.

This milestone does **not** claim Docker is a VM boundary or that every upstream dependency is legally cleared for every distribution model. Process untrusted binaries in disposable, patched VMs.

## Worker and archive hardening

Before APK runtime classification or APKS split extraction, the worker inspects ZIP metadata:
- entry-count, per-member and aggregate uncompressed-byte ceilings;
- compression-ratio ceiling;
- path length and nesting depth;
- absolute, drive-qualified, dot-segment, empty-segment, backslash and NUL names;
- duplicate/case-fold-colliding member names;
- encrypted members and symbolic-link entries.

APKS extraction uses exclusive file creation, checks actual bytes against declared sizes, confines output to the destination, and deletes partial files on failure. Workspace inventory omits symlinks and has file-count and byte ceilings. These controls reduce archive abuse but do not replace a disposable VM for hostile parser inputs.

## Process supervision

The POSIX worker wrapper:
- launches each analyzer in its own process group/session;
- applies CPU-time, per-file-size, open-file, process-count and core-dump limits;
- captures stdout/stderr into temporary files instead of unbounded Python pipes;
- returns bounded excerpts and explicit truncation flags;
- kills remaining process-group descendants after completion or timeout;
- records resource/time/exit metadata.

Container-level memory, CPU, PID, filesystem, network and storage limits remain necessary. RLIMIT_NPROC and RLIMIT_FSIZE are per-process controls, not a complete cgroup or VM substitute. A disposable VM is recommended for unknown or hostile binaries.

## Browser egress and SSRF controls

Public capture is HTTPS-only and fails closed unless the restricted egress proxy and a 32-character REVERSE_LENS_EGRESS_PROXY_TOKEN are configured. Chromium proxy credentials carry the job's exact authorized host list. The separate egress gateway:
- accepts only authenticated CONNECT requests;
- accepts only TLS tunnels on TCP 443;
- requires the CONNECT host to match the job's exact-host list;
- resolves every DNS answer immediately before connecting and rejects the host if any answer is non-global;
- connects to a numeric resolved address, preventing a second DNS lookup for the actual outbound socket;
- enforces header, concurrency, idle-time and per-direction tunnel-byte ceilings.

The browser worker is **not** connected to the public network. It joins only the internal API/queue network and an internal capture network. The egress proxy alone joins the capture network and a public-egress network. The static Android worker remains on the internal-only backend network. Local training-lab mode is a separate explicitly declared scope and does not use the public proxy.

The gateway is defense in depth, not a TLS-aware URL/path inspection proxy. Playwright route hooks continue to enforce host, path, scheme and GET/HEAD semantics. The gateway can constrain CONNECT host/port and pin the public IP, but TLS payload is opaque to it; path policy therefore remains in the browser. The byte ceiling is per tunnel and direction, not a precise aggregate per job. Production deployments should add cloud/firewall egress-deny rules for private, loopback, link-local, multicast, reserved and metadata endpoints.

## Quotas and job admission

A database singleton row serializes quota admission across API instances. Defaults:
- 20 GiB aggregate stored Android uploads;
- 16 queued/running executions and web captures globally;
- 12 queued/running engine executions per Android target;
- 12 selected engines per analysis run;
- 2 queued/running web captures per web target.

Configuration is under reverselens.quotas and can be overridden via REVERSE_LENS_MAX_* environment variables. These are single-installation, database-backed quotas, not user/tenant quotas or a scheduler shared across independent databases.

## Deletion and retention

- DELETE /api/v1/targets/{id} removes an Android target only when no analysis engine is queued/running. Related database rows cascade; target/run workspace directories are removed after commit.
- DELETE /api/v1/runs/{id} removes one terminal analysis run and workspace after commit.
- POST /api/v1/web-targets/{id}/revoke disables future web captures.
- DELETE /api/v1/web-captures/{id} deletes one terminal capture and workspace.
- Optional retention purges terminal runs/captures after the configured age.

Retention is disabled by default. Enable REVERSE_LENS_RETENTION_ENABLED=true only after validating retention requirements and backups. Defaults: 30 days, batch 100, sweep every 6 hours. Workspace deletion is not a recoverable backup; database backups and object-store snapshots have a separate lifecycle.

## Reproducibility and benchmark publication

Publication records require:
- a versioned dataset and source/ground-truth revision;
- input SHA-256, engine/tool/adapter versions and configuration hashes;
- at least three independent repetitions;
- declared metric definitions and limitations;
- explicit authorization and redistribution/license review.

The publication validator strips local workspace paths and private raw evidence fields and refuses public publication without --confirm-public. Phase 6 creates no benchmark scores: representative source-known Android/web datasets and independently verified ground truth still need a maintainer run. The illustrative fixture is metadata-only and is not a performance result.

## Release artifacts and licenses

Release automation validates and builds the worker, browser worker, egress proxy, API and frontend; generates a source archive, CycloneDX SBOM, SHA-256 manifest and release metadata; and attaches them to a version tag. Release automation does not make an upstream license decision.

See THIRD_PARTY_NOTICES_PHASE6.md and docs/phase-6/LICENSE_AUDIT.md. Optional Hermes/Exodus/MobSF and APKiD licensing, transitive notices and hosted-service obligations require human legal review before redistributing images or offering hosted service.

## Acceptance boundaries

Automated tests cover ZIP checks, path/symlink handling, ratio bombs, DNS policy and numeric-IP pinning, proxy host authentication, public/local capture separation, output truncation, process cleanup, quota admission and retention-disabled defaults. They do not prove production firewall configuration, VM isolation, legal clearance, full commercial-target reconstruction or benchmark accuracy.

See docs/PHASE_6_CHECKLIST.md for maintainer acceptance.
