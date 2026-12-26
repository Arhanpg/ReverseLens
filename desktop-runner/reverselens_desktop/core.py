from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

from .discovery import discover_processes
from .evidence import (
    collect_evidence_inventory,
    generate_session_id,
    write_json,
    write_session_log,
    write_session_reports,
)

PROCMon_MINIMUM_BUILD = 22000
MAX_UIA_ELEMENTS = 5000
MAX_MODULES = 300
ALLOWED_ENGINE_IDS = frozenset({"winapp-cli", "pywinauto", "pefile", "sysinternals-procmon"})


class DesktopRunnerError(RuntimeError):
    pass


def is_windows() -> bool:
    return os.name == "nt"


def windows_major_version() -> int | None:
    return int(sys.getwindowsversion().major) if is_windows() else None


def windows_build_number() -> int | None:
    return int(sys.getwindowsversion().build) if is_windows() else None


def find_executable(*names: str) -> str | None:
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def run_command(command: list[str], timeout: int = 60) -> dict[str, Any]:
    """Run an argument-array command without shell interpretation."""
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
        return {
            "command": command,
            "return_code": result.returncode,
            "stdout": result.stdout[-500_000:],
            "stderr": result.stderr[-100_000:],
        }
    except subprocess.TimeoutExpired:
        return {
            "command": command,
            "return_code": 124,
            "stdout": "",
            "stderr": "command_timeout",
        }
    except OSError as exc:
        return {
            "command": command,
            "return_code": 127,
            "stdout": "",
            "stderr": f"{type(exc).__name__}: {exc}",
        }


def process_inventory(process_names: list[str]) -> list[dict[str, Any]]:
    """Return exact-matched processes sorted by PID (backward-compatible helper)."""
    result = discover_processes(process_names, include_tree=False)
    return result["processes"]


def _safe_name(value: str) -> str:
    result = "".join(ch for ch in value if ch.isalnum() or ch in "-_.+ ").strip("._ ")
    if not result or len(result) > 80:
        raise DesktopRunnerError("Unsafe or empty output name.")
    return result


def _version(executable: str) -> str | None:
    result = run_command([executable, "--version"], timeout=15)
    line = (result.get("stdout") or result.get("stderr") or "").strip().splitlines()
    return line[0][:200] if line else None


def _try_write_json_stdout(raw_stdout: str, target_path: Path) -> bool:
    stripped = (raw_stdout or "").strip()
    if not stripped:
        return False
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        return False
    target_path.write_text(json.dumps(parsed, indent=2), encoding="utf-8")
    return True


def winapp_capture(process_name: str, output_dir: Path, duration_seconds: int) -> dict[str, Any]:
    exe = find_executable("winapp.exe", "winapp")
    if not exe:
        return {"status": "unavailable", "reason": "winapp_cli_not_installed"}
    output_dir.mkdir(parents=True, exist_ok=True)
    app = _safe_name(process_name)
    screenshot_path = output_dir / "screenshot.png"
    recording_path = output_dir / "recording.mp4"
    commands = {
        "status": [exe, "ui", "status", "-a", app, "--json"],
        "inspect": [exe, "ui", "inspect", "-a", app, "--depth", "8", "--json"],
        "screenshot": [exe, "ui", "screenshot", "-a", app, "--output", str(screenshot_path), "--json"],
        "record": [
            exe, "ui", "record", "-a", app,
            "--duration-sec", str(max(1, min(duration_seconds, 60))),
            "--fps", "10", "--max-edge", "1600",
            "--output", str(recording_path), "--json",
        ],
    }
    results: dict[str, Any] = {}
    logs_dir = output_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    for name, command in commands.items():
        timeout = max(90, duration_seconds + 45) if name == "record" else 90
        raw = run_command(command, timeout=timeout)
        stdout_text = raw.get("stdout", "")
        stdout_path = logs_dir / f"{name}.stdout.txt"
        stderr_path = logs_dir / f"{name}.stderr.txt"
        stdout_path.write_text(stdout_text, encoding="utf-8")
        stderr_path.write_text(raw.get("stderr", ""), encoding="utf-8")
        entry: dict[str, Any] = {
            "return_code": raw["return_code"],
            "stdout_artifact": stdout_path.relative_to(output_dir).as_posix(),
            "stderr_artifact": stderr_path.relative_to(output_dir).as_posix(),
        }
        if name == "status" and raw["return_code"] == 0:
            if _try_write_json_stdout(stdout_text, output_dir / "status.json"):
                entry["structured_artifact"] = "status.json"
        elif name == "inspect" and raw["return_code"] == 0:
            if _try_write_json_stdout(stdout_text, output_dir / "ui-tree.json"):
                entry["structured_artifact"] = "ui-tree.json"
        results[name] = entry

    files = sorted(p.name for p in output_dir.iterdir() if p.is_file())
    expected_files = {"screenshot.png", "recording.mp4"}
    missing_files = sorted(expected_files - set(files))
    command_failures = [name for name, result in results.items() if result["return_code"] != 0]
    notes = [
        "UI Automation exposes accessible controls and properties, not private application source.",
        "GPU-rendered canvas surfaces may expose little or no semantic UIA tree.",
        "Some screenshot and recording paths require an unlocked interactive desktop.",
    ]
    if missing_files:
        notes.append("Expected capture outputs were not created: " + ", ".join(missing_files))
    if command_failures:
        notes.append("WinApp CLI commands with non-zero exit status: " + ", ".join(command_failures))
    return {
        "status": "succeeded" if not command_failures and not missing_files else "partial",
        "tool": "Microsoft WinApp CLI",
        "tool_version": _version(exe),
        "commands": results,
        "files": files,
        "missing_expected_files": missing_files,
        "notes": notes,
    }


