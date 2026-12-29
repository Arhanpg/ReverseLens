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

    def fake_decompile(files, output_dir, tools, native, *, primary_process_names=None, max_engine_inputs=1000, max_native_inputs=12):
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

def test_benchmark_marks_zero_byte_or_json_only_output_as_no_usable_source(tmp_path: Path) -> None:
    from reverselens_desktop.source_benchmark import _aggregate_engine

    output = tmp_path / "engine-output"
    output.mkdir()
    (output / "engine-result.json").write_text('{"status":"ok"}', encoding="utf-8")
    (output / "empty.py").write_bytes(b"")

    row = _aggregate_engine(
        "fake-native",
        {
            "status": "succeeded",
            "inputs_detected": 1,
            "results": [{
                "input": "Editor.exe",
                "status": "succeeded",
                "output": str(output),
                "duration_seconds": 0.1,
            }],
        },
        None,
    )

    assert row["quality_status"] == "evidence_only"
    assert row["source_files_emitted"] == 0
    assert row["evidence_files_emitted"] == 1
    assert row["inputs_with_usable_output"] == 1


def test_benchmark_downgrades_success_without_nonempty_output(tmp_path: Path) -> None:
    from reverselens_desktop.source_benchmark import _aggregate_engine

    output = tmp_path / "empty-output"
    output.mkdir()
    (output / "empty.py").write_bytes(b"")

    row = _aggregate_engine(
        "fake-java",
        {
            "status": "succeeded",
            "inputs_detected": 1,
            "results": [{
                "input": "Main.class",
                "status": "succeeded",
                "output": str(output),
            }],
        },
        None,
    )

    assert row["quality_status"] == "empty"
    assert row["inputs_with_no_usable_output"] == 1
    assert row["source_files_emitted"] == 0


def test_benchmark_aggregates_mixed_per_input_output_as_partial(tmp_path: Path) -> None:
    from reverselens_desktop.source_benchmark import _aggregate_engine

    recovered = tmp_path / "recovered"
    empty = tmp_path / "empty"
    recovered.mkdir()
    empty.mkdir()
    (recovered / "Main.java").write_text("class Main {}", encoding="utf-8")
    (empty / "empty.java").write_bytes(b"")

    row = _aggregate_engine(
        "vineflower",
        {
            "status": "succeeded",
            "inputs_detected": 2,
            "results": [
                {"input": "A.class", "status": "succeeded", "output": str(recovered)},
                {"input": "B.class", "status": "empty", "output": str(empty)},
            ],
        },
        None,
    )

    assert row["quality_status"] == "partial_output"
    assert row["inputs_with_usable_output"] == 1
    assert row["inputs_with_no_usable_output"] == 1
    assert row["source_files_emitted"] == 1

def test_project_inspector_parses_mlt_and_osp_without_modifying_inputs(tmp_path: Path) -> None:
    from reverselens_desktop.video_project_inspection import inspect_video_projects

    samples = tmp_path / "samples"
    samples.mkdir()
    mlt = samples / "timeline.mlt"
    mlt.write_text(
        '<mlt><producer id="p1"/><playlist id="playlist1"><entry producer="p1"/></playlist>'
        '<tractor id="main"><track producer="playlist1"/><transition id="t1"/></tractor></mlt>',
        encoding="utf-8",
    )
    osp = samples / "project.osp"
    osp.write_text(json.dumps({
        "clips": [{"id": "clip-1"}],
        "layers": [{"id": "layer-1"}],
        "effects": [{"id": "effect-1"}],
    }), encoding="utf-8")
    before = {path.name: path.read_bytes() for path in (mlt, osp)}

    report = inspect_video_projects(samples, tmp_path / "report")

    assert report["status"] == "succeeded"
    assert report["parsed"] == 2
    by_name = {row["file"]: row for row in report["reports"]}
    assert by_name["timeline.mlt"]["element_counts"]["producer"] == 1
    assert by_name["project.osp"]["project_feature_counts"]["clips"] == 1
    assert {path.name: path.read_bytes() for path in (mlt, osp)} == before
    assert (tmp_path / "report" / "project-format-inspection.json").is_file()


