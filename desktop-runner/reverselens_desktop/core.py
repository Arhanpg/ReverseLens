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

PROCMon_MINIMUM_BUILD = 22000
MAX_UIA_ELEMENTS = 5000
MAX_MODULES = 300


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
        result = subprocess.run(command, capture_output=True, text=True,
                                errors="replace", timeout=timeout,
                                check=False, shell=False)
        return {"command": command, "return_code": result.returncode,
                "stdout": result.stdout[-500_000:], "stderr": result.stderr[-100_000:]}
    except subprocess.TimeoutExpired:
        return {"command": command, "return_code": 124, "stdout": "",
                "stderr": "command_timeout"}
    except OSError as exc:
        return {"command": command, "return_code": 127, "stdout": "",
                "stderr": f"{type(exc).__name__}: {exc}"}


def process_inventory(process_names: list[str]) -> list[dict[str, Any]]:
    wanted = {name.lower().removesuffix(".exe") for name in process_names}
    rows = []
    for proc in psutil.process_iter(["pid", "ppid", "name", "exe", "create_time", "memory_info"]):
        try:
            info = proc.info
            name = (info.get("name") or "").lower().removesuffix(".exe")
            exe = info.get("exe")
            if name not in wanted and not (exe and Path(exe).stem.lower() in wanted):
                continue
            mem = info.get("memory_info")
            rows.append({
                "pid": info["pid"], "parent_pid": info.get("ppid"), "name": info.get("name"),
                "executable": exe,
                "created_at": datetime.fromtimestamp(info["create_time"], timezone.utc).isoformat()
                    if info.get("create_time") else None,
                "rss_bytes": getattr(mem, "rss", None),
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
            continue
    return sorted(rows, key=lambda item: item["pid"])


def _safe_name(value: str) -> str:
    result = "".join(ch for ch in value if ch.isalnum() or ch in "-_.").strip("._")
    if not result or len(result) > 80:
        raise DesktopRunnerError("Unsafe or empty output name.")
    return result


def _version(executable: str) -> str | None:
    result = run_command([executable, "--version"], timeout=15)
    line = (result.get("stdout") or result.get("stderr") or "").strip().splitlines()
    return line[0][:200] if line else None


def winapp_capture(process_name: str, output_dir: Path, duration_seconds: int) -> dict[str, Any]:
    exe = find_executable("winapp.exe", "winapp")
    if not exe:
        return {"status": "unavailable", "reason": "winapp_cli_not_installed"}
    output_dir.mkdir(parents=True, exist_ok=True)
    app = _safe_name(process_name)
    commands = {
        "status": [exe, "ui", "status", "-a", app, "--json"],
        "inspect": [exe, "ui", "inspect", "-a", app, "--depth", "8", "--json"],
        "screenshot": [exe, "ui", "screenshot", "-a", app, "--output",
                       str(output_dir / "desktop-ui.png"), "--json"],
        "record": [exe, "ui", "record", "-a", app, "--duration-sec",
                   str(max(1, min(duration_seconds, 60))), "--fps", "10",
                   "--max-edge", "1600", "--output", str(output_dir / "desktop-ui.mp4"), "--json"],
    }
    results = {}
    logs_dir = output_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    for name, command in commands.items():
        timeout = max(90, duration_seconds + 45) if name == "record" else 90
        raw = run_command(command, timeout=timeout)
        stdout_path = logs_dir / f"{name}.stdout.txt"
        stderr_path = logs_dir / f"{name}.stderr.txt"
        stdout_path.write_text(raw.get("stdout", ""), encoding="utf-8")
        stderr_path.write_text(raw.get("stderr", ""), encoding="utf-8")
        results[name] = {
            "return_code": raw["return_code"],
            "stdout_artifact": stdout_path.relative_to(output_dir).as_posix(),
            "stderr_artifact": stderr_path.relative_to(output_dir).as_posix(),
        }
    files = [p.name for p in output_dir.iterdir() if p.is_file()]
    expected_files = {"desktop-ui.png", "desktop-ui.mp4"}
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
        "tool": "Microsoft WinApp CLI", "tool_version": _version(exe),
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
    windows, errors = [], []
    try:
        candidates = Desktop(backend="uia").windows()
    except Exception as exc:
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
    for window in candidates:
        try:
            pid = window.process_id()
            proc = psutil.Process(pid)
            proc_name = proc.name().lower().removesuffix(".exe")
            if proc_name not in wanted and Path(proc.exe()).stem.lower() not in wanted:
                continue
            item = {
                "pid": pid, "process_name": proc.name(),
                "title": window.window_text()[:500],
                "class_name": window.class_name()[:300],
                "rectangle": str(window.rectangle()),
                "visible": bool(window.is_visible()), "enabled": bool(window.is_enabled()),
                "controls": [],
            }
            try:
                descendants = window.descendants()
            except Exception as exc:
                errors.append(f"descendants pid={pid}: {type(exc).__name__}")
                descendants = []
            for control in descendants[:MAX_UIA_ELEMENTS]:
                try:
                    rect = control.rectangle()
                    item["controls"].append({
                        "control_type": str(control.element_info.control_type or "")[:80],
                        "automation_id": str(control.element_info.automation_id or "")[:200],
                        "name": str(control.window_text() or "")[:500],
                        "class_name": str(control.class_name() or "")[:200],
                        "rectangle": [rect.left, rect.top, rect.right, rect.bottom],
                        "visible": bool(control.is_visible()), "enabled": bool(control.is_enabled()),
                    })
                except Exception as exc:
                    errors.append(f"control pid={pid}: {type(exc).__name__}")
            windows.append(item)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError) as exc:
            errors.append(f"window: {type(exc).__name__}")
        except Exception as exc:
            errors.append(f"window: {type(exc).__name__}")
    payload = {"status": "succeeded" if windows else "partial", "backend": "pywinauto-uia",
               "windows": windows, "errors": errors[:100], "element_limit": MAX_UIA_ELEMENTS}
    (output_dir / "pywinauto-uia.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {
        "status": payload["status"],
        "backend": payload["backend"],
        "window_count": len(windows),
        "control_count": sum(len(window.get("controls", [])) for window in windows),
        "error_count": len(errors),
        "raw_inventory_artifact": "pywinauto-uia.json",
        "element_limit": MAX_UIA_ELEMENTS,
    }


def inspect_pe_modules(process_names: list[str], output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        import pefile
    except ImportError:
        return {"status": "unavailable", "reason": "pefile_not_installed"}
    processes = process_inventory(process_names)
    inspected, errors = [], []
    for process in processes:
        candidates = [process["executable"]] if process.get("executable") else []
        try:
            proc = psutil.Process(process["pid"])
            candidates.extend(module.path for module in proc.memory_maps(grouped=False)
                              if module.path and module.path.lower().endswith((".exe", ".dll")))
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            pass
        seen = set()
        for raw_path in candidates[:MAX_MODULES]:
            path = Path(raw_path)
            key = str(path).lower()
            if key in seen or not path.is_file():
                continue
            seen.add(key)
            try:
                digest = hashlib.sha256()
                with path.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                        digest.update(chunk)
                record = {"path": str(path), "size_bytes": path.stat().st_size,
                          "sha256": digest.hexdigest()}
                pe = pefile.PE(str(path), fast_load=True)
                record.update({
                    "machine": hex(pe.FILE_HEADER.Machine),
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
                    pe.parse_data_directories(directories=[
                        pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
                    record["imports"] = [
                        entry.dll.decode("utf-8", errors="replace")
                        for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])[:300]
                    ]
                except Exception:
                    record["imports"] = []
                inspected.append(record)
                pe.close()
            except Exception as exc:
                errors.append({"path": str(path), "error": f"{type(exc).__name__}: {exc}"})
    result = {"status": "succeeded" if inspected else "partial", "files_inspected": len(inspected),
              "files": inspected, "errors": errors[:100],
              "warning": "PE metadata is not decompilation and does not prove runtime behavior."}
    (output_dir / "pe-inventory.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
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
        return {"status": "unsupported_platform",
                "reason": "current_procmon_4_21_requires_windows_11_build_22000_or_later",
                "detected_windows_build": build,
                "note": "On Windows 10, skip Procmon; UIA, pywinauto and PE metadata remain available."}
    executable = find_executable("Procmon64.exe", "Procmon.exe", "procmon64.exe", "procmon.exe")
    if not executable:
        return {"status": "unavailable", "reason": "sysinternals_procmon_not_installed"}
    output_dir.mkdir(parents=True, exist_ok=True)
    backing_file = output_dir / "procmon-capture.pml"
    start = run_command([executable, "/AcceptEula", "/Quiet", "/Minimized",
                         "/Backingfile", str(backing_file)], timeout=30)
    if start["return_code"] != 0:
        return {"status": "failed", "start": start}
    try:
        time.sleep(max(1, min(duration_seconds, 120)))
    finally:
        stop = run_command([executable, "/Terminate", "/Quiet"], timeout=30)
    return {
        "status": "succeeded" if backing_file.exists() and backing_file.stat().st_size > 0 and stop["return_code"] == 0 else "partial",
        "tool": "Sysinternals Process Monitor",
        "file": backing_file.name if backing_file.exists() else None,
        "size_bytes": backing_file.stat().st_size if backing_file.exists() else 0,
        "start": start, "stop": stop, "process_names_requested": process_names,
        "warning": "PML collection is system-wide unless an operator applies Procmon filters. It may contain paths, usernames and unrelated application activity.",
    }


def _process_summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep paths and command details on the host; only stable process facts enter the API manifest."""
    return [{
        "pid": row.get("pid"),
        "parent_pid": row.get("parent_pid"),
        "name": row.get("name"),
        "created_at": row.get("created_at"),
        "rss_bytes": row.get("rss_bytes"),
    } for row in rows]


def run_inspection(app_name: str, process_names: list[str], output_dir: Path,
                   duration_seconds: int = 12, capture_procmon: bool = False,
                   engine_ids: list[str] | None = None) -> dict[str, Any]:
    if not is_windows():
        raise DesktopRunnerError("The desktop runner must execute on Windows, not inside the Linux Docker worker.")
    if not process_names:
        raise DesktopRunnerError("At least one process name is required.")
    if not 1 <= duration_seconds <= 180:
        raise DesktopRunnerError("duration_seconds must be between 1 and 180.")
    selected = set(engine_ids or ["winapp-cli", "pywinauto", "pefile"])
    if capture_procmon:
        selected.add("sysinternals-procmon")
    allowed = {"winapp-cli", "pywinauto", "pefile", "sysinternals-procmon"}
    if not selected or not selected.issubset(allowed):
        raise DesktopRunnerError("One or more selected desktop engine IDs are invalid.")
    if capture_procmon and "sysinternals-procmon" not in selected:
        raise DesktopRunnerError("Procmon capture requires sysinternals-procmon in engine_ids.")
    output_dir.mkdir(parents=True, exist_ok=True)
    initial = process_inventory(process_names)
    if not initial:
        raise DesktopRunnerError(
            f"No matching application process is running. Launch {app_name} and retry. "
            f"Expected process names: {', '.join(process_names)}")
    engines: dict[str, Any] = {}
    if "winapp-cli" in selected:
        engines["winapp-cli"] = winapp_capture(process_names[0], output_dir / "winapp-cli", duration_seconds)
    if "pywinauto" in selected:
        engines["pywinauto"] = pywinauto_capture(process_names, output_dir / "pywinauto")
    if "pefile" in selected:
        engines["pefile"] = inspect_pe_modules(process_names, output_dir / "pefile")
    if "sysinternals-procmon" in selected:
        engines["sysinternals-procmon"] = (
            procmon_capture(process_names, output_dir / "procmon", duration_seconds)
            if capture_procmon else {"status": "not_requested"})
    final_processes = process_inventory(process_names)
    manifest = {
        "schema_version": "1.0.0", "app_name": app_name, "process_names": process_names,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "host": {"platform": platform.platform(), "windows_major": windows_major_version(),
                 "windows_build": windows_build_number(),
                 "architecture": platform.machine(), "python": platform.python_version()},
        "processes_before": _process_summary(initial),
        "processes_after": _process_summary(final_processes),
        "selected_engine_ids": sorted(selected),
        "engine_results": engines,
        "limitations": [
            "This is authorized UI/runtime and binary-metadata observation; it does not recover proprietary source code.",
            "UI Automation may not expose GPU-rendered canvas surfaces.",
            "The integrated engines do not capture decrypted network payloads.",
            "Review screenshots, recordings, PML data, window titles and visible control text for secrets before sharing.",
        ],
    }
    evidence = []
    engine_folder_to_id = {"procmon": "sysinternals-procmon"}
    for path in sorted(output_dir.rglob("*")):
        if not path.is_file() or path.name == "desktop-session.json":
            continue
        relative = path.relative_to(output_dir)
        engine_id = relative.parts[0] if relative.parts else "unknown"
        engine_id = engine_folder_to_id.get(engine_id, engine_id)
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        evidence.append({
            "engine_id": engine_id,
            "evidence_type": path.suffix.lower().lstrip(".") or "file",
            "artifact_name": relative.as_posix(),
            "sha256": digest.hexdigest(),
            "size_bytes": path.stat().st_size,
            "host_local_path": str(path.resolve()),
        })
    manifest["evidence"] = evidence
    (output_dir / "desktop-session.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