def pywinauto_capture(process_names: list[str], output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        from pywinauto import Desktop
    except ImportError:
        return {"status": "unavailable", "reason": "pywinauto_not_installed"}

    wanted = {name.lower().removesuffix(".exe") for name in process_names}
    windows_summary: list[dict[str, Any]] = []
    controls_records: list[dict[str, Any]] = []
    errors: list[str] = []

    try:
        candidates = Desktop(backend="uia").windows()
    except Exception as exc:
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}

    for window in candidates:
        try:
            pid = window.process_id()
            proc = psutil.Process(pid)
            proc_name = proc.name().lower().removesuffix(".exe")
            exe_stem = ""
            try:
                exe_path = proc.exe()
                exe_stem = Path(exe_path).stem.lower() if exe_path else ""
            except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                exe_stem = ""
            if proc_name not in wanted and exe_stem not in wanted:
                continue

            handle = getattr(window, "handle", None)
            rect_obj = window.rectangle()
            bounds = [rect_obj.left, rect_obj.top, rect_obj.right, rect_obj.bottom]
            parent_handle = None
            try:
                parent_obj = window.parent()
                parent_handle = getattr(parent_obj, "handle", None) if parent_obj else None
            except Exception:
                parent_handle = None

            window_item = {
                "handle": handle,
                "parent_handle": parent_handle,
                "pid": pid,
                "process_name": proc.name(),
                "title": str(window.window_text() or "")[:500],
                "class_name": str(window.class_name() or "")[:300],
                "rectangle": bounds,
                "visible": bool(window.is_visible()),
                "enabled": bool(window.is_enabled()),
                "control_count": 0,
            }
            try:
                descendants = window.descendants()
            except Exception as exc:
                errors.append(f"descendants pid={pid}: {type(exc).__name__}")
                descendants = []

            win_controls: list[dict[str, Any]] = []
            for control in descendants[:MAX_UIA_ELEMENTS]:
                try:
                    crect = control.rectangle()
                    cparent_handle = None
                    try:
                        cparent = control.parent()
                        cparent_handle = getattr(cparent, "handle", None) if cparent else None
                    except Exception:
                        cparent_handle = None
                    win_controls.append({
                        "window_handle": handle,
                        "parent_handle": cparent_handle,
                        "pid": pid,
                        "control_type": str(control.element_info.control_type or "")[:80],
                        "automation_id": str(control.element_info.automation_id or "")[:200],
                        "name": str(control.window_text() or "")[:500],
                        "class_name": str(control.class_name() or "")[:200],
                        "rectangle": [crect.left, crect.top, crect.right, crect.bottom],
                        "visible": bool(control.is_visible()),
                        "enabled": bool(control.is_enabled()),
                    })
                except Exception as exc:
                    errors.append(f"control pid={pid}: {type(exc).__name__}")
            window_item["control_count"] = len(win_controls)
            windows_summary.append(window_item)
            controls_records.extend(win_controls)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError) as exc:
            errors.append(f"window: {type(exc).__name__}")
        except Exception as exc:
            errors.append(f"window: {type(exc).__name__}")

    status = "succeeded" if windows_summary else "partial"
    write_json(output_dir / "windows.json", {
        "status": status,
        "backend": "pywinauto-uia",
        "window_count": len(windows_summary),
        "windows": windows_summary,
        "errors": errors[:100],
    })
    write_json(output_dir / "controls.json", {
        "status": status,
        "backend": "pywinauto-uia",
        "element_limit": MAX_UIA_ELEMENTS,
        "control_count": len(controls_records),
        "controls": controls_records,
        "errors": errors[:100],
    })
    return {
        "status": status,
        "backend": "pywinauto-uia",
        "window_count": len(windows_summary),
        "control_count": len(controls_records),
        "error_count": len(errors),
        "windows_artifact": "windows.json",
        "controls_artifact": "controls.json",
        "element_limit": MAX_UIA_ELEMENTS,
    }


