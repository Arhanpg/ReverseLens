"""Declarative, evidence-producing desktop workflow runner backed by Appium WinCore.

Scenarios are versioned YAML produced from a real captured UIA tree. Mutating steps
are accepted only for disposable workspaces, synthetic fixtures and explicit scratch
safety declarations. The interpreter never executes arbitrary shell/PowerShell code.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

import yaml


class ScenarioError(ValueError):
    """Invalid or unsafe desktop workflow scenario."""


ALLOWED_ACTIONS = {
    "capture",
    "wait",
    "wait_for_control",
    "assert_control",
    "assert_count",
    "click",
    "send_keys",
    "press_shortcut",
    "assert_file_exists",
    "assert_media",
    "assert_screenshot_diff",
}
LOCATOR_STRATEGIES = {"accessibility_id", "xpath", "name", "class_name", "id", "css_selector", "tag_name"}
MUTATING_ACTIONS = {"click", "send_keys", "press_shortcut"}
SAFE_KEYS = {
    "CTRL": "CTRL",
    "CONTROL": "CTRL",
    "ALT": "ALT",
    "SHIFT": "SHIFT",
    "ENTER": "ENTER",
    "ESC": "ESC",
    "ESCAPE": "ESC",
    "TAB": "TAB",
    "SPACE": "SPACE",
    "DELETE": "DELETE",
    "BACKSPACE": "BACKSPACE",
    "HOME": "HOME",
    "END": "END",
    "LEFT": "ARROW_LEFT",
    "RIGHT": "ARROW_RIGHT",
    "UP": "ARROW_UP",
    "DOWN": "ARROW_DOWN",
}


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ScenarioError(f"Cannot read scenario {path}: {type(exc).__name__}: {exc}") from exc
    if not isinstance(value, dict):
        raise ScenarioError("Scenario root must be a YAML mapping.")
    return value


def validate_scenario(scenario: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if scenario.get("schema_version") != "1.0.0":
        errors.append("schema_version must be 1.0.0")
    for required in ("scenario_id", "application_id", "description", "steps"):
        if not isinstance(scenario.get(required), (str, list)) or not scenario.get(required):
            errors.append(f"{required} is required")
    steps = scenario.get("steps")
    if not isinstance(steps, list) or not steps:
        errors.append("steps must be a non-empty list")
        return errors

    safety = scenario.get("safety", {})
    if not isinstance(safety, dict):
        errors.append("safety must be a mapping")
        safety = {}
    has_mutation = False
    seen_step_ids: set[str] = set()
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            errors.append(f"steps[{index}] must be a mapping")
            continue
        step_id = step.get("id", f"step-{index+1}")
        if not isinstance(step_id, str) or not step_id or step_id in seen_step_ids:
            errors.append(f"steps[{index}] has invalid or duplicate id")
        seen_step_ids.add(str(step_id))
        action = step.get("action")
        if action not in ALLOWED_ACTIONS:
            errors.append(f"steps[{index}] has unsupported action '{action}'")
            continue
        if action in MUTATING_ACTIONS:
            has_mutation = True
        locator = step.get("locator")
        if action in {"wait_for_control", "assert_control", "assert_count", "click", "send_keys"}:
            if not isinstance(locator, dict):
                errors.append(f"steps[{index}] requires locator")
            elif locator.get("by") not in LOCATOR_STRATEGIES or not isinstance(locator.get("value"), str) or not locator.get("value").strip():
                errors.append(f"steps[{index}] has invalid locator")
        if action == "send_keys" and not isinstance(step.get("text"), str):
            errors.append(f"steps[{index}] send_keys requires text")
        if action == "press_shortcut":
            keys = step.get("keys")
            valid_keys = isinstance(keys, list) and bool(keys) and all(
                str(key).upper() in SAFE_KEYS
                or re.fullmatch(r"[A-Z0-9]|F(?:[1-9]|1[0-2])", str(key).upper()) is not None
                for key in keys
            )
            if not valid_keys:
                errors.append(f"steps[{index}] press_shortcut has unsupported keys")
        if action == "assert_media" and not isinstance(step.get("path"), str):
            errors.append(f"steps[{index}] assert_media requires path")
    feature_matrix = scenario.get("feature_matrix", {})
    required_features = scenario.get("required_workflow_features", [])
    if not isinstance(feature_matrix, dict):
        errors.append("feature_matrix must be a mapping")
        feature_matrix = {}
    if not isinstance(required_features, list) or not all(isinstance(value, str) and value for value in required_features):
        errors.append("required_workflow_features must be a list of feature IDs")
    else:
        for feature_id in required_features:
            feature = feature_matrix.get(feature_id)
            if not isinstance(feature, dict):
                errors.append(f"required workflow feature '{feature_id}' has no feature_matrix entry")
                continue
            if feature.get("expected_status") not in {"supported", "unsupported_by_product"}:
                errors.append(f"feature '{feature_id}' must declare supported or unsupported_by_product")
            evidence_ids = feature.get("evidence_step_ids")
            if not isinstance(evidence_ids, list) or not evidence_ids or not all(isinstance(item, str) for item in evidence_ids):
                errors.append(f"feature '{feature_id}' must reference evidence_step_ids")
    known_step_ids = set(seen_step_ids)
    for feature_id, feature in feature_matrix.items():
        if not isinstance(feature, dict):
            errors.append(f"feature_matrix entry '{feature_id}' must be a mapping")
            continue
        for evidence_id in feature.get("evidence_step_ids", []):
            if evidence_id not in known_step_ids:
                errors.append(
                    f"feature '{feature_id}' references unknown evidence step '{evidence_id}'"
                )
    if scenario.get("workflow_class", "ui_smoke") == "editing_workflow":
        required_l3_flags = (
            "project_created",
            "synthetic_media_imported",
            "timeline_operation_verified",
            "save_reopen_verified",
            "export_verified",
        )
        workflow_evidence = scenario.get("workflow_evidence", {})
        if not isinstance(workflow_evidence, dict):
            errors.append("editing_workflow requires workflow_evidence mapping")
            workflow_evidence = {}
        step_by_id = {
            str(step.get("id")): step
            for step in steps
            if isinstance(step, dict) and isinstance(step.get("id"), str)
        }
        rules = {
            "project_created": {
                "required_actions": {"click"},
                "required_operations": {"create_project"},
                "required_assertions": {"assert_file_exists"},
            },
            "synthetic_media_imported": {
                "required_actions": {"click", "send_keys"},
                "required_operations": {"import_media"},
                "required_assertions": {"assert_count"},
            },
            "timeline_operation_verified": {
                "required_actions": {"click", "send_keys", "press_shortcut"},
                "required_operations": {"trim", "split", "move", "ripple", "transition", "effect", "keyframe"},
                "required_assertions": {"capture", "assert_screenshot_diff"},
            },
            "save_reopen_verified": {
                "required_actions": {"click", "send_keys", "press_shortcut"},
                "required_operations": {"save_project", "reopen_project"},
                "required_assertions": {"assert_file_exists", "assert_control"},
            },
            "export_verified": {
                "required_actions": {"click", "send_keys"},
                "required_operations": {"export_media"},
                "required_assertions": {"assert_media"},
            },
        }
        for flag in required_l3_flags:
            evidence = workflow_evidence.get(flag)
            if not isinstance(evidence, dict):
                errors.append(f"editing_workflow requires workflow_evidence.{flag} mapping")
                continue
            evidence_ids = evidence.get("step_ids")
            if not isinstance(evidence_ids, list) or not evidence_ids or not all(isinstance(step_id, str) for step_id in evidence_ids):
                errors.append(f"workflow_evidence.{flag}.step_ids must be a non-empty string list")
                continue
            selected_steps = [step_by_id.get(step_id) for step_id in evidence_ids]
            if any(step is None for step in selected_steps):
                errors.append(f"workflow_evidence.{flag} references an unknown step id")
                continue
            rule = rules[flag]
            actions = {step.get("action") for step in selected_steps}
            operations = {step.get("operation") for step in selected_steps}
            if not actions.intersection(rule["required_actions"]):
                errors.append(f"workflow_evidence.{flag} must include a workflow action")
            if not operations.intersection(rule["required_operations"]):
                errors.append(f"workflow_evidence.{flag} must include a matching operation label")
            if not rule["required_assertions"].issubset(actions):
                errors.append(
                    f"workflow_evidence.{flag} must include assertions/actions: "
                    + ", ".join(sorted(rule["required_assertions"]))
                )
        # Legacy booleans are retained as notes only. They never authorize L3.
        flags = scenario.get("workflow_assertions", {})
        if flags and not isinstance(flags, dict):
            errors.append("workflow_assertions must be a mapping when supplied")
    if has_mutation:
        required_safety = (
            "disposable_workspace",
            "synthetic_media_only",
            "source_media_immutable",
            "no_network_uploads",
            "no_publishing",
            "allow_ui_mutation",
        )
        for field in required_safety:
            if safety.get(field) is not True:
                errors.append(f"mutating scenario requires safety.{field}: true")
    return errors


def _substitute(value: str, variables: dict[str, str]) -> str:
    result = value
    for key, replacement in variables.items():
        result = result.replace("{" + key + "}", replacement)
    if re.search(r"\{[a-zA-Z0-9_.-]+\}", result):
        raise ScenarioError(f"Unresolved scenario variable in '{value}'.")
    return result


def _safe_workspace_path(value: str, variables: dict[str, str], workspace: Path) -> Path:
    expanded = Path(_substitute(value, variables)).expanduser().resolve()
    root = workspace.resolve()
    try:
        expanded.relative_to(root)
    except ValueError as exc:
        raise ScenarioError(f"File assertion path must remain inside the disposable workspace: {expanded}") from exc
    return expanded


def _locator(driver: Any, by: str, value: str) -> tuple[str, str]:
    from selenium.webdriver.common.by import By

    mapping = {
        "accessibility_id": ("-accessibility id", value),
        "xpath": (By.XPATH, value),
        "name": (By.NAME, value),
        "class_name": (By.CLASS_NAME, value),
        "id": (By.ID, value),
        "css_selector": (By.CSS_SELECTOR, value),
        "tag_name": (By.TAG_NAME, value),
    }
    return mapping[by]


def _unique_element(driver: Any, locator: dict[str, str]) -> Any:
    by, value = _locator(driver, locator["by"], locator["value"])
    matches = driver.find_elements(by, value)
    if len(matches) != 1:
        raise ScenarioError(
            f"Locator must match exactly one element; matched {len(matches)} "
            f"({locator['by']}={locator['value']!r})."
        )
    return matches[0]


def _capture_step(driver: Any, output_dir: Path, step_id: str) -> list[str]:
    created: list[str] = []
    safe_id = re.sub(r"[^a-zA-Z0-9_.-]", "_", step_id)[:80]
    screenshot = output_dir / "steps" / f"{safe_id}.png"
    screenshot.parent.mkdir(parents=True, exist_ok=True)
    if driver.save_screenshot(str(screenshot)):
        created.append(screenshot.relative_to(output_dir).as_posix())
    try:
        xml = driver.page_source or ""
        target = output_dir / "steps" / f"{safe_id}.xml"
        target.write_text(xml, encoding="utf-8")
        created.append(target.relative_to(output_dir).as_posix())
    except Exception:
        pass
    return created


def _assert_screenshot_diff(
    output_dir: Path,
    before_step_id: str,
    after_step_id: str,
    minimum_changed_percent: float = 0.2,
    maximum_changed_percent: float = 95.0,
) -> dict[str, Any]:
    """Verify that a workflow action produced an observable UI change."""
    from PIL import Image, ImageChops

    safe_before = re.sub(r"[^a-zA-Z0-9_.-]", "_", before_step_id)[:80]
    safe_after = re.sub(r"[^a-zA-Z0-9_.-]", "_", after_step_id)[:80]
    before_path = output_dir / "steps" / f"{safe_before}.png"
    after_path = output_dir / "steps" / f"{safe_after}.png"
    if not before_path.is_file() or not after_path.is_file():
        raise ScenarioError("Screenshot-diff evidence requires both before and after capture steps.")

    with Image.open(before_path) as before_image:
        before = before_image.convert("RGB")
    with Image.open(after_path) as after_image:
        after = after_image.convert("RGB")
    if before.size != after.size:
        raise ScenarioError("Before/after screenshots have different dimensions.")
    difference = ImageChops.difference(before, after).convert("L")
    threshold = int(max(0, min(255, 8)))
    changed = difference.point(lambda pixel: 255 if pixel > threshold else 0)
    changed_pixels = sum(1 for value in changed.getdata() if value)
    total_pixels = before.width * before.height
    percent = (changed_pixels / total_pixels * 100.0) if total_pixels else 0.0
    passed = minimum_changed_percent <= percent <= maximum_changed_percent
    return {
        "passed": passed,
        "before_step_id": before_step_id,
        "after_step_id": after_step_id,
        "width": before.width,
        "height": before.height,
        "changed_pixels": changed_pixels,
        "total_pixels": total_pixels,
        "changed_percent": round(percent, 4),
        "minimum_changed_percent": minimum_changed_percent,
        "maximum_changed_percent": maximum_changed_percent,
    }


def _ffprobe(path: Path, timeout: int = 45) -> dict[str, Any]:
    import shutil
    exe = shutil.which("ffprobe")
    if not exe:
        raise ScenarioError("ffprobe is not installed; media assertion cannot be completed.")
    command = [
        exe, "-v", "error", "-show_format", "-show_streams",
        "-of", "json", str(path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout, check=False, shell=False)
    if result.returncode != 0:
        raise ScenarioError(f"ffprobe failed (exit={result.returncode}): {result.stderr[-1500:]}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ScenarioError("ffprobe returned invalid JSON.") from exc


def _assert_media(path: Path, expected: dict[str, Any]) -> dict[str, Any]:
    info = _ffprobe(path)
    streams = info.get("streams", [])
    format_info = info.get("format", {})
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    facts = {
        "size_bytes": path.stat().st_size if path.is_file() else 0,
        "duration_seconds": float(format_info.get("duration", 0) or 0),
        "format_name": format_info.get("format_name"),
        "video_codec": video.get("codec_name") if video else None,
        "width": video.get("width") if video else None,
        "height": video.get("height") if video else None,
        "frame_rate": video.get("avg_frame_rate") if video else None,
        "audio_codec": audio.get("codec_name") if audio else None,
        "stream_count": len(streams),
    }
    checks = {
        "min_duration_seconds": facts["duration_seconds"] >= float(expected.get("min_duration_seconds", 0)),
        "min_width": video is not None and facts["width"] >= int(expected.get("min_width", 1)),
        "min_height": video is not None and facts["height"] >= int(expected.get("min_height", 1)),
        "video_required": not expected.get("video_required", True) or video is not None,
        "audio_required": not expected.get("audio_required", False) or audio is not None,
        "min_size_bytes": facts["size_bytes"] >= int(expected.get("min_size_bytes", 1)),
    }
    failed = [name for name, ok in checks.items() if not ok]
    facts["checks"] = checks
    facts["passed"] = not failed
    facts["failed_checks"] = failed
    return facts


def run_scenario(
    scenario_path: Path,
    driver: Any,
    output_dir: Path,
    workspace: Path,
    variables: dict[str, str] | None = None,
    *,
    application_id: str,
    application_version: str | None = None,
) -> dict[str, Any]:
    """Run a version-specific YAML test. Unknown/ambiguous selectors fail closed."""
    scenario = _load_yaml(scenario_path)
    validation_errors = validate_scenario(scenario)
    if validation_errors:
        return {
            "status": "blocked",
            "scenario_id": scenario.get("scenario_id"),
            "validation_errors": validation_errors,
            "steps": [],
        }
    if scenario["application_id"] != application_id:
        return {"status": "blocked", "reason": "scenario_application_id_mismatch", "steps": []}
    expected_version = scenario.get("application_version")
    if expected_version and not application_version:
        return {
            "status": "blocked",
            "reason": "application_version_unavailable",
            "expected_version": expected_version,
            "actual_version": None,
            "steps": [],
        }
    if expected_version and expected_version != application_version:
        return {
            "status": "blocked",
            "reason": "application_version_mismatch",
            "expected_version": expected_version,
            "actual_version": application_version,
            "steps": [],
        }

    values = dict(variables or {})
    values.setdefault("workspace", str(workspace.resolve()))
    output_dir.mkdir(parents=True, exist_ok=True)
    step_results: list[dict[str, Any]] = []
    suite_started = time.time()
    status = "passed"

    for index, step in enumerate(scenario["steps"]):
        step_id = str(step.get("id", f"step-{index+1}"))
        action = step["action"]
        started = time.time()
        result: dict[str, Any] = {"id": step_id, "action": action, "status": "passed", "artifacts": []}
        try:
            if action == "wait":
                seconds = max(0.1, min(float(step.get("seconds", 1)), 60.0))
                time.sleep(seconds)
            elif action == "capture":
                result["artifacts"] = _capture_step(driver, output_dir, step_id)
            elif action == "wait_for_control":
                timeout = max(0.1, min(float(step.get("timeout_seconds", 15)), 60.0))
                deadline = time.monotonic() + timeout
                last_count = 0
                element = None
                while time.monotonic() < deadline:
                    by, value = _locator(driver, step["locator"]["by"], step["locator"]["value"])
                    matches = driver.find_elements(by, value)
                    last_count = len(matches)
                    if last_count > 1:
                        raise ScenarioError(
                            f"Wait locator became ambiguous ({last_count} matches); refusing to choose one."
                        )
                    if last_count == 1:
                        candidate = matches[0]
                        if candidate.is_displayed():
                            element = candidate
                            break
                    time.sleep(0.25)
                if element is None:
                    raise ScenarioError(f"Control did not appear within {timeout}s (last match count={last_count}).")
                result["control_found"] = True
                result["wait_seconds"] = round(time.monotonic() - started, 3)
            elif action in {"assert_control", "click", "send_keys"}:
                element = _unique_element(driver, step["locator"])
                visible = bool(element.is_displayed())
                enabled = bool(element.is_enabled())
                if not visible:
                    raise ScenarioError("Matched control is not displayed.")
                if not enabled and action in {"click", "send_keys"}:
                    raise ScenarioError("Refusing to mutate a disabled control.")
                if action == "assert_control":
                    result["displayed"] = visible
                    result["enabled"] = enabled
                    if step.get("require_enabled", False) and not enabled:
                        raise ScenarioError("Matched control is disabled.")
                elif action == "click":
                    element.click()
                    result["clicked"] = True
                elif action == "send_keys":
                    text_value = _substitute(step["text"], values)
                    if len(text_value) > 500:
                        raise ScenarioError("send_keys payload is too large.")
                    element.send_keys(text_value)
                    result["characters_sent"] = len(text_value)
            elif action == "assert_count":
                by, value = _locator(driver, step["locator"]["by"], step["locator"]["value"])
                matches = driver.find_elements(by, value)
                count = len(matches)
                minimum = int(step.get("minimum", 1))
                maximum = int(step.get("maximum", 1000000))
                result["actual_count"] = count
                result["expected_range"] = [minimum, maximum]
                if not minimum <= count <= maximum:
                    raise ScenarioError(f"Element count {count} is outside [{minimum}, {maximum}].")
            elif action == "press_shortcut":
                from selenium.webdriver.common.keys import Keys
                key_map = {
                    "CTRL": Keys.CONTROL, "CONTROL": Keys.CONTROL,
                    "ALT": Keys.ALT, "SHIFT": Keys.SHIFT,
                    "ENTER": Keys.ENTER, "ESC": Keys.ESCAPE, "ESCAPE": Keys.ESCAPE,
                    "TAB": Keys.TAB, "SPACE": Keys.SPACE, "DELETE": Keys.DELETE,
                    "BACKSPACE": Keys.BACKSPACE, "HOME": Keys.HOME, "END": Keys.END,
                    "LEFT": Keys.ARROW_LEFT, "RIGHT": Keys.ARROW_RIGHT,
                    "UP": Keys.ARROW_UP, "DOWN": Keys.ARROW_DOWN,
                }
                active = driver.switch_to.active_element
                mapped_keys = []
                for raw_key in step["keys"]:
                    key_name = str(raw_key).upper()
                    if key_name in key_map:
                        mapped_keys.append(key_map[key_name])
                    elif re.fullmatch(r"[A-Z0-9]", key_name):
                        mapped_keys.append(key_name)
                    elif re.fullmatch(r"F(?:[1-9]|1[0-2])", key_name):
                        mapped_keys.append(getattr(Keys, key_name))
                    else:
                        raise ScenarioError(f"Unsupported keyboard key: {key_name}")
                # Send the entire chord in one WebDriver call so modifiers remain
                # held while the shortcut's letter/digit key is delivered.
                active.send_keys(*mapped_keys)
                result["keys_sent"] = [str(key).upper() for key in step["keys"]]
            elif action == "assert_file_exists":
                path = _safe_workspace_path(step["path"], values, workspace)
                if not path.is_file():
                    raise ScenarioError(f"Expected output file does not exist: {path.name}")
                minimum = int(step.get("min_size_bytes", 1))
                size = path.stat().st_size
                if size < minimum:
                    raise ScenarioError(f"Output is smaller than expected ({size} < {minimum} bytes).")
                result.update({"file_exists": True, "size_bytes": size})
            elif action == "assert_media":
                path = _safe_workspace_path(step["path"], values, workspace)
                if not path.is_file():
                    raise ScenarioError("Media output is missing.")
                media_result = _assert_media(path, step.get("expected", {}))
                result["media"] = media_result
                if not media_result["passed"]:
                    raise ScenarioError("Media output failed ffprobe validation: " + ", ".join(media_result["failed_checks"]))
            elif action == "assert_screenshot_diff":
                before_step_id = str(step.get("before_step_id", ""))
                after_step_id = str(step.get("after_step_id", ""))
                if not before_step_id or not after_step_id:
                    raise ScenarioError("assert_screenshot_diff requires before_step_id and after_step_id.")
                diff_result = _assert_screenshot_diff(
                    output_dir,
                    before_step_id,
                    after_step_id,
                    float(step.get("minimum_changed_percent", 0.2)),
                    float(step.get("maximum_changed_percent", 95.0)),
                )
                result["screenshot_diff"] = diff_result
                if not diff_result["passed"]:
                    raise ScenarioError(
                        f"Observed UI change {diff_result['changed_percent']}% is outside the expected range."
                    )
        except Exception as exc:
            result["status"] = "failed"
            result["error"] = f"{type(exc).__name__}: {exc}"
            result["artifacts"] = _capture_step(driver, output_dir, step_id + "-failure")
            status = "failed"
        result["duration_seconds"] = round(time.time() - started, 3)
        step_results.append(result)
        _write_json(output_dir / "steps" / f"{index+1:03d}-{step_id}.json", result)
        if result["status"] == "failed" and scenario.get("stop_on_failure", True):
            break

    if status == "passed" and len(step_results) != len(scenario["steps"]):
        status = "partial"
    passed_step_ids = {step["id"] for step in step_results if step["status"] == "passed"}
    feature_matrix = scenario.get("feature_matrix", {})
    required_features = scenario.get("required_workflow_features", [])
    feature_results: dict[str, Any] = {}
    missing_required_features: list[str] = []
    for feature_id in required_features:
        feature = feature_matrix.get(feature_id, {})
        evidence_ids = feature.get("evidence_step_ids", []) if isinstance(feature, dict) else []
        evidence_passed = bool(evidence_ids) and all(step_id in passed_step_ids for step_id in evidence_ids)
        expected = feature.get("expected_status") if isinstance(feature, dict) else None
        evidence_status = "passed" if evidence_passed else "failed"
        feature_results[feature_id] = {
            "expected_status": expected,
            "evidence_step_ids": evidence_ids,
            "evidence_status": evidence_status,
            "passed": evidence_passed,
        }
        if not evidence_passed:
            missing_required_features.append(feature_id)

    workflow_class = scenario.get("workflow_class", "ui_smoke")
    workflow_evidence = scenario.get("workflow_evidence", {})
    workflow_evidence_results: dict[str, Any] = {}
    required_l3_flags = (
        "project_created",
        "synthetic_media_imported",
        "timeline_operation_verified",
        "save_reopen_verified",
        "export_verified",
    )
    for flag in required_l3_flags:
        entry = workflow_evidence.get(flag, {}) if isinstance(workflow_evidence, dict) else {}
        step_ids = entry.get("step_ids", []) if isinstance(entry, dict) else []
        mapped = [step for step in step_results if step.get("id") in step_ids]
        passed = bool(step_ids) and len(mapped) == len(step_ids) and all(step.get("status") == "passed" for step in mapped)
        workflow_evidence_results[flag] = {
            "step_ids": step_ids,
            "actions": [step.get("action") for step in mapped],
            "operations": [step.get("operation") for step in mapped],
            "passed": passed,
        }

    media_assertions = [
        step for step in step_results
        if step.get("action") == "assert_media" and step.get("status") == "passed"
    ]
    l3_ready = (
        status == "passed"
        and workflow_class == "editing_workflow"
        and bool(required_features)
        and not missing_required_features
        and bool(media_assertions)
        and all(workflow_evidence_results.get(key, {}).get("passed") for key in required_l3_flags)
    )
    if workflow_class == "editing_workflow" and not l3_ready and status == "passed":
        status = "partial"
    report = {
        "schema_version": "1.0.0",
        "scenario_id": scenario["scenario_id"],
        "application_id": application_id,
        "application_version": application_version,
        "started_at_epoch": suite_started,
        "duration_seconds": round(time.time() - suite_started, 3),
        "status": status,
        "step_count": len(scenario["steps"]),
        "steps_executed": len(step_results),
        "steps_passed": sum(1 for step in step_results if step["status"] == "passed"),
        "steps_failed": sum(1 for step in step_results if step["status"] == "failed"),
        "workflow_class": workflow_class,
        "analysis_maturity": "L3" if l3_ready else "L2" if status == "passed" else "L1",
        "l3_ready": l3_ready,
        "workflow_assertions": scenario.get("workflow_assertions", {}),
        "workflow_evidence": workflow_evidence_results,
        "required_workflow_features": required_features,
        "feature_results": feature_results,
        "missing_required_features": missing_required_features,
        "safety": scenario.get("safety", {}),
        "steps": step_results,
    }
    _write_json(output_dir / "scenario-results.json", report)
    return report


def write_scenario_authoring_brief(
    output_dir: Path,
    *,
    application_id: str,
    display_name: str,
    application_version: str | None,
    test_profile: dict[str, Any] | None,
    wincore_result: dict[str, Any] | None,
) -> Path:
    """Create the exact local evidence brief AntiGravity uses to author app-specific tests."""
    output_dir.mkdir(parents=True, exist_ok=True)
    profile = test_profile or {}
    engine = wincore_result or {}
    lines = [
        f"# Autonomous scenario design brief — {display_name}",
        "",
        f"- application_id: {application_id}",
        f"- application_version: {application_version or 'unknown'}",
        f"- WinCore capture status: {engine.get('status', 'not_run')}",
        f"- UIA tree nodes: {engine.get('tree_node_count', 0)}",
        f"- actionable controls: {engine.get('actionable_control_count', 0)}",
        f"- webview enabled: {engine.get('webview_enabled', False)}",
        "",
        "## Evidence to inspect",
        "",
        "- page-source.xml: local UIA/MSAA tree; use AutomationId/ControlType and observed names for precise locators.",
        "- control-summary.json: sanitized control types and actionable counts.",
        "- appium-screenshot.png: actual app workspace appearance.",
        "- windows.json and appium-windows.json: exact HWND and process/window metadata.",
        "",
        "## Required workflow objectives",
        "",
    ]
    for objective in profile.get("operator_workflow", []):
        lines.append(f"- {objective}")
    lines.extend([
        "",
        "## Instructions for the autonomous test author",
        "",
        "1. Inspect the actual page-source.xml and screenshot. Do not invent selectors, labels, shortcuts or dialogs.",
        "2. Create a version-pinned YAML scenario at desktop-runner/config/generated_scenarios/"
        + application_id + ".yaml.",
        "3. Use exact accessibility_id or XPath selectors from the captured tree. Every mutating locator must resolve to exactly one visible, enabled element.",
        "4. Create a disposable project under the supplied test workspace and use only synthetic fixtures generated by ReverseLens.",
        "5. Exercise import, timeline placement, trim/split, transitions/effects, audio/captions, save/reopen and local export where the application supports those capabilities.",
        "6. Verify saved files and rendered media with ffprobe; use screenshot/XML evidence before and after each meaningful workflow step.",
        "7. If the surface is custom-drawn and WinCore cannot expose controls, try the configured WebView2/Chromium context or Tesseract OCR as a locator hint. Never click low-confidence or ambiguous OCR matches.",
        "8. Do not sign in, upload, publish, subscribe, download stock assets, or open a user's existing project.",
        "9. Fill required_workflow_features and feature_matrix. Every required feature must cite one or more passed evidence_step_ids.",
        "10. Set workflow_class: editing_workflow and all five workflow_assertions true only after observing project creation, synthetic media import, a timeline edit, save/reopen and a locally exported video that passes ffprobe.",
        "11. If no deterministic safe locator/automation path exists, mark that feature blocked/not_observed. Do not report a workflow as passed.",
        "",
        "## Scenario safety block (required for mutating tests)",
        "",
        "    safety:",
        "      disposable_workspace: true",
        "      synthetic_media_only: true",
        "      source_media_immutable: true",
        "      no_network_uploads: true",
        "      no_publishing: true",
        "      allow_ui_mutation: true",
        "",
        "L3 requires workflow_evidence entries to reference passing, typed actions and observable assertions. It does not trust free-standing workflow_assertions booleans.",
        "The test runner rejects mutation scenarios without every safety flag above. It does not execute arbitrary shell commands from a scenario.",
        "",
    ])
    path = output_dir / "scenario-authoring-brief.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
