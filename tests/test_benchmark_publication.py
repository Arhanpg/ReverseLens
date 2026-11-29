import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "validate_benchmark_publication.py"
FIXTURE = ROOT / "tests" / "fixtures" / "example-benchmark-publication.json"


def test_draft_fixture_validates_without_publishing(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--input", str(FIXTURE)],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    assert result.returncode == 0
    assert "No public artifact was written" in result.stdout


def test_publication_requires_explicit_authorization_and_license_review(tmp_path):
    record = json.loads(FIXTURE.read_text())
    record.update({
        "publication_status": "ready_for_review",
        "authorization": {"confirmed": True, "basis": "written owner approval"},
        "license_review": {
            "status": "approved", "reviewer": "legal-review-demo",
            "reviewed_on": "2026-11-29", "notes": "Fixture-only approval example."
        },
        "metrics": {"coverage": 0.9},
        "private_path": "/workspace/private.apk",
    })
    source = tmp_path / "candidate.json"
    output = tmp_path / "public.json"
    source.write_text(json.dumps(record))
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--input", str(source),
         "--output", str(output), "--confirm-public"],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    public = json.loads(output.read_text())
    assert public["publication_status"] == "published"
    assert "private_path" not in public


def test_publication_fails_without_confirmation_or_license_approval(tmp_path):
    record = json.loads(FIXTURE.read_text())
    record["publication_status"] = "ready_for_review"
    source = tmp_path / "candidate.json"
    source.write_text(json.dumps(record))
    output = tmp_path / "must-not-exist.json"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--input", str(source),
         "--output", str(output)],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    assert result.returncode != 0
    assert not output.exists()


def test_publication_rejects_secret_values(tmp_path):
    record = json.loads(FIXTURE.read_text())
    record["limitations"].append("api_key=superSecretValue12345")
    source = tmp_path / "candidate.json"
    source.write_text(json.dumps(record))
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--input", str(source)],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    assert result.returncode == 2
    assert "credential-like" in result.stderr
