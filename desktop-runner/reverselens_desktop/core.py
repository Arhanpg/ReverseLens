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
from .engine_registry import load_engine_registry
from .wincore import wincore_capture
from .static_engines import lief_capture, ilspy_capture, ghidra_capture
from .media import ffmpeg_capture, ffprobe_capture
from .ocr import tesseract_capture
from .webview import playwright_capture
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
ALLOWED_ENGINE_IDS = frozenset(load_engine_registry().by_id())
DEFAULT_DESKTOP_ENGINES = (
    "appium-wincore", "winapp-cli", "pywinauto", "pefile",
    "lief", "ilspycmd", "ffmpeg", "ffprobe",
)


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


def _json_node_count(value: Any) -> int:
    """Count UIA nodes in documented WinApp inspect/search JSON envelopes."""
    if isinstance(value, list):
        return sum(_json_node_count(item) for item in value)
    if not isinstance(value, dict):
        return 0
    count = 1 if any(key in value for key in ("type", "controlType", "control_type", "automationId", "automation_id")) else 0
    for key in ("children", "elements", "windows", "matches"):
        child = value.get(key)
        if isinstance(child, (list, dict)):
            count += _json_node_count(child)
    return count


def winapp_capture(process_name: str, output_dir: Path, duration_seconds: int) -> dict[str, Any]:
    """Capture layered, read-only WinApp CLI evidence from a running desktop app.

    Command completion and semantic coverage are assessed separately. Searches read
    UIA structure; this adapter deliberately avoids get-value/TextPattern reads so
    visible user content is not copied wholesale into evidence.
    """
    exe = find_executable("winapp.exe", "winapp")
    if not exe:
        return {"status": "unavailable", "reason": "winapp_cli_not_installed"}

    output_dir.mkdir(parents=True, exist_ok=True)
    app = _safe_name(process_name)
    logs_dir = output_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    duration = max(1, min(duration_seconds, 60))
    recording_path = output_dir / "recording.mp4"

    commands: dict[str, list[str]] = {
        "status": [exe, "ui", "status", "-a", app, "--json"],
        "inspect": [exe, "ui", "inspect", "-a", app, "--depth", "12", "--json"],
        "inspect-interactive": [exe, "ui", "inspect", "-a", app, "--interactive", "--json"],
        "list-windows": [exe, "ui", "list-windows", "-a", app],
        "get-focused": [exe, "ui", "get-focused", "-a", app, "--json"],
        "search-buttons": [exe, "ui", "search", "--type", "Button", "--max", "100", "-a", app, "--json"],
        "search-menu-items": [exe, "ui", "search", "--type", "MenuItem", "--max", "100", "-a", app, "--json"],
        "search-tabs": [exe, "ui", "search", "--type", "TabItem", "--max", "100", "-a", app, "--json"],
        "search-editors": [exe, "ui", "search", "--type", "Edit", "--max", "100", "-a", app, "--json"],
        "search-sliders": [exe, "ui", "search", "--type", "Slider", "--max", "100", "-a", app, "--json"],
        "search-panes": [exe, "ui", "search", "--type", "Pane", "--max", "150", "-a", app, "--json"],
        "search-scrollable": [exe, "ui", "search", "--type", "ScrollBar", "--max", "100", "-a", app, "--json"],
        "screenshot": [
            exe, "ui", "screenshot", "-a", app,
            "--output", str(output_dir / "screenshot.png"), "--json",
        ],
        "record": [
            exe, "ui", "record", "-a", app,
            "--duration-sec", str(duration), "--fps", "8", "--max-edge", "1600",
            "--frames", "--output", str(recording_path), "--json",
        ],
    }

    results: dict[str, Any] = {}
    structured: dict[str, Any] = {}
    for name, command in commands.items():
        timeout = max(90, duration + 60) if name == "record" else 45
        raw = run_command(command, timeout=timeout)
        stdout_text = raw.get("stdout", "")
        stdout_path = logs_dir / f"{name}.stdout.txt"
        stderr_path = logs_dir / f"{name}.stderr.txt"
        stdout_path.write_text(stdout_text, encoding="utf-8")
        stderr_path.write_text(raw.get("stderr", ""), encoding="utf-8")

        return_code = raw.get("return_code")
        entry: dict[str, Any] = {
            "status": "succeeded" if return_code == 0 else (
                "timed_out" if return_code == 124 else "failed"
            ),
            "return_code": return_code,
            "stdout_artifact": stdout_path.relative_to(output_dir).as_posix(),
            "stderr_artifact": stderr_path.relative_to(output_dir).as_posix(),
            "stdout_bytes": len(stdout_text.encode("utf-8", errors="replace")),
        }

        if name in {"status", "inspect", "inspect-interactive", "get-focused"} and return_code == 0:
            artifact_name = {
                "status": "status.json",
                "inspect": "ui-tree.json",
                "inspect-interactive": "interactive-elements.json",
                "get-focused": "focused-element.json",
            }[name]
            if _try_write_json_stdout(stdout_text, output_dir / artifact_name):
                entry["structured_artifact"] = artifact_name
                try:
                    structured[name] = json.loads(
                        (output_dir / artifact_name).read_text(encoding="utf-8")
                    )
                except (OSError, json.JSONDecodeError):
                    pass
        elif name.startswith("search-") and return_code in {0, 1}:
            search_file = output_dir / f"{name}.json"
            parsed_search: dict[str, Any] | None = None
            try:
                parsed_search = json.loads(stdout_text) if stdout_text.strip() else None
            except json.JSONDecodeError:
                parsed_search = None
            if isinstance(parsed_search, dict):
                write_json(search_file, parsed_search)
                structured[name] = parsed_search
                entry["search_artifact"] = search_file.relative_to(output_dir).as_posix()
                if "matchCount" in parsed_search:
                    entry["match_count"] = int(parsed_search.get("matchCount", 0) or 0)
                    entry["has_more"] = bool(parsed_search.get("hasMore", False))
                    # A zero-match search is informative success: WinApp documents
                    # exit code 1 for this envelope. Error envelopes without this key
                    # remain failed and are not silently classified as no matches.
                    if entry["match_count"] == 0 and return_code == 1:
                        entry["status"] = "succeeded"
                else:
                    entry["status"] = "failed"
                    entry["parse_warning"] = "search_json_missing_matchCount"
            else:
                search_file = output_dir / f"{name}.txt"
                search_file.write_text(stdout_text, encoding="utf-8")
                entry["search_artifact"] = search_file.relative_to(output_dir).as_posix()
                entry["parse_warning"] = "search_output_not_json"
        results[name] = entry

    all_files = sorted(
        path.relative_to(output_dir).as_posix()
        for path in output_dir.rglob("*") if path.is_file()
    )
    file_sizes = {name: (output_dir / name).stat().st_size for name in all_files}
    required_files = ["screenshot.png", "recording.mp4"]
    missing_files = [name for name in required_files if not file_sizes.get(name)]
    command_failures = [
        name for name, result in results.items()
        if result["status"] not in {"succeeded"}
    ]

    search_counts = {
        name.removeprefix("search-"): int(results[name].get("match_count", 0))
        for name in results if name.startswith("search-")
    }
    tree_nodes = _json_node_count(structured.get("inspect", {}))
    interactive_nodes = _json_node_count(structured.get("inspect-interactive", {}))
    all_search_match_count = sum(search_counts.values())
    semantic_search_count = sum(
        count for control_type, count in search_counts.items()
        if control_type in {"buttons", "menu-items", "tabs", "editors", "sliders"}
    )
    notes = [
        "WinApp CLI records Windows UI Automation observations; it does not recover proprietary source code or undocumented implementation details.",
        "UIA node counts are derived from the documented JSON envelope; custom-drawn/GPU canvases can remain opaque.",
        "The runner reads control structure and focus metadata but does not bulk-read editable text, document text, project names, credentials or user-entered values.",
        "Screenshot/video/frame artifacts may expose visible private information; keep raw artifacts local and review/redact before sharing.",
        "All UIA discovery commands in this pass are read-only. No click, invoke, drag, typing, export, sign-in or publishing action is performed.",
    ]
    if missing_files:
        notes.append("Missing or empty visual capture outputs: " + ", ".join(missing_files))
    if command_failures:
        notes.append("Commands did not complete successfully: " + ", ".join(command_failures))

    quality_gaps: list[str] = []
    if tree_nodes == 0 and interactive_nodes == 0:
        quality_gaps.append("no_machine_readable_ui_tree")
    if semantic_search_count == 0 and interactive_nodes == 0:
        quality_gaps.append("no_actionable_semantic_controls")
    if "screenshot.png" in missing_files:
        quality_gaps.append("screenshot_missing")
    if "recording.mp4" in missing_files:
        quality_gaps.append("recording_missing")

    return {
        "status": "succeeded" if not command_failures and not missing_files else "partial",
        "tool": "Microsoft WinApp CLI",
        "tool_version": _version(exe),
        "commands": results,
        "files": all_files,
        "file_sizes_bytes": file_sizes,
        "missing_expected_files": missing_files,
        "ui_coverage": {
            "tree_node_count": tree_nodes,
            "interactive_node_count": interactive_nodes,
            "search_match_counts": search_counts,
            "semantic_search_match_total": semantic_search_count,
            "all_search_match_total": all_search_match_count,
            "accessibility_status": (
                "observed" if interactive_nodes or semantic_search_count
                else "limited_or_unavailable"
            ),
            "quality_gaps": quality_gaps,
        },
        "notes": notes,
    }

