from pathlib import Path

import yaml

from scripts.validate_phase0 import (
    FIXTURE_SCHEMAS,
    ROOT,
    validation_messages,
    validate_all,
)


def test_phase0_metadata_and_fixtures_validate():
    assert validate_all(ROOT) == []


def test_engine_registry_has_unique_ids_and_many_candidates():
    registry = yaml.safe_load((ROOT / "engines" / "registry.yaml").read_text(encoding="utf-8"))
    engine_ids = [engine["engine_id"] for engine in registry["engines"]]

    assert len(engine_ids) >= 10
    assert len(engine_ids) == len(set(engine_ids))
    assert "jadx" in engine_ids
    assert "playwright" in engine_ids


def test_every_example_fixture_has_a_schema_mapping():
    for filename in FIXTURE_SCHEMAS:
        assert (ROOT / "tests" / "fixtures" / filename).is_file()


def test_example_targets_keep_android_and_web_separate():
    import json

    android = json.loads((ROOT / "tests/fixtures/example-android-target.json").read_text())
    web = json.loads((ROOT / "tests/fixtures/example-web-target.json").read_text())

    assert android["target_type"] == "android_artifact"
    assert web["target_type"] == "web_url"
    assert android["target_id"] != web["target_id"]
    assert web["scope"]["local_lab"] is True


def test_phase2_benchmark_fixtures_have_schema_mappings():
    assert "example-benchmark-profile.json" in FIXTURE_SCHEMAS
    assert "example-benchmark-observation.json" in FIXTURE_SCHEMAS


def test_invalid_engine_status_is_rejected():
    import json

    schema = json.loads((ROOT / "schemas/engine-execution.schema.json").read_text())
    instance = {
        "schema_version": "1.0.0",
        "execution_id": "execution-invalid-001",
        "run_id": "run-invalid-001",
        "engine_id": "jadx",
        "status": "success-ish",
        "created_at": "2026-11-21T00:00:00Z",
        "output_directory": "engines/jadx",
    }

    assert validation_messages(instance, schema)


def test_dossier_annotation_schema_requires_review_for_confirmed_findings():
    import json

    schema = json.loads((ROOT / "schemas/dossier-annotation.schema.json").read_text())
    fixture = json.loads((ROOT / "tests/fixtures/example-dossier-annotation.json").read_text())
    assert validation_messages(fixture, schema) == []

    confirmed = {
        **fixture,
        "claim_type": "finding",
        "validation_status": "confirmed",
        "severity": "high",
        "notes": "",
        "reviewer": "",
    }
    assert validation_messages(confirmed, schema)

    reviewed = {
        **confirmed,
        "notes": "Reproduced on the authorized fixture and cross-checked against raw evidence.",
        "reviewer": "reviewer-demo",
    }
    assert validation_messages(reviewed, schema) == []


def test_benchmark_publication_schema_fixture_is_draft_only():
    import json

    schema = json.loads((ROOT / "schemas/benchmark-publication.schema.json").read_text())
    fixture = json.loads((ROOT / "tests/fixtures/example-benchmark-publication.json").read_text())
    assert validation_messages(fixture, schema) == []
    assert fixture["publication_status"] == "draft"
    assert fixture["metrics"] == {}

    unsafe_public = {
        **fixture,
        "publication_status": "published",
        "authorization": {"confirmed": True, "basis": "owner"},
        "license_review": {"status": "pending", "reviewer": "reviewer", "reviewed_on": "2026-11-29"},
        "metrics": {"coverage": 0.9},
    }
    assert validation_messages(unsafe_public, schema)


def test_desktop_reverse_engineering_engines_are_registered():
    registry = yaml.safe_load((ROOT / "engines" / "registry.yaml").read_text(encoding="utf-8"))
    engines = {item["engine_id"]: item for item in registry["engines"]}
    assert {"winapp-cli", "pywinauto", "pefile", "sysinternals-procmon"} <= set(engines)
    assert engines["winapp-cli"]["platforms"] == ["desktop"]
    assert "windows_uia_tree" in engines["winapp-cli"]["capability_classes"]
    assert engines["sysinternals-procmon"]["license_review_status"] == "pending"


def test_desktop_target_fixture_is_separate_from_android_and_web():
    import json
    desktop = json.loads((ROOT / "tests/fixtures/example-desktop-target.json").read_text())
    assert desktop["target_type"] == "desktop_application"
    assert desktop["source"]["package_id"] == "ByteDance.CapCut"
    assert desktop["source"]["process_names"] == ["CapCut"]


def test_desktop_target_catalog_and_profiles_validate():
    catalog = yaml.safe_load((ROOT / "desktop-runner" / "config" / "desktop_targets.yaml").read_text(encoding="utf-8"))
    profiles = yaml.safe_load((ROOT / "desktop-runner" / "config" / "test_profiles.yaml").read_text(encoding="utf-8"))
    app_ids = [item["application_id"] for item in catalog["targets"]]
    profile_ids = [item["profile_id"] for item in profiles["profiles"]]
    assert len(app_ids) == len(set(app_ids)) == 25
    assert len(profile_ids) == len(set(profile_ids)) == 10
    assert "capcut" in app_ids
    assert "premiere-pro" in app_ids
    assert "freecad" in app_ids
