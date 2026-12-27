import copy

from reverselens_desktop import engine_registry


def test_desktop_engine_catalog_loads_and_exposes_integrated_adapters():
    catalog = engine_registry.load_engine_registry()
    ids = set(catalog.by_id())
    assert {
        "appium-wincore",
        "winapp-cli",
        "pywinauto",
        "pefile",
        "lief",
        "ilspycmd",
        "ghidra-headless",
        "tesseract-ocr",
        "playwright-cdp",
        "sysinternals-procmon",
        "ffmpeg",
        "ffprobe",
        "flaui",
    }.issubset(ids)
    assert catalog.by_id()["appium-wincore"].executable_adapter is True
    assert catalog.by_id()["flaui"].executable_adapter is False
    assert catalog.by_id()["ghidra-headless"].priority == "P2"


def test_desktop_engine_registry_rejects_duplicate_ids():
    raw = {
        "schema_version": "1.0.0",
        "engines": [
            {
                "engine_id": "demo",
                "name": "Demo",
                "category": "desktop-automation",
                "role": "ui",
                "status": "integrated",
                "priority": "P0",
                "platforms": ["windows"],
                "adapter": "module:function",
                "capabilities": ["uia"],
                "limitations": ["test"],
                "installation": {"method": "manual"},
            },
            {
                "engine_id": "demo",
                "name": "Demo Duplicate",
                "category": "desktop-automation",
                "role": "ui",
                "status": "integrated",
                "priority": "P0",
                "platforms": ["windows"],
                "adapter": "module:function",
                "capabilities": ["uia"],
                "limitations": ["test"],
                "installation": {"method": "manual"},
            },
        ],
    }
    errors, catalog = engine_registry.validate_engine_registry_data(raw)
    assert catalog is None
    assert any("duplicate engine_id" in item for item in errors)


def test_integrated_engine_requires_adapter():
    raw = {
        "schema_version": "1.0.0",
        "engines": [{
            "engine_id": "demo",
            "name": "Demo",
            "category": "desktop-automation",
            "role": "ui",
            "status": "integrated",
            "priority": "P0",
            "platforms": ["windows"],
            "adapter": None,
            "capabilities": ["uia"],
            "limitations": ["test"],
            "installation": {"method": "manual"},
        }],
    }
    errors, catalog = engine_registry.validate_engine_registry_data(raw)
    assert catalog is None
    assert any("integrated engines require an adapter" in item for item in errors)
