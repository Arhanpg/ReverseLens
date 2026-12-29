"""Deterministic unit tests and gated real-host integration test for Blender VSE."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from reverselens_desktop import blender_vse
from reverselens_desktop.cli import build_parser
from reverselens_desktop.editor_adapter import (
    MediaExpectation,
    ProjectSpec,
    VideoEditorAdapter,
)


def test_adapter_satisfies_shared_video_editor_protocol() -> None:
    adapter = blender_vse.BlenderVSEAdapter()
    assert isinstance(adapter, VideoEditorAdapter)
    assert adapter.editor_id == "blender-vse"


def test_parse_blender_version_and_api_profiles() -> None:
    assert blender_vse.parse_blender_version("Blender 5.3.0\n\tbuild hash: 02f0899d78e3") == (5, 3, 0)
    assert blender_vse.parse_blender_version("Blender 4.4.1") == (4, 4, 1)
    assert blender_vse.parse_blender_version("Blender 3.6") == (3, 6)
    assert blender_vse.parse_blender_version("not blender") is None
    assert blender_vse._api_profile_for_version((5, 3, 0)) == "blender_5_plus"
    assert blender_vse._api_profile_for_version((4, 4, 1)) == "blender_4_4_strips"
    assert blender_vse._api_profile_for_version((3, 6, 0)) == "blender_legacy_sequences"


def test_discover_and_missing_executable(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv(blender_vse.BLENDER_ENV_VAR, raising=False)
    monkeypatch.setattr(blender_vse.shutil, "which", lambda _name: None)
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "no-program-files"))
    assert blender_vse.discover_blender() is None
    info = blender_vse.detect_blender_info()
    assert info["status"] == "unavailable"
    assert info["reason"] == "blender_executable_not_found"

    fake_exe = tmp_path / "blender.exe"
    fake_exe.write_bytes(b"MZ")
    monkeypatch.setenv(blender_vse.BLENDER_ENV_VAR, str(fake_exe))
    assert blender_vse.discover_blender() == str(fake_exe.resolve())


def test_unsupported_blender_version_is_reported(monkeypatch, tmp_path: Path) -> None:
    fake_exe = tmp_path / "blender.exe"
    fake_exe.write_bytes(b"MZ")

    class FakeProc:
        returncode = 0
        stdout = "Blender 2.93.0\n\tbuild hash: deadbeef\n"
        stderr = ""

    monkeypatch.setattr(blender_vse.subprocess, "run", lambda *a, **kw: FakeProc())
    info = blender_vse.detect_blender_info(fake_exe)
    assert info["status"] == "unsupported_version"
    assert info["compatible"] is False
    assert info["version"] == "2.93.0"
    assert info["capabilities"]["create_project"] is False


def test_project_spec_validation_and_overwrite_guard(tmp_path: Path) -> None:
    adapter = blender_vse.BlenderVSEAdapter()
    bad_spec = ProjectSpec(width=4, height=4)
    res = adapter.create_project(tmp_path / "bad.blend", bad_spec)
    assert res["status"] == "failed"
    assert res["reason"] == "invalid_project_spec"

    non_blend = adapter.create_project(tmp_path / "wrong.osp")
    assert non_blend["status"] == "failed"
    assert non_blend["reason"] == "expected_blend_suffix"

    existing = tmp_path / "existing.blend"
    existing.write_bytes(b"BLENDER")
    blocked = adapter.create_project(existing, ProjectSpec(overwrite=False))
    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "project_already_exists"


def test_srt_to_text_operations_parses_cues_deterministically(tmp_path: Path) -> None:
    srt = tmp_path / "sample.srt"
    srt.write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nFirst line\n\n"
        "2\n00:00:02,500 --> 00:00:04,500\nSecond\nline\n",
        encoding="utf-8",
    )
    ops = blender_vse.srt_to_text_operations(srt, fps=30, channel=5, base_frame=1)
    assert len(ops) == 2
    assert ops[0]["op"] == "add_text"
    assert ops[0]["frame_start"] == 1
    assert ops[0]["duration"] == 60
    assert ops[0]["text"] == "First line"
    assert ops[1]["frame_start"] == 76
    assert ops[1]["text"] == "Second line"


def test_execute_plan_handles_timeout_and_malformed_json(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        blender_vse, "detect_blender_info",
        lambda _exe=None: {"status": "succeeded", "executable": "fake-blender", "api_profile": "blender_5_plus"},
    )

    def raise_timeout(*a, **kw):
        raise subprocess.TimeoutExpired(cmd="fake-blender", timeout=5)

    monkeypatch.setattr(blender_vse.subprocess, "run", raise_timeout)
    t_res = blender_vse._execute_blender_plan({"mode": "new", "operations": []}, timeout_seconds=5)
    assert t_res["status"] == "timeout"

    def write_bad_json(cmd, **kw):
        out_path = Path(cmd[-1])
        out_path.write_text("{not valid json", encoding="utf-8")

        class FakeProc:
            returncode = 0
            stdout = ""
            stderr = ""
        return FakeProc()

    monkeypatch.setattr(blender_vse.subprocess, "run", write_bad_json)
    bad_res = blender_vse._execute_blender_plan({"mode": "new", "operations": []}, timeout_seconds=10)
    assert bad_res["status"] == "failed"
    assert bad_res["reason"] == "blender_result_invalid_json"

    def nonzero_exit(*a, **kw):
        class FakeProc:
            returncode = 1
            stdout = ""
            stderr = "boom"
        return FakeProc()

    monkeypatch.setattr(blender_vse.subprocess, "run", nonzero_exit)
    fail_res = blender_vse._execute_blender_plan({"mode": "new", "operations": []}, timeout_seconds=10)
    assert fail_res["status"] == "failed"
    assert fail_res["reason"] == "blender_execution_failed"


def test_execute_plan_passes_disable_autoexec_and_devnull_stdin(monkeypatch) -> None:
    seen: dict[str, object] = {}
    monkeypatch.setattr(
        blender_vse, "detect_blender_info",
        lambda _exe=None: {"status": "succeeded", "executable": "fake-blender", "api_profile": "blender_5_plus"},
    )

    def fake_run(cmd, **kw):
        seen["cmd"] = list(cmd)
        seen["stdin"] = kw.get("stdin")
        Path(cmd[-1]).write_text(json.dumps({
            "schema_version": "1.0.0",
            "status": "succeeded",
            "blender_version": "5.3.0",
            "scene_count": 1,
            "snapshot": {"strip_count": 0, "strips": [], "keyframes": []},
        }), encoding="utf-8")

        class FakeProc:
            returncode = 0
            stdout = ""
            stderr = ""
        return FakeProc()

    monkeypatch.setattr(blender_vse.subprocess, "run", fake_run)
    res = blender_vse._execute_blender_plan({"mode": "open_existing", "project_path": "x.blend", "operations": []})
    assert res["status"] == "succeeded"
    assert "--disable-autoexec" in seen["cmd"]
    assert seen["stdin"] == subprocess.DEVNULL


def test_validate_reopen_snapshot_detects_matches_and_mismatches() -> None:
    expected = {
        "scene_count": 1,
        "snapshot": {
            "strip_count": 2,
            "require_keyframes": True,
            "strips": [
                {"name": "clip_a", "type": "MOVIE", "channel": 2, "frame_start": 1, "frame_end": 61, "modifiers": ["BRIGHT_CONTRAST"]},
                {"name": "title", "type": "TEXT", "channel": 4, "text": "Hello"},
            ],
        },
    }
    good = {
        "scene_count": 1,
        "snapshot": {
            "strip_count": 2,
            "keyframes": [{"data_path": "blend_alpha", "keyframe_count": 2}],
            "strips": [
                {"name": "clip_a", "type": "MOVIE", "channel": 2, "frame_start": 1, "frame_end": 61, "modifiers": ["BRIGHT_CONTRAST"]},
                {"name": "title", "type": "TEXT", "channel": 4, "text": "Hello"},
            ],
        },
    }
    ok_res = blender_vse.validate_reopen_snapshot(expected, good)
    assert ok_res.passed is True
    assert ok_res.mismatches == []

    bad = {"scene_count": 1, "snapshot": {"strip_count": 1, "keyframes": [], "strips": []}}
    bad_res = blender_vse.validate_reopen_snapshot(expected, bad)
    assert bad_res.passed is False
    assert any("strip_count" in m for m in bad_res.mismatches)
    assert any("missing strip" in m for m in bad_res.mismatches)
    assert any("keyframes" in m for m in bad_res.mismatches)


def test_validate_exported_media_checks_ffprobe_fields(monkeypatch, tmp_path: Path) -> None:
    missing = blender_vse.validate_exported_media(tmp_path / "missing.mp4")
    assert missing.passed is False
    assert missing.checks["file_nonempty"] is False

    mp4 = tmp_path / "out.mp4"
    mp4.write_bytes(b"0" * 1024)
    monkeypatch.setattr(blender_vse, "probe_media", lambda _p: {
        "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "duration": "4.02"},
        "video": {"codec_name": "h264", "width": 1280, "height": 720, "r_frame_rate": "30/1"},
        "audio": {"codec_name": "aac", "sample_rate": "48000", "channels": 2},
    })
    exp = MediaExpectation(duration_seconds=4.0, width=1280, height=720, fps=30.0)
    assert blender_vse.validate_exported_media(mp4, exp).passed is True

    bad_exp = MediaExpectation(duration_seconds=10.0, width=1920, height=1080, fps=60.0)
    bad_val = blender_vse.validate_exported_media(mp4, bad_exp)
    assert bad_val.passed is False
    assert bad_val.checks["duration"] is False
    assert bad_val.checks["resolution"] is False
    assert bad_val.checks["fps"] is False


def test_cli_exposes_all_blender_commands() -> None:
    parser = build_parser()
    assert parser.parse_args(["blender-check"]).command == "blender-check"
    assert parser.parse_args(["blender-inspect", "--project", "demo.blend"]).command == "blender-inspect"
    assert parser.parse_args(["blender-create", "--project", "demo.blend"]).command == "blender-create"
    assert parser.parse_args(["blender-run", "--project", "demo.blend", "--plan", "p.json"]).command == "blender-run"
    assert parser.parse_args(["blender-render", "--project", "demo.blend", "--output", "o.mp4"]).command == "blender-render"
    assert parser.parse_args(["blender-e2e", "--workspace", "ws"]).command == "blender-e2e"


@pytest.mark.skipif(
    not os.getenv(blender_vse.BLENDER_ENV_VAR),
    reason="Set REVERSELENS_BLENDER_EXECUTABLE to run live Blender VSE integration test.",
)
def test_real_blender_vse_end_to_end_pipeline(tmp_path: Path) -> None:
    exe = os.environ[blender_vse.BLENDER_ENV_VAR]
    adapter = blender_vse.BlenderVSEAdapter(exe)
    info = adapter.check_availability()
    assert info["status"] == "succeeded"
    assert info["compatible"] is True

    res = adapter.run_synthetic_e2e(tmp_path / "e2e")
    assert res["status"] == "succeeded", json.dumps(res, indent=2)[:2000]
    assert res["edit_result"]["saved"] is True
    assert res["edit_result"]["rendered"] is True
    assert res["reopen_verification"]["passed"] is True
    assert res["export_validation"]["passed"] is True
    assert res["srt_captions_imported"] == 2
    assert len(res["edit_result"]["snapshot"]["gaps"]) >= 1
    assert len(res["edit_result"]["snapshot"]["keyframes"]) >= 4

    # Confirm an unsupported modifier is reported explicitly instead of faked.
    unsup = adapter.run_plan(
        tmp_path / "unsup.blend",
        [{"op": "add_modifier", "name": "missing", "modifier_type": "NONEXISTENT_FX"}],
        spec=ProjectSpec(overwrite=True),
        verify_reopen_after_save=False,
    )
    assert unsup["status"] == "failed"
