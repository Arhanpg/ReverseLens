from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("validate_phase7", ROOT / "scripts/validate_phase7.py")
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_phase7_required_files_exist():
    assert all((ROOT / path).is_file() for path in MODULE.REQUIRED_FILES)


def test_compose_network_contract_is_valid():
    MODULE.validate_compose()


def test_workflow_is_least_privilege_and_has_required_jobs():
    MODULE.validate_workflow()


def test_human_safety_boundaries_remain_explicit():
    MODULE.validate_boundaries()


def test_validator_rejects_public_egress_for_browser_worker(monkeypatch):
    original = MODULE.yaml.safe_load

    def unsafe(value):
        data = original(value)
        data["services"]["web-capture-worker"]["networks"] = ["backend", "public-egress"]
        return data

    monkeypatch.setattr(MODULE.yaml, "safe_load", unsafe)
    with pytest.raises(ValueError, match="browser worker"):
        MODULE.validate_compose()


def test_validator_rejects_hardcoded_egress_token(monkeypatch):
    original = MODULE.yaml.safe_load

    def unsafe(value):
        data = original(value)
        data["services"]["egress-proxy"]["environment"]["REVERSE_LENS_EGRESS_PROXY_TOKEN"] = "do-not-commit"
        return data

    monkeypatch.setattr(MODULE.yaml, "safe_load", unsafe)
    with pytest.raises(ValueError, match="environment-injected"):
        MODULE.validate_compose()


def test_validator_rejects_public_egress_credentials_in_ci(tmp_path, monkeypatch):
    workflow = ROOT / ".github/workflows/phase7-validation.yml"
    original = workflow.read_text(encoding="utf-8")
    try:
        workflow.write_text(original + "\n# REVERSE_LENS_EGRESS_PROXY_TOKEN is forbidden\n", encoding="utf-8")
        with pytest.raises(ValueError, match="public egress credentials"):
            MODULE.validate_workflow()
    finally:
        workflow.write_text(original, encoding="utf-8")
