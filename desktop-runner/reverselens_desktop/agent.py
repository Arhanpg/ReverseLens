from __future__ import annotations

import logging
import os
import platform
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from .core import DesktopRunnerError, process_inventory, run_inspection

log = logging.getLogger("reverselens.desktop-agent")
ALLOWED_PACKAGES = {"ByteDance.CapCut", "Wondershare.Filmora", "BlenderFoundation.Blender"}


def _run(command: list[str], timeout: int = 600) -> tuple[int, str]:
    result = subprocess.run(command, capture_output=True, text=True, errors="replace",
                            timeout=timeout, check=False, shell=False)
    return result.returncode, (result.stdout + "\n" + result.stderr)[-20000:]


def _package_installed(package_id: str) -> bool:
    code, output = _run(["winget", "list", "--id", package_id, "--exact", "--accept-source-agreements"], 60)
    return code == 0 and package_id.lower() in output.lower()


def _install_if_missing(package_id: str) -> bool:
    if package_id not in ALLOWED_PACKAGES:
        raise DesktopRunnerError("Package ID is not in the desktop test allowlist.")
    if _package_installed(package_id):
        return False
    code, output = _run(["winget","install","--id",package_id,"--exact","--source","winget",
                         "--accept-source-agreements","--accept-package-agreements","--disable-interactivity"],900)
    if code != 0:
        raise DesktopRunnerError(f"WinGet install failed for {package_id}: {output[-2000:]}")
    return True


def _launch_from_start_menu(package_id: str) -> bool:
    # Resolve a known app label from the package allowlist; never execute display text as a command.
    app_labels = {
        "ByteDance.CapCut": "CapCut",
        "Wondershare.Filmora": "Filmora",
        "BlenderFoundation.Blender": "Blender",
    }
    label = app_labels.get(package_id)
    if not label:
        return False
    script = (
        "$needle = [regex]::Escape('" + label + "'); "
        "$item = Get-StartApps | Where-Object { $_.Name -match $needle } | Select-Object -First 1; "
        "if ($null -eq $item) { exit 4 }; "
        "Start-Process explorer.exe -ArgumentList ('shell:AppsFolder\\' + $item.AppID);"
    )
    code, _ = _run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],30)
    return code == 0


def _wait_for_processes(process_names: list[str], display_name: str, timeout: int = 180) -> list[dict[str, Any]]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = process_inventory(process_names)
        if found:
            return found
        time.sleep(2)
    raise DesktopRunnerError(
        f"{display_name} was not detected after launch. Open it manually on the Windows desktop "
        f"and retry. Expected processes: {', '.join(process_names)}"
    )


def _request_graceful_close(process_names: list[str], timeout_seconds: int = 25) -> dict:
    """Request WM_CLOSE through UIA; never terminate a target process."""
    try:
        from pywinauto import Desktop
    except ImportError:
        return {"status": "manual_close_required", "reason": "pywinauto_unavailable"}

    pids = {int(item["pid"]) for item in process_inventory(process_names) if item.get("pid")}
    if not pids:
        return {"status": "closed", "close_requests": 0, "remaining_pids": []}

    close_requests = 0
    errors = []
    try:
        for window in Desktop(backend="uia").windows():
            try:
                if window.process_id() in pids and window.is_visible():
                    window.close()  # Sends a graceful window-close request; it does not kill the process.
                    close_requests += 1
            except Exception as exc:
                errors.append(type(exc).__name__)
    except Exception as exc:
        errors.append(type(exc).__name__)

    deadline = time.monotonic() + max(1, min(timeout_seconds, 60))
    remaining = pids
    while time.monotonic() < deadline:
        remaining = {int(item["pid"]) for item in process_inventory(process_names) if item.get("pid")}
        if not remaining:
            return {"status": "closed", "close_requests": close_requests, "remaining_pids": []}
        time.sleep(1)

    return {
        "status": "manual_close_required",
        "close_requests": close_requests,
        "remaining_pids": sorted(remaining),
        "errors": errors[:20],
        "note": "The app did not exit after a graceful close request. Close it manually; ReverseLens did not kill it.",
    }


