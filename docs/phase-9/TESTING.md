# Phase 9 testing guide

## Unit and regression checks

```bash
python -m pip install -r requirements-dev.txt -r worker/requirements.txt -r worker/requirements-web.txt
PYTHONPATH=worker python -m pytest worker/tests -q
python -m pytest tests -q
mvn -B -f backend/pom.xml verify
npm install --prefix frontend --no-audit --no-fund
npm run lint --prefix frontend
npm run build --prefix frontend
```

The new backend lifecycle tests cover queued/running/terminal state transitions, cancellation winning against late worker results, stale queued/running/cancellation-pending recovery outcomes, idempotent cancellation acknowledgement and rejection of invalid reopen transitions.

The new worker tests cover pre-launch cancellation, throttled worker-control polling, malformed control responses, cancellation during navigation, temporary-HAR cleanup and termination of an analyzer process group when a heartbeat reports cancellation. The cancellation test verifies that a temporary raw HAR is scrubbed and removed even when capture is interrupted, and that offline analysis does not start after cancellation.

## Local isolated Compose acceptance

Use ephemeral credentials. On a POSIX shell:

```bash
export POSTGRES_PASSWORD="$(openssl rand -hex 32)"
export REVERSE_LENS_WORKER_TOKEN="$(openssl rand -hex 32)"
export REVERSE_LENS_EGRESS_PROXY_TOKEN="$(openssl rand -hex 32)"
docker compose --profile web-capture up -d --build api web-capture-worker egress-proxy web-corpus-fixture
# Run the API readiness check and smoke script from the internal worker network.
docker compose exec -T web-capture-worker python -c "import urllib.request; urllib.request.urlopen('http://api:8080/actuator/health', timeout=2)"
docker compose cp scripts/phase9_e2e_smoke.py web-capture-worker:/tmp/phase9_e2e_smoke.py
docker compose exec -T web-capture-worker python /tmp/phase9_e2e_smoke.py --api http://api:8080/api/v1 --timeout 60
docker compose --profile web-capture down --volumes --remove-orphans
```

Expected assertions:
1. A short-lived authorization record is accepted only for `web-corpus-fixture:3000` in explicit local-training-lab mode.
2. Capture produces at least one page and an offline analysis manifest with `network_access: false`.
3. The optional HAR is downloadable and contains no request/response header values, cookies, query values, request bodies or response bodies.
4. A second capture is cancelled while the fixture is in its deliberately slow route; the worker acknowledges terminal `cancelled`.
5. Any raw temporary HAR is removed after the cancellation cleanup path.

The Compose fixture has no published port and is attached to the internal backend network only. It is intentionally not a public target.

## CI

The Phase 3 workflow includes a dedicated `web-e2e-smoke` job. It generates ephemeral database/worker/proxy credentials, starts the disposable profile, verifies API readiness from the browser-worker network namespace, copies and runs the smoke script inside that namespace (the API port is intentionally not published to the host), collects logs on failure and removes the stack/volumes in an `always()` cleanup step.

A green job proves the checked-in Docker/Compose implementation on a GitHub-hosted Linux runner. It does not prove the same external firewall behavior on a cloud deployment.
