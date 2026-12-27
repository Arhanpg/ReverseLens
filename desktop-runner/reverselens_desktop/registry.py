"""Single-source-of-truth registry loader and validator for desktop targets and test profiles."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .engine_registry import load_engine_registry

APP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
PROCESS_NAME_RE = re.compile(r"^[A-Za-z0-9_.+ -]{1,100}$")
PACKAGE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{1,127}$")

# Engine IDs are maintained centrally in config/desktop_engines.yaml.
ALLOWED_ENGINE_IDS = frozenset(load_engine_registry().by_id())
ALLOWED_INSTALL_MODES = frozenset({"winget_or_preinstalled", "preinstalled_only"})
ALLOWED_PACKAGE_MANAGERS = frozenset({"winget", "none"})
ALLOWED_INSTALL_METHODS = frozenset({
    "winget_official",
    "adobe_creative_cloud",
    "blackmagic_official_installer",
    "unity_hub",
    "epic_games_launcher",
    "autodesk_installer",
    "manual_vendor_installer",
})
ALLOWED_UNINSTALL_POLICIES = frozenset({
    "uninstall_if_installed_by_runner",
    "never_uninstall_unless_installed_by_runner",
})
ALLOWED_TESTING_STATUSES = frozenset({
    "integrated",
    "prototype",
    "candidate",
    "manual_only",
    "not_tested",
    "passed_local_acceptance",
    "failed_local_acceptance",
})


class RegistryValidationError(ValueError):
    """Raised when the desktop target catalog or test profile configuration is invalid."""


@dataclass(frozen=True)
class InstallationSpec:
    mode: str
    package_manager: str
    package_id: str | None
    expected_publisher: str | None
    official_install_method: str
    uninstall_policy: str
    start_menu_label: str | None = None

    @property
    def supports_winget(self) -> bool:
        return self.mode == "winget_or_preinstalled" and self.package_manager == "winget" and bool(self.package_id)

    @property
    def permits_uninstall(self) -> bool:
        return self.uninstall_policy == "uninstall_if_installed_by_runner"


@dataclass(frozen=True)
class ProcessSpec:
    primary: tuple[str, ...]
    secondary: tuple[str, ...] = ()

    @property
    def all_names(self) -> list[str]:
        seen: list[str] = []
        for item in (*self.primary, *self.secondary):
            if item not in seen:
                seen.append(item)
        return seen


@dataclass(frozen=True)
class AnalysisSpec:
    engines: tuple[str, ...]
    optional_engines: tuple[str, ...] = ()

    @property
    def all_allowed_engines(self) -> set[str]:
        return set(self.engines) | set(self.optional_engines)


@dataclass(frozen=True)
class TestProfileRef:
    profile_id: str
    requires_interactive_desktop: bool = True
    requires_disposable_project: bool = True
    requires_manual_operator: bool = True


@dataclass(frozen=True)
class EvidenceSpec:
    screenshots: bool = True
    recording: bool = True
    ui_tree: bool = True
    process_inventory: bool = True
    pe_inventory: bool = True


@dataclass(frozen=True)
class DesktopTarget:
    application_id: str
    display_name: str
    category: str
    platform: str
    installation: InstallationSpec
    processes: ProcessSpec
    analysis: AnalysisSpec
    test_profile: TestProfileRef
    evidence: EvidenceSpec
    aliases: tuple[str, ...] = ()
    publisher: str | None = None
    testing_status: str = "not_tested"
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "application_id": self.application_id,
            "display_name": self.display_name,
            "aliases": list(self.aliases),
            "category": self.category,
            "platform": self.platform,
            "publisher": self.publisher,
            "installation": {
                "mode": self.installation.mode,
                "package_manager": self.installation.package_manager,
                "package_id": self.installation.package_id,
                "expected_publisher": self.installation.expected_publisher,
                "official_install_method": self.installation.official_install_method,
                "uninstall_policy": self.installation.uninstall_policy,
                "start_menu_label": self.installation.start_menu_label,
            },
            "processes": {
                "primary": list(self.processes.primary),
                "secondary": list(self.processes.secondary),
            },
            "analysis": {
                "engines": list(self.analysis.engines),
                "optional_engines": list(self.analysis.optional_engines),
            },
            "test_profile": {
                "profile_id": self.test_profile.profile_id,
                "requires_interactive_desktop": self.test_profile.requires_interactive_desktop,
                "requires_disposable_project": self.test_profile.requires_disposable_project,
                "requires_manual_operator": self.test_profile.requires_manual_operator,
            },
            "evidence": {
                "screenshots": self.evidence.screenshots,
                "recording": self.evidence.recording,
                "ui_tree": self.evidence.ui_tree,
                "process_inventory": self.evidence.process_inventory,
                "pe_inventory": self.evidence.pe_inventory,
            },
            "testing_status": self.testing_status,
            "notes": self.notes,
        }


@dataclass(frozen=True)
class DesktopCatalog:
    schema_version: str
    updated_at: str
    categories: tuple[str, ...]
    targets: tuple[DesktopTarget, ...]
    profiles: dict[str, dict[str, Any]] = field(default_factory=dict)

    def by_id(self) -> dict[str, DesktopTarget]:
        return {target.application_id: target for target in self.targets}

    def allowed_package_ids(self) -> set[str]:
        return {
            target.installation.package_id
            for target in self.targets
            if target.installation.supports_winget and target.installation.package_id
        }

    def get(self, identifier: str) -> DesktopTarget:
        needle = identifier.strip().lower()
        if not needle:
            raise KeyError("Empty application identifier.")
        for target in self.targets:
            if target.application_id.lower() == needle:
                return target
            if target.display_name.lower() == needle:
                return target
            if target.installation.package_id and target.installation.package_id.lower() == needle:
                return target
            if any(alias.lower() == needle for alias in target.aliases):
                return target
        available = ", ".join(t.application_id for t in self.targets)
        raise KeyError(f"Unknown desktop application '{identifier}'. Valid IDs: {available}")

    def list_targets(self, category: str | None = None) -> list[DesktopTarget]:
        if category is None:
            return list(self.targets)
        normalized = category.strip().lower()
        if normalized not in self.categories:
            raise KeyError(
                f"Unknown category '{category}'. Valid categories: {', '.join(self.categories)}"
            )
        return [target for target in self.targets if target.category == normalized]

    def get_profile(self, profile_id: str) -> dict[str, Any] | None:
        return self.profiles.get(profile_id)


def default_config_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "config"


def default_catalog_path() -> Path:
    return default_config_dir() / "desktop_targets.yaml"


def default_profiles_path() -> Path:
    return default_config_dir() / "test_profiles.yaml"


def _validate_process_name(name: Any, context: str, errors: list[str]) -> str | None:
    if not isinstance(name, str) or not name.strip():
        errors.append(f"{context}: process name must be a non-empty string")
        return None
    cleaned = name.strip()
    if ".." in cleaned or "/" in cleaned or "\\" in cleaned or not PROCESS_NAME_RE.match(cleaned):
        errors.append(f"{context}: invalid process name '{cleaned}'")
        return None
    return cleaned


def validate_profiles_data(
    data: Any,
    *,
    engine_ids: set[str] | frozenset[str] = ALLOWED_ENGINE_IDS,
) -> tuple[list[str], dict[str, dict[str, Any]]]:
    errors: list[str] = []
    profiles: dict[str, dict[str, Any]] = {}
    if not isinstance(data, dict):
        return ["test_profiles.yaml must be a YAML mapping"], profiles
    if data.get("schema_version") != "1.0.0":
        errors.append("test_profiles.yaml: schema_version must be '1.0.0'")
    raw_profiles = data.get("profiles")
    if not isinstance(raw_profiles, list) or not raw_profiles:
        errors.append("test_profiles.yaml: 'profiles' must be a non-empty list")
        return errors, profiles
    for idx, entry in enumerate(raw_profiles):
        if not isinstance(entry, dict):
            errors.append(f"profile[{idx}]: must be a mapping")
            continue
        pid = entry.get("profile_id")
        if not isinstance(pid, str) or not APP_ID_RE.match(pid):
            errors.append(f"profile[{idx}]: invalid profile_id '{pid}'")
            continue
        if pid in profiles:
            errors.append(f"profile[{idx}]: duplicate profile_id '{pid}'")
            continue
        for field_name in ("display_name", "description", "required_app_state"):
            if not isinstance(entry.get(field_name), str) or not entry[field_name].strip():
                errors.append(f"profile '{pid}': missing or empty '{field_name}'")
        req_engines = entry.get("required_engines")
        if not isinstance(req_engines, list) or not req_engines:
            errors.append(f"profile '{pid}': required_engines must be a non-empty list")
        else:
            for eng in req_engines:
                if eng not in engine_ids:
                    errors.append(f"profile '{pid}': unknown required engine '{eng}'")
        opt_engines = entry.get("optional_engines", [])
        if not isinstance(opt_engines, list):
            errors.append(f"profile '{pid}': optional_engines must be a list")
        else:
            for eng in opt_engines:
                if eng not in engine_ids:
                    errors.append(f"profile '{pid}': unknown optional engine '{eng}'")
        duration = entry.get("recommended_duration_seconds")
        if not isinstance(duration, int) or not 1 <= duration <= 180:
            errors.append(f"profile '{pid}': recommended_duration_seconds must be an integer 1..180")
        for list_field in ("required_screenshots", "expected_ui_controls", "expected_files",
                           "operator_workflow", "known_limitations", "acceptance_criteria"):
            val = entry.get(list_field)
            if not isinstance(val, list) or not val:
                errors.append(f"profile '{pid}': '{list_field}' must be a non-empty list")
        profiles[pid] = entry
    return errors, profiles


def validate_catalog_data(
    data: Any,
    *,
    engine_ids: set[str] | frozenset[str] = ALLOWED_ENGINE_IDS,
    profiles: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[str], DesktopCatalog | None]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["desktop_targets.yaml must be a YAML mapping"], None
    schema_version = data.get("schema_version")
    if schema_version != "1.0.0":
        errors.append("schema_version must be '1.0.0'")
    updated_at = str(data.get("updated_at") or "")
    if not updated_at:
        errors.append("updated_at is required")

    raw_categories = data.get("categories")
    categories: list[str] = []
    if not isinstance(raw_categories, list) or not raw_categories:
        errors.append("categories must be a non-empty list")
    else:
        for cat in raw_categories:
            if not isinstance(cat, str) or not APP_ID_RE.match(cat):
                errors.append(f"invalid category '{cat}'")
            elif cat in categories:
                errors.append(f"duplicate category '{cat}'")
            else:
                categories.append(cat)

    raw_targets = data.get("targets")
    if not isinstance(raw_targets, list) or not raw_targets:
        errors.append("targets must be a non-empty list")
        return errors, None

    seen_ids: set[str] = set()
    parsed_targets: list[DesktopTarget] = []
    for idx, entry in enumerate(raw_targets):
        if not isinstance(entry, dict):
            errors.append(f"targets[{idx}]: must be a mapping")
            continue
        app_id = entry.get("application_id")
        ctx = f"target '{app_id or idx}'"
        if not isinstance(app_id, str) or not APP_ID_RE.match(app_id):
            errors.append(f"{ctx}: invalid application_id '{app_id}'")
            continue
        if app_id in seen_ids:
            errors.append(f"{ctx}: duplicate application_id '{app_id}'")
            continue
        seen_ids.add(app_id)

        display_name = entry.get("display_name")
        if not isinstance(display_name, str) or not display_name.strip():
            errors.append(f"{ctx}: missing or empty display_name")
            display_name = ""

        category = entry.get("category")
        if not isinstance(category, str) or category not in categories:
            errors.append(f"{ctx}: invalid category '{category}'")
            category = ""

        platform = entry.get("platform")
        if platform != "windows":
            errors.append(f"{ctx}: unsupported platform '{platform}' (expected 'windows')")

        inst = entry.get("installation")
        inst_spec: InstallationSpec | None = None
        if not isinstance(inst, dict):
            errors.append(f"{ctx}: installation section is required")
        else:
            mode = inst.get("mode")
            pkg_mgr = inst.get("package_manager")
            pkg_id = inst.get("package_id")
            expected_pub = inst.get("expected_publisher")
            method = inst.get("official_install_method")
            uninstall_policy = inst.get("uninstall_policy")
            start_label = inst.get("start_menu_label")

            if mode not in ALLOWED_INSTALL_MODES:
                errors.append(f"{ctx}: invalid installation.mode '{mode}'")
            if pkg_mgr not in ALLOWED_PACKAGE_MANAGERS:
                errors.append(f"{ctx}: invalid installation.package_manager '{pkg_mgr}'")
            if method not in ALLOWED_INSTALL_METHODS:
                errors.append(f"{ctx}: unsupported official_install_method '{method}'")
            if uninstall_policy not in ALLOWED_UNINSTALL_POLICIES:
                errors.append(f"{ctx}: invalid uninstall_policy '{uninstall_policy}'")

            if mode == "winget_or_preinstalled":
                if pkg_mgr != "winget":
                    errors.append(f"{ctx}: winget_or_preinstalled requires package_manager='winget'")
                if not isinstance(pkg_id, str) or not PACKAGE_ID_RE.match(pkg_id):
                    errors.append(f"{ctx}: winget_or_preinstalled requires a valid package_id")
                if not isinstance(expected_pub, str) or not expected_pub.strip():
                    errors.append(f"{ctx}: winget_or_preinstalled requires expected_publisher")
            elif mode == "preinstalled_only":
                if pkg_mgr != "none":
                    errors.append(f"{ctx}: preinstalled_only requires package_manager='none'")
                if pkg_id is not None:
                    errors.append(f"{ctx}: preinstalled_only must set package_id to null")
                if uninstall_policy == "uninstall_if_installed_by_runner":
                    errors.append(f"{ctx}: preinstalled_only cannot use uninstall_if_installed_by_runner")

            inst_spec = InstallationSpec(
                mode=str(mode),
                package_manager=str(pkg_mgr),
                package_id=pkg_id if isinstance(pkg_id, str) else None,
                expected_publisher=expected_pub if isinstance(expected_pub, str) else None,
                official_install_method=str(method),
                uninstall_policy=str(uninstall_policy),
                start_menu_label=start_label if isinstance(start_label, str) else None,
            )

        procs = entry.get("processes")
        proc_spec: ProcessSpec | None = None
        if not isinstance(procs, dict):
            errors.append(f"{ctx}: processes section is required")
        else:
            raw_primary = procs.get("primary")
            raw_secondary = procs.get("secondary", [])
            primary: list[str] = []
            secondary: list[str] = []
            if not isinstance(raw_primary, list) or not raw_primary:
                errors.append(f"{ctx}: processes.primary must be a non-empty list")
            else:
                for name in raw_primary:
                    cleaned = _validate_process_name(name, f"{ctx}.processes.primary", errors)
                    if cleaned and cleaned not in primary:
                        primary.append(cleaned)
            if not isinstance(raw_secondary, list):
                errors.append(f"{ctx}: processes.secondary must be a list")
            else:
                for name in raw_secondary:
                    cleaned = _validate_process_name(name, f"{ctx}.processes.secondary", errors)
                    if cleaned and cleaned not in secondary:
                        secondary.append(cleaned)
            proc_spec = ProcessSpec(tuple(primary), tuple(secondary))

        analysis = entry.get("analysis")
        analysis_spec: AnalysisSpec | None = None
        if not isinstance(analysis, dict):
            errors.append(f"{ctx}: analysis section is required")
        else:
            raw_eng = analysis.get("engines")
            raw_opt = analysis.get("optional_engines", [])
            engines: list[str] = []
            opt_engines: list[str] = []
            if not isinstance(raw_eng, list) or not raw_eng:
                errors.append(f"{ctx}: analysis.engines must be a non-empty list")
            else:
                for eng in raw_eng:
                    if eng not in engine_ids:
                        errors.append(f"{ctx}: unknown engine_id '{eng}'")
                    elif eng not in engines:
                        engines.append(eng)
            if not isinstance(raw_opt, list):
                errors.append(f"{ctx}: analysis.optional_engines must be a list")
            else:
                for eng in raw_opt:
                    if eng not in engine_ids:
                        errors.append(f"{ctx}: unknown optional engine_id '{eng}'")
                    elif eng not in opt_engines:
                        opt_engines.append(eng)
            analysis_spec = AnalysisSpec(tuple(engines), tuple(opt_engines))

        tp = entry.get("test_profile")
        tp_ref: TestProfileRef | None = None
        if not isinstance(tp, dict):
            errors.append(f"{ctx}: test_profile section is required")
        else:
            profile_id = tp.get("profile_id")
            if not isinstance(profile_id, str) or not APP_ID_RE.match(profile_id):
                errors.append(f"{ctx}: invalid test_profile.profile_id '{profile_id}'")
            elif profiles is not None and profile_id not in profiles:
                errors.append(f"{ctx}: unknown test_profile.profile_id '{profile_id}'")
            tp_ref = TestProfileRef(
                profile_id=str(profile_id),
                requires_interactive_desktop=bool(tp.get("requires_interactive_desktop", True)),
                requires_disposable_project=bool(tp.get("requires_disposable_project", True)),
                requires_manual_operator=bool(tp.get("requires_manual_operator", True)),
            )

        ev = entry.get("evidence")
        ev_spec: EvidenceSpec | None = None
        if not isinstance(ev, dict):
            errors.append(f"{ctx}: evidence section is required")
        else:
            ev_spec = EvidenceSpec(
                screenshots=bool(ev.get("screenshots", True)),
                recording=bool(ev.get("recording", True)),
                ui_tree=bool(ev.get("ui_tree", True)),
                process_inventory=bool(ev.get("process_inventory", True)),
                pe_inventory=bool(ev.get("pe_inventory", True)),
            )

        status = entry.get("testing_status", "not_tested")
        if status not in ALLOWED_TESTING_STATUSES:
            errors.append(f"{ctx}: invalid testing_status '{status}'")

        raw_aliases = entry.get("aliases", [])
        aliases = tuple(str(a) for a in raw_aliases if isinstance(a, str) and a.strip()) if isinstance(raw_aliases, list) else ()

        if inst_spec and proc_spec and analysis_spec and tp_ref and ev_spec:
            parsed_targets.append(
                DesktopTarget(
                    application_id=app_id,
                    display_name=display_name,
                    category=category,
                    platform=str(platform),
                    installation=inst_spec,
                    processes=proc_spec,
                    analysis=analysis_spec,
                    test_profile=tp_ref,
                    evidence=ev_spec,
                    aliases=aliases,
                    publisher=entry.get("publisher"),
                    testing_status=str(status),
                    notes=str(entry.get("notes") or ""),
                )
            )

    if errors:
        return errors, None
    return [], DesktopCatalog(
        schema_version=str(schema_version),
        updated_at=updated_at,
        categories=tuple(categories),
        targets=tuple(parsed_targets),
        profiles=dict(profiles or {}),
    )


def load_catalog(
    catalog_path: Path | None = None,
    profiles_path: Path | None = None,
) -> DesktopCatalog:
    c_path = catalog_path or default_catalog_path()
    p_path = profiles_path or default_profiles_path()
    profiles: dict[str, dict[str, Any]] = {}
    engine_ids = ALLOWED_ENGINE_IDS
    if p_path.is_file():
        raw_profiles = yaml.safe_load(p_path.read_text(encoding="utf-8"))
        p_errors, profiles = validate_profiles_data(raw_profiles, engine_ids=engine_ids)
        if p_errors:
            raise RegistryValidationError("; ".join(p_errors))
    if not c_path.is_file():
        raise RegistryValidationError(f"Desktop target catalog not found: {c_path}")
    raw_catalog = yaml.safe_load(c_path.read_text(encoding="utf-8"))
    errors, catalog = validate_catalog_data(raw_catalog, engine_ids=engine_ids, profiles=profiles)
    if errors or catalog is None:
        raise RegistryValidationError("; ".join(errors))
    return catalog