def inspect_pe_modules(process_names: list[str], output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        import pefile
    except ImportError:
        return {"status": "unavailable", "reason": "pefile_not_installed"}

    processes = process_inventory(process_names)
    inspected: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for process in processes:
        candidates = [process["executable"]] if process.get("executable") else []
        try:
            proc = psutil.Process(process["pid"])
            candidates.extend(
                module.path
                for module in proc.memory_maps(grouped=False)
                if module.path and module.path.lower().endswith((".exe", ".dll"))
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError) as exc:
            errors.append({"pid": process["pid"], "error": f"module_enum: {type(exc).__name__}"})

        seen: set[str] = set()
        for raw_path in candidates[:MAX_MODULES]:
            path = Path(raw_path)
            key = str(path).lower()
            if key in seen or not path.is_file():
                continue
            seen.add(key)
            pe = None
            try:
                digest = hashlib.sha256()
                with path.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                        digest.update(chunk)
                record: dict[str, Any] = {
                    "path": str(path),
                    "size_bytes": path.stat().st_size,
                    "sha256": digest.hexdigest(),
                }
                pe = pefile.PE(str(path), fast_load=True)
                record.update({
                    "machine": hex(pe.FILE_HEADER.Machine),
                    "number_of_sections": pe.FILE_HEADER.NumberOfSections,
                    "characteristics": hex(pe.FILE_HEADER.Characteristics),
                    "timestamp": pe.FILE_HEADER.TimeDateStamp,
                    "subsystem": pe.OPTIONAL_HEADER.Subsystem,
                    "image_base": hex(pe.OPTIONAL_HEADER.ImageBase),
                    "entry_point_rva": hex(pe.OPTIONAL_HEADER.AddressOfEntryPoint),
                    "sections": [{
                        "name": section.Name.rstrip(b"\0").decode("ascii", errors="replace"),
                        "virtual_size": section.Misc_VirtualSize,
                        "raw_size": section.SizeOfRawData,
                        "entropy": round(section.get_entropy(), 3),
                    } for section in pe.sections[:96]],
                })
                try:
                    pe.parse_data_directories(
                        directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]]
                    )
                    record["imports"] = [
                        entry.dll.decode("utf-8", errors="replace")
                        for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])[:300]
                    ]
                except Exception:
                    record["imports"] = []
                inspected.append(record)
            except Exception as exc:
                errors.append({"path": str(path), "error": f"{type(exc).__name__}: {exc}"})
            finally:
                if pe is not None:
                    try:
                        pe.close()
                    except Exception:
                        pass

    result = {
        "status": "succeeded" if inspected else "partial",
        "files_inspected": len(inspected),
        "files": inspected,
        "errors": errors[:100],
        "warning": "PE metadata is not decompilation and does not prove runtime behavior.",
    }
    write_json(output_dir / "pe-inventory.json", result)
    return {
        "status": result["status"],
        "files_inspected": result["files_inspected"],
        "error_count": len(errors),
        "raw_inventory_artifact": "pe-inventory.json",
        "warning": result["warning"],
    }


