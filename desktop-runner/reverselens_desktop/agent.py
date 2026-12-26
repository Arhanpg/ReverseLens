"""Registry-driven Windows desktop host agent for ReverseLens API jobs."""
from __future__ import annotations

import logging
import os
import platform
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from .core import ALLOWED_ENGINE_IDS, DesktopRunnerError, process_inventory, run_inspection
from .discovery import wait_for_target_processes
from .lifecycle import (
    cleanup_application,
    launch_from_start_menu,
    prepare_application,
    request_graceful_close,
)
from .registry import DesktopTarget, load_catalog

log = logging.getLogger("reverselens.desktop-agent")

# Dynamically populated from desktop_targets.yaml (no hardcoded duplicate list).
ALLOWED_PACKAGES: set[str] = load_catalog().allowed_package_ids()


def _resolve_job_target(job: dict[str, Any]) -> DesktopTarget:
    catalog = load_catalog()
    app_id = job.get("applicationId")
    package_id = str(job.get("packageId") or "").strip()
    if isinstance(app_id, str) and app_id.strip():
        try:
            target = catalog.get(app_id.strip())
        except KeyError as exc:
            raise DesktopRunnerError(str(exc)) from exc
        if package_id and target.installation.package_id and package_id != target.installation.package_id:
            raise DesktopRunnerError("Desktop job packageId does not match the registered applicationId.")
        return target
    if package_id:
        try:
            return catalog.get(package_id)
        except KeyError as exc:
            raise DesktopRunnerError("Desktop job contains an unsupported package identifier.") from exc
    raise DesktopRunnerError("Desktop job must provide applicationId or a registered packageId.")


def _request_graceful_close(process_names: list[str], timeout_seconds: int = 25) -> dict[str, Any]:
    """Backward-compatible helper delegating to lifecycle.request_graceful_close."""
    return request_graceful_close(
        process_names,
        timeout_seconds=timeout_seconds,
        inventory_fn=process_inventory,
    )


