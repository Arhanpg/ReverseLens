"""Read-only, bounded inspection of operator-selected video-editor project samples.

This module reports structural metadata only. It never writes to an input project,
extracts archive members, follows symlinks, executes project scripts, or edits app data.
Run it only against disposable projects or operator-provided samples with permission.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

KNOWN_SUFFIXES = {
    ".wfp", ".prproj", ".drp", ".mlt", ".kdenlive", ".osp", ".blend",
    ".aep", ".aepx", ".otio", ".fcpxml", ".edl", ".srt", ".ass",
    ".json", ".xml",
}
FEATURE_KEYS = {
    "clips", "materials", "tracks", "layers", "effects", "filters",
    "transitions", "keyframes", "segments", "videos", "audios",
    "subtitles", "resources", "files", "producers", "playlists",
    "tractors", "chains",
}
XML_FEATURE_ALIASES = {
    "clip": "clips",
    "material": "materials",
    "track": "tracks",
    "layer": "layers",
    "effect": "effects",
    "filter": "filters",
    "transition": "transitions",
    "keyframe": "keyframes",
    "segment": "segments",
    "video": "videos",
    "audio": "audios",
    "subtitle": "subtitles",
    "resource": "resources",
    "file": "files",
    "producer": "producers",
    "playlist": "playlists",
    "tractor": "tractors",
    "chain": "chains",
}
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
MAX_FILE_COUNT = 10000
MAX_FILE_BYTES = 128 * 1024 * 1024


class VideoProjectInspectionError(ValueError):
    """Raised when an input/output path or scan budget is unsafe."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _feature_counts(node: Any) -> dict[str, int]:
    counts: Counter[str] = Counter()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                lowered = str(key).lower()
                if lowered in FEATURE_KEYS and isinstance(item, (list, dict)):
                    counts[lowered] += len(item)
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(node)
    return dict(sorted(counts.items()))


def _inspect_xml(payload: bytes) -> dict[str, Any]:
    root = ET.fromstring(payload)
    tags: Counter[str] = Counter()
    feature_counts: Counter[str] = Counter()
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else "unknown"
        tags[tag] += 1
        lowered = tag.lower()
        canonical = XML_FEATURE_ALIASES.get(lowered, lowered)
        if canonical in FEATURE_KEYS:
            feature_counts[canonical] += 1
    return {
        "parser": "xml",
        "status": "parsed",
        "root_element": root.tag.rsplit("}", 1)[-1],
        "element_count": sum(tags.values()),
        "element_counts": dict(sorted(tags.items())),
        "project_feature_counts": dict(sorted(feature_counts.items())),
    }


def _inspect_json(payload: bytes) -> dict[str, Any]:
    data = json.loads(payload.decode("utf-8-sig"))
    if not isinstance(data, (dict, list)):
        return {"parser": "json", "status": "parsed", "root_type": type(data).__name__}
    top_keys = sorted(str(key) for key in data.keys())[:100] if isinstance(data, dict) else []
    return {
        "parser": "json",
        "status": "parsed",
        "root_type": "object" if isinstance(data, dict) else "array",
        "top_level_keys": top_keys,
        "project_feature_counts": _feature_counts(data),
    }


def _inspect_edl(payload: bytes) -> dict[str, Any]:
    text = payload.decode("utf-8-sig", errors="replace")
    rows = [
        line for line in text.splitlines()
        if re.match(r"^\s*\d{3,}\s+", line)
    ]
    return {
        "parser": "edl-text",
        "status": "parsed",
        "event_count": len(rows),
        "nonempty_line_count": sum(bool(line.strip()) for line in text.splitlines()),
    }


def _inspect_subtitles(payload: bytes, suffix: str) -> dict[str, Any]:
    text = payload.decode("utf-8-sig", errors="replace")
    if suffix == ".srt":
        cue_count = len(re.findall(r"(?m)^\s*\d+\s*$", text))
    else:
        cue_count = len(re.findall(r"(?m)^Dialogue:", text, flags=re.IGNORECASE))
    return {
        "parser": "subtitle-text",
        "status": "parsed",
        "subtitle_format": suffix.lstrip(".").upper(),
        "cue_count": cue_count,
    }


