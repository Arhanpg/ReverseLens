#!/usr/bin/env python3
"""Aggregate desktop sessions without treating file counts as reverse-engineering quality."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def load_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def summarize_sessions(output_root: Path) -> dict[str, Any]:
    sessions: list[dict[str, Any]] = []
    for manifest_path in sorted(output_root.glob("*/*/manifest.json")):
        manifest = load_json(manifest_path)
        if not manifest:
            sessions.append({
                "application_id": manifest_path.parent.parent.name,
                "session_dir": str(manifest_path.parent),
                "status": "manifest_unreadable",
                "conclusion_allowed": False,
            })
            continue
        workflow = manifest.get("workflow_suite") or {}
        engines = manifest.get("engine_results") or {}
        sessions.append({
            "application_id": manifest.get("application_id", manifest_path.parent.parent.name),
            "display_name": manifest.get("display_name") or manifest.get("app_name"),
            "session_id": manifest.get("session_id"),
            "application_version": manifest.get("application_version"),
            "capture_status": manifest.get("capture_status", "unknown"),
            "workflow_suite_status": manifest.get("workflow_suite_status", "not_run"),
            "analysis_maturity": manifest.get("analysis_maturity", "L0"),
            "overall_status": manifest.get("overall_status", "partial"),
            "conclusion_allowed": bool(manifest.get("conclusion_allowed", False)),
            "scenario_id": workflow.get("scenario_id"),
            "scenario_steps_passed": workflow.get("steps_passed", 0),
            "scenario_steps_failed": workflow.get("steps_failed", 0),
            "engine_statuses": {
                engine_id: result.get("status", "unknown")
                for engine_id, result in engines.items()
                if isinstance(result, dict)
            },
            "quality_gaps": manifest.get("quality_gaps", []),
            "errors": manifest.get("errors", []),
            "manifest": str(manifest_path),
            "workflow_report": str(manifest_path.parent / "reports" / "workflow-results.md"),
        })

    l3 = [row for row in sessions if row.get("analysis_maturity") == "L3" and row.get("conclusion_allowed")]
    return {
        "schema_version": "1.0.0",
        "output_root": str(output_root.resolve()),
        "session_count": len(sessions),
        "l3_conclusion_count": len(l3),
        "partial_or_unproven_count": len(sessions) - len(l3),
        "conclusion_allowed": bool(sessions) and len(l3) == len(sessions),
        "sessions": sessions,
        "quality_policy": {
            "L0": "process/package discovered only",
            "L1": "visual/binary evidence observed",
            "L2": "UI controls semantically mapped",
            "L3": "version-pinned editing workflow passed with feature evidence, project save/reopen and ffprobe-validated local export",
            "L4": "not automatically assigned; requires lawful correlation to original source or documented interchange",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-root", type=Path, default=Path("desktop-reports"))
    parser.add_argument("--strict-l3", action="store_true")
    args = parser.parse_args()
    output_root = args.output_root.expanduser().resolve()
    summary = summarize_sessions(output_root)
    output_root.mkdir(parents=True, exist_ok=True)
    out = output_root / "deep-batch-readiness.json"
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "# ReverseLens Desktop Deep-Analysis Readiness",
        "",
        f"- Sessions: {summary['session_count']}",
        f"- L3 verified: {summary['l3_conclusion_count']}",
        f"- Partial/unproven: {summary['partial_or_unproven_count']}",
        f"- Conclusion allowed: {summary['conclusion_allowed']}",
        "",
        "| App | Version | Capture | Workflow | Maturity | Conclusion | Scenario | Quality gaps |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in summary["sessions"]:
        gaps = ", ".join(row.get("quality_gaps", []))
        lines.append(
            f"| {row.get('display_name', row.get('application_id'))} | {row.get('application_version') or 'unknown'} "
            f"| {row.get('capture_status')} | {row.get('workflow_suite_status')} "
            f"| {row.get('analysis_maturity')} | {row.get('conclusion_allowed')} "
            f"| {row.get('scenario_id') or 'none'} | {gaps} |"
        )
    lines.extend([
        "",
        "The output file count, UIA node count and PE module count are not quality scores. A session is L3 only when its version-pinned workflow suite passes its feature assertions and validates a local exported media file.",
        "",
    ])
    (output_root / "deep-batch-readiness.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({
        "summary_json": str(out),
        "summary_markdown": str(output_root / "deep-batch-readiness.md"),
        "session_count": summary["session_count"],
        "l3_conclusion_count": summary["l3_conclusion_count"],
        "conclusion_allowed": summary["conclusion_allowed"],
    }, indent=2))
    if args.strict_l3 and not summary["conclusion_allowed"]:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