def procmon_capture(process_names: list[str], output_dir: Path, duration_seconds: int) -> dict[str, Any]:
    if not is_windows():
        return {"status": "unsupported_platform", "reason": "windows_only"}
    build = windows_build_number()
    if build is None or build < PROCMon_MINIMUM_BUILD:
        return {
            "status": "unsupported_platform",
            "reason": "procmon_requires_windows_11_or_newer_build_22000",
            "windows_major": windows_major_version(),
            "detected_windows_build": build,
            "windows_build": build,
        }
    exe = find_executable("Procmon64.exe", "Procmon.exe", "procmon64.exe", "procmon.exe")
    if not exe:
        return {"status": "unavailable", "reason": "sysinternals_procmon_not_installed"}

    output_dir.mkdir(parents=True, exist_ok=True)
    pml = output_dir / "capture.pml"
    bounded = max(3, min(duration_seconds, 60))
    start = run_command([exe, "/Quiet", "/Minimized", "/AcceptEula", "/BackingFile", str(pml)], timeout=30)
    if start["return_code"] != 0:
        return {
            "status": "failed",
            "error": "procmon_start_failed",
            "start_return_code": start["return_code"],
            "stderr_tail": start.get("stderr", "")[-500:],
        }
    time.sleep(bounded)
    stop = run_command([exe, "/Terminate"], timeout=30)
    exists = pml.exists() and pml.stat().st_size > 0
    return {
        "status": "succeeded" if exists and stop["return_code"] == 0 else "partial",
        "tool": "Sysinternals Process Monitor",
        "duration_seconds": bounded,
        "artifact": pml.name if exists else None,
        "size_bytes": pml.stat().st_size if exists else 0,
        "start_return_code": start["return_code"],
        "stop_return_code": stop["return_code"],
        "process_names_requested": list(process_names),
        "filtered_to_target": False,
        "warning": (
            "PML collection is system-wide unless an operator applies Procmon filters. "
            "It may contain usernames, local paths, network endpoints and unrelated application activity."
        ),
    }


