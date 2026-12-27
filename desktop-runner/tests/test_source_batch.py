from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest

from reverselens_desktop import cli, source_batch, source_recovery, source_recovery_addons
from reverselens_desktop.registry import load_catalog


def test_native_binary_prioritization_prefers_primary_exe_over_uninstallers_and_dlls(tmp_path: Path) -> None:
    unins = tmp_path / "unins000.exe"
    dll = tmp_path / "aaa.dll"
    helper = tmp_path / "helper.exe"
    primary = tmp_path / "blender.exe"
    for p in (unins, dll, helper, primary):
        p.write_bytes(b"MZ" + b"\x00" * 30)

    ordered = source_recovery.prioritize_native_binaries([unins, dll, helper, primary], ["blender"], limit=3)
    assert ordered[0] == primary
    assert ordered[1] == helper
    assert ordered[2] == dll


def test_mach_o_and_extensionless_native_detection(tmp_path: Path) -> None:
    macho = tmp_path / "tool-macho"
    macho.write_bytes(bytes((0xCF, 0xFA, 0xED, 0xFE)) + b"\x00" * 28)
    elf = tmp_path / "tool-elf"
    elf.write_bytes(b"\x7fELF" + b"\x00" * 28)
    assert source_recovery._kind(macho) == "native-binary"
    assert source_recovery._kind(elf) == "native-binary"


def test_timeout_and_empty_output_do_not_report_success(monkeypatch, tmp_path: Path) -> None:
    apk = tmp_path / "sample.apk"
    apk.write_bytes(b"PK\x03\x04fake")
    pyc = tmp_path / "mod.pyc"
    pyc.write_bytes(b"\x00" * 16)

    def fake_run(cmd, timeout=300):
        if cmd[0] == "fake-jadx":
            return {"code": None, "status": "timed_out", "stdout": "", "stderr": "command_timeout", "duration_seconds": 1.5}
        if cmd[0] == "fake-pycdc":
            return {"code": 1, "stdout": "", "stderr": "bad magic", "duration_seconds": 0.2}
        return {"code": 0, "stdout": "", "stderr": "", "duration_seconds": 0.1}

    monkeypatch.setattr(source_recovery, "_run", fake_run)
    tools = {"jadx": "fake-jadx", "pycdc": "fake-pycdc"}
    res = source_recovery._decompile([apk, pyc], tmp_path / "dec", tools, native=False)
    assert res["jadx"]["status"] == "timed_out"
    assert res["pycdc"]["status"] == "failed"
    # Verify NO empty 0-byte .py file was created on failure
    assert list((tmp_path / "dec" / "pycdc").glob("*.py")) == []


def test_apk_dex_jar_class_dotnet_asar_routing(monkeypatch, tmp_path: Path) -> None:
    dex = tmp_path / "classes.dex"
    dex.write_bytes(b"dex\n035\x00")
    jar = tmp_path / "lib.jar"
    jar.write_bytes(b"PK\x03\x04")
    cls = tmp_path / "Main.class"
    cls.write_bytes(b"\xca\xfe\xba\xbe")
    asar = tmp_path / "app.asar"
    asar.write_bytes(b"\x04\x00\x00\x00")
    dotnet_dll = tmp_path / "Managed.dll"
    dotnet_dll.write_bytes(b"MZ" + b"\x00" * 64)

    # Mock pefile to mark Managed.dll as a CLR assembly
    fake_pefile = types.ModuleType("pefile")
    fake_pefile.DIRECTORY_ENTRY = {"IMAGE_DIRECTORY_ENTRY_COM_DESCRIPTOR": 14}

    class _FakePE:
        def __init__(self, path, fast_load=True):
            dirs = [types.SimpleNamespace(Size=0) for _ in range(16)]
            dirs[14].Size = 72
            self.OPTIONAL_HEADER = types.SimpleNamespace(DATA_DIRECTORY=dirs)

        def close(self):
            pass

    fake_pefile.PE = _FakePE
    monkeypatch.setitem(sys.modules, "pefile", fake_pefile)

    called = []

    def fake_run(cmd, timeout=300):
        called.append(cmd)
        if cmd[0] == "fake-ilspy":
            out_dir = Path(cmd[cmd.index("-o") + 1])
            (out_dir / "Managed.cs").write_text("class Managed {}", encoding="utf-8")
        elif cmd[0] == "fake-jadx":
            out_dir = Path(cmd[cmd.index("--output-dir") + 1])
            (out_dir / "C.java").write_text("class C {}", encoding="utf-8")
        elif cmd[0] == "fake-java" and "vineflower.jar" in cmd[2]:
            out_dir = Path(cmd[-1])
            (out_dir / "A.java").write_text("class A {}", encoding="utf-8")
        elif cmd[0] == "fake-java" and "cfr.jar" in cmd[2]:
            out_dir = Path(cmd[cmd.index("--outputdir") + 1])
            (out_dir / "B.java").write_text("class B {}", encoding="utf-8")
        elif cmd[0] == "fake-asar":
            out_dir = Path(cmd[-1])
            (out_dir / "index.js").write_text("console.log(1);", encoding="utf-8")
        return {"code": 0, "stdout": "ok", "stderr": "", "duration_seconds": 0.05}

    monkeypatch.setattr(source_recovery, "_run", fake_run)
    tools = {
        "ilspy": "fake-ilspy",
        "jadx": "fake-jadx",
        "java": "fake-java",
        "vineflower": "vineflower.jar",
        "cfr": "cfr.jar",
        "asar": "fake-asar",
    }
    res = source_recovery._decompile([dex, jar, cls, asar, dotnet_dll], tmp_path / "dec", tools, native=False)
    assert res["ilspy"]["status"] == "succeeded"
    assert res["jadx"]["status"] == "succeeded"
    assert res["vineflower"]["status"] == "succeeded"
    assert res["cfr"]["status"] == "succeeded"
    assert res["asar"]["status"] == "succeeded"


