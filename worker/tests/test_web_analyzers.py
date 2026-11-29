import json
from pathlib import Path

from reverselens_worker.web_analyzers import _safe_inputs, run_offline_web_analyzers


def test_safe_inputs_rejects_symlinks_and_out_of_tree_assets(tmp_path: Path):
    root = tmp_path / "engines" / "playwright"
    responses = root / "responses"
    responses.mkdir(parents=True)
    good = responses / "good.js"
    good.write_text("export const safe = true;")
    outside = tmp_path / "outside.js"
    outside.write_text("export const external = true;")
    (responses / "linked.js").symlink_to(outside)
    assert _safe_inputs(root) == [good.resolve()]


def test_offline_analyzer_pipeline_reports_unavailable_tools_without_network(tmp_path: Path, monkeypatch):
    import reverselens_worker.web_analyzers as analyzers
    engine = tmp_path / "engines" / "playwright"
    (engine / "responses").mkdir(parents=True)
    (engine / "responses" / "bundle.js").write_text("export const value = 1;")
    output = engine / "analysis"

    monkeypatch.setenv("REVERSE_LENS_WEB_TOOLS", str(tmp_path / "empty-tools"))
    monkeypatch.setattr(analyzers.shutil, "which", lambda *args, **kwargs: None)

    def forbidden_run(*args, **kwargs):
        raise AssertionError("No subprocess should start without an installed local tool")

    monkeypatch.setattr(analyzers.subprocess, "Popen", forbidden_run)
    manifest = run_offline_web_analyzers(engine, [], [], output)
    assert manifest["analysis_mode"] == "offline_captured_artifacts_only"
    assert manifest["network_access"] is False
    assert manifest["input_asset_count"] == 1
    for name in ("wappalyzergo", "retirejs", "webcrack", "wakaru", "oxc"):
        assert manifest["tools"][name]["status"] == "unavailable"
    assert json.loads((output / "analysis-manifest.json").read_text()) == manifest
