"""Unattended install -> capture -> scenario -> verify -> ownership-aware cleanup."""
from __future__ import annotations

import json
import os
import re
import time
import yaml
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .automation import run_scenario, write_scenario_authoring_brief
from .core import DesktopRunnerError, run_inspection
from .discovery import wait_for_target_processes
from .engine_registry import engine_availability
from .evidence import (
    collect_evidence_inventory,
    generate_session_id,
    write_json,
    write_session_log,
    write_session_reports,
)
from .lifecycle import (
    INSTALL_FAILED,
    INSTALL_LAUNCH_FAILED,
    INSTALL_UNAVAILABLE,
    cleanup_application,
    launch_from_start_menu,
    prepare_application,
)
from .media import generate_synthetic_fixtures
from .registry import DesktopTarget, load_catalog
from .wincore import attach_wincore_session


def _read_application_version(session_dir: Path) -> str | None:
    inventory = session_dir / "pefile" / "pe-inventory.json"
    if inventory.is_file():
        try:
            data = json.loads(inventory.read_text(encoding="utf-8"))
            rows = data.get("files", []) if isinstance(data, dict) else []
            for row in rows:
                version_info = row.get("version_info", {})
                if isinstance(version_info, dict):
                    value = version_info.get("ProductVersion") or version_info.get("FileVersion")
                    if value:
                        return str(value)[:120]
        except (OSError, json.JSONDecodeError):
            pass

    # Fallback to the executable file-version resource via pywin32. The path is
    # obtained from the target process inventory captured by psutil, not guessed.
    process_inventory = session_dir / "process-inventory.json"
    try:
        payload = json.loads(process_inventory.read_text(encoding="utf-8"))
        initial = payload.get("initial", {}) if isinstance(payload, dict) else {}
        processes = initial.get("primary_matches", []) if isinstance(initial, dict) else []
        executable = next(
            (row.get("executable") for row in processes if isinstance(row, dict) and row.get("executable")),
            None,
        )
        if executable:
            import win32api
            info = win32api.GetFileVersionInfo(str(executable), "\\\\")
            ms = info.get("FileVersionMS", 0)
            ls = info.get("FileVersionLS", 0)
            parts = (
                win32api.HIWORD(ms), win32api.LOWORD(ms),
                win32api.HIWORD(ls), win32api.LOWORD(ls),
            )
            if any(parts):
                return ".".join(str(value) for value in parts)
    except (ImportError, OSError, KeyError, ValueError, TypeError, json.JSONDecodeError):
        pass
    return None


def _refresh_reports(session_dir: Path, manifest: dict[str, Any]) -> None:
    manifest["finished_at"] = datetime.now(timezone.utc).isoformat()
    manifest["evidence"] = collect_evidence_inventory(session_dir)
    process_data: dict[str, Any] = {}
    inventory_path = session_dir / "process-inventory.json"
    if inventory_path.is_file():
        try:
            value = json.loads(inventory_path.read_text(encoding="utf-8"))
            process_data = value.get("initial", {}) if isinstance(value, dict) else {}
        except (OSError, json.JSONDecodeError):
            pass
    write_session_reports(session_dir, manifest, process_data)
    manifest["evidence"] = collect_evidence_inventory(session_dir)
    write_json(session_dir / "manifest.json", manifest)
    write_json(session_dir / "desktop-session.json", manifest)


def _workflow_status(suite: dict[str, Any]) -> str:
    state = suite.get("status")
    if state == "passed" and suite.get("l3_ready"):
        return "passed"
    if state == "passed":
        return "partial"
    if state in {"failed", "blocked", "not_run", "partial"}:
        return state
    return "partial"


