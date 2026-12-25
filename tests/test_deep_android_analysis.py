import json
import tarfile
from pathlib import Path

from scripts.deep_static_analysis import analyze_app
from scripts.adb_capture_session import (
    classify_event,
    extract_ad_ui_candidates,
    frequency_summary,
    redact_log_line,
)


def _tar_add_text(archive: tarfile.TarFile, name: str, value: str) -> None:
    import io
    data = value.encode("utf-8")
    info = tarfile.TarInfo(name)
    info.size = len(data)
    archive.addfile(info, io.BytesIO(data))


def test_deep_static_scan_indexes_source_ads_models_and_ghidra(tmp_path):
    app = tmp_path / "Example_Game"
    (app / "engines/jadx").mkdir(parents=True)
    (app / "engines/apktool").mkdir(parents=True)
    (app / "engines/ghidra").mkdir(parents=True)
    (app / "run-manifest.json").write_text(json.dumps({
        "engines": {
            "jadx": {"status": "succeeded"},
            "apktool": {"status": "succeeded"},
            "ghidra": {"status": "succeeded"},
            "blutter": {"status": "incompatible"},
        }
    }), encoding="utf-8")

    java_source = """
        package com.example.game;
        class RewardController {
            void requestReward() {
                RewardedAd.load(context, unitId, callback);
                onUserEarnedReward();
            }
        }
    """
    ghidra_doc = {
        "schema_version": "1.0.0",
        "binary_name": "libgame.so",
        "language_id": "AARCH64:LE:64:v8A",
        "functions": [{
            "name": "reward_ad_handler", "entry": "1000",
            "pseudocode": "RewardedAd.load(); onAdImpression();"
        }],
        "call_edges": [{"caller": "1000", "callee": "2000"}],
        "limits": {"max_functions": 10000}
    }
    with tarfile.open(app / "engines/jadx/raw-output.tar.gz", "w:gz") as archive:
        _tar_add_text(archive, "raw/decompiled/com/example/RewardController.java", java_source)
    with tarfile.open(app / "engines/apktool/raw-output.tar.gz", "w:gz") as archive:
        _tar_add_text(archive, "raw/assets/ai/reward_model.tflite", "xxxxTFL3synthetic-model-payload")
        _tar_add_text(archive, "raw/lib/arm64-v8a/libgame.so",
                      "ELF TensorFlowLite Interpreter.run")
    with tarfile.open(app / "engines/ghidra/raw-output.tar.gz", "w:gz") as archive:
        _tar_add_text(archive, "raw/ghidra-export/libgame.so.json", json.dumps(ghidra_doc))

    summary = analyze_app(app)
    assert summary["java_source"]["java_like_source_file_count"] == 1
    assert summary["ad_static_analysis"]["candidate_callsite_count"] >= 2
    assert summary["local_model_analysis"]["model_artifact_candidates"] == 1
    assert summary["local_model_analysis"]["inference_runtime_references"] >= 1
    assert len(summary["native_analysis"]["binary_exports"]) == 1
    assert (app / "deep-analysis/ad-callsite-candidates.csv").is_file()
    assert (app / "deep-analysis/model-artifact-candidates.csv").is_file()
    assert (app / "deep-analysis/native-function-index.csv").is_file()
    assert "do not prove" in summary["ad_static_analysis"]["note"]
    # Native libraries are not misclassified as serialized model files.
    model_csv = (app / "deep-analysis/model-artifact-candidates.csv").read_text(encoding="utf-8")
    assert "libgame.so" not in model_csv
    assert "sha256" in model_csv.splitlines()[0]
    assert len(model_csv.splitlines()[1].split(",")[3]) == 64


def test_ad_log_events_are_classified_and_summarized_by_state():
    assert classify_event("I/Ads: onAdImpression adapter=AdMob") == ("impression", "onAdImpression")
    assert classify_event("I/Game: player completed a level") is None
    rows = [
        {"state": "rewarded_offer", "event_type": "loaded", "epoch_seconds": 100.0},
        {"state": "rewarded_offer", "event_type": "loaded", "epoch_seconds": 120.0},
        {"state": "rewarded_offer", "event_type": "impression", "epoch_seconds": 122.0},
    ]
    summary = frequency_summary(rows)
    loaded = next(row for row in summary["groups"] if row["event_type"] == "loaded")
    assert loaded["count"] == 2
    assert loaded["mean_interval_seconds"] == 20.0


def test_ui_hierarchy_exposes_ad_affordance_bounds_and_redacts_log_secrets():
    xml = b"""<hierarchy><node text="Watch video for reward" content-desc=""
      resource-id="com.example:id/rewarded_ad_button" class="android.widget.Button"
      bounds="[40,100][360,180]" clickable="true" enabled="true" /></hierarchy>"""
    rows = extract_ad_ui_candidates(xml, "rewarded_offer", "checkpoint-01")
    assert len(rows) == 1
    assert rows[0]["bounds"] == "[40,100][360,180]"
    assert rows[0]["clickable"] == "true"
    redacted = redact_log_line("Ads request https://example.test/load?token=secretvalue api_key=ABCDEF123456")
    assert "secretvalue" not in redacted
    assert "ABCDEF123456" not in redacted