def test_pyinstaller_extraction_chains_to_python_decompilers(monkeypatch, tmp_path: Path) -> None:
    exe = tmp_path / "bundled.exe"
    exe.write_bytes(b"MZ" + b"\x00" * 64 + source_recovery_addons.PYINSTALLER_COOKIE)

    def fake_run(cmd, timeout=300, cwd=None):
        if cmd[0] == "fake-pyinst":
            staged = Path(cmd[1])
            extracted = staged.parent / f"{staged.name}_extracted"
            extracted.mkdir(parents=True, exist_ok=True)
            (extracted / "entry.pyc").write_bytes(b"\x00" * 16)
            return {"return_code": 0, "stdout": "ok", "stderr": "", "duration_seconds": 0.1}
        if cmd[0] == "fake-pycdc":
            return {"return_code": 0, "stdout": "print('recovered')\n", "stderr": "", "duration_seconds": 0.05}
        if cmd[0] == "fake-pylingual":
            out_dir = Path(cmd[cmd.index("--out-dir") + 1])
            (out_dir / "entry.py").write_text("print('pylingual')\n", encoding="utf-8")
            return {"return_code": 0, "stdout": "", "stderr": "", "duration_seconds": 0.05}
        return {"return_code": 1, "stdout": "", "stderr": "", "duration_seconds": 0.01}

    monkeypatch.setattr(source_recovery_addons, "_run", fake_run)
    tools = {"pyinstxtractor-ng": "fake-pyinst", "pycdc": "fake-pycdc", "pylingual": "fake-pylingual"}
    res = source_recovery_addons.run_additional_engines([exe], tmp_path / "add", tools, native=False)
    assert res["pyinstxtractor-ng"]["status"] == "succeeded"
    assert res["pycdc-pyinstaller"]["status"] == "succeeded"
    assert res["pylingual-pyinstaller"]["status"] == "succeeded"


