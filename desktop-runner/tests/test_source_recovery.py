from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
import yaml

from reverselens_desktop.source_recovery import SourceRecoveryError, extract_zip, run_source_recovery
from reverselens_desktop.source_recovery_addons import run_additional_engines
from reverselens_desktop.source_benchmark import build_benchmark, lexical_similarity


def test_source_inventory_copies_original_files_and_writes_browser(tmp_path: Path) -> None:
    app = tmp_path / "application"
    (app / "src").mkdir(parents=True)
    (app / "src" / "Main.java").write_text("class Main {}", encoding="utf-8")
    (app / "worker.py").write_text("print('hello')", encoding="utf-8")
    output = tmp_path / "report"

    result = run_source_recovery(app, output, decompile=False)

    assert result["status"] == "succeeded"
    assert result["original_source_detected"] == 2
    assert result["original_source_copied"] == 2
    assert (output / "manifest.json").is_file()
    assert (output / "file-inventory.json").is_file()
    assert (output / "source-browser.html").is_file()
    assert (output / "source-recovery.code-workspace").is_file()
    assert list((output / "recovered" / "source-files").rglob("Main.java"))


def test_zip_extraction_rejects_traversal(tmp_path: Path) -> None:
    package = tmp_path / "test.jar"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("com/example/Good.java", "class Good {}")
        archive.writestr("../outside.java", "must not escape")
        archive.writestr("C:/outside.java", "must not escape")
    output = tmp_path / "unpacked"

    result = extract_zip(package, output)

    assert result["files_extracted"] == 1
    assert (output / "com" / "example" / "Good.java").is_file()
    assert not (tmp_path / "outside.java").exists()
    assert not (output / "C:" / "outside.java").exists()
    assert result["skipped"]


def test_source_revision_metadata_records_commit_and_dirty_state(monkeypatch, tmp_path: Path) -> None:
    import subprocess
    from reverselens_desktop.source_recovery import source_revision_metadata

    (tmp_path / ".git").mkdir()
    outputs = {
        "rev-parse": "abc123def456\n",
        "branch": "feature/pilot\n",
        "status": " M desktop-runner/source_recovery.py\n?? local-notes.txt\n",
    }

    def fake_run(command, **kwargs):
        if command[1] == "rev-parse":
            stdout = outputs["rev-parse"]
        elif command[1] == "branch":
            stdout = outputs["branch"]
        else:
            stdout = outputs["status"]
        return subprocess.CompletedProcess(command, 0, stdout, "")

    monkeypatch.setattr("reverselens_desktop.source_recovery.subprocess.run", fake_run)
    result = source_revision_metadata(tmp_path)

    assert result == {
        "status": "recorded",
        "commit": "abc123def456",
        "branch": "feature/pilot",
        "working_tree_dirty": True,
        "uncommitted_entry_count": 2,
    }


def test_zip_extraction_respects_file_budget(tmp_path: Path) -> None:
    package = tmp_path / "bounded.jar"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("A.class", b"A")
        archive.writestr("B.class", b"BB")
        archive.writestr("C.class", b"CCC")
    output = tmp_path / "bounded"

    result = extract_zip(package, output, max_files=1, max_bytes=64)

    assert result["files_extracted"] == 1
    assert result["status"] == "partial"
    assert result["truncated"] is True
    assert result["limit_reason"] == "file_limit_reached"
    assert (output / "A.class").is_file()
    assert not (output / "B.class").exists()


def test_extracted_archive_members_are_inventoried_and_counted(tmp_path: Path) -> None:
    app = tmp_path / "application"
    app.mkdir()
    package = app / "library.jar"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("com/example/Widget.class", b"\xca\xfe\xba\xbe" + b"\x00" * 8)
    output = tmp_path / "report"

    result = run_source_recovery(app, output, max_files=100, max_total_mb=64, decompile=False)

    inventory = json.loads((output / "file-inventory.json").read_text(encoding="utf-8"))
    extracted_rows = [row for row in inventory if row["origin"].startswith("archive-")]
    assert result["files_inventoried"] == 2
    assert result["archive_files_extracted"] == 1
    assert result["kind_counts"]["bytecode"] == 1
    assert result["scan_completeness"]["status"] == "complete"
    assert any(row["name"] == "Widget.class" for row in extracted_rows)
    assert list((output / "extracted").rglob("Widget.class"))