def _read_bounded(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise VideoProjectInspectionError("decompressed_payload_exceeds_limit")
    return data


def _inspect_archive(path: Path, max_bytes: int) -> dict[str, Any]:
    if path.stat().st_size > max_bytes:
        return {"parser": "zip-container", "status": "skipped_oversize"}
    with zipfile.ZipFile(path) as archive:
        members = [item for item in archive.infolist() if not item.is_dir()]
    extensions = Counter(Path(item.filename).suffix.lower() or "[no-extension]" for item in members)
    return {
        "parser": "zip-container",
        "status": "identified",
        "member_count": len(members),
        "compressed_bytes": sum(item.compress_size for item in members),
        "uncompressed_bytes": sum(item.file_size for item in members),
        "member_extension_counts": dict(sorted(extensions.items())),
        "member_names_disclosed": False,
        "archive_extracted": False,
    }


def _parse_blender_header(header: bytes) -> dict[str, Any] | None:
    if not header.startswith(b"BLENDER") or len(header) < 12:
        return None
    # Blender 5.0+ uses a 17-byte header: BLENDER17-01v0503 (version after v/V).
    v5 = re.match(rb"^BLENDER\d{2}-[0-9A-Za-z]{2}[vV](\d{4})", header)
    if v5:
        return {
            "blender_version_bytes": v5.group(1).decode("ascii"),
            "blender_header_format": "blender-5-17byte",
        }
    # Classic Blender (<5.0) 12-byte header: BLENDER-v305 or BLENDER_v402.
    classic = re.match(rb"^BLENDER[-_][vV](\d{3})", header)
    if classic:
        return {
            "blender_version_bytes": classic.group(1).decode("ascii"),
            "blender_header_format": "blender-classic-12byte",
        }
    # Preserve fallback for legacy synthetic BLENDER<ver>... headers.
    return {
        "blender_version_bytes": header[7:10].decode("ascii", errors="replace"),
        "blender_header_format": "blender-legacy-prefix",
    }


def _read_blender_header_prefix(path: Path, prefix: bytes, max_bytes: int) -> tuple[bytes, str | None]:
    if prefix.startswith(ZSTD_MAGIC):
        try:
            from compression import zstd  # Python 3.14+ stdlib
        except ImportError:
            return b"", "zstd"
        try:
            decompressor = zstd.ZstdDecompressor()
            chunk = decompressor.decompress(prefix, max_length=min(max_bytes, 4096))
            return chunk, "zstd"
        except Exception:
            return b"", "zstd"
    if prefix.startswith(b"\x1f\x8b"):
        try:
            return _read_bounded_gzip(path, max_bytes)[:4096], "gzip"
        except (OSError, EOFError, gzip.BadGzipFile, VideoProjectInspectionError):
            return b"", "gzip"
    return prefix[:64], None


def inspect_project_file(path: Path, *, max_bytes: int = 64 * 1024 * 1024) -> dict[str, Any]:
    """Inspect one file and return a path-minimal structural summary."""
    if path.is_symlink():
        return {"file": path.name, "format": path.suffix.lower(), "status": "skipped_symlink"}
    try:
        if not path.is_file():
            return {"file": path.name, "status": "skipped_not_file"}
        size = path.stat().st_size
        suffix = path.suffix.lower()
        if size > max_bytes:
            return {
                "file": path.name, "format": suffix, "size_bytes": size,
                "status": "skipped_oversize",
            }
        if suffix not in KNOWN_SUFFIXES:
            return {"file": path.name, "format": suffix, "size_bytes": size, "status": "not_applicable"}

        digest = _sha256(path)
        prefix = _read_bounded(path, min(max_bytes, MAX_FILE_BYTES))
        common = {
            "file": path.name,
            "format": suffix,
            "size_bytes": size,
            "sha256": digest,
        }

        if suffix == ".blend":
            header_bytes, container = _read_blender_header_prefix(path, prefix, max_bytes)
            parsed_header = _parse_blender_header(header_bytes)
            if parsed_header is not None:
                info = {
                    **common,
                    "parser": "blender-header",
                    "status": "identified",
                    **parsed_header,
                    "binary_parsed": False,
                }
                if container:
                    info["container"] = container
                return info
            if container in {"zstd", "gzip"}:
                return {
                    **common,
                    "parser": "blender-header",
                    "status": "identified",
                    "container": container,
                    "binary_parsed": False,
                }
            return {**common, "parser": "blender-header", "status": "opaque"}

        if suffix == ".aep":
            return {**common, "parser": "vendor-binary", "status": "opaque",
                    "reason": "Use After Effects scripting or an exported .aepx sample."}

        if suffix == ".drp" or zipfile.is_zipfile(path):
            return {**common, **_inspect_archive(path, max_bytes)}

        if prefix.startswith(b"SQLite format 3"):
            return {**common, "parser": "sqlite-header", "status": "identified",
                    "database_opened": False, "reason": "No direct database inspection or writes are performed."}

        if prefix.startswith(b"\x1f\x8b"):
            try:
                payload = _read_bounded_gzip(path, max_bytes)
            except (OSError, EOFError, gzip.BadGzipFile, VideoProjectInspectionError) as exc:
                return {**common, "parser": "gzip", "status": "failed",
                        "error": f"{type(exc).__name__}: {exc}"}
            try:
                parsed = _inspect_xml(payload)
                return {**common, **parsed, "container": "gzip"}
            except ET.ParseError:
                return {**common, "parser": "gzip", "status": "identified",
                        "decompressed_bytes": len(payload), "payload_kind": "non-xml"}

        if suffix in {".mlt", ".kdenlive", ".aepx", ".fcpxml", ".xml", ".wfp"}:
            try:
                parsed = _inspect_xml(prefix)
                return {**common, **parsed}
            except ET.ParseError:
                if suffix not in {".wfp"}:
                    return {**common, "parser": "xml", "status": "opaque",
                            "reason": "Input is not readable XML."}

        if suffix in {".osp", ".otio", ".json"} or (suffix == ".wfp" and prefix.lstrip().startswith((b"{", b"["))):
            try:
                parsed = _inspect_json(prefix)
                return {**common, **parsed}
            except (UnicodeDecodeError, json.JSONDecodeError):
                if suffix not in {".wfp"}:
                    return {**common, "parser": "json", "status": "opaque",
                            "reason": "Input is not readable JSON."}

        if suffix in {".edl"}:
            return {**common, **_inspect_edl(prefix)}
        if suffix in {".srt", ".ass"}:
            return {**common, **_inspect_subtitles(prefix, suffix)}
        if suffix == ".wfp":
            return {**common, "parser": "format-identification", "status": "opaque",
                    "reason": "WFP sample is not recognized as readable XML, JSON, gzip, ZIP or SQLite."}
        return {**common, "parser": "format-identification", "status": "identified"}
    except (OSError, zipfile.BadZipFile, ET.ParseError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {
            "file": path.name,
            "format": path.suffix.lower(),
            "status": "failed",
            "error": f"{type(exc).__name__}: {exc}",
        }


def _read_bounded_gzip(path: Path, max_bytes: int) -> bytes:
    with gzip.open(path, "rb") as stream:
        payload = stream.read(max_bytes + 1)
    if len(payload) > max_bytes:
        raise VideoProjectInspectionError("decompressed_payload_exceeds_limit")
    return payload


def inspect_video_projects(
    input_path: Path,
    output_dir: Path,
    *,
    max_files: int = 1000,
    max_bytes: int = 64 * 1024 * 1024,
) -> dict[str, Any]:
    """Read disposable editor project samples and write structural reports elsewhere."""
    raw = input_path.expanduser()
    if raw.is_symlink():
        raise VideoProjectInspectionError("Symlink input is not accepted.")
    source = raw.resolve()
    if not source.exists():
        raise VideoProjectInspectionError("Input path does not exist.")
    root = source.parent if source.is_file() else source
    if not root.is_dir():
        raise VideoProjectInspectionError("Use a project file or a directory of disposable project samples.")
    out = output_dir.expanduser().resolve()
    try:
        out.relative_to(root.resolve())
        output_is_inside_input = True
    except ValueError:
        output_is_inside_input = False
    if output_is_inside_input:
        raise VideoProjectInspectionError("Output directory must be outside the inspected input directory.")
    if not 1 <= max_files <= MAX_FILE_COUNT or not 1024 <= max_bytes <= MAX_FILE_BYTES:
        raise VideoProjectInspectionError("Inspection limits outside safe range.")

    candidates: list[Path] = []
    stack = [source] if source.is_dir() else [source]
    while stack and len(candidates) < max_files:
        item = stack.pop()
        if item.is_symlink():
            continue
        if item.is_file():
            if item.suffix.lower() in KNOWN_SUFFIXES:
                candidates.append(item)
            continue
        try:
            entries = list(os.scandir(item))
        except OSError:
            continue
        for entry in entries:
            child = Path(entry.path)
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False):
                stack.append(child)
            elif entry.is_file(follow_symlinks=False) and child.suffix.lower() in KNOWN_SUFFIXES:
                candidates.append(child)
                if len(candidates) >= max_files:
                    break

    reports = [inspect_project_file(path, max_bytes=max_bytes) for path in candidates]
    parsed = sum(item.get("status") == "parsed" for item in reports)
    identified = sum(item.get("status") == "identified" for item in reports)
    opaque = sum(item.get("status") == "opaque" for item in reports)
    failed = sum(item.get("status") == "failed" for item in reports)
    status = "not_found" if not reports else ("partial" if failed else "succeeded")
    result = {
        "schema_version": "1.0.0",
        "inspection_type": "read-only-video-project-structure",
        "status": status,
        "input_name": source.name,
        "project_files_discovered": len(reports),
        "parsed": parsed,
        "identified_without_deep_parse": identified,
        "opaque": opaque,
        "failed": failed,
        "limits": {"max_files": max_files, "max_bytes_per_file": max_bytes},
        "input_mutated": False,
        "archives_extracted": False,
        "reports": reports,
        "limitations": [
            "Inspect only disposable projects or operator-provided files with permission.",
            "The inspector reports structure and metadata; it does not prove project fidelity or renderability.",
            "Vendor formats may be opaque or version-specific; prefer official scripting and interchange APIs.",
            "No archive members are extracted and no project database is opened for writes.",
        ],
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "project-format-inspection.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    lines = [
        "# Video-editor project-format inspection",
        "",
        f"- **Input:** {source.name}",
        f"- **Status:** {status}",
        f"- **Files discovered:** {len(reports)}",
        f"- **Parsed / identified / opaque / failed:** {parsed} / {identified} / {opaque} / {failed}",
        "",
        "| File | Format | Status | Parser | Key summary |",
        "|---|---|---|---|---|",
    ]
    for item in reports:
        summary = (
            item.get("project_feature_counts")
            or item.get("element_counts")
            or item.get("member_extension_counts")
            or {
                key: item[key]
                for key in ("blender_version_bytes", "container", "event_count", "cue_count")
                if key in item
            }
        )
        parser = item.get("parser", "n/a")
        lines.append(
            f"| {item.get('file', '')} | {item.get('format', '')} | {item.get('status', '')} | "
            f"{parser} | {json.dumps(summary, sort_keys=True)} |"
        )
    (out / "project-format-inspection.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return result