def test_project_inspector_identifies_gzipped_prproj_and_blend_header(tmp_path: Path) -> None:
    import gzip
    from reverselens_desktop.video_project_inspection import inspect_video_projects

    samples = tmp_path / "samples"
    samples.mkdir()
    prproj = samples / "sample.prproj"
    prproj.write_bytes(gzip.compress(b"<PremiereData><Sequence/><Clip/></PremiereData>"))
    blend = samples / "sample.blend"
    blend.write_bytes(b"BLENDER" + b"305" + b"v" + b"\x00" * 32)

    report = inspect_video_projects(samples, tmp_path / "report")
    by_name = {row["file"]: row for row in report["reports"]}

    assert by_name["sample.prproj"]["status"] == "parsed"
    assert by_name["sample.prproj"]["container"] == "gzip"
    assert by_name["sample.blend"]["status"] == "identified"
    assert by_name["sample.blend"]["blender_version_bytes"] == "305"


def test_project_inspector_summarizes_drp_without_extracting_archive(tmp_path: Path) -> None:
    import zipfile
    from reverselens_desktop.video_project_inspection import inspect_video_projects

    samples = tmp_path / "samples"
    samples.mkdir()
    project = samples / "sample.drp"
    with zipfile.ZipFile(project, "w") as archive:
        archive.writestr("Project.xml", "<Project/>")
        archive.writestr("Media/clip.mov", b"not-real-media")

    report = inspect_video_projects(project, tmp_path / "report")
    row = report["reports"][0]

    assert row["parser"] == "zip-container"
    assert row["member_count"] == 2
    assert row["archive_extracted"] is False
    assert row["member_names_disclosed"] is False


def test_project_inspector_treats_unknown_wfp_as_opaque(tmp_path: Path) -> None:
    from reverselens_desktop.video_project_inspection import inspect_video_projects

    samples = tmp_path / "samples"
    samples.mkdir()
    sample = samples / "sample.wfp"
    sample.write_bytes(b"private-project-format\x00\x01")
    report = inspect_video_projects(sample, tmp_path / "report")
    assert report["reports"][0]["status"] == "opaque"


def test_project_inspector_rejects_nested_output_and_oversize_inputs(tmp_path: Path) -> None:
    from reverselens_desktop.video_project_inspection import (
        VideoProjectInspectionError, inspect_video_projects,
    )

    sample_root = tmp_path / "samples"
    sample_root.mkdir()
    (sample_root / "large.osp").write_text("x" * 2048, encoding="utf-8")
    with pytest.raises(VideoProjectInspectionError, match="outside"):
        inspect_video_projects(sample_root, sample_root / "report", max_bytes=1024)
    report = inspect_video_projects(sample_root, tmp_path / "report", max_bytes=1024)
    assert report["reports"][0]["status"] == "skipped_oversize"


def test_project_inspector_cli_is_registered() -> None:
    from reverselens_desktop.cli import build_parser

    args = build_parser().parse_args([
        "project-inspect", "--path", "sample.osp", "--out", "reports"
    ])
    assert args.command == "project-inspect"
    assert args.max_files == 1000


def test_native_pseudocode_is_counted_as_evidence_not_recovered_source(tmp_path: Path) -> None:
    from reverselens_desktop.source_benchmark import _aggregate_engine

    output = tmp_path / "ghidra"
    output.mkdir()
    (output / "entry.c").write_text("/* pseudocode */ int main() { return 0; }", encoding="utf-8")
    (output / "functions.json").write_text('{"functions": 1}', encoding="utf-8")

    row = _aggregate_engine(
        "ghidra",
        {
            "status": "succeeded",
            "inputs_detected": 1,
            "results": [{
                "input": "Editor.exe",
                "status": "succeeded",
                "output": str(output),
            }],
        },
        None,
    )

    assert row["quality_status"] == "evidence_only"
    assert row["source_files_emitted"] == 0
    assert row["pseudocode_files_emitted"] == 1
    assert row["evidence_files_emitted"] == 2