def test_check_source_engines_reports_missing_jar_and_invalid_env(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("REVERSE_LENS_VINEFLOWER_JAR", str(tmp_path / "missing-vineflower.jar"))
    monkeypatch.setenv("GHIDRA_HOME", str(tmp_path / "empty-ghidra"))
    info = source_recovery.check_source_engines()
    by_id = {row["engine_id"]: row for row in info["engines"]}
    assert by_id["source-inventory"]["ready"] is True
    assert by_id["vineflower"]["ready"] is False
    assert any("missing file" in item for item in by_id["vineflower"]["missing_environment"])
    assert by_id["ghidra"]["ready"] is False
    assert any("analyzeHeadless not found" in item for item in by_id["ghidra"]["missing_environment"])


def test_name_matching_avoids_false_positives_and_installers() -> None:
    cat = load_catalog()
    vscode = cat.get("vscode")
    capcut = cat.get("capcut")
    filmora = cat.get("filmora")
    assert source_batch._name_matches_target("Microsoft Visual Studio Code", vscode) is True
    assert source_batch._name_matches_target("Microsoft Visual Studio Code (User)", vscode) is True
    assert source_batch._name_matches_target("Visual Studio 2022", vscode) is False
    assert source_batch._name_matches_target("CapCut Installer", capcut) is False
    assert source_batch._name_matches_target("CapCut", capcut) is True
    assert source_batch._name_matches_target("Wondershare Filmora 16(Build 16.2.11.23778)", filmora) is True


def test_app_root_steps_up_from_bin_folder(tmp_path: Path) -> None:
    bin_dir = tmp_path / "Android Studio" / "bin"
    bin_dir.mkdir(parents=True)
    exe = bin_dir / "studio64.exe"
    exe.write_bytes(b"MZ")
    assert source_batch._app_root_from_exe(exe) == tmp_path / "Android Studio"


def test_clipchamp_appx_guid_dn_publisher_is_accepted_and_spoof_rejected(tmp_path: Path) -> None:
    clip_dir = tmp_path / "Clipchamp.Clipchamp"
    clip_dir.mkdir()
    clip = load_catalog().get("clipchamp")
    res_ok = source_batch.resolve_target_installations(
        [clip],
        registry_entries=[],
        shortcut_entries=[],
        appx_entries=[{
            "display_name": "Clipchamp.Clipchamp",
            "display_version": "4.8.10320.0",
            "publisher": "CN=33F0F141-36F3-4EC2-A77D-51B53D0BA0E4",
            "install_location": str(clip_dir),
        }],
    )
    assert res_ok[0]["status"] == "discovered"
    assert res_ok[0]["source"] == "appx_package"

    res_bad = source_batch.resolve_target_installations(
        [clip],
        registry_entries=[],
        shortcut_entries=[],
        appx_entries=[{
            "display_name": "Clipchamp.Clipchamp",
            "display_version": "1.0.0",
            "publisher": "CN=DEADBEEF-FAKE-PUBLISHER",
            "install_location": str(clip_dir),
        }],
    )
    assert res_bad[0]["status"] == "not_installed_or_unresolved"


def test_windows_cmd_wrapper_preserves_spaces_in_paths(tmp_path: Path) -> None:
    import os
    if os.name != "nt":
        pytest.skip("Windows .cmd quoting regression test")
    spaced_dir = tmp_path / "Folder With Spaces"
    spaced_dir.mkdir()
    cmd_file = spaced_dir / "echo_arg.cmd"
    cmd_file.write_text("@echo off\r\necho %~1\r\n", encoding="utf-8")
    target_arg = str(spaced_dir / "Microsoft VS Code" / "node_modules.asar")
    res = source_recovery._run([str(cmd_file), target_arg], timeout=15)
    assert res["code"] == 0, res
    assert res["stdout"].strip() == target_arg


def test_source_batch_path_map_and_failure_isolation(tmp_path: Path) -> None:
    blender_dir = tmp_path / "Blender"
    blender_dir.mkdir()
    (blender_dir / "addon.py").write_text("x = 1\n", encoding="utf-8")

    vscode_dir = tmp_path / "VSCode"
    vscode_dir.mkdir()
    (vscode_dir / "main.js").write_text("export const v = 1;\n", encoding="utf-8")

    path_map_file = tmp_path / "path_map.json"
    path_map_file.write_text(json.dumps({
        "blender": {"path": str(blender_dir), "version": "5.3.1"},
        "vscode": str(vscode_dir),
        "shotcut": str(tmp_path / "missing-shotcut"),
    }), encoding="utf-8")

    calls = []

    def fake_benchmark(input_path, output_dir, **kwargs):
        calls.append(input_path.name)
        if input_path == blender_dir:
            raise RuntimeError("simulated blender failure")
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "engine-benchmark.json").write_text("{}", encoding="utf-8")
        return {
            "source_recovery_status": "succeeded",
            "files_inventoried": 1,
            "bytes_scanned": 20,
            "original_source_detected": 1,
            "original_source_copied": 1,
            "archive_files_extracted": 0,
            "archive_bytes_extracted": 0,
            "reconstructed_source_files": 0,
            "reconstruction_status": "blocked_missing_dependencies",
            "reconstruction": {
                "engines_applicable": 3,
                "engines_ready": 0,
                "engines_unavailable": 3,
                "engines_not_requested": 0,
                "engines_attempted": 0,
                "engines_failed": 0,
                "engines_timed_out": 0,
                "reconstructed_source_files": 0,
            },
            "scan_completeness": {"status": "partial", "scan_limit_reached": True},
            "engines": [
                {"engine_id": "asar", "status": "not_applicable"},
                {"engine_id": "jadx", "status": "unavailable"},
            ],
        }

    out_dir = tmp_path / "batch-out"
    summary = source_batch.run_source_batch(
        out_dir,
        apps=["blender", "vscode", "shotcut"],
        path_map_file=path_map_file,
        registry_entries=[],
        shortcut_entries=[],
        benchmark_fn=fake_benchmark,
    )
    assert (out_dir / "batch-summary.json").is_file()
    assert (out_dir / "batch-summary.md").is_file()
    assert (out_dir / "engine-availability.json").is_file()
    assert summary["targets_requested"] == 3
    assert summary["targets_discovered"] == 2
    assert summary["targets_skipped"] == 1
    assert summary["targets_failed"] == 1
    by_app = {row["application_id"]: row for row in summary["applications"]}
    assert by_app["blender"]["benchmark_status"] == "failed"
    # Confirm vscode still ran despite blender failing!
    assert by_app["vscode"]["benchmark_status"] == "succeeded"
    assert by_app["vscode"]["detected_version"] is None
    assert by_app["shotcut"]["installation_status"] == "unresolved"
    assert by_app["shotcut"]["benchmark_status"] == "skipped"
    assert by_app["vscode"]["engine_statuses"] == {"asar": "not_applicable", "jadx": "unavailable"}
    assert "asar" in by_app["vscode"]["engines_unsupported"]
    assert "jadx" in by_app["vscode"]["engines_unavailable"]
    assert by_app["vscode"]["benchmark_status"] == "succeeded"
    assert by_app["vscode"]["reconstruction_status"] == "blocked_missing_dependencies"
    assert by_app["vscode"]["scan_completeness"]["status"] == "partial"
    assert summary["apps_blocked_missing_dependencies"] == 1
    assert summary["apps_with_limited_scans"] == 1
    batch_markdown = (out_dir / "batch-summary.md").read_text(encoding="utf-8")
    assert "Inventory" in batch_markdown
    assert "Reconstruction" in batch_markdown