MEANINGFUL_CONTROL_TYPES = frozenset({
    "Button", "MenuItem", "TabItem", "Edit", "Slider", "ComboBox",
    "CheckBox", "RadioButton", "ListItem", "TreeItem", "SplitButton",
    "Hyperlink", "DataItem", "Spinner", "Toolbar",
})


def summarize_control_types(controls: list[dict[str, Any]]) -> tuple[dict[str, int], int]:
    counts: dict[str, int] = {}
    for item in controls:
        control_type = str(item.get("control_type") or "Unknown")
        counts[control_type] = counts.get(control_type, 0) + 1
    actionable = sum(
        count for control_type, count in counts.items()
        if control_type in MEANINGFUL_CONTROL_TYPES
    )
    return counts, actionable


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

    control_type_counts, meaningful_control_count = summarize_control_types(controls_records)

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
        "control_type_counts": control_type_counts,
        "meaningful_control_count": meaningful_control_count,
        "controls": controls_records,
        "errors": errors[:100],
    })
    return {
        "status": status,
        "backend": "pywinauto-uia",
        "window_count": len(windows_summary),
        "control_count": len(controls_records),
        "control_type_counts": control_type_counts,
        "meaningful_control_count": meaningful_control_count,
        "error_count": len(errors),
        "windows_artifact": "windows.json",
        "controls_artifact": "controls.json",
        "element_limit": MAX_UIA_ELEMENTS,
    }


