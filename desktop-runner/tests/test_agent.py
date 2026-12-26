from datetime import datetime, timedelta, timezone

import pytest

from reverselens_desktop import agent
from reverselens_desktop.core import DesktopRunnerError


def test_only_declared_desktop_package_ids_are_allowed():
    assert "ByteDance.CapCut" in agent.ALLOWED_PACKAGES
    assert "Wondershare.Filmora" in agent.ALLOWED_PACKAGES
    assert "BlenderFoundation.Blender" in agent.ALLOWED_PACKAGES
    assert "Meltytech.Shotcut" in agent.ALLOWED_PACKAGES
    assert "VideoLAN.VLC" in agent.ALLOWED_PACKAGES
    assert "arbitrary.package" not in agent.ALLOWED_PACKAGES


def test_graceful_close_is_not_a_process_kill(monkeypatch):
    monkeypatch.setattr(agent, "process_inventory", lambda names: [])
    result = agent._request_graceful_close(["CapCut"])
    assert result["status"] == "closed"
    assert result["close_requests"] == 0


def test_resolve_job_target_supports_application_id_and_rejects_mismatch():
    target = agent._resolve_job_target({"applicationId": "premiere-pro"})
    assert target.application_id == "premiere-pro"
    assert target.installation.mode == "preinstalled_only"

    with pytest.raises(DesktopRunnerError):
        agent._resolve_job_target({"applicationId": "blender", "packageId": "VideoLAN.VLC"})

    with pytest.raises(DesktopRunnerError):
        agent._resolve_job_target({"packageId": "arbitrary.evil.pkg"})


def test_process_job_rejects_expired_authorization(tmp_path):
    expired = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    with pytest.raises(DesktopRunnerError) as exc:
        agent.process_job({
            "sessionId": "sess-expired",
            "applicationId": "capcut",
            "packageId": "ByteDance.CapCut",
            "processNames": ["CapCut"],
            "engineIds": ["winapp-cli"],
            "authorizationExpiresAt": expired,
        }, tmp_path)
    assert "expired" in str(exc.value).lower()
