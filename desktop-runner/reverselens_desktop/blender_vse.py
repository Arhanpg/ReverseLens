"""Version-aware Blender Video Sequence Editor (VSE) adapter for ReverseLens.

Integrates exclusively through an installed Blender executable and its
documented `bpy` Python API (referenced against pinned upstream tag v5.3.0,
commit 02f0899d78e374b63e7181d9061e1f7ab03419cc). Never copies Blender source,
never executes embedded scripts in untrusted `.blend` files (`--disable-autoexec`),
and reuses `blender_project.inspect_blend_project` and `media.probe_media` /
`media.generate_synthetic_fixtures`.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from .blender_project import inspect_blend_project
from .editor_adapter import (
    EditorCapabilities,
    MediaExpectation,
    ProjectSpec,
    ValidationResult,
)
from .media import generate_synthetic_fixtures, probe_media

BLENDER_ENV_VAR = "REVERSELENS_BLENDER_EXECUTABLE"
MIN_SUPPORTED_VERSION = (3, 6)
DEFAULT_TIMEOUT_SECONDS = 180
DEFAULT_RENDER_TIMEOUT_SECONDS = 300

SUPPORTED_EFFECT_MODIFIERS = (
    "BRIGHT_CONTRAST",
    "COLOR_BALANCE",
    "CURVES",
    "HUE_CORRECT",
    "TONEMAP",
    "WHITE_BALANCE",
)
SUPPORTED_TRANSITIONS = ("CROSS", "GAMMA_CROSS", "WIPE")
SUPPORTED_KEYFRAME_PROPS = ("opacity", "volume", "position", "scale")
UNSUPPORTED_FEATURES = (
    "native_srt_subtitle_track",
    "proprietary_project_import",
    "cloud_sync",
)

# Embedded runner executed inside Blender (`--background --factory-startup`).
# It executes ONLY explicit ReverseLens JSON plans on disposable projects.
_BLENDER_PLAN_RUNNER = r'''import json
import sys
from pathlib import Path
import bpy

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(args) != 2:
    raise RuntimeError("Expected <plan.json> <result.json> after --")
plan = json.loads(Path(args[0]).read_text(encoding="utf-8"))
result_path = Path(args[1])

def _strips_collection(scene):
    ed = getattr(scene, "sequence_editor", None)
    if ed is None:
        ed = scene.sequence_editor_create()
    col = getattr(ed, "strips", None)
    if col is None:
        col = getattr(ed, "sequences", None)
    if col is None:
        raise RuntimeError("Blender scene.sequence_editor exposes neither 'strips' nor 'sequences'.")
    return ed, col

def _strip_end(strip):
    val = getattr(strip, "frame_final_end", None)
    if val is not None:
        return int(val)
    return int(strip.frame_start + getattr(strip, "frame_duration", 0))

def _strip_start(strip):
    val = getattr(strip, "frame_final_start", None)
    if val is not None:
        return int(val)
    return int(strip.frame_start)

def _strip_duration(strip):
    val = getattr(strip, "frame_final_duration", None)
    if val is not None:
        return int(val)
    return int(getattr(strip, "frame_duration", 0))

def _snapshot(scene):
    _, col = _strips_collection(scene)
    items = []
    by_channel = {}
    for s in col:
        entry = {
            "name": str(s.name),
            "type": str(s.type),
            "channel": int(s.channel),
            "frame_start": _strip_start(s),
            "frame_end": _strip_end(s),
            "duration": _strip_duration(s),
            "muted": bool(getattr(s, "mute", False)),
            "blend_alpha": float(getattr(s, "blend_alpha", 1.0)),
            "modifiers": [str(m.type) for m in getattr(s, "modifiers", [])],
        }
        if s.type == "TEXT":
            entry["text"] = str(getattr(s, "text", ""))
            entry["font_size"] = float(getattr(s, "font_size", 0.0))
        if s.type == "SOUND":
            entry["volume"] = float(getattr(s, "volume", 1.0))
        tr = getattr(s, "transform", None)
        if tr is not None:
            entry["transform"] = {
                "offset_x": float(getattr(tr, "offset_x", 0.0)),
                "offset_y": float(getattr(tr, "offset_y", 0.0)),
                "scale_x": float(getattr(tr, "scale_x", 1.0)),
                "scale_y": float(getattr(tr, "scale_y", 1.0)),
            }
        items.append(entry)
        by_channel.setdefault(entry["channel"], []).append(entry)

    # Detect gaps and overlaps per channel.
    overlaps = []
    gaps = []
    for ch, ch_items in sorted(by_channel.items()):
        ordered = sorted(ch_items, key=lambda x: (x["frame_start"], x["frame_end"]))
        for a, b in zip(ordered, ordered[1:]):
            if b["frame_start"] < a["frame_end"]:
                overlaps.append({"channel": ch, "strips": [a["name"], b["name"]], "frames": a["frame_end"] - b["frame_start"]})
            elif b["frame_start"] > a["frame_end"]:
                gaps.append({"channel": ch, "between": [a["name"], b["name"]], "frames": b["frame_start"] - a["frame_end"]})

    # Collect animation fcurve counts across actions safely (Blender 4.x & 5.x).
    keyframe_paths = []
    for action in bpy.data.actions:
        fcurves = getattr(action, "fcurves", None)
        if fcurves is not None:
            for fc in fcurves:
                keyframe_paths.append({"data_path": str(fc.data_path), "keyframe_count": len(fc.keyframe_points)})
        for layer in getattr(action, "layers", []):
            for strip in getattr(layer, "strips", []):
                for cb in getattr(strip, "channelbags", []):
                    for fc in getattr(cb, "fcurves", []):
                        keyframe_paths.append({"data_path": str(fc.data_path), "keyframe_count": len(fc.keyframe_points)})

    return {
        "scene_name": str(scene.name),
        "frame_start": int(scene.frame_start),
        "frame_end": int(scene.frame_end),
        "resolution": [int(scene.render.resolution_x), int(scene.render.resolution_y)],
        "fps": float(scene.render.fps) / float(scene.render.fps_base or 1.0),
        "strip_count": len(items),
        "strips": sorted(items, key=lambda x: (x["channel"], x["frame_start"], x["name"])),
        "overlaps": overlaps,
        "gaps": gaps,
        "keyframes": keyframe_paths,
    }

def _get_strip(col, name):
    s = col.get(name)
    if s is None:
        raise RuntimeError(f"Strip not found: {name}")
    return s

def _configure_video_render(scene, output_path, codec="H264", container="MPEG4", audio_codec="AAC", bitrate=128):
    r = scene.render
    if hasattr(r.image_settings, "media_type"):
        r.image_settings.media_type = "VIDEO"
    r.image_settings.file_format = "FFMPEG"
    r.ffmpeg.format = container
    r.ffmpeg.codec = codec
    r.ffmpeg.constant_rate_factor = "MEDIUM"
    r.ffmpeg.audio_codec = audio_codec
    r.ffmpeg.audio_bitrate = int(bitrate)
    r.ffmpeg.audio_channels = "STEREO"
    r.ffmpeg.audio_mixrate = int(getattr(r.ffmpeg, "audio_mixrate", 48000) or 48000)
    r.filepath = str(output_path)

mode = plan.get("mode", "plan")
if mode == "open_existing":
    bpy.ops.wm.open_mainfile(filepath=str(plan["project_path"]))
    scene = bpy.context.scene
else:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    spec = plan.get("project_spec") or {}
    scene.render.resolution_x = int(spec.get("width", 1280))
    scene.render.resolution_y = int(spec.get("height", 720))
    scene.render.resolution_percentage = 100
    scene.render.fps = int(spec.get("fps", 30))
    scene.render.fps_base = 1.0
    scene.frame_start = int(spec.get("frame_start", 1))
    scene.frame_end = int(spec.get("frame_end", 150))
    scene.render.ffmpeg.audio_mixrate = int(spec.get("sample_rate", 48000))
    scene.render.ffmpeg.audio_channels = "STEREO" if int(spec.get("channels", 2)) >= 2 else "MONO"

ed, col = _strips_collection(scene)
op_results = []
unsupported_ops = []

for step in plan.get("operations", []):
    op = step.get("op")
    entry = {"op": op, "status": "succeeded"}
    try:
        if op == "import_video":
            s = col.new_movie(
                name=step["name"],
                filepath=str(step["filepath"]),
                channel=int(step.get("channel", 2)),
                frame_start=int(step.get("frame_start", 1)),
            )
            entry["strip"] = s.name
            entry["duration"] = _strip_duration(s)
        elif op == "import_audio":
            s = col.new_sound(
                name=step["name"],
                filepath=str(step["filepath"]),
                channel=int(step.get("channel", 1)),
                frame_start=int(step.get("frame_start", 1)),
            )
            entry["strip"] = s.name
            entry["duration"] = _strip_duration(s)
        elif op == "import_image":
            s = col.new_image(
                name=step["name"],
                filepath=str(step["filepath"]),
                channel=int(step.get("channel", 3)),
                frame_start=int(step.get("frame_start", 1)),
            )
            if "duration" in step:
                s.frame_final_duration = int(step["duration"])
            if step.get("blend_type"):
                s.blend_type = str(step["blend_type"])
            entry["strip"] = s.name
            entry["duration"] = _strip_duration(s)
        elif op == "import_image_sequence":
            files = step.get("files") or []
            if not files:
                raise RuntimeError("image sequence requires non-empty files list")
            s = col.new_image(
                name=step["name"],
                filepath=str(files[0]),
                channel=int(step.get("channel", 3)),
                frame_start=int(step.get("frame_start", 1)),
            )
            for extra in files[1:]:
                s.elements.append(Path(extra).name)
            entry["strip"] = s.name
            entry["frame_count"] = len(files)
            entry["duration"] = _strip_duration(s)
        elif op == "add_text":
            s = col.new_effect(
                name=step["name"],
                type="TEXT",
                channel=int(step.get("channel", 4)),
                frame_start=int(step.get("frame_start", 1)),
                length=int(step.get("duration", 60)),
            )
            s.text = str(step.get("text", ""))
            s.font_size = float(step.get("font_size", 48))
            loc = step.get("location", [0.5, 0.15])
            s.location = (float(loc[0]), float(loc[1]))
            s.blend_type = str(step.get("blend_type", "ALPHA_OVER"))
            if "color" in step and hasattr(s, "color"):
                c = step["color"]
                s.color = tuple(float(x) for x in c)
            entry["strip"] = s.name
        elif op == "move_strip":
            s = _get_strip(col, step["name"])
            if "frame_start" in step:
                s.frame_start = int(step["frame_start"])
            if "channel" in step:
                s.channel = int(step["channel"])
            entry["strip"] = s.name
            entry["frame_start"] = _strip_start(s)
            entry["channel"] = int(s.channel)
        elif op == "trim_strip":
            s = _get_strip(col, step["name"])
            if "frame_start" in step:
                s.frame_final_start = int(step["frame_start"])
            if "frame_end" in step:
                s.frame_final_end = int(step["frame_end"])
            if "duration" in step:
                s.frame_final_duration = int(step["duration"])
            entry["strip"] = s.name
            entry["frame_start"] = _strip_start(s)
            entry["frame_end"] = _strip_end(s)
        elif op == "split_strip":
            s = _get_strip(col, step["name"])
            tail = s.split(frame=int(step["frame"]), split_method=str(step.get("method", "SOFT")))
            if step.get("tail_name") and tail is not None:
                tail.name = str(step["tail_name"])
            entry["left_strip"] = s.name
            entry["right_strip"] = tail.name if tail is not None else None
        elif op == "reorder_strip":
            s = _get_strip(col, step["name"])
            s.channel = int(step["channel"])
            entry["strip"] = s.name
            entry["channel"] = int(s.channel)
        elif op == "set_transform":
            s = _get_strip(col, step["name"])
            tr = s.transform
            for k in ("offset_x", "offset_y", "scale_x", "scale_y"):
                if k in step:
                    setattr(tr, k, float(step[k]))
            entry["strip"] = s.name
        elif op == "set_opacity":
            s = _get_strip(col, step["name"])
            s.blend_alpha = float(step["value"])
            entry["strip"] = s.name
            entry["blend_alpha"] = float(s.blend_alpha)
        elif op == "set_volume":
            s = _get_strip(col, step["name"])
            s.volume = float(step["value"])
            entry["strip"] = s.name
            entry["volume"] = float(s.volume)
        elif op == "add_modifier":
            s = _get_strip(col, step["name"])
            mod_type = str(step["modifier_type"]).upper()
            supported = {i.identifier for i in bpy.types.StripModifier.bl_rna.properties["type"].enum_items}
            if mod_type not in supported:
                entry = {"op": op, "status": "unsupported", "modifier_type": mod_type}
                unsupported_ops.append(entry)
            else:
                mod = s.modifiers.new(name=step.get("modifier_name", mod_type.lower()), type=mod_type)
                if mod_type == "BRIGHT_CONTRAST":
                    if "bright" in step:
                        mod.bright = float(step["bright"])
                    if "contrast" in step:
                        mod.contrast = float(step["contrast"])
                elif mod_type == "COLOR_BALANCE":
                    if "lift" in step:
                        mod.color_balance.lift = tuple(float(x) for x in step["lift"])
                    if "gamma" in step:
                        mod.color_balance.gamma = tuple(float(x) for x in step["gamma"])
                    if "gain" in step:
                        mod.color_balance.gain = tuple(float(x) for x in step["gain"])
                entry["strip"] = s.name
                entry["modifier"] = mod.name
                entry["modifier_type"] = mod_type
        elif op == "add_transition":
            trans_type = str(step.get("transition_type", "CROSS")).upper()
            supported = {i.identifier for i in bpy.types.EffectStrip.bl_rna.properties["type"].enum_items}
            if trans_type not in supported:
                entry = {"op": op, "status": "unsupported", "transition_type": trans_type}
                unsupported_ops.append(entry)
            else:
                s1 = _get_strip(col, step["strip_a"])
                s2 = _get_strip(col, step["strip_b"])
                tr_strip = col.new_effect(
                    name=step["name"],
                    type=trans_type,
                    channel=int(step.get("channel", max(s1.channel, s2.channel) + 1)),
                    frame_start=int(min(_strip_start(s1), _strip_start(s2))),
                    input1=s1,
                    input2=s2,
                )
                entry["strip"] = tr_strip.name
                entry["transition_type"] = trans_type
        elif op == "keyframe":
            s = _get_strip(col, step["name"])
            prop = str(step["property"])
            points = step.get("points") or []
            if prop == "opacity":
                for frame, val in points:
                    s.blend_alpha = float(val)
                    s.keyframe_insert(data_path="blend_alpha", frame=int(frame))
            elif prop == "volume":
                for frame, val in points:
                    s.volume = float(val)
                    s.keyframe_insert(data_path="volume", frame=int(frame))
            elif prop == "position":
                for frame, val in points:
                    s.transform.offset_x = float(val[0])
                    s.transform.offset_y = float(val[1])
                    s.transform.keyframe_insert(data_path="offset_x", frame=int(frame))
                    s.transform.keyframe_insert(data_path="offset_y", frame=int(frame))
            elif prop == "scale":
                for frame, val in points:
                    s.transform.scale_x = float(val[0])
                    s.transform.scale_y = float(val[1])
                    s.transform.keyframe_insert(data_path="scale_x", frame=int(frame))
                    s.transform.keyframe_insert(data_path="scale_y", frame=int(frame))
            else:
                entry = {"op": op, "status": "unsupported", "property": prop}
                unsupported_ops.append(entry)
            entry["point_count"] = len(points)
        elif op == "set_frame_range":
            if "frame_start" in step:
                scene.frame_start = int(step["frame_start"])
            if "frame_end" in step:
                scene.frame_end = int(step["frame_end"])
        else:
            entry = {"op": op, "status": "unsupported", "reason": f"unknown_operation:{op}"}
            unsupported_ops.append(entry)
    except Exception as exc:
        entry = {"op": op, "status": "failed", "error": f"{type(exc).__name__}: {exc}"}
        op_results.append(entry)
        break
    op_results.append(entry)

saved = False
if plan.get("save_path"):
    out_blend = Path(plan["save_path"])
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
    saved = out_blend.is_file()

rendered = False
if plan.get("render_path"):
    rpath = Path(plan["render_path"])
    rpath.parent.mkdir(parents=True, exist_ok=True)
    _configure_video_render(
        scene,
        rpath,
        codec=str(plan.get("render_codec", "H264")),
        container=str(plan.get("render_container", "MPEG4")),
        audio_codec=str(plan.get("render_audio_codec", "AAC")),
        bitrate=int(plan.get("render_audio_bitrate", 128)),
    )
    bpy.ops.render.render(animation=True)
    rendered = rpath.is_file() and rpath.stat().st_size > 0

has_failure = any(r.get("status") == "failed" for r in op_results)
report = {
    "schema_version": "1.0.0",
    "blender_version": str(bpy.app.version_string),
    "blender_version_tuple": list(bpy.app.version),
    "status": "failed" if has_failure else ("partial" if unsupported_ops else "succeeded"),
    "operations": op_results,
    "unsupported_operations": unsupported_ops,
    "saved": saved,
    "rendered": rendered,
    "scene_count": len(bpy.data.scenes),
    "snapshot": _snapshot(scene),
}
result_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
'''


def _parse_srt_cues(srt_path: Path) -> list[dict[str, Any]]:
    """Parse basic SRT cues read-only for conversion to VSE TEXT strips."""
    text = srt_path.read_text(encoding="utf-8-sig", errors="replace")
    blocks = re.split(r"\r?\n\s*\r?\n", text.strip())
    time_re = re.compile(
        r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})"
    )
    cues: list[dict[str, Any]] = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) < 2:
            continue
        match = None
        text_start = 0
        for idx, line in enumerate(lines):
            m = time_re.search(line)
            if m:
                match = m
                text_start = idx + 1
                break
        if not match or text_start >= len(lines):
            continue
        g = [int(x) for x in match.groups()]
        start_s = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        end_s = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        if end_s <= start_s:
            continue
        cues.append({
            "start_seconds": start_s,
            "end_seconds": end_s,
            "text": " ".join(lines[text_start:]),
        })
    return cues


def srt_to_text_operations(
    srt_path: str | Path,
    *,
    fps: int = 30,
    channel: int = 5,
    base_frame: int = 1,
    font_size: int = 36,
    location: tuple[float, float] = (0.5, 0.12),
    name_prefix: str = "caption",
) -> list[dict[str, Any]]:
    """Convert SRT subtitle cues into Blender VSE TEXT strip operations."""
    path = Path(srt_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"SRT file not found: {path}")
    ops: list[dict[str, Any]] = []
    for idx, cue in enumerate(_parse_srt_cues(path), start=1):
        start_frame = base_frame + round(cue["start_seconds"] * fps)
        duration = max(1, round((cue["end_seconds"] - cue["start_seconds"]) * fps))
        ops.append({
            "op": "add_text",
            "name": f"{name_prefix}_{idx:02d}",
            "text": cue["text"],
            "channel": channel,
            "frame_start": start_frame,
            "duration": duration,
            "font_size": font_size,
            "location": list(location),
            "blend_type": "ALPHA_OVER",
        })
    return ops


def parse_blender_version(text: str) -> tuple[int, ...] | None:
    """Extract numeric version tuple from `blender --version` output."""
    match = re.search(r"Blender\s+(\d+)\.(\d+)(?:\.(\d+))?", text)
    if not match:
        return None
    parts = [int(match.group(1)), int(match.group(2))]
    if match.group(3) is not None:
        parts.append(int(match.group(3)))
    return tuple(parts)


def _api_profile_for_version(version_tuple: tuple[int, ...] | None) -> str:
    if version_tuple is None:
        return "unknown"
    if version_tuple >= (5, 0):
        return "blender_5_plus"
    if version_tuple >= (4, 4):
        return "blender_4_4_strips"
    return "blender_legacy_sequences"


def discover_blender(executable: str | Path | None = None) -> str | None:
    """Discover Blender executable cleanly: explicit arg -> env -> PATH -> standard installs."""
    candidates: list[str | Path] = []
    if executable is not None:
        candidates.append(executable)
    env_exe = os.getenv(BLENDER_ENV_VAR)
    if env_exe:
        candidates.append(env_exe)
    for item in candidates:
        p = Path(item).expanduser()
        if p.is_file():
            return str(p.resolve())
        resolved = shutil.which(str(item))
        if resolved:
            return resolved
    which_blender = shutil.which("blender")
    if which_blender:
        return which_blender
    if os.name == "nt":
        prog = Path(os.getenv("ProgramFiles", r"C:\Program Files")) / "Blender Foundation"
        if prog.is_dir():
            matches = sorted(prog.glob("Blender */blender.exe"), reverse=True)
            if matches:
                return str(matches[0].resolve())
    return None


def detect_blender_info(
    executable: str | Path | None = None,
    *,
    timeout_seconds: int = 20,
) -> dict[str, Any]:
    """Detect installed Blender version, build hash, compatibility and capabilities."""
    blender = discover_blender(executable)
    if not blender:
        return {
            "status": "unavailable",
            "reason": "blender_executable_not_found",
            "env_var": BLENDER_ENV_VAR,
            "platform": platform.platform(),
        }
    try:
        proc = subprocess.run(
            [blender, "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout_seconds,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "reason": "blender_version_timed_out", "executable": blender}
    except OSError as exc:
        return {"status": "failed", "reason": f"{type(exc).__name__}: {exc}", "executable": blender}

    output = (proc.stdout or "") + "\n" + (proc.stderr or "")
    version_tuple = parse_blender_version(output)
    hash_match = re.search(r"build hash:\s*([0-9a-fA-F]+)|hash\s+([0-9a-fA-F]+)", output)
    build_hash = (hash_match.group(1) or hash_match.group(2)) if hash_match else None
    version_str = ".".join(str(x) for x in version_tuple) if version_tuple else None
    if proc.returncode != 0 or version_tuple is None:
        return {
            "status": "failed",
            "reason": "blender_version_unrecognized",
            "executable": blender,
            "return_code": proc.returncode,
            "output_tail": output[-500:],
        }
    compatible = version_tuple[:2] >= MIN_SUPPORTED_VERSION
    api_profile = _api_profile_for_version(version_tuple)
    caps = EditorCapabilities(
        editor_id="blender-vse",
        version=version_str,
        api_profile=api_profile,
        create_project=compatible,
        import_video=compatible,
        import_audio=compatible,
        import_image=compatible,
        import_image_sequence=compatible,
        import_subtitles_native=False,
        import_subtitles_as_text=compatible,
        timeline_move_trim_split=compatible,
        effects_modifiers=SUPPORTED_EFFECT_MODIFIERS if compatible else (),
        transitions=SUPPORTED_TRANSITIONS if compatible else (),
        text_titles=compatible,
        keyframes=SUPPORTED_KEYFRAME_PROPS if compatible else (),
        save_and_reopen_verify=compatible,
        local_render=compatible,
        unsupported_features=UNSUPPORTED_FEATURES,
    )
    return {
        "status": "succeeded" if compatible else "unsupported_version",
        "executable": blender,
        "version": version_str,
        "version_tuple": list(version_tuple),
        "build_hash": build_hash,
        "api_profile": api_profile,
        "compatible": compatible,
        "min_supported_version": ".".join(str(x) for x in MIN_SUPPORTED_VERSION),
        "platform": platform.platform(),
        "capabilities": caps.to_dict(),
    }


def _execute_blender_plan(
    plan: dict[str, Any],
    *,
    blender_executable: str | Path | None = None,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    disable_autoexec: bool = True,
) -> dict[str, Any]:
    if timeout_seconds < 1:
        return {"status": "failed", "reason": "invalid_timeout"}
    info = detect_blender_info(blender_executable)
    if info.get("status") != "succeeded":
        return info
    blender = info["executable"]
    started = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(prefix="reverselens-blender-vse-") as temp_dir:
            temp = Path(temp_dir)
            script_path = temp / "vse_runner.py"
            plan_path = temp / "plan.json"
            result_path = temp / "result.json"
            script_path.write_text(_BLENDER_PLAN_RUNNER, encoding="utf-8")
            plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
            cmd = [blender, "--background"]
            if disable_autoexec:
                cmd.append("--disable-autoexec")
            if plan.get("mode") != "open_existing":
                cmd.append("--factory-startup")
            cmd.extend(["--python-exit-code", "1", "--python", str(script_path), "--", str(plan_path), str(result_path)])
            proc = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout_seconds,
                shell=False,
                check=False,
            )
            duration = round(time.perf_counter() - started, 4)
            if proc.returncode != 0:
                return {
                    "status": "failed",
                    "reason": "blender_execution_failed",
                    "return_code": proc.returncode,
                    "duration_seconds": duration,
                    "stderr_tail": proc.stderr[-2000:],
                    "stdout_tail": proc.stdout[-1000:],
                }
            if not result_path.is_file():
                return {
                    "status": "failed",
                    "reason": "blender_result_missing",
                    "duration_seconds": duration,
                    "stderr_tail": proc.stderr[-2000:],
                }
            try:
                payload = json.loads(result_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                return {
                    "status": "failed",
                    "reason": "blender_result_invalid_json",
                    "error": f"{type(exc).__name__}: {exc}",
                    "duration_seconds": duration,
                }
            if not isinstance(payload, dict) or payload.get("schema_version") != "1.0.0":
                return {
                    "status": "failed",
                    "reason": "blender_result_schema_invalid",
                    "duration_seconds": duration,
                }
            payload["duration_seconds"] = duration
            payload["return_code"] = proc.returncode
            payload["api_profile"] = info["api_profile"]
            return payload
    except subprocess.TimeoutExpired:
        return {
            "status": "timeout",
            "reason": "blender_execution_timed_out",
            "timeout_seconds": timeout_seconds,
            "duration_seconds": round(time.perf_counter() - started, 4),
        }
    except OSError as exc:
        return {
            "status": "failed",
            "reason": "blender_process_error",
            "error": f"{type(exc).__name__}: {exc}",
        }


def validate_reopen_snapshot(expected: dict[str, Any], actual: dict[str, Any]) -> ValidationResult:
    """Compare a fresh-process reopened Blender snapshot against expected state."""
    checks: dict[str, bool] = {}
    mismatches: list[str] = []

    if "scene_count" in expected:
        ok = actual.get("scene_count") == expected["scene_count"]
        checks["scene_count"] = ok
        if not ok:
            mismatches.append(f"scene_count expected={expected['scene_count']} actual={actual.get('scene_count')}")

    snap = actual.get("snapshot", actual)
    exp_snap = expected.get("snapshot", expected)

    if "strip_count" in exp_snap:
        ok = snap.get("strip_count") == exp_snap["strip_count"]
        checks["strip_count"] = ok
        if not ok:
            mismatches.append(f"strip_count expected={exp_snap['strip_count']} actual={snap.get('strip_count')}")

    if "strips" in exp_snap:
        actual_by_name = {s["name"]: s for s in snap.get("strips", [])}
        all_ok = True
        for exp_s in exp_snap["strips"]:
            act_s = actual_by_name.get(exp_s["name"])
            if act_s is None:
                all_ok = False
                mismatches.append(f"missing strip: {exp_s['name']}")
                continue
            for field_name in ("type", "channel", "frame_start", "frame_end", "text"):
                if field_name in exp_s and act_s.get(field_name) != exp_s[field_name]:
                    all_ok = False
                    mismatches.append(
                        f"strip {exp_s['name']}.{field_name} expected={exp_s[field_name]} actual={act_s.get(field_name)}"
                    )
            if "modifiers" in exp_s and sorted(act_s.get("modifiers", [])) != sorted(exp_s["modifiers"]):
                all_ok = False
                mismatches.append(
                    f"strip {exp_s['name']}.modifiers expected={exp_s['modifiers']} actual={act_s.get('modifiers')}"
                )
        checks["strips"] = all_ok

    if exp_snap.get("require_keyframes"):
        has_kf = len(snap.get("keyframes", [])) > 0
        checks["keyframes_present"] = has_kf
        if not has_kf:
            mismatches.append("expected persisted keyframes, found none")

    return ValidationResult(
        passed=all(checks.values()) if checks else True,
        checks=checks,
        mismatches=mismatches,
        details={"strip_count": snap.get("strip_count"), "keyframe_curves": len(snap.get("keyframes", []))},
    )


def validate_exported_media(
    output_path: str | Path,
    expectation: MediaExpectation | None = None,
) -> ValidationResult:
    """Validate rendered media using ReverseLens' existing `media.probe_media`."""
    path = Path(output_path).expanduser().resolve()
    exp = expectation or MediaExpectation()
    checks: dict[str, bool] = {}
    mismatches: list[str] = []
    if not path.is_file() or path.stat().st_size == 0:
        return ValidationResult(
            passed=False,
            checks={"file_nonempty": False},
            mismatches=[f"Export file missing or empty: {path.name}"],
        )
    checks["file_nonempty"] = True
    try:
        probe = probe_media(path)
    except Exception as exc:
        return ValidationResult(
            passed=False,
            checks={**checks, "ffprobe_succeeded": False},
            mismatches=[f"ffprobe failed: {type(exc).__name__}: {exc}"],
        )
    checks["ffprobe_succeeded"] = True

    fmt_name = str((probe.get("format") or {}).get("format_name", "")).lower()
    checks["container"] = exp.container.lower() in fmt_name
    if not checks["container"]:
        mismatches.append(f"container expected={exp.container} actual={fmt_name}")

    duration_str = (probe.get("format") or {}).get("duration")
    actual_duration = float(duration_str) if duration_str is not None else 0.0
    if exp.duration_seconds is not None:
        ok = abs(actual_duration - exp.duration_seconds) <= exp.duration_tolerance_seconds
        checks["duration"] = ok
        if not ok:
            mismatches.append(
                f"duration expected={exp.duration_seconds:.3f}+-{exp.duration_tolerance_seconds:.3f} actual={actual_duration:.3f}"
            )

    video = probe.get("video")
    if video is None:
        checks["video_stream"] = False
        mismatches.append("missing video stream")
    else:
        checks["video_stream"] = True
        checks["video_codec"] = str(video.get("codec_name", "")).lower() == exp.video_codec.lower()
        if not checks["video_codec"]:
            mismatches.append(f"video_codec expected={exp.video_codec} actual={video.get('codec_name')}")
        checks["resolution"] = (
            int(video.get("width", 0)) == exp.width and int(video.get("height", 0)) == exp.height
        )
        if not checks["resolution"]:
            mismatches.append(
                f"resolution expected={exp.width}x{exp.height} actual={video.get('width')}x{video.get('height')}"
            )
        rate = str(video.get("r_frame_rate", "0/1"))
        try:
            num, den = rate.split("/")
            actual_fps = float(num) / float(den or 1)
        except Exception:
            actual_fps = 0.0
        checks["fps"] = abs(actual_fps - exp.fps) <= 0.1
        if not checks["fps"]:
            mismatches.append(f"fps expected={exp.fps} actual={actual_fps:.3f}")

    if exp.audio_codec is not None:
        audio = probe.get("audio")
        if audio is None:
            checks["audio_stream"] = False
            mismatches.append("missing audio stream")
        else:
            checks["audio_stream"] = True
            checks["audio_codec"] = str(audio.get("codec_name", "")).lower() == exp.audio_codec.lower()
            if not checks["audio_codec"]:
                mismatches.append(f"audio_codec expected={exp.audio_codec} actual={audio.get('codec_name')}")
            if exp.audio_sample_rate is not None:
                checks["audio_sample_rate"] = int(audio.get("sample_rate", 0)) == exp.audio_sample_rate
                if not checks["audio_sample_rate"]:
                    mismatches.append(
                        f"audio_sample_rate expected={exp.audio_sample_rate} actual={audio.get('sample_rate')}"
                    )
            if exp.audio_channels is not None:
                checks["audio_channels"] = int(audio.get("channels", 0)) == exp.audio_channels
                if not checks["audio_channels"]:
                    mismatches.append(
                        f"audio_channels expected={exp.audio_channels} actual={audio.get('channels')}"
                    )

    return ValidationResult(
        passed=all(checks.values()),
        checks=checks,
        mismatches=mismatches,
        details={
            "file_name": path.name,
            "size_bytes": path.stat().st_size,
            "format_name": fmt_name,
            "duration_seconds": round(actual_duration, 4),
            "video_codec": (video or {}).get("codec_name"),
            "resolution": [int((video or {}).get("width", 0)), int((video or {}).get("height", 0))],
            "r_frame_rate": (video or {}).get("r_frame_rate"),
            "audio_codec": (probe.get("audio") or {}).get("codec_name"),
            "audio_sample_rate": (probe.get("audio") or {}).get("sample_rate"),
            "audio_channels": (probe.get("audio") or {}).get("channels"),
        },
    )


