"""Sequential multi-application source-recovery discovery and benchmarking batch runner.

Never guesses installation paths, never launches/installs/uninstalls/modifies targets,
and calls `run_source_benchmark` once per discovered application (no duplicate extraction).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .registry import DesktopCatalog, DesktopTarget, load_catalog
from .source_benchmark import run_source_benchmark
from .source_recovery import SourceRecoveryError, check_source_engines, source_revision_metadata

UNINSTALL_REG_ROOTS = (
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
)
ICON_PATH_RE = re.compile(r'^\s*"?([^",]+?\.exe)"?(?:\s*,\s*-?\d+)?\s*$', re.IGNORECASE)
REJECT_NAME_TOKENS = ("installer", "setup", "updater", "uninstall", "uninstaller", "redistributable", "runtime", "sdk", "rpc")


def _paths_overlap(left: Path, right: Path) -> bool:
    """Return true when either resolved path contains the other."""
    a = left.expanduser().resolve()
    b = right.expanduser().resolve()
    return a == b or a in b.parents or b in a.parents


def _repository_root() -> Path | None:
    """Find the checkout root when running from a Git working tree."""
    for parent in Path(__file__).resolve().parents:
        if (parent / ".git").exists():
            return parent
    return None


def _validate_batch_output(output: Path, discoveries: list[dict[str, Any]]) -> None:
    """Fail before creating files if reports could touch source or target installations."""
    if output.exists() and not output.is_dir():
        raise SourceRecoveryError(f"Batch output path exists and is not a directory: {output}")

    repository_root = _repository_root()
    if repository_root is not None and _paths_overlap(output, repository_root):
        raise SourceRecoveryError(
            f"Batch output must be outside the ReverseLens repository tree: {repository_root}"
        )

    if output.exists():
        try:
            if next(output.iterdir(), None) is not None:
                raise SourceRecoveryError(
                    f"Batch output directory must be empty to prevent stale-result mixing: {output}"
                )
        except OSError as exc:
            raise SourceRecoveryError(f"Cannot inspect batch output directory: {output}: {exc}") from exc

    for discovery in discoveries:
        if discovery.get("status") != "discovered" or not discovery.get("path"):
            continue
        application_path = Path(discovery["path"]).expanduser().resolve()
        application_root = application_path.parent if application_path.is_file() else application_path
        if _paths_overlap(output, application_root):
            raise SourceRecoveryError(
                f"Batch output must not overlap an application installation: "
                f"{discovery.get('application_id')} ({application_root})"
            )


def _clean_install_path(raw: str | None) -> Path | None:
    if not raw or not isinstance(raw, str):
        return None
    cleaned = os.path.expandvars(raw.strip().strip('"'))
    if not cleaned:
        return None
    m = ICON_PATH_RE.match(cleaned)
    candidate_str = m.group(1).strip() if m else cleaned
    path = Path(candidate_str)
    if path.exists():
        return path
    return None


def read_windows_uninstall_entries() -> list[dict[str, Any]]:
    """Read HKLM/WOW6432Node/HKCU Uninstall keys cleanly on Windows."""
    if os.name != "nt":
        return []
    import winreg

    rows: list[dict[str, Any]] = []
    hives = (
        (winreg.HKEY_LOCAL_MACHINE, UNINSTALL_REG_ROOTS[0]),
        (winreg.HKEY_LOCAL_MACHINE, UNINSTALL_REG_ROOTS[1]),
        (winreg.HKEY_CURRENT_USER, UNINSTALL_REG_ROOTS[0]),
    )
    for hive, subkey in hives:
        try:
            with winreg.OpenKey(hive, subkey) as root_key:
                count, _, _ = winreg.QueryInfoKey(root_key)
                for idx in range(count):
                    try:
                        name = winreg.EnumKey(root_key, idx)
                        with winreg.OpenKey(root_key, name) as item_key:
                            def _val(key_name: str) -> str | None:
                                try:
                                    v, _ = winreg.QueryValueEx(item_key, key_name)
                                    return str(v).strip() if v is not None else None
                                except OSError:
                                    return None

                            display_name = _val("DisplayName")
                            if not display_name:
                                continue
                            rows.append({
                                "source": "registry",
                                "display_name": display_name,
                                "display_version": _val("DisplayVersion"),
                                "publisher": _val("Publisher"),
                                "install_location": _val("InstallLocation"),
                                "display_icon": _val("DisplayIcon"),
                            })
                    except OSError:
                        continue
        except OSError:
            continue
    return rows


def read_start_menu_shortcuts() -> list[dict[str, Any]]:
    """Resolve Start Menu .lnk targets safely via PowerShell WScript.Shell."""
    if os.name != "nt":
        return []
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        "$shell = New-Object -ComObject WScript.Shell;"
        "$roots = @(\"$env:ProgramData\\Microsoft\\Windows\\Start Menu\\Programs\","
        "\"$env:APPDATA\\Microsoft\\Windows\\Start Menu\\Programs\") | Where-Object { Test-Path $_ };"
        "$out = @();"
        "foreach ($r in $roots) {"
        "  Get-ChildItem -Path $r -Filter '*.lnk' -Recurse -ErrorAction SilentlyContinue | ForEach-Object {"
        "    $lnk = $shell.CreateShortcut($_.FullName);"
        "    if ($lnk.TargetPath) {"
        "      $out += [pscustomobject]@{ shortcut_name=$_.BaseName; target_path=$lnk.TargetPath }"
        "    }"
        "  }"
        "};"
        "$out | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, errors="replace", timeout=30, check=False, shell=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        data = json.loads(proc.stdout)
        items = data if isinstance(data, list) else [data]
        return [
            {
                "source": "start_menu_shortcut",
                "display_name": str(item.get("shortcut_name") or ""),
                "target_path": str(item.get("target_path") or ""),
            }
            for item in items
            if isinstance(item, dict) and item.get("target_path")
        ]
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return []


def _app_root_from_exe(exe_path: Path) -> Path:
    parent = exe_path.parent
    # Standard app layouts place launchers in <install-root>\bin\app.exe (e.g. Android Studio).
    if parent.name.lower() == "bin" and parent.parent != parent and parent.parent.is_dir():
        return parent.parent
    return parent


def read_appx_packages() -> list[dict[str, Any]]:
    """Read installed MSIX/Store packages safely (e.g. Microsoft Clipchamp)."""
    if os.name != "nt":
        return []
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        "Get-AppxPackage | Where-Object { $_.InstallLocation } | "
        "Select-Object Name, Version, Publisher, InstallLocation | "
        "ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, errors="replace", timeout=30, check=False, shell=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        data = json.loads(proc.stdout)
        items = data if isinstance(data, list) else [data]
        return [
            {
                "source": "appx_package",
                "display_name": str(item.get("Name") or ""),
                "display_version": str(item.get("Version") or "") or None,
                "publisher": str(item.get("Publisher") or "") or None,
                "install_location": str(item.get("InstallLocation") or ""),
            }
            for item in items
            if isinstance(item, dict) and item.get("InstallLocation")
        ]
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return []


def _name_matches_target(display_name: str, target: DesktopTarget) -> bool:
    norm = display_name.strip().lower()
    if not norm:
        return False
    if any(tok in norm for tok in REJECT_NAME_TOKENS):
        return False
    # Normalize common Uninstall Registry prefixes/suffixes (e.g. "Microsoft Visual Studio Code (User)",
    # "Wondershare Filmora 16(Build 16.2.11.23778)").
    cleaned = re.sub(r"\s*\((?:user|machine|64-bit|32-bit|x64|x86|build\s+[^)]+)\)\s*$", "", norm).strip()
    variants = {norm, cleaned}
    if target.publisher:
        pub_first = target.publisher.lower().split()[0].rstrip(".,")
        if len(pub_first) >= 4 and cleaned.startswith(pub_first + " "):
            variants.add(cleaned[len(pub_first) + 1:].strip())
    candidates = {target.display_name.lower(), *(a.lower() for a in target.aliases)}
    for variant in variants:
        for cand in candidates:
            if len(cand) < 3:
                if variant == cand:
                    return True
                continue
            pattern = r"^" + re.escape(cand) + r"(?:\s+v?\d[\w.]*|\s+desktop|\s+editor|\s+file manager|\s+pro|\s+studio|\s+community)?$"
            if variant == cand or re.match(pattern, variant):
                return True
    return False


def _publisher_compatible(entry_pub: str | None, target: DesktopTarget) -> bool:
    if not entry_pub or not target.publisher:
        return True
    ep = entry_pub.lower()
    tp = target.publisher.lower()
    first_word = tp.split()[0] if tp.split() else ""
    return tp in ep or ep in tp or (len(first_word) >= 4 and first_word in ep)


# Microsoft Store MSIX packages often carry a GUID CN subject DN instead of the display publisher name.
KNOWN_APPX_PUBLISHERS: dict[str, set[str]] = {
    "clipchamp": {"cn=33f0f141-36f3-4ec2-a77d-51b53d0ba0e4"},
}


def _appx_publisher_compatible(entry_pub: str | None, target: DesktopTarget) -> bool:
    if _publisher_compatible(entry_pub, target):
        return True
    if not entry_pub:
        return False
    allowed = KNOWN_APPX_PUBLISHERS.get(target.application_id.lower(), set())
    return entry_pub.strip().lower() in allowed


def load_path_map(path_map_file: Path | None) -> dict[str, dict[str, str | None]]:
    if path_map_file is None:
        return {}
    raw = json.loads(path_map_file.expanduser().read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise SourceRecoveryError("path-map file must contain a JSON object mapping application_id to path.")
    parsed: dict[str, dict[str, str | None]] = {}
    for app_id, val in raw.items():
        if isinstance(val, str):
            parsed[app_id.strip().lower()] = {"path": val, "version": None}
        elif isinstance(val, dict) and isinstance(val.get("path"), str):
            parsed[app_id.strip().lower()] = {
                "path": val["path"],
                "version": str(val["version"]) if val.get("version") else None,
            }
        else:
            raise SourceRecoveryError(f"Invalid path-map entry for '{app_id}'.")
    return parsed


def resolve_target_installations(
    targets: list[DesktopTarget],
    *,
    path_map: dict[str, dict[str, str | None]] | None = None,
    registry_entries: list[dict[str, Any]] | None = None,
    shortcut_entries: list[dict[str, Any]] | None = None,
    appx_entries: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Resolve authoritative local installation paths without ever guessing."""
    pmap = path_map or {}
    reg = registry_entries if registry_entries is not None else read_windows_uninstall_entries()
    shortcuts = shortcut_entries if shortcut_entries is not None else read_start_menu_shortcuts()
    appx = appx_entries if appx_entries is not None else read_appx_packages()
    resolved: list[dict[str, Any]] = []

    for target in targets:
        aid = target.application_id.lower()
        # 1. Explicit user path-map override
        if aid in pmap:
            override = _clean_install_path(pmap[aid]["path"])
            if override is not None:
                resolved.append({
                    "application_id": target.application_id,
                    "display_name": target.display_name,
                    "status": "discovered",
                    "source": "path_map",
                    "path": str(override),
                    "version": pmap[aid].get("version"),
                    "publisher": target.publisher,
                    "reason": None,
                })
            else:
                resolved.append({
                    "application_id": target.application_id,
                    "display_name": target.display_name,
                    "status": "unresolved",
                    "source": "path_map",
                    "path": pmap[aid]["path"],
                    "version": pmap[aid].get("version"),
                    "publisher": target.publisher,
                    "reason": "path_map_target_does_not_exist",
                })
            continue

        # 2. Windows Uninstall Registry (InstallLocation or DisplayIcon exe)
        found: dict[str, Any] | None = None
        for entry in reg:
            if not _name_matches_target(entry.get("display_name", ""), target):
                continue
            if not _publisher_compatible(entry.get("publisher"), target):
                continue
            loc = _clean_install_path(entry.get("install_location"))
            icon = _clean_install_path(entry.get("display_icon"))
            chosen = loc if (loc and loc.is_dir()) else (_app_root_from_exe(icon) if (icon and icon.is_file()) else None)
            if chosen is not None:
                found = {
                    "application_id": target.application_id,
                    "display_name": target.display_name,
                    "status": "discovered",
                    "source": "uninstall_registry",
                    "path": str(chosen),
                    "version": entry.get("display_version"),
                    "publisher": entry.get("publisher") or target.publisher,
                    "reason": None,
                }
                break

        # 3. Start Menu shortcut target resolution
        if found is None:
            for sc in shortcuts:
                if not _name_matches_target(sc.get("display_name", ""), target):
                    continue
                target_path = _clean_install_path(sc.get("target_path"))
                if target_path is None:
                    continue
                stem = target_path.stem.lower()
                primary_stems = {p.lower().removesuffix(".exe") for p in (*target.processes.primary, *target.processes.secondary)}
                if stem not in primary_stems:
                    continue
                # Avoid pointing at C:\Windows\System32 or launcher stubs without app dir
                if "windows\\system32" in str(target_path).lower():
                    continue
                found = {
                    "application_id": target.application_id,
                    "display_name": target.display_name,
                    "status": "discovered",
                    "source": "start_menu_shortcut",
                    "path": str(_app_root_from_exe(target_path) if target_path.is_file() else target_path),
                    "version": None,
                    "publisher": target.publisher,
                    "reason": None,
                }
                break

        # 4. Windows Store / MSIX package lookup (e.g. Microsoft Clipchamp)
        if found is None:
            for pkg in appx:
                pkg_name = str(pkg.get("display_name") or "").lower()
                pkg_id_tokens = {target.application_id.lower(), *(a.lower() for a in target.aliases)}
                if not any(pkg_name == tok or pkg_name.endswith("." + tok) for tok in pkg_id_tokens):
                    continue
                if not _appx_publisher_compatible(pkg.get("publisher"), target):
                    continue
                loc = _clean_install_path(pkg.get("install_location"))
                if loc is not None and loc.is_dir():
                    found = {
                        "application_id": target.application_id,
                        "display_name": target.display_name,
                        "status": "discovered",
                        "source": "appx_package",
                        "path": str(loc),
                        "version": pkg.get("display_version"),
                        "publisher": target.publisher,
                        "reason": None,
                    }
                    break

        if found is not None:
            resolved.append(found)
        else:
            resolved.append({
                "application_id": target.application_id,
                "display_name": target.display_name,
                "status": "not_installed_or_unresolved",
                "source": None,
                "path": None,
                "version": None,
                "publisher": target.publisher,
                "reason": "no_verified_registry_shortcut_or_path_map_entry",
            })

    return resolved


