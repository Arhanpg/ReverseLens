from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from reverselens_desktop.source_recovery import SourceRecoveryError, extract_zip, run_source_recovery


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


def test_embedded_source_map_content_is_materialized(tmp_path: Path) -> None:
    app = tmp_path / "electron-app"
    app.mkdir()
    source_map = {
        "version": 3,
        "sources": ["webpack:///src/App.ts", "../src/utils.ts"],
        "sourcesContent": ["export const app = true;", "export const util = 1;"],
    }
    import json
    (app / "bundle.js.map").write_text(json.dumps(source_map), encoding="utf-8")
    output = tmp_path / "report"

    result = run_source_recovery(app, output, decompile=False)

    assert result["source_maps"]["embedded_source_files_written"] == 2
    written = list((output / "recovered" / "source-maps").rglob("*.ts"))
    assert len(written) == 2
    assert any("export const app = true;" in path.read_text(encoding="utf-8") for path in written)
    assert any("export const util = 1;" in path.read_text(encoding="utf-8") for path in written)
