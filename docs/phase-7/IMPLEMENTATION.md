# Phase 7 implementation — operational readiness

## Objective

Phase 7 adds an operational quality layer so the existing multi-phase application can be consistently checked and diagnosed before expanding its engine matrix. It does not add new reverse-engineering capabilities.

## Delivered

### Deterministic readiness validation

`scripts/validate_phase7.py` checks required phase documentation, workflows, validators, tests and deployment assets. It parses Compose YAML to preserve the network/security topology:
- the standard Android worker remains on the internal backend network;
- the browser worker has only backend plus internal capture-egress access;
- the egress proxy alone joins public-egress;
- browser worker and proxy remain behind the opt-in web-capture profile;
- the proxy has no workspace/host mounts and its token is injected from deployment config;
- internal services retain read-only roots, dropped capabilities and no-new-privileges;
- retention remains disabled by default;
- the Phase 7 workflow uses least-privilege read-only repository permissions and contains no public egress secret.

### Safe smoke harness

`scripts/phase7_smoke.py` provides `--static` and `--compose` modes.

Static mode runs existing Phase 0/6/7 validators and the contract/repository tests. Compose mode checks for Docker, refuses to run if browser-capture services are active, verifies required local services and their dependency health, then checks the API Actuator health endpoint and frontend reachability. It records endpoint status and timing only, not request bodies, credentials or uploaded samples.

The smoke harness does not upload an arbitrary APK or initiate a web capture. A complete authorized artifact workflow requires a maintainer-provided redistributable fixture and controlled local-lab configuration; that acceptance remains explicitly manual rather than fabricated here.

### CI workflow

The Phase 7 workflow runs contract/repository tests, worker security tests, Maven verification, frontend type checking and production build, Compose configuration and worker-image builds, and static smoke. CI does not use production secrets, public targets, proprietary APKs or remote captures.

## Limitations

- Compose service health does not establish production availability or secure platform networking.
- Docker network topology is not a cloud firewall.
- Static smoke does not prove the entire UI-to-worker artifact workflow.
- Passing tests do not establish license clearance or authorization for third-party inputs.
- Phase 6 CycloneDX inventory covers direct declared dependencies; generate a transitive/container SBOM from exact image digests before redistribution.
- Do not publish performance or accuracy claims without source-known data and independently reviewed repeated benchmarks.
- Use disposable VMs for hostile binaries; this phase does not claim VM-grade isolation.
