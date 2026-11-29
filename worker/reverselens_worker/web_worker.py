from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

import redis
import requests

from .web_capture import CaptureCancelled, capture_web

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("reverselens.web-worker")


def control_state(api_url: str, token: str, run_id: str) -> dict:
    response = requests.get(
        f"{api_url.rstrip('/')}/internal/v1/web-captures/{run_id}/control",
        headers={"X-ReverseLens-Worker-Token": token},
        timeout=5,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("cancelled"), bool):
        raise RuntimeError("Capture control endpoint returned an invalid response.")
    return payload


def make_cancellation_check(api_url: str, token: str, run_id: str, interval_seconds: float = 1.0):
    """Return a throttled, fail-closed control poll for one active capture."""
    last_check = 0.0
    last_cancelled = False

    def should_cancel() -> bool:
        nonlocal last_check, last_cancelled
        now = time.monotonic()
        if last_check and now - last_check < interval_seconds:
            return last_cancelled
        state = heartbeat_state(api_url, token, run_id)
        last_check = now
        last_cancelled = bool(state["cancelled"])
        return last_cancelled

    return should_cancel


def heartbeat_state(api_url: str, token: str, run_id: str) -> dict:
    response = requests.post(
        f"{api_url.rstrip('/')}/internal/v1/web-captures/{run_id}/heartbeat",
        headers={"X-ReverseLens-Worker-Token": token},
        timeout=5,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("cancelled"), bool):
        raise RuntimeError("Capture heartbeat endpoint returned an invalid response.")
    return payload


def report(api_url: str, token: str, run_id: str, payload: dict) -> None:
    response = requests.put(
        f"{api_url.rstrip('/')}/internal/v1/web-captures/{run_id}",
        json=payload,
        headers={"X-ReverseLens-Worker-Token": token},
        timeout=20,
    )
    response.raise_for_status()


def main() -> None:
    root = Path(os.getenv("WORKSPACE_ROOT", "/workspace")).resolve()
    client = redis.Redis(
        host=os.getenv("REDIS_HOST", "redis"),
        port=int(os.getenv("REDIS_PORT", "6379")),
        password=os.getenv("REDIS_PASSWORD") or None,
        decode_responses=True,
        socket_timeout=30,
    )
    queue = os.getenv("WEB_QUEUE_NAME", "reverselens:web:capture")
    api_url = os.getenv("API_INTERNAL_URL", "http://api:8080")
    token = os.environ.get("REVERSE_LENS_WORKER_TOKEN")
    if not token:
        raise RuntimeError("REVERSE_LENS_WORKER_TOKEN is required for API status callbacks.")
    log.info("Web capture worker listening on %s", queue)

    while True:
        try:
            item = client.brpop(queue, timeout=5)
            if not item:
                continue
            job = json.loads(item[1])
            run_id = str(job["runId"])
            log.info("Starting Playwright capture run=%s target=%s", run_id, job.get("targetId"))
            try:
                initial_control = control_state(api_url, token, run_id)
                if initial_control["cancelled"]:
                    log.info("Skipping cancelled capture run=%s reason=%s", run_id, initial_control.get("reason"))
                    continue

                cancellation_check = make_cancellation_check(api_url, token, run_id)

                report(api_url, token, run_id, {"status": "running", "manifest": {}, "errorSummary": None})
                result = capture_web(job, root, cancellation_check=cancellation_check)
                manifest = result.get("manifest", {})
                error_summary = None
                if result.get("status") == "failed":
                    error_summary = "; ".join(manifest.get("warnings", []))[:4000] or "Browser capture failed."
                report(
                    api_url,
                    token,
                    run_id,
                    {"status": result["status"], "manifest": manifest, "errorSummary": error_summary},
                )
                log.info(
                    "Finished run=%s status=%s artifacts=%s",
                    run_id,
                    result["status"],
                    result["artifact_count"],
                )
            except CaptureCancelled as exc:
                log.info("Capture cancelled run=%s reason=%s", run_id, type(exc).__name__)
                try:
                    state = control_state(api_url, token, run_id)
                    if state.get("status") != "cancelled":
                        report(
                            api_url, token, run_id,
                            {"status": "cancelled", "manifest": {}, "errorSummary": str(exc)[:4000]},
                        )
                except requests.RequestException:
                    log.exception("Could not acknowledge cancellation for run=%s", run_id)
            except Exception as exc:
                log.exception("Web capture failed for run=%s", run_id)
                try:
                    report(
                        api_url,
                        token,
                        run_id,
                        {
                            "status": "failed",
                            "manifest": {},
                            "errorSummary": f"{type(exc).__name__}: {exc}"[:4000],
                        },
                    )
                except requests.RequestException:
                    log.exception("Could not report failure for run=%s", run_id)
        except (redis.RedisError, requests.RequestException, json.JSONDecodeError) as exc:
            log.error("Web worker infrastructure error: %s", exc)
            time.sleep(3)


if __name__ == "__main__":
    main()
