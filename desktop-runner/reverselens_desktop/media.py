"""Synthetic media fixtures and ffprobe validation for desktop editor workflows."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def probe_media(path: Path, timeout_seconds: int = 45) -> dict[str, Any]:
    """Return machine-readable metadata for a local media file only."""
    source = path.expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    exe = shutil.which("ffprobe")
    if not exe:
        raise FileNotFoundError("ffprobe is not installed")
    command = [
        exe, "-v", "error", "-show_format", "-show_streams",
        "-of", "json", str(source),
    ]
    result = subprocess.run(
        command, capture_output=True, text=True, errors="replace",
        timeout=timeout_seconds, check=False, shell=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe exited {result.returncode}: {result.stderr[-2000:]}")
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    return {
        "file_name": source.name,
        "size_bytes": source.stat().st_size,
        "format": data.get("format", {}),
        "video": video,
        "audio": audio,
        "stream_count": len(streams),
    }


def ffmpeg_capture(output_dir: Path) -> dict[str, Any]:
    """Check the local FFmpeg executable used to create disposable test fixtures."""
    output_dir.mkdir(parents=True, exist_ok=True)
    exe = shutil.which("ffmpeg")
    if not exe:
        return {"status": "unavailable", "reason": "ffmpeg_not_installed"}
    try:
        result = subprocess.run(
            [exe, "-version"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=10,
            check=False,
            shell=False,
        )
        lines = (result.stdout or result.stderr).splitlines()
        return {
            "status": "succeeded" if result.returncode == 0 else "failed",
            "tool": "FFmpeg",
            "version": lines[0][:250] if lines else "unknown",
            "executable": exe,
            "license_note": "Gyan WinGet builds are GPL-3.0 licensed; review redistribution obligations separately.",
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}


def ffprobe_capture(output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    exe = shutil.which("ffprobe")
    if not exe:
        return {"status": "unavailable", "reason": "ffprobe_not_installed"}
    try:
        result = subprocess.run(
            [exe, "-version"], capture_output=True, text=True,
            errors="replace", timeout=10, check=False, shell=False,
        )
        version = (result.stdout or result.stderr).splitlines()
        return {
            "status": "succeeded" if result.returncode == 0 else "failed",
            "tool": "FFprobe",
            "version": version[0][:250] if version else "unknown",
            "executable": exe,
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}


def generate_synthetic_fixtures(workspace: Path) -> dict[str, Any]:
    """Generate deterministic test media without using user footage or online assets."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"status": "blocked", "reason": "ffmpeg_not_installed", "workspace": str(workspace)}
    root = workspace.resolve() / "fixtures"
    root.mkdir(parents=True, exist_ok=True)
    outputs = {
        "video": root / "reverselens-test-video.mp4",
        "audio": root / "reverselens-test-audio.wav",
        "image": root / "reverselens-test-image.png",
        "subtitles": root / "reverselens-test-subtitles.srt",
    }
    commands = {
        "video": [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=8",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=8",
            "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-movflags", "+faststart", str(outputs["video"]),
        ],
        "audio": [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000:duration=6",
            "-c:a", "pcm_s16le", str(outputs["audio"]),
        ],
        "image": [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=1280x720:d=1",
            "-frames:v", "1", str(outputs["image"]),
        ],
    }
    logs: list[dict[str, Any]] = []
    for name, command in commands.items():
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, errors="replace",
                timeout=120, check=False, shell=False,
            )
            logs.append({
                "fixture": name,
                "return_code": result.returncode,
                "stderr_tail": result.stderr[-2000:],
            })
            if result.returncode != 0 or not outputs[name].is_file():
                return {"status": "failed", "reason": f"ffmpeg_failed_{name}", "commands": logs}
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"status": "failed", "reason": f"{type(exc).__name__}: {exc}", "commands": logs}

    outputs["subtitles"].write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nReverseLens synthetic test caption one\n\n"
        "2\n00:00:02,500 --> 00:00:05,000\nSynthetic caption two\n",
        encoding="utf-8",
    )
    manifest: dict[str, Any] = {
        "schema_version": "1.0.0",
        "fixture_pack": "ReverseLens synthetic video editor fixtures",
        "synthetic_only": True,
        "source_media_immutable": True,
        "fixtures": [],
        "ffmpeg_version": None,
    }
    try:
        version = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, errors="replace", timeout=10, check=False)
        version_lines = (version.stdout or version.stderr).splitlines()
        manifest["ffmpeg_version"] = version_lines[0] if version_lines else "unknown"
        for kind, path in outputs.items():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            metadata = None
            if kind in {"video", "audio"}:
                try:
                    metadata = probe_media(path)
                except Exception as exc:
                    metadata = {"validation_error": f"{type(exc).__name__}: {exc}"}
            manifest["fixtures"].append({
                "kind": kind,
                "path": path.relative_to(workspace.resolve()).as_posix(),
                "sha256": digest,
                "size_bytes": path.stat().st_size,
                "metadata": metadata,
            })
        manifest["status"] = "succeeded"
        manifest["commands"] = logs
        _write_json(root / "fixture-manifest.json", manifest)
        return manifest
    except OSError as exc:
        return {"status": "failed", "reason": f"{type(exc).__name__}: {exc}", "commands": logs}