def _apply_workflow_result(manifest: dict[str, Any], suite: dict[str, Any]) -> None:
    workflow_status = _workflow_status(suite)
    is_l3 = bool(suite.get("l3_ready")) and workflow_status == "passed"
    manifest["workflow_suite"] = suite
    manifest["workflow_suite_status"] = workflow_status
    manifest["analysis_maturity"] = "L3" if is_l3 else manifest.get("analysis_maturity", "L0")
    manifest["conclusion_allowed"] = is_l3
    manifest["overall_status"] = (
        "succeeded" if is_l3
        else "failed" if workflow_status == "failed"
        else "partial"
    )

    coverage = manifest.setdefault("coverage_assessment", {})
    coverage["application_workflow_semantics"] = {
        "status": "passed" if is_l3 else workflow_status,
        "scenario_id": suite.get("scenario_id"),
        "workflow_class": suite.get("workflow_class"),
        "steps_executed": suite.get("steps_executed", 0),
        "steps_passed": suite.get("steps_passed", 0),
        "steps_failed": suite.get("steps_failed", 0),
        "l3_ready": is_l3,
        "missing_required_features": suite.get("missing_required_features", []),
    }
    has_media_oracle = any(
        step.get("action") == "assert_media" and step.get("status") == "passed"
        for step in suite.get("steps", [])
    )
    coverage["media_output_validation"] = {
        "status": "passed" if is_l3 and has_media_oracle else (
            "partial" if has_media_oracle else "not_run"
        ),
        "media_assertions_passed": sum(
            1 for step in suite.get("steps", [])
            if step.get("action") == "assert_media" and step.get("status") == "passed"
        ),
    }

    gaps = manifest.setdefault("quality_gaps", [])
    obsolete = {
        "workflow_scenario_not_executed",
        "project_save_reopen_not_verified",
        "editor_export_not_verified",
    }
    gaps[:] = [item for item in gaps if item not in obsolete]
    if not is_l3:
        gaps.extend([
            "workflow_not_verified_to_l3",
            "project_save_reopen_or_export_not_proven",
        ])
    else:
        gaps[:] = [
            item for item in gaps
            if item not in {"workflow_not_verified_to_l3", "project_save_reopen_or_export_not_proven"}
        ]
    if workflow_status == "failed":
        manifest.setdefault("errors", []).append("Automated workflow scenario failed. See workflow-results.md and scenario-results.json.")
    elif not is_l3:
        manifest.setdefault("warnings", []).append(
            "Workflow scenario did not meet L3 editing-workflow acceptance. No complete reverse-engineering conclusion is permitted."
        )


