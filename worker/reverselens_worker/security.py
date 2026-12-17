from __future__ import annotations

import hashlib
import os
import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath

MAX_ARCHIVE_ENTRIES = 100_000
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 2 * 1024 * 1024 * 1024
MAX_ARCHIVE_ENTRY_BYTES = 1024 * 1024 * 1024
MAX_COMPRESSION_RATIO = 200.0
MAX_ARCHIVE_PATH_BYTES = 4096
MAX_ARCHIVE_PATH_DEPTH = 32


def safe_workspace_path(root: Path, relative: str) -> Path:
    if not relative or "\x00" in relative or "\\" in relative:
        raise ValueError("Invalid workspace-relative path")
    candidate = Path(relative)
    raw_parts = relative.split("/")
    if candidate.is_absolute() or (len(relative) >= 2 and relative[0].isalpha() and relative[1] == ":") or any(part in ("", ".", "..") for part in raw_parts):
        raise ValueError("Path must be normalized and relative")
    resolved_root = root.resolve()
    resolved = (resolved_root / candidate).resolve()
    if not resolved.is_relative_to(resolved_root):
        raise ValueError("Path escaped the workspace")
    return resolved


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def inventory_files(root: Path, *, max_files: int = 100_000,
                    max_total_bytes: int = 4 * 1024 * 1024 * 1024) -> list[dict]:
    records = []
    total_bytes = 0
    root = root.resolve()
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            continue
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if relative == "artifacts.json":
            continue
        if len(records) >= max_files:
            raise ValueError("Artifact inventory exceeds the configured file-count limit")
        size = path.stat().st_size
        if size < 0 or size > max_total_bytes - total_bytes:
            raise ValueError("Artifact inventory exceeds the configured byte limit")
        total_bytes += size
        records.append({"path": relative, "size_bytes": size, "sha256": sha256_file(path)})
    return records


def _safe_zip_name(name: str) -> str:
    if not name or len(name.encode("utf-8", errors="replace")) > MAX_ARCHIVE_PATH_BYTES:
        raise ValueError("Archive contains an empty or overlong member name")
    if "\x00" in name or "\\" in name:
        raise ValueError("Archive contains a path with an invalid separator or NUL")
    raw_parts = name.split("/")
    path = PurePosixPath(name)
    if name.startswith("/") or any(part in ("", ".", "..") for part in raw_parts) or (len(name) >= 2 and name[0].isalpha() and name[1] == ":") or path.is_absolute():
        raise ValueError("Archive contains an unsafe path")
    if len(path.parts) > MAX_ARCHIVE_PATH_DEPTH:
        raise ValueError("Archive path exceeds the configured depth limit")
    normalized = path.as_posix()
    if normalized.startswith("/") or ":" in path.parts[0]:
        raise ValueError("Archive contains an absolute or drive-qualified path")
    return normalized


