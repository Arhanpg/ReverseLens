import copy
import yaml
import pytest

from reverselens_desktop import registry


def _base_valid_catalog():
    return {
        "schema_version": "1.0.0",
        "updated_at": "2026-12-26",
        "categories": ["video-editing", "utilities-engineering"],
        "targets": [
            {
                "application_id": "demo-winget",
                "display_name": "Demo WinGet App",
                "category": "video-editing",
                "platform": "windows",
                "installation": {
                    "mode": "winget_or_preinstalled",
                    "package_manager": "winget",
                    "package_id": "Demo.App",
                    "expected_publisher": "Demo Corp",
                    "official_install_method": "winget_official",
                    "uninstall_policy": "uninstall_if_installed_by_runner",
                },
                "processes": {"primary": ["demo"], "secondary": []},
                "analysis": {"engines": ["winapp-cli", "pywinauto", "pefile"], "optional_engines": ["sysinternals-procmon"]},
                "test_profile": {"profile_id": "video-editing"},
                "evidence": {
                    "screenshots": True, "recording": True, "ui_tree": True,
                    "process_inventory": True, "pe_inventory": True,
                },
            },
            {
                "application_id": "demo-preinstalled",
                "display_name": "Demo Preinstalled App",
                "category": "utilities-engineering",
                "platform": "windows",
                "installation": {
                    "mode": "preinstalled_only",
                    "package_manager": "none",
                    "package_id": None,
                    "expected_publisher": "Vendor Inc.",
                    "official_install_method": "manual_vendor_installer",
                    "uninstall_policy": "never_uninstall_unless_installed_by_runner",
                },
                "processes": {"primary": ["Vendor App"], "secondary": []},
                "analysis": {"engines": ["winapp-cli", "pywinauto", "pefile"], "optional_engines": []},
                "test_profile": {"profile_id": "cad-engineering"},
                "evidence": {
                    "screenshots": True, "recording": True, "ui_tree": True,
                    "process_inventory": True, "pe_inventory": True,
                },
            },
        ],
    }


def test_default_catalog_and_profiles_load_cleanly():
    catalog = registry.load_catalog()
    assert len(catalog.targets) == 25
    assert len(catalog.profiles) == 10
    expected_ids = {
        "capcut", "filmora", "clipchamp", "openshot", "premiere-pro", "davinci-resolve", "after-effects",
        "shotcut", "kdenlive", "blender",
        "photoshop", "gimp", "krita", "inkscape",
        "obs-studio", "audacity", "vlc",
        "vscode", "android-studio", "unity", "unreal-engine",
        "notepad-plus-plus", "7zip", "autocad", "freecad",
    }
    assert expected_ids == set(catalog.by_id().keys())
    # Preserved legacy mappings
    assert catalog.get("CapCut").installation.package_id == "ByteDance.CapCut"
    assert catalog.get("Filmora").installation.package_id == "Wondershare.Filmora"
    assert catalog.get("OpenShot").installation.package_id == "OpenShot.OpenShot"
    assert catalog.get("Clipchamp").installation.mode == "preinstalled_only"
    assert catalog.get("Clipchamp").installation.package_id is None
    assert not catalog.get("Clipchamp").installation.permits_uninstall
    assert catalog.get("Blender").installation.package_id == "BlenderFoundation.Blender"
    # Preinstalled-only targets
    for aid in ("premiere-pro", "davinci-resolve", "after-effects", "photoshop", "unity", "unreal-engine", "autocad", "clipchamp"):
        target = catalog.get(aid)
        assert target.installation.mode == "preinstalled_only"
        assert target.installation.package_id is None
        assert not target.installation.permits_uninstall


def test_valid_catalog_passes_validation():
    errors, parsed = registry.validate_catalog_data(_base_valid_catalog())
    assert errors == []
    assert parsed is not None
    assert len(parsed.targets) == 2


def test_duplicate_application_id_rejected():
    data = _base_valid_catalog()
    data["targets"].append(copy.deepcopy(data["targets"][0]))
    errors, parsed = registry.validate_catalog_data(data)
    assert parsed is None
    assert any("duplicate application_id" in e for e in errors)


def test_missing_display_name_rejected():
    data = _base_valid_catalog()
    data["targets"][0]["display_name"] = "   "
    errors, _ = registry.validate_catalog_data(data)
    assert any("display_name" in e for e in errors)


def test_invalid_category_rejected():
    data = _base_valid_catalog()
    data["targets"][0]["category"] = "nonexistent-category"
    errors, _ = registry.validate_catalog_data(data)
    assert any("invalid category" in e for e in errors)


def test_invalid_engine_id_rejected():
    data = _base_valid_catalog()
    data["targets"][0]["analysis"]["engines"] = ["unknown-engine"]
    errors, _ = registry.validate_catalog_data(data)
    assert any("unknown engine_id" in e for e in errors)


def test_invalid_package_configuration_rejected():
    data = _base_valid_catalog()
    data["targets"][0]["installation"]["package_id"] = None
    errors, _ = registry.validate_catalog_data(data)
    assert any("requires a valid package_id" in e for e in errors)

    data2 = _base_valid_catalog()
    data2["targets"][1]["installation"]["package_id"] = "Fake.VendorPkg"
    errors2, _ = registry.validate_catalog_data(data2)
    assert any("preinstalled_only must set package_id to null" in e for e in errors2)


def test_unsupported_install_method_rejected():
    data = _base_valid_catalog()
    data["targets"][0]["installation"]["official_install_method"] = "random_mirror"
    errors, _ = registry.validate_catalog_data(data)
    assert any("unsupported official_install_method" in e for e in errors)


def test_missing_or_unsafe_process_names_rejected():
    data = _base_valid_catalog()
    data["targets"][0]["processes"]["primary"] = []
    errors, _ = registry.validate_catalog_data(data)
    assert any("processes.primary must be a non-empty list" in e for e in errors)

    data2 = _base_valid_catalog()
    data2["targets"][0]["processes"]["primary"] = ["../evil.exe"]
    errors2, _ = registry.validate_catalog_data(data2)
    assert any("invalid process name" in e for e in errors2)


def test_unknown_application_lookup_raises_helpful_error():
    catalog = registry.load_catalog()
    with pytest.raises(KeyError) as exc:
        catalog.get("does-not-exist")
    assert "Unknown desktop application" in str(exc.value)
    assert "capcut" in str(exc.value)


def test_list_targets_filters_by_category():
    catalog = registry.load_catalog()
    video = catalog.list_targets("video-editing")
    assert len(video) == 10
    with pytest.raises(KeyError):
        catalog.list_targets("invalid-cat")
