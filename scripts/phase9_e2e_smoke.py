#!/usr/bin/env python3
"""Run an end-to-end, disposable local Web Lab workflow against Conduit Mini.

Requires the Compose stack started with --profile web-capture. No public target
is contacted. The script registers short-lived local-lab authorization records,
verifies redacted HAR/offline analysis, and tests active capture cancellation.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

DEFAULT_API = "http://localhost:8080/api/v1"
FIXTURE_HOST = "web-corpus-fixture"
FIXTURE_PORT = 3000


def _request(session: requests.Session, method: str, url: str, **kwargs):
    response = session.request(method, url, timeout=kwargs.pop("timeout", 10), **kwargs)
    if not response.ok:
        raise RuntimeError(f"{method} {url} failed with HTTP {response.status_code}: {response.text[:500]}")
    return response


def _register(session: requests.Session, api: str, url: str, label: str) -> dict:
    expiry = datetime.now(timezone.utc) + timedelta(minutes=15)
    payload = {
        "displayName": label,
        "url": url,
        "authorizationBasis": "local_training_lab",
        "authorizationReference": "ReverseLens Phase 9 disposable Compose fixture",
        "authorizationConfirmed": True,
        "authorizationExpiresAt": expiry.isoformat(),
        "allowedHosts": [FIXTURE_HOST],
        "allowedPathPrefixes": ["/"],
        "allowedPorts": [FIXTURE_PORT],
        "maxRequests": 80,
        "maxPages": 10,
        "maxSavedJavaScriptBytes": 2_000_000,
        "maxDurationSeconds": 120,
        "localLab": True,
    }
    response = _request(session, "POST", api + "/web-targets", json=payload)
    return response.json()


def _queue(session: requests.Session, api: str, target_id: str, include_har: bool, analyzers: bool) -> dict:
    response = _request(
        session, "POST",
        api + f"/web-targets/{target_id}/captures",
        params={"includeHar": str(include_har).lower(), "runAnalyzers": str(analyzers).lower()},
    )
    return response.json()


def _wait_for_capture(session: requests.Session, api: str, target_id: str, capture_id: str,
                      expected: set[str], timeout_seconds: int = 45) -> dict:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        rows = _request(session, "GET", api + f"/web-targets/{target_id}/captures").json()
        capture = next((item for item in rows if item["id"] == capture_id), None)
        if capture and capture["status"] in expected:
            return capture
        time.sleep(0.5)
    raise TimeoutError(f"Capture {capture_id} did not reach one of {sorted(expected)}.")


def _verify_redacted_har(session: requests.Session, api: str, capture_id: str) -> None:
    response = _request(session, "GET", api + f"/web-captures/{capture_id}/har")
    document = response.json()
    log = document.get("log", {})
    assert isinstance(log.get("entries"), list), "Redacted HAR is missing log.entries"
    for entry in log["entries"]:
        request = entry.get("request", {})
        response_data = entry.get("response", {})
        assert request.get("headers", []) == [], "Request header values must not be exported"
        assert response_data.get("headers", []) == [], "Response header values must not be exported"
        assert request.get("cookies", []) == [], "Request cookies must not be exported"
        assert response_data.get("cookies", []) == [], "Response cookies must not be exported"
        assert "postData" not in request, "Request body must not be exported"
        assert "text" not in response_data.get("content", {}), "Response body must not be exported"
        assert "queryString" not in request, "Query parameters must not be exported"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default=os.getenv("REVERSE_LENS_API_URL", DEFAULT_API))
    parser.add_argument("--timeout", type=int, default=45)
    args = parser.parse_args()
    api = args.api.rstrip("/")
    session = requests.Session()

    # First prove capture -> evidence workspace -> local-only analyzer manifest -> HAR.
    target = _register(session, api, f"http://{FIXTURE_HOST}:{FIXTURE_PORT}/", "Phase 9 Conduit Mini")
    capture = _queue(session, api, target["id"], include_har=True, analyzers=True)
    capture_id = capture["id"]
    finished = _wait_for_capture(
        session, api, target["id"], capture_id,
        {"succeeded", "partial"}, args.timeout,
    )
    manifest = finished.get("manifest") or {}
    assert manifest.get("pages_captured", 0) >= 1, "No fixture pages were captured"
    assert manifest.get("har_exported") is True, "Opt-in redacted HAR was not generated"
    analysis = manifest.get("offline_analysis")
    assert isinstance(analysis, dict), "Offline analyzer manifest is missing"
    assert analysis.get("network_access") is False, "Offline analyzers must declare network_access=false"
    assert analysis.get("analysis_mode") == "offline_captured_artifacts_only"
    _verify_redacted_har(session, api, capture_id)

    # Then cancel a deliberately slow in-flight local route and wait for the
    # browser worker to close its context and acknowledge terminal cancellation.
    slow_target = _register(
        session, api, f"http://{FIXTURE_HOST}:{FIXTURE_PORT}/slow", "Phase 9 cancellation fixture"
    )
    slow_capture = _queue(session, api, slow_target["id"], include_har=True, analyzers=False)
    slow_id = slow_capture["id"]
    deadline = time.monotonic() + 15
    running = False
    while time.monotonic() < deadline:
        rows = _request(session, "GET", api + f"/web-targets/{slow_target['id']}/captures").json()
        item = next((row for row in rows if row["id"] == slow_id), None)
        if item and item["status"] == "running":
            running = True
            break
        if item and item["status"] in {"failed", "cancelled", "succeeded", "partial"}:
            break
        time.sleep(0.2)
    if running:
        _request(session, "POST", api + f"/web-captures/{slow_id}/cancel")
        cancelled = _wait_for_capture(
            session, api, slow_target["id"], slow_id, {"cancelled"}, args.timeout
        )
        assert cancelled["status"] == "cancelled"
        if (cancelled.get("manifest") or {}).get("har_exported"):
            _verify_redacted_har(session, api, slow_id)
    else:
        raise AssertionError("Slow fixture never entered running state; cancellation could not be exercised.")

    print(json.dumps({
        "status": "passed",
        "capture_id": capture_id,
        "cancelled_capture_id": slow_id,
        "pages_captured": manifest.get("pages_captured"),
        "offline_analyzer_tools": sorted((analysis.get("tools") or {}).keys()),
    }, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"phase9-e2e-smoke: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