def inspect_zip_archive(archive: Path, *, max_entries: int = MAX_ARCHIVE_ENTRIES,
                        max_total_uncompressed: int = MAX_ARCHIVE_UNCOMPRESSED_BYTES,
                        max_entry_uncompressed: int = MAX_ARCHIVE_ENTRY_BYTES,
                        max_compression_ratio: float = MAX_COMPRESSION_RATIO,
                        reject_unsafe_paths: bool = True,
                        reject_case_collisions: bool = True) -> dict:
    """Validate ZIP metadata before any member is opened or extracted."""
    total_uncompressed = 0
    total_compressed = 0
    files = 0
    seen: set[str] = set()
    warnings: list[str] = []
    case_collision_warned = False
    try:
        with zipfile.ZipFile(archive) as zf:
            infos = zf.infolist()
            if len(infos) > max_entries:
                raise ValueError("Archive has too many ZIP entries")
            for info in infos:
                try:
                    normalized = _safe_zip_name(info.filename.rstrip("/")) if info.is_dir() else _safe_zip_name(info.filename)
                except ValueError:
                    if reject_unsafe_paths:
                        raise
                    warnings.append("Unsafe archive member skipped during inspection.")
                    continue
                if normalized.casefold() in seen:
                    if reject_case_collisions:
                        raise ValueError("Archive contains duplicate or case-colliding member paths")
                    if not case_collision_warned:
                        warnings.append("Archive contains case-colliding member paths (e.g. AAPT2 obfuscated resources).")
                        case_collision_warned = True
                seen.add(normalized.casefold())
                if info.flag_bits & 0x1:
                    raise ValueError("Encrypted ZIP members are not supported")
                mode = (info.external_attr >> 16) & 0xFFFF
                if stat.S_ISLNK(mode):
                    raise ValueError("Archive contains a symbolic-link member")
                if info.file_size < 0 or info.compress_size < 0:
                    raise ValueError("Archive contains invalid member sizes")
                if info.file_size > max_entry_uncompressed:
                    raise ValueError("Archive member exceeds the configured uncompressed-size limit")
                total_uncompressed += info.file_size
                total_compressed += info.compress_size
                if total_uncompressed > max_total_uncompressed:
                    raise ValueError("Archive exceeds the configured total uncompressed-size limit")
                if info.file_size > 1024 * 1024:
                    if info.compress_size == 0 or info.file_size / info.compress_size > max_compression_ratio:
                        raise ValueError("Archive member exceeds the configured compression-ratio limit")
            return {
                "entry_count": len(infos),
                "file_count": sum(not item.is_dir() for item in infos),
                "uncompressed_bytes": total_uncompressed,
                "compressed_bytes": total_compressed,
                "compression_ratio": (total_uncompressed / total_compressed) if total_compressed else 0.0,
                "warnings": warnings,
            }
    except zipfile.BadZipFile as exc:
        raise ValueError("Input is not a valid ZIP archive") from exc


def _ensure_no_symlink_parents(root: Path, target: Path) -> None:
    root = root.resolve()
    current = root
    for part in target.relative_to(root).parts[:-1]:
        current = current / part
        if current.exists() and current.is_symlink():
            raise ValueError("Archive extraction destination contains a symbolic link")


def extract_apks_safely(archive: Path, destination: Path, max_entries: int = 100,
                        max_total_bytes: int = 750 * 1024 * 1024) -> list[Path]:
    """Extract APK splits only after archive-wide validation and with exclusive file creation."""
    inspect_zip_archive(
        archive,
        max_entries=10_000,
        max_total_uncompressed=max_total_bytes,
        max_entry_uncompressed=max_total_bytes,
        max_compression_ratio=100.0,
    )
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    extracted: list[Path] = []
    total = 0
    try:
        with zipfile.ZipFile(archive) as zf:
            members = [
                info for info in zf.infolist()
                if not info.is_dir() and info.filename.lower().endswith(".apk")
            ]
            if len(members) > max_entries:
                raise ValueError("APKS archive contains too many APK splits")
            for info in members:
                name = _safe_zip_name(info.filename)
                total += info.file_size
                if info.file_size < 0 or total > max_total_bytes:
                    raise ValueError("APKS extracted size exceeds configured limit")
                target = root.joinpath(*PurePosixPath(name).parts)
                _ensure_no_symlink_parents(root, target)
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.resolve().is_relative_to(root):
                    raise ValueError("APKS extraction escaped destination")
                copied = 0
                try:
                    with zf.open(info) as src, target.open("xb") as dst:
                        while chunk := src.read(1024 * 1024):
                            copied += len(chunk)
                            if copied > info.file_size or copied > max_total_bytes:
                                raise ValueError("Archive entry exceeded declared/configured size")
                            dst.write(chunk)
                    if copied != info.file_size:
                        raise ValueError("Archive entry size mismatch")
                    extracted.append(target)
                except Exception:
                    target.unlink(missing_ok=True)
                    raise
    except Exception:
        for path in extracted:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    if not extracted:
        raise ValueError("APKS archive did not contain APK split entries")
    return extracted


def delete_tree_safely(root: Path, target: Path) -> None:
    """Delete one workspace descendant without following symbolic links."""
    resolved_root = root.resolve()
    candidate = target.absolute()
    if candidate.is_symlink():
        candidate.unlink()
        return
    resolved = candidate.resolve()
    if resolved == resolved_root or not resolved.is_relative_to(resolved_root):
        raise ValueError("Refusing to delete a path outside the workspace")
    if not resolved.exists():
        return
    shutil.rmtree(resolved)