def test_additional_engine_budget_reports_omitted_apks(monkeypatch, tmp_path: Path) -> None:
    from reverselens_desktop import source_recovery_addons

    apks = []
    for name in ("first.apk", "second.apk", "third.apk"):
        path = tmp_path / name
        path.write_bytes(b"synthetic-apk")
        apks.append(path)

    def fake_run(command, *, timeout=300, cwd=None):
        target = Path(command[command.index("-o") + 1])
        target.mkdir(parents=True, exist_ok=True)
        (target / "classes.smali").write_text(".class public LFixture;", encoding="utf-8")
        return {
            "return_code": 0,
            "stdout": "",
            "stderr": "",
            "duration_seconds": 0.01,
        }

    monkeypatch.setattr(source_recovery_addons, "_run", fake_run)
    report = source_recovery_addons.run_additional_engines(
        apks, tmp_path / "out", {"apktool": "apktool"}, max_engine_inputs=2
    )

    assert report["apktool"]["status"] == "partial"
    assert report["apktool"]["inputs_detected"] == 3
    assert report["apktool"]["inputs_attempted"] == 2
    assert report["apktool"]["inputs_omitted"] == 1
    assert report["apktool"]["input_limit"] == 2


def test_source_extract_cli_exposes_explicit_engine_budgets() -> None:
    from reverselens_desktop.cli import build_parser

    args = build_parser().parse_args([
        "source-extract", "--path", "C:/Apps/Editor", "--out", "C:/Reports/run"
    ])

    assert args.max_engine_inputs == 1000
    assert args.max_native_inputs == 12


def test_source_recovery_rejects_invalid_per_engine_budget(tmp_path: Path) -> None:
    app = tmp_path / "app"
    app.mkdir()
    with pytest.raises(SourceRecoveryError, match="Per-engine input limit"):
        run_source_recovery(app, tmp_path / "report", max_engine_inputs=0)


def test_native_triage_budget_reports_omitted_binaries(monkeypatch, tmp_path: Path) -> None:
    from reverselens_desktop.source_recovery import _triage

    files = []
    for name in ("Editor.exe", "Renderer.exe", "Helper.dll"):
        path = tmp_path / name
        path.write_bytes(b"MZ synthetic fixture")
        files.append(path)

    def fake_run(command, timeout=300):
        return {
            "code": 0,
            "stdout": '{"triage": "fixture"}',
            "stderr": "",
            "duration_seconds": 0.01,
        }

    monkeypatch.setattr("reverselens_desktop.source_recovery._run", fake_run)
    report = _triage(
        files,
        tmp_path / "reports",
        {"die": "die"},
        max_native_inputs=1,
    )

    assert report["die"]["status"] == "partial"
    assert report["die"]["inputs_detected"] == 3
    assert report["die"]["inputs_attempted"] == 1
    assert report["die"]["inputs_omitted"] == 2
    assert report["die"]["input_limit"] == 1


def test_project_inspector_supports_blender5_zstd_and_17byte_header_and_classic(tmp_path: Path) -> None:
    from reverselens_desktop.video_project_inspection import inspect_video_projects

    samples = tmp_path / "samples"
    samples.mkdir()
    uncompressed_v5 = samples / "v5_raw.blend"
    uncompressed_v5.write_bytes(b"BLENDER17-01v0503REND\x00\x00\x00")
    classic_v4 = samples / "v4_classic.blend"
    classic_v4.write_bytes(b"BLENDER-v402REND\x00\x00\x00")
    try:
        from compression import zstd
        zstd_v5 = samples / "v5_zstd.blend"
        zstd_v5.write_bytes(zstd.compress(b"BLENDER17-01v0503REND\x00\x00\x00"))
        has_zstd = True
    except ImportError:
        has_zstd = False

    report = inspect_video_projects(samples, tmp_path / "report")
    by_name = {row["file"]: row for row in report["reports"]}

    assert by_name["v5_raw.blend"]["status"] == "identified"
    assert by_name["v5_raw.blend"]["blender_version_bytes"] == "0503"
    assert by_name["v5_raw.blend"]["blender_header_format"] == "blender-5-17byte"
    assert by_name["v4_classic.blend"]["status"] == "identified"
    assert by_name["v4_classic.blend"]["blender_version_bytes"] == "402"
    assert by_name["v4_classic.blend"]["blender_header_format"] == "blender-classic-12byte"
    if has_zstd:
        assert by_name["v5_zstd.blend"]["status"] == "identified"
        assert by_name["v5_zstd.blend"]["container"] == "zstd"
        assert by_name["v5_zstd.blend"]["blender_version_bytes"] == "0503"
        assert by_name["v5_zstd.blend"]["blender_header_format"] == "blender-5-17byte"


