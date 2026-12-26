from pathlib import Path

from reverselens_desktop import core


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
    # Procmon is invoked only through run_inspection(capture_procmon=True).
    import inspect
    assert "capture_procmon: bool = False" in inspect.getsource(core.run_inspection)



def test_run_inspection_executes_only_selected_engines_and_hashes_evidence(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "is_windows", lambda: True)
    monkeypatch.setattr(core, "windows_major_version", lambda: 10)
    monkeypatch.setattr(core, "windows_build_number", lambda: 19045)
    monkeypatch.setattr(core, "process_inventory", lambda names: [{"pid": 42, "name": "demo.exe"}])

    def fake_winapp(name, output_dir, duration):
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "uia.json").write_text('{"root":"demo"}', encoding="utf-8")
        return {"status": "succeeded"}

    monkeypatch.setattr(core, "winapp_capture", fake_winapp)
    monkeypatch.setattr(core, "pywinauto_capture", lambda *args: (_ for _ in ()).throw(AssertionError("not selected")))
    monkeypatch.setattr(core, "inspect_pe_modules", lambda *args: (_ for _ in ()).throw(AssertionError("not selected")))
    monkeypatch.setattr(core, "procmon_capture", lambda *args: (_ for _ in ()).throw(AssertionError("not selected")))

    manifest = core.run_inspection("Demo", ["demo"], tmp_path, engine_ids=["winapp-cli"])

    assert set(manifest["engine_results"]) == {"winapp-cli"}
    assert manifest["selected_engine_ids"] == ["winapp-cli"]
    assert len(manifest["evidence"]) == 1
    evidence = manifest["evidence"][0]
    assert evidence["artifact_name"] == "winapp-cli/uia.json"
    assert len(evidence["sha256"]) == 64
    assert evidence["size_bytes"] > 0


def test_explicit_procmon_flag_adds_optional_engine(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "is_windows", lambda: True)
    monkeypatch.setattr(core, "windows_major_version", lambda: 10)
    monkeypatch.setattr(core, "windows_build_number", lambda: 19045)
    monkeypatch.setattr(core, "process_inventory", lambda names: [{"pid": 42, "name": "demo.exe"}])

    def fake_winapp(name, output_dir, duration):
        output_dir.mkdir(parents=True, exist_ok=True)
        return {"status": "succeeded"}

    monkeypatch.setattr(core, "winapp_capture", fake_winapp)
    monkeypatch.setattr(core, "procmon_capture", lambda *args: {"status": "unsupported_platform"})
    manifest = core.run_inspection("Demo", ["demo"], tmp_path, capture_procmon=True,
                                   engine_ids=["winapp-cli"])
    assert "sysinternals-procmon" in manifest["selected_engine_ids"]
    assert manifest["engine_results"]["sysinternals-procmon"]["status"] == "unsupported_platform"



def test_winapp_raw_stdout_is_saved_locally_not_returned_to_manifest(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "find_executable", lambda *names: "C:/tools/winapp.exe")

    def fake_run(command, timeout=60):
        if command[-1:] == ["--version"]:
            return {"command": command, "return_code": 0, "stdout": "winapp-test-version", "stderr": ""}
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
    assert "PRIVATE_PROJECT_LABEL_FOR_LOCAL_TEST" not in str(result)
    assert (tmp_path / "logs" / "inspect.stdout.txt").read_text(encoding="utf-8") == "PRIVATE_PROJECT_LABEL_FOR_LOCAL_TEST"
    assert {"desktop-ui.png", "desktop-ui.mp4"} <= set(result["files"])
