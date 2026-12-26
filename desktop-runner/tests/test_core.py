from pathlib import Path

from reverselens_desktop import core


def test_windows_gate_is_false_on_non_windows(monkeypatch):
    monkeypatch.setattr(core, "is_windows", lambda: False)
    assert core.windows_major_version() is None


def test_procmon_reports_windows10_unsupported(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "is_windows", lambda: True)
    monkeypatch.setattr(core, "windows_major_version", lambda: 10)
    result = core.procmon_capture(["CapCut"], tmp_path, 5)
    assert result["status"] == "unsupported_platform"
    assert result["detected_windows_major"] == 10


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
