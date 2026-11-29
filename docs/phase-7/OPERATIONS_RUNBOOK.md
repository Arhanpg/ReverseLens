# ReverseLens operations runbook

## 1. Safe defaults

This guide is for single-user local development, not a production cloud hardening recipe. CI and the static smoke harness do not enable public web capture, import browser credentials, or process hostile APKs.

Use only user-owned artifacts, explicitly authorized targets and synthetic/local training fixtures. Keep the public capture profile off unless the restricted proxy and deployment firewall are both independently validated.

## 2. Prerequisites

- Docker Engine with Compose v2.
- Java 21, Node.js 22/npm and Python 3.12.
- Linux for exact POSIX worker resource-limit tests.
- Patched disposable VM for unknown binary samples.

## 3. Configuration

Copy `.env.example` to a local `.env` and replace placeholders with independent high-entropy values. Never commit `.env`. Generate a random value with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Use separate secrets for PostgreSQL, API/worker authentication and the egress gateway. The proxy token must be a separate value of at least 32 characters. Keep `REVERSE_LENS_RETENTION_ENABLED=false` until backup/restore and deletion behavior have been exercised. Do not start the `web-capture` profile in routine smoke tests.

## 4. Start the stack

```bash
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

The default stack contains PostgreSQL, Redis, API, static analyzer worker and frontend. Browser worker and egress proxy are opt-in. Local URLs:
- UI: `http://localhost:3000`
- API: `http://localhost:8080`
- Actuator: `http://localhost:8080/actuator/health`

Never expose PostgreSQL, Redis or workers to an untrusted network.

## 5. Readiness and smoke

```bash
python scripts/validate_phase7.py
python scripts/phase7_smoke.py --static
```

For a running local stack:

```bash
python scripts/phase7_smoke.py --compose
```

Compose smoke sends local health/readiness requests only. It does not create targets, upload APKs or initiate browser capture. It exits nonzero on missing Docker, services, unhealthy dependencies, active capture profile or unhealthy endpoint.

## 6. Full validation suite

```bash
python -m pip install -r requirements-dev.txt
python scripts/validate_phase0.py
python scripts/validate_phase6.py
python scripts/validate_phase7.py
python -m pytest tests -q
python -m pip install -r worker/requirements.txt -r worker/requirements-web.txt
PYTHONPATH=worker python -m pytest worker/tests -q
mvn -B -f backend/pom.xml verify
npm install --prefix frontend --no-audit --no-fund
npm run lint --prefix frontend
npm run build --prefix frontend
docker compose config --quiet
```

## 7. Troubleshooting

| Symptom | Checks |
|---|---|
| API unavailable | `docker compose ps`, `docker compose logs api`, PostgreSQL/Redis health, Flyway startup |
| Frontend unavailable | `docker compose logs web`, frontend build, port 3000, API base URL |
| Worker idle | Redis health, queue name, internal API URL, matching worker token |
| Upload rejected | Authorization confirmation, file size, archive validation, quota and workspace permissions |
| Run remains queued | Worker service, Redis queue, quota limits, API logs |
| Capture unavailable | Expected unless profile/proxy/token/firewall are deliberately configured; check expiry and exact allowlist |
| Disk growth | Workspace/DB/Redis volume usage; retention disabled by default; never delete active workspace manually |
| Release packaging fails | Tag format, dependency install, clean worktree and SHA256SUMS |

Redact secrets, cookies, private URLs, captures and proprietary file names before sharing logs.

## 8. Backup and restore

Before enabling retention or using valuable data:
1. Stop writes and record application commit/version.
2. Back up PostgreSQL with `pg_dump` and Redis using its persistence procedure.
3. Back up the analysis workspace volume separately; DB metadata does not restore raw evidence.
4. Store backups encrypted and off-host.
5. Test restore in an isolated network-disabled environment.
6. Verify sample target/run/execution/artifact hash/dossier.
7. Record restore time, data-loss window, operator and date.

Example PostgreSQL export (do not put passwords in shell history):

```bash
docker compose exec -T postgres pg_dump -U reverselens -d reverselens > reverselens.sql
```

Compose volume backup is platform-specific. A database dump does not include workspace evidence files.

## 9. Upgrade and release

Read release notes and migrations before upgrading. Back up DB and workspace before Flyway migrations. Verify exact source/image commit and checksums. Generate a complete transitive/container SBOM from deployed image digests before redistribution; current helper covers direct dependency declarations only. Human-review licenses of all bundled tools/dependencies. Never publish benchmark scores from fictional fixtures or unverified ground truth.

## 10. Safe shutdown

```bash
docker compose down
```

This preserves named volumes. `docker compose down --volumes` is destructive: use only after verifying backup/deletion policy and confirming no jobs are active.
