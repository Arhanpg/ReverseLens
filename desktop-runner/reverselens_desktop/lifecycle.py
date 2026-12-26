"""Safe installation, publisher verification, graceful close, and conditional uninstall lifecycle."""
from __future__ import annotations

import logging
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .discovery import discover_processes
from .registry import DesktopTarget

log = logging.getLogger("reverselens.desktop-lifecycle")


class LifecycleError(RuntimeError):
    pass


# Explicit installation states required by Section 5.
INSTALL_ALREADY_INSTALLED = "already_installed"
INSTALL_BY_RUNNER = "installed_by_runner"
INSTALL_MANUAL_REQUIRED = "manual_install_required"
INSTALL_UNAVAILABLE = "install_unavailable"
INSTALL_FAILED = "install_failed"
INSTALL_LAUNCH_FAILED = "installed_launch_failed"


RunnerFn = Callable[[list[str], int], tuple[int, str]]


def default_run(command: list[str], timeout: int = 600) -> tuple[int, str]:
    """Execute an argument-array command without shell interpretation."""
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
            shell=False,
        )
        return result.returncode, (result.stdout + "\n" + result.stderr)[-20000:]
    except subprocess.TimeoutExpired:
        return 124, "command_timeout"
    except OSError as exc:
        return 127, f"{type(exc).__name__}: {exc}"


@dataclass
class SessionOwnership:
    """Tracks installation ownership so pre-existing apps are never uninstalled."""
    application_id: str
    package_id: str | None = None
    state: str = INSTALL_MANUAL_REQUIRED
    was_installed_before: bool = False
    installed_by_runner: bool = False
    was_running_before: bool = False
    publisher_verified: bool = False
    detected_publisher: str | None = None
    logs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "application_id": self.application_id,
            "package_id": self.package_id,
            "state": self.state,
            "was_installed_before": self.was_installed_before,
            "installed_by_runner": self.installed_by_runner,
            "was_running_before": self.was_running_before,
            "publisher_verified": self.publisher_verified,
            "detected_publisher": self.detected_publisher,
        }


def is_winget_available() -> bool:
    return shutil.which("winget") is not None


def check_winget_installed(package_id: str, run: RunnerFn = default_run) -> bool:
    code, output = run(
        ["winget", "list", "--id", package_id, "--exact", "--accept-source-agreements"],
        60,
    )
    return code == 0 and package_id.lower() in output.lower()


def verify_winget_metadata(
    package_id: str,
    expected_publisher: str | None,
    run: RunnerFn = default_run,
) -> dict[str, Any]:
    """Verify package metadata and publisher via `winget show --id ... --exact`."""
    code, output = run(
        ["winget", "show", "--id", package_id, "--exact", "--source", "winget", "--accept-source-agreements"],
        60,
    )
    if code != 0:
        return {
            "verified": False,
            "reason": "winget_show_failed",
            "exit_code": code,
            "output_tail": output[-1000:],
            "publisher": None,
        }
    publisher = None
    version = None
    for line in output.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("publisher:") and publisher is None:
            publisher = stripped.split(":", 1)[1].strip()
        elif stripped.lower().startswith("version:") and version is None:
            version = stripped.split(":", 1)[1].strip()
    if expected_publisher:
        if not publisher or expected_publisher.strip().lower() not in publisher.lower():
            return {
                "verified": False,
                "reason": "publisher_mismatch",
                "expected_publisher": expected_publisher,
                "publisher": publisher,
                "version": version,
            }
    return {
        "verified": True,
        "publisher": publisher,
        "version": version,
        "exit_code": code,
    }


