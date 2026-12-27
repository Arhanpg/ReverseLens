"""Optional static-analysis adapters for loaded Windows PE modules.

LIEF provides a second parser; ILSpyCmd decompiles only managed assemblies; Ghidra
is an explicit heavy opt-in. These tools are not claimed to recover original source.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import psutil


MAX_LIEF_MODULES = 80
MAX_MODULE_BYTES = 160 * 1024 * 1024
MAX_DOTNET_ASSEMBLIES = 8
DEFAULT_TIMEOUT_SECONDS = 180


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _wanted_names(process_names: list[str]) -> set[str]:
    return {Path(name.strip()).name.lower().removesuffix(".exe") for name in process_names if name.strip()}


def loaded_pe_paths(process_names: list[str]) -> list[dict[str, Any]]:
    wanted = _wanted_names(process_names)
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for process in psutil.process_iter(["pid", "name", "exe"]):
        try:
            name = str(process.info.get("name") or "").lower().removesuffix(".exe")
            exe_path = str(process.info.get("exe") or "")
            exe_stem = Path(exe_path).stem.lower()
            if name not in wanted and exe_stem not in wanted:
                continue
            candidates: list[tuple[str, str]] = []
            if exe_path:
                candidates.append((exe_path, "executable"))
            try:
                maps = process.memory_maps(grouped=False)
            except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                maps = []
            for item in maps:
                path = str(getattr(item, "path", "") or "")
                if path.lower().endswith((".exe", ".dll")):
                    candidates.append((path, "loaded_module"))
            for raw_path, role in candidates:
                key = os.path.normcase(raw_path)
                if key in seen:
                    continue
                seen.add(key)
                path = Path(raw_path)
                try:
                    if not path.is_file():
                        continue
                    stat = path.stat()
                    rows.append({
                        "path": str(path),
                        "file_name": path.name,
                        "pid": int(process.info["pid"]),
                        "process_name": process.info.get("name"),
                        "role": role,
                        "size_bytes": stat.st_size,
                        "mtime_ns": stat.st_mtime_ns,
                    })
                except OSError:
                    continue
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            continue
    return rows


def _safe_iter(value: Any, limit: int = 1000) -> list[Any]:
    try:
        return list(value)[:limit]
    except Exception:
        return []


def lief_capture(process_names: list[str], output_dir: Path) -> dict[str, Any]:
    """Parse a bounded set of loaded modules with LIEF, recording structured metadata."""
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        import lief
    except ImportError:
        return {"status": "unavailable", "reason": "lief_not_installed"}

    candidates = loaded_pe_paths(process_names)
    records: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    truncated: list[str] = []
    for candidate in candidates[:MAX_LIEF_MODULES]:
        path = Path(candidate["path"])
        if candidate["size_bytes"] > MAX_MODULE_BYTES:
            truncated.append(path.name)
            continue
        digest = hashlib.sha256()
        try:
            with path.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
            binary = lief.PE.parse(path)
            if binary is None:
                errors.append({"file": path.name, "error": "LIEF parser returned null"})
                continue

            imports = []
            for descriptor in _safe_iter(getattr(binary, "imports", []), 500):
                imports.append({
                    "library": str(getattr(descriptor, "name", ""))[:300],
                    "entries": [
                        {
                            "name": str(getattr(entry, "name", "") or "")[:300],
                            "ordinal": getattr(entry, "ordinal", None),
                            "iat_address": getattr(entry, "iat_address", None),
                        }
                        for entry in _safe_iter(getattr(descriptor, "entries", []), 500)
                    ],
                })
            exports_obj = getattr(binary, "get_export", None)
            exports = []
            if callable(exports_obj):
                try:
                    export_dir = exports_obj()
                    exports = [
                        {
                            "name": str(getattr(entry, "name", "") or "")[:300],
                            "ordinal": getattr(entry, "ordinal", None),
                            "address": getattr(entry, "address", None),
                        }
                        for entry in _safe_iter(getattr(export_dir, "entries", []), 2000)
                    ]
                except Exception:
                    exports = []

            header = getattr(binary, "header", None)
            optional = getattr(binary, "optional_header", None)
            sections = []
            for section in _safe_iter(getattr(binary, "sections", []), 128):
                sections.append({
                    "name": str(getattr(section, "name", ""))[:80],
                    "virtual_size": getattr(section, "virtual_size", None),
                    "sizeof_raw_data": getattr(section, "sizeof_raw_data", None),
                    "entropy": getattr(section, "entropy", None),
                    "characteristics": str(getattr(section, "characteristics", ""))[:250],
                })
            records.append({
                **candidate,
                "sha256": digest.hexdigest(),
                "machine": str(getattr(header, "machine", "")),
                "numberof_sections": getattr(header, "numberof_sections", None),
                "timestamp": str(getattr(header, "time_date_stamps", "")),
                "entrypoint": getattr(optional, "addressof_entrypoint", None),
                "imagebase": getattr(optional, "imagebase", None),
                "sizeof_image": getattr(optional, "sizeof_image", None),
                "sections": sections,
                "imports": imports,
                "exports": exports,
                "has_signatures": bool(getattr(binary, "has_signatures", False)),
                "lief_version": getattr(lief, "__version__", "unknown"),
            })
        except Exception as exc:
            errors.append({"file": path.name, "error": f"{type(exc).__name__}: {exc}"[:500]})

    result = {
        "status": "succeeded" if records else ("partial" if errors or candidates else "empty"),
        "tool": "LIEF",
        "tool_version": getattr(lief, "__version__", "unknown"),
        "candidate_module_count": len(candidates),
        "files_inspected": len(records),
        "files_skipped_oversize": truncated,
        "errors": errors[:100],
        "files": records,
        "warning": "LIEF metadata is static evidence; it is not original source code or proof of application behavior.",
    }
    _write_json(output_dir / "lief-inventory.json", result)
    return {
        "status": result["status"],
        "tool": result["tool"],
        "tool_version": result["tool_version"],
        "candidate_module_count": result["candidate_module_count"],
        "files_inspected": result["files_inspected"],
        "error_count": len(errors),
        "artifact": "lief-inventory.json",
        "warning": result["warning"],
    }


def _is_managed_assembly(path: Path) -> bool:
    try:
        import pefile
        pe = pefile.PE(str(path), fast_load=True)
        try:
            directories = getattr(pe.OPTIONAL_HEADER, "DATA_DIRECTORY", []) or []
            clr_index = pefile.DIRECTORY_ENTRY.get("IMAGE_DIRECTORY_ENTRY_COM_DESCRIPTOR", 14)
            return len(directories) > clr_index and bool(getattr(directories[clr_index], "Size", 0))
        finally:
            pe.close()
    except Exception:
        return False


def ilspy_capture(process_names: list[str], output_dir: Path) -> dict[str, Any]:
    """Decompile a bounded set of loaded managed assemblies with ILSpyCmd."""
    output_dir.mkdir(parents=True, exist_ok=True)
    exe = shutil.which("ilspycmd")
    if not exe:
        return {"status": "unavailable", "reason": "ilspycmd_not_installed"}

    candidates = [
        row for row in loaded_pe_paths(process_names)
        if Path(row["path"]).suffix.lower() in {".exe", ".dll"}
        and row["size_bytes"] <= MAX_MODULE_BYTES
        and _is_managed_assembly(Path(row["path"]))
    ]
    candidates.sort(key=lambda row: (row["role"] != "executable", row["size_bytes"]), reverse=False)
    selected = candidates[:MAX_DOTNET_ASSEMBLIES]
    results: list[dict[str, Any]] = []
    for index, candidate in enumerate(selected):
        source = Path(candidate["path"])
        safe_name = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in source.stem)[:80]
        target = output_dir / "decompiled" / f"{index+1:02d}-{safe_name}"
        target.mkdir(parents=True, exist_ok=True)
        command = [exe, "-p", "-o", str(target), str(source)]
        try:
            run = subprocess.run(
                command, capture_output=True, text=True, errors="replace",
                timeout=DEFAULT_TIMEOUT_SECONDS, check=False, shell=False,
            )
            files = [p for p in target.rglob("*.cs") if p.is_file()]
            results.append({
                "file_name": source.name,
                "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "status": "succeeded" if run.returncode == 0 and files else "partial",
                "return_code": run.returncode,
                "source_file_count": len(files),
                "output_directory": target.relative_to(output_dir).as_posix(),
                "stdout_tail": run.stdout[-2000:],
                "stderr_tail": run.stderr[-2000:],
            })
        except subprocess.TimeoutExpired:
            results.append({"file_name": source.name, "status": "timed_out", "output_directory": target.relative_to(output_dir).as_posix()})
        except OSError as exc:
            results.append({"file_name": source.name, "status": "failed", "error": f"{type(exc).__name__}: {exc}"})

    result = {
        "status": "succeeded" if any(row.get("status") == "succeeded" for row in results) else ("not_applicable" if not candidates else "partial"),
        "tool": "ILSpyCmd",
        "candidate_managed_assembly_count": len(candidates),
        "assemblies_selected": len(selected),
        "assemblies": results,
        "warning": "Only .NET managed assemblies are handled. Decompiled C# is reconstructed output, not the original source tree.",
    }
    _write_json(output_dir / "ilspy-summary.json", result)
    return {
        "status": result["status"],
        "candidate_managed_assembly_count": len(candidates),
        "assemblies_selected": len(selected),
        "source_file_count": sum(row.get("source_file_count", 0) for row in results),
        "artifact": "ilspy-summary.json",
        "warning": result["warning"],
    }


def _find_ghidra_headless() -> Path | None:
    home = os.getenv("GHIDRA_HOME")
    if home:
        candidates = [
            Path(home) / "support" / "analyzeHeadless.bat",
            Path(home) / "support" / "analyzeHeadless",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return candidate
    path = shutil.which("analyzeHeadless.bat") or shutil.which("analyzeHeadless")
    return Path(path) if path else None


def ghidra_capture(
    process_names: list[str],
    output_dir: Path,
    *,
    enabled: bool = False,
) -> dict[str, Any]:
    """Run Ghidra headless only when explicitly requested; never batch every loaded DLL."""
    output_dir.mkdir(parents=True, exist_ok=True)
    if not enabled:
        return {"status": "not_requested"}
    analyzer = _find_ghidra_headless()
    if analyzer is None:
        return {"status": "unavailable", "reason": "GHIDRA_HOME_or_analyzeHeadless_not_found"}

    candidates = loaded_pe_paths(process_names)
    executable = next((Path(row["path"]) for row in candidates if row["role"] == "executable" and Path(row["path"]).suffix.lower() == ".exe"), None)
    if executable is None:
        return {"status": "partial", "reason": "primary_executable_path_unavailable"}

    project_dir = output_dir / "project"
    project_name = "ReverseLens_Desktop_Analysis"
    project_dir.mkdir(parents=True, exist_ok=True)
    script_dir = Path(__file__).resolve().parents[2] / "scripts" / "ghidra"
    script_file = script_dir / "ExportFunctions.java"
    functions_json = output_dir / "ghidra-functions.json"
    if not script_file.is_file():
        return {"status": "blocked", "reason": "ExportFunctions.java_script_missing"}
    command = [
        str(analyzer), str(project_dir), project_name,
        "-import", str(executable),
        "-analysisTimeoutPerFile", "900",
        "-scriptPath", str(script_dir),
        "-postScript", "ExportFunctions.java", str(functions_json), "300",
        "-deleteProject",
    ]
    try:
        if analyzer.suffix.lower() == ".bat":
            import subprocess as _subprocess
            command_line = _subprocess.list2cmdline(command)
            invocation = ["cmd.exe", "/d", "/s", "/c", command_line]
        else:
            invocation = command
        result = subprocess.run(
            invocation, capture_output=True, text=True, errors="replace",
            timeout=1800, check=False, shell=False,
        )
        (output_dir / "ghidra-stdout.log").write_text(result.stdout[-500_000:], encoding="utf-8")
        (output_dir / "ghidra-stderr.log").write_text(result.stderr[-100_000:], encoding="utf-8")
        return {
            "status": "succeeded" if result.returncode == 0 else "failed",
            "tool": "Ghidra Headless Analyzer",
            "return_code": result.returncode,
            "primary_executable": executable.name,
            "function_export_present": functions_json.is_file(),
            "function_export_artifact": "ghidra-functions.json" if functions_json.is_file() else None,
            "stdout_artifact": "ghidra-stdout.log",
            "stderr_artifact": "ghidra-stderr.log",
            "warning": "Ghidra pseudocode is machine-code-derived reconstruction, not original source code, original comments or proof of runtime behavior.",
        }
    except subprocess.TimeoutExpired:
        return {"status": "timed_out", "tool": "Ghidra Headless Analyzer", "primary_executable": executable.name}