def run_source_batch(
    output_dir: Path,
    *,
    all_installed: bool = False,
    apps: list[str] | None = None,
    path_map_file: Path | None = None,
    native: bool = False,
    analysis: bool = False,
    preinstalled_only: bool = True,
    max_files: int = 20_000,
    max_total_mb: int = 4_096,
    max_engine_inputs: int = 1000,
    max_native_inputs: int = 12,
    catalog: DesktopCatalog | None = None,
    registry_entries: list[dict[str, Any]] | None = None,
    shortcut_entries: list[dict[str, Any]] | None = None,
    benchmark_fn=None,
) -> dict[str, Any]:
    """Run source-benchmark sequentially across discovered local desktop applications."""
    cat = catalog or load_catalog()
    pmap = load_path_map(path_map_file)

    if not preinstalled_only:
        raise SourceRecoveryError(
            "source-batch is always read-only; pass --preinstalled-only to acknowledge this safety mode."
        )
    if not 1 <= max_files <= 100_000 or not 64 <= max_total_mb <= 32_768:
        raise SourceRecoveryError("Batch scan limits must be max-files 1..100000 and max-total-mb 64..32768.")
    if not 1 <= max_engine_inputs <= 10_000:
        raise SourceRecoveryError("Per-engine input limit must be between 1 and 10000.")
    if not 1 <= max_native_inputs <= 1000:
        raise SourceRecoveryError("Native-analysis input limit must be between 1 and 1000.")

    if apps:
        targets = []
        seen_ids: set[str] = set()
        for requested_app in apps:
            if not requested_app or not requested_app.strip():
                continue
            target = cat.get(requested_app)
            if target.application_id not in seen_ids:
                targets.append(target)
                seen_ids.add(target.application_id)
    elif all_installed:
        targets = list(cat.targets)
    else:
        raise SourceRecoveryError("Specify --all-installed or --apps <id1,id2,...>.")

    if not targets:
        raise SourceRecoveryError("No application targets were selected.")

    unknown_path_map_ids = sorted(set(pmap) - set(cat.by_id()))
    if unknown_path_map_ids:
        raise SourceRecoveryError(
            "Unknown application IDs in path-map: " + ", ".join(unknown_path_map_ids)
        )

    out = output_dir.expanduser().resolve()
    engine_info = check_source_engines()
    discoveries = resolve_target_installations(
        targets,
        path_map=pmap,
        registry_entries=registry_entries,
        shortcut_entries=shortcut_entries,
    )
    # Validate every destination before creating the first report file. This
    # prevents an accidental --out under Program Files or inside the checkout
    # from mutating an installed application or polluting Git status.
    _validate_batch_output(out, discoveries)

    out.mkdir(parents=True, exist_ok=True)
    started_iso = datetime.now(timezone.utc).isoformat()
    started_perf = time.perf_counter()

    (out / "engine-availability.json").write_text(json.dumps(engine_info, indent=2), encoding="utf-8")
    ready_engines = [e["engine_id"] for e in engine_info["engines"] if e["ready"]]
    unavailable_engines = [e["engine_id"] for e in engine_info["engines"] if not e["ready"]]
    target_by_id = cat.by_id()
    runner = benchmark_fn or run_source_benchmark

    app_results: list[dict[str, Any]] = []
    for disc in discoveries:
        aid = disc["application_id"]
        target = target_by_id[aid]
        entry: dict[str, Any] = {
            "application_id": aid,
            "display_name": disc["display_name"],
            "category": target.category,
            "detected_version": disc.get("version"),
            "discovery_source": disc.get("source"),
            "resolved_path": disc.get("path"),
            "installation_status": disc["status"],
            "benchmark_status": "skipped",
            "duration_seconds": 0.0,
            "original_source_detected": 0,
            "original_source_copied": 0,
            "archive_files_extracted": 0,
            "archive_bytes_extracted": 0,
            "reconstructed_source_files": 0,
            "reconstruction_status": "not_run",
            "reconstruction": {},
            "scan_completeness": {"status": "not_run"},
            "bytes_scanned": 0,
            "files_inventoried": 0,
            "engines_available": ready_engines,
            "engines_executed": [],
            "engines_unsupported": [],
            "engines_unavailable": [],
            "engines_not_ready": unavailable_engines,
            "engines_failed": [],
            "engines_timed_out": [],
            "engines_skipped": [],
            "engines_unknown": [],
            "engine_statuses": {},
            "engine_quality_statuses": {},
            "engine_inputs_omitted": {},
            "output_directory": None,
            "error": disc.get("reason"),
            "limitations": [
                "Read-only static inspection; target application was not launched, installed, or modified.",
                "Native pseudocode and decompiler outputs are not original proprietary source code.",
            ],
        }
        if disc["status"] != "discovered" or not disc["path"]:
            app_results.append(entry)
            continue

        app_out = out / aid
        t0 = time.perf_counter()
        try:
            report = runner(
                Path(disc["path"]),
                app_out,
                max_files=max_files,
                max_total_mb=max_total_mb,
                max_engine_inputs=max_engine_inputs,
                max_native_inputs=max_native_inputs,
                native=native,
                analysis=analysis,
                primary_process_names=list(target.processes.primary),
            )
            entry["duration_seconds"] = round(time.perf_counter() - t0, 4)
            entry["benchmark_status"] = report.get("source_recovery_status", "partial")
            entry["output_directory"] = str(app_out)
            entry["files_inventoried"] = report.get("files_inventoried", 0)
            entry["bytes_scanned"] = report.get("bytes_scanned", 0)
            entry["original_source_detected"] = report.get("original_source_detected", 0)
            entry["original_source_copied"] = report.get("original_source_copied", 0)
            entry["archive_files_extracted"] = report.get("archive_files_extracted", 0)
            entry["archive_bytes_extracted"] = report.get("archive_bytes_extracted", 0)
            entry["reconstructed_source_files"] = report.get("reconstructed_source_files", 0)
            entry["reconstruction_status"] = report.get("reconstruction_status", "unknown")
            entry["reconstruction"] = report.get("reconstruction", {})
            entry["scan_completeness"] = report.get("scan_completeness", {"status": "unknown"})
            entry["error"] = None

            executed, unsupported, unavailable, failed, timed_out, skipped, unknown = [], [], [], [], [], [], []
            engine_statuses: dict[str, str] = {}
            engine_quality_statuses: dict[str, str] = {}
            engine_inputs_omitted: dict[str, int] = {}
            for eng in report.get("engines", []):
                if not isinstance(eng, dict):
                    continue
                eid = eng.get("engine_id")
                if not isinstance(eid, str) or not eid:
                    continue
                st = str(eng.get("status") or "unknown")
                engine_statuses[eid] = st
                if eng.get("quality_status"):
                    engine_quality_statuses[eid] = str(eng["quality_status"])
                if int(eng.get("inputs_omitted", 0) or 0):
                    engine_inputs_omitted[eid] = int(eng["inputs_omitted"])
                if st in {"succeeded", "partial", "empty"}:
                    executed.append(eid)
                elif st in {"not_applicable", "unsupported", "unsupported_format"}:
                    unsupported.append(eid)
                elif st in {"unavailable", "not_available"}:
                    unavailable.append(eid)
                elif st in {"failed", "error"}:
                    failed.append(eid)
                elif st in {"timed_out", "timeout"}:
                    timed_out.append(eid)
                elif st in {"skipped", "not_requested", "not_run"}:
                    skipped.append(eid)
                else:
                    unknown.append(eid)
            entry["engines_executed"] = sorted(set(executed))
            entry["engines_unsupported"] = sorted(set(unsupported))
            entry["engines_unavailable"] = sorted(set(unavailable))
            entry["engines_failed"] = sorted(set(failed))
            entry["engines_timed_out"] = sorted(set(timed_out))
            entry["engines_skipped"] = sorted(set(skipped))
            entry["engines_unknown"] = sorted(set(unknown))
            entry["engine_statuses"] = engine_statuses
            entry["engine_quality_statuses"] = engine_quality_statuses
            entry["engine_inputs_omitted"] = engine_inputs_omitted
        except Exception as exc:
            entry["duration_seconds"] = round(time.perf_counter() - t0, 4)
            entry["benchmark_status"] = "failed"
            entry["output_directory"] = str(app_out)
            entry["error"] = f"{type(exc).__name__}: {exc}"
        app_results.append(entry)

    finished_iso = datetime.now(timezone.utc).isoformat()
    summary = {
        "schema_version": "1.0.0",
        "batch_type": "source-recovery-batch",
        "source_revision": source_revision_metadata(),
        "preinstalled_only": preinstalled_only,
        "native_enabled": native,
        "analysis_enabled": analysis,
        "max_files": max_files,
        "max_total_mb": max_total_mb,
        "max_engine_inputs": max_engine_inputs,
        "max_native_inputs": max_native_inputs,
        "started_at": started_iso,
        "finished_at": finished_iso,
        "total_duration_seconds": round(time.perf_counter() - started_perf, 4),
        "targets_requested": len(targets),
        "targets_discovered": sum(1 for r in app_results if r["installation_status"] == "discovered"),
        "targets_skipped": sum(1 for r in app_results if r["installation_status"] != "discovered"),
        "targets_failed": sum(1 for r in app_results if r["benchmark_status"] == "failed"),
        "apps_with_reconstruction_output": sum(
            1 for r in app_results if r["reconstruction_status"] in {"output_generated", "partial_output"}
        ),
        "apps_blocked_missing_dependencies": sum(
            1 for r in app_results if r["reconstruction_status"] == "blocked_missing_dependencies"
        ),
        "apps_with_limited_scans": sum(
            1 for r in app_results if r.get("scan_completeness", {}).get("status") == "partial"
        ),
        "engines_ready": ready_engines,
        "engines_unavailable": unavailable_engines,
        "applications": app_results,
        "limitations": [
            "source-batch never installs, uninstalls, modifies, or launches applications.",
            "Only engines compatible with detected file formats are executed per target.",
            "Do not compare unrelated engine format families as competing decompilers.",
            "Original shipped source files are tracked separately from reconstructed decompiler output.",
        ],
    }
    (out / "batch-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    md = [
        "# ReverseLens Source-Recovery Batch Summary",
        "",
        f"- **Started:** `{started_iso}`",
        f"- **Finished:** `{finished_iso}`",
        f"- **Total duration:** {summary['total_duration_seconds']:.2f} s",
        f"- **Targets requested / discovered / skipped / failed:** {summary['targets_requested']} / {summary['targets_discovered']} / {summary['targets_skipped']} / {summary['targets_failed']}",
        f"- **Apps with reconstruction output / blocked by missing tools / limited scans:** {summary['apps_with_reconstruction_output']} / {summary['apps_blocked_missing_dependencies']} / {summary['apps_with_limited_scans']}",
        f"- **Ready engines:** `{', '.join(ready_engines) or 'none'}`",
        f"- **Native enabled:** `{native}` | **Binary triage enabled:** `{analysis}` | **Preinstalled-only:** `{preinstalled_only}`",
        "",
        "> Benchmark Status describes inventory/package processing. Reconstruction and Scan columns state whether compatible decompilers emitted output and whether the configured scan limits truncated coverage.",
        "",
        "| App ID | Version | Discovery | Inventory | Reconstruction | Scan | Files | Orig Src | Extracted | Reconstructed | Engine outcomes | Duration (s) | Note |",
        "|---|---|---|---|---|---|---:|---:|---:|---:|---|---:|---|",
    ]
    for r in app_results:
        note = r.get("error") or ""
        if len(note) > 80:
            note = note[:77] + "..."
        outcomes = (
            f"{len(r['engines_executed'])} run / "
            f"{len(r['engines_unsupported'])} unsupported / "
            f"{len(r['engines_unavailable'])} unavailable / "
            f"{len(r['engines_failed'])} failed / "
            f"{len(r['engines_timed_out'])} timed out / "
            f"{len(r['engines_skipped'])} skipped / "
            f"{len(r['engines_unknown'])} unknown"
        )
        md.append(
            f"| `{r['application_id']}` | `{r.get('detected_version') or 'n/a'}` "
            f"| `{r['installation_status']}` | `{r['benchmark_status']}` "
            f"| `{r['reconstruction_status']}` | `{r.get('scan_completeness', {}).get('status', 'unknown')}` "
            f"| {r['files_inventoried']} | {r['original_source_copied']} "
            f"| {r['archive_files_extracted']} | {r['reconstructed_source_files']} "
            f"| {outcomes} | {r['duration_seconds']:.2f} | {note} |"
        )
    md.extend([
        "",
        "## Interpretation & Limitations",
        "",
        "- Discovery uses explicit `--path-map`, Windows Uninstall Registry entries, and Start Menu shortcut targets; paths are never guessed.",
        "- Each discovered app runs `run_source_benchmark` once (no duplicate `source-extract` pass).",
        "- Inventory success is not proof of code reconstruction; inspect `reconstruction_status` and per-engine output counts.",
        "- ZIP/JAR archive members are inventoried after extraction and share the aggregate file/byte scan budget.",
        "- A partial scan must be rerun with higher limits before treating the application inventory as complete.",
        "- Do not commit recovered vendor source, extracted binaries, screenshots, or local batch directories to Git.",
        "",
    ])
    (out / "batch-summary.md").write_text("\n".join(md), encoding="utf-8")
    return summary
