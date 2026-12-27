#!/usr/bin/env python3
"""Run unattended desktop audits sequentially and aggregate evidence maturity."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_APPS = ["capcut", "filmora", "openshot", "shotcut", "kdenlive"]
DEFAULT_ENGINES = [
    "appium-wincore", "winapp-cli", "pywinauto", "pefile",
    "lief", "ilspycmd", "ffmpeg", "ffprobe", "tesseract-ocr", "playwright-cdp",
]


def run_command(command: list[str], timeout: int) -> tuple[int, str, str]:
    result = subprocess.run(
        command, capture_output=True, text=True, errors="replace",
        timeout=timeout, check=False, shell=False,
    )
    return result.returncode, result.stdout, result.stderr


def main() -> int:
    parser = argparse.ArgumentParser(description="Run sequential ReverseLens desktop deep analysis.")
    parser.add_argument("--apps", nargs="+", default=DEFAULT_APPS)
    parser.add_argument("--output-root", type=Path, default=Path("desktop-reports"))
    parser.add_argument("--scenario-dir", type=Path, default=Path("desktop-runner/config/generated_scenarios"))
    parser.add_argument("--duration", type=int, default=30)
    parser.add_argument("--preinstalled-only", action="store_true")
    parser.add_argument("--no-install-if-missing", action="store_true")
    parser.add_argument("--keep-installed", action="store_true")
    parser.add_argument("--procmon", action="store_true")
    parser.add_argument("--webview", action="store_true")
    parser.add_argument("--ghidra", action="store_true")
    parser.add_argument("--strict-l3", action="store_true")
    args = parser.parse_args()

    root = args.output_root.expanduser().resolve()
    scenario_dir = args.scenario_dir.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    results: list[dict[str, Any]] = []
    engine_ids = list(DEFAULT_ENGINES)
    if args.ghidra:
        engine_ids.append("ghidra-headless")

    for app_id in args.apps:
        scenario = scenario_dir / f"{app_id}.yaml"
        command = [
            sys.executable, "-m", "reverselens_desktop", "auto-test",
            "--app", app_id,
            "--out", str(root),
            "--duration", str(args.duration),
            "--engines", ",".join(engine_ids),
        ]
        if scenario.is_file():
            command.extend(["--scenario", str(scenario)])
        if args.preinstalled_only:
            command.append("--preinstalled-only")
        elif not args.no_install_if_missing:
            # --install-if-missing is the default for auto-test, made explicit for auditability.
            pass
        else:
            command.append("--no-install-if-missing")
        if args.keep_installed:
            command.append("--keep")
        if args.procmon:
            command.append("--procmon")
        if args.webview:
            command.append("--webview")
        if args.strict_l3:
            command.append("--strict-l3")

        app_started = datetime.now(timezone.utc).isoformat()
        try:
            code, stdout, stderr = run_command(command, timeout=60 * 45)
            payload = None
            try:
                payload = json.loads(stdout)
            except json.JSONDecodeError:
                payload = None
            results.append({
                "application_id": app_id,
                "started_at": app_started,
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "process_exit_code": code,
                "result": payload,
                "stdout_tail": stdout[-4000:],
                "stderr_tail": stderr[-4000:],
            })
        except subprocess.TimeoutExpired:
            results.append({
                "application_id": app_id,
                "started_at": app_started,
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "process_exit_code": 124,
                "error": "auto_test_timeout",
            })

    run_manifest = {
        "schema_version": "1.0.0",
        "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "apps_requested": args.apps,
        "engine_ids": engine_ids,
        "results": results,
    }
    (root / "deep-analysis-run.json").write_text(json.dumps(run_manifest, indent=2), encoding="utf-8")

    summary_script = Path(__file__).resolve().with_name("desktop_static_analysis.py")
    summary_command = [
        sys.executable, str(summary_script),
        "--output-root", str(root),
    ]
    if args.strict_l3:
        summary_command.append("--strict-l3")
    summary_code, summary_out, summary_err = run_command(summary_command, timeout=120)
    (root / "deep-analysis-summary-command.log").write_text(
        summary_out + "\n" + summary_err, encoding="utf-8"
    )

    failed_processes = [row for row in results if row.get("process_exit_code") not in {0, None}]
    print(json.dumps({
        "run_manifest": str(root / "deep-analysis-run.json"),
        "readiness_report": str(root / "deep-batch-readiness.md"),
        "apps_run": len(results),
        "app_process_failures": len(failed_processes),
        "summary_exit_code": summary_code,
        "strict_l3": args.strict_l3,
    }, indent=2))
    return 1 if failed_processes or (args.strict_l3 and summary_code != 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
