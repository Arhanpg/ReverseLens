import zipfile
from pathlib import Path

import pytest

from reverselens_worker.android_runtime import classify_android_apk
from reverselens_worker.normalizer import _observation_limit_from_env
from reverselens_worker.specialist_adapters import specialist_commands


def _make_native_apk(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("classes.dex", b"dex\n035\0")
        archive.writestr("lib/arm64-v8a/libgame.so", b"\x7fELFsample-native")


def test_observation_limit_is_configurable_and_bounded(monkeypatch):
    monkeypatch.setenv("REVERSE_LENS_MAX_OBSERVATIONS", "500000")
    assert _observation_limit_from_env() == 500000
    monkeypatch.setenv("REVERSE_LENS_MAX_OBSERVATIONS", "999")
    with pytest.raises(ValueError, match="between 1000"):
        _observation_limit_from_env()
    monkeypatch.setenv("REVERSE_LENS_MAX_OBSERVATIONS", "not-a-number")
    with pytest.raises(ValueError, match="must be an integer"):
        _observation_limit_from_env()


def test_ghidra_export_budgets_are_passed_to_postscript(tmp_path, monkeypatch):
    apk = tmp_path / "native.apk"
    _make_native_apk(apk)
    ghidra_home = tmp_path / "ghidra"
    analyze = ghidra_home / "support" / "analyzeHeadless"
    analyze.parent.mkdir(parents=True)
    analyze.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    analyze.chmod(0o755)
    monkeypatch.setenv("GHIDRA_HOME", str(ghidra_home))
    monkeypatch.setenv("REVERSE_LENS_GHIDRA_MAX_FUNCTIONS", "1234")
    monkeypatch.setenv("REVERSE_LENS_GHIDRA_MAX_CALL_EDGES", "5678")
    monkeypatch.setenv("REVERSE_LENS_GHIDRA_DECOMPILE_FUNCTIONS", "321")
    monkeypatch.setenv("REVERSE_LENS_GHIDRA_MAX_PSEUDOCODE_CHARS", "16000")
    profile = classify_android_apk(apk)
    commands = specialist_commands("ghidra", apk, tmp_path / "raw", profile)
    command = commands[0]
    post_script = command.index("-postScript")
    assert command[post_script + 3:post_script + 7] == ["1234", "5678", "321", "16000"]
    assert "-analysisTimeoutPerFile" in command
    assert "-max-cpu" in command


def test_ghidra_export_budget_rejects_unbounded_values(tmp_path, monkeypatch):
    apk = tmp_path / "native.apk"
    _make_native_apk(apk)
    ghidra_home = tmp_path / "ghidra"
    analyze = ghidra_home / "support" / "analyzeHeadless"
    analyze.parent.mkdir(parents=True)
    analyze.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    analyze.chmod(0o755)
    monkeypatch.setenv("GHIDRA_HOME", str(ghidra_home))
    monkeypatch.setenv("REVERSE_LENS_GHIDRA_MAX_FUNCTIONS", "999999999")
    profile = classify_android_apk(apk)
    with pytest.raises(ValueError, match="between 100"):
        specialist_commands("ghidra", apk, tmp_path / "raw", profile)


def test_resource_wrapper_accepts_deep_analysis_timeouts(tmp_path):
    import json
    import os
    import subprocess
    import sys

    if os.name != "posix":
        pytest.skip("resource_wrapper requires POSIX resource limits")
    wrapper = Path(__file__).resolve().parents[1] / "reverselens_worker" / "resource_wrapper.py"
    metrics = tmp_path / "metrics.json"
    proc = subprocess.run(
        [
            sys.executable, str(wrapper),
            "--metrics", str(metrics),
            "--timeout", "9000",
            "--cpu-seconds", "7200",
            "--", sys.executable, "-c", "print('ok')",
        ],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "ok" in proc.stdout
    data = json.loads(metrics.read_text(encoding="utf-8"))
    assert data["limits"]["wall_timeout_seconds"] == 9000
    assert data["limits"]["cpu_seconds"] == 7200
    assert data["limits"]["open_files"] >= 4096
    assert data["limits"]["processes"] >= 512


def test_blutter_command_preserves_venv_python_symlink(tmp_path, monkeypatch):
    import sys

    apk = tmp_path / "flutter.apk"
    with zipfile.ZipFile(apk, "w") as archive:
        archive.writestr("classes.dex", b"dex\n035\0")
        archive.writestr("lib/arm64-v8a/libapp.so", b"\x7fELFapp")
        archive.writestr("lib/arm64-v8a/libflutter.so", b"\x7fELFflutter")

    blutter_home = tmp_path / "blutter"
    (blutter_home / ".venv" / "bin").mkdir(parents=True)
    (blutter_home / "blutter.py").write_text("print('ok')\n", encoding="utf-8")
    venv_python = blutter_home / ".venv" / "bin" / "python"
    venv_python.symlink_to(sys.executable)

    monkeypatch.setenv("BLUTTER_HOME", str(blutter_home))
    monkeypatch.delenv("BLUTTER_PYTHON", raising=False)
    profile = classify_android_apk(apk)
    commands = specialist_commands("blutter", apk, tmp_path / "raw", profile)
    assert commands[0][0] == str(venv_python)
