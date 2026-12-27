import json
from pathlib import Path

import pytest

from reverselens_desktop import automation


class DummyElement:
    def __init__(self, displayed=True, enabled=True):
        self.displayed = displayed
        self.enabled = enabled
        self.clicked = 0
        self.sent = []

    def is_displayed(self):
        return self.displayed

    def is_enabled(self):
        return self.enabled

    def click(self):
        self.clicked += 1

    def send_keys(self, value):
        self.sent.append(value)


class DummySwitch:
    def __init__(self, element):
        self.active_element = element


class DummyDriver:
    def __init__(self, matches=None):
        self.matches = matches or {}
        self.page_source = '<Window><Button AutomationId="Save" Name="Save" IsEnabled="true"/></Window>'
        self.screenshots = []
        self.switch_to = DummySwitch(DummyElement())

    def find_elements(self, by, value):
        return self.matches.get((by, value), [])

    def save_screenshot(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(b"synthetic-png")
        self.screenshots.append(path)
        return True


def _scenario(**overrides):
    scenario = {
        "schema_version": "1.0.0",
        "scenario_id": "demo-editing-v1",
        "application_id": "demo-editor",
        "application_version": "1.2.3",
        "description": "Safe synthetic editing workflow",
        "workflow_class": "editing_workflow",
        "stop_on_failure": True,
        "safety": {
            "disposable_workspace": True,
            "synthetic_media_only": True,
            "source_media_immutable": True,
            "no_network_uploads": True,
            "no_publishing": True,
            "allow_ui_mutation": True,
        },
        "workflow_assertions": {
            "project_created": True,
            "synthetic_media_imported": True,
            "timeline_operation_verified": True,
            "save_reopen_verified": True,
            "export_verified": True,
        },
        "required_workflow_features": [
            "project-created",
            "media-imported",
            "timeline-edit",
            "project-reopened",
            "local-export",
        ],
        "feature_matrix": {
            "project-created": {"expected_status": "supported", "evidence_step_ids": ["assert-project"]},
            "media-imported": {"expected_status": "supported", "evidence_step_ids": ["import-media"]},
            "timeline-edit": {"expected_status": "supported", "evidence_step_ids": ["trim-clip"]},
            "project-reopened": {"expected_status": "supported", "evidence_step_ids": ["verify-project"]},
            "local-export": {"expected_status": "supported", "evidence_step_ids": ["verify-export"]},
        },
        "steps": [
            {"id": "assert-project", "action": "assert_control", "locator": {"by": "accessibility_id", "value": "workspace"}},
            {"id": "import-media", "action": "click", "locator": {"by": "accessibility_id", "value": "import"}},
            {"id": "trim-clip", "action": "click", "locator": {"by": "accessibility_id", "value": "trim"}},
            {"id": "verify-project", "action": "assert_file_exists", "path": "{project_file}", "min_size_bytes": 1},
            {"id": "verify-export", "action": "assert_media", "path": "{export}", "expected": {"min_duration_seconds": 1, "min_width": 640}},
        ],
    }
    scenario.update(overrides)
    return scenario


def _write_scenario(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    import yaml
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def test_mutating_scenario_requires_all_safety_flags():
    scenario = _scenario()
    scenario["safety"]["no_publishing"] = False
    errors = automation.validate_scenario(scenario)
    assert any("safety.no_publishing" in error for error in errors)


def test_feature_matrix_rejects_unknown_evidence_step_ids():
    scenario = _scenario()
    scenario["feature_matrix"]["local-export"]["evidence_step_ids"] = ["missing-step"]
    errors = automation.validate_scenario(scenario)
    assert any("unknown evidence step" in error for error in errors)


def test_editing_workflow_must_declare_l3_assertions():
    scenario = _scenario()
    scenario["workflow_assertions"]["save_reopen_verified"] = False
    errors = automation.validate_scenario(scenario)
    assert any("workflow_assertions.save_reopen_verified" in error for error in errors)


def test_l3_requires_every_feature_and_media_oracle(monkeypatch, tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "project.json").write_text('{"synthetic":true}', encoding="utf-8")
    (workspace / "export.mp4").write_bytes(b"synthetic-video")
    monkeypatch.setattr(automation, "_assert_media", lambda path, expected: {
        "passed": True,
        "duration_seconds": 2.0,
        "width": 1280,
        "height": 720,
        "checks": {"test": True},
        "failed_checks": [],
    })

    driver = DummyDriver({
        ("-accessibility id", "workspace"): [DummyElement()],
        ("-accessibility id", "import"): [DummyElement()],
        ("-accessibility id", "trim"): [DummyElement()],
    })
    scenario_path = tmp_path / "scenario.yaml"
    _write_scenario(scenario_path, _scenario())
    result = automation.run_scenario(
        scenario_path,
        driver,
        tmp_path / "automation",
        workspace,
        {"project_file": str(workspace / "project.json"), "export": str(workspace / "export.mp4")},
        application_id="demo-editor",
        application_version="1.2.3",
    )
    assert result["status"] == "passed"
    assert result["l3_ready"] is True
    assert result["analysis_maturity"] == "L3"
    assert result["steps_failed"] == 0
    assert not result["missing_required_features"]
    assert (tmp_path / "automation" / "steps" / "trim-clip.png").is_file()
    saved = json.loads((tmp_path / "automation" / "scenario-results.json").read_text(encoding="utf-8"))
    assert saved["conclusion_allowed"] if "conclusion_allowed" in saved else saved["l3_ready"]


def test_version_pinned_scenario_blocks_unknown_or_mismatched_version(tmp_path):
    scenario_path = tmp_path / "scenario.yaml"
    _write_scenario(scenario_path, _scenario())
    driver = DummyDriver()
    unknown = automation.run_scenario(
        scenario_path, driver, tmp_path / "out1", tmp_path / "workspace",
        application_id="demo-editor", application_version=None,
    )
    mismatch = automation.run_scenario(
        scenario_path, driver, tmp_path / "out2", tmp_path / "workspace",
        application_id="demo-editor", application_version="1.2.4",
    )
    assert unknown["status"] == "blocked"
    assert unknown["reason"] == "application_version_unavailable"
    assert mismatch["status"] == "blocked"
    assert mismatch["reason"] == "application_version_mismatch"


def test_ambiguous_locator_fails_closed_and_does_not_click(tmp_path):
    first, second = DummyElement(), DummyElement()
    driver = DummyDriver({("-accessibility id", "import"): [first, second]})
    scenario_path = tmp_path / "scenario.yaml"
    scenario = {
        "schema_version": "1.0.0",
        "scenario_id": "ambiguous-smoke",
        "application_id": "demo-editor",
        "description": "Ambiguous selector must not act",
        "steps": [
            {"id": "ambiguous-click", "action": "click", "locator": {"by": "accessibility_id", "value": "import"}}
        ],
        "safety": {
            "disposable_workspace": True,
            "synthetic_media_only": True,
            "source_media_immutable": True,
            "no_network_uploads": True,
            "no_publishing": True,
            "allow_ui_mutation": True,
        },
    }
    _write_scenario(scenario_path, scenario)
    result = automation.run_scenario(
        scenario_path, driver, tmp_path / "out", tmp_path / "workspace",
        application_id="demo-editor",
    )
    assert result["status"] == "failed"
    assert first.clicked == 0 and second.clicked == 0
    assert "matched 2" in result["steps"][0]["error"]


def test_file_assertion_cannot_escape_disposable_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    scenario_path = tmp_path / "scenario.yaml"
    scenario = {
        "schema_version": "1.0.0",
        "scenario_id": "path-escape",
        "application_id": "demo-editor",
        "description": "Path escape is blocked",
        "steps": [{"id": "bad-file", "action": "assert_file_exists", "path": "../private.txt"}],
    }
    _write_scenario(scenario_path, scenario)
    result = automation.run_scenario(
        scenario_path, DummyDriver(), tmp_path / "out", workspace,
        application_id="demo-editor",
    )
    assert result["status"] == "failed"
    assert "inside the disposable workspace" in result["steps"][0]["error"]


def test_wait_for_control_waits_until_unique_control_appears(tmp_path):
    element = DummyElement()
    calls = {"n": 0}

    class DelayedDriver(DummyDriver):
        def find_elements(self, by, value):
            calls["n"] += 1
            return [element] if calls["n"] >= 2 else []

    scenario_path = tmp_path / "scenario.yaml"
    scenario = {
        "schema_version": "1.0.0",
        "scenario_id": "wait-smoke",
        "application_id": "demo-editor",
        "description": "Wait for delayed control",
        "steps": [{
            "id": "wait-import",
            "action": "wait_for_control",
            "locator": {"by": "accessibility_id", "value": "import"},
            "timeout_seconds": 2,
        }],
    }
    _write_scenario(scenario_path, scenario)
    result = automation.run_scenario(
        scenario_path, DelayedDriver(), tmp_path / "out", tmp_path / "workspace",
        application_id="demo-editor",
    )
    assert result["status"] == "passed"
    assert calls["n"] >= 2