def prepare_application(
    target: DesktopTarget,
    *,
    install_if_missing: bool = True,
    preinstalled_only: bool = False,
    run: RunnerFn = default_run,
    winget_available_fn: Callable[[], bool] = is_winget_available,
    discovery_fn: Callable[[list[str], list[str]], dict[str, Any]] | None = None,
) -> SessionOwnership:
    """Inspect initial installation state and install only when allowed and verified."""
    ownership = SessionOwnership(
        application_id=target.application_id,
        package_id=target.installation.package_id,
    )
    disc = discovery_fn or (lambda p, s: discover_processes(p, s))
    initial_proc = disc(list(target.processes.primary), list(target.processes.secondary))
    ownership.was_running_before = initial_proc["status"] in {"matched", "ambiguous"}

    if preinstalled_only or not target.installation.supports_winget:
        ownership.state = INSTALL_MANUAL_REQUIRED
        ownership.logs.append(
            f"{target.application_id}: using preinstalled-only mode (official method: "
            f"{target.installation.official_install_method})."
        )
        return ownership

    if not winget_available_fn():
        ownership.state = INSTALL_UNAVAILABLE
        ownership.logs.append("winget is unavailable on this host.")
        return ownership

    package_id = target.installation.package_id
    assert package_id is not None

    if check_winget_installed(package_id, run=run):
        ownership.was_installed_before = True
        ownership.state = INSTALL_ALREADY_INSTALLED
        ownership.logs.append(f"{package_id} was already installed before this session.")
        return ownership

    if not install_if_missing:
        ownership.state = INSTALL_MANUAL_REQUIRED
        ownership.logs.append(f"{package_id} is not installed and install_if_missing=False.")
        return ownership

    meta = verify_winget_metadata(package_id, target.installation.expected_publisher, run=run)
    ownership.detected_publisher = meta.get("publisher")
    ownership.publisher_verified = bool(meta.get("verified"))
    if not meta.get("verified"):
        ownership.state = INSTALL_FAILED
        ownership.logs.append(
            f"WinGet metadata verification failed for {package_id}: {meta.get('reason')} "
            f"(expected={target.installation.expected_publisher}, found={meta.get('publisher')})."
        )
        return ownership

    code, output = run(
        [
            "winget", "install", "--id", package_id, "--exact", "--source", "winget",
            "--accept-source-agreements", "--accept-package-agreements", "--disable-interactivity",
        ],
        900,
    )
    if code != 0:
        ownership.state = INSTALL_FAILED
        ownership.logs.append(f"WinGet install failed for {package_id} (exit={code}): {output[-1000:]}")
        return ownership

    if not check_winget_installed(package_id, run=run):
        ownership.state = INSTALL_FAILED
        ownership.logs.append(f"WinGet reported exit 0 for {package_id} but post-install check failed.")
        return ownership

    ownership.installed_by_runner = True
    ownership.state = INSTALL_BY_RUNNER
    ownership.logs.append(f"Installed {package_id} during this session (publisher={ownership.detected_publisher}).")
    return ownership


def launch_from_start_menu(target: DesktopTarget, run: RunnerFn = default_run) -> bool:
    """Launch an allowlisted application by its catalog Start Menu label."""
    label = target.installation.start_menu_label or target.display_name
    if not label:
        return False
    escaped = label.replace("'", "''")
    script = (
        f"$needle = [regex]::Escape('{escaped}'); "
        "$item = Get-StartApps | Where-Object { $_.Name -match $needle } | Select-Object -First 1; "
        "if ($null -eq $item) { exit 4 }; "
        "Start-Process explorer.exe -ArgumentList ('shell:AppsFolder\\' + $item.AppID);"
    )
    code, _ = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], 30)
    return code == 0


