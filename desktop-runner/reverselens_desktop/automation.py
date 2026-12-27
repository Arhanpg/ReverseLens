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
            if not isinstance(keys, list) or not keys or not all(str(k).upper() in SAFE_KEYS for k in keys):
                errors.append(f"steps[{index}] press_shortcut has unsupported keys")
        if action == "assert_media" and not isinstance(step.get("path"), str):
            errors.append(f"steps[{index}] assert_media requires path")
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
    if expected_version and application_version and expected_version != application_version:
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
            elif action in {"wait_for_control", "assert_control", "click", "send_keys"}:
                element = _unique_element(driver, step["locator"])
                if action == "wait_for_control":
                    result["control_found"] = True
                elif action == "assert_control":
                    result["displayed"] = bool(element.is_displayed())
                    result["enabled"] = bool(element.is_enabled())
                    if step.get("require_enabled", False) and not result["enabled"]:
                        raise ScenarioError("Matched control is disabled.")
                    if step.get("require_displayed", True) and not result["displayed"]:
                        raise ScenarioError("Matched control is not displayed.")
                elif action == "click":
                    if not element.is_displayed() or not element.is_enabled():
                        raise ScenarioError("Refusing to click a hidden or disabled element.")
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
                    "CTRL": Keys.CONTROL, "ALT": Keys.ALT, "SHIFT": Keys.SHIFT,
                    "ENTER": Keys.ENTER, "ESC": Keys.ESCAPE, "ESCAPE": Keys.ESCAPE,
                    "TAB": Keys.TAB, "SPACE": Keys.SPACE, "DELETE": Keys.DELETE,
                    "BACKSPACE": Keys.BACKSPACE, "HOME": Keys.HOME, "END": Keys.END,
                    "LEFT": Keys.ARROW_LEFT, "RIGHT": Keys.ARROW_RIGHT,
                    "UP": Keys.ARROW_UP, "DOWN": Keys.ARROW_DOWN,
                }
                active = driver.switch_to.active_element
                for key in step["keys"]:
                    active.send_keys(key_map[str(key).upper()])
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
        "workflow_class": scenario.get("workflow_class", "ui_smoke"),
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
        "9. If no deterministic safe locator/automation path exists, mark that feature blocked/not_observed. Do not report a workflow as passed.",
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
        "The test runner rejects mutation scenarios without every safety flag above. It does not execute arbitrary shell commands from a scenario.",
        "",
    ])
    path = output_dir / "scenario-authoring-brief.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
