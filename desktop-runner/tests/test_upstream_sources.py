from __future__ import annotations

import configparser
from pathlib import Path

import pytest
import yaml

from reverselens_desktop.upstream_sources import (
    UpstreamRegistryError,
    load_registry,
    validate_gitmodules,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST = REPO_ROOT / "third_party" / "upstream" / "sources.yaml"


def test_registry_contains_pinned_official_sources() -> None:
    registry = load_registry(MANIFEST)
    sources = {item["id"]: item for item in registry["sources"]}
    assert len(sources) == 7
    assert sources["blender"]["tag"] == "v5.3.0"
    assert sources["blender"]["commit"] == "02f0899d78e374b63e7181d9061e1f7ab03419cc"
    assert sources["blender"]["version_match"] == "exact"
    assert sources["opentimelineio"]["license"] == "Apache-2.0"


def test_gitmodules_matches_every_registry_entry() -> None:
    registry = load_registry(MANIFEST)
    assert validate_gitmodules(REPO_ROOT, registry) == []


def test_registry_rejects_non_full_commit_sha(tmp_path: Path) -> None:
    data = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    data["sources"][0]["commit"] = "02f0899d78"
    path = tmp_path / "sources.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(UpstreamRegistryError, match="full 40-character"):
        load_registry(path)


def test_registry_rejects_path_traversal(tmp_path: Path) -> None:
    data = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    data["sources"][0]["path"] = "third_party/upstream/../../outside"
    path = tmp_path / "sources.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(UpstreamRegistryError, match="must stay inside"):
        load_registry(path)


def test_gitmodules_rejects_upstream_url_mismatch(tmp_path: Path) -> None:
    registry = load_registry(MANIFEST)
    config = configparser.ConfigParser(interpolation=None)
    for source in registry["sources"]:
        section = f'submodule "{source["path"]}"'
        config[section] = {"path": source["path"], "url": source["repository"]}
    config['submodule "third_party/upstream/blender"']["url"] = "https://example.invalid/not-blender.git"
    modules = tmp_path / ".gitmodules"
    with modules.open("w", encoding="utf-8") as stream:
        config.write(stream)
    assert any("blender: .gitmodules URL" in issue for issue in validate_gitmodules(tmp_path, registry))