def test_cli_source_batch_parses_all_flags() -> None:
    parser = cli.build_parser()
    args = parser.parse_args([
        "source-batch", "--all-installed", "--out", "D:/Reports/batch",
        "--path-map", "map.json", "--native", "--analysis",
        "--preinstalled-only", "--max-files", "5000", "--max-total-mb", "1024",
    ])
    assert args.command == "source-batch"
    assert args.all_installed is True
    assert args.native is True
    assert args.analysis is True
    assert args.preinstalled_only is True
    assert args.max_files == 5000
    assert args.max_total_mb == 1024


def test_source_batch_rejects_output_overlapping_application_before_writing(monkeypatch, tmp_path: Path) -> None:
    app_dir = tmp_path / "Blender"
    app_dir.mkdir()
    path_map = tmp_path / "paths.json"
    path_map.write_text(json.dumps({"blender": str(app_dir)}), encoding="utf-8")
    monkeypatch.setattr(source_batch, "read_appx_packages", lambda: [])
    output = app_dir / "reverse-lens-reports"

    with pytest.raises(source_recovery.SourceRecoveryError, match="overlap an application installation"):
        source_batch.run_source_batch(
            output,
            apps=["blender"],
            path_map_file=path_map,
            registry_entries=[],
            shortcut_entries=[],
        )

    assert not output.exists(), "The batch must reject unsafe output before creating any files."


def test_source_batch_rejects_output_inside_repository(monkeypatch, tmp_path: Path) -> None:
    repository = tmp_path / "ReverseLens"
    repository.mkdir()
    (repository / ".git").mkdir()
    monkeypatch.setattr(source_batch, "_repository_root", lambda: repository)
    monkeypatch.setattr(source_batch, "read_appx_packages", lambda: [])
    output = repository / "source-recovery-batch"

    with pytest.raises(source_recovery.SourceRecoveryError, match="outside the ReverseLens repository tree"):
        source_batch.run_source_batch(
            output,
            apps=["blender"],
            registry_entries=[],
            shortcut_entries=[],
        )

    assert not output.exists()


def test_source_batch_refuses_nonempty_output_directory(tmp_path: Path) -> None:
    output = tmp_path / "existing-report"
    output.mkdir()
    marker = output / "keep.txt"
    marker.write_text("previous report", encoding="utf-8")

    with pytest.raises(source_recovery.SourceRecoveryError, match="must be empty"):
        source_batch.run_source_batch(
            output,
            apps=["blender"],
            registry_entries=[],
            shortcut_entries=[],
        )

    assert marker.read_text(encoding="utf-8") == "previous report"