def process_job(job: dict[str, Any], workspace: Path) -> dict[str, Any]:
    target = _resolve_job_target(job)
    session_id = str(job["sessionId"])
    display_name = str(job.get("displayName") or target.display_name)
    raw_processes = [str(name) for name in (job.get("processNames") or []) if str(name).strip()]
    process_names = raw_processes or list(target.processes.primary)
    if not process_names or len(process_names) > 10:
        raise DesktopRunnerError("Desktop job has no valid process names.")

    duration = int(job.get("durationSeconds", 12))
    if not 1 <= duration <= 180:
        raise DesktopRunnerError("Desktop job duration is outside the permitted range.")

    expiry_text = str(job.get("authorizationExpiresAt", ""))
    try:
        expiry = datetime.fromisoformat(expiry_text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise DesktopRunnerError("Desktop job is missing a valid authorization expiry.") from exc
    if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc):
        raise DesktopRunnerError("Desktop target authorization has expired; refusing install or inspection.")

    engine_ids = [str(value) for value in job.get("engineIds", [])]
    if not engine_ids or len(engine_ids) > 4 or not set(engine_ids).issubset(ALLOWED_ENGINE_IDS):
        raise DesktopRunnerError("Desktop job contains invalid engine selections.")

    capture_procmon = bool(job.get("captureProcmon", False))
    if capture_procmon and "sysinternals-procmon" not in engine_ids:
        raise DesktopRunnerError("Procmon opt-in requires sysinternals-procmon in the engine list.")

    preinstalled_only = bool(job.get("preinstalledOnly", False)) or not target.installation.supports_winget
    install_if_missing = bool(job.get("installIfMissing", True)) and not preinstalled_only
    uninstall_after = bool(job.get("uninstallAfter", True))

    out = workspace / target.application_id / session_id
    out.mkdir(parents=True, exist_ok=False)

    ownership = prepare_application(
        target,
        install_if_missing=install_if_missing,
        preinstalled_only=preinstalled_only,
    )
    launch_logs: list[str] = []
    manifest: dict[str, Any] = {}
    cleanup_result: dict[str, Any] = {"status": "not_performed"}
    try:
        if ownership.state in {"install_failed", "install_unavailable"}:
            raise DesktopRunnerError(
                f"Application preparation failed ({ownership.state}): {'; '.join(ownership.logs)}"
            )
        if not ownership.was_running_before:
            launched = launch_from_start_menu(target)
            launch_logs.append(
                f"Start menu launch attempted for {target.display_name}: {'succeeded' if launched else 'fallback_to_manual'}"
            )
        disc = wait_for_target_processes(
            process_names,
            list(target.processes.secondary),
            display_name=display_name,
        )
        if disc["status"] == "not_found":
            ownership.state = "installed_launch_failed" if ownership.installed_by_runner else ownership.state
            raise DesktopRunnerError(
                f"{display_name} was not detected after launch. Open it manually on the Windows desktop "
                f"and retry. Expected processes: {', '.join(process_names)}"
            )

        manifest = run_inspection(
            display_name,
            process_names,
            out,
            duration,
            capture_procmon,
            engine_ids,
            application_id=target.application_id,
            package_id=target.installation.package_id,
            secondary_process_names=list(target.processes.secondary),
            session_id=session_id,
            installation_state_before=ownership.state,
            installed_by_runner=ownership.installed_by_runner,
            installation_logs=ownership.logs,
            launch_logs=launch_logs,
        )
        engine_results = manifest.get("engine_results", {})
        states = [
            detail.get("status", "partial")
            for detail in engine_results.values()
            if isinstance(detail, dict)
        ]
        status = "succeeded" if states and all(s == "succeeded" for s in states) else "partial"
        manifest["installed_by_this_session"] = ownership.installed_by_runner
        manifest["application_uninstall_requested"] = uninstall_after
        return {"status": status, "manifest": manifest, "hostLabel": platform.node(), "errorSummary": None}
    finally:
        cleanup_result = cleanup_application(
            target,
            ownership,
            keep_installed=not uninstall_after,
        )
        manifest["cleanup_result"] = cleanup_result
        manifest["application_uninstall"] = cleanup_result


def run_agent(api_url: str, token: str, workspace: Path, poll_seconds: int = 5) -> None:
    if os.name != "nt":
        raise DesktopRunnerError("Desktop agent must run on Windows.")
    workspace.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    headers = {"X-ReverseLens-Worker-Token": token}
    endpoint = api_url.rstrip("/")
    log.info("ReverseLens desktop agent polling %s", endpoint)
    while True:
        try:
            response = session.get(
                endpoint + "/internal/v1/desktop/jobs/next",
                params={"waitSeconds": max(0, min(poll_seconds, 10))},
                headers=headers,
                timeout=20,
            )
            if response.status_code == 204:
                continue
            response.raise_for_status()
            job = response.json()
            session_id = str(job["sessionId"])
            try:
                session.put(
                    endpoint + f"/internal/v1/desktop/sessions/{session_id}",
                    json={"status": "running", "hostLabel": platform.node(), "manifest": {}, "errorSummary": None},
                    headers=headers,
                    timeout=20,
                ).raise_for_status()
                result = process_job(job, workspace)
            except Exception as exc:
                result = {
                    "status": "failed",
                    "manifest": {},
                    "hostLabel": platform.node(),
                    "errorSummary": f"{type(exc).__name__}: {exc}"[:4000],
                }
            session.put(
                endpoint + f"/internal/v1/desktop/sessions/{session_id}",
                json=result,
                headers=headers,
                timeout=40,
            ).raise_for_status()
        except (requests.RequestException, ValueError, KeyError) as exc:
            log.exception("Desktop worker communication error: %s", exc)
            time.sleep(3)
