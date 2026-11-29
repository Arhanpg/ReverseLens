#!/usr/bin/env python3
"""Validate Phase 6 release, compose-network and repository hygiene contracts."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    "docs/phase-6/IMPLEMENTATION.md",
    "docs/phase-6/DEPLOYMENT.md",
    "docs/phase-6/BENCHMARK_PUBLICATION.md",
    "docs/phase-6/LICENSE_AUDIT.md",
    "docs/phase-6/TESTING.md",
    "docs/PHASE_6_CHECKLIST.md",
    "THIRD_PARTY_NOTICES_PHASE6.md",
    "schemas/benchmark-publication.schema.json",
    "tests/fixtures/example-benchmark-publication.json",
    "scripts/validate_benchmark_publication.py",
    "scripts/create_release_artifacts.py",
    ".github/workflows/phase6-validation.yml",
    ".github/workflows/release.yml",
]


def fail(message: str) -> None:
    raise ValueError(message)


def validate_compose() -> None:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    services = compose.get("services", {})
    networks = compose.get("networks", {})
    for name in ("worker", "web-capture-worker", "egress-proxy", "api", "web"):
        if name not in services:
            fail("compose.yaml is missing service " + name)
    if networks.get("backend", {}).get("internal") is not True:
        fail("backend network must be internal-only")
    if networks.get("capture-egress", {}).get("internal") is not True:
        fail("capture-egress network must be internal-only")
    if networks.get("public-egress", {}).get("internal") is True:
        fail("public-egress network must have external egress")
    if networks.get("frontend", {}).get("internal") is not True:
        fail("frontend network must not grant general Internet egress")

    worker_networks = set(services["worker"].get("networks", []))
    if worker_networks != {"backend"}:
        fail("static Android worker must be attached only to the internal backend network")
    browser_networks = set(services["web-capture-worker"].get("networks", []))
    if "public-egress" in browser_networks or "backend" not in browser_networks or "capture-egress" not in browser_networks:
        fail("browser worker must use backend + internal capture-egress only")
    proxy_networks = set(services["egress-proxy"].get("networks", []))
    if proxy_networks != {"capture-egress", "public-egress"}:
        fail("only the egress proxy may join the public-egress network")

    for name in ("api", "worker", "web-capture-worker", "egress-proxy"):
        service = services[name]
        if service.get("read_only") is not True:
            fail(name + " must have a read-only root filesystem")
        if "ALL" not in service.get("cap_drop", []):
            fail(name + " must drop Linux capabilities")
        if "no-new-privileges:true" not in service.get("security_opt", []):
            fail(name + " must enable no-new-privileges")
        if service.get("privileged") is True:
            fail(name + " must never run privileged")
        for volume in service.get("volumes", []):
            value = volume if isinstance(volume, str) else str(volume)
            if "/var/run/docker.sock" in value or "/run/docker.sock" in value:
                fail(name + " must not mount the Docker socket")

    if services["egress-proxy"].get("volumes"):
        fail("egress proxy must not mount workspace data or host paths")
    if services["web-capture-worker"].get("environment", {}).get("REVERSE_LENS_EGRESS_PROXY") != "http://egress-proxy:3128":
        fail("web capture worker must use the dedicated restricted proxy")
    token_value = str(services["egress-proxy"].get("environment", {}).get("REVERSE_LENS_EGRESS_PROXY_TOKEN", ""))
    if not token_value.startswith("$" + "{"):
        fail("egress proxy token must be injected from deployment environment, never hard-coded")


def validate_git_hygiene() -> None:
    completed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    paths = [value.decode("utf-8", errors="replace") for value in completed.stdout.split(bytes([0])) if value]
    forbidden_suffixes = (".apk", ".aab", ".apks", ".xapk", ".apkm", ".har", ".pcap", ".pcapng", ".pem", ".p12", ".pfx")
    forbidden_names = {".env", "id_rsa", "id_ed25519", "credentials.json", "service-account.json"}
    for value in paths:
        path = Path(value)
        if path.name in forbidden_names or (path.name.startswith(".env.") and path.name != ".env.example"):
            fail("tracked secret/config file is not permitted: " + value)
        if value.lower().endswith(forbidden_suffixes):
            fail("tracked private/analysis artifact is not permitted: " + value)
        disk_path = ROOT / value
        if disk_path.exists() and disk_path.is_file() and disk_path.stat().st_size > 25 * 1024 * 1024:
            fail("tracked file exceeds the 25 MiB source-repository limit: " + value)


def main() -> int:
    try:
        missing = [item for item in REQUIRED if not (ROOT / item).is_file()]
        if missing:
            fail("required Phase 6 files are missing: " + ", ".join(missing))
        validate_compose()
        validate_git_hygiene()
        print("Phase 6 release, network-isolation and repository-hygiene contracts passed.")
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print("phase6-validation: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