def run_auto_test(
    target: DesktopTarget,
    *,
    output_root: Path,
    scenario_path: Path | None = None,
    duration_seconds: int = 20,
    keep_installed: bool = False,
    preinstalled_only: bool = False,
    install_if_missing: bool = True,
    capture_procmon: bool = False,
    engine_ids: list[str] | None = None,
    webview_enabled: bool = False,
) -> dict[str, Any]:
    """Run a no-prompt desktop test. Missing app scenarios produce an authoring brief."""
    if os.name != "nt":
        raise DesktopRunnerError("Automated desktop tests require an unlocked Windows host session.")
    if not 1 <= duration_seconds <= 180:
        raise DesktopRunnerError("duration_seconds must be between 1 and 180.")

    session_id = generate_session_id(target.application_id)
    session_dir = output_root / target.application_id / session_id
    session_dir.mkdir(parents=True, exist_ok=False)
    test_workspace = session_dir / "test-workspace"
    test_workspace.mkdir(parents=True, exist_ok=True)

    effective_preinstalled = preinstalled_only or not target.installation.supports_winget
    ownership = prepare_application(
        target,
        install_if_missing=install_if_missing and not effective_preinstalled,
        preinstalled_only=effective_preinstalled,
    )
    installation_logs = list(ownership.logs)
    launch_logs: list[str] = []
    cleanup_result: dict[str, Any] = {"status": "not_performed"}
    manifest: dict[str, Any] = {}
    result: dict[str, Any]

    try:
        if ownership.state in {INSTALL_FAILED, INSTALL_UNAVAILABLE}:
            raise DesktopRunnerError(
                f"Application preparation failed ({ownership.state}): {'; '.join(ownership.logs)}"
            )

        if not ownership.was_running_before:
            launched = launch_from_start_menu(target)
            launch_logs.append(
                f"Start Menu launch attempted for {target.display_name}: {'succeeded' if launched else 'not_found_or_failed'}"
            )

        discovery = wait_for_target_processes(
            list(target.processes.primary),
            list(target.processes.secondary),
            display_name=target.display_name,
            timeout_seconds=180,
        )
        if discovery.get("status") == "not_found":
            if ownership.installed_by_runner:
                ownership.state = INSTALL_LAUNCH_FAILED
            raise DesktopRunnerError(
                f"{target.display_name} was not detected after the automatic launch. "
                "No manual Enter prompt is used. Verify the Start Menu label and process aliases."
            )

        selected_engines = list(engine_ids or [
            "appium-wincore", "winapp-cli", "pywinauto", "pefile",
            "lief", "ilspycmd", "ffmpeg", "ffprobe",
        ])
        if capture_procmon and "sysinternals-procmon" not in selected_engines:
            selected_engines.append("sysinternals-procmon")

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
            application_version=None,
            installation_logs=installation_logs,
            launch_logs=launch_logs,
        )

        app_version = _read_application_version(session_dir)
        scenario = scenario_path or (
            Path(__file__).resolve().parents[1] / "config" / "generated_scenarios" / f"{target.application_id}.yaml"
        )
        scenario_definition: dict[str, Any] = {}
        if scenario.is_file():
            try:
                loaded = yaml.safe_load(scenario.read_text(encoding="utf-8"))
                scenario_definition = loaded if isinstance(loaded, dict) else {}
            except (OSError, yaml.YAMLError) as exc:
                scenario_definition = {"scenario_load_error": f"{type(exc).__name__}: {exc}"}

        requires_fixtures = (
            not scenario.is_file()
            or scenario_definition.get("workflow_class") == "editing_workflow"
            or scenario_definition.get("requires_synthetic_media") is True
        )
        fixture_result = (
            generate_synthetic_fixtures(test_workspace)
            if requires_fixtures
            else {"status": "not_required", "reason": "scenario_does_not_require_media_fixtures"}
        )
        write_json(session_dir / "test-workspace" / "fixture-status.json", fixture_result)

        fixture_vars: dict[str, str] = {"workspace": str(test_workspace.resolve())}
        if fixture_result.get("status") == "succeeded":
            fixture_rows = {
                row.get("kind"): str((test_workspace / row.get("path", "")).resolve())
                for row in fixture_result.get("fixtures", [])
            }
            fixture_vars.update({
                "fixtures_video": fixture_rows.get("video", ""),
                "fixtures_audio": fixture_rows.get("audio", ""),
                "fixtures_image": fixture_rows.get("image", ""),
                "fixtures_subtitles": fixture_rows.get("subtitles", ""),
            })
        automation_output = session_dir / "automation"
        scenario_result: dict[str, Any]
        if not scenario.is_file():
            brief = write_scenario_authoring_brief(
                automation_output,
                application_id=target.application_id,
                display_name=target.display_name,
                application_version=app_version,
                test_profile=load_catalog().get_profile(target.test_profile.profile_id) or {},
                wincore_result=manifest.get("engine_results", {}).get("appium-wincore", {}),
            )
            scenario_result = {
                "status": "not_run",
                "reason": "version_pinned_scenario_missing",
                "scenario_path_expected": str(scenario),
                "scenario_authoring_brief": str(brief),
                "scenario_id": None,
                "steps": [],
                "l3_ready": False,
            }
        elif requires_fixtures and fixture_result.get("status") != "succeeded":
            scenario_result = {
                "status": "blocked",
                "reason": "synthetic_media_fixture_generation_failed",
                "fixture_status": fixture_result,
                "scenario_id": None,
                "steps": [],
                "l3_ready": False,
            }
        else:
            driver = None
            server = None
            try:
                driver, server, attach_meta = attach_wincore_session(
                    list(target.processes.primary),
                    automation_output / "appium",
                    webview_enabled=webview_enabled,
                )
                write_json(automation_output / "automation-session.json", attach_meta)
                scenario_result = run_scenario(
                    scenario,
                    driver,
                    automation_output,
                    test_workspace,
                    fixture_vars,
                    application_id=target.application_id,
                    application_version=app_version,
                )
            except Exception as exc:
                scenario_result = {
                    "status": "blocked",
                    "reason": f"{type(exc).__name__}: {exc}",
                    "scenario_id": None,
                    "steps": [],
                    "l3_ready": False,
                }
            finally:
                if driver is not None:
                    try:
                        driver.quit()
                    except Exception:
                        pass
                if server is not None:
                    server.stop()

        _apply_workflow_result(manifest, scenario_result)
        manifest["fixture_generation"] = fixture_result
        manifest["application_version"] = app_version
        manifest["test_workspace"] = str(test_workspace)
        manifest["scenario_path"] = str(scenario) if scenario.is_file() else None
        manifest["engine_availability"] = engine_availability()
        write_session_log(session_dir, "automation.log", [
            f"scenario_status={scenario_result.get('status')}",
            f"scenario_id={scenario_result.get('scenario_id')}",
            f"l3_ready={scenario_result.get('l3_ready', False)}",
            f"test_workspace={test_workspace}",
        ])
        _refresh_reports(session_dir, manifest)
        result = {
            "status": manifest["overall_status"],
            "session_id": session_id,
            "application_id": target.application_id,
            "capture_status": manifest.get("capture_status"),
            "workflow_suite_status": manifest.get("workflow_suite_status"),
            "analysis_maturity": manifest.get("analysis_maturity"),
            "conclusion_allowed": manifest.get("conclusion_allowed"),
            "session_dir": str(session_dir),
            "manifest": manifest,
        }
        return result
    except Exception as exc:
        # A failed install/launch/process discovery must still yield an auditable
        # session manifest. Do not leave a directory with logs but no result file.
        if not manifest:
            started = datetime.now(timezone.utc).isoformat()
            manifest = {
                "schema_version": "1.0.0",
                "session_id": session_id,
                "application_id": target.application_id,
                "app_name": target.display_name,
                "display_name": target.display_name,
                "application_version": None,
                "package_id": target.installation.package_id,
                "process_names": list(target.processes.primary),
                "installation_state_before": ownership.state,
                "installed_by_runner": ownership.installed_by_runner,
                "created_at": started,
                "started_at": started,
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "overall_status": "partial",
                "capture_status": "failed",
                "workflow_suite_status": "blocked",
                "analysis_maturity": "L0",
                "conclusion_allowed": False,
                "workflow_suite": {
                    "status": "blocked",
                    "reason": "capture_or_preparation_failed",
                    "steps": [],
                    "l3_ready": False,
                },
                "engine_results": {},
                "coverage_assessment": {
                    "process_discovery": {"status": "not_run", "process_count": 0},
                    "visual_evidence": {"status": "incomplete", "screenshot_present": False, "recording_present": False},
                    "semantic_ui_automation": {"status": "limited_or_unavailable", "appium_wincore_actionable_controls": 0},
                    "binary_analysis": {"status": "not_run", "loaded_pe_files": 0},
                    "application_workflow_semantics": {
                        "status": "blocked",
                        "note": "Application preparation, launch or capture failed before a workflow scenario could execute.",
                    },
                    "media_output_validation": {"status": "not_run"},
                },
                "quality_gaps": [
                    "capture_or_preparation_failed",
                    "workflow_scenario_not_executed",
                    "no_reverse_engineering_conclusion",
                ],
                "errors": [],
                "warnings": [],
                "cleanup_result": {"status": "pending"},
                "limitations": [
                    "No successful desktop capture or editing workflow was completed.",
                    "A failed preparation/launch session is not reverse-engineering evidence.",
                ],
                "selected_engine_ids": [],
                "host": {"platform": os.name},
                "evidence": [],
            }
            write_json(session_dir / "application.json", {
                "application_id": target.application_id,
                "display_name": target.display_name,
                "application_version": None,
                "package_id": target.installation.package_id,
                "primary_process_names": list(target.processes.primary),
                "installation_state_before": ownership.state,
                "installed_by_runner": ownership.installed_by_runner,
            })
            write_json(session_dir / "process-inventory.json", {
                "initial": locals().get("discovery", {"status": "not_run", "processes": [], "primary_matches": [], "secondary_matches": [], "tree": [], "errors": []}),
                "final": {"status": "not_run", "processes": [], "primary_matches": [], "secondary_matches": [], "tree": [], "errors": []},
            })
        manifest.setdefault("errors", []).append(f"{type(exc).__name__}: {exc}")
        manifest.setdefault("warnings", []).append(
            "The session did not complete its unattended app/version test; review the failure before retrying."
        )
        _refresh_reports(session_dir, manifest)
        raise
    finally:
        cleanup_result = cleanup_application(
            target,
            ownership,
            keep_installed=keep_installed,
        )
        write_session_log(session_dir, "cleanup.log", [
            f"cleanup_status={cleanup_result.get('status')}",
            json.dumps(cleanup_result, ensure_ascii=False),
        ])
        if manifest:
            manifest["cleanup_result"] = cleanup_result
            _refresh_reports(session_dir, manifest)