def _process_summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep paths and command details on the host; only stable process facts enter the API manifest."""
    return [{
        "pid": row.get("pid"),
        "parent_pid": row.get("parent_pid"),
        "name": row.get("name"),
        "role": row.get("role", "primary"),
        "created_at": row.get("created_at"),
        "rss_bytes": row.get("rss_bytes"),
    } for row in rows]


def run_inspection(
    app_name: str,
    process_names: list[str],
    output_dir: Path,
    duration_seconds: int = 12,
    capture_procmon: bool = False,
    engine_ids: list[str] | None = None,
    *,
    application_id: str | None = None,
    package_id: str | None = None,
    secondary_process_names: list[str] | None = None,
    session_id: str | None = None,
    installation_state_before: str | None = None,
    installed_by_runner: bool = False,
    cleanup_result: dict[str, Any] | None = None,
    application_version: str | None = None,
    installation_logs: list[str] | None = None,
    launch_logs: list[str] | None = None,
    cleanup_logs: list[str] | None = None,
) -> dict[str, Any]:
    if not is_windows():
        raise DesktopRunnerError("The desktop runner must execute on Windows, not inside the Linux Docker worker.")
    if not process_names:
        raise DesktopRunnerError("At least one process name is required.")
    if not 1 <= duration_seconds <= 180:
        raise DesktopRunnerError("duration_seconds must be between 1 and 180.")

    selected = set(engine_ids or ["winapp-cli", "pywinauto", "pefile"])
    if capture_procmon:
        selected.add("sysinternals-procmon")
    if not selected or not selected.issubset(ALLOWED_ENGINE_IDS):
        raise DesktopRunnerError("One or more selected desktop engine IDs are invalid.")
    if capture_procmon and "sysinternals-procmon" not in selected:
        raise DesktopRunnerError("Procmon capture requires sysinternals-procmon in engine_ids.")

    started_at = datetime.now(timezone.utc).isoformat()
    resolved_app_id = application_id or _safe_name(app_name).lower().replace(" ", "-")
    resolved_session_id = session_id or generate_session_id(resolved_app_id)
    output_dir.mkdir(parents=True, exist_ok=True)

    initial_discovery = discover_processes(process_names, secondary_process_names)
    if initial_discovery["status"] == "not_found":
        raise DesktopRunnerError(
            f"No matching application process is running. Launch {app_name} and retry. "
            f"Expected process names: {', '.join(process_names)}"
        )

    warnings: list[str] = []
    errors: list[str] = []
    if initial_discovery["status"] == "ambiguous":
        warnings.append(
            "Multiple unrelated primary processes matched: "
            + ", ".join(initial_discovery["ambiguous_roots"])
            + ". Review process-inventory.json and select a specific target."
        )

    combined_names = list(dict.fromkeys([*process_names, *(secondary_process_names or [])]))
    inspection_logs = [f"Started inspection session {resolved_session_id} for {app_name} ({resolved_app_id})."]
    inspection_logs.append(f"Selected engines: {', '.join(sorted(selected))}")
    inspection_logs.append(f"Initial process discovery status: {initial_discovery['status']} ({len(initial_discovery['processes'])} process(es)).")

    engines: dict[str, Any] = {}
    if "winapp-cli" in selected:
        engines["winapp-cli"] = winapp_capture(process_names[0], output_dir / "winapp-cli", duration_seconds)
        inspection_logs.append(f"winapp-cli status: {engines['winapp-cli'].get('status')}")
    if "pywinauto" in selected:
        engines["pywinauto"] = pywinauto_capture(combined_names, output_dir / "pywinauto")
        inspection_logs.append(f"pywinauto status: {engines['pywinauto'].get('status')}")
    if "pefile" in selected:
        engines["pefile"] = inspect_pe_modules(combined_names, output_dir / "pefile")
        inspection_logs.append(f"pefile status: {engines['pefile'].get('status')}")
    if "sysinternals-procmon" in selected:
        engines["sysinternals-procmon"] = (
            procmon_capture(combined_names, output_dir / "procmon", duration_seconds)
            if capture_procmon
            else {"status": "not_requested"}
        )
        inspection_logs.append(f"sysinternals-procmon status: {engines['sysinternals-procmon'].get('status')}")

    final_discovery = discover_processes(process_names, secondary_process_names)
    if final_discovery["status"] == "not_found":
        warnings.append("Target application exited during inspection.")

    finished_at = datetime.now(timezone.utc).isoformat()
    statuses = [detail.get("status", "partial") for detail in engines.values() if isinstance(detail, dict)]
    overall_status = (
        "succeeded"
        if statuses and all(s == "succeeded" for s in statuses) and initial_discovery["status"] != "ambiguous"
        else "partial"
    )
    for eng_id, detail in engines.items():
        if isinstance(detail, dict) and detail.get("status") == "failed":
            errors.append(f"{eng_id}: {detail.get('error', 'failed')}")

    application_meta = {
        "application_id": resolved_app_id,
        "display_name": app_name,
        "application_version": application_version,
        "package_id": package_id,
        "primary_process_names": list(process_names),
        "secondary_process_names": list(secondary_process_names or []),
        "installation_state_before": installation_state_before or "unknown",
        "installed_by_runner": installed_by_runner,
    }
    write_json(output_dir / "application.json", application_meta)
    write_json(output_dir / "process-inventory.json", {
        "initial": initial_discovery,
        "final": final_discovery,
    })

    if installation_logs:
        write_session_log(output_dir, "installation.log", installation_logs)
    if launch_logs:
        write_session_log(output_dir, "launch.log", launch_logs)
    write_session_log(output_dir, "inspection.log", inspection_logs)
    if cleanup_logs:
        write_session_log(output_dir, "cleanup.log", cleanup_logs)

    manifest: dict[str, Any] = {
        "schema_version": "1.0.0",
        "session_id": resolved_session_id,
        "application_id": resolved_app_id,
        "app_name": app_name,
        "display_name": app_name,
        "application_version": application_version,
        "package_id": package_id,
        "process_names": list(process_names),
        "installation_state_before": installation_state_before or "unknown",
        "installed_by_runner": installed_by_runner,
        "created_at": started_at,
        "started_at": started_at,
        "finished_at": finished_at,
        "overall_status": overall_status,
        "host": {
            "platform": platform.platform(),
            "windows_major": windows_major_version(),
            "windows_build": windows_build_number(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
        },
        "process_inventory_summary": {
            "initial_status": initial_discovery["status"],
            "final_status": final_discovery["status"],
            "initial_count": len(initial_discovery["processes"]),
            "final_count": len(final_discovery["processes"]),
            "error_count": len(initial_discovery["errors"]) + len(final_discovery["errors"]),
        },
        "processes_before": _process_summary(initial_discovery["processes"]),
        "processes_after": _process_summary(final_discovery["processes"]),
        "selected_engine_ids": sorted(selected),
        "engine_results": engines,
        "errors": errors,
        "warnings": warnings,
        "cleanup_result": cleanup_result or {"status": "not_performed"},
        "limitations": [
            "This is authorized UI/runtime and binary-metadata observation; it does not recover proprietary source code.",
            "UI Automation may not expose GPU-rendered canvas surfaces.",
            "The integrated engines do not capture decrypted network payloads.",
            "Review screenshots, recordings, PML data, window titles and visible control text for secrets before sharing.",
        ],
    }

    write_session_reports(output_dir, manifest, initial_discovery)
    manifest["evidence"] = collect_evidence_inventory(output_dir)
    write_json(output_dir / "manifest.json", manifest)
    write_json(output_dir / "desktop-session.json", manifest)
    return manifest
