"""Phase 14 tests: engine readiness checks, non-interactive stdin, and bytecode quality."""
from __future__ import annotations

import struct
import subprocess
from pathlib import Path

import pytest

from reverselens_desktop import source_recovery, source_recovery_addons


def test_detect_pyc_version_maps_official_cpython_magics(tmp_path: Path) -> None:
    expected = {
        3413: "3.8",
        3425: "3.9",
        3439: "3.10",
        3495: "3.11",
        3531: "3.12",
        3571: "3.13",
        3627: "3.14",
    }
    for magic, version in expected.items():
        pyc = tmp_path / f"mod_{magic}.pyc"
        pyc.write_bytes(struct.pack("<H", magic) + b"\x0d\x0a" + b"\x00" * 12)
        meta = source_recovery.detect_pyc_version(pyc)
        assert meta["pyc_magic"] == magic
        assert meta["bytecode_version"] == version

    tiny = tmp_path / "tiny.pyc"
    tiny.write_bytes(b"\x00")
    assert source_recovery.detect_pyc_version(tiny)["bytecode_version"] == "truncated"

    unknown = tmp_path / "unknown.pyc"
    unknown.write_bytes(struct.pack("<H", 9999) + b"\x0d\x0a")
    assert source_recovery.detect_pyc_version(unknown)["bytecode_version"] == "unknown-9999"


def test_check_python_syntax_distinguishes_valid_invalid_and_empty() -> None:
    ok, err = source_recovery.check_python_syntax("def f(x):\n    return x + 1\n")
    assert ok is True
    assert err is None

    ok_bad, err_bad = source_recovery.check_python_syntax("def f(x):\n    return (\n")
    assert ok_bad is False
    assert err_bad is not None and err_bad.startswith("SyntaxError")

    ok_empty, err_empty = source_recovery.check_python_syntax("   \n\t ")
    assert ok_empty is False
    assert err_empty == "empty_output"


def test_parse_java_major_handles_java_8_and_modern_versions() -> None:
    assert source_recovery.parse_java_major('java version "1.8.0_501"') == 8
    assert source_recovery.parse_java_major('openjdk version "17.0.14" 2026-01-21') == 17
    assert source_recovery.parse_java_major('openjdk version "21.0.13.1" 2026-11-17 LTS') == 21
    assert source_recovery.parse_java_major('openjdk version "25.0.5.1" 2026-10-20 LTS') == 25
    assert source_recovery.parse_java_major("no version here") is None


def test_ghidra_java_compatibility_gates_ghidra_12_on_jdk_25(tmp_path: Path) -> None:
    gh = tmp_path / "ghidra_12.2"
    (gh / "Ghidra").mkdir(parents=True)
    (gh / "Ghidra" / "application.properties").write_text(
        "application.name=Ghidra\napplication.version=12.2\n",
        encoding="utf-8",
    )
    version = source_recovery.detect_ghidra_version(gh)
    assert version == "12.2"

    ok_8, reason_8 = source_recovery.check_ghidra_java_compatibility(version, 8)
    assert ok_8 is False
    assert "jdk_25_plus" in (reason_8 or "")

    ok_21, reason_21 = source_recovery.check_ghidra_java_compatibility(version, 21)
    assert ok_21 is False
    assert "found JDK 21" in (reason_21 or "")

    ok_none, reason_none = source_recovery.check_ghidra_java_compatibility(version, None)
    assert ok_none is False
    assert "found none" in (reason_none or "")

    ok_25, reason_25 = source_recovery.check_ghidra_java_compatibility(version, 25)
    assert ok_25 is True
    assert reason_25 is None

    ok_11, reason_11 = source_recovery.check_ghidra_java_compatibility("11.3.1", 21)
    assert ok_11 is True
    assert reason_11 is None


def test_detect_rz_ghidra_distinguishes_missing_and_present(monkeypatch) -> None:
    class FakeProc:
        def __init__(self, rc: int, out: str, err: str) -> None:
            self.returncode = rc
            self.stdout = out
            self.stderr = err

    monkeypatch.setattr(
        subprocess, "run",
        lambda *a, **kw: FakeProc(0, "", "ERROR: core: Error while executing command: pdg?\n"),
    )
    assert source_recovery.detect_rz_ghidra("rizin") is False

    monkeypatch.setattr(
        subprocess, "run",
        lambda *a, **kw: FakeProc(0, "Usage: pdg[?]  # Decompile current function with ghidra\n", ""),
    )
    assert source_recovery.detect_rz_ghidra("rizin") is True


def test_run_helpers_disable_interactive_stdin(monkeypatch) -> None:
    captured: list[object] = []

    class FakeProc:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(*args, **kwargs):
        captured.append(kwargs.get("stdin"))
        return FakeProc()

    monkeypatch.setattr(source_recovery.subprocess, "run", fake_run)
    monkeypatch.setattr(source_recovery_addons.subprocess, "run", fake_run)

    source_recovery._run(["echo", "hi"])
    source_recovery_addons._run(["echo", "hi"])

    assert captured == [subprocess.DEVNULL, subprocess.DEVNULL]