def test_source_batch_deduplicates_application_aliases(monkeypatch, tmp_path: Path) -> None:
    app_dir = tmp_path / "Blender"
    app_dir.mkdir()
    path_map = tmp_path / "paths.json"
    path_map.write_text(json.dumps({"blender": str(app_dir)}), encoding="utf-8")
    monkeypatch.setattr(source_batch, "read_appx_packages", lambda: [])
    calls = []

    def fake_benchmark(input_path, output_dir, **kwargs):
        calls.append(input_path)
        output_dir.mkdir(parents=True, exist_ok=True)
        return {
            "source_recovery_status": "succeeded",
            "files_inventoried": 0,
            "bytes_scanned": 0,
            "original_source_detected": 0,
            "original_source_copied": 0,
            "archive_files_extracted": 0,
            "reconstructed_source_files": 0,
            "engines": [],
        }

    summary = source_batch.run_source_batch(
        tmp_path / "fresh-output",
        apps=["blender", "Blender"],
        path_map_file=path_map,
        registry_entries=[],
        shortcut_entries=[],
        benchmark_fn=fake_benchmark,
    )

    assert summary["targets_requested"] == 1
    assert len(calls) == 1
    assert summary["targets_failed"] == 0


def test_source_batch_requires_explicit_read_only_flag() -> None:
    parser = cli.build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args([
            "source-batch", "--all-installed", "--out", "D:/Reports/batch"
        ])


def test_appx_resolution_rejects_mismatched_publisher(tmp_path: Path) -> None:
    clipchamp_dir = tmp_path / "Clipchamp"
    clipchamp_dir.mkdir()
    target = load_catalog().get("clipchamp")

    rejected = source_batch.resolve_target_installations(
        [target],
        registry_entries=[],
        shortcut_entries=[],
        appx_entries=[{
            "display_name": "Microsoft.Clipchamp",
            "publisher": "Unrelated Publishing LLC",
            "install_location": str(clipchamp_dir),
        }],
    )
    assert rejected[0]["status"] == "not_installed_or_unresolved"

    accepted = source_batch.resolve_target_installations(
        [target],
        registry_entries=[],
        shortcut_entries=[],
        appx_entries=[{
            "display_name": "Microsoft.Clipchamp",
            "publisher": "CN=Microsoft Corporation, O=Microsoft Corporation",
            "install_location": str(clipchamp_dir),
            "display_version": "1.0.0",
        }],
    )
    assert accepted[0]["status"] == "discovered"
    assert accepted[0]["source"] == "appx_package"


def test_source_batch_carries_reconstruction_and_scan_outcomes(tmp_path: Path) -> None:
    app_dir = tmp_path / "Blender"
    app_dir.mkdir()
    path_map = tmp_path / "paths.json"
    path_map.write_text(json.dumps({"blender": str(app_dir)}), encoding="utf-8")

    def fake_benchmark(input_path, output_dir, **kwargs):
        output_dir.mkdir(parents=True, exist_ok=True)
        return {
            "source_recovery_status": "succeeded",
            "files_inventoried": 10,
            "bytes_scanned": 1024,
            "original_source_detected": 2,
            "original_source_copied": 2,
            "archive_files_extracted": 7,
            "archive_bytes_extracted": 4096,
            "reconstructed_source_files": 0,
            "reconstruction_status": "blocked_missing_dependencies",
            "reconstruction": {
                "engines_applicable": 2,
                "engines_ready": 0,
                "engines_unavailable": 2,
                "engines_not_requested": 0,
                "engines_attempted": 0,
                "engines_failed": 0,
                "engines_timed_out": 0,
                "reconstructed_source_files": 0,
            },
            "scan_completeness": {
                "status": "partial",
                "scan_limit_reached": True,
                "max_files": 10,
                "max_total_mb": 64,
            },
            "engines": [],
        }

    output = tmp_path / "batch"
    summary = source_batch.run_source_batch(
        output,
        apps=["blender"],
        path_map_file=path_map,
        registry_entries=[],
        shortcut_entries=[],
        benchmark_fn=fake_benchmark,
    )

    row = summary["applications"][0]
    assert row["benchmark_status"] == "succeeded"
    assert row["reconstruction_status"] == "blocked_missing_dependencies"
    assert row["reconstruction"]["engines_applicable"] == 2
    assert row["archive_bytes_extracted"] == 4096
    assert row["scan_completeness"]["scan_limit_reached"] is True
    assert summary["apps_blocked_missing_dependencies"] == 1
    assert summary["apps_with_limited_scans"] == 1
    markdown = (output / "batch-summary.md").read_text(encoding="utf-8")
    assert "blocked_missing_dependencies" in markdown
    assert "| partial |" in markdown
