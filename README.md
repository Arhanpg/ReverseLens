# ReverseLens

**Unified Android & Web Reverse Engineering Workbench**

ReverseLens is an open-source, local-first workbench for authorized Android artifact and web client analysis. It orchestrates specialist tools, preserves separate outputs, normalizes evidence, supports capability-aware benchmarking and provides an evidence-linked analysis dossier.

> ReverseLens inspects client-visible artifacts. It does not recover server-side source code, private databases or hidden backend logic from an APK or public website.

## Project status
**Phases 0–6 are merged into main. Phase 7 — End-to-end operational readiness — is being implemented on a dedicated PR branch. Phase 8 — product expansion and research-grade benchmark corpus — remains planned.**

The current project includes a Spring Boot/PostgreSQL/Flyway/Redis control plane, isolated Python workers, Android specialists, authorization-scoped browser capture, capability-aware benchmarks, evidence-linked reports, a Next.js analysis workbench, and Phase 6 archive/process/network/quota/release hardening.

## Phase 7: operational readiness
Phase 7 adds deterministic repository/configuration checks, a safe local smoke harness, an expanded validation workflow, explicit human acceptance boundaries and operator runbooks.

- [Phase 7 implementation](docs/phase-7/IMPLEMENTATION.md)
- [Operations runbook](docs/phase-7/OPERATIONS_RUNBOOK.md)
- [Acceptance matrix](docs/phase-7/ACCEPTANCE_MATRIX.md)
- [Phase 7 checklist](docs/PHASE_7_CHECKLIST.md)
- [Master development plan](DEVELOPMENT_PLAN.md)

## Safe local validation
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

The optional web-capture Compose profile must not be started for routine smoke checks. Public capture requires explicit authorization, a separate proxy token, and independent deployment firewall validation.

## Operational safety
- Analyze only artifacts and URLs you own or are authorized to assess.
- Do not bypass authentication, paywalls, anti-bot protections, rate limits or technical controls.
- Use disposable, patched virtual machines for unknown or hostile binaries; containers alone are not a hostile-sample VM boundary.
- Keep public browser egress disabled unless the restricted proxy and platform firewall have been independently validated.
- Keep retention disabled until backup/restore and deletion policy have been tested.
- Do not publish benchmark metrics without source-known data, verified ground truth and repeated measurements.
- Treat dependency/license reports as inputs to human review, not legal opinions.

See the Phase 7 runbook for startup, health checks, diagnostics, backup/restore and shutdown.
