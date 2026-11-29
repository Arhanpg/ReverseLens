import hashlib
import os
import stat
import zipfile
from pathlib import Path

import pytest

from reverselens_worker.security import (
    delete_tree_safely,
    extract_apks_safely,
    inspect_zip_archive,
    inventory_files,
    safe_workspace_path,
    sha256_file,
)


def test_workspace_path_rejects_traversal(tmp_path):
    with pytest.raises(ValueError):
        safe_workspace_path(tmp_path, "../escape.txt")


def test_workspace_path_accepts_normal_relative_path(tmp_path):
    assert safe_workspace_path(tmp_path, "android/target/run/file.apk") == (tmp_path / "android/target/run/file.apk").resolve()


def test_workspace_path_rejects_windows_and_nul_separators(tmp_path):
    for value in (r"..\escape", r"C:\Windows\system.ini", "file\x00.apk"):
        with pytest.raises(ValueError):
            safe_workspace_path(tmp_path, value)


def test_sha256_and_inventory(tmp_path):
    sample = tmp_path / "sample.txt"
    sample.write_text("reverse lens")
    assert sha256_file(sample) == hashlib.sha256(b"reverse lens").hexdigest()
    assert inventory_files(tmp_path)[0]["path"] == "sample.txt"


def test_inventory_skips_symlinks(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("not workspace data")
    (root / "linked.txt").symlink_to(outside)
    assert inventory_files(root) == []


def test_apks_extracts_split_apks_safely(tmp_path):
    archive = tmp_path / "sample.apks"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("splits/base-master.apk", b"base")
        zf.writestr("splits/config.en.apk", b"locale")
    items = extract_apks_safely(archive, tmp_path / "out")
    assert len(items) == 2
    assert (tmp_path / "out/splits/base-master.apk").read_bytes() == b"base"


@pytest.mark.parametrize("name", ["../outside.apk", "/absolute.apk", r"..\outside.apk", "C:/outside.apk"])
def test_apks_rejects_path_traversal_and_absolute_paths(tmp_path, name):
    archive = tmp_path / "unsafe.apks"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(name, b"bad")
    with pytest.raises(ValueError):
        extract_apks_safely(archive, tmp_path / "out")


def test_zip_rejects_duplicate_casefolded_paths(tmp_path):
    archive = tmp_path / "duplicate.apks"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("splits/base.apk", b"one")
        zf.writestr("SPLITS/BASE.apk", b"two")
    with pytest.raises(ValueError, match="duplicate"):
        inspect_zip_archive(archive)


def test_zip_rejects_excessive_entry_count(tmp_path):
    archive = tmp_path / "many.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("one", b"x")
        zf.writestr("two", b"y")
    with pytest.raises(ValueError, match="too many"):
        inspect_zip_archive(archive, max_entries=1)


def test_zip_rejects_expansion_bomb_ratio(tmp_path):
    archive = tmp_path / "ratio.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("payload.bin", b"A" * (3 * 1024 * 1024))
    with pytest.raises(ValueError, match="compression-ratio"):
        inspect_zip_archive(archive, max_compression_ratio=5)


def test_zip_rejects_symlink_entries(tmp_path):
    archive = tmp_path / "symlink.zip"
    info = zipfile.ZipInfo("link")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(info, "outside.txt")
    with pytest.raises(ValueError, match="symbolic-link"):
        inspect_zip_archive(archive)


def test_delete_tree_only_removes_workspace_descendants(tmp_path):
    root = tmp_path / "workspace"
    child = root / "android" / "target"
    child.mkdir(parents=True)
    (child / "artifact.txt").write_text("data")
    delete_tree_safely(root, child)
    assert not child.exists()
    with pytest.raises(ValueError):
        delete_tree_safely(root, root)


def test_delete_tree_unlinks_symlink_without_following_target(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    marker = outside / "important.txt"
    marker.write_text("preserve")
    link = root / "link"
    link.symlink_to(outside, target_is_directory=True)
    delete_tree_safely(root, link)
    assert not link.exists()
    assert marker.read_text() == "preserve"


def test_workspace_path_rejects_empty_or_dot_segments(tmp_path):
    for value in ("android//target", "android/./target", "./android/target"):
        with pytest.raises(ValueError):
            safe_workspace_path(tmp_path, value)
