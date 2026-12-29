"""Read-only local source inventory and package-specific decompilation."""
from __future__ import annotations

import ast
import hashlib
import html
import importlib.util
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import time
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

# Official CPython .pyc magic numbers (lower 16 bits, little-endian).
PYC_MAGIC_VERSIONS: dict[int, str] = {
    3360: "3.6", 3361: "3.6", 3370: "3.6", 3371: "3.6", 3379: "3.6",
    3390: "3.7", 3391: "3.7", 3392: "3.7", 3393: "3.7", 3394: "3.7",
    3400: "3.8", 3401: "3.8", 3410: "3.8", 3411: "3.8", 3412: "3.8", 3413: "3.8",
    3420: "3.9", 3421: "3.9", 3422: "3.9", 3423: "3.9", 3424: "3.9", 3425: "3.9",
    3430: "3.10", 3431: "3.10", 3432: "3.10", 3433: "3.10", 3434: "3.10", 3435: "3.10", 3436: "3.10", 3437: "3.10", 3438: "3.10", 3439: "3.10",
    3450: "3.11", 3460: "3.11", 3470: "3.11", 3475: "3.11", 3480: "3.11", 3485: "3.11", 3490: "3.11", 3491: "3.11", 3492: "3.11", 3493: "3.11", 3494: "3.11", 3495: "3.11",
    3500: "3.12", 3510: "3.12", 3520: "3.12", 3530: "3.12", 3531: "3.12",
    3550: "3.13", 3560: "3.13", 3570: "3.13", 3571: "3.13",
    3600: "3.14", 3610: "3.14", 3620: "3.14", 3627: "3.14",
}


def detect_pyc_version(path: Path) -> dict[str, Any]:
    """Read CPython .pyc magic bytes without executing or modifying the file."""
    try:
        with path.open("rb") as stream:
            header = stream.read(4)
    except OSError as exc:
        return {"pyc_magic": None, "bytecode_version": "unreadable", "error": str(exc)}
    if len(header) < 2:
        return {"pyc_magic": None, "bytecode_version": "truncated"}
    magic = struct.unpack("<H", header[:2])[0]
    return {
        "pyc_magic": magic,
        "bytecode_version": PYC_MAGIC_VERSIONS.get(magic, f"unknown-{magic}"),
    }


def check_python_syntax(code: str) -> tuple[bool, str | None]:
    """Validate emitted Python source text with ast.parse (never executes code)."""
    if not code.strip():
        return False, "empty_output"
    try:
        ast.parse(code)
        return True, None
    except SyntaxError as exc:
        return False, f"SyntaxError line {exc.lineno}: {exc.msg}"


def parse_java_major(version_text: str) -> int | None:
    """Parse Java major version from `java -version` output (8, 17, 21, 25, ...)."""
    match = re.search(r'version\s+"(?P<ver>[0-9]+(?:\.[0-9]+)*)', version_text)
    if not match:
        return None
    parts = [int(p) for p in match.group("ver").split(".") if p.isdigit()]
    if not parts:
        return None
    return parts[1] if parts[0] == 1 and len(parts) > 1 else parts[0]


