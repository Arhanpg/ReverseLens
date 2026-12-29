"""Manage pinned upstream source submodules used by ReverseLens.

The parent repository stores only Git submodule pointers. Upstream code remains
in its original repository, at a reviewed commit, under its original license.
"""
from __future__ import annotations

import argparse
import configparser
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Sequence

try:
    import yaml
except ImportError as exc:  # pragma: no cover - covered by installation contract
    raise RuntimeError("PyYAML is required; install desktop-runner dependencies first") from exc

COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
SOURCE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class UpstreamRegistryError(ValueError):
    """Raised when the upstream-source registry or submodule mapping is invalid."""


def repository_root() -> Path:
    """Resolve the checkout root for an editable/source installation."""
    return Path(__file__).resolve().parents[2]


def default_manifest_path(root: Path | None = None) -> Path:
    return (root or repository_root()) / "third_party" / "upstream" / "sources.yaml"


def load_registry(path: Path | None = None) -> dict[str, Any]:
    """Load and structurally validate the pinned-source YAML registry."""
    manifest_path = (path or default_manifest_path()).expanduser().resolve()
    if not manifest_path.is_file():
        raise UpstreamRegistryError(f"Upstream registry not found: {manifest_path}")
    try:
        data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise UpstreamRegistryError(f"Cannot read upstream registry: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != "1.0.0":
        raise UpstreamRegistryError("Registry must be an object with schema_version '1.0.0'")
    sources = data.get("sources")
    if not isinstance(sources, list) or not sources:
        raise UpstreamRegistryError("Registry must contain a non-empty sources list")

    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    for index, source in enumerate(sources):
        prefix = f"sources[{index}]"
        if not isinstance(source, dict):
            raise UpstreamRegistryError(f"{prefix} must be an object")
        source_id = source.get("id")
        if not isinstance(source_id, str) or not SOURCE_ID_RE.fullmatch(source_id):
            raise UpstreamRegistryError(f"{prefix}.id is invalid")
        if source_id in seen_ids:
            raise UpstreamRegistryError(f"Duplicate upstream source id: {source_id}")
        seen_ids.add(source_id)

        for key in ("name", "repository", "tag", "commit", "path", "license"):
            if not isinstance(source.get(key), str) or not source[key].strip():
                raise UpstreamRegistryError(f"{prefix}.{key} must be a non-empty string")
        if not source["repository"].startswith("https://"):
            raise UpstreamRegistryError(f"{prefix}.repository must use HTTPS")
        if not COMMIT_RE.fullmatch(source["commit"]):
            raise UpstreamRegistryError(f"{prefix}.commit must be a full 40-character Git SHA")

        relative = PurePosixPath(source["path"])
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or not source["path"].startswith("third_party/upstream/")
        ):
            raise UpstreamRegistryError(f"{prefix}.path must stay inside third_party/upstream")
        if source["path"] in seen_paths:
            raise UpstreamRegistryError(f"Duplicate upstream source path: {source['path']}")
        seen_paths.add(source["path"])
        if source.get("version_match") not in {"exact", "pinned_reference"}:
            raise UpstreamRegistryError(f"{prefix}.version_match must be exact or pinned_reference")
        focus = source.get("focus", [])
        if not isinstance(focus, list) or any(not isinstance(item, str) for item in focus):
            raise UpstreamRegistryError(f"{prefix}.focus must be a list of strings")
    return data


def _gitmodules_entries(path: Path) -> dict[str, dict[str, str]]:
    """Read .gitmodules using Git-config-compatible INI syntax."""
    if not path.is_file():
        raise UpstreamRegistryError(f"Missing Git submodule configuration: {path}")
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    try:
        parser.read(path, encoding="utf-8")
    except configparser.Error as exc:
        raise UpstreamRegistryError(f"Invalid .gitmodules file: {exc}") from exc
    entries: dict[str, dict[str, str]] = {}
    for section in parser.sections():
        if not section.startswith('submodule "') or not section.endswith('"'):
            continue
        submodule_path = parser.get(section, "path", fallback="")
        entries[submodule_path] = {
            "path": submodule_path,
            "url": parser.get(section, "url", fallback=""),
        }
    return entries


def validate_gitmodules(root: Path, registry: dict[str, Any]) -> list[str]:
    """Check every registry entry has a matching path and URL in .gitmodules."""
    entries = _gitmodules_entries(root / ".gitmodules")
    problems: list[str] = []
    for source in registry["sources"]:
        path = source["path"]
        entry = entries.get(path)
        if entry is None:
            problems.append(f"{source['id']}: missing submodule section for {path}")
            continue
        if entry["path"] != path:
            problems.append(f"{source['id']}: .gitmodules path mismatch ({entry['path']!r})")
        if entry["url"].rstrip("/") != source["repository"].rstrip("/"):
            problems.append(f"{source['id']}: .gitmodules URL does not match registry")
    return problems


def _run_git(root: Path, args: Sequence[str], timeout: int = 1200) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        check=False,
        shell=False,
        stdin=subprocess.DEVNULL,
    )


def _gitlink_commit(root: Path, submodule_path: str) -> str | None:
    result = _run_git(root, ["ls-tree", "HEAD", "--", submodule_path], timeout=30)
    if result.returncode != 0:
        return None
    match = re.search(r"^160000 commit ([0-9a-f]{40})\t", result.stdout, flags=re.MULTILINE)
    return match.group(1) if match else None