def _pe_version_strings(pe: Any) -> dict[str, str]:
    """Extract selected VERSIONINFO strings without reading arbitrary file strings."""
    wanted = {
        "CompanyName", "ProductName", "FileDescription", "FileVersion",
        "ProductVersion", "OriginalFilename", "InternalName", "LegalCopyright",
    }
    found: dict[str, str] = {}
    for file_info in getattr(pe, "FileInfo", []) or []:
        for block in file_info if isinstance(file_info, (list, tuple)) else [file_info]:
            for string_table in getattr(block, "StringTable", []) or []:
                for key, value in (getattr(string_table, "entries", {}) or {}).items():
                    key_text = key.decode("utf-8", errors="replace") if isinstance(key, bytes) else str(key)
                    if key_text in wanted:
                        value_text = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)
                        found[key_text] = value_text[:500]
    return found


def _pe_resource_type_counts(pe: Any) -> dict[str, int]:
    """Count PE resource leaf entries grouped by resource type."""
    root = getattr(pe, "DIRECTORY_ENTRY_RESOURCE", None)
    counts: dict[str, int] = {}

    def walk(node: Any, type_name: str | None = None) -> None:
        for entry in getattr(node, "entries", []) or []:
            current_type = type_name
            if type_name is None:
                raw_id = getattr(entry, "id", None)
                name = getattr(getattr(entry, "name", None), "string", None)
                if isinstance(name, bytes):
                    current_type = name.decode("utf-8", errors="replace")
                elif name:
                    current_type = str(name)
                else:
                    current_type = str(raw_id if raw_id is not None else "unknown")
            child = getattr(entry, "directory", None)
            if child is not None:
                walk(child, current_type)
            else:
                counts[current_type or "unknown"] = counts.get(current_type or "unknown", 0) + 1

    if root is not None:
        try:
            walk(root)
        except Exception:
            return {}
    return counts