def test_extracted_archive_members_reach_decompiler_inputs(monkeypatch, tmp_path: Path) -> None:
    from reverselens_desktop import source_recovery

    app = tmp_path / "application"
    app.mkdir()
    package = app / "library.jar"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("com/example/Widget.class", b"\xca\xfe\xba\xbe" + b"\x00" * 16)

    captured: list[str] = []

    def fake_decompile(files, output_dir, tools, native, *, primary_process_names=None):
        captured.extend(path.name for path in files)
        return {
            "fake-jvm": {
                "status": "unavailable",
                "inputs_detected": sum(path.suffix.lower() == ".class" for path in files),
                "inputs_attempted": 0,
                "results": [],
            }
        }

    monkeypatch.setattr(source_recovery, "_tools", lambda: {})
    monkeypatch.setattr(source_recovery, "_decompile", fake_decompile)

    result = run_source_recovery(
        app,
        tmp_path / "report",
        max_files=100,
        max_total_mb=64,
        decompile=True,
    )

    assert "Widget.class" in captured
    assert result["archive_files_extracted"] == 1
    assert result["reconstruction_status"] == "blocked_missing_dependencies"
    assert result["reconstruction"]["engines_applicable"] == 1


def test_archive_extraction_uses_remaining_batch_file_budget(tmp_path: Path) -> None:
    app = tmp_path / "application"
    app.mkdir()
    package = app / "library.jar"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("A.class", b"A")
        archive.writestr("B.class", b"B")
        archive.writestr("C.class", b"C")
    output = tmp_path / "report"

    result = run_source_recovery(app, output, max_files=2, max_total_mb=64, decompile=False)

    assert result["files_inventoried"] == 2
    assert result["archive_files_extracted"] == 1
    assert result["scan_completeness"]["status"] == "partial"
    assert result["scan_completeness"]["scan_limit_reached"] is True
    assert "archive_file_limit_reached" in result["scan_completeness"]["limit_markers"]


def test_reconstruction_status_reports_missing_compatible_tools(monkeypatch, tmp_path: Path) -> None:
    from reverselens_desktop import source_recovery

    app = tmp_path / "application"
    app.mkdir()
    (app / "Main.class").write_bytes(b"\xca\xfe\xba\xbe" + b"\x00" * 32)
    unavailable_tools = {
        "ilspy": None, "jadx": None, "asar": None, "pycdc": None, "rizin": None,
        "apktool": None, "pylingual": None, "pyinstxtractor-ng": None, "reko": None,
        "die": None, "floss": None, "capa": None, "java": None,
        "vineflower": None, "cfr": None, "procyon": None, "angr": None, "ghidra": None,
    }
    monkeypatch.setattr(source_recovery, "_tools", lambda: unavailable_tools)

    result = run_source_recovery(app, tmp_path / "report", max_files=100, max_total_mb=64)

    assert result["reconstructed_source_files"] == 0
    assert result["reconstruction_status"] == "blocked_missing_dependencies"
    assert result["reconstruction"]["engines_applicable"] >= 1
    assert result["reconstruction"]["engines_ready"] == 0
    assert result["scan_completeness"]["status"] == "complete"


def test_output_cannot_be_inside_application(tmp_path: Path) -> None:
    app = tmp_path / "application"
    app.mkdir()
    with pytest.raises(SourceRecoveryError, match="outside"):
        run_source_recovery(app, app / "output", decompile=False)


def test_invalid_scan_limits_are_rejected(tmp_path: Path) -> None:
    app = tmp_path / "application"
    app.mkdir()
    with pytest.raises(SourceRecoveryError, match="safe range"):
        run_source_recovery(app, tmp_path / "report", max_total_mb=1, decompile=False)


def test_archive_count_cap_marks_scan_partial(tmp_path: Path) -> None:
    app = tmp_path / "application"
    app.mkdir()
    for index in range(41):
        package = app / f"library-{index:02d}.jar"
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr(f"pkg/Item{index}.class", b"\xca\xfe\xba\xbe")

    result = run_source_recovery(
        app,
        tmp_path / "report",
        max_files=200,
        max_total_mb=64,
        decompile=False,
    )

    assert result["archive_files_extracted"] == 40
    assert result["scan_completeness"]["status"] == "partial"
    assert "archive_count_limit_reached" in result["scan_completeness"]["limit_markers"]


def test_embedded_source_map_content_is_materialized(tmp_path: Path) -> None:
    app = tmp_path / "electron-app"
    app.mkdir()
    source_map = {
        "version": 3,
        "sources": ["webpack:///src/App.ts", "../src/utils.ts"],
        "sourcesContent": ["export const app = true;", "export const util = 1;"],
    }
    (app / "bundle.js.map").write_text(json.dumps(source_map), encoding="utf-8")
    output = tmp_path / "report"

    result = run_source_recovery(app, output, decompile=False)

    assert result["source_maps"]["embedded_source_files_written"] == 2
    written = list((output / "recovered" / "source-maps").rglob("*.ts"))
    assert len(written) == 2
    assert any("export const app = true;" in path.read_text(encoding="utf-8") for path in written)
    assert any("export const util = 1;" in path.read_text(encoding="utf-8") for path in written)


