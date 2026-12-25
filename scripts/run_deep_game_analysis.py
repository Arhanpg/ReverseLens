#!/usr/bin/env python3
"""Run a source-preserving deep Android APK analysis batch, then static triage.

This is an orchestrator for the existing ReverseLens engine runner. It does not
install or execute target applications. Runtime observations use adb_capture_session.py.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENGINES = [
    "apkid", "androguard", "apkleaks", "apkeditor", "apktool",
    "jadx", "hermes-dec", "ghidra", "blutter",
]


def build_batch_command(args: argparse.Namespace) -> list[str]:
    command = [
        sys.executable, str(ROOT / "scripts" / "batch_analyze_apks.py"),
        "--output-dir", str(args.output_dir.resolve()),
        "--scratch-dir", str(args.scratch_dir.resolve()),
        "--engines", *args.engines,
        "--raw-retention", "archive",
    ]
    if args.source_dir:
        command.extend(["--source-dir", str(args.source_dir.resolve())])
    if args.archives:
        command.extend(["--archives", *[str(p.resolve()) for p in args.archives]])
    if args.only:
        command.extend(["--only", *args.only])
    if args.force:
        command.append("--force")
    if args.limit:
        command.extend(["--limit", str(args.limit)])
    return command


def configure_environment(override: bool = False) -> dict[str, str]:
    """Return conservative high-completeness defaults, preserving explicit env settings."""
    values = {
        "REVERSE_LENS_MAX_OBSERVATIONS": "500000",
        "REVERSE_LENS_JADX_THREADS": "2",
        "REVERSE_LENS_JADX_CPU_SECONDS": "7200",
        "REVERSE_LENS_JADX_WALL_TIMEOUT_SECONDS": "9000",
        "REVERSE_LENS_APKTOOL_CPU_SECONDS": "5400",
        "REVERSE_LENS_APKTOOL_WALL_TIMEOUT_SECONDS": "7200",
        "REVERSE_LENS_APKLEAKS_CPU_SECONDS": "3600",
        "REVERSE_LENS_APKLEAKS_WALL_TIMEOUT_SECONDS": "5400",
        "REVERSE_LENS_GHIDRA_CPU_SECONDS": "7200",
        "REVERSE_LENS_GHIDRA_WALL_TIMEOUT_SECONDS": "9000",
        "REVERSE_LENS_GHIDRA_ANALYSIS_TIMEOUT_SECONDS": "1200",
        "REVERSE_LENS_GHIDRA_MAX_CPU": "2",
        "REVERSE_LENS_GHIDRA_MAX_FUNCTIONS": "10000",
        "REVERSE_LENS_GHIDRA_MAX_CALL_EDGES": "100000",
        "REVERSE_LENS_GHIDRA_DECOMPILE_FUNCTIONS": "2500",
        "REVERSE_LENS_GHIDRA_MAX_PSEUDOCODE_CHARS": "20000",
        "REVERSE_LENS_BLUTTER_CPU_SECONDS": "7200",
        "REVERSE_LENS_BLUTTER_WALL_TIMEOUT_SECONDS": "9000",
    }
    env = os.environ.copy()
    for key, value in values.items():
        if override or key not in env:
            env[key] = value
    return env


def collect_statuses(output_dir: Path, only_apk_names: set[str] | None = None) -> dict:
    apps = []
    for manifest_path in sorted(output_dir.glob("*/run-manifest.json")):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            apps.append({"app": manifest_path.parent.name, "manifest_error": str(exc)})
            continue
        if only_apk_names and manifest.get("apk_name") not in only_apk_names:
            continue
        engines = manifest.get("engines", {})
        selected = manifest.get("requested_engines", [])
        incomplete = {
            engine: {
                "status": engines.get(engine, {}).get("status", "missing"),
                "warnings": engines.get(engine, {}).get("warnings", []),
                "truncated": engines.get(engine, {}).get("normalization", {}).get("truncated", False),
            }
            for engine in selected
            if engines.get(engine, {}).get("status") not in {"succeeded", "incompatible"}
            or engines.get(engine, {}).get("normalization", {}).get("truncated", False)
        }
        apps.append({
            "app": manifest_path.parent.name,
            "completed": bool(manifest.get("completed")),
            "input_sha256": manifest.get("input_sha256"),
            "incomplete_or_truncated": incomplete,
        })
    return {
        "schema_version": "1.0.0",
        "apps_seen": len(apps),
        "apps": apps,
        "all_requested_engines_clean": bool(apps) and all(
            row.get("completed", False) and not row.get("incomplete_or_truncated")
            for row in apps
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path,
                        help="Folder of uncompressed APKs (required unless --archives is used).")
    parser.add_argument("--archives", nargs="*", type=Path, default=[],
                        help="ZIP/APK archives containing APK files.")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--scratch-dir", type=Path,
                        default=Path("/var/tmp/reverselens_deep_scratch"))
    parser.add_argument("--engines", nargs="+", default=DEFAULT_ENGINES,
                        help="Default: all seven core engines + Ghidra + Blutter.")
    parser.add_argument("--only", nargs="*", default=[])
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--overwrite-env", action="store_true",
                        help="Override existing REVERSE_LENS_* settings with deep-run defaults.")
    parser.add_argument("--skip-static-triage", action="store_true")
    args = parser.parse_args()

    if not args.source_dir and not args.archives:
        parser.error("Provide --source-dir or --archives.")
    if args.source_dir and not args.source_dir.is_dir():
        parser.error(f"Source directory does not exist: {args.source_dir}")
    if any(not p.is_file() for p in args.archives):
        parser.error("One or more --archives paths do not exist.")
    if args.limit < 0:
        parser.error("--limit cannot be negative.")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    args.scratch_dir.mkdir(parents=True, exist_ok=True)
    env = configure_environment(args.overwrite_env)

    batch_cmd = build_batch_command(args)
    print("[RUN] Source-preserving Android analysis")
    print("[RUN] Requested engines:", ", ".join(args.engines))
    print("[RUN] Full raw outputs: raw-output.tar.gz (not compact-pruned)")
    print("[RUN] Starting existing ReverseLens batch runner...")
    batch_result = subprocess.run(batch_cmd, cwd=ROOT, env=env, check=False)
    if batch_result.returncode != 0:
        print(f"[ERROR] Batch runner exited with {batch_result.returncode}.")
        return batch_result.returncode

    if not args.skip_static_triage:
        triage_cmd = [
            sys.executable, str(ROOT / "scripts" / "deep_static_analysis.py"),
            "--output-dir", str(args.output_dir.resolve()),
        ]
        if args.only:
            wanted = set(args.only)
            selected_dirs = []
            for manifest_path in args.output_dir.glob("*/run-manifest.json"):
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if manifest.get("apk_name") in wanted:
                    selected_dirs.append(manifest_path.parent.name)
            if selected_dirs:
                triage_cmd.extend(["--only", *selected_dirs])
            else:
                print("[WARN] No output manifests matched --only; skipping static triage.")
                triage_cmd = []
        if triage_cmd:
            triage_result = subprocess.run(triage_cmd, cwd=ROOT, env=env, check=False)
            if triage_result.returncode != 0:
                print(f"[ERROR] Static triage exited with {triage_result.returncode}.")
                return triage_result.returncode

    summary = collect_statuses(args.output_dir, set(args.only) if args.only else None)
    summary_path = args.output_dir / "deep-batch-readiness.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[DONE] App manifests: {summary['apps_seen']}")
    print(f"[DONE] Aggregate readiness: {summary['all_requested_engines_clean']}")
    print(f"[DONE] Summary: {summary_path}")
    if not summary["all_requested_engines_clean"]:
        print("[WARN] One or more engines remain failed, partial, timed out, or truncated.")
        print("[WARN] Review each run-manifest.json and its raw logs; do not treat partials as clean.")
        return 2
    print("[DONE] All selected engines are clean or explicitly incompatible for the detected runtime.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
