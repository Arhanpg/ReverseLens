"""Desktop engine catalog: capabilities, installation metadata and adapter availability."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


class EngineRegistryError(ValueError):
    """Raised when the desktop engine catalog is malformed."""


ALLOWED_STATUSES = {
    "integrated",
    "integrated_optional",
    "candidate",
    "deprecated",
}


@dataclass(frozen=True)
class DesktopEngine:
    engine_id: str
    name: str
    category: str
    role: str
    status: str
    priority: str
    platforms: tuple[str, ...]
    adapter: str | None
    capabilities: tuple[str, ...]
    limitations: tuple[str, ...]
    installation: dict[str, Any]
    raw: dict[str, Any]

    @property
    def executable_adapter(self) -> bool:
        return bool(self.adapter) and self.status in {"integrated", "integrated_optional"}


@dataclass(frozen=True)
class DesktopEngineCatalog:
    schema_version: str
    engines: tuple[DesktopEngine, ...]

    def by_id(self) -> dict[str, DesktopEngine]:
        return {engine.engine_id: engine for engine in self.engines}

    def executable_ids(self) -> frozenset[str]:
        return frozenset(engine.engine_id for engine in self.engines if engine.executable_adapter)

    def list_category(self, category: str) -> list[DesktopEngine]:
        return [engine for engine in self.engines if engine.category == category]


def default_engine_registry_path() -> Path:
    return Path(__file__).resolve().parents[1] / "config" / "desktop_engines.yaml"


def validate_engine_registry_data(data: Any) -> tuple[list[str], DesktopEngineCatalog | None]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["desktop_engines.yaml must be a YAML mapping"], None
    if data.get("schema_version") != "1.0.0":
        errors.append("desktop_engines.yaml: schema_version must be '1.0.0'")
    raw_engines = data.get("engines")
    if not isinstance(raw_engines, list) or not raw_engines:
        return errors + ["desktop_engines.yaml: engines must be a non-empty list"], None

    engines: list[DesktopEngine] = []
    seen: set[str] = set()
    required = ("engine_id", "name", "category", "role", "status", "priority", "platforms", "capabilities", "limitations", "installation")
    for index, raw in enumerate(raw_engines):
        prefix = f"engine[{index}]"
        if not isinstance(raw, dict):
            errors.append(f"{prefix}: must be a mapping")
            continue
        missing = [key for key in required if key not in raw]
        if missing:
            errors.append(f"{prefix}: missing fields {', '.join(missing)}")
            continue
        engine_id = raw.get("engine_id")
        if not isinstance(engine_id, str) or not engine_id or any(ch not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for ch in engine_id):
            errors.append(f"{prefix}: invalid engine_id")
            continue
        if engine_id in seen:
            errors.append(f"{prefix}: duplicate engine_id '{engine_id}'")
            continue
        seen.add(engine_id)
        status = raw.get("status")
        if status not in ALLOWED_STATUSES:
            errors.append(f"{prefix}: invalid status '{status}'")
        for field in ("name", "category", "role", "priority"):
            if not isinstance(raw.get(field), str) or not raw[field].strip():
                errors.append(f"{prefix}: {field} must be a non-empty string")
        for field in ("platforms", "capabilities", "limitations"):
            values = raw.get(field)
            if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
                errors.append(f"{prefix}: {field} must be a list of non-empty strings")
        if raw.get("adapter") is not None and not isinstance(raw.get("adapter"), str):
            errors.append(f"{prefix}: adapter must be a string or null")
        if status in {"integrated", "integrated_optional"} and not raw.get("adapter"):
            errors.append(f"{prefix}: integrated engines require an adapter")
        installation = raw.get("installation")
        if not isinstance(installation, dict) or not isinstance(installation.get("method"), str):
            errors.append(f"{prefix}: installation.method is required")
            installation = {}

        engines.append(DesktopEngine(
            engine_id=engine_id,
            name=str(raw.get("name", "")),
            category=str(raw.get("category", "")),
            role=str(raw.get("role", "")),
            status=str(status),
            priority=str(raw.get("priority", "")),
            platforms=tuple(raw.get("platforms", []) if isinstance(raw.get("platforms"), list) else []),
            adapter=raw.get("adapter"),
            capabilities=tuple(raw.get("capabilities", []) if isinstance(raw.get("capabilities"), list) else []),
            limitations=tuple(raw.get("limitations", []) if isinstance(raw.get("limitations"), list) else []),
            installation=installation,
            raw=raw,
        ))

    if errors:
        return errors, None
    return [], DesktopEngineCatalog(
        schema_version="1.0.0",
        engines=tuple(engines),
    )


def load_engine_registry(path: Path | None = None) -> DesktopEngineCatalog:
    source = path or default_engine_registry_path()
    if not source.is_file():
        raise EngineRegistryError(f"Desktop engine registry not found: {source}")
    try:
        data = yaml.safe_load(source.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise EngineRegistryError(f"Cannot read desktop engine registry: {type(exc).__name__}: {exc}") from exc
    errors, catalog = validate_engine_registry_data(data)
    if errors or catalog is None:
        raise EngineRegistryError("; ".join(errors))
    return catalog


def engine_availability() -> list[dict[str, Any]]:
    """Return static adapter status plus dependency/tool availability hints."""
    catalog = load_engine_registry()
    import importlib.util
    import os
    import shutil
    import subprocess

    module_map = {
        "appium-wincore": "appium",
        "pywinauto": "pywinauto",
        "pefile": "pefile",
        "lief": "lief",
        "ilspycmd": None,
        "playwright-cdp": "playwright",
    }
    command_map = {
        "appium-wincore": ("appium", "appium.cmd"),
        "winapp-cli": ("winapp", "winapp.exe"),
        "ilspycmd": ("ilspycmd", "ilspycmd.exe"),
        "ghidra-headless": ("analyzeHeadless.bat", "analyzeHeadless"),
        "tesseract-ocr": ("tesseract", "tesseract.exe"),
        "ffmpeg": ("ffmpeg", "ffmpeg.exe"),
        "ffmpeg": ("ffmpeg", "ffmpeg.exe"),
        "ffprobe": ("ffprobe", "ffprobe.exe"),
        "sysinternals-procmon": ("Procmon64.exe", "Procmon.exe"),
    }
    rows: list[dict[str, Any]] = []
    for engine in catalog.engines:
        missing: list[str] = []
        module = module_map.get(engine.engine_id)
        if module and importlib.util.find_spec(module) is None:
            missing.append(f"python:{module}")
        executable = None
        for command in command_map.get(engine.engine_id, ()):
            executable = shutil.which(command)
            if executable:
                break
        if command_map.get(engine.engine_id) and not executable:
            missing.append("command:" + "/".join(command_map[engine.engine_id]))

        if engine.engine_id == "appium-wincore":
            node = shutil.which("node") or shutil.which("node.exe")
            if not node:
                missing.append("command:node")
            else:
                try:
                    node_result = subprocess.run(
                        [node, "-p", "process.versions.node"],
                        capture_output=True, text=True, errors="replace",
                        timeout=10, check=False, shell=False,
                    )
                    import re
                    match = re.fullmatch(r"\s*(\d+)\.(\d+)\.(\d+)\s*", node_result.stdout)
                    supported = False
                    if match:
                        major, minor, patch = map(int, match.groups())
                        supported = (
                            (major == 22 and (minor, patch) >= (22, 2))
                            or (major == 24 and (minor, patch) >= (15, 0))
                            or major >= 26
                        )
                    if not supported:
                        missing.append("node:require_22.22.2_or_24.15_or_26_plus")
                except (OSError, subprocess.TimeoutExpired):
                    missing.append("node:version_check_failed")

        if engine.engine_id == "playwright-cdp" and not os.getenv("REVERSE_LENS_CDP_URL"):
            missing.append("config:REVERSE_LENS_CDP_URL")

        if engine.engine_id == "ilspycmd":
            command = shutil.which("ilspycmd") or shutil.which("ilspycmd.exe")
            if not command:
                missing.append("command:ilspycmd")

        if engine.engine_id == "appium-wincore" and executable:
            try:
                command = [executable, "driver", "list", "--installed"]
                invocation = (
                    [os.getenv("COMSPEC", "cmd.exe"), "/d", "/s", "/c", subprocess.list2cmdline(command)]
                    if Path(executable).suffix.lower() in {".cmd", ".bat"}
                    else command
                )
                result = subprocess.run(
                    invocation,
                    capture_output=True, text=True, errors="replace",
                    timeout=30, check=False, shell=False,
                )
                if result.returncode != 0 or "wincore" not in (result.stdout + result.stderr).lower():
                    missing.append("appium-driver:wincore")
            except (OSError, subprocess.TimeoutExpired):
                missing.append("appium-driver:wincore")
        rows.append({
            "engine_id": engine.engine_id,
            "name": engine.name,
            "status": engine.status,
            "adapter_available": engine.executable_adapter,
            "dependencies_missing": missing,
            "ready": engine.executable_adapter and not missing,
        })
    return rows
