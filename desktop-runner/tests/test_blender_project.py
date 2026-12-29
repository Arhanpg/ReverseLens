from __future__ import annotations

import json
import subprocess
from pathlib import Path

from reverselens_desktop import blender_project


def test_inspector_rejects_missing_and_wrong_format(tmp_path: Path) -> None:
    missing = blender_project.inspect_blend_project(tmp_path / "missing.blend")
    assert missing["status"] == "blocked"
    assert missing["reason"] == "project_file_not_found"

    wrong = tmp_path / "timeline.mlt"
    wrong.write_text("<mlt/>", encoding="utf-8")
    result = blender_project.inspect_blend_project(wrong)
    assert result["status"] == "not_applicable"
    assert result["reason"] == "expected_blend_project"


def test_inspector_reports_blender_unavailable(tmp_path: Path, monkeypatch) -> None:
    project = tmp_path / "sample.blend"
    project.write_bytes(b"BLENDER")
    monkeypatch.setattr(blender_project.shutil, "which", lambda _name: None)
    result = blender_project.inspect_blend_project(project)
    assert result["status"] == "unavailable"
    assert result["read_only"] is True


def test_inspector_invokes_blender_without_autoexec_and_parses_json(tmp_path: Path, monkeypatch) -> None:
    project = tmp_path / "sample.blend"
    project.write_bytes(b"BLENDER")
    fake_executable = tmp_path / "blender.exe"
    fake_executable.write_bytes(b"fake")

    def fake_run(command, **kwargs):
        assert "--background" in command
        assert "--disable-autoexec" in command
        assert str(project.resolve()) in command
        assert kwargs["shell"] is False
        report_path = Path(command[command.index("--") + 1])
        report_path.write_text(json.dumps({
            "schema_version": "1.0.0",
            "tool": "Blender",
            "blender_version": "5.3.0",
            "project_name": "sample.blend",
            "read_only": True,
            "scene_count": 1,
            "strip_count": 2,
            "strip_type_counts": {"MOVIE": 1, "SOUND": 1},
            "scenes": [],
        }), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, stdout="Blender 5.3.0", stderr="")

    monkeypatch.setattr(blender_project.subprocess, "run", fake_run)
    result = blender_project.inspect_blend_project(project, blender_executable=fake_executable)
    assert result["status"] == "succeeded"
    assert result["blender_version"] == "5.3.0"
    assert result["strip_count"] == 2
    assert result["read_only"] is True


def test_inspector_handles_timeout(tmp_path: Path, monkeypatch) -> None:
    project = tmp_path / "sample.blend"
    project.write_bytes(b"BLENDER")
    monkeypatch.setattr(blender_project.shutil, "which", lambda _name: "blender")

    def timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("blender", 5)

    monkeypatch.setattr(blender_project.subprocess, "run", timeout)
    result = blender_project.inspect_blend_project(project, timeout_seconds=5)
    assert result["status"] == "timeout"
    assert result["read_only"] is True


def test_inspector_rejects_symlink_project(tmp_path: Path) -> None:
    original = tmp_path / "original.blend"
    original.write_bytes(b"BLENDER")
    alias = tmp_path / "alias.blend"
    try:
        alias.symlink_to(original)
    except (OSError, NotImplementedError):
        return
    result = blender_project.inspect_blend_project(alias)
    assert result["status"] == "blocked"
    assert result["reason"] == "symlink_project_not_allowed"
