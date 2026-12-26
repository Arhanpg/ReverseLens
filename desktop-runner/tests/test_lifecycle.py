from reverselens_desktop import lifecycle
from reverselens_desktop.registry import load_catalog


def _absent_disc(primary, secondary):
    return {"status": "not_found", "processes": []}


def _running_disc(primary, secondary):
    return {"status": "matched", "processes": [{"pid": 555, "name": primary[0]}]}


def test_prepare_already_installed_preserves_ownership():
    target = load_catalog().get("blender")
    def fake_run(cmd, timeout=60):
        assert cmd[:2] == ["winget", "list"]
        return 0, "blender  BlenderFoundation.Blender  5.3.1"

    own = lifecycle.prepare_application(
        target,
        install_if_missing=True,
        run=fake_run,
        winget_available_fn=lambda: True,
        discovery_fn=_absent_disc,
    )
    assert own.state == lifecycle.INSTALL_ALREADY_INSTALLED
    assert own.was_installed_before is True
    assert own.installed_by_runner is False

    cleanup = lifecycle.cleanup_application(target, own, keep_installed=False, run=fake_run)
    assert cleanup["status"] == "not_owned_by_session"
    assert cleanup["uninstalled"] is False


def test_prepare_installs_after_publisher_verification_and_uninstalls_cleanly():
    target = load_catalog().get("shotcut")
    state = {"installed": False}
    commands = []

    def fake_run(cmd, timeout=60):
        commands.append(cmd)
        if cmd[:2] == ["winget", "list"]:
            return (0, "Shotcut Meltytech.Shotcut") if state["installed"] else (1, "No installed package")
        if cmd[:2] == ["winget", "show"]:
            return 0, "Found Shotcut [Meltytech.Shotcut]\nPublisher: Meltytech\nVersion: 26.11.15"
        if cmd[:2] == ["winget", "install"]:
            state["installed"] = True
            return 0, "Successfully installed"
        if cmd[:2] == ["winget", "uninstall"]:
            state["installed"] = False
            return 0, "Successfully uninstalled"
        return 1, "unexpected"

    own = lifecycle.prepare_application(
        target,
        install_if_missing=True,
        run=fake_run,
        winget_available_fn=lambda: True,
        discovery_fn=_absent_disc,
    )
    assert own.state == lifecycle.INSTALL_BY_RUNNER
    assert own.installed_by_runner is True
    assert own.publisher_verified is True

    # --keep prevents uninstall
    kept = lifecycle.cleanup_application(target, own, keep_installed=True, run=fake_run)
    assert kept["status"] == "kept_by_request"
    assert kept["uninstalled"] is False

    # manual close failure prevents uninstall
    blocked = lifecycle.cleanup_application(
        target, own, keep_installed=False, run=fake_run,
        close_fn=lambda names: {"status": "manual_close_required", "remaining_pids": [999]},
    )
    assert blocked["status"] == "manual_close_required"
    assert blocked["uninstalled"] is False

    # graceful close success permits uninstall
    done = lifecycle.cleanup_application(
        target, own, keep_installed=False, run=fake_run,
        close_fn=lambda names: {"status": "closed", "close_requests": 1, "remaining_pids": []},
    )
    assert done["status"] == "succeeded"
    assert done["uninstalled"] is True


def test_prepare_rejects_publisher_mismatch():
    target = load_catalog().get("vlc")

    def fake_run(cmd, timeout=60):
        if cmd[:2] == ["winget", "list"]:
            return 1, "not found"
        if cmd[:2] == ["winget", "show"]:
            return 0, "Found Fake VLC [VideoLAN.VLC]\nPublisher: Suspicious Copycat\nVersion: 1.0"
        raise AssertionError("Should never install on publisher mismatch")

    own = lifecycle.prepare_application(
        target, install_if_missing=True, run=fake_run,
        winget_available_fn=lambda: True, discovery_fn=_absent_disc,
    )
    assert own.state == lifecycle.INSTALL_FAILED
    assert own.installed_by_runner is False


def test_prepare_preinstalled_only_never_invokes_winget():
    target = load_catalog().get("premiere-pro")

    def fail_run(cmd, timeout=60):
        raise AssertionError(f"winget should not be invoked: {cmd}")

    own = lifecycle.prepare_application(
        target, install_if_missing=True, run=fail_run,
        winget_available_fn=lambda: True, discovery_fn=_running_disc,
    )
    assert own.state == lifecycle.INSTALL_MANUAL_REQUIRED
    assert own.was_running_before is True


def test_prepare_handles_winget_unavailable_and_install_failure():
    target = load_catalog().get("7zip")
    own_unavail = lifecycle.prepare_application(
        target, install_if_missing=True,
        winget_available_fn=lambda: False, discovery_fn=_absent_disc,
    )
    assert own_unavail.state == lifecycle.INSTALL_UNAVAILABLE

    def failing_install(cmd, timeout=60):
        if cmd[:2] == ["winget", "list"]:
            return 1, "absent"
        if cmd[:2] == ["winget", "show"]:
            return 0, "Publisher: Igor Pavlov\nVersion: 26.06"
        return 1, "network error"

    own_fail = lifecycle.prepare_application(
        target, install_if_missing=True, run=failing_install,
        winget_available_fn=lambda: True, discovery_fn=_absent_disc,
    )
    assert own_fail.state == lifecycle.INSTALL_FAILED


def test_can_uninstall_enforces_all_six_conditions():
    target = load_catalog().get("shotcut")
    own = lifecycle.SessionOwnership(
        application_id="shotcut",
        package_id="Meltytech.Shotcut",
        was_installed_before=False,
        installed_by_runner=True,
    )
    assert lifecycle.can_uninstall(target, own, keep_installed=False, recorded_package_id="Meltytech.Shotcut", app_closed=True) == (True, "permitted")
    assert lifecycle.can_uninstall(target, own, keep_installed=False, recorded_package_id="Other.Pkg", app_closed=True)[0] is False
    assert lifecycle.can_uninstall(target, own, keep_installed=True, recorded_package_id="Meltytech.Shotcut", app_closed=True)[0] is False
    assert lifecycle.can_uninstall(target, own, keep_installed=False, recorded_package_id="Meltytech.Shotcut", app_closed=False)[0] is False

    preinstalled_target = load_catalog().get("photoshop")
    assert lifecycle.can_uninstall(preinstalled_target, own, keep_installed=False, recorded_package_id=None, app_closed=True)[0] is False


def test_request_graceful_close_absent_process_does_not_require_pywinauto():
    res = lifecycle.request_graceful_close(["NonExistentApp"], inventory_fn=lambda names: [])
    assert res["status"] == "closed"
    assert res["close_requests"] == 0
    assert res["remaining_pids"] == []
