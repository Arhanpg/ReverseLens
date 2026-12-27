"""Structured evidence bundle builder, SHA-256 hashing, and honest Markdown report writer."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ENGINE_FOLDER_TO_ID = {
    "winapp-cli": "winapp-cli",
    "pywinauto": "pywinauto",
    "pefile": "pefile",
    "procmon": "sysinternals-procmon",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def generate_session_id(application_id: str) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_app = "".join(ch for ch in application_id.lower() if ch.isalnum() or ch == "-")[:48] or "desktop"
    return f"{safe_app}-{ts}"


def collect_evidence_inventory(output_dir: Path, *, exclude_names: set[str] | None = None) -> list[dict[str, Any]]:
    """Hash all real artifacts under output_dir; never fabricates entries."""
    excluded = exclude_names or {"manifest.json", "desktop-session.json"}
    items: list[dict[str, Any]] = []
    for path in sorted(output_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.parent == output_dir and path.name in excluded:
            continue
        relative = path.relative_to(output_dir)
        top = relative.parts[0] if relative.parts else "session"
        engine_id = ENGINE_FOLDER_TO_ID.get(top, top)
        items.append({
            "engine_id": engine_id,
            "evidence_type": path.suffix.lower().lstrip(".") or "file",
            "artifact_name": relative.as_posix(),
            "sha256": sha256_file(path),
            "size_bytes": path.stat().st_size,
            "host_local_path": str(path.resolve()),
        })
    return items


def check_missing_artifacts(output_dir: Path, expected_relative_paths: list[str]) -> list[str]:
    missing: list[str] = []
    for rel in expected_relative_paths:
        if not (output_dir / rel).is_file():
            missing.append(rel)
    return missing


def write_session_reports(
    output_dir: Path,
    manifest: dict[str, Any],
    process_data: dict[str, Any],
) -> None:
    """Write honest Markdown reports derived strictly from observed session data."""
    reports_dir = output_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    app_id = manifest.get("application_id", "unknown")
    display = manifest.get("display_name") or manifest.get("app_name", "Desktop Application")
    engine_results = manifest.get("engine_results", {})

    # application-analysis.md
    lines = [
        f"# Application Analysis — {display}",
        "",
        f"- **Application ID:** `{app_id}`",
        f"- **Session ID:** `{manifest.get('session_id', 'n/a')}`",
        f"- **Package ID:** `{manifest.get('package_id') or 'preinstalled_only'}`",
        f"- **Installation state before test:** `{manifest.get('installation_state_before', 'unknown')}`",
        f"- **Installed by runner:** `{manifest.get('installed_by_runner', False)}`",
        f"- **Overall status:** `{manifest.get('overall_status', 'partial')}`",
        f"- **Capture status:** `{manifest.get('capture_status', 'unknown')}`",
        f"- **Workflow suite status:** `{manifest.get('workflow_suite_status', 'not_run')}`",
        f"- **Analysis maturity:** `{manifest.get('analysis_maturity', 'L0')}`",
        f"- **Conclusion allowed:** `{manifest.get('conclusion_allowed', False)}`",
        f"- **Capture status:** `{manifest.get('capture_status', 'unknown')}`",
        f"- **Workflow suite status:** `{manifest.get('workflow_suite_status', 'not_run')}`",
        f"- **Analysis maturity:** `{manifest.get('analysis_maturity', 'L0')}`",
        f"- **Conclusion allowed:** `{manifest.get('conclusion_allowed', False)}`",
        f"- **Host:** `{manifest.get('host', {}).get('platform', 'unknown')}` (build `{manifest.get('host', {}).get('windows_build')}`)",
        "",
        "## Engine Execution Summary",
        "",
        "| Engine | Status | Notes |",
        "|---|---|---|",
    ]
    for eng_id, res in sorted(engine_results.items()):
        status = res.get("status", "unknown") if isinstance(res, dict) else "unknown"
        note = res.get("reason") or res.get("error") or ""
        lines.append(f"| `{eng_id}` | `{status}` | {note} |")
    lines.append("")
    (reports_dir / "application-analysis.md").write_text("\n".join(lines), encoding="utf-8")

    # workflow-results.md
    workflow = manifest.get("workflow_suite")
    workflow_lines = [
        f"# Automated Workflow Results — {display}",
        "",
        f"- **Suite status:** `{manifest.get('workflow_suite_status', 'not_run')}`",
        f"- **Analysis maturity:** `{manifest.get('analysis_maturity', 'L0')}`",
        f"- **Conclusion allowed:** `{manifest.get('conclusion_allowed', False)}`",
        "",
    ]
    if not isinstance(workflow, dict):
        workflow_lines.append("No version-pinned automated workflow scenario was executed. Passive capture is not workflow verification.")
    else:
        workflow_lines.extend([
            f"- **Scenario ID:** `{workflow.get('scenario_id', 'unknown')}`",
            f"- **Steps executed:** `{workflow.get('steps_executed', 0)} / {workflow.get('step_count', 0)}`",
            f"- **Passed:** `{workflow.get('steps_passed', 0)}`",
            f"- **Failed:** `{workflow.get('steps_failed', 0)}`",
            f"- **Workflow class:** `{workflow.get('workflow_class', 'ui_smoke')}`",
            "",
        ])
        for step in workflow.get("steps", []):
            workflow_lines.append(
                f"- `{step.get('id')}` — `{step.get('status')}` — {step.get('error', '')}"
            )
    workflow_lines.extend([
        "",
        "Only a passed, version-pinned editing_workflow scenario with all required feature assertions and verified save/reopen/export evidence can reach L3 maturity. A passive UI snapshot or a short smoke test cannot.",
        "",
    ])
    (reports_dir / "workflow-results.md").write_text("\n".join(workflow_lines), encoding="utf-8")

    # accessibility-analysis.md
    winapp_res = engine_results.get("winapp-cli", {})
    pyw_res = engine_results.get("pywinauto", {})
    acc_lines = [
        f"# Accessibility Analysis — {display}",
        "",
        f"- **WinApp CLI status:** `{winapp_res.get('status', 'not_selected')}` (version: `{winapp_res.get('tool_version') or 'n/a'}`)",
        f"- **pywinauto status:** `{pyw_res.get('status', 'not_selected')}`",
        f"- **pywinauto window count:** `{pyw_res.get('window_count', 'n/a')}`",
        f"- **pywinauto control count:** `{pyw_res.get('control_count', 'n/a')}`",
        f"- **pywinauto actionable controls:** `{pyw_res.get('meaningful_control_count', 'n/a')}`",
        f"- **pywinauto control types:** `{pyw_res.get('control_type_counts', {})}`",
        f"- **WinApp UI tree nodes:** `{winapp_res.get('ui_coverage', {}).get('tree_node_count', 'n/a')}`",
        f"- **Interactive elements:** `{winapp_res.get('ui_coverage', {}).get('interactive_node_count', 'n/a')}`",
        f"- **Typed search matches:** `{winapp_res.get('ui_coverage', {}).get('semantic_search_match_total', 'n/a')}`",
        f"- **Accessibility assessment:** `{winapp_res.get('ui_coverage', {}).get('accessibility_status', 'not_measured')}`",
        "",
        "GPU-rendered or owner-drawn surfaces may expose only generic panes in UI Automation.",
        "A successful command is not proof of adequate semantic coverage. Inspect coverage-assessment.md and per-command statuses.",
        "Raw UI trees remain local to the Windows host and are not embedded in this summary.",
        "",
    ]
    (reports_dir / "accessibility-analysis.md").write_text("\n".join(acc_lines), encoding="utf-8")

    # coverage-assessment.md
    coverage = manifest.get("coverage_assessment", {})
    coverage_lines = [
        f"# Evidence Coverage Assessment — {display}",
        "",
        f"- **Overall analysis status:** `{manifest.get('overall_status', 'partial')}`",
        f"- **Capture status:** `{manifest.get('capture_status', 'unknown')}`",
        f"- **Workflow suite status:** `{manifest.get('workflow_suite_status', 'not_run')}`",
        f"- **Analysis maturity:** `{manifest.get('analysis_maturity', 'L0')}`",
        f"- **Conclusion allowed:** `{manifest.get('conclusion_allowed', False)}`",
        f"- **Quality gaps:** {', '.join(manifest.get('quality_gaps', [])) or 'None reported'}",
        "",
        "| Evidence layer | Status | Details |",
        "|---|---|---|",
    ]
    for layer, details in sorted(coverage.items()):
        status = details.get("status", "unknown") if isinstance(details, dict) else "unknown"
        detail_text = "; ".join(
            f"{key}={value}" for key, value in details.items()
            if key != "status"
        ) if isinstance(details, dict) else ""
        coverage_lines.append(f"| `{layer}` | `{status}` | {detail_text} |")
    coverage_lines.extend([
        "",
        "A succeeded engine status means the adapter completed its required capture steps. It does not prove that the application workflow was fully understood.",
        "This capture-only pass always remains partial. A conclusion is forbidden until an app-version-pinned editing_workflow scenario passes and validates project save/reopen plus a local media export.",
        "",
    ])
    (reports_dir / "coverage-assessment.md").write_text("\n".join(coverage_lines), encoding="utf-8")

    # binary-analysis.md
    pe_result = engine_results.get("pefile", {})
    binary_lines = [
        f"# Loaded Binary and Dependency Analysis — {display}",
        "",
        f"- **PE adapter status:** `{pe_result.get('status', 'not_selected')}`",
        f"- **Loaded executable/DLL files inspected:** `{pe_result.get('files_inspected', 'n/a')}`",
        f"- **Warning:** {pe_result.get('warning', 'PE metadata does not establish runtime behavior.')}",
        "",
        "The detailed local pe-inventory.json artifact records file hashes, PE headers, section entropy, version metadata, imports/imported symbols, exports, resource types and debug/PDB records where those structures exist.",
        "This is not a decompiler and does not recover proprietary source code, comments, original project files or developer intent.",
        "",
    ]
    (reports_dir / "binary-analysis.md").write_text("\n".join(binary_lines), encoding="utf-8")

    # process-analysis.md
    proc_lines = [
        f"# Process Analysis — {display}",
        "",
        f"- **Discovery status:** `{process_data.get('status', 'unknown')}`",
        f"- **Primary matches:** `{len(process_data.get('primary_matches', []))}`",
        f"- **Secondary matches:** `{len(process_data.get('secondary_matches', []))}`",
        f"- **Child tree processes:** `{len(process_data.get('tree', []))}`",
        f"- **Errors:** `{len(process_data.get('errors', []))}`",
        "",
        "Command lines and environment variables are intentionally excluded.",
        "",
    ]
    (reports_dir / "process-analysis.md").write_text("\n".join(proc_lines), encoding="utf-8")

    # limitations.md
    lim_lines = [f"# Limitations — {display}", ""]
    for item in manifest.get("limitations", []):
        lim_lines.append(f"- {item}")
    lim_lines.append("")
    (reports_dir / "limitations.md").write_text("\n".join(lim_lines), encoding="utf-8")

    # test-results.md
    cleanup = manifest.get("cleanup_result", {})
    raw_evidence_count = sum(
        1 for item in manifest.get("evidence", [])
        if isinstance(item, dict) and not str(item.get("artifact_name", "")).startswith("reports/")
    )
    tr_lines = [
        f"# Test Results — {display}",
        "",
        f"- **Session ID:** `{manifest.get('session_id', 'n/a')}`",
        f"- **Started:** `{manifest.get('started_at', 'n/a')}`",
        f"- **Finished:** `{manifest.get('finished_at', 'n/a')}`",
        f"- **Cleanup status:** `{cleanup.get('status', 'not_applicable')}`",
        f"- **Capture status:** `{manifest.get('capture_status', 'unknown')}`",
        f"- **Workflow suite status:** `{manifest.get('workflow_suite_status', 'not_run')}`",
        f"- **Analysis maturity:** `{manifest.get('analysis_maturity', 'L0')}`",
        f"- **Conclusion allowed:** `{manifest.get('conclusion_allowed', False)}`",
        f"- **Raw evidence artifacts (excluding reports):** `{raw_evidence_count}`",
        "",
        "## Warnings",
        "",
    ]
    warnings = manifest.get("warnings", [])
    if warnings:
        tr_lines.extend(f"- {w}" for w in warnings)
    else:
        tr_lines.append("- None")
    tr_lines.extend(["", "## Errors", ""])
    errs = manifest.get("errors", [])
    if errs:
        tr_lines.extend(f"- {e}" for e in errs)
    else:
        tr_lines.append("- None")
    tr_lines.append("")
    tr_lines.append("The manifest evidence array also contains hashes for generated reports; the count above reports the underlying captures and analysis artifacts only.")
    (reports_dir / "test-results.md").write_text("\n".join(tr_lines), encoding="utf-8")


def write_session_log(output_dir: Path, log_name: str, lines: list[str]) -> None:
    logs_dir = output_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    safe_log = "".join(ch for ch in log_name if ch.isalnum() or ch in "-_.")
    if not safe_log.endswith(".log"):
        safe_log += ".log"
    (logs_dir / safe_log).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
