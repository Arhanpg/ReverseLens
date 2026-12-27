import builtins
import json
import sys
import types
from pathlib import Path

from reverselens_desktop import core


def _mock_matched_discovery(monkeypatch, pid=42, name="demo.exe"):
    monkeypatch.setattr(
        core,
        "discover_processes",
        lambda primary, secondary=None, include_tree=True: {
            "status": "matched",
            "primary_matches": [{"pid": pid, "parent_pid": 1, "name": name, "role": "primary", "created_at": None, "rss_bytes": 100}],
            "secondary_matches": [],
            "tree": [],
            "processes": [{"pid": pid, "parent_pid": 1, "name": name, "role": "primary", "created_at": None, "rss_bytes": 100}],
            "ambiguous_roots": [],
            "errors": [],
        },
    )


def test_windows_gate_is_false_on_non_windows(monkeypatch):
    monkeypatch.setattr(core, "is_windows", lambda: False)
    assert core.windows_major_version() is None


def test_procmon_reports_windows10_unsupported(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "is_windows", lambda: True)
    monkeypatch.setattr(core, "windows_build_number", lambda: 19045)
    result = core.procmon_capture(["CapCut"], tmp_path, 5)
    assert result["status"] == "unsupported_platform"
    assert result["detected_windows_build"] == 19045


def test_windows11_build_passes_procmon_os_gate(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "is_windows", lambda: True)
    monkeypatch.setattr(core, "windows_build_number", lambda: 22631)
    monkeypatch.setattr(core, "find_executable", lambda *names: None)
    result = core.procmon_capture(["CapCut"], tmp_path, 5)
    assert result["status"] == "unavailable"
    assert result["reason"] == "sysinternals_procmon_not_installed"


def test_procmon_bounded_capture_succeeds_with_warning(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "is_windows", lambda: True)
    monkeypatch.setattr(core, "windows_build_number", lambda: 26300)
    monkeypatch.setattr(core, "find_executable", lambda *names: "C:/tools/Procmon64.exe")
    monkeypatch.setattr(core.time, "sleep", lambda s: None)

    def fake_run(command, timeout=60):
        if "/BackingFile" in command:
            pml_path = Path(command[command.index("/BackingFile") + 1])
            pml_path.write_bytes(b"pml-sample")
        return {"command": command, "return_code": 0, "stdout": "", "stderr": ""}

    monkeypatch.setattr(core, "run_command", fake_run)
    res = core.procmon_capture(["CapCut"], tmp_path, 3)
    assert res["status"] == "succeeded"
    assert res["filtered_to_target"] is False
    assert "system-wide" in res["warning"].lower()
    assert (tmp_path / "capture.pml").is_file()


def test_runner_refuses_linux_host(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "is_windows", lambda: False)
    try:
        core.run_inspection("CapCut", ["CapCut"], tmp_path)
        assert False, "expected Linux host rejection"
    except core.DesktopRunnerError as exc:
        assert "must execute on Windows" in str(exc)


def test_safe_name_rejects_empty_values():
    try:
        core._safe_name("../")
        assert False, "expected rejection"
    except core.DesktopRunnerError:
        pass


def test_procmon_is_opt_in_by_contract():
    import inspect
    assert "capture_procmon: bool = False" in inspect.getsource(core.run_inspection)


def test_run_inspection_executes_only_selected_engines_and_hashes_evidence(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "is_windows", lambda: True)
    monkeypatch.setattr(core, "windows_major_version", lambda: 10)
    monkeypatch.setattr(core, "windows_build_number", lambda: 19045)
    _mock_matched_discovery(monkeypatch)

    def fake_winapp(name, output_dir, duration):
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "ui-tree.json").write_text('{"root":"demo"}', encoding="utf-8")
        return {"status": "succeeded"}

    monkeypatch.setattr(core, "winapp_capture", fake_winapp)
    monkeypatch.setattr(core, "pywinauto_capture", lambda *args: (_ for _ in ()).throw(AssertionError("not selected")))
    monkeypatch.setattr(core, "inspect_pe_modules", lambda *args: (_ for _ in ()).throw(AssertionError("not selected")))
    monkeypatch.setattr(core, "procmon_capture", lambda *args: (_ for _ in ()).throw(AssertionError("not selected")))

    manifest = core.run_inspection("Demo", ["demo"], tmp_path, engine_ids=["winapp-cli"])

    assert set(manifest["engine_results"]) == {"winapp-cli"}
    assert manifest["selected_engine_ids"] == ["winapp-cli"]
    ev_names = {e["artifact_name"] for e in manifest["evidence"]}
    assert "winapp-cli/ui-tree.json" in ev_names
    assert "application.json" in ev_names
    assert "process-inventory.json" in ev_names
    for item in manifest["evidence"]:
        assert len(item["sha256"]) == 64
        assert item["size_bytes"] >= 0