def test_project_inspector_normalizes_mlt_singular_tags_and_md_summary(tmp_path: Path) -> None:
    from reverselens_desktop.video_project_inspection import inspect_video_projects

    samples = tmp_path / "samples"
    samples.mkdir()
    (samples / "timeline.mlt").write_text(
        '<mlt><producer id="p1"/><playlist id="pl1"/><tractor id="tr0">'
        '<track producer="pl1"/><transition id="t1"/><filter id="f1"/></tractor></mlt>',
        encoding="utf-8",
    )
    (samples / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n", encoding="utf-8")
    (samples / "edit.edl").write_text("TITLE: T\n001 AX V C 00:00:00:00 00:00:01:00 00:00:00:00 00:00:01:00\n", encoding="utf-8")

    out = tmp_path / "report"
    report = inspect_video_projects(samples, out)
    by_name = {row["file"]: row for row in report["reports"]}

    assert by_name["timeline.mlt"]["project_feature_counts"] == {
        "filters": 1,
        "playlists": 1,
        "producers": 1,
        "tracks": 1,
        "tractors": 1,
        "transitions": 1,
    }
    md = (out / "project-format-inspection.md").read_text(encoding="utf-8")
    assert '"cue_count": 1' in md
    assert '"event_count": 1' in md


def test_source_recovery_excludes_source_maps_from_copied_source_and_asar_from_reconstructed(
    monkeypatch, tmp_path: Path
) -> None:
    app = tmp_path / "electron_app"
    app.mkdir()
    (app / "index.js").write_text("console.log('orig');\n", encoding="utf-8")
    (app / "index.js.map").write_text('{"version":3,"sources":[],"mappings":""}', encoding="utf-8")
    (app / "app.asar").write_bytes(b"\x04\x00\x00\x00")
    out = tmp_path / "out"

    def fake_run(cmd, timeout=300):
        dest = Path(cmd[3])
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "bundle.js").write_text("console.log('from-asar');\n", encoding="utf-8")
        (dest / "meta.json").write_text('{"name":"demo"}', encoding="utf-8")
        return {"code": 0, "stdout": "", "stderr": "", "duration_seconds": 0.01}

    monkeypatch.setattr("reverselens_desktop.source_recovery._run", fake_run)
    monkeypatch.setattr(
        "reverselens_desktop.source_recovery._tools",
        lambda: {
            "ilspy": None, "jadx": None, "vineflower": None, "cfr": None,
            "pycdc": None, "asar": "fake-asar", "ghidra": None, "rizin": None,
            "java": None, "die": None, "floss": None, "capa": None,
            "apktool": None, "procyon": None, "pylingual": None,
            "pyinstxtractor-ng": None, "angr": None, "reko": None,
        },
    )

    result = run_source_recovery(app, out, decompile=True)

    assert result["status"] == "succeeded"
    assert result["original_source_copied"] == result["original_source_detected"]
    assert result["source_maps_copied"] == 1
    assert result["reconstructed_source_files"] == 0
    assert result["asar_extracted_files"] == 2
    assert result["asar_extracted_source_files"] == 1
    assert result["reconstruction_status"] == "package_extracted"


def test_reko_stages_disposable_copy_and_preserves_input_dir(monkeypatch, tmp_path: Path) -> None:
    app = tmp_path / "app"
    app.mkdir()
    exe = app / "sample.exe"
    exe.write_bytes(b"MZ" + b"\x00" * 64)
    out = tmp_path / "report"

    def fake_run(command, *, timeout=300, cwd=None):
        staged = Path(command[2])
        assert staged.parent != app
        assert staged.is_file()
        reko_dir = staged.with_suffix(".reko")
        reko_dir.mkdir(parents=True, exist_ok=True)
        (reko_dir / "sample_text.c").write_text("int fn(void) { return 1; }\n", encoding="utf-8")
        return {"return_code": 0, "stdout": "decompiled ok\n", "stderr": "", "duration_seconds": 0.01}

    monkeypatch.setattr("reverselens_desktop.source_recovery_addons._run", fake_run)
    report = run_additional_engines([exe], out, {"reko": "fake-reko"}, native=True)

    assert report["reko"]["status"] == "succeeded"
    assert report["reko"]["results"][0]["c_source_count"] == 1
    assert not (app / "sample.reko").exists()
    assert not (Path(report["reko"]["results"][0]["output"]) / "sample.exe").exists()