def process_job(job: dict, workspace: Path) -> dict:
    package_id = str(job.get("packageId",""))
    if package_id not in ALLOWED_PACKAGES:
        raise DesktopRunnerError("Desktop job contains an unsupported package identifier.")
    session_id = str(job["sessionId"])
    display_name = str(job.get("displayName","Desktop application"))
    process_names = [str(name) for name in job.get("processNames",[])]
    if not process_names or len(process_names) > 10:
        raise DesktopRunnerError("Desktop job has no valid process names.")
    duration = int(job.get("durationSeconds",12))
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
    allowed_engines = {"winapp-cli", "pywinauto", "pefile", "sysinternals-procmon"}
    if not engine_ids or len(engine_ids) > 4 or not set(engine_ids).issubset(allowed_engines):
        raise DesktopRunnerError("Desktop job contains invalid engine selections.")
    capture_procmon = bool(job.get("captureProcmon", False))
    if capture_procmon and "sysinternals-procmon" not in engine_ids:
        raise DesktopRunnerError("Procmon opt-in requires sysinternals-procmon in the engine list.")
    installed_here = False
    launched_by_session = False
    target_was_running_before = bool(process_inventory(process_names))
    manifest: dict[str, Any] = {}
    out = workspace / session_id
    out.mkdir(parents=True, exist_ok=False)
    try:
        if bool(job.get("installIfMissing",True)):
            installed_here = _install_if_missing(package_id)
        if not target_was_running_before:
            launched_by_session = _launch_from_start_menu(package_id)
        _wait_for_processes(process_names,display_name)
        manifest = run_inspection(display_name,process_names,out,duration,
                                   capture_procmon,engine_ids)
        engine_results = manifest.get("engine_results",{})
        states = [detail.get("status","partial") for detail in engine_results.values()
                  if isinstance(detail,dict)]
        status = "succeeded" if states and all(s=="succeeded" for s in states) else "partial"
        manifest["installed_by_this_session"] = installed_here
        manifest["application_uninstall_requested"] = bool(job.get("uninstallAfter",True))
        return {"status":status,"manifest":manifest,"hostLabel":platform.node(),"errorSummary":None}
    finally:
        if installed_here and bool(job.get("uninstallAfter",True)):
            close_result = _request_graceful_close(process_names) if not target_was_running_before else {
                "status": "manual_close_required",
                "note": "The target process was already running before this session. It was left open; close it manually before uninstalling.",
            }
            if close_result["status"] == "closed":
                code, output = _run(["winget","uninstall","--id",package_id,"--exact","--disable-interactivity"],600)
                manifest["application_uninstall"] = {
                    "status": "succeeded" if code == 0 else "failed",
                    "exit_code": code,
                    "details": output[-2000:],
                }
                if code != 0:
                    log.warning("Could not uninstall temporary package %s: %s",package_id,output[-1000:])
            else:
                manifest["application_uninstall"] = close_result
                log.warning("App %s needs a manual close before uninstall; no process was force-killed.",package_id)
        elif installed_here:
            manifest["application_uninstall"] = {"status": "kept_by_request"}
        else:
            manifest["application_uninstall"] = {"status": "not_owned_by_session"}


def run_agent(api_url: str, token: str, workspace: Path, poll_seconds: int = 5) -> None:
    if os.name != "nt":
        raise DesktopRunnerError("Desktop agent must run on Windows.")
    workspace.mkdir(parents=True,exist_ok=True)
    session = requests.Session()
    headers = {"X-ReverseLens-Worker-Token": token}
    endpoint = api_url.rstrip("/")
    log.info("ReverseLens desktop agent polling %s",endpoint)
    while True:
        try:
            response = session.get(endpoint+"/internal/v1/desktop/jobs/next",
                                    params={"waitSeconds":max(0,min(poll_seconds,10))},
                                    headers=headers,timeout=20)
            if response.status_code == 204:
                continue
            response.raise_for_status()
            job = response.json()
            session_id = str(job["sessionId"])
            try:
                session.put(endpoint+f"/internal/v1/desktop/sessions/{session_id}",
                    json={"status":"running","hostLabel":platform.node(),"manifest":{},"errorSummary":None},
                    headers=headers,timeout=20).raise_for_status()
                result = process_job(job,workspace)
            except Exception as exc:
                result = {"status":"failed","manifest":{},"hostLabel":platform.node(),
                          "errorSummary":f"{type(exc).__name__}: {exc}"[:4000]}
            session.put(endpoint+f"/internal/v1/desktop/sessions/{session_id}",
                json=result,headers=headers,timeout=40).raise_for_status()
        except (requests.RequestException, ValueError, KeyError) as exc:
            log.exception("Desktop worker communication error: %s",exc)
            time.sleep(3)
