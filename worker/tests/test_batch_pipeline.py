import json
import tarfile
from pathlib import Path

from scripts.batch_analyze_apks import (
    ALL_ANDROID_ENGINES,
    DEFAULT_ENGINES,
    record_unselected_engines,
    retain_engine_outputs,
)


def _write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def test_default_engine_set_includes_seven_core_plus_ghidra_and_blutter():
    assert len(DEFAULT_ENGINES) == 9
    assert DEFAULT_ENGINES[:7] == [
        "apkid", "androguard", "apkleaks", "apkeditor",
        "apktool", "jadx", "hermes-dec",
    ]
    assert set(("ghidra", "blutter")).issubset(DEFAULT_ENGINES)
    assert set(DEFAULT_ENGINES).issubset(ALL_ANDROID_ENGINES)


def test_full_raw_output_is_retained_in_tar_archive(tmp_path):
    scratch = tmp_path / "scratch" / "sample" / "engines" / "apktool"
    (scratch / "raw/decoded/res/values").mkdir(parents=True)
    (scratch / "raw/decoded/smali/com/example").mkdir(parents=True)
    (scratch / "logs").mkdir()
    (scratch / "raw/decoded/res/values/strings.xml").write_text(
        '<resources><string name="hello">world</string></resources>'
    )
    (scratch / "raw/decoded/smali/com/example/Main.smali").write_text(".class public Lcom/example/Main;")
    (scratch / "logs/command-1.stderr.txt").write_text("tool log")
    _write_json(scratch / "normalized-observations.json", [{"observed_value": "hello"}])
    _write_json(scratch / "engine-result.json", {
        "engine_id": "apktool", "status": "succeeded",
        "output_bytes": 1024, "artifact_count": 3, "artifacts": [{"path": "raw/decoded/file"}],
    })

    final = tmp_path / "outputs" / "sample" / "engines" / "apktool"
    result = retain_engine_outputs("apktool", scratch, final, {}, raw_retention="archive")
    archive_path = final / "raw-output.tar.gz"
    assert archive_path.is_file()
    assert result["raw_retention"] == "archive"
    assert result["raw_archive"] == "raw-output.tar.gz"
    assert result["raw_artifact_index"] == "raw-output-index.json"
    index = json.loads((final / "raw-output-index.json").read_text())
    assert index["files"][0]["path"] == "raw/decoded/file"
    assert (final / "normalized-observations.json").is_file()
    with tarfile.open(archive_path, "r:gz") as archive:
        names = archive.getnames()
    assert "raw/decoded/res/values/strings.xml" in names
    assert "raw/decoded/smali/com/example/Main.smali" in names
    assert "logs/command-1.stderr.txt" in names


def test_raw_output_directory_mode_retains_original_files(tmp_path):
    scratch = tmp_path / "scratch" / "sample" / "engines" / "jadx"
    (scratch / "raw/decompiled/com/example").mkdir(parents=True)
    (scratch / "raw/decompiled/com/example/Main.java").write_text("class Main {}")
    (scratch / "logs").mkdir()
    (scratch / "logs/command-1.stdout.txt").write_text("done")
    _write_json(scratch / "normalized-observations.json", [])
    _write_json(scratch / "engine-result.json", {
        "engine_id": "jadx", "status": "succeeded",
        "output_bytes": 64, "artifact_count": 2,
    })
    final = tmp_path / "outputs" / "sample" / "engines" / "jadx"
    retain_engine_outputs("jadx", scratch, final, {}, raw_retention="directory")
    assert (final / "raw/decompiled/com/example/Main.java").read_text() == "class Main {}"
    assert (final / "logs/command-1.stdout.txt").read_text() == "done"


def test_unselected_engines_are_explicit_not_selected(tmp_path):
    final = tmp_path / "outputs" / "sample"
    rows = record_unselected_engines(final, ["jadx", "ghidra"], "abc123", "run-test")
    assert rows["blutter"]["status"] == "not_selected"
    assert rows["hermes-dec"]["status"] == "not_selected"
    assert not (final / "engines/ghidra/engine-result.json").exists()


def test_compact_retention_gzips_observations_and_index(tmp_path):
    import gzip

    scratch = tmp_path / "scratch" / "sample" / "engines" / "apktool"
    (scratch / "raw/decoded/res/values").mkdir(parents=True)
    (scratch / "raw/decoded/smali/com/example").mkdir(parents=True)
    (scratch / "logs").mkdir()
    (scratch / "raw/decoded/AndroidManifest.xml").write_text("<manifest/>")
    (scratch / "raw/decoded/res/values/strings.xml").write_text("<resources/>")
    (scratch / "raw/decoded/smali/com/example/Main.smali").write_text(".class public Lcom/example/Main;")
    (scratch / "logs/command-1.stderr.txt").write_text("tool log")
    _write_json(scratch / "normalized-observations.json", [{"observed_value": "hello"}])
    _write_json(scratch / "engine-result.json", {
        "engine_id": "apktool", "status": "succeeded",
        "output_bytes": 1024, "artifact_count": 3, "artifacts": [{"path": "raw/decoded/AndroidManifest.xml"}],
    })
    final = tmp_path / "outputs" / "sample" / "engines" / "apktool"
    result = retain_engine_outputs("apktool", scratch, final, {}, raw_retention="compact")
    assert result["raw_retention"] == "compact"
    assert result["raw_archive"] is None
    assert (final / "raw/decoded/AndroidManifest.xml").is_file()
    assert not (final / "raw/decoded/smali").exists()
    obs = json.loads(gzip.decompress((final / "normalized-observations.json.gz").read_bytes()))
    idx = json.loads(gzip.decompress((final / "raw-output-index.json.gz").read_bytes()))
    assert obs[0]["observed_value"] == "hello"
    assert idx["files"][0]["path"] == "raw/decoded/AndroidManifest.xml"
