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
- The browser worker checks control state before capture, before browser navigation and when handling requests. It polls at most once per second from browser callbacks.
- The cancellation latency is bounded by the current Playwright navigation/operation timeout plus the control-poll interval; the proxy tunnel itself also retains its existing timeout/byte ceilings.
- A cancelled capture still closes its browser context. When HAR was explicitly requested, the temporary raw HAR is scrubbed and deleted; offline analyzers are skipped after cancellation.
- `cancel_requested` remains counted against global and per-target active quotas until the worker acknowledges cancellation. A crashed worker can still leave a run pending; a durable worker lease/reaper is a separate remaining hardening task.

Database migration: `V7__web_capture_cancellation.sql`.

## Disposable local web fixture

The existing fictional Conduit Mini fixture is now a tiny local HTTP service:
- HTML route and links for route discovery.
- JavaScript module and API request for offline analyzer input.
- A read-only local API route.
- A deliberately delayed route for cancellation testing.

The Compose service is opt-in under `--profile web-capture`, has no published host port, and joins only the internal backend network. The browser worker is connected to that same internal network and the private capture network; local-lab mode does not use public egress.

## End-to-end smoke test

Run:

```bash
docker compose --profile web-capture up -d --build api web-capture-worker egress-proxy web-corpus-fixture
python -m pip install requests
python scripts/phase9_e2e_smoke.py --timeout 60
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
- A worker crash during a running capture can leave a stale active row; this branch implements explicit user cancellation but not a complete lease/recovery reaper.
- Web-Check and Lighthouse remain separate network/measurement integrations.
- Complete source-known Android/web corpora and independent ground truth are not supplied by CI.
- Cold/warm cache experiments and cross-machine performance evaluation require controlled hosts.
