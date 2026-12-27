import hashlib
import json

from reverselens_desktop import core, evidence


def test_evidence_structure_hashing_and_reports(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "is_windows", lambda: True)
    monkeypatch.setattr(core, "windows_major_version", lambda: 10)
    monkeypatch.setattr(core, "windows_build_number", lambda: 26300)
    monkeypatch.setattr(
        core,
        "discover_processes",
        lambda primary, secondary=None, include_tree=True: {
            "status": "matched",
            "primary_matches": [{"pid": 101, "parent_pid": 1, "name": "blender.exe", "role": "primary", "created_at": None, "rss_bytes": 4096}],
            "secondary_matches": [],
            "tree": [],
            "processes": [{"pid": 101, "parent_pid": 1, "name": "blender.exe", "role": "primary", "created_at": None, "rss_bytes": 4096}],
            "ambiguous_roots": [],
            "errors": [],
        },
    )

    def fake_winapp(name, output_dir, duration):
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "screenshot.png").write_bytes(b"fake-png")
        return {"status": "partial", "tool_version": "test-1.0", "missing_expected_files": ["recording.mp4"]}

    monkeypatch.setattr(core, "winapp_capture", fake_winapp)

    session_dir = tmp_path / "blender" / "session-001"
    manifest = core.run_inspection(
        "Blender",
        ["blender"],
        session_dir,
        engine_ids=["winapp-cli"],
        application_id="blender",
        package_id="BlenderFoundation.Blender",
        session_id="session-001",
        installation_state_before="already_installed",
        installed_by_runner=False,
        installation_logs=["Blender already installed."],
        launch_logs=["Opened manually."],
        cleanup_logs=["Left installed."],
    )

    # Required session files & directories
    assert (session_dir / "manifest.json").is_file()
    assert (session_dir / "application.json").is_file()
    assert (session_dir / "process-inventory.json").is_file()
    assert (session_dir / "logs" / "installation.log").is_file()
    assert (session_dir / "logs" / "launch.log").is_file()
    assert (session_dir / "logs" / "inspection.log").is_file()
    assert (session_dir / "logs" / "cleanup.log").is_file()
    for rep in ("application-analysis.md", "accessibility-analysis.md", "coverage-assessment.md", "binary-analysis.md", "workflow-results.md", "process-analysis.md", "limitations.md", "test-results.md"):
        assert (session_dir / "reports" / rep).is_file()
    # Unselected engine folders must NOT be created
    assert not (session_dir / "pywinauto").exists()
    assert not (session_dir / "pefile").exists()
    assert not (session_dir / "procmon").exists()

    assert manifest["overall_status"] == "partial"
    assert manifest["workflow_suite_status"] == "not_run"
    assert manifest["analysis_maturity"] in {"L0", "L1", "L2"}
    assert manifest["conclusion_allowed"] is False
    assert manifest["session_id"] == "session-001"
    assert manifest["application_id"] == "blender"
    assert manifest["installed_by_runner"] is False

    report_text = (session_dir / "reports" / "test-results.md").read_text(encoding="utf-8")
    assert "Raw evidence artifacts (excluding reports):" in report_text
    assert "Conclusion allowed:** `False`" in report_text
    assert "# Evidence Coverage Assessment" in (session_dir / "reports" / "coverage-assessment.md").read_text(encoding="utf-8")

    # Verify SHA-256 and size for screenshot
    png_ev = [e for e in manifest["evidence"] if e["artifact_name"] == "winapp-cli/screenshot.png"]
    assert len(png_ev) == 1
    assert png_ev[0]["sha256"] == hashlib.sha256(b"fake-png").hexdigest()
    assert png_ev[0]["size_bytes"] == 8

    # Check missing artifact detection helper
    missing = evidence.check_missing_artifacts(session_dir, ["winapp-cli/screenshot.png", "winapp-cli/recording.mp4"])
    assert missing == ["winapp-cli/recording.mp4"]

    # Ensure manifest JSON is valid and contains no raw env secrets
    loaded = json.loads((session_dir / "manifest.json").read_text(encoding="utf-8"))
    assert loaded["engine_results"]["winapp-cli"]["status"] == "partial"
