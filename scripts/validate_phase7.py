#!/usr/bin/env python3
"""Validate Phase 7 readiness files and safe operational boundaries."""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_FILES = [
    "DEVELOPMENT_PLAN.md", "README.md", "SECURITY.md", "compose.yaml", ".env.example",
    *[f"docs/PHASE_{phase}_CHECKLIST.md" for phase in range(7)],
    *[f"docs/phase-{phase}/IMPLEMENTATION.md" for phase in range(1, 7)],
    "docs/phase-7/IMPLEMENTATION.md", "docs/phase-7/OPERATIONS_RUNBOOK.md",
    "docs/phase-7/ACCEPTANCE_MATRIX.md",
    *[f".github/workflows/phase{phase}-validation.yml" for phase in range(7)],
    "scripts/validate_phase0.py", "scripts/validate_phase6.py",
    "scripts/validate_phase7.py", "scripts/phase7_smoke.py",
    "tests/test_phase0_contracts.py", "tests/test_phase7_readiness.py",
    "worker/tests/test_security.py", "backend/pom.xml", "frontend/package.json",
]


def fail(message: str) -> None:
    raise ValueError(message)


def validate_compose() -> None:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    services, networks = compose.get("services", {}), compose.get("networks", {})
    for name in ("postgres", "redis", "api", "worker", "web", "web-capture-worker", "egress-proxy"):
        if name not in services:
            fail(f"Compose service missing: {name}")
    for name in ("backend", "capture-egress", "frontend"):
        if networks.get(name, {}).get("internal") is not True:
            fail(f"{name} network must remain internal")
    if set(services["worker"].get("networks", [])) != {"backend"}:
        fail("static worker must be attached only to backend")
    if set(services["web-capture-worker"].get("networks", [])) != {"backend", "capture-egress"}:
        fail("browser worker must use only backend plus internal capture-egress")
    if set(services["egress-proxy"].get("networks", [])) != {"capture-egress", "public-egress"}:
        fail("egress proxy must be the only service on public-egress")
    for name in ("web-capture-worker", "egress-proxy"):
        if "web-capture" not in services[name].get("profiles", []):
            fail(f"{name} must remain behind web-capture profile")
    if services["egress-proxy"].get("volumes"):
        fail("egress proxy must not mount workspace or host data")
    token = str(services["egress-proxy"].get("environment", {}).get("REVERSE_LENS_EGRESS_PROXY_TOKEN", ""))
    if not token.startswith("${"):
        fail("egress token must be environment-injected")
    for name in ("api", "worker", "web-capture-worker", "egress-proxy"):
        service = services[name]
        if service.get("read_only") is not True:
            fail(f"{name} root filesystem must be read-only")
        if "ALL" not in service.get("cap_drop", []):
            fail(f"{name} must drop all capabilities")
        if "no-new-privileges:true" not in service.get("security_opt", []):
            fail(f"{name} must enable no-new-privileges")
        if service.get("privileged") is True:
            fail(f"{name} must not be privileged")


def validate_workflow() -> None:
    path = ROOT / ".github/workflows/phase7-validation.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(workflow, dict) or not workflow.get("jobs"):
        fail("Phase 7 workflow is invalid or has no jobs")
    required = {"contracts", "worker-security", "backend", "frontend", "container-boundaries", "safe-smoke"}
    missing = required - set(workflow["jobs"])
    if missing:
        fail("Phase 7 workflow missing jobs: " + ", ".join(sorted(missing)))
    if workflow.get("permissions", {}).get("contents") != "read":
        fail("Phase 7 workflow must use least-privilege contents: read")
    serialized = path.read_text(encoding="utf-8")
    if "REVERSE_LENS_EGRESS_PROXY_TOKEN" in serialized:
        fail("Phase 7 CI must not configure public egress credentials")
    if "docker compose up" in serialized and "--profile web-capture" in serialized:
        fail("Phase 7 CI must not start the public web-capture profile")


def validate_boundaries() -> None:
    env = (ROOT / ".env.example").read_text(encoding="utf-8")
    if "REVERSE_LENS_RETENTION_ENABLED=false" not in env:
        fail("retention must remain disabled by default")
    security = (ROOT / "SECURITY.md").read_text(encoding="utf-8").lower()
    for phrase in ("disposable", "virtual machine", "firewall", "retention"):
        if phrase not in security:
            fail(f"SECURITY.md must document {phrase}")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    if "Phase 7" not in readme or "Phase 8" not in readme:
        fail("README must state Phase 7 status and Phase 8 remaining roadmap")


def main() -> int:
    try:
        missing = [path for path in REQUIRED_FILES if not (ROOT / path).is_file()]
        if missing:
            fail("required readiness files missing: " + ", ".join(missing))
        validate_compose()
        validate_workflow()
        validate_boundaries()
        print("Phase 7 readiness contracts passed.")
        return 0
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"phase7-validation: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