def detect_java_major() -> int | None:
    """Probe JAVA_HOME/bin/java (preferred) or PATH java without interactive stdin."""
    java_home = os.getenv("JAVA_HOME")
    candidates: list[str] = []
    if java_home:
        for exe in ("java.exe", "java"):
            candidate = Path(java_home) / "bin" / exe
            if candidate.is_file():
                candidates.append(str(candidate))
    which_java = shutil.which("java")
    if which_java:
        candidates.append(which_java)
    for cmd in candidates:
        try:
            proc = subprocess.run(
                [cmd, "-version"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=10,
                shell=False,
                check=False,
            )
            major = parse_java_major((proc.stderr or "") + "\n" + (proc.stdout or ""))
            if major is not None:
                return major
        except (OSError, subprocess.TimeoutExpired):
            continue
    return None


def detect_ghidra_version(ghidra_home: Path | None) -> str | None:
    """Read application.version from Ghidra/application.properties."""
    if not ghidra_home:
        return None
    props = ghidra_home / "Ghidra" / "application.properties"
    if not props.is_file():
        return None
    try:
        for line in props.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("application.version="):
                return line.split("=", 1)[1].strip() or None
    except OSError:
        return None
    return None


def check_ghidra_java_compatibility(ghidra_version: str | None, java_major: int | None) -> tuple[bool, str | None]:
    """Ghidra 12.x requires JDK 25+ (64-bit); prevent interactive stdin hangs."""
    if not ghidra_version:
        return True, None
    match = re.match(r"^(\d+)", ghidra_version.strip())
    if not match:
        return True, None
    ghidra_major = int(match.group(1))
    if ghidra_major >= 12 and (java_major is None or java_major < 25):
        found = "none" if java_major is None else f"JDK {java_major}"
        return False, f"ghidra_{ghidra_version}_requires_jdk_25_plus (found {found})"
    return True, None


def detect_rz_ghidra(rizin_cmd: str | None) -> bool:
    """Return True only if Rizin exposes the rz-ghidra `pdg` decompiler command."""
    if not rizin_cmd:
        return False
    try:
        proc = subprocess.run(
            [rizin_cmd, "-q", "-c", "pdg?"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=10,
            shell=False,
            check=False,
        )
        combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).lower()
        if "error while executing command" in combined or "unknown command" in combined:
            return False
        return proc.returncode == 0 and ("pdg" in combined or "ghidra" in combined)
    except (OSError, subprocess.TimeoutExpired):
        return False


def detect_dotnet_sdks() -> list[str]:
    """Return installed .NET SDK versions from `dotnet --list-sdks`."""
    dotnet = shutil.which("dotnet")
    if not dotnet:
        return []
    try:
        proc = subprocess.run(
            [dotnet, "--list-sdks"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=10,
            shell=False,
            check=False,
        )
        if proc.returncode != 0:
            return []
        return [line.split()[0] for line in (proc.stdout or "").splitlines() if line.strip()]
    except (OSError, subprocess.TimeoutExpired):
        return []


class SourceRecoveryError(ValueError):
    pass


SOURCE = {
    ".c", ".h", ".cpp", ".cc", ".cs", ".vb", ".java", ".kt", ".js", ".mjs",
    ".ts", ".tsx", ".html", ".css", ".py", ".pyi", ".go", ".rs", ".swift",
    ".m", ".mm", ".php", ".rb", ".sh", ".ps1", ".sql", ".qml", ".lua",
    ".smali", ".jsx", ".kts",
}
ARCHIVES = {
    ".zip", ".jar", ".war", ".ear", ".aar", ".apk", ".aab", ".apks",
    ".apkm", ".xapk", ".nupkg", ".whl", ".pyz", ".appx", ".msix", ".vsix",
}
NATIVE = {".exe", ".dll", ".sys", ".ocx", ".so", ".dylib", ".elf"}
UNINSTALLER_TOKENS = ("unins", "uninstall", "vc_redist", "vcredist", "crashpad", "elevate")
MAX_FILES = 20000


def _within(p: Path, root: Path) -> bool:
    try:
        p.relative_to(root)
        return True
    except ValueError:
        return False


def source_revision_metadata(repository_root: Path | None = None) -> dict[str, Any]:
    """Capture Git provenance without exposing local paths or changed filenames."""
    if repository_root is None:
        repository_root = next(
            (parent for parent in Path(__file__).resolve().parents if (parent / ".git").exists()),
            None,
        )
    if repository_root is None:
        return {"status": "not_git_checkout"}

    def _git(*arguments: str) -> str:
        completed = subprocess.run(
            ["git", *arguments],
            cwd=repository_root,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=5,
            check=False,
            shell=False,
        )
        if completed.returncode != 0:
            raise RuntimeError("git command failed")
        return completed.stdout.strip()

    try:
        revision = _git("rev-parse", "HEAD")
        branch = _git("branch", "--show-current")
        working_state = _git("status", "--porcelain=v1")
        return {
            "status": "recorded",
            "commit": revision,
            "branch": branch or None,
            "working_tree_dirty": bool(working_state),
            "uncommitted_entry_count": len(working_state.splitlines()) if working_state else 0,
        }
    except (OSError, subprocess.TimeoutExpired, RuntimeError):
        return {"status": "unavailable"}


def _slug(s: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in s)[:80] or "item"


def _hash(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def _is_native_path(path: Path) -> bool:
    if path.suffix.lower() in NATIVE:
        return True
    try:
        with path.open("rb") as stream:
            magic = stream.read(4)
        return (
            magic == b"MZ"
            or magic == b"\x7fELF"
            or magic in {
                bytes((0xFE, 0xED, 0xFA, 0xCE)),
                bytes((0xFE, 0xED, 0xFA, 0xCF)),
                bytes((0xCE, 0xFA, 0xED, 0xFE)),
                bytes((0xCF, 0xFA, 0xED, 0xFE)),
            }
        )
    except OSError:
        return False


def _kind(p: Path) -> str:
    s = p.suffix.lower()
    if s in SOURCE:
        return "source"
    if s == ".map":
        return "source-map"
    if s in ARCHIVES or s == ".asar":
        return "archive"
    if s in {".class", ".pyc", ".dex"}:
        return "bytecode"
    if _is_native_path(p):
        return "native-binary"
    return "other"


def prioritize_native_binaries(
    files: list[Path],
    primary_process_names: list[str] | None = None,
    *,
    limit: int = 4,
) -> list[Path]:
    """Select primary application executables before helper EXEs and DLLs."""
    preferred_stems = {
        name.strip().lower().removesuffix(".exe")
        for name in (primary_process_names or [])
        if name and name.strip()
    }
    candidates = [p for p in files if _is_native_path(p)]

    def _score(path: Path) -> tuple[int, int, int, int, str]:
        stem = path.stem.lower()
        suffix = path.suffix.lower()
        is_preferred = 0 if stem in preferred_stems else 1
        is_exe = 0 if suffix in {".exe", ".elf", ""} else 1
        is_uninstaller = 1 if any(tok in stem for tok in UNINSTALLER_TOKENS) else 0
        depth = len(path.parts)
        return (is_preferred, is_uninstaller, is_exe, depth, str(path).lower())

    seen: set[str] = set()
    ordered: list[Path] = []
    for item in sorted(candidates, key=_score):
        key = str(item).lower()
        if key in seen:
            continue
        seen.add(key)
        ordered.append(item)
        if len(ordered) >= limit:
            break
    return ordered


def _scan(
    root: Path,
    out: Path,
    origin: str,
    max_files: int,
    max_bytes: int,
    *,
    include_output_tree: bool = False,
):
    """Inventory one tree with per-call limits.

    Normal application scans exclude the report directory. A caller scanning a
    specific extracted folder beneath the report directory must opt in, otherwise
    every extracted member would be incorrectly filtered as generated output.
    """
    rows: list[dict[str, Any]] = []
    archives: list[Path] = []
    total = copybytes = 0
    errors: list[str] = []
    out_resolved = out.resolve()
    stack = [root]
    while stack:
        folder = stack.pop()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for e in entries:
            p = Path(e.path)
            try:
                if e.is_symlink() or (not include_output_tree and _within(p.resolve(), out_resolved)):
                    continue
                if e.is_dir(follow_symlinks=False):
                    stack.append(p)
                    continue
                if not e.is_file(follow_symlinks=False):
                    continue
                if len(rows) >= max_files:
                    errors.append("file_limit_reached")
                    break
                size = p.stat().st_size
                if total + size > max_bytes:
                    errors.append("scan_size_limit_reached")
                    break
                total += size
                rel = p.relative_to(root).as_posix()
                kind = _kind(p)
                copied = None
                if p.suffix.lower() in SOURCE | {".map"} and copybytes + size <= 256 * 1024 * 1024 and size <= 32 * 1024 * 1024:
                    dst = out / "recovered" / "source-files" / _slug(origin) / Path(*PurePosixPath(rel).parts)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dst)
                    copied = dst.relative_to(out).as_posix()
                    copybytes += size
                rows.append({
                    "path": rel,
                    "origin": origin,
                    "name": p.name,
                    "kind": kind,
                    "size_bytes": size,
                    "sha256": _hash(p) if size < 512 * 1024 * 1024 else None,
                    "copied_source": copied,
                })
                if kind == "archive":
                    archives.append(p)
            except OSError as ex:
                errors.append(f"{p}: {ex}")
    return rows, archives, total, copybytes, errors


def extract_zip(
    archive: Path,
    out: Path,
    *,
    max_files: int = 8_000,
    max_bytes: int = 512 * 1024 * 1024,
) -> dict[str, Any]:
    """Safely extract ZIP packages under explicit file and uncompressed-byte budgets."""
    out.mkdir(parents=True, exist_ok=True)
    n = total = 0
    skipped: list[str] = []
    errors: list[str] = []
    limit_reason: str | None = None
    if max_files <= 0 or max_bytes <= 0:
        return {
            "status": "empty",
            "files_extracted": 0,
            "bytes_extracted": 0,
            "skipped": ["budget_exhausted"],
            "errors": [],
            "truncated": True,
            "limit_reason": "budget_exhausted",
        }
    try:
        with zipfile.ZipFile(archive) as z:
            for m in z.infolist():
                raw = m.filename.replace("\\", "/")
                rel = PurePosixPath(raw)
                if not raw or rel.is_absolute() or any(x in {"", ".", ".."} for x in rel.parts) or (rel.parts and ":" in rel.parts[0]):
                    skipped.append(raw[:120])
                    continue
                mode = (m.external_attr >> 16) & 65535
                if stat.S_ISLNK(mode) or m.is_dir():
                    continue
                if n >= max_files:
                    skipped.append("file_limit_reached")
                    limit_reason = "file_limit_reached"
                    break
                if m.file_size > max_bytes or total + m.file_size > max_bytes:
                    skipped.append("size_limit")
                    limit_reason = "size_limit"
                    break
                dst = out.joinpath(*rel.parts)
                if not _within(dst.resolve(), out.resolve()):
                    skipped.append("path_escape")
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                with z.open(m) as src, dst.open("wb") as target:
                    copied = 0
                    for block in iter(lambda: src.read(1024 * 1024), b""):
                        copied += len(block)
                        if copied > m.file_size or total + copied > max_bytes:
                            raise SourceRecoveryError("archive size limit")
                        target.write(block)
                n += 1
                total += copied
    except (OSError, zipfile.BadZipFile, SourceRecoveryError) as ex:
        return {
            "status": "failed",
            "error": str(ex),
            "files_extracted": n,
            "bytes_extracted": total,
            "skipped": skipped[:100],
            "errors": errors,
            "truncated": bool(limit_reason),
            "limit_reason": limit_reason,
        }
    return {
        "status": "partial" if limit_reason else ("succeeded" if n else "empty"),
        "files_extracted": n,
        "bytes_extracted": total,
        "skipped": skipped[:100],
        "errors": errors,
        "truncated": bool(limit_reason),
        "limit_reason": limit_reason,
    }


def _which(*names: str) -> str | None:
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


def _run(cmd: list[str], timeout: int = 300) -> dict[str, Any]:
    """Run without a shell; explicitly wrap Windows .bat/.cmd launchers via cmd.exe.

    Passing a pre-quoted string inside a list causes Python's list2cmdline to escape
    inner quotes and breaks paths containing spaces. Passing a single command string
    directly to CreateProcessW avoids double-quoting while keeping shell=False.
    """
    invocation: list[str] | str = cmd
    if os.name == "nt" and cmd and Path(cmd[0]).suffix.lower() in {".bat", ".cmd"}:
        comspec = os.getenv("COMSPEC", "cmd.exe")
        invocation = f'"{comspec}" /d /s /c "{subprocess.list2cmdline(cmd)}"'
    started = time.perf_counter()
    try:
        r = subprocess.run(
            invocation, shell=False, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            errors="replace", timeout=timeout, check=False,
        )
        return {
            "code": r.returncode,
            "stdout": r.stdout[:2_000_000],
            "stderr": r.stderr[-4_000:],
            "duration_seconds": round(time.perf_counter() - started, 4),
        }
    except subprocess.TimeoutExpired:
        return {
            "code": None,
            "status": "timed_out",
            "stdout": "",
            "stderr": "command_timeout",
            "duration_seconds": round(time.perf_counter() - started, 4),
        }
    except OSError as ex:
        return {
            "code": None,
            "status": "failed",
            "stdout": "",
            "stderr": f"{type(ex).__name__}: {ex}",
            "error": str(ex),
            "duration_seconds": round(time.perf_counter() - started, 4),
        }


def _write_logs(logs_dir: Path, stem: str, result: dict[str, Any]) -> tuple[str, str]:
    logs_dir.mkdir(parents=True, exist_ok=True)
    stdout_path = logs_dir / f"{stem}.stdout.txt"
    stderr_path = logs_dir / f"{stem}.stderr.txt"
    stdout_path.write_text(result.get("stdout", ""), encoding="utf-8", errors="replace")
    stderr_path.write_text(result.get("stderr", ""), encoding="utf-8", errors="replace")
    return str(stdout_path), str(stderr_path)


def _tools() -> dict[str, str | None]:
    t: dict[str, str | None] = {
        k: _which(*v)
        for k, v in {
            "ilspy": ("ilspycmd", "ilspycmd.exe"),
            "jadx": ("jadx", "jadx.bat", "jadx.exe"),
            "asar": ("asar", "asar.cmd", "asar.exe"),
            "pycdc": ("pycdc", "pycdc.exe"),
            "rizin": ("rizin", "rizin.exe", "rz"),
            "apktool": ("apktool", "apktool.bat", "apktool.exe"),
            "pylingual": ("pylingual", "pylingual.exe"),
            "pyinstxtractor-ng": ("pyinstxtractor-ng", "pyinstxtractor-ng.exe"),
            "reko": ("reko", "reko.exe"),
            "die": ("diec", "diec.exe"),
            "floss": ("floss", "floss.exe"),
            "capa": ("capa", "capa.exe"),
            "java": ("java", "java.exe"),
        }.items()
    }
    for key, env in (
        ("vineflower", "REVERSE_LENS_VINEFLOWER_JAR"),
        ("cfr", "REVERSE_LENS_CFR_JAR"),
        ("procyon", "REVERSE_LENS_PROCYON_JAR"),
    ):
        value = os.getenv(env)
        t[key] = str(Path(value).expanduser()) if value and Path(value).expanduser().is_file() else None
    try:
        t["angr"] = "python-module:angr" if importlib.util.find_spec("angr") else None
    except (ImportError, ValueError):
        t["angr"] = None
    gh = os.getenv("GHIDRA_HOME")
    paths = [Path(gh) / "support" / "analyzeHeadless.bat", Path(gh) / "support" / "analyzeHeadless"] if gh else []
    t["ghidra"] = next((str(path) for path in paths if path.is_file()), None) or _which("analyzeHeadless.bat", "analyzeHeadless")
    return t


def check_source_engines(catalog_path: Path | None = None) -> dict[str, Any]:
    """Single-source-of-truth readiness checker for config/source_engines.yaml."""
    c_path = catalog_path or (Path(__file__).resolve().parents[1] / "config" / "source_engines.yaml")
    catalog = yaml.safe_load(c_path.read_text(encoding="utf-8"))
    java_major = detect_java_major()
    dotnet_sdks = detect_dotnet_sdks()
    rows: list[dict[str, Any]] = []
    for engine in catalog.get("engines", []):
        commands = engine.get("commands", [])
        found_command = next((cmd for cmd in commands if shutil.which(cmd)), None)
        missing = [] if found_command or not commands else list(commands)
        missing_prerequisites: list[str] = []
        notes: list[str] = []
        ghidra_version: str | None = None
        rz_ghidra_available: bool | None = None
        if engine["engine_id"] == "ghidra" and os.getenv("GHIDRA_HOME"):
            ghidra_home = Path(os.environ["GHIDRA_HOME"]).expanduser()
            ghidra_support = ghidra_home / "support"
            if (ghidra_support / "analyzeHeadless.bat").is_file() or (ghidra_support / "analyzeHeadless").is_file():
                missing = []
                found_command = str(
                    ghidra_support / "analyzeHeadless.bat"
                    if (ghidra_support / "analyzeHeadless.bat").is_file()
                    else ghidra_support / "analyzeHeadless"
                )
            ghidra_version = detect_ghidra_version(ghidra_home)
            compat_ok, compat_reason = check_ghidra_java_compatibility(ghidra_version, java_major)
            if not compat_ok and compat_reason:
                missing_prerequisites.append(compat_reason)
        if engine["engine_id"] == "rizin" and found_command:
            rz_ghidra_available = detect_rz_ghidra(shutil.which(found_command) or found_command)
            if not rz_ghidra_available:
                notes.append("rz-ghidra plugin not detected: Rizin CFG/analysis (aflj) works, but pdg pseudocode is unavailable.")
        if engine["engine_id"] == "ilspy" and not dotnet_sdks:
            notes.append(".NET SDK not detected; installing or updating ilspycmd requires a .NET SDK (use ilspycmd 9.1.x for .NET 8).")
        missing_required_commands = [
            cmd for cmd in engine.get("required_commands", []) if shutil.which(cmd) is None
        ]
        missing_env = []
        for key in engine.get("environment", []):
            value = os.getenv(key)
            if not value:
                missing_env.append(key)
            elif key.endswith("_JAR") and not Path(value).expanduser().is_file():
                missing_env.append(f"{key} (missing file)")
            elif key == "GHIDRA_HOME" and not (
                (Path(value).expanduser() / "support" / "analyzeHeadless.bat").is_file()
                or (Path(value).expanduser() / "support" / "analyzeHeadless").is_file()
            ):
                missing_env.append(f"{key} (analyzeHeadless not found)")
        missing_modules = []
        for module in engine.get("python_modules", []):
            try:
                if importlib.util.find_spec(module) is None:
                    missing_modules.append(module)
            except (ImportError, ValueError):
                missing_modules.append(module)
        available_status = engine["status"] in {"integrated", "integrated_optional"}
        row: dict[str, Any] = {
            "engine_id": engine["engine_id"],
            "name": engine["name"],
            "category": engine.get("category"),
            "status": engine["status"],
            "ready": (
                available_status
                and not missing
                and not missing_required_commands
                and not missing_env
                and not missing_modules
                and not missing_prerequisites
            ),
            "found_command": found_command,
            "missing_commands": missing,
            "missing_required_commands": missing_required_commands,
            "missing_environment": missing_env,
            "missing_python_modules": missing_modules,
            "missing_prerequisites": missing_prerequisites,
            "formats": engine.get("formats", []),
            "purpose": engine.get("purpose", engine.get("output", "")),
            "limitations": engine.get("limitations", []),
        }
        if ghidra_version is not None:
            row["tool_version"] = ghidra_version
        if rz_ghidra_available is not None:
            row["rz_ghidra_available"] = rz_ghidra_available
        if notes:
            row["notes"] = notes
        rows.append(row)
    return {
        "schema_version": catalog.get("schema_version"),
        "runtime": {"java_major": java_major, "dotnet_sdks": dotnet_sdks},
        "engines": rows,
    }


def _aggregate_status(rows: list[dict[str, Any]], *, available: bool, has_candidates: bool) -> str:
    if not available:
        return "unavailable"
    if not has_candidates:
        return "not_applicable"
    statuses = [row.get("status") for row in rows]
    if "succeeded" in statuses:
        return "succeeded"
    if statuses and all(s == "timed_out" for s in statuses):
        return "timed_out"
    if statuses and all(s == "failed" for s in statuses):
        return "failed"
    if statuses and all(s == "empty" for s in statuses):
        return "empty"
    return "partial"


def _row_status(r: dict[str, Any], has_output: bool) -> str:
    if r.get("status") == "timed_out":
        return "timed_out"
    if r.get("status") == "failed":
        return "failed"
    if r.get("code") == 0 and has_output:
        return "succeeded"
    if r.get("code") == 0 and not has_output:
        return "empty"
    return "failed" if r.get("code") is not None else "partial"


def _decompile(
    files: list[Path],
    out: Path,
    t: dict[str, str | None],
    native: bool,
    *,
    primary_process_names: list[str] | None = None,
    max_engine_inputs: int = 1000,
    max_native_inputs: int = 12,
) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    logs_root = out / "_logs"
    result: dict[str, Any] = {}

    def run_group(key: str, candidates: list[Path], command, ext: str | None, timeout: int = 300) -> None:
        rows: list[dict[str, Any]] = []
        selected = candidates[:max_engine_inputs]
        if t.get(key):
            for i, p in enumerate(selected):
                d = out / key / f"{i + 1:02d}-{_slug(p.stem)}"
                d.mkdir(parents=True, exist_ok=True)
                r = _run(command(p, d), timeout)
                stdout_log, stderr_log = _write_logs(logs_root / key, f"{i + 1:02d}-{_slug(p.stem)}", r)
                found = list(d.rglob("*" + ext)) if ext else [x for x in d.rglob("*") if x.is_file()]
                rows.append({
                    "input": str(p),
                    "status": _row_status(r, bool(found)),
                    "return_code": r.get("code"),
                    "files": len(found),
                    "output_bytes": sum(x.stat().st_size for x in found if x.is_file()),
                    "output": str(d),
                    "stdout_log": stdout_log,
                    "stderr_log": stderr_log,
                    "duration_seconds": r.get("duration_seconds"),
                    "stderr": r.get("stderr", ""),
                })
        aggregate = _aggregate_status(rows, available=bool(t.get(key)), has_candidates=bool(candidates))
        omitted = max(0, len(candidates) - len(selected))
        if omitted and t.get(key):
            aggregate = "partial"
        result[key] = {
            "status": aggregate,
            "inputs_detected": len(candidates),
            "inputs_attempted": len(rows),
            "inputs_omitted": omitted,
            "input_limit": max_engine_inputs,
            "results": rows,
        }

    # .NET managed assemblies -> reconstructed C#.
    managed: list[Path] = []
    try:
        import pefile
        for p in files:
            if p.suffix.lower() in {".dll", ".exe"}:
                pe = None
                try:
                    pe = pefile.PE(str(p), fast_load=True)
                    idx = pefile.DIRECTORY_ENTRY.get("IMAGE_DIRECTORY_ENTRY_COM_DESCRIPTOR", 14)
                    if pe.OPTIONAL_HEADER.DATA_DIRECTORY[idx].Size:
                        managed.append(p)
                except Exception:
                    continue
                finally:
                    if pe is not None:
                        pe.close()
    except ImportError:
        pass
    run_group("ilspy", managed, lambda p, d: [t["ilspy"], "-p", "-o", str(d), str(p)], ".cs")

    # JVM: both Vineflower and CFR.
    jvm = [p for p in files if p.suffix.lower() in {".jar", ".war", ".ear", ".class"}]
    for k in ("vineflower", "cfr"):
        if t.get(k) and t.get("java"):
            run_group(
                k, jvm,
                lambda p, d, k=k: (
                    [t["java"], "-jar", t[k], "--folder", str(p), str(d)]
                    if k == "vineflower"
                    else [t["java"], "-jar", t[k], str(p), "--outputdir", str(d)]
                ),
                ".java",
            )
        else:
            result[k] = {"status": "unavailable", "inputs_detected": len(jvm), "results": []}

    # Android APK/DEX/AAB -> reconstructed Java and smali.
    android = [p for p in files if p.suffix.lower() in {".apk", ".dex", ".aab", ".apks", ".apkm", ".xapk", ".aar"}]
    run_group("jadx", android, lambda p, d: [t["jadx"], "--output-dir", str(d), str(p)], ".java", 600)

    # Python bytecode -> approximate .py (never writes empty 0-byte .py on failure).
    pyc_all = [p for p in files if p.suffix.lower() == ".pyc"]
    pyc = pyc_all[:max_engine_inputs]
    rows: list[dict[str, Any]] = []
    if t.get("pycdc"):
        for i, p in enumerate(pyc):
            pyc_meta = detect_pyc_version(p)
            d = out / "pycdc" / f"{i + 1:02d}-{_slug(p.stem)}.py"
            r = _run([t["pycdc"], str(p)])
            stdout_log, stderr_log = _write_logs(logs_root / "pycdc", f"{i + 1:02d}-{_slug(p.stem)}", r)
            stdout_text = r.get("stdout", "")
            wrote = False
            syntax_valid = False
            syntax_error: str | None = None
            if r.get("code") == 0 and stdout_text.strip():
                d.parent.mkdir(parents=True, exist_ok=True)
                d.write_text(stdout_text, encoding="utf-8")
                wrote = True
                syntax_valid, syntax_error = check_python_syntax(stdout_text)
            rows.append({
                "input": str(p),
                "status": _row_status(r, wrote),
                "return_code": r.get("code"),
                "pyc_magic": pyc_meta.get("pyc_magic"),
                "bytecode_version": pyc_meta.get("bytecode_version"),
                "syntax_valid": syntax_valid,
                "syntax_error": syntax_error,
                "files": int(wrote),
                "output_bytes": d.stat().st_size if wrote else 0,
                "output": str(d) if wrote else None,
                "stdout_log": stdout_log,
                "stderr_log": stderr_log,
                "duration_seconds": r.get("duration_seconds"),
                "stderr": r.get("stderr", ""),
            })
    pycdc_status = _aggregate_status(rows, available=bool(t.get("pycdc")), has_candidates=bool(pyc_all))
    if len(pyc_all) > len(pyc) and t.get("pycdc"):
        pycdc_status = "partial"
    result["pycdc"] = {
        "status": pycdc_status,
        "inputs_detected": len(pyc_all),
        "inputs_attempted": len(rows),
        "inputs_omitted": len(pyc_all) - len(pyc),
        "syntax_valid_count": sum(1 for row in rows if row.get("syntax_valid")),
        "input_limit": max_engine_inputs,
        "results": rows,
    }

    # Electron ASAR -> unpacked JS/HTML/resources.
    asars_all = [p for p in files if p.suffix.lower() == ".asar"]
    asars = asars_all[:max_engine_inputs]
    rows = []
    if t.get("asar"):
        for i, p in enumerate(asars):
            d = out / "asar" / f"{i + 1:02d}-{_slug(p.stem)}"
            d.mkdir(parents=True, exist_ok=True)
            r = _run([t["asar"], "extract", str(p), str(d)])
            stdout_log, stderr_log = _write_logs(logs_root / "asar", f"{i + 1:02d}-{_slug(p.stem)}", r)
            extracted_files = [x for x in d.rglob("*") if x.is_file()]
            rows.append({
                "input": str(p),
                "status": _row_status(r, bool(extracted_files)),
                "return_code": r.get("code"),
                "files": len(extracted_files),
                "output_bytes": sum(x.stat().st_size for x in extracted_files),
                "output": str(d),
                "stdout_log": stdout_log,
                "stderr_log": stderr_log,
                "duration_seconds": r.get("duration_seconds"),
                "stderr": r.get("stderr", ""),
            })
    asar_status = _aggregate_status(rows, available=bool(t.get("asar")), has_candidates=bool(asars_all))
    if len(asars_all) > len(asars) and t.get("asar"):
        asar_status = "partial"
    result["asar"] = {
        "status": asar_status,
        "inputs_detected": len(asars_all),
        "inputs_attempted": len(rows),
        "inputs_omitted": len(asars_all) - len(asars),
        "input_limit": max_engine_inputs,
        "results": rows,
    }

    # Native executable pseudocode is opt-in and prioritizes primary app EXEs.
    native_detected = sum(1 for path in files if _kind(path) == "native-binary")
    bins = prioritize_native_binaries(files, primary_process_names, limit=max_native_inputs)
    native_omitted = max(0, native_detected - len(bins))
    if native and t.get("ghidra"):
        script = Path(__file__).resolve().parents[2] / "scripts" / "ghidra" / "ExportFunctions.java"
        rows = []
        if script.is_file():
            for i, p in enumerate(bins):
                d = out / "ghidra" / f"{i + 1:02d}-{_slug(p.stem)}"
                project = d / "project"
                export = d / "functions.json"
                project.mkdir(parents=True, exist_ok=True)
                cmd = [
                    t["ghidra"], str(project), "ReverseLens_" + _slug(p.stem),
                    "-import", str(p), "-scriptPath", str(script.parent),
                    "-postScript", script.name, str(export), "300", "-deleteProject",
                ]
                r = _run(cmd, 900)
                stdout_log, stderr_log = _write_logs(logs_root / "ghidra", f"{i + 1:02d}-{_slug(p.stem)}", r)
                has_out = export.is_file() and export.stat().st_size > 0
                rows.append({
                    "input": str(p),
                    "status": _row_status(r, has_out),
                    "return_code": r.get("code"),
                    "output": str(export) if has_out else None,
                    "stdout_log": stdout_log,
                    "stderr_log": stderr_log,
                    "duration_seconds": r.get("duration_seconds"),
                    "stderr": r.get("stderr", ""),
                })
        ghidra_status = _aggregate_status(rows, available=True, has_candidates=bool(native_detected))
        if native_omitted and rows:
            ghidra_status = "partial"
        result["ghidra"] = {
            "status": ghidra_status,
            "inputs_detected": native_detected,
            "inputs_attempted": len(rows),
            "inputs_omitted": native_omitted,
            "input_limit": max_native_inputs,
            "results": rows,
        }
    elif native:
        result["ghidra"] = {"status": "unavailable", "inputs_detected": native_detected, "inputs_attempted": 0, "inputs_omitted": native_omitted, "input_limit": max_native_inputs, "results": []}
    else:
        result["ghidra"] = {"status": "not_requested", "inputs_detected": native_detected, "inputs_attempted": 0, "inputs_omitted": native_omitted, "input_limit": max_native_inputs, "results": []}

    if native and t.get("rizin"):
        rows = []
        for i, p in enumerate(bins):
            d = out / "rizin" / f"{i + 1:02d}-{_slug(p.stem)}.c"
            r = _run([t["rizin"], "-q", "-A", "-c", "s entry0; pdg", str(p)], 300)
            stdout_log, stderr_log = _write_logs(logs_root / "rizin", f"{i + 1:02d}-{_slug(p.stem)}", r)
            text = r.get("stdout", "")
            wrote = bool(r.get("code") == 0 and text.strip())
            if wrote:
                d.parent.mkdir(parents=True, exist_ok=True)
                d.write_text("/* Rizin + rz-ghidra pseudocode; not original source. */\n" + text, encoding="utf-8")
            rows.append({
                "input": str(p),
                "status": _row_status(r, wrote),
                "return_code": r.get("code"),
                "output": str(d) if wrote else None,
                "stdout_log": stdout_log,
                "stderr_log": stderr_log,
                "duration_seconds": r.get("duration_seconds"),
                "stderr": r.get("stderr", ""),
            })
        rizin_status = _aggregate_status(rows, available=True, has_candidates=bool(native_detected))
        if native_omitted and rows:
            rizin_status = "partial"
        result["rizin"] = {
            "status": rizin_status,
            "inputs_detected": native_detected,
            "inputs_attempted": len(rows),
            "inputs_omitted": native_omitted,
            "input_limit": max_native_inputs,
            "results": rows,
            "requires_plugin": "rz-ghidra",
        }
    elif native:
        result["rizin"] = {"status": "unavailable", "inputs_detected": native_detected, "inputs_attempted": 0, "inputs_omitted": native_omitted, "input_limit": max_native_inputs, "results": [], "requires_plugin": "rz-ghidra"}
    else:
        result["rizin"] = {"status": "not_requested", "inputs_detected": native_detected, "inputs_attempted": 0, "inputs_omitted": native_omitted, "input_limit": max_native_inputs, "results": [], "requires_plugin": "rz-ghidra"}

    from .source_recovery_addons import run_additional_engines
    result.update(run_additional_engines(
        files, out / "additional", t, native=native,
        primary_process_names=primary_process_names,
        max_engine_inputs=max_engine_inputs, max_native_inputs=max_native_inputs,
    ))
    return result


def _triage(
    files: list[Path],
    out: Path,
    t: dict[str, str | None],
    *,
    primary_process_names: list[str] | None = None,
    max_native_inputs: int = 12,
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    native_detected = sum(1 for path in files if _kind(path) == "native-binary")
    bins = prioritize_native_binaries(files, primary_process_names, limit=max_native_inputs)
    omitted = max(0, native_detected - len(bins))
    for k, args in (("die", ["--json"]), ("floss", ["--json"]), ("capa", ["-j"])):
        if not t.get(k):
            result[k] = {
                "status": "unavailable",
                "inputs_detected": native_detected,
                "inputs_attempted": 0,
                "inputs_omitted": omitted,
                "input_limit": max_native_inputs,
                "results": [],
            }
            continue
        rows: list[dict[str, Any]] = []
        for i, p in enumerate(bins):
            r = _run([t[k], *args, str(p)])
            d = out / k / f"{i + 1:02d}-{_slug(p.name)}.txt"
            has_out = bool(r.get("stdout", "").strip())
            if has_out:
                d.parent.mkdir(parents=True, exist_ok=True)
                d.write_text(r["stdout"], encoding="utf-8", errors="replace")
            rows.append({
                "input": str(p),
                "status": _row_status(r, has_out),
                "code": r.get("code"),
                "duration_seconds": r.get("duration_seconds"),
                "artifact": str(d) if has_out else None,
                "stderr": r.get("stderr", ""),
            })
        status = _aggregate_status(rows, available=True, has_candidates=bool(native_detected))
        if omitted and rows:
            status = "partial"
        result[k] = {
            "status": status,
            "inputs_detected": native_detected,
            "inputs_attempted": len(rows),
            "inputs_omitted": omitted,
            "input_limit": max_native_inputs,
            "results": rows,
            "purpose": "binary triage, not source decompilation",
        }
    return result


def _browser(out: Path, rows: list[dict[str, Any]]) -> None:
    links = [(r["copied_source"], r["name"], r["path"], r["kind"]) for r in rows if r.get("copied_source")]
    for folder in (out / "recovered", out / "decompiled", out / "extracted", out / "analysis"):
        if folder.exists():
            links.extend(
                (p.relative_to(out).as_posix(), p.name, p.relative_to(out).as_posix(), "reconstructed/extracted")
                for p in folder.rglob("*")
                if p.is_file() and p.suffix.lower() in SOURCE | {".txt", ".json"}
            )
    seen: set[str] = set()
    unique_links = []
    for item in links:
        if item[0] not in seen:
            seen.add(item[0])
            unique_links.append(item)
    body = "".join(
        f'<tr data-q="{html.escape(n + " " + path + " " + kind, quote=True)}">'
        f'<td>{html.escape(kind)}</td>'
        f'<td><a href="{html.escape(h, quote=True)}">{html.escape(n)}</a></td>'
        f'<td><code>{html.escape(path)}</code></td></tr>'
        for h, n, path, kind in unique_links[:12000]
    )
    page = (
        '<!doctype html><meta charset="utf-8"><title>ReverseLens source browser</title>'
        '<h1>Recovered files</h1><input id="q" placeholder="Filter files">'
        '<table><tr><th>Type</th><th>File</th><th>Path</th></tr>'
        + body
        + '</table><script>const q=document.getElementById("q");'
        'q.oninput=()=>{for(const r of document.querySelectorAll("tr[data-q]"))'
        'r.hidden=!r.dataset.q.toLowerCase().includes(q.value.toLowerCase())}</script>'
    )
    (out / "source-browser.html").write_text(page, encoding="utf-8")
    (out / "source-recovery.code-workspace").write_text(json.dumps({"folders": [{"path": "."}]}, indent=2), encoding="utf-8")


def _extract_source_maps(files: list[Path], out: Path) -> dict[str, Any]:
    """Materialize embedded original source code from local JavaScript source maps."""
    root = out / "recovered" / "source-maps"
    reports: list[dict[str, Any]] = []
    extracted = 0
    total_bytes = 0
    for index, p in enumerate(files):
        if p.suffix.lower() != ".map":
            continue
        report: dict[str, Any] = {"path": str(p), "status": "unreadable", "embedded_sources": 0, "written_files": 0}
        try:
            if p.stat().st_size > 10 * 1024 * 1024:
                report["status"] = "skipped_oversize"
                reports.append(report)
                continue
            data = json.loads(p.read_text(encoding="utf-8-sig"))
            sources = data.get("sources", []) if isinstance(data, dict) else []
            contents = data.get("sourcesContent", []) if isinstance(data, dict) else []
            if not isinstance(contents, list):
                report["status"] = "no_embedded_sources"
                reports.append(report)
                continue
            report["status"] = "parsed"
            base = root / f"{index + 1:04d}-{_slug(p.stem)}"
            for number, content in enumerate(contents[:4000]):
                if not isinstance(content, str) or not content:
                    continue
                encoded = content.encode("utf-8")
                if total_bytes + len(encoded) > 256 * 1024 * 1024:
                    report["status"] = "partial_size_limit"
                    break
                source_name = sources[number] if number < len(sources) and isinstance(sources[number], str) else f"source-{number}.js"
                normalized = source_name.replace("\\", "/").lstrip("/")
                parts = [_slug(part) for part in PurePosixPath(normalized).parts if part not in {"", ".", ".."}]
                if not parts:
                    parts = [f"source-{number}.js"]
                relative = Path(*parts)
                if not relative.suffix:
                    relative = relative.with_suffix(".js")
                target = base / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
                extracted += 1
                total_bytes += len(encoded)
                report["written_files"] += 1
            report["embedded_sources"] = sum(1 for item in contents if isinstance(item, str) and item)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as ex:
            report["error"] = f"{type(ex).__name__}: {ex}"
        reports.append(report)
    return {"reports": reports, "embedded_source_files_written": extracted, "embedded_source_bytes": total_bytes}


def _reconstruction_summary(
    decompilers: dict[str, Any],
    reconstructed_source_files: int,
    *,
    requested: bool,
    native_pseudocode_files: int = 0,
    native_analysis_files: int = 0,
    asar_extracted_files: int = 0,
    asar_extracted_source_files: int = 0,
) -> dict[str, Any]:
    """Separate real decompiler execution from inventory and package extraction."""
    if not requested:
        return {
            "status": "not_requested",
            "engines_applicable": 0,
            "engines_ready": 0,
            "engines_attempted": 0,
            "engines_failed": 0,
            "engines_timed_out": 0,
            "reconstructed_source_files": reconstructed_source_files,
            "native_pseudocode_files": native_pseudocode_files,
            "native_analysis_files": native_analysis_files,
            "asar_extracted_files": asar_extracted_files,
            "asar_extracted_source_files": asar_extracted_source_files,
        }

    applicable = ready = attempted = failed = timed_out = not_requested = unavailable = not_applicable = 0
    for details in decompilers.values():
        if not isinstance(details, dict):
            continue
        input_count = int(details.get("inputs_detected", details.get("inputs_attempted", 0)) or 0)
        engine_status = str(details.get("status") or "unknown")
        results = details.get("results") if isinstance(details.get("results"), list) else []
        if input_count > 0:
            if engine_status in {"not_applicable", "unsupported", "unsupported_format"}:
                not_applicable += 1
            else:
                applicable += 1
                if engine_status == "unavailable":
                    unavailable += 1
                elif engine_status == "not_requested":
                    not_requested += 1
                else:
                    ready += 1
        attempted_rows = [
            row for row in results
            if isinstance(row, dict) and row.get("status") not in {"unavailable", "not_applicable", "not_requested"}
        ]
        attempted += len(attempted_rows)
        failed += sum(1 for row in attempted_rows if row.get("status") in {"failed", "error"})
        timed_out += sum(1 for row in attempted_rows if row.get("status") in {"timed_out", "timeout"})
        if not results and int(details.get("inputs_attempted", 0) or 0) > 0 and engine_status not in {"unavailable", "not_requested"}:
            attempted += int(details.get("inputs_attempted", 0) or 0)
        if engine_status == "timed_out":
            timed_out += 1
        elif engine_status == "failed":
            failed += 1

    if reconstructed_source_files:
        status = "partial_output" if failed or timed_out else "output_generated"
    elif native_pseudocode_files or native_analysis_files:
        status = "evidence_only"
    elif asar_extracted_files or asar_extracted_source_files:
        status = "package_extracted"
    elif attempted:
        status = "attempted_no_output"
    elif applicable == 0:
        status = "no_compatible_inputs"
    elif unavailable and ready == 0:
        status = "blocked_missing_dependencies"
    elif ready == 0 and not_requested:
        status = "not_requested"
    elif ready == 0:
        status = "blocked_missing_dependencies"
    else:
        status = "not_run"

    return {
        "status": status,
        "engines_applicable": applicable,
        "engines_ready": ready,
        "engines_unavailable": unavailable,
        "engines_not_requested": not_requested,
        "engines_not_applicable": not_applicable,
        "engines_attempted": attempted,
        "engines_failed": failed,
        "engines_timed_out": timed_out,
        "reconstructed_source_files": reconstructed_source_files,
        "native_pseudocode_files": native_pseudocode_files,
        "native_analysis_files": native_analysis_files,
        "asar_extracted_files": asar_extracted_files,
        "asar_extracted_source_files": asar_extracted_source_files,
        "interpretation": (
            "Inventory and package extraction (including Electron ASAR) are not code reconstruction. "
            "Native pseudocode and binary-analysis evidence are reported separately and never counted as reconstructed source."
        ),
    }


def run_source_recovery(
    input_path: Path,
    output_dir: Path,
    *,
    max_files: int = MAX_FILES,
    max_total_mb: int = 4096,
    extract_archives: bool = True,
    decompile: bool = True,
    native: bool = False,
    analysis: bool = False,
    primary_process_names: list[str] | None = None,
    max_engine_inputs: int = 1000,
    max_native_inputs: int = 12,
) -> dict[str, Any]:
    raw = input_path.expanduser()
    if raw.is_symlink():
        raise SourceRecoveryError("Symlink input is not accepted.")
    source = raw.resolve()
    if not source.exists():
        raise SourceRecoveryError("Input does not exist.")
    root = source.parent if source.is_file() else source
    if not root.is_dir():
        raise SourceRecoveryError("Use an application directory or executable path.")
    out = output_dir.expanduser().resolve()
    if _within(out, root.resolve()):
        raise SourceRecoveryError("Output directory must be outside the application directory.")
    if not 1 <= max_files <= 100000 or not 64 <= max_total_mb <= 32768:
        raise SourceRecoveryError("Scan limits outside safe range.")
    if not 1 <= max_engine_inputs <= 10000:
        raise SourceRecoveryError("Per-engine input limit must be between 1 and 10000.")
    if not 1 <= max_native_inputs <= 1000:
        raise SourceRecoveryError("Native-analysis input limit must be between 1 and 1000.")
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()

    max_bytes = max_total_mb * 1024 * 1024
    rows, archives, scanned, copied, errors = _scan(root, out, "application", max_files, max_bytes)
    files = [root / r["path"] for r in rows if (root / r["path"]).is_file()]
    archive_reports: list[dict[str, Any]] = []
    extracted: list[Path] = []
    archive_files_extracted = 0
    archive_bytes_extracted = 0
    # Reserve budget for every extracted member, even if a later filesystem scan
    # cannot read that member. This keeps the aggregate cap conservative.
    budget_files_used = len(rows)
    budget_bytes_used = scanned
    if extract_archives:
        zip_archives = [path for path in archives if path.suffix.lower() != ".asar"]
        if len(zip_archives) > 40:
            errors.append("archive_count_limit_reached")
        for i, p in enumerate(zip_archives[:40]):
            remaining_files = max_files - budget_files_used
            remaining_bytes = max_bytes - budget_bytes_used
            if remaining_files <= 0:
                errors.append("archive_file_limit_reached")
                break
            if remaining_bytes <= 0:
                errors.append("archive_size_limit_reached")
                break
            d = out / "extracted" / f"{i + 1:02d}-{_slug(p.stem)}"
            r = extract_zip(
                p,
                d,
                max_files=min(8_000, remaining_files),
                max_bytes=min(512 * 1024 * 1024, remaining_bytes),
            )
            archive_reports.append({"archive": str(p), **r})
            extracted_file_count = int(r.get("files_extracted", 0) or 0)
            extracted_byte_count = int(r.get("bytes_extracted", 0) or 0)
            archive_files_extracted += extracted_file_count
            archive_bytes_extracted += extracted_byte_count
            budget_files_used += extracted_file_count
            budget_bytes_used += extracted_byte_count
            if r.get("limit_reason") == "file_limit_reached":
                errors.append("archive_file_limit_reached")
            elif r.get("limit_reason") == "size_limit":
                errors.append("archive_size_limit_reached")
            if r.get("files_extracted"):
                extracted.append(d)
                # Extracted directories live under the report directory. Scan only
                # this explicit subtree rather than treating it as generated output.
                extra, _, extra_scanned, n, errs = _scan(
                    d,
                    out,
                    "archive-" + d.name,
                    max_files=int(r["files_extracted"]),
                    max_bytes=max(1, int(r.get("bytes_extracted", 0) or 0)),
                    include_output_tree=True,
                )
                rows.extend(extra)
                scanned += extra_scanned
                copied += n
                errors.extend(errs)
                files.extend(d / row["path"] for row in extra if (d / row["path"]).is_file())

    tools = _tools()
    dec = (
        _decompile(
            files, out / "decompiled", tools, native,
            primary_process_names=primary_process_names,
            max_engine_inputs=max_engine_inputs, max_native_inputs=max_native_inputs,
        )
        if decompile
        else {"status": "not_requested"}
    )
    asar_dirs = [
        Path(r["output"])
        for r in (dec.get("asar", {}).get("results", []) if isinstance(dec, dict) else [])
        if r.get("output") and r.get("status") == "succeeded"
    ]
    for d in asar_dirs:
        remaining_files = max_files - budget_files_used
        remaining_bytes = max_bytes - budget_bytes_used
        if remaining_files <= 0:
            errors.append("asar_file_limit_reached")
            break
        if remaining_bytes <= 0:
            errors.append("asar_size_limit_reached")
            break
        extra, _, extra_scanned, n, errs = _scan(
            d,
            out,
            "asar-" + d.name,
            remaining_files,
            remaining_bytes,
            include_output_tree=True,
        )
        rows.extend(extra)
        scanned += extra_scanned
        budget_files_used += len(extra)
        budget_bytes_used += extra_scanned
        copied += n
        errors.extend(errs)
        if "file_limit_reached" in errs:
            errors.append("asar_file_limit_reached")
        if "scan_size_limit_reached" in errs:
            errors.append("asar_size_limit_reached")
        files.extend(d / row["path"] for row in extra if (d / row["path"]).is_file())

    triage = (
        _triage(
            files, out / "analysis", tools,
            primary_process_names=primary_process_names, max_native_inputs=max_native_inputs,
        )
        if analysis
        else {"status": "not_requested"}
    )
    maps = _extract_source_maps(files, out)

    original = sum(r["kind"] == "source" for r in rows)
    copied_count = sum(r["kind"] == "source" and bool(r.get("copied_source")) for r in rows)
    source_maps_copied = sum(r["kind"] == "source-map" and bool(r.get("copied_source")) for r in rows)
    archive_bytes_extracted = sum(int(r.get("bytes_extracted", 0) or 0) for r in archive_reports)
    # Count only decompiler-emitted files (exclude raw extracted archive/ASAR copies and _logs).
    reconstructed = 0
    native_pseudocode_files = 0
    native_analysis_files = 0
    asar_extracted_files = 0
    asar_extracted_source_files = 0
    dec_dir = out / "decompiled"
    native_engine_dirs = {"ghidra", "rizin", "angr", "reko"}
    if dec_dir.exists():
        for p in dec_dir.rglob("*"):
            if not p.is_file() or "_logs" in p.parts or p.stat().st_size == 0:
                continue
            relative_parts = set(p.relative_to(dec_dir).parts)
            if "asar" in relative_parts:
                asar_extracted_files += 1
                if p.suffix.lower() in SOURCE:
                    asar_extracted_source_files += 1
                continue
            if native_engine_dirs.intersection(relative_parts):
                native_analysis_files += 1
                if p.suffix.lower() in {".c", ".h"}:
                    native_pseudocode_files += 1
                continue
            if p.suffix.lower() in SOURCE:
                reconstructed += 1

    kind_counts: dict[str, int] = {}
    for r in rows:
        k = r["kind"]
        kind_counts[k] = kind_counts.get(k, 0) + 1

    reconstruction = _reconstruction_summary(
        dec if isinstance(dec, dict) else {},
        reconstructed,
        requested=decompile,
        native_pseudocode_files=native_pseudocode_files,
        native_analysis_files=native_analysis_files,
        asar_extracted_files=asar_extracted_files,
        asar_extracted_source_files=asar_extracted_source_files,
    )
    limit_markers = {
        "file_limit_reached", "scan_size_limit_reached",
        "archive_file_limit_reached", "archive_size_limit_reached", "archive_count_limit_reached",
        "asar_file_limit_reached", "asar_size_limit_reached",
    }
    archive_limit_rows = [
        row for row in archive_reports
        if row.get("truncated") or row.get("limit_reason")
    ]
    scan_limit_reached = bool(limit_markers.intersection(errors) or archive_limit_rows)
    scan_completeness = {
        "status": "partial" if errors or scan_limit_reached else "complete",
        "max_files": max_files,
        "max_total_mb": max_total_mb,
        "files_inventoried": len(rows),
        "bytes_scanned": scanned,
        "scan_limit_reached": scan_limit_reached,
        "limit_markers": sorted(limit_markers.intersection(errors)),
        "archive_limit_count": len(archive_limit_rows),
        "errors": errors[:200],
    }

    result: dict[str, Any] = {
        "status": "succeeded" if copied_count or reconstructed or archive_files_extracted or asar_extracted_files or maps["embedded_source_files_written"] else "partial",
        "input": str(source),
        "application_root": str(root),
        "max_engine_inputs": max_engine_inputs,
        "max_native_inputs": max_native_inputs,
        "source_revision": source_revision_metadata(),
        "files_inventoried": len(rows),
        "kind_counts": kind_counts,
        "bytes_scanned": scanned,
        "original_source_detected": original,
        "original_source_copied": copied_count,
        "source_maps_copied": source_maps_copied,
        "archive_files_extracted": archive_files_extracted,
        "archive_bytes_extracted": archive_bytes_extracted,
        "asar_extracted_files": asar_extracted_files,
        "asar_extracted_source_files": asar_extracted_source_files,
        "reconstructed_source_files": reconstructed,
        "native_pseudocode_files": native_pseudocode_files,
        "native_analysis_files": native_analysis_files,
        "reconstruction_status": reconstruction["status"],
        "reconstruction": reconstruction,
        "scan_completeness": scan_completeness,
        "source_maps_extracted": maps["embedded_source_files_written"],
        "archive_extraction": archive_reports,
        "source_maps": maps,
        "tools": {k: "available" if v else "unavailable" for k, v in tools.items()},
        "decompilers": dec,
        "binary_triage": triage,
        "errors": errors[:200],
        "started_at": started,
        "finished_at": time.time(),
        "limitations": [
            "Exact source is available only when source ships with the application or is embedded in source maps.",
            "Decompiler output is reconstructed; comments, names and project metadata may be lost.",
            "Native pseudocode is not original C/C++/Rust/Go source.",
            "Protected or obfuscated code may remain unavailable; target is scanned read-only.",
            "A successful inventory status does not imply source reconstruction; consult reconstruction_status.",
            "ZIP/JAR content is inventoried from the extracted report subtree under the same aggregate file and byte budgets.",
        ],
    }
    (out / "file-inventory.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (out / "source-recovery.md").write_text("# ReverseLens source-recovery report\n\n" + json.dumps(result, indent=2) + "\n", encoding="utf-8")
    _browser(out, rows)
    return result
