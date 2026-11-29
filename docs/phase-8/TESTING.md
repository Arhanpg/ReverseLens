# Phase 8 testing guide

## Local Python checks

Install repository development and worker requirements, then run:

```bash
python -m pip install -r requirements-dev.txt -r worker/requirements.txt -r worker/requirements-web.txt
python scripts/validate_phase0.py
PYTHONPATH=worker python -m pytest worker/tests -q
python -m pytest tests -q
python scripts/summarize_web_benchmarks.py --help
```

The benchmark-statistics tests validate deterministic bootstrap results, minimum repetition count, null accuracy metrics and exclusion of unsuccessful runs. HAR tests use deliberately secret-bearing sample data and assert that headers, cookies, query material and request/response bodies are not present in the output.

## Docker image

```bash
docker build -t reverselens-web-worker:phase8 -f worker/Dockerfile.web ./worker
```

The Docker build installs the pinned analyzers, builds the Go Wappalyzergo adapter, installs the pinned local Retire.js signature database and verifies tool CLIs. It does not run a target scan.

## Backend and frontend

```bash
mvn -B -f backend/pom.xml verify
npm install --prefix frontend --no-audit --no-fund
npm run lint --prefix frontend
npm run build --prefix frontend
```

## Safe local acceptance

Use only a disposable local training target attached to the internal backend network. Register its exact host, path, port, authorization basis and expiry. Check the following:
- capture works without creating a HAR when the export checkbox is off;
- the opt-in HAR route returns only `redacted-capture.har`;
- raw temporary HAR is absent after normal completion;
- offline analysis manifests declare `network_access: false`;
- each analyzer report records its tool status and limitations;
- no reconstructed output is described as original source;
- public remote target capture remains unavailable unless the separately reviewed egress proxy/firewall is deployed.

The repository's CI Compose configuration check and image builds are not proof of a deployed firewall or full UI-to-worker acceptance.