class BlenderVSEAdapter:
    """Reusable Blender VSE implementation of `VideoEditorAdapter`."""

    editor_id = "blender-vse"

    def __init__(self, executable: str | Path | None = None, *, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> None:
        self.executable = executable
        self.timeout_seconds = timeout_seconds

    def check_availability(self) -> dict[str, Any]:
        return detect_blender_info(self.executable)

    def inspect_project(self, project_path: str | Path) -> dict[str, Any]:
        return inspect_blend_project(
            project_path,
            blender_executable=discover_blender(self.executable),
            timeout_seconds=self.timeout_seconds,
        )

    def create_project(
        self,
        project_path: str | Path,
        spec: ProjectSpec | None = None,
    ) -> dict[str, Any]:
        project_spec = spec or ProjectSpec()
        try:
            project_spec.validate()
        except ValueError as exc:
            return {"status": "failed", "reason": "invalid_project_spec", "error": str(exc)}
        dest = Path(project_path).expanduser()
        if dest.is_symlink():
            return {"status": "blocked", "reason": "symlink_project_not_allowed"}
        if dest.suffix.lower() != ".blend":
            return {"status": "failed", "reason": "expected_blend_suffix"}
        dest = dest.resolve()
        if dest.exists() and not project_spec.overwrite:
            return {"status": "blocked", "reason": "project_already_exists", "project_path": str(dest)}
        plan = {
            "mode": "new",
            "project_spec": project_spec.__dict__,
            "operations": [],
            "save_path": str(dest),
        }
        res = _execute_blender_plan(
            plan, blender_executable=self.executable, timeout_seconds=self.timeout_seconds
        )
        res["project_name"] = dest.name
        return res

    def run_plan(
        self,
        project_path: str | Path,
        operations: list[dict[str, Any]],
        *,
        spec: ProjectSpec | None = None,
        open_existing: bool = False,
        render_path: str | Path | None = None,
        render_timeout_seconds: int = DEFAULT_RENDER_TIMEOUT_SECONDS,
        verify_reopen_after_save: bool = True,
        expectation: MediaExpectation | None = None,
    ) -> dict[str, Any]:
        project_spec = spec or ProjectSpec()
        if not open_existing:
            try:
                project_spec.validate()
            except ValueError as exc:
                return {"status": "failed", "reason": "invalid_project_spec", "error": str(exc)}
        dest = Path(project_path).expanduser()
        if dest.is_symlink():
            return {"status": "blocked", "reason": "symlink_project_not_allowed"}
        if dest.suffix.lower() != ".blend":
            return {"status": "failed", "reason": "expected_blend_suffix"}
        dest = dest.resolve()
        if open_existing and not dest.is_file():
            return {"status": "blocked", "reason": "project_file_not_found"}
        if not open_existing and dest.exists() and not project_spec.overwrite:
            return {"status": "blocked", "reason": "project_already_exists"}

        plan: dict[str, Any] = {
            "mode": "open_existing" if open_existing else "new",
            "project_path": str(dest),
            "project_spec": project_spec.__dict__,
            "operations": list(operations),
            "save_path": str(dest),
        }
        if render_path is not None:
            plan["render_path"] = str(Path(render_path).expanduser().resolve())
        timeout = render_timeout_seconds if render_path is not None else self.timeout_seconds
        edit_res = _execute_blender_plan(
            plan, blender_executable=self.executable, timeout_seconds=timeout
        )
        if edit_res.get("status") not in {"succeeded", "partial"}:
            return edit_res

        output: dict[str, Any] = {
            "schema_version": "1.0.0",
            "editor_id": self.editor_id,
            "blender_version": edit_res.get("blender_version"),
            "api_profile": edit_res.get("api_profile"),
            "project_name": dest.name,
            "edit_result": edit_res,
            "status": edit_res["status"],
        }

        if verify_reopen_after_save:
            expected_manifest = {
                "scene_count": edit_res.get("scene_count"),
                "snapshot": {
                    **edit_res.get("snapshot", {}),
                    "require_keyframes": bool(edit_res.get("snapshot", {}).get("keyframes")),
                },
            }
            reopen = self.verify_reopen(dest, expected_manifest)
            output["reopen_verification"] = reopen
            if not reopen.get("passed"):
                output["status"] = "failed"

        if render_path is not None:
            media_val = validate_exported_media(render_path, expectation)
            output["export_validation"] = media_val.to_dict()
            if not media_val.passed:
                output["status"] = "failed"

        return output

    def verify_reopen(
        self,
        project_path: str | Path,
        expected: dict[str, Any],
    ) -> dict[str, Any]:
        """Reopen project in a brand-new Blender process (`--disable-autoexec`) and verify state."""
        dest = Path(project_path).expanduser()
        if dest.is_symlink():
            return {"status": "blocked", "passed": False, "reason": "symlink_project_not_allowed"}
        if not dest.resolve().is_file():
            return {"status": "blocked", "passed": False, "reason": "project_file_not_found"}

        # First reuse the existing read-only inspector contract.
        ro_inspect = self.inspect_project(dest)
        if ro_inspect.get("status") != "succeeded":
            return {"status": "failed", "passed": False, "reason": "read_only_inspect_failed", "inspect": ro_inspect}

        # Fresh Blender process to also confirm text, modifiers, transforms and keyframes.
        fresh = _execute_blender_plan(
            {"mode": "open_existing", "project_path": str(dest.resolve()), "operations": []},
            blender_executable=self.executable,
            timeout_seconds=self.timeout_seconds,
            disable_autoexec=True,
        )
        if fresh.get("status") != "succeeded":
            return {"status": "failed", "passed": False, "reason": "fresh_reopen_failed", "reopen": fresh}

        validation = validate_reopen_snapshot(expected, fresh)
        return {
            "status": "succeeded" if validation.passed else "failed",
            "passed": validation.passed,
            "checks": validation.checks,
            "mismatches": validation.mismatches,
            "details": validation.details,
            "read_only_inspect_strip_count": ro_inspect.get("strip_count"),
        }

    def render_and_validate(
        self,
        project_path: str | Path,
        output_path: str | Path,
        *,
        expectation: MediaExpectation | None = None,
        timeout_seconds: int = DEFAULT_RENDER_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        dest = Path(project_path).expanduser()
        if dest.is_symlink():
            return {"status": "blocked", "reason": "symlink_project_not_allowed"}
        if not dest.resolve().is_file():
            return {"status": "blocked", "reason": "project_file_not_found"}
        out = Path(output_path).expanduser().resolve()
        plan = {
            "mode": "open_existing",
            "project_path": str(dest.resolve()),
            "operations": [],
            "render_path": str(out),
        }
        render_res = _execute_blender_plan(
            plan, blender_executable=self.executable, timeout_seconds=timeout_seconds
        )
        if render_res.get("status") not in {"succeeded", "partial"}:
            return render_res
        val = validate_exported_media(out, expectation)
        return {
            "status": "succeeded" if val.passed else "failed",
            "blender_version": render_res.get("blender_version"),
            "duration_seconds": render_res.get("duration_seconds"),
            "export_validation": val.to_dict(),
        }

    def run_synthetic_e2e(
        self,
        workspace: str | Path,
        *,
        spec: ProjectSpec | None = None,
        render_timeout_seconds: int = DEFAULT_RENDER_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        """Run full synthetic workflow: fixtures -> create -> edit -> save/reopen -> render -> FFprobe."""
        root = Path(workspace).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        fixtures = generate_synthetic_fixtures(root)
        if fixtures.get("status") != "succeeded":
            return {"status": "failed", "reason": "fixture_generation_failed", "fixtures": fixtures}

        fx_dir = root / "fixtures"
        video = fx_dir / "reverselens-test-video.mp4"
        audio = fx_dir / "reverselens-test-audio.wav"
        image = fx_dir / "reverselens-test-image.png"
        srt = fx_dir / "reverselens-test-subtitles.srt"

        project_spec = spec or ProjectSpec(width=1280, height=720, fps=30, frame_start=1, frame_end=120, overwrite=True)
        project_path = root / "reverselens-vse-e2e.blend"
        export_path = root / "reverselens-vse-e2e.mp4"

        caption_ops = srt_to_text_operations(srt, fps=project_spec.fps, channel=5, base_frame=1)
        operations: list[dict[str, Any]] = [
            {"op": "import_video", "name": "clip_a", "filepath": str(video), "channel": 2, "frame_start": 1},
            {"op": "import_audio", "name": "audio_bed", "filepath": str(audio), "channel": 1, "frame_start": 1},
            {"op": "import_image", "name": "card_overlay", "filepath": str(image), "channel": 3, "frame_start": 1, "duration": 45, "blend_type": "ALPHA_OVER"},
            {"op": "split_strip", "name": "clip_a", "frame": 61, "tail_name": "clip_a_tail"},
            {"op": "trim_strip", "name": "clip_a_tail", "frame_end": 120},
            {"op": "move_strip", "name": "clip_a_tail", "channel": 3},
            {"op": "set_transform", "name": "card_overlay", "offset_x": 0.0, "offset_y": 0.0, "scale_x": 0.9, "scale_y": 0.9},
            {"op": "add_modifier", "name": "clip_a", "modifier_type": "BRIGHT_CONTRAST", "bright": 5.0, "contrast": 3.0},
            {"op": "add_modifier", "name": "clip_a_tail", "modifier_type": "COLOR_BALANCE", "gain": [1.05, 1.0, 0.95]},
            {"op": "add_transition", "name": "cross_ab", "transition_type": "CROSS", "strip_a": "clip_a", "strip_b": "clip_a_tail", "channel": 4},
            {"op": "add_text", "name": "title_main", "text": "ReverseLens Blender VSE", "channel": 6, "frame_start": 5, "duration": 50, "font_size": 44, "location": [0.5, 0.85]},
            *caption_ops,
            {"op": "keyframe", "name": "card_overlay", "property": "opacity", "points": [[1, 0.0], [20, 0.6], [45, 0.0]]},
            {"op": "keyframe", "name": "audio_bed", "property": "volume", "points": [[1, 0.8], [120, 0.0]]},
            {"op": "keyframe", "name": "card_overlay", "property": "position", "points": [[1, [0.0, 0.0]], [45, [40.0, 0.0]]]},
            {"op": "keyframe", "name": "card_overlay", "property": "scale", "points": [[1, [0.9, 0.9]], [45, [1.0, 1.0]]]},
            {"op": "set_frame_range", "frame_start": 1, "frame_end": 120},
        ]
        expectation = MediaExpectation(
            container="mp4",
            video_codec="h264",
            audio_codec="aac",
            width=project_spec.width,
            height=project_spec.height,
            fps=float(project_spec.fps),
            duration_seconds=(project_spec.frame_end - project_spec.frame_start + 1) / float(project_spec.fps),
            duration_tolerance_seconds=0.35,
            audio_sample_rate=project_spec.sample_rate,
            audio_channels=project_spec.channels,
        )
        result = self.run_plan(
            project_path,
            operations,
            spec=project_spec,
            open_existing=False,
            render_path=export_path,
            render_timeout_seconds=render_timeout_seconds,
            verify_reopen_after_save=True,
            expectation=expectation,
        )
        result["fixture_count"] = len(fixtures.get("fixtures", []))
        result["srt_captions_imported"] = len(caption_ops)
        return result