def test_explicit_procmon_flag_adds_optional_engine(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "is_windows", lambda: True)
    monkeypatch.setattr(core, "windows_major_version", lambda: 10)
    monkeypatch.setattr(core, "windows_build_number", lambda: 19045)
    _mock_matched_discovery(monkeypatch)

    def fake_winapp(name, output_dir, duration):
        output_dir.mkdir(parents=True, exist_ok=True)
        return {"status": "succeeded"}

    monkeypatch.setattr(core, "winapp_capture", fake_winapp)
    monkeypatch.setattr(core, "procmon_capture", lambda *args: {"status": "unsupported_platform"})
    manifest = core.run_inspection("Demo", ["demo"], tmp_path, capture_procmon=True, engine_ids=["winapp-cli"])
    assert "sysinternals-procmon" in manifest["selected_engine_ids"]
    assert manifest["engine_results"]["sysinternals-procmon"]["status"] == "unsupported_platform"


def test_actionable_control_scoring_excludes_generic_panes():
    counts, actionable = core.summarize_control_types([
        {"control_type": "Pane"},
        {"control_type": "Window"},
        {"control_type": "Button"},
        {"control_type": "MenuItem"},
        {"control_type": "Edit"},
    ])
    assert counts == {"Pane": 1, "Window": 1, "Button": 1, "MenuItem": 1, "Edit": 1}
    assert actionable == 3


def test_json_node_count_reads_nested_winapp_inspect_envelope():
    payload = {
        "windows": [{
            "elements": [{
                "type": "Window",
                "children": [
                    {"type": "Button", "name": "Save"},
                    {"type": "Pane", "children": [{"type": "Slider"}]},
                ],
            }],
        }],
    }
    assert core._json_node_count(payload) == 4


def test_winapp_capture_uses_documented_read_only_uia_commands(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "find_executable", lambda *names: "C:/tools/winapp.exe")
    invoked = []

    def fake_run(command, timeout=60):
        invoked.append(command)
        if command[-1:] == ["--version"]:
            return {"command": command, "return_code": 0, "stdout": "winapp-0.9.0", "stderr": ""}
        if command[2] == "status":
            stdout = '{"ready":true}'
        elif command[2] == "inspect":
            stdout = '{"windows":[{"elements":[{"type":"Window","children":[{"type":"Button"}]}]}]}'
        elif command[2] == "search":
            if "Pane" in command:
                return {"command": command, "return_code": 1,
                        "stdout": '{"matchCount":0,"hasMore":false,"matches":[]}', "stderr": ""}
            stdout = '{"matchCount":1,"hasMore":false,"matches":[{"slug":"btn-save-a1b2"}]}'
        elif command[2] == "get-focused":
            stdout = '{"hasFocus":true,"element":{"type":"Button"}}'
        elif command[2] == "list-windows":
            stdout = 'HWND 12345: "Main Window" (DemoWindow, PID 42)'
        elif command[2] == "screenshot":
            Path(command[command.index("--output") + 1]).write_bytes(b"png")
            stdout = '{"path":"screenshot.png"}'
        elif command[2] == "record":
            Path(command[command.index("--output") + 1]).write_bytes(b"mp4")
            stdout = '{"status":"complete"}'
        else:
            raise AssertionError(f"Unexpected WinApp command: {command}")
        return {"command": command, "return_code": 0, "stdout": stdout, "stderr": ""}

    monkeypatch.setattr(core, "run_command", fake_run)
    result = core.winapp_capture("Demo", tmp_path, 3)

    assert result["status"] == "succeeded"
    assert result["ui_coverage"]["tree_node_count"] == 2
    assert result["ui_coverage"]["interactive_node_count"] == 2
    assert result["ui_coverage"]["search_match_counts"]["panes"] == 0
    assert result["commands"]["search-panes"]["status"] == "succeeded"
    assert result["commands"]["search-panes"]["match_count"] == 0
    assert (tmp_path / "screenshot.png").is_file()
    assert (tmp_path / "recording.mp4").is_file()

    # The adapter performs discovery only; it must not invoke or mutate controls.
    flat = " ".join(" ".join(map(str, command)) for command in invoked)
    assert " invoke " not in flat
    assert " click " not in flat
    assert " set-value " not in flat
    for command in invoked:
        if len(command) > 2 and command[2] == "search":
            assert "--json" in command
            assert "--max" in command
            assert "--type" in command


def test_winapp_missing_returns_unavailable(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "find_executable", lambda *names: None)
    assert core.winapp_capture("CapCut", tmp_path, 5) == {
        "status": "unavailable",
        "reason": "winapp_cli_not_installed",
    }


