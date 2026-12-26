from reverselens_desktop.agent import ALLOWED_PACKAGES


def test_only_declared_desktop_package_ids_are_allowed():
    assert "ByteDance.CapCut" in ALLOWED_PACKAGES
    assert "Wondershare.Filmora" in ALLOWED_PACKAGES
    assert "BlenderFoundation.Blender" in ALLOWED_PACKAGES
    assert "arbitrary.package" not in ALLOWED_PACKAGES
