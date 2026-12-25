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
    assert command[post_script + 2:post_script + 6] == ["1234", "5678", "321", "16000"]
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
