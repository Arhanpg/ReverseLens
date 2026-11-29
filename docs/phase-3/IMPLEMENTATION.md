# Phase 3 — Web Capture and JavaScript Reconstruction

## Current milestone

The original Phase 3 milestone established an authorization-backed web-target control plane and Web Lab UI with an isolated, bounded Playwright capture worker. Phase 8 added offline analyzers, optional redacted HAR export and a source-known fixture. Phase 9 adds durable capture cancellation/revocation propagation and an automated local Compose E2E fixture. Production cloud egress policy, crash recovery and live-audit integrations remain open.

## Included

- Exact-host allowlist, explicitly permitted TCP ports and segment-aware path-prefix scope.
- HTTP/HTTPS-only validation; rejects URL credentials and encoded dot-segment paths.
- DNS resolution checks across all returned IPv4/IPv6 addresses; mixed public/private answers are rejected.
- Browser request interception revalidates requests and redirects.
- Passive capture permits GET/HEAD only and blocks state-changing requests.
- Fresh unauthenticated browser context; no cookie import or personal profile.
- Spring API endpoints register web targets and queue capture runs only from stored authorization records; capture duration is clamped to the recorded authorization expiry.
- Worker callbacks persist running/completed/failed/cancelled state and capture manifests through the existing worker-token gate.
- Target revocation cancels queued captures and requests cancellation for running captures; the browser worker polls the token-protected control endpoint, closes the browser and acknowledges terminal cancellation.
- A per-capture cancellation endpoint and Web Lab controls are available; cancel_requested work remains charged against execution quotas until acknowledgement.
- The local Conduit Mini fixture is available in the opt-in Compose profile for a fully local capture/HAR/offline-analysis/cancellation smoke.
- Docker Compose exposes the worker behind an opt-in `web-capture` profile on the internal-only backend network; no public egress is granted.
- Frontend Web Lab for target registration, scope declaration, expiry, capture queueing and history.
- Request/page/saved-JavaScript-byte/wall-clock budgets.
- DOM snapshots, screenshots, console/page errors, redacted request/response metadata and bounded JavaScript assets.
- Query strings are stripped from persisted URLs; sensitive headers and common token patterns are redacted.
- Per-run Playwright output directory with SHA-256 file inventory.
- Evidence-linked route, dependency-candidate and network-observation graphs; self-referential manifest hashing is excluded.
- Separate web-worker image; Android analyzer image remains unchanged.
- Phase 8: opt-in redacted HAR, local-only Wappalyzergo/Retire.js/Webcrack/Wakaru/Oxc analysis, pinned tool versions and a versioned fictional benchmark fixture.

## Security boundary and residual risk

Application DNS checks are defense-in-depth, not an egress firewall. Production must place the browser worker behind a network policy that blocks loopback, private, link-local, multicast, reserved and cloud metadata destinations. DNS rebinding remains possible if the container network permits arbitrary egress.

Graph output includes observed in-scope anchor links, page-to-script asset relationships, heuristic client-library signature candidates, and request/response endpoint observations. Library detections are explicitly unverified candidates, not an SBOM or vulnerability assessment.\n\nThe saved JavaScript byte limit bounds persisted assets, not all bytes transferred by Chromium. A network egress proxy or firewall with response limits is required for a hard total-transfer boundary. Unknown/chunked JavaScript response lengths are not persisted. This worker must not be deployed with unrestricted network egress.

Raw HAR is never served. When `includeHar=true` is explicitly requested, Playwright writes a temporary HAR which is scrubbed before export. The downloadable HAR removes URL user-info/query/fragment, all request and response headers, cookies, query parameter collections, request post bodies, response body content, server IPs and private fields. The temporary raw HAR is deleted after scrubbing. This export is deliberately lossy, and a process/power failure may leave a temporary raw file for operator cleanup. Raw DOM remains sensitive evidence and must not be served as executable same-origin content.

## Run locally

```bash
docker compose --profile web-capture up -d web-capture-worker
```

The Spring API stores a web target's authorization basis/reference/expiry and exact host/path/port scope. `POST /api/v1/web-targets` registers a target; `POST /api/v1/web-targets/{id}/captures` queues a bounded job; `GET /api/v1/web-targets/{id}/captures` returns history. The worker listens to Redis list `reverselens:web:capture`, rechecks expiry, and reports state via `PUT /internal/v1/web-captures/{id}`. Output is written under `WORKSPACE_ROOT/web/<targetId>/run-<runId>/engines/playwright`. The Compose worker runs only on the internal backend network, so it is for local lab services attached to that network; it does not have public Internet egress.

## Not yet wired or implemented

- A durable worker lease/heartbeat and stale-running-job reaper are still open. A worker process crash during a capture may leave a running/cancel_requested row that requires operator intervention.
- Production network-layer egress firewall and hard total-transfer limits for remote targets.
- Web-Check and Lighthouse live-audit adapters.
- Full Juice Shop and RealWorld source-known corpus curation, reproducible deployment and independently verified labels.
- Graphs are limited to observed anchors, browser request events and heuristic client-library signatures; they are not a full application architecture model.
- Full Juice Shop/RealWorld and Android source-known benchmark artifacts with deterministic build hashes and independently verified expected labels.
- Production network-layer egress firewall and cloud policy acceptance; the Compose E2E smoke proves the local topology only.

Candidate names in the engine registry are not counted as completed adapters. Phase 8 marks only the offline analyzers wired into the worker as integrated; active/live Web-Check and Lighthouse are still candidates. The synthetic Conduit Mini fixture is a foundation and not a substitute for representative external benchmark datasets.

## Test coverage

The Phase 3 tests cover exact host/path/port scope, scheme/credential rejection, encoded dot-segment rejection, public and local-lab DNS policy, loopback/private/link-local/mixed DNS answer rejection, empty DNS results, budget validation and secret-like text redaction. CI also runs the existing contracts, backend and worker regression suites and builds the web-worker image.