def _pe_debug_records(pe: Any) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for entry in getattr(pe, "DIRECTORY_ENTRY_DEBUG", []) or []:
        raw = getattr(entry, "entry", None)
        record: dict[str, Any] = {"type": getattr(raw, "Type", None)}
        pdb_name = getattr(raw, "PdbFileName", None)
        if isinstance(pdb_name, bytes):
            record["pdb_path"] = pdb_name.rstrip(b"\0").decode("utf-8", errors="replace")[:1000]
        guid = getattr(raw, "Signature", None)
        if isinstance(guid, bytes):
            record["signature_hex"] = guid.hex()
        if getattr(raw, "Age", None) is not None:
            record["age"] = raw.Age
        records.append(record)
    return records


def inspect_pe_modules(process_names: list[str], output_dir: Path) -> dict[str, Any]:
    """Inventory loaded PE files with metadata useful for dependency analysis.

    This is static binary metadata, not decompilation. It intentionally avoids
    arbitrary string extraction and keeps all module paths host-local in raw output.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        import pefile
    except ImportError:
        return {"status": "unavailable", "reason": "pefile_not_installed"}

    processes = process_inventory(process_names)
    inspected: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    seen_global: set[str] = set()
    process_module_counts: dict[str, int] = {}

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

        process_key = str(process.get("pid", "unknown"))
        inspected_for_process = 0
        for raw_path in candidates[:MAX_MODULES]:
            path = Path(raw_path)
            key = str(path).lower()
            if key in seen_global or not path.is_file():
                continue
            seen_global.add(key)
            pe = None
            try:
                stat = path.stat()
                digest = hashlib.sha256()
                with path.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                        digest.update(chunk)

                record: dict[str, Any] = {
                    "path": str(path),
                    "file_name": path.name,
                    "extension": path.suffix.lower(),
                    "size_bytes": stat.st_size,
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
                    "dll_characteristics": hex(getattr(pe.OPTIONAL_HEADER, "DllCharacteristics", 0)),
                    "size_of_image": getattr(pe.OPTIONAL_HEADER, "SizeOfImage", None),
                    "size_of_headers": getattr(pe.OPTIONAL_HEADER, "SizeOfHeaders", None),
                    "sections": [{
                        "name": section.Name.rstrip(b"\0").decode("ascii", errors="replace"),
                        "virtual_size": section.Misc_VirtualSize,
                        "raw_size": section.SizeOfRawData,
                        "entropy": round(section.get_entropy(), 3),
                    } for section in pe.sections[:96]],
                })

                directory_names = (
                    "IMAGE_DIRECTORY_ENTRY_IMPORT",
                    "IMAGE_DIRECTORY_ENTRY_EXPORT",
                    "IMAGE_DIRECTORY_ENTRY_RESOURCE",
                    "IMAGE_DIRECTORY_ENTRY_DEBUG",
                    "IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT",
                )
                directory_indexes = [
                    pefile.DIRECTORY_ENTRY[name]
                    for name in directory_names
                    if name in getattr(pefile, "DIRECTORY_ENTRY", {})
                ]
                if directory_indexes:
                    try:
                        pe.parse_data_directories(directories=directory_indexes)
                    except Exception as exc:
                        errors.append({"path": str(path), "error": f"directory_parse: {type(exc).__name__}"})

                import_dlls: list[str] = []
                import_symbols: list[dict[str, Any]] = []
                for import_entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []) or []:
                    dll_name = import_entry.dll.decode("utf-8", errors="replace") if isinstance(import_entry.dll, bytes) else str(import_entry.dll)
                    import_dlls.append(dll_name)
                    symbols = []
                    for symbol in (getattr(import_entry, "imports", []) or [])[:500]:
                        raw_name = getattr(symbol, "name", None)
                        symbol_name = raw_name.decode("utf-8", errors="replace") if isinstance(raw_name, bytes) else (str(raw_name) if raw_name else None)
                        item = {
                            "name": symbol_name,
                            "ordinal": getattr(symbol, "ordinal", None),
                            "hint": getattr(symbol, "hint", None),
                        }
                        symbols.append(item)
                    import_symbols.append({"dll": dll_name, "symbols": symbols, "symbol_count": len(getattr(import_entry, "imports", []) or [])})
                record["imports"] = import_dlls[:300]
                record["import_symbols"] = import_symbols[:300]
                record["exports"] = [
                    {
                        "name": symbol.name.decode("utf-8", errors="replace") if isinstance(symbol.name, bytes) else (str(symbol.name) if symbol.name else None),
                        "ordinal": getattr(symbol, "ordinal", None),
                        "address": getattr(symbol, "address", None),
                        "forwarder": getattr(symbol, "forwarder", None).decode("utf-8", errors="replace") if isinstance(getattr(symbol, "forwarder", None), bytes) else getattr(symbol, "forwarder", None),
                    }
                    for symbol in (getattr(getattr(pe, "DIRECTORY_ENTRY_EXPORT", None), "symbols", []) or [])[:1000]
                ]
                record["version_info"] = _pe_version_strings(pe)
                record["resource_type_counts"] = _pe_resource_type_counts(pe)
                record["debug_records"] = _pe_debug_records(pe)
                data_directories = getattr(pe.OPTIONAL_HEADER, "DATA_DIRECTORY", []) or []
                security_directory = data_directories[4] if len(data_directories) > 4 else None
                record["certificate_table_present"] = bool(getattr(security_directory, "Size", 0))
                record["clr_header_present"] = bool(
                    len(data_directories) > 14 and getattr(data_directories[14], "Size", 0)
                )
                inspected.append(record)
                inspected_for_process += 1
            except Exception as exc:
                errors.append({"path": str(path), "error": f"{type(exc).__name__}: {exc}"})
            finally:
                if pe is not None:
                    try:
                        pe.close()
                    except Exception:
                        pass
        process_module_counts[process_key] = inspected_for_process

    result = {
        "status": "succeeded" if inspected else "partial",
        "process_count": len(processes),
        "files_inspected": len(inspected),
        "process_module_counts": process_module_counts,
        "module_limit_per_process": MAX_MODULES,
        "files": inspected,
        "errors": errors[:100],
        "analysis_scope": [
            "PE headers, sections, hashes, version-resource strings, import/export symbols, resources and debug metadata.",
            "Only executable and DLL files discovered as loaded process modules are examined.",
            "User documents, project source files and arbitrary strings are not collected.",
        ],
        "warning": "PE metadata is not source decompilation, reconstructed source code, or proof of runtime behavior.",
    }
    write_json(output_dir / "pe-inventory.json", result)
    return {
        "status": result["status"],
        "process_count": result["process_count"],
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

    selected = set(engine_ids or DEFAULT_DESKTOP_ENGINES)
    if capture_procmon:
        selected.add("sysinternals-procmon")
    if not selected or not selected.issubset(ALLOWED_ENGINE_IDS):
        raise DesktopRunnerError("One or more selected desktop engine IDs are invalid.")
    engine_catalog = load_engine_registry().by_id()
    non_executable = sorted(
        engine_id for engine_id in selected
        if not engine_catalog[engine_id].executable_adapter
    )
    if non_executable:
        raise DesktopRunnerError(
            "Selected engine(s) have catalog entries but no executable adapter: "
            + ", ".join(non_executable)
        )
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
    if "appium-wincore" in selected:
        engines["appium-wincore"] = wincore_capture(
            combined_names,
            output_dir / "appium-wincore",
            webview_enabled=False,
        )
        inspection_logs.append(f"appium-wincore status: {engines['appium-wincore'].get('status')}")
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
    if "lief" in selected:
        engines["lief"] = lief_capture(combined_names, output_dir / "lief")
        inspection_logs.append(f"lief status: {engines['lief'].get('status')}")
    if "ilspycmd" in selected:
        engines["ilspycmd"] = ilspy_capture(combined_names, output_dir / "ilspycmd")
        inspection_logs.append(f"ilspycmd status: {engines['ilspycmd'].get('status')}")
    if "ghidra-headless" in selected:
        engines["ghidra-headless"] = ghidra_capture(
            combined_names, output_dir / "ghidra-headless", enabled=True
        )
        inspection_logs.append(f"ghidra-headless status: {engines['ghidra-headless'].get('status')}")
    if "ffmpeg" in selected:
        engines["ffmpeg"] = ffmpeg_capture(output_dir / "ffmpeg")
        inspection_logs.append(f"ffmpeg status: {engines['ffmpeg'].get('status')}")
    if "ffprobe" in selected:
        engines["ffprobe"] = ffprobe_capture(output_dir / "ffprobe")
        inspection_logs.append(f"ffprobe status: {engines['ffprobe'].get('status')}")
    if "playwright-cdp" in selected:
        engines["playwright-cdp"] = playwright_capture(output_dir / "playwright-cdp")
        inspection_logs.append(f"playwright-cdp status: {engines['playwright-cdp'].get('status')}")
    if "tesseract-ocr" in selected:
        screenshot = output_dir / "appium-wincore" / "appium-screenshot.png"
        if not screenshot.is_file():
            screenshot = output_dir / "winapp-cli" / "screenshot.png"
        engines["tesseract-ocr"] = tesseract_capture(
            screenshot, output_dir / "tesseract-ocr"
        )
        inspection_logs.append(f"tesseract-ocr status: {engines['tesseract-ocr'].get('status')}")

    final_discovery = discover_processes(process_names, secondary_process_names)
    if final_discovery["status"] == "not_found":
        warnings.append("Target application exited during inspection.")

    finished_at = datetime.now(timezone.utc).isoformat()
    winapp_result = engines.get("winapp-cli", {})
    uia_coverage = winapp_result.get("ui_coverage", {}) if isinstance(winapp_result, dict) else {}
    wincore_result = engines.get("appium-wincore", {})
    pywinauto_result = engines.get("pywinauto", {})
    pe_result = engines.get("pefile", {})
    lief_result = engines.get("lief", {})
    ilspy_result = engines.get("ilspycmd", {})

    winapp_files = set(winapp_result.get("files", [])) if isinstance(winapp_result, dict) else set()
    wincore_files = set(wincore_result.get("artifacts", [])) if isinstance(wincore_result, dict) else set()
    has_screenshot = bool(
        wincore_result.get("screenshot_present")
        or "appium-screenshot.png" in wincore_files
        or "screenshot.png" in winapp_files
    )
    has_recording = "recording.mp4" in winapp_files
    has_visual_evidence = has_screenshot or has_recording
    wincore_actionable = int(wincore_result.get("actionable_control_count", 0) or 0) if isinstance(wincore_result, dict) else 0
    has_semantic_uia = bool(
        wincore_actionable
        or uia_coverage.get("interactive_node_count")
        or uia_coverage.get("semantic_search_match_total")
        or (
            isinstance(pywinauto_result, dict)
            and pywinauto_result.get("meaningful_control_count", 0)
        )
    )
    loaded_binary_count = (
        int(pe_result.get("files_inspected", 0) or 0)
        + int(lief_result.get("files_inspected", 0) or 0)
    )
    capture_status = "succeeded" if has_visual_evidence or has_semantic_uia or loaded_binary_count else "partial"
    analysis_maturity = (
        "L2" if has_semantic_uia
        else "L1" if has_visual_evidence or loaded_binary_count
        else "L0"
    )
    coverage_assessment = {
        "process_discovery": {
            "status": initial_discovery.get("status"),
            "process_count": len(initial_discovery.get("processes", [])),
        },
        "visual_evidence": {
            "status": "observed" if has_visual_evidence else "incomplete",
            "screenshot_present": has_screenshot,
            "recording_present": has_recording,
        },
        "semantic_ui_automation": {
            "status": "observed" if has_semantic_uia else "limited_or_unavailable",
            "appium_wincore_tree_nodes": wincore_result.get("tree_node_count", 0) if isinstance(wincore_result, dict) else 0,
            "appium_wincore_actionable_controls": wincore_actionable,
            "winapp_tree_nodes": uia_coverage.get("tree_node_count", 0),
            "winapp_interactive_nodes": uia_coverage.get("interactive_node_count", 0),
            "winapp_search_matches": uia_coverage.get("semantic_search_match_total", 0),
            "pywinauto_controls": pywinauto_result.get("control_count", 0) if isinstance(pywinauto_result, dict) else 0,
            "pywinauto_meaningful_controls": pywinauto_result.get("meaningful_control_count", 0) if isinstance(pywinauto_result, dict) else 0,
        },
        "binary_analysis": {
            "status": "observed" if loaded_binary_count else "limited_or_unavailable",
            "pefile_modules": pe_result.get("files_inspected", 0) if isinstance(pe_result, dict) else 0,
            "lief_modules": lief_result.get("files_inspected", 0) if isinstance(lief_result, dict) else 0,
            "dotnet_source_files": ilspy_result.get("source_file_count", 0) if isinstance(ilspy_result, dict) else 0,
        },
        "application_workflow_semantics": {
            "status": "not_run",
            "note": "No version-pinned Appium scenario was executed during this capture-only inspection. UI trees, screenshots and binary inventories do not prove editing workflows.",
        },
        "media_output_validation": {
            "status": "not_run",
            "note": "No editor export was created or validated by a workflow scenario.",
        },
        "runtime_system_trace": {
            "status": engines.get("sysinternals-procmon", {}).get("status", "not_selected")
            if isinstance(engines.get("sysinternals-procmon", {}), dict)
            else "not_selected",
        },
    }
    quality_gaps: list[str] = []
    if not has_visual_evidence:
        quality_gaps.append("visual_evidence_incomplete")
    if not has_semantic_uia:
        quality_gaps.append("semantic_ui_automation_limited_or_unavailable")
    if loaded_binary_count == 0:
        quality_gaps.append("binary_analysis_limited_or_unavailable")
    if initial_discovery.get("status") == "ambiguous":
        quality_gaps.append("ambiguous_process_discovery")
    if wincore_result.get("status") != "succeeded":
        quality_gaps.append("appium_wincore_capture_not_successful")
    quality_gaps.extend([
        "workflow_scenario_not_executed",
        "project_save_reopen_not_verified",
        "editor_export_not_verified",
    ])
    if not any(
        isinstance(detail, dict) and detail.get("status") in {"succeeded", "partial"}
        for detail in engines.values()
    ):
        quality_gaps.append("no_engine_produced_evidence")

    # A capture-only pass is never a complete reverse-engineering conclusion.
    # L3 requires a separate version-pinned workflow scenario with export oracles.
    overall_status = "partial"
    workflow_suite_status = "not_run"
    conclusion_allowed = False
    if quality_gaps:
        warnings.append("Evidence completeness gaps: " + ", ".join(quality_gaps) + ".")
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
        "capture_status": capture_status,
        "workflow_suite_status": workflow_suite_status,
        "analysis_maturity": analysis_maturity,
        "conclusion_allowed": conclusion_allowed,
        "workflow_suite": None,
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
        "coverage_assessment": coverage_assessment,
        "quality_gaps": quality_gaps,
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

    # Seed report counts with real engine/log artifacts, then create reports once.
    # The final manifest inventory is refreshed afterwards so it also hashes every
    # generated report without making test-results.md count its own report files.
    manifest["evidence"] = collect_evidence_inventory(output_dir)
    write_session_reports(output_dir, manifest, initial_discovery)
    manifest["evidence"] = collect_evidence_inventory(output_dir)
    write_json(output_dir / "manifest.json", manifest)
    write_json(output_dir / "desktop-session.json", manifest)
    return manifest
