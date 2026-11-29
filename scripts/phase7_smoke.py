#!/usr/bin/env python3
"""Safe local ReverseLens smoke checks; never enables public capture."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_HEALTH = "http://localhost:8080/actuator/health"
FRONTEND = "http://localhost:3000"


def request(url: str, *, actuator: bool = False, timeout: float = 5.0) -> dict:
    started = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            status = response.status
            body = response.read(2048).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        status, body = exc.code, exc.read(1024).decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"{url} unavailable: {type(exc).__name__}") from exc
    if status != 200:
        raise RuntimeError(f"{url} returned HTTP {status}, expected 200")
    if actuator:
        try:
            health = json.loads(body)
        except json.JSONDecodeError as exc:
            raise RuntimeError("API Actuator health endpoint returned invalid JSON.") from exc
        if health.get("status") != "UP":
            raise RuntimeError("API Actuator health is not UP.")
    return {"url": url, "status": status, "elapsed_ms": round((time.monotonic() - started) * 1000, 1)}


def static_checks() -> list[dict]:
    commands = [
        [sys.executable, "scripts/validate_phase0.py"],
        [sys.executable, "scripts/validate_phase6.py"],
        [sys.executable, "scripts/validate_phase7.py"],
        [sys.executable, "-m", "pytest", "tests", "-q"],
    ]
    results = []
    for command in commands:
        done = subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, check=False)
        results.append({"command": " ".join(command), "returncode": done.returncode,
                        "output_tail": done.stdout[-1000:]})
        if done.returncode:
            raise RuntimeError(f"command failed: {' '.join(command)}")
    return results


def compose_checks() -> list[dict]:
    if not shutil.which("docker"):
        raise RuntimeError("Docker CLI is not installed.")
    services = subprocess.run(
        ["docker", "compose", "ps", "--services", "--filter", "status=running"],
        cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if services.returncode:
        raise RuntimeError("Cannot inspect Compose services: " + services.stderr[-400:])
    running = set(services.stdout.splitlines())
    active_capture = running.intersection({"egress-proxy", "web-capture-worker"})
    if active_capture:
        raise RuntimeError("Public web-capture services are active; smoke harness refuses this stack.")
    for required in ("postgres", "redis", "api", "worker", "web"):
        if required not in running:
            raise RuntimeError(f"Compose service '{required}' is not running.")
    for service, command in (
        ("postgres", ["docker", "compose", "exec", "-T", "postgres", "pg_isready", "-U", "reverselens", "-d", "reverselens"]),
        ("redis", ["docker", "compose", "exec", "-T", "redis", "redis-cli", "ping"]),
    ):
        check = subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, check=False)
        expected = "accepting connections" if service == "postgres" else "PONG"
        if check.returncode or expected not in check.stdout:
            raise RuntimeError(f"{service} dependency health check failed: {(check.stdout + check.stderr)[-300:]}")
    return [request(API_HEALTH, actuator=True), request(FRONTEND)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--static", action="store_true")
    group.add_argument("--compose", action="store_true")
    args = parser.parse_args()
    try:
        results = static_checks() if args.static else compose_checks()
        print(json.dumps({"status": "passed", "mode": "static" if args.static else "compose",
                          "results": results}, indent=2))
        return 0
    except (RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, indent=2), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