def test_check_source_engines_flags_ghidra_jdk_mismatch_and_rizin_plugin(monkeypatch, tmp_path: Path) -> None:
    gh = tmp_path / "ghidra"
    (gh / "support").mkdir(parents=True)
    (gh / "support" / "analyzeHeadless").write_text("#!/bin/sh\n", encoding="utf-8")
    (gh / "support" / "analyzeHeadless.bat").write_text("@echo off\n", encoding="utf-8")
    (gh / "Ghidra").mkdir(parents=True)
    (gh / "Ghidra" / "application.properties").write_text("application.version=12.2\n", encoding="utf-8")

    monkeypatch.setenv("GHIDRA_HOME", str(gh))
    monkeypatch.setattr(source_recovery, "detect_java_major", lambda: 21)
    monkeypatch.setattr(source_recovery, "detect_dotnet_sdks", lambda: ["8.0.428"])
    monkeypatch.setattr(source_recovery, "detect_rz_ghidra", lambda _cmd: False)
    monkeypatch.setattr(
        source_recovery.shutil, "which",
        lambda cmd: f"/fake/{cmd}" if cmd in {"rizin", "analyzeHeadless"} else None,
    )

    report = source_recovery.check_source_engines()
    assert report["runtime"] == {"java_major": 21, "dotnet_sdks": ["8.0.428"]}
    by_id = {row["engine_id"]: row for row in report["engines"]}
    assert by_id["ghidra"]["ready"] is False
    assert by_id["ghidra"]["tool_version"] == "12.2"
    assert any("jdk_25_plus" in p for p in by_id["ghidra"]["missing_prerequisites"])
    assert by_id["rizin"]["ready"] is True
    assert by_id["rizin"]["rz_ghidra_available"] is False
    assert any("rz-ghidra" in note for note in by_id["rizin"]["notes"])

    monkeypatch.setattr(source_recovery, "detect_java_major", lambda: 25)
    report_25 = source_recovery.check_source_engines()
    by_id_25 = {row["engine_id"]: row for row in report_25["engines"]}
    assert by_id_25["ghidra"]["ready"] is True
    assert by_id_25["ghidra"]["missing_prerequisites"] == []


def test_pycdc_and_pylingual_rows_record_magic_and_syntax_validity(monkeypatch, tmp_path: Path) -> None:
    good = tmp_path / "good.pyc"
    bad = tmp_path / "bad.pyc"
    good.write_bytes(struct.pack("<H", 3413) + b"\x0d\x0a" + b"\x00" * 12)
    bad.write_bytes(struct.pack("<H", 3413) + b"\x0d\x0a" + b"\x00" * 12)

    def fake_sr_run(cmd, timeout=300):
        code = "x = 1\n" if "good" in cmd[1] else "def broken(\n"
        return {"code": 0, "stdout": code, "stderr": "", "duration_seconds": 0.01}

    def fake_addon_run(cmd, *, timeout=300, cwd=None):
        out_dir = Path(cmd[3])
        out_dir.mkdir(parents=True, exist_ok=True)
        code = "y = 2\n" if "good" in cmd[4] else "if :\n"
        (out_dir / "out.py").write_text(code, encoding="utf-8")
        return {"return_code": 0, "stdout": "", "stderr": "", "duration_seconds": 0.01}

    monkeypatch.setattr(source_recovery, "_run", fake_sr_run)
    monkeypatch.setattr(source_recovery_addons, "_run", fake_addon_run)
    monkeypatch.setattr(
        source_recovery_addons, "run_additional_engines",
        lambda *a, **kw: {},
    )
    dec = source_recovery._decompile(
        [good, bad], tmp_path / "dec",
        {"pycdc": "fake-pycdc"},
        native=False,
    )
    assert dec["pycdc"]["syntax_valid_count"] == 1
    assert dec["pycdc"]["results"][0]["pyc_magic"] == 3413
    assert dec["pycdc"]["results"][0]["bytecode_version"] == "3.8"
    assert dec["pycdc"]["results"][0]["syntax_valid"] is True
    assert dec["pycdc"]["results"][1]["syntax_valid"] is False
    assert "SyntaxError" in (dec["pycdc"]["results"][1]["syntax_error"] or "")

    # Test PyLingual addon directly without monkeypatching run_additional_engines
    import importlib
    addons_mod = importlib.reload(source_recovery_addons)
    monkeypatch.setattr(addons_mod, "_run", fake_addon_run)
    res = addons_mod.run_additional_engines([good, bad], tmp_path / "add", {"pylingual": "fake-pylingual"})
    assert res["pylingual"]["syntax_valid_count"] == 1
    assert res["pylingual"]["results"][0]["pyc_magic"] == 3413
    assert res["pylingual"]["results"][0]["bytecode_version"] == "3.8"
    assert res["pylingual"]["results"][0]["syntax_valid"] is True
    assert res["pylingual"]["results"][1]["syntax_valid"] is False