def inspect_source(root: Path, source: dict[str, Any]) -> dict[str, Any]:
    """Inspect one pinned source checkout without changing it."""
    relative = source["path"]
    directory = root.joinpath(*PurePosixPath(relative).parts)
    expected = source["commit"]
    gitlink = _gitlink_commit(root, relative)
    if gitlink != expected:
        return {
            "id": source["id"], "path": relative, "status": "gitlink_mismatch",
            "expected_commit": expected, "gitlink_commit": gitlink,
        }
    if not directory.exists() or not (directory / ".git").exists():
        return {
            "id": source["id"], "path": relative, "status": "not_initialized",
            "expected_commit": expected,
        }

    head = _run_git(root, ["-C", str(directory), "rev-parse", "HEAD"], timeout=30)
    if head.returncode != 0:
        return {
            "id": source["id"], "path": relative, "status": "git_error",
            "expected_commit": expected, "error": head.stderr.strip()[-1000:],
        }
    actual = head.stdout.strip()
    if actual != expected:
        return {
            "id": source["id"], "path": relative, "status": "revision_mismatch",
            "expected_commit": expected, "actual_commit": actual,
        }

    dirty = _run_git(
        root,
        ["-C", str(directory), "status", "--porcelain", "--untracked-files=normal"],
        timeout=30,
    )
    if dirty.returncode != 0:
        return {
            "id": source["id"], "path": relative, "status": "git_error",
            "expected_commit": expected, "error": dirty.stderr.strip()[-1000:],
        }
    return {
        "id": source["id"], "path": relative,
        "status": "verified" if not dirty.stdout.strip() else "dirty",
        "tag": source["tag"], "license": source["license"],
        "expected_commit": expected, "actual_commit": actual,
        "worktree_clean": not bool(dirty.stdout.strip()),
    }


def _select_sources(registry: dict[str, Any], ids: Sequence[str], all_sources: bool) -> list[dict[str, Any]]:
    by_id = {item["id"]: item for item in registry["sources"]}
    if all_sources:
        if ids:
            raise UpstreamRegistryError("Pass source IDs or --all, not both")
        return list(registry["sources"])
    if not ids:
        raise UpstreamRegistryError("Select one or more source IDs, or pass --all")
    unknown = sorted(set(ids) - set(by_id))
    if unknown:
        raise UpstreamRegistryError(f"Unknown upstream source ID(s): {', '.join(unknown)}")
    return [by_id[item] for item in ids]


def _print_json(value: Any) -> None:
    print(json.dumps(value, indent=2, sort_keys=True))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m reverselens_desktop.upstream_sources",
        description="List, initialize, and verify ReverseLens' pinned official upstream source submodules.",
    )
    parser.add_argument("--manifest", type=Path, default=None, help="Override the upstream sources YAML path")
    parser.add_argument("--root", type=Path, default=None, help="Override the ReverseLens checkout root")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("list", help="List pinned official upstream sources")
    init_parser = subparsers.add_parser("init", help="Initialize selected shallow submodules")
    init_parser.add_argument("ids", nargs="*", help="Source IDs, e.g. blender shotcut")
    init_parser.add_argument("--all", action="store_true", help="Initialize every registered source (large download)")
    verify_parser = subparsers.add_parser("verify", help="Verify initialized submodules and pinned commits")
    verify_parser.add_argument("ids", nargs="*", help="Optional source IDs to verify")
    verify_parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    args = parser.parse_args(argv)
    root = (args.root or repository_root()).expanduser().resolve()
    try:
        registry = load_registry(args.manifest or default_manifest_path(root))
        config_problems = validate_gitmodules(root, registry)
        if config_problems:
            raise UpstreamRegistryError(".gitmodules validation failed: " + "; ".join(config_problems))

        if args.command == "list":
            rows = [
                {key: source.get(key) for key in ("id", "name", "tag", "commit", "license", "version_match", "path")}
                for source in registry["sources"]
            ]
            _print_json(rows)
            return 0

        if args.command == "init":
            selected = _select_sources(registry, args.ids, args.all)
            failed = False
            for source in selected:
                print(f"Initializing {source['id']} ({source['tag']}) at {source['path']} ...")
                result = _run_git(root, ["submodule", "update", "--init", "--depth", "1", "--", source["path"]])
                if result.stdout.strip():
                    print(result.stdout.rstrip())
                if result.stderr.strip():
                    print(result.stderr.rstrip(), file=sys.stderr)
                if result.returncode != 0:
                    print(f"ERROR: git submodule update failed for {source['id']} ({result.returncode})", file=sys.stderr)
                    failed = True
            if failed:
                return 1
            results = [inspect_source(root, source) for source in selected]
            _print_json(results)
            return 0 if all(item["status"] == "verified" for item in results) else 1

        selected = _select_sources(registry, args.ids, not bool(args.ids))
        results = [inspect_source(root, source) for source in selected]
        if args.json:
            _print_json(results)
        else:
            for item in results:
                status = item["status"].upper()
                revision = item.get("actual_commit", item.get("gitlink_commit", "not checked"))
                print(f"{status:20} {item['id']:16} {revision}  {item['path']}")
        return 0 if all(item["status"] == "verified" for item in results) else 1
    except (UpstreamRegistryError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover - exercised by CLI smoke tests
    raise SystemExit(main())
