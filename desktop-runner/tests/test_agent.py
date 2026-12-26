from reverselens_desktop.agent import ALLOWED_PACKAGES


def test_only_declared_desktop_package_ids_are_allowed():
    assert "ByteDance.CapCut" in ALLOWED_PACKAGES
    assert "Wondershare.Filmora" in ALLOWED_PACKAGES
    assert "BlenderFoundation.Blender" in ALLOWED_PACKAGES
    assert "arbitrary.package" not in ALLOWED_PACKAGES



def test_graceful_close_is_not_a_process_kill(monkeypatch):
    from reverselens_desktop import agent

    monkeypatch.setattr(agent, "process_inventory", lambda names: [])
    result = agent._request_graceful_close(["CapCut"])
    assert result["status"] == "closed"
    assert result["close_requests"] == 0
