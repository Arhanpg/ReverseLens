# Phase 6 testing guide

## Contract, release and publication checks

~~~bash
python -m pip install -r requirements-dev.txt
python scripts/validate_phase0.py
python scripts/validate_phase6.py
python -m pytest tests -q
python scripts/validate_benchmark_publication.py --input tests/fixtures/example-benchmark-publication.json
~~~

The publication fixture is metadata-only and must not be interpreted as a benchmark result.

## Worker security and resource tests

~~~bash
python -m pip install -r worker/requirements.txt -r worker/requirements-web.txt -r requirements-dev.txt
PYTHONPATH=worker python -m pytest worker/tests -q
~~~

Coverage includes ZIP entry limits, compression ratio, duplicate names, symlink entries, archive path traversal, isolated concurrent extraction, DNS private/mixed-answer rejection, proxy authentication/allowlist binding, output-capture truncation and process-group cleanup.

## Backend, frontend and container verification

~~~bash
mvn -B -f backend/pom.xml verify
npm install --prefix frontend --no-audit --no-fund
npm run lint --prefix frontend
npm run build --prefix frontend
docker compose --profile web-capture config --quiet
docker build -t reverselens-worker:phase6 ./worker
docker build -t reverselens-web-worker:phase6 -f worker/Dockerfile.web ./worker
docker build -t reverselens-egress-proxy:phase6 -f worker/Dockerfile.egress ./worker
~~~

## Local egress proxy smoke test

Set REVERSE_LENS_EGRESS_PROXY_TOKEN in .env to a cryptographically random value of at least 32 characters. Start the opt-in stack:

~~~bash
docker compose --profile web-capture up --build
~~~

Register only a domain you own or have written permission to assess. Confirm that the browser worker can reach the API/Redis but cannot directly reach public Internet destinations. Confirm that public HTTPS navigation works through the gateway, an unauthorized CONNECT hostname is rejected, and a local-lab target remains on the internal-only network. Inspect the network policy outside the application for packet-level assurance.

The proxy validates CONNECT host/port and pins the outbound TCP socket to a public numeric IP; it cannot inspect encrypted URL paths. Playwright route enforcement validates exact hosts, path prefixes and GET/HEAD methods. Additional network/firewall restrictions are required for deployment assurance.

## Manual destructive-operation acceptance

Use disposable synthetic records and data:
1. Create an Android target and terminal run; delete the run and verify its workspace and annotations disappear.
2. Attempt to delete a target with queued/running executions; confirm refusal. Complete the work, delete the target and verify input/run directories disappear.
3. Create a web target/capture; revoke the target and verify a new capture is rejected.
4. Delete a terminal capture and verify its workspace is removed.
5. Keep retention disabled and verify no records are purged.
6. In a disposable environment, enable retention with a short test interval and confirm only terminal, expired records are removed.

Do not run retention against valuable workspaces until backup/restore and deletion policy are approved.
