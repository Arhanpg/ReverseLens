"""Universal registry-driven CLI for the ReverseLens Windows desktop runner."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from .core import (
    DesktopRunnerError,
    PROCMon_MINIMUM_BUILD,
    find_executable,
    is_windows,
    run_inspection,
    windows_build_number,
)
from .engine_registry import EngineRegistryError, engine_availability, load_engine_registry
from .test_runner import run_auto_test
from .wincore import wincore_capture
from .discovery import wait_for_target_processes
from .evidence import generate_session_id, write_json, write_session_log
from .lifecycle import (
    INSTALL_FAILED,
    INSTALL_LAUNCH_FAILED,
    INSTALL_UNAVAILABLE,
    cleanup_application,
    launch_from_start_menu,
    prepare_application,
)
from .registry import DesktopCatalog, DesktopTarget, RegistryValidationError, load_catalog
from .source_recovery import SourceRecoveryError, check_source_engines, run_source_recovery
from .source_benchmark import run_source_benchmark
from .source_batch import run_source_batch
from .video_project_inspection import VideoProjectInspectionError, inspect_video_projects


def _module_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        return False


def _process_names(args: argparse.Namespace, target: DesktopTarget | None = None) -> list[str]:
    values = [value.strip() for value in (getattr(args, "process", None) or "").split(",") if value.strip()]
    if values:
        return values
    if target is not None:
        return list(target.processes.primary)
    return [args.app]


def doctor() -> dict[str, Any]:
    if not is_windows():
        return {"status": "unsupported_platform", "message": "Run this package on the Windows host."}
    winapp = find_executable("winapp.exe", "winapp")
    procmon = find_executable("Procmon64.exe", "Procmon.exe", "procmon64.exe", "procmon.exe")
    appium = find_executable("appium.cmd", "appium.exe", "appium")
    build = windows_build_number()
    catalog_count = 0
    registry_error = None
    engine_rows: list[dict[str, Any]] = []
    try:
        catalog = load_catalog()
        catalog_count = len(catalog.targets)
        engine_rows = engine_availability()
    except (RegistryValidationError, EngineRegistryError) as exc:
        registry_error = str(exc)

    engine_status = {row["engine_id"]: row for row in engine_rows}
    appium_client = _module_available("appium")
    wincore_driver = bool(
        engine_status.get("appium-wincore", {}).get("ready")
        and appium_client
        and appium
    )

    required_ready = bool(appium and appium_client and wincore_driver and registry_error is None)
    return {
        "status": "ready" if required_ready else "partial",
        "platform": os.name,
        "windows_build": build,
        "procmon_os_supported": bool(build is not None and build >= PROCMon_MINIMUM_BUILD),
        "primary_automation": {
            "appium_cli": appium or "missing",
            "appium_python_client": appium_client,
            "wincore_driver_installed": wincore_driver,
            "required_for_unattended_ui_testing": True,
        },
        "winapp_cli": winapp or "optional - not installed",
        "procmon": procmon or "optional - not installed",
        "pywinauto": _module_available("pywinauto"),
        "pefile": _module_available("pefile"),
        "lief": _module_available("lief"),
        "playwright": _module_available("playwright"),
        "ffmpeg": find_executable("ffmpeg.exe", "ffmpeg"),
        "ffprobe": find_executable("ffprobe.exe", "ffprobe"),
        "tesseract": find_executable("tesseract.exe", "tesseract"),
        "ilspycmd": find_executable("ilspycmd.exe", "ilspycmd"),
        "registered_applications": catalog_count,
        "engine_availability": engine_rows,
        "registry_error": registry_error,
        "note": "A locked desktop cannot be automated. Keep Appium bound to 127.0.0.1; WinCore uses UIA3 and MSAA fallback, with WebView2 support when enabled.",
    }


def list_applications(catalog: DesktopCatalog, category: str | None = None) -> dict[str, Any]:
    targets = catalog.list_targets(category)
    return {
        "category": category or "all",
        "count": len(targets),
        "categories": list(catalog.categories),
        "applications": [
            {
                "application_id": t.application_id,
                "display_name": t.display_name,
                "category": t.category,
                "installation_mode": t.installation.mode,
                "package_id": t.installation.package_id,
                "publisher": t.publisher,
                "primary_processes": list(t.processes.primary),
                "test_profile": t.test_profile.profile_id,
                "testing_status": t.testing_status,
            }
            for t in targets
        ],
    }


def run_target_workflow(
    target: DesktopTarget,
    *,
    output_root: Path,
    duration_seconds: int = 12,
    capture_procmon: bool = False,
    keep_installed: bool = False,
    preinstalled_only: bool = False,
    install_if_missing: bool = False,
    engine_ids: list[str] | None = None,
    interactive: bool = True,
) -> dict[str, Any]:
    if not is_windows():
        raise DesktopRunnerError("The desktop runner must execute on Windows, not inside the Linux Docker worker.")

    session_id = generate_session_id(target.application_id)
    session_dir = output_root / target.application_id / session_id
    selected_engines = list(engine_ids or target.analysis.engines)
    if capture_procmon and "sysinternals-procmon" not in selected_engines:
        selected_engines.append("sysinternals-procmon")

    effective_preinstalled = preinstalled_only or not target.installation.supports_winget
    ownership = prepare_application(
        target,
        install_if_missing=install_if_missing and not effective_preinstalled,
        preinstalled_only=effective_preinstalled,
    )
    launch_logs: list[str] = []
    cleanup_result: dict[str, Any] = {"status": "not_performed"}
    manifest: dict[str, Any] | None = None
    try:
        if ownership.state in {INSTALL_FAILED, INSTALL_UNAVAILABLE}:
            session_dir.mkdir(parents=True, exist_ok=True)
            write_session_log(session_dir, "installation.log", ownership.logs)
            return {
                "status": "failed",
                "session_id": session_id,
                "application_id": target.application_id,
                "installation_state": ownership.state,
                "output_dir": str(session_dir),
                "logs": ownership.logs,
            }

        if not ownership.was_running_before:
            launched = launch_from_start_menu(target)
            launch_logs.append(f"Start Menu launch attempted: {launched}")
            if interactive:
                print(
                    f"Open {target.display_name} with a disposable synthetic project. "
                    "When ready, press Enter to begin inspection.",
                    file=sys.stderr,
                )
                input()

        disc = wait_for_target_processes(
            list(target.processes.primary),
            list(target.processes.secondary),
            display_name=target.display_name,
            timeout_seconds=180 if interactive else 30,
        )
        if disc["status"] == "not_found":
            if ownership.installed_by_runner:
                ownership.state = INSTALL_LAUNCH_FAILED
            session_dir.mkdir(parents=True, exist_ok=True)
            write_session_log(session_dir, "installation.log", ownership.logs)
            write_session_log(session_dir, "launch.log", launch_logs)
            raise DesktopRunnerError(
                f"No matching process detected for {target.display_name}. "
                f"Expected: {', '.join(target.processes.primary)}"
            )

        manifest = run_inspection(
            target.display_name,
            list(target.processes.primary),
            session_dir,
            duration_seconds=duration_seconds,
            capture_procmon=capture_procmon,
            engine_ids=selected_engines,
            application_id=target.application_id,
            package_id=target.installation.package_id,
            secondary_process_names=list(target.processes.secondary),
            session_id=session_id,
            installation_state_before=ownership.state,
            installed_by_runner=ownership.installed_by_runner,
            installation_logs=ownership.logs,
            launch_logs=launch_logs,
        )
        return manifest
    finally:
        cleanup_result = cleanup_application(target, ownership, keep_installed=keep_installed)
        if session_dir.exists():
            write_session_log(
                session_dir,
                "cleanup.log",
                [f"cleanup_status={cleanup_result.get('status')}", json.dumps(cleanup_result)],
            )
        if manifest is not None:
            manifest["cleanup_result"] = cleanup_result
            write_json(session_dir / "manifest.json", manifest)
            write_json(session_dir / "desktop-session.json", manifest)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reverselens-desktop",
        description="Universal registry-driven inspector for authorized Windows desktop applications.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Check Windows host, registry, and installed desktop engines.")

    list_cmd = sub.add_parser("list", help="List registered desktop applications from desktop_targets.yaml.")
    list_cmd.add_argument("--category", help="Filter applications by category.")

    info_cmd = sub.add_parser("info", help="Show registry metadata and test profile for an application.")
    info_cmd.add_argument("--app", required=True, help="Application ID, alias, or package ID.")

    sub.add_parser("validate-registry", help="Validate desktop_targets.yaml and test_profiles.yaml.")

    sub.add_parser("engines", help="List desktop automation and static-analysis engines with availability.")

    auto_cmd = sub.add_parser("auto-test", help="Unattended desktop capture and version-pinned workflow scenario.")
    auto_cmd.add_argument("--app", required=True, help="Registered application ID or alias.")
    auto_cmd.add_argument("--out", default="desktop-reports", help="Root output directory for session bundles.")
    auto_cmd.add_argument("--duration", type=int, default=20, help="WinApp recording duration in seconds (1-180).")
    auto_cmd.add_argument("--scenario", help="Version-pinned YAML scenario. Defaults to config/generated_scenarios/<app-id>.yaml.")
    auto_cmd.add_argument("--procmon", action="store_true", help="Opt into a bounded Process Monitor trace.")
    auto_cmd.add_argument("--keep", action="store_true", help="Keep an application installed by this session.")
    auto_cmd.add_argument("--preinstalled-only", action="store_true", help="Never install/uninstall; test an existing app only.")
    auto_cmd.add_argument("--no-install-if-missing", dest="install_if_missing", action="store_false",
                          help="Do not install a verified WinGet package when absent.")
    auto_cmd.set_defaults(install_if_missing=True)
    auto_cmd.add_argument("--engines", help="Comma-separated engine IDs to execute.")
    auto_cmd.add_argument("--webview", action="store_true", help="Enable WinCore WebView2/Chromium hybrid contexts for this scenario.")
    auto_cmd.add_argument("--strict-l3", action="store_true", help="Return nonzero unless an L3 editing workflow is fully verified.")

    smoke_cmd = sub.add_parser("wincore-smoke", help="Attach WinCore to a harmless already-running Windows test app.")
    smoke_cmd.add_argument("--process", default="notepad", help="Process name to attach (CI uses Notepad).")
    smoke_cmd.add_argument("--out", default="desktop-reports/wincore-smoke", help="Smoke-test evidence directory.")
    smoke_cmd.add_argument("--webview", action="store_true", help="Enable WebView mode.")

    source_cmd = sub.add_parser("source-extract", help="Inventory application files and reconstruct recoverable source.")
    source_cmd.add_argument("--path", required=True, help="Application directory, package, or executable path.")
    source_cmd.add_argument("--out", required=True, help="Output directory outside the application directory.")
    source_cmd.add_argument("--max-files", type=int, default=20000)
    source_cmd.add_argument("--max-total-mb", type=int, default=4096)
    source_cmd.add_argument("--max-engine-inputs", type=int, default=1000,
                            help="Maximum inputs per compatible managed/bytecode engine (1..10000).")
    source_cmd.add_argument("--max-native-inputs", type=int, default=12,
                            help="Maximum primary native binaries per native engine (1..1000).")
    source_cmd.add_argument("--no-extract-archives", dest="extract_archives", action="store_false")
    source_cmd.set_defaults(extract_archives=True, decompile=True)
    source_cmd.add_argument("--no-decompile", dest="decompile", action="store_false")
    source_cmd.add_argument("--native", action="store_true", help="Opt into bounded Ghidra and Rizin pseudocode.")
    source_cmd.add_argument("--analysis", action="store_true", help="Run optional DIE, FLOSS and capa triage.")
    sub.add_parser("source-engines", help="Show installed source-recovery tools and candidates.")

    benchmark_cmd = sub.add_parser("source-benchmark", help="Benchmark source-recovery engines on a local application/corpus.")
    benchmark_cmd.add_argument("--path", required=True, help="Application folder, package, or executable path.")
    benchmark_cmd.add_argument("--out", required=True, help="Benchmark output directory outside the application directory.")
    benchmark_cmd.add_argument("--ground-truth", help="Optional directory containing known original source files for lexical comparison.")
    benchmark_cmd.add_argument("--max-files", type=int, default=20000)
    benchmark_cmd.add_argument("--max-total-mb", type=int, default=4096)
    benchmark_cmd.add_argument("--max-engine-inputs", type=int, default=1000)
    benchmark_cmd.add_argument("--max-native-inputs", type=int, default=12)
    benchmark_cmd.add_argument("--native", action="store_true", help="Include Ghidra, Rizin, angr and Reko native analysis.")
    benchmark_cmd.add_argument("--analysis", action="store_true", help="Include Detect It Easy, FLOSS and capa binary triage.")

    project_cmd = sub.add_parser("project-inspect", help="Read-only inspect disposable video-editor project samples.")
    project_cmd.add_argument("--path", required=True, help="A disposable project file or folder of disposable project samples.")
    project_cmd.add_argument("--out", required=True, help="Output folder outside the inspected project directory.")
    project_cmd.add_argument("--max-files", type=int, default=1000)
    project_cmd.add_argument("--max-bytes", type=int, default=64 * 1024 * 1024)

    batch_cmd = sub.add_parser("source-batch", help="Discover installed desktop apps and run source-benchmark sequentially.")
    batch_cmd.add_argument("--all-installed", action="store_true", help="Discover and benchmark all installed apps from desktop_targets.yaml.")
    batch_cmd.add_argument("--apps", help="Comma-separated registered application IDs to evaluate.")
    batch_cmd.add_argument("--out", required=True, help="Output root directory outside any application or repository tree.")
    batch_cmd.add_argument("--path-map", help="Optional JSON file mapping application_id to explicit install directory or exe.")
    batch_cmd.add_argument("--native", action="store_true", help="Enable opt-in native analysis (Ghidra, Rizin, angr, Reko).")
    batch_cmd.add_argument("--analysis", action="store_true", help="Enable optional binary triage (DIE, FLOSS, capa).")
    batch_cmd.add_argument("--preinstalled-only", required=True, action="store_true", help="Required acknowledgement: source-batch is always read-only and never installs, launches, or modifies applications.")
    batch_cmd.add_argument("--max-files", type=int, default=20000)
    batch_cmd.add_argument("--max-total-mb", type=int, default=4096)
    batch_cmd.add_argument("--max-engine-inputs", type=int, default=1000)
    batch_cmd.add_argument("--max-native-inputs", type=int, default=12)

    inspect_cmd = sub.add_parser("inspect", help="Inspect an already-running desktop application.")
    inspect_cmd.add_argument("--app", required=True, help="Application ID, alias, or display name.")
    inspect_cmd.add_argument("--process", help="Optional comma-separated process name override.")
    inspect_cmd.add_argument("--out", required=True, help="Output directory for evidence bundle.")
    inspect_cmd.add_argument("--duration", type=int, default=12, help="Recording/Procmon duration in seconds (1-180).")
    inspect_cmd.add_argument("--procmon", action="store_true",
                             help="Explicitly opt into a short system-wide Procmon trace (Windows 11+).")
    inspect_cmd.add_argument("--engines", help="Comma-separated engine IDs to execute.")

    run_cmd = sub.add_parser("run", help="Run registry-driven lifecycle (prepare -> inspect -> safe cleanup).")
    run_cmd.add_argument("--app", required=True, help="Registered application ID or alias.")
    run_cmd.add_argument("--out", default="desktop-reports", help="Root output directory for session bundles.")
    run_cmd.add_argument("--duration", type=int, default=12, help="Recording/Procmon duration in seconds (1-180).")
    run_cmd.add_argument("--procmon", action="store_true", help="Explicitly opt into bounded Procmon capture.")
    run_cmd.add_argument("--keep", action="store_true", help="Keep newly installed application after testing.")
    run_cmd.add_argument("--preinstalled-only", action="store_true",
                         help="Do not install via WinGet; inspect only an already-installed application.")
    run_cmd.add_argument("--install-if-missing", action="store_true",
                         help="Install verified WinGet package if absent (never applies to preinstalled_only apps).")
    run_cmd.add_argument("--engines", help="Comma-separated engine IDs to execute.")
    run_cmd.add_argument("--non-interactive", action="store_true",
                         help="Do not pause for Enter before inspection.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "doctor":
            result = doctor()
        elif args.command == "validate-registry":
            catalog = load_catalog()
            result = {
                "status": "valid",
                "categories": list(catalog.categories),
                "application_count": len(catalog.targets),
                "profile_count": len(catalog.profiles),
            }
        elif args.command == "list":
            catalog = load_catalog()
            result = list_applications(catalog, category=args.category)
        elif args.command == "engines":
            result = {
                "engines": engine_availability(),
                "registry": [
                    {
                        "engine_id": engine.engine_id,
                        "name": engine.name,
                        "category": engine.category,
                        "role": engine.role,
                        "status": engine.status,
                        "priority": engine.priority,
                        "capabilities": list(engine.capabilities),
                        "limitations": list(engine.limitations),
                    }
                    for engine in load_engine_registry().engines
                ],
            }
        elif args.command == "info":
            catalog = load_catalog()
            target = catalog.get(args.app)
            result = {
                "target": target.to_dict(),
                "profile": catalog.get_profile(target.test_profile.profile_id),
            }
        elif args.command == "source-extract":
            result = run_source_recovery(
                Path(args.path).expanduser(), Path(args.out).expanduser(),
                max_files=args.max_files, max_total_mb=args.max_total_mb,
                max_engine_inputs=args.max_engine_inputs, max_native_inputs=args.max_native_inputs,
                extract_archives=args.extract_archives, decompile=args.decompile,
                native=args.native, analysis=args.analysis,
            )
        elif args.command == "source-engines":
            result = check_source_engines()
        elif args.command == "project-inspect":
            result = inspect_video_projects(
                Path(args.path).expanduser(), Path(args.out).expanduser(),
                max_files=args.max_files, max_bytes=args.max_bytes,
            )
        elif args.command == "source-batch":
            app_list = [a.strip() for a in (args.apps or "").split(",") if a.strip()] or None
            result = run_source_batch(
                Path(args.out).expanduser(),
                all_installed=args.all_installed,
                apps=app_list,
                path_map_file=Path(args.path_map).expanduser() if args.path_map else None,
                native=args.native,
                analysis=args.analysis,
                preinstalled_only=args.preinstalled_only,
                max_files=args.max_files,
                max_total_mb=args.max_total_mb,
                max_engine_inputs=args.max_engine_inputs,
                max_native_inputs=args.max_native_inputs,
            )
        elif args.command == "source-benchmark":
            result = run_source_benchmark(
                Path(args.path).expanduser(), Path(args.out).expanduser(),
                ground_truth=Path(args.ground_truth).expanduser() if args.ground_truth else None,
                max_files=args.max_files, max_total_mb=args.max_total_mb,
                max_engine_inputs=args.max_engine_inputs, max_native_inputs=args.max_native_inputs,
                native=args.native, analysis=args.analysis,
            )
        elif args.command == "inspect":
            target: DesktopTarget | None = None
            try:
                target = load_catalog().get(args.app)
            except (KeyError, RegistryValidationError):
                target = None
            names = _process_names(args, target)
            engines = [e.strip() for e in (args.engines or "").split(",") if e.strip()] or None
            result = run_inspection(
                target.display_name if target else args.app,
                names,
                Path(args.out).expanduser().resolve(),
                duration_seconds=args.duration,
                capture_procmon=args.procmon,
                engine_ids=engines,
                application_id=target.application_id if target else None,
                package_id=target.installation.package_id if target else None,
                secondary_process_names=list(target.processes.secondary) if target else None,
            )
        elif args.command == "run":
            catalog = load_catalog()
            target = catalog.get(args.app)
            engines = [e.strip() for e in (args.engines or "").split(",") if e.strip()] or None
            result = run_target_workflow(
                target,
                output_root=Path(args.out).expanduser().resolve(),
                duration_seconds=args.duration,
                capture_procmon=args.procmon,
                keep_installed=args.keep,
                preinstalled_only=args.preinstalled_only,
                install_if_missing=args.install_if_missing,
                engine_ids=engines,
                interactive=not args.non_interactive,
            )
        elif args.command == "auto-test":
            catalog = load_catalog()
            target = catalog.get(args.app)
            engines = [e.strip() for e in (args.engines or "").split(",") if e.strip()] or None
            result = run_auto_test(
                target,
                output_root=Path(args.out).expanduser().resolve(),
                scenario_path=Path(args.scenario).expanduser().resolve() if args.scenario else None,
                duration_seconds=args.duration,
                capture_procmon=args.procmon,
                keep_installed=args.keep,
                preinstalled_only=args.preinstalled_only,
                install_if_missing=args.install_if_missing,
                engine_ids=engines,
                webview_enabled=args.webview,
            )
            if args.strict_l3 and not result.get("conclusion_allowed"):
                result["strict_l3_failed"] = True
        elif args.command == "wincore-smoke":
            if not is_windows():
                result = {"status": "unsupported_platform"}
            else:
                result = wincore_capture([args.process], Path(args.out).expanduser().resolve(), webview_enabled=args.webview)
        else:
            parser.error(f"Unknown command: {args.command}")
            return 2

        print(json.dumps(result, indent=2))
        if result.get("strict_l3_failed"):
            return 3
        return 0 if result.get("status") not in {"failed", "unsupported_platform"} else 1
    except (DesktopRunnerError, RegistryValidationError, SourceRecoveryError, VideoProjectInspectionError, KeyError) as exc:
        print(f"ReverseLens Desktop: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrupted; inspect the output directory for partial evidence.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