def test_winapp_raw_stdout_is_saved_locally_and_json_structured(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "find_executable", lambda *names: "C:/tools/winapp.exe")

    def fake_run(command, timeout=60):
        if command[-1:] == ["--version"]:
            return {"command": command, "return_code": 0, "stdout": "winapp-test-version", "stderr": ""}
        if "status" in command:
            return {"command": command, "return_code": 0, "stdout": '{"ready": true}', "stderr": ""}
        if "screenshot" in command:
            output = Path(command[command.index("--output") + 1])
            output.write_bytes(b"png-test")
        if "record" in command:
            output = Path(command[command.index("--output") + 1])
            output.write_bytes(b"mp4-test")
        return {"command": command, "return_code": 0,
                "stdout": "PRIVATE_PROJECT_LABEL_FOR_LOCAL_TEST", "stderr": ""}

    monkeypatch.setattr(core, "run_command", fake_run)
    result = core.winapp_capture("CapCut", tmp_path, 2)

    assert result["status"] == "succeeded"
    assert result["tool_version"] == "winapp-test-version"
    assert "PRIVATE_PROJECT_LABEL_FOR_LOCAL_TEST" not in str(result)
    assert (tmp_path / "logs" / "inspect.stdout.txt").read_text(encoding="utf-8") == "PRIVATE_PROJECT_LABEL_FOR_LOCAL_TEST"
    assert json.loads((tmp_path / "status.json").read_text(encoding="utf-8")) == {"ready": True}
    assert {"screenshot.png", "recording.mp4", "status.json"} <= set(result["files"])


def test_winapp_partial_when_recording_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "find_executable", lambda *names: "C:/tools/winapp.exe")

    def fake_run(command, timeout=60):
        if command[-1:] == ["--version"]:
            return {"command": command, "return_code": 0, "stdout": "winapp-1.0", "stderr": ""}
        if "screenshot" in command:
            Path(command[command.index("--output") + 1]).write_bytes(b"png")
        return {"command": command, "return_code": 0, "stdout": "{}", "stderr": ""}

    monkeypatch.setattr(core, "run_command", fake_run)
    result = core.winapp_capture("CapCut", tmp_path, 2)
    assert result["status"] == "partial"
    assert "recording.mp4" in result["missing_expected_files"]


def test_pywinauto_missing_and_failure(monkeypatch, tmp_path):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "pywinauto":
            raise ImportError("no pywinauto")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert core.pywinauto_capture(["CapCut"], tmp_path)["status"] == "unavailable"

    monkeypatch.setattr(builtins, "__import__", real_import)
    fake_mod = types.ModuleType("pywinauto")

    class _BadDesktop:
        def __init__(self, backend):
            pass

        def windows(self):
            raise RuntimeError("uia boom")

    fake_mod.Desktop = _BadDesktop
    monkeypatch.setitem(sys.modules, "pywinauto", fake_mod)
    res = core.pywinauto_capture(["CapCut"], tmp_path)
    assert res["status"] == "failed"
    assert "uia boom" in res["error"]


def test_pefile_missing_returns_unavailable(monkeypatch, tmp_path):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "pefile":
            raise ImportError("no pefile")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    res = core.inspect_pe_modules(["CapCut"], tmp_path)
    assert res["status"] == "unavailable"
    assert res["reason"] == "pefile_not_installed"


def test_pefile_records_metadata_and_inaccessible_module_errors(monkeypatch, tmp_path):
    exe = tmp_path / "demo.exe"
    exe.write_bytes(b"MZ" + b"\x00" * 64)
    monkeypatch.setattr(core, "process_inventory", lambda names: [{"pid": 10, "executable": str(exe)}])

    class _FakeProc:
        def __init__(self, pid):
            pass

        def memory_maps(self, grouped=False):
            raise core.psutil.AccessDenied(10)

    monkeypatch.setattr(core.psutil, "Process", _FakeProc)

    fake_pefile = types.ModuleType("pefile")
    fake_pefile.DIRECTORY_ENTRY = {"IMAGE_DIRECTORY_ENTRY_IMPORT": 1}

    class _FakeSection:
        Name = b".text\x00\x00\x00"
        Misc_VirtualSize = 1024
        SizeOfRawData = 512

        def get_entropy(self):
            return 6.1234

    class _FakeImport:
        dll = b"KERNEL32.dll"

    class _FakePE:
        def __init__(self, path, fast_load=True):
            self.FILE_HEADER = types.SimpleNamespace(Machine=0x8664, NumberOfSections=1, Characteristics=0x22, TimeDateStamp=123)
            self.OPTIONAL_HEADER = types.SimpleNamespace(Subsystem=2, ImageBase=0x140000000, AddressOfEntryPoint=0x1000)
            self.sections = [_FakeSection()]
            self.DIRECTORY_ENTRY_IMPORT = [_FakeImport()]

        def parse_data_directories(self, directories):
            pass

        def close(self):
            pass

    fake_pefile.PE = _FakePE
    monkeypatch.setitem(sys.modules, "pefile", fake_pefile)

    res = core.inspect_pe_modules(["demo"], tmp_path / "pe")
    assert res["status"] == "succeeded"
    assert res["files_inspected"] == 1
    assert res["error_count"] == 1  # module_enum AccessDenied captured cleanly
    inv = json.loads((tmp_path / "pe" / "pe-inventory.json").read_text(encoding="utf-8"))
    assert inv["files"][0]["machine"] == "0x8664"
    assert inv["files"][0]["imports"] == ["KERNEL32.dll"]
    assert inv["files"][0]["sections"][0]["entropy"] == 6.123
