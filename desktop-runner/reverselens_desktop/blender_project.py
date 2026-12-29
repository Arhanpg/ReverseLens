"""Read-only Blender project inspection through Blender's supported bpy API."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


_BLENDER_INSPECT_SCRIPT = r'''import json
import sys
from collections import Counter
from pathlib import Path
import bpy

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(args) != 1:
    raise RuntimeError("Expected one JSON output path after --")
output_path = Path(args[0])
scenes = []
all_types = Counter()
for scene in bpy.data.scenes:
    editor = getattr(scene, "sequence_editor", None)
    strips_collection = None
    if editor is not None:
        strips_collection = getattr(editor, "strips", None)
        if strips_collection is None:
            strips_collection = getattr(editor, "sequences", None)
    strips = []
    if strips_collection is not None:
        for strip in strips_collection:
            kind = str(getattr(strip, "type", "UNKNOWN"))
            all_types[kind] += 1
            duration = getattr(strip, "frame_duration", None)
            if duration is None:
                duration = getattr(strip, "frame_final_duration", None)
            strips.append({
                "name": str(getattr(strip, "name", "")),
                "type": kind,
                "channel": int(getattr(strip, "channel", 0)),
                "frame_start": float(getattr(strip, "frame_start", 0)),
                "duration": float(duration) if duration is not None else None,
                "muted": bool(getattr(strip, "mute", False)),
            })
    scenes.append({
        "name": str(scene.name),
        "frame_start": int(scene.frame_start),
        "frame_end": int(scene.frame_end),
        "fps": float(scene.render.fps) / float(scene.render.fps_base or 1.0),
        "resolution": [int(scene.render.resolution_x), int(scene.render.resolution_y)],
        "strip_count": len(strips),
        "strips": strips,
    })
report = {
    "schema_version": "1.0.0",
    "tool": "Blender",
    "blender_version": str(bpy.app.version_string),
    "project_name": Path(bpy.data.filepath).name,
    "read_only": True,
    "scene_count": len(scenes),
    "strip_count": sum(item["strip_count"] for item in scenes),
    "strip_type_counts": dict(sorted(all_types.items())),
    "scenes": scenes,
}
output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
'''


def _resolve_blender_executable(executable: str | Path | None) -> str | None:
    if executable is None:
        return shutil.which("blender")
    candidate = Path(executable).expanduser()
    if candidate.is_file():
        return str(candidate.resolve())
    return shutil.which(str(executable))


def inspect_blend_project(
    project_path: str | Path,
    *,
    blender_executable: str | Path | None = None,
    timeout_seconds: int = 180,
) -> dict[str, Any]:
    """Inspect a local .blend file using a separate, auto-exec-disabled process.

    The target project is opened but never saved. The only generated files are a
    temporary inspection script and JSON report, both removed when this function
    returns. Project paths and source-media paths are not included in the report.
    """
    supplied_project = Path(project_path).expanduser()
    if supplied_project.is_symlink():
        return {"status": "blocked", "reason": "symlink_project_not_allowed", "read_only": True}
    project = supplied_project.resolve()
    if not project.is_file():
        return {"status": "blocked", "reason": "project_file_not_found", "read_only": True}
    if project.suffix.lower() != ".blend":
        return {"status": "not_applicable", "reason": "expected_blend_project", "read_only": True}
    if timeout_seconds < 1:
        return {"status": "blocked", "reason": "invalid_timeout", "read_only": True}

    blender = _resolve_blender_executable(blender_executable)
    if not blender:
        return {"status": "unavailable", "reason": "blender_executable_not_found", "read_only": True}

    try:
        with tempfile.TemporaryDirectory(prefix="reverselens-blender-inspect-") as temp_dir:
            temp_root = Path(temp_dir)
            script_path = temp_root / "inspect_project.py"
            report_path = temp_root / "project-report.json"
            script_path.write_text(_BLENDER_INSPECT_SCRIPT, encoding="utf-8")
            command = [
                blender,
                "--background",
                "--disable-autoexec",
                str(project),
                "--python",
                str(script_path),
                "--",
                str(report_path),
            ]
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout_seconds,
                check=False,
                shell=False,
                stdin=subprocess.DEVNULL,
            )
            if result.returncode != 0:
                return {
                    "status": "failed",
                    "reason": "blender_inspection_failed",
                    "return_code": result.returncode,
                    "stderr_tail": result.stderr[-2000:],
                    "read_only": True,
                }
            if not report_path.is_file():
                return {
                    "status": "failed",
                    "reason": "blender_report_missing",
                    "stderr_tail": result.stderr[-2000:],
                    "read_only": True,
                }
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                return {
                    "status": "failed",
                    "reason": "blender_report_invalid",
                    "error": f"{type(exc).__name__}: {exc}",
                    "read_only": True,
                }
            if not isinstance(report, dict) or report.get("schema_version") != "1.0.0":
                return {"status": "failed", "reason": "blender_report_schema_invalid", "read_only": True}
            report["status"] = "succeeded"
            report["read_only"] = True
            report["return_code"] = result.returncode
            return report
    except subprocess.TimeoutExpired:
        return {
            "status": "timeout",
            "reason": "blender_inspection_timed_out",
            "timeout_seconds": timeout_seconds,
            "read_only": True,
        }
    except OSError as exc:
        return {
            "status": "failed",
            "reason": "blender_process_error",
            "error": f"{type(exc).__name__}: {exc}",
            "read_only": True,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m reverselens_desktop.blender_project",
        description="Inspect a local Blender project through Blender's read-only bpy interface.",
    )
    parser.add_argument("project", type=Path, help="Local .blend project to inspect")
    parser.add_argument("--blender-executable", default=None, help="Blender executable path or command name")
    parser.add_argument("--timeout", type=int, default=180, help="Maximum inspection time in seconds")
    args = parser.parse_args(argv)
    result = inspect_blend_project(
        args.project,
        blender_executable=args.blender_executable,
        timeout_seconds=args.timeout,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("status") == "succeeded" else 1


if __name__ == "__main__":  # pragma: no cover - exercised by command-line use
    raise SystemExit(main())