def test_six_additional_engine_adapters_are_catalogued() -> None:
    catalog_path = Path(__file__).parents[1] / "config" / "source_engines.yaml"
    catalog = yaml.safe_load(catalog_path.read_text(encoding="utf-8"))
    entries = {row["engine_id"]: row for row in catalog["engines"]}
    expected = {"apktool", "procyon", "pylingual", "pyinstxtractor-ng", "angr", "reko"}
    assert expected.issubset(entries)
    assert len(entries) == len(catalog["engines"]), "source engine IDs must be unique"
    assert all(entries[engine]["status"] == "integrated_optional" for engine in expected)
    assert entries["angr"]["python_modules"] == ["angr"]
    assert entries["pylingual"]["repository"].endswith("/pylingual")


def test_additional_engines_fail_closed_when_optional_tools_are_missing(tmp_path: Path) -> None:
    files = []
    for name in ("test.apk", "test.jar", "test.class", "test.pyc", "test.exe", "test.dll"):
        path = tmp_path / name
        path.write_bytes(b"synthetic fixture")
        files.append(path)

    report = run_additional_engines(files, tmp_path / "out", {}, native=True)

    for engine_id in ("apktool", "procyon", "pylingual", "pyinstxtractor-ng", "angr", "reko"):
        assert report[engine_id]["status"] == "unavailable"
        assert report[engine_id]["inputs_attempted"] == 0


def test_benchmark_token_similarity_is_whitespace_independent(tmp_path: Path) -> None:
    reference = tmp_path / "reference"
    output = tmp_path / "output"
    reference.mkdir()
    output.mkdir()
    (reference / "Main.java").write_text("class Main { int add(int a, int b) { return a + b; } }", encoding="utf-8")
    (output / "Main.java").write_text("class Main{int add(int a,int b){return a+b;}}", encoding="utf-8")

    score = lexical_similarity([output / "Main.java"], reference)

    assert score["status"] == "scored"
    assert score["precision"] == 1.0
    assert score["recall"] == 1.0
    assert score["f1"] == 1.0
    assert "semantic correctness" in score["interpretation"]


def test_benchmark_marks_unmeasured_runtime_and_ground_truth_explicitly(tmp_path: Path) -> None:
    report = build_benchmark(
        {
            "input": "sample.exe",
            "status": "partial",
            "archive_files_extracted": 3,
            "archive_bytes_extracted": 1234,
            "reconstructed_source_files": 0,
            "reconstruction_status": "blocked_missing_dependencies",
            "reconstruction": {"engines_applicable": 1, "engines_ready": 0, "engines_unavailable": 1},
            "scan_completeness": {"status": "partial", "scan_limit_reached": True},
            "decompilers": {
                "legacy-engine": {"status": "succeeded", "results": [{"output": str(tmp_path)}]}
            },
        },
        tmp_path,
    )
    assert report["engines"][0]["duration_seconds"] is None
    assert report["engines"][0]["ground_truth_lexical_similarity"]["status"] == "not_measured"
    assert report["archive_files_extracted"] == 3
    assert report["archive_bytes_extracted"] == 1234
    assert report["reconstruction_status"] == "blocked_missing_dependencies"
    assert report["scan_completeness"]["status"] == "partial"


def test_extensionless_elf_binary_is_classified_for_native_analysis(tmp_path: Path) -> None:
    from reverselens_desktop.source_recovery import _kind

    binary = tmp_path / "native-program"
    binary.write_bytes(b"\x7fELF" + b"\x00" * 28)
    assert _kind(binary) == "native-binary"


def test_additional_native_engines_detect_extensionless_elf(tmp_path: Path) -> None:
    from reverselens_desktop.source_recovery_addons import run_additional_engines

    binary = tmp_path / "linux-program"
    binary.write_bytes(b"\x7fELF" + b"\x00" * 28)
    library = tmp_path / "module.dll"
    library.write_bytes(b"MZ" + b"\x00" * 30)
    report = run_additional_engines([binary, library], tmp_path / "out", {}, native=True)

    assert report["angr"]["inputs_detected"] == 2
    assert report["reko"]["inputs_detected"] == 2
    assert report["pyinstxtractor-ng"]["inputs_detected"] == 1

def test_benchmark_rejects_overlapping_ground_truth_and_output(tmp_path: Path) -> None:
    from reverselens_desktop.source_benchmark import build_benchmark

    ground_truth = tmp_path / "ground-truth"
    ground_truth.mkdir()
    output_inside_ground_truth = ground_truth / "reports"
    with pytest.raises(SourceRecoveryError, match="must not overlap"):
        build_benchmark(
            {"decompilers": {}},
            output_inside_ground_truth,
            ground_truth=ground_truth,
        )


def test_source_benchmark_refuses_reused_output_with_stale_files(tmp_path: Path) -> None:
    from reverselens_desktop.source_benchmark import run_source_benchmark

    app = tmp_path / "app"
    app.mkdir()
    output = tmp_path / "benchmark"
    (output / "source-recovery").mkdir(parents=True)
    (output / "source-recovery" / "old-result.py").write_text("stale = True", encoding="utf-8")

    with pytest.raises(SourceRecoveryError, match="Use a fresh --out directory"):
        run_source_benchmark(app, output)
