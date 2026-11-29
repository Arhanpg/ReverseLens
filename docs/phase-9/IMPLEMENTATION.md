# Phase 9 — End-to-end integration and remaining-work closure

## Purpose

Phases 0–8 are already merged into `main`. Review of their checklists showed remaining lifecycle and acceptance gaps that could be addressed in code without pretending that cloud deployment, legal review or independent benchmark ground truth had been completed. This increment closes the highest-risk web-capture lifecycle gap and adds a reproducible local end-to-end acceptance path.

## Web capture lifecycle and cancellation

A web capture now uses the following states:

| State | Meaning |
|---|---|
| `queued` | Job persisted and waiting in Redis |
| `running` | Browser worker has started capture |
| `cancel_requested` | A user cancelled or target authorization was revoked while capture was running |
| `succeeded`, `partial`, `failed`, `cancelled` | Terminal worker outcome |

The worker transition helper is deliberately monotonic. A cancellation request wins over a late success/failure callback. A repeated `cancelled` acknowledgement is idempotent.

### User cancellation

- `POST /api/v1/web-captures/{id}/cancel` cancels a queued job immediately or marks a running job `cancel_requested`.
- `POST /api/v1/web-targets/{id}/revoke` disables future captures, cancels queued captures, and requests cancellation of running captures.
- `GET /internal/v1/web-captures/{id}/control` is protected by the worker token and returns run status and whether the worker must stop.
- `POST /internal/v1/web-captures/{id}/heartbeat` is protected by the worker token and refreshes `heartbeat_at` for active runs.
- The browser worker checks control state before capture, before browser navigation and when handling requests. It renews its heartbeat at most once per second during active work.
- The analyzer subprocess supervisor also renews the heartbeat and terminates the entire analyzer process group on cancellation or control-channel loss.
- A cancelled capture closes its browser context. When HAR was explicitly requested, the temporary raw HAR is scrubbed and deleted; analyzers stop and do not proceed to subsequent tools.
- `cancel_requested` remains counted against global and per-target active quotas until the worker acknowledges cancellation.
- `ReverseLensApplication` enables Spring scheduling. A recovery sweep runs every minute by default; after 15 minutes without a heartbeat (configurable between 2 minutes and 1 hour), stale `queued` (never delivered), `running`, and `cancel_requested` runs are terminalized. Queued/running jobs become `failed`; cancellation-pending jobs become `cancelled`. The abandoned workspace is removed after the DB transaction commits, releasing its quota reservation.

Database migrations: `V7__web_capture_cancellation.sql` and `V8__web_capture_worker_heartbeat.sql`.

## Disposable local web fixture

The existing fictional Conduit Mini fixture is now a tiny local HTTP service:
- HTML route and links for route discovery.
- JavaScript module and API request for offline analyzer input.
- A read-only local API route.
- A deliberately delayed route for cancellation testing.

The Compose service is opt-in under `--profile web-capture`, has no published host port, and joins only the internal backend network. The browser worker is connected to that same internal network and the private capture network; local-lab mode does not use public egress.

## End-to-end smoke test

Run the smoke script from the browser-worker network namespace. The API deliberately has no host port published in the test topology:

```bash
docker compose --profile web-capture up -d --build api web-capture-worker egress-proxy web-corpus-fixture
docker compose exec -T web-capture-worker python -c "import urllib.request; urllib.request.urlopen('http://api:8080/actuator/health', timeout=2)"
docker compose cp scripts/phase9_e2e_smoke.py web-capture-worker:/tmp/phase9_e2e_smoke.py
docker compose exec -T web-capture-worker python /tmp/phase9_e2e_smoke.py --api http://api:8080/api/v1 --timeout 60
docker compose --profile web-capture down --volumes --remove-orphans
```

The smoke script registers short-lived local-only authorization records, queues a capture with offline analyzers and opt-in HAR, verifies a local-only analysis manifest and the privacy omissions in the downloaded HAR, then cancels an in-flight slow route and waits for terminal acknowledgement. Unit tests also verify that cancellation terminates a running analyzer process group.

The script does not contact a public target and must not be repointed to one.

## Upstream benchmark-source catalog

`benchmarks/catalog/upstream-corpus-sources.json` pins a small candidate list to immutable commit SHAs and records the repository-declared license and redistribution state:
- Juice Shop (MIT) and OVAA (BSD-2-Clause) are source candidates, not built/verified benchmark artifacts.
- MASTG is reference material under CC-BY-SA-4.0, not an executable APK corpus.
- MAS Crackmes (LGPL-3.0) remains blocked pending distribution/notice review.
- RealWorld has `NOASSERTION` license metadata at the recorded revision and is blocked pending explicit license confirmation.

No upstream source, app binary or generated artifact is bundled by this change. Artifact hashes and independently reviewed expected labels remain null until reproducible materialization/build and validation are performed.

## Boundaries still open

- Cloud/firewall egress policy, VM isolation and deployment secret management require deployment access.
- A total worker outage can delay recovery until the configured stale deadline; the scheduled sweep then terminalizes stale queued/running/cancellation-pending rows and deletes their abandoned workspace. Validate the configured timeout against the deployment's queue and execution budgets.
- Web-Check and Lighthouse remain separate network/measurement integrations.
- Complete source-known Android/web corpora and independent ground truth are not supplied by CI.
- Cold/warm cache experiments and cross-machine performance evaluation require controlled hosts.