def request_graceful_close(
    process_names: list[str],
    *,
    timeout_seconds: int = 25,
    inventory_fn: Callable[[list[str]], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Request WM_CLOSE through UIA; never forcibly terminate a target process.

    Always checks whether any matching process is running BEFORE importing pywinauto
    so absent processes cleanly report status='closed' even on minimal hosts.
    """
    def _current_pids() -> set[int]:
        if inventory_fn is not None:
            return {int(item["pid"]) for item in inventory_fn(process_names) if item.get("pid")}
        disc = discover_processes(process_names)
        return {int(item["pid"]) for item in disc["processes"] if item.get("pid")}

    pids = _current_pids()
    if not pids:
        return {"status": "closed", "close_requests": 0, "remaining_pids": []}

    try:
        from pywinauto import Desktop
    except ImportError:
        return {
            "status": "manual_close_required",
            "reason": "pywinauto_unavailable",
            "remaining_pids": sorted(pids),
            "note": "pywinauto is unavailable to send a graceful close request. Close the application manually.",
        }

    close_requests = 0
    errors: list[str] = []
    try:
        for window in Desktop(backend="uia").windows():
            try:
                if window.process_id() in pids and window.is_visible():
                    window.close()  # Graceful close only; never kill.
                    close_requests += 1
            except Exception as exc:
                errors.append(type(exc).__name__)
    except Exception as exc:
        errors.append(type(exc).__name__)

    deadline = time.monotonic() + max(1, min(timeout_seconds, 60))
    remaining = pids
    while time.monotonic() < deadline:
        remaining = _current_pids()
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


def can_uninstall(
    target: DesktopTarget,
    ownership: SessionOwnership,
    *,
    keep_installed: bool,
    recorded_package_id: str | None,
    app_closed: bool,
) -> tuple[bool, str]:
    """Enforce all six mandatory safety conditions before running winget uninstall."""
    if ownership.was_installed_before:
        return False, "preinstalled_before_session"
    if not ownership.installed_by_runner:
        return False, "not_owned_by_session"
    if not target.installation.permits_uninstall:
        return False, "registry_disallows_uninstall"
    if keep_installed:
        return False, "kept_by_request"
    if not app_closed:
        return False, "manual_close_required"
    if not target.installation.package_id or recorded_package_id != target.installation.package_id:
        return False, "package_identity_mismatch"
    return True, "permitted"


def cleanup_application(
    target: DesktopTarget,
    ownership: SessionOwnership,
    *,
    keep_installed: bool = False,
    run: RunnerFn = default_run,
    close_fn: Callable[[list[str]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Close gracefully (only if session owns & did not inherit running process) and conditionally uninstall."""
    if ownership.was_installed_before:
        return {
            "status": "not_owned_by_session",
            "reason": "preinstalled_before_session",
            "uninstalled": False,
        }
    if not ownership.installed_by_runner:
        return {
            "status": "not_owned_by_session",
            "reason": "not_installed_by_runner",
            "uninstalled": False,
        }
    if keep_installed:
        return {
            "status": "kept_by_request",
            "reason": "keep_flag_set",
            "uninstalled": False,
        }
    if not target.installation.permits_uninstall:
        return {
            "status": "kept_by_policy",
            "reason": "registry_disallows_uninstall",
            "uninstalled": False,
        }

    if ownership.was_running_before:
        close_result = {
            "status": "manual_close_required",
            "reason": "target_was_running_before_session",
            "note": "The target process was already running before this session. It was left open; close it manually before uninstalling.",
        }
    elif close_fn is not None:
        close_result = close_fn(target.processes.all_names)
    else:
        close_result = request_graceful_close(target.processes.all_names)

    app_closed = close_result.get("status") == "closed"
    allowed, reason = can_uninstall(
        target,
        ownership,
        keep_installed=keep_installed,
        recorded_package_id=ownership.package_id,
        app_closed=app_closed,
    )
    if not allowed:
        return {
            "status": "manual_close_required" if reason == "manual_close_required" else reason,
            "reason": reason,
            "close_result": close_result,
            "uninstalled": False,
        }

    pkg_id = target.installation.package_id
    assert pkg_id is not None
    code, output = run(
        ["winget", "uninstall", "--id", pkg_id, "--exact", "--disable-interactivity"],
        600,
    )
    return {
        "status": "succeeded" if code == 0 else "failed",
        "exit_code": code,
        "uninstalled": code == 0,
        "package_id": pkg_id,
        "close_result": close_result,
        "details": output[-2000:],
    }
