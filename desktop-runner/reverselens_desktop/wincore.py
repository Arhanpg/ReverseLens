"""Appium WinCore adapter for deterministic Windows desktop automation.

The adapter attaches to an existing application HWND. It never closes the target
application, and the default capture pass is read-only. Appium itself is started
on loopback only and only the server process created by this adapter is stopped.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

import psutil
import requests


DEFAULT_APPIUM_URL = "http://127.0.0.1:4723"
ACTIONABLE_TYPES = {
    "Button", "MenuItem", "TabItem", "Edit", "Slider", "ComboBox",
    "CheckBox", "RadioButton", "ListItem", "TreeItem", "SplitButton",
    "Hyperlink", "DataItem", "Spinner", "Toolbar",
}


def _json_write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _local_appium_url(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Appium server must listen on loopback (127.0.0.1/localhost) only.")
    return url.rstrip("/")


def _normalise_process_name(value: str) -> str:
    return Path(value.strip().strip('"')).name.lower().removesuffix(".exe")


def _window_inventory(process_names: list[str]) -> list[dict[str, Any]]:
    try:
        from pywinauto import Desktop
    except ImportError:
        return []

    wanted = {_normalise_process_name(name) for name in process_names}
    rows: list[dict[str, Any]] = []
    try:
        windows = Desktop(backend="uia").windows()
    except Exception:
        return []

    for window in windows:
        try:
            pid = int(window.process_id())
            process = psutil.Process(pid)
            process_name = _normalise_process_name(process.name())
            exe_path = ""
            try:
                exe_path = process.exe()
            except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                pass
            exe_stem = _normalise_process_name(exe_path) if exe_path else ""
            if process_name not in wanted and exe_stem not in wanted:
                continue
            rect = window.rectangle()
            left, top, right, bottom = int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
            width, height = max(0, right-left), max(0, bottom-top)
            rows.append({
                "hwnd": int(getattr(window, "handle", 0)),
                "hwnd_hex": hex(int(getattr(window, "handle", 0))),
                "pid": pid,
                "process_name": process.name(),
                "title": str(window.window_text() or "")[:500],
                "class_name": str(window.class_name() or "")[:250],
                "visible": bool(window.is_visible()),
                "enabled": bool(window.is_enabled()),
                "rectangle": [left, top, right, bottom],
                "area": width * height,
                "exe_path": exe_path,
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            continue
        except Exception:
            continue
    return sorted(rows, key=lambda row: (row["visible"], row["area"], bool(row["title"])), reverse=True)


def find_app_window(process_names: list[str]) -> dict[str, Any]:
    rows = _window_inventory(process_names)
    visible = [row for row in rows if row.get("visible") and row.get("hwnd")]
    if not visible:
        return {
            "status": "not_found",
            "windows": rows,
            "reason": "no_visible_top_level_window_for_target_process",
        }
    # The main window is normally the largest visible top-level HWND. Never pick
    # an arbitrary window from another process or a hidden splash window.
    selected = visible[0]
    return {"status": "matched", "selected": selected, "windows": rows}


def _server_healthy(url: str, timeout: float = 2.0) -> bool:
    try:
        response = requests.get(url + "/status", timeout=timeout)
        return response.ok and isinstance(response.json(), dict)
    except (requests.RequestException, ValueError):
        return False


class AppiumServer:
    def __init__(self, output_dir: Path, url: str = DEFAULT_APPIUM_URL):
        self.url = _local_appium_url(url)
        self.output_dir = output_dir
        self.process: subprocess.Popen[Any] | None = None
        self._log_handle: Any = None
        self.started_by_us = False

    def start(self, timeout_seconds: int = 45) -> dict[str, Any]:
        if _server_healthy(self.url):
            return {"status": "reused_loopback_server", "url": self.url, "owned": False}

        appium = shutil.which("appium")
        if not appium:
            return {"status": "unavailable", "reason": "appium_cli_not_installed", "url": self.url}

        parsed = urlparse(self.url)
        port = parsed.port or 4723
        if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Refusing to launch an Appium server on a non-loopback host.")

        self.output_dir.mkdir(parents=True, exist_ok=True)
        log_path = self.output_dir / "appium-server.log"
        self._log_handle = log_path.open("w", encoding="utf-8", errors="replace")
        command = [appium, "--address", "127.0.0.1", "--port", str(port)]
        # npm installs Appium on Windows as appium.cmd; cmd.exe must execute the
        # shim explicitly when shell=False is used.
        if Path(appium).suffix.lower() in {".cmd", ".bat"}:
            launch_command = [
                os.getenv("COMSPEC", "cmd.exe"), "/d", "/s", "/c",
                subprocess.list2cmdline(command),
            ]
        else:
            launch_command = command
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self.process = subprocess.Popen(
                launch_command,
                stdout=self._log_handle,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                shell=False,
                creationflags=creationflags,
            )
        except OSError as exc:
            self._log_handle.close()
            self._log_handle = None
            return {"status": "failed", "reason": f"{type(exc).__name__}: {exc}", "url": self.url}

        self.started_by_us = True
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                return {
                    "status": "failed",
                    "reason": f"appium_server_exited_{self.process.returncode}",
                    "log_artifact": "appium-server.log",
                    "url": self.url,
                }
            if _server_healthy(self.url):
                return {"status": "started", "url": self.url, "owned": True, "log_artifact": "appium-server.log"}
            time.sleep(0.5)
        return {
            "status": "failed",
            "reason": "appium_server_start_timeout",
            "url": self.url,
            "log_artifact": "appium-server.log",
        }

    def stop(self) -> None:
        if self.started_by_us and self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    # This is our own Appium server process, not the target app.
                    self.process.kill()
                    self.process.wait(timeout=5)
        if self._log_handle is not None:
            try:
                self._log_handle.close()
            except OSError:
                pass
            self._log_handle = None


def _parse_page_source(xml_text: str) -> dict[str, Any]:
    counts: dict[str, int] = {}
    elements: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return {"status": "parse_failed", "error": str(exc), "tree_node_count": 0, "control_type_counts": {}, "actionable_control_count": 0, "elements": []}

    for node in root.iter():
        attributes = node.attrib
        control_type = (
            attributes.get("ControlType")
            or attributes.get("LocalizedControlType")
            or node.tag
        )
        control_type = str(control_type)
        counts[control_type] = counts.get(control_type, 0) + 1
        name = attributes.get("Name", "")
        automation_id = attributes.get("AutomationId", "")
        is_enabled = attributes.get("IsEnabled", "").lower() == "true"
        bounds = attributes.get("BoundingRectangle", "")
        elements.append({
            "control_type": control_type,
            "automation_id": automation_id[:200],
            # Names can contain project names or user text; keep only in raw XML.
            "name_present": bool(name),
            "is_enabled": is_enabled,
            "bounding_rectangle": bounds[:120],
        })

    actionable = sum(
        count for control_type, count in counts.items()
        if control_type in ACTIONABLE_TYPES or control_type.split(".")[-1] in ACTIONABLE_TYPES
    )
    return {
        "status": "parsed",
        "tree_node_count": len(elements),
        "control_type_counts": counts,
        "actionable_control_count": actionable,
        "elements": elements[:10000],
    }


def attach_wincore_session(
    process_names: list[str],
    output_dir: Path,
    *,
    appium_url: str | None = None,
    webview_enabled: bool = False,
    server_timeout_seconds: int = 45,
) -> tuple[Any, AppiumServer, dict[str, Any]]:
    """Attach an Appium session to one visible target HWND for a scenario run.

    The caller owns driver.quit() and server.stop(). The target app is protected by
    appium:shouldCloseApp=false.
    """
    try:
        from appium import webdriver
        from appium.options.common import AppiumOptions
    except ImportError as exc:
        raise RuntimeError("Appium-Python-Client is not installed.") from exc

    selected_url = _local_appium_url(appium_url or os.getenv("REVERSE_LENS_APPIUM_URL", DEFAULT_APPIUM_URL))
    window_match = find_app_window(process_names)
    if window_match.get("status") != "matched":
        raise RuntimeError(window_match.get("reason", "Target window not found."))
    server = AppiumServer(output_dir, selected_url)
    server_result = server.start(server_timeout_seconds)
    if server_result.get("status") not in {"started", "reused_loopback_server"}:
        server.stop()
        raise RuntimeError(f"Appium server is not ready: {server_result}")
    try:
        hwnd = str(window_match["selected"]["hwnd_hex"])
        capabilities = {
            "platformName": "Windows",
            "appium:automationName": "Wincore",
            "appium:appTopLevelWindow": hwnd,
            "appium:shouldCloseApp": False,
            "appium:perfMetrics": True,
            "appium:logFile": str((output_dir / "wincore-session.log").resolve()),
            "appium:webviewEnabled": bool(webview_enabled),
            "appium:newCommandTimeout": 180,
        }
        options = AppiumOptions()
        options.load_capabilities(capabilities)
        driver = webdriver.Remote(command_executor=selected_url, options=options)
        meta = {
            "server": server_result,
            "window_match": window_match,
            "session_id": str(driver.session_id),
            "server_url": selected_url,
            "attached_hwnd": hwnd,
            "capabilities": capabilities,
        }
        _json_write(output_dir / "driver-session.json", meta)
        _json_write(output_dir / "windows.json", window_match)
        return driver, server, meta
    except Exception:
        server.stop()
        raise


def wincore_capture(
    process_names: list[str],
    output_dir: Path,
    *,
    appium_url: str | None = None,
    webview_enabled: bool = False,
    server_timeout_seconds: int = 45,
) -> dict[str, Any]:
    """Attach to the best visible target HWND and capture WinCore UIA/MSAA evidence.

    The session sets shouldCloseApp=false. No UI actions are performed here.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        return {"status": "unsupported_platform", "reason": "wincore_requires_windows"}

    try:
        from appium import webdriver
        from appium.options.common import AppiumOptions
    except ImportError:
        return {"status": "unavailable", "reason": "appium_python_client_not_installed"}

    try:
        selected_url = _local_appium_url(appium_url or os.getenv("REVERSE_LENS_APPIUM_URL", DEFAULT_APPIUM_URL))
    except ValueError as exc:
        return {"status": "failed", "reason": str(exc)}

    window_match = find_app_window(process_names)
    _json_write(output_dir / "windows.json", window_match)
    if window_match.get("status") != "matched":
        return {"status": "partial", "reason": window_match.get("reason"), "window_inventory": "windows.json"}

    server = AppiumServer(output_dir, selected_url)
    server_result = server.start(server_timeout_seconds)
    _json_write(output_dir / "appium-server.json", server_result)
    if server_result.get("status") not in {"started", "reused_loopback_server"}:
        server.stop()
        return {"status": "unavailable" if server_result.get("status") == "unavailable" else "failed", "server": server_result}

    driver = None
    try:
        hwnd = str(window_match["selected"]["hwnd_hex"])
        capabilities = {
            "platformName": "Windows",
            "appium:automationName": "Wincore",
            "appium:appTopLevelWindow": hwnd,
            "appium:shouldCloseApp": False,
            "appium:perfMetrics": True,
            "appium:logFile": str((output_dir / "wincore-session.log").resolve()),
            "appium:webviewEnabled": bool(webview_enabled),
            "appium:newCommandTimeout": 180,
        }
        options = AppiumOptions()
        options.load_capabilities(capabilities)
        driver = webdriver.Remote(command_executor=selected_url, options=options)
        session_meta = {
            "session_id": str(driver.session_id),
            "server_url": selected_url,
            "attached_hwnd": hwnd,
            "target_process_names": process_names,
            "capabilities": capabilities,
            "should_close_app": False,
            "capture_only": True,
        }
        _json_write(output_dir / "driver-session.json", session_meta)

        page_source = driver.page_source or ""
        (output_dir / "page-source.xml").write_text(page_source, encoding="utf-8")
        screenshot_ok = bool(driver.save_screenshot(str(output_dir / "appium-screenshot.png")))
        tree = _parse_page_source(page_source)
        _json_write(output_dir / "control-summary.json", tree)

        windows_data: Any = None
        perf_data: Any = None
        contexts: Any = None
        try:
            windows_data = driver.execute_script("windows: getWindows", [])
        except Exception as exc:
            windows_data = {"error": f"{type(exc).__name__}: {exc}"}
        try:
            perf_data = driver.execute_script("windows: getPerfMetrics", [])
        except Exception as exc:
            perf_data = {"error": f"{type(exc).__name__}: {exc}"}
        if webview_enabled:
            try:
                contexts = driver.contexts
            except Exception as exc:
                contexts = {"error": f"{type(exc).__name__}: {exc}"}

        _json_write(output_dir / "appium-windows.json", windows_data)
        _json_write(output_dir / "performance-metrics.json", perf_data)
        if contexts is not None:
            _json_write(output_dir / "contexts.json", contexts)

        success = bool(page_source.strip()) and screenshot_ok
        return {
            "status": "succeeded" if success else "partial",
            "tool": "Appium WinCore",
            "session_id": str(driver.session_id),
            "screenshot_present": screenshot_ok,
            "page_source_bytes": len(page_source.encode("utf-8", errors="replace")),
            "tree_node_count": tree.get("tree_node_count", 0),
            "actionable_control_count": tree.get("actionable_control_count", 0),
            "control_type_counts": tree.get("control_type_counts", {}),
            "accessibility_status": "observed" if tree.get("actionable_control_count", 0) else "limited_or_unavailable",
            "webview_enabled": bool(webview_enabled),
            "contexts": contexts,
            "artifacts": [
                "page-source.xml", "appium-screenshot.png", "windows.json",
                "appium-server.json", "driver-session.json", "control-summary.json",
                "appium-windows.json", "performance-metrics.json",
            ] + (["contexts.json"] if contexts is not None else []),
            "note": "Capture-only run. No click, typing, drag, project mutation or export was performed.",
        }
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        _json_write(output_dir / "error.json", {"error": error})
        return {"status": "failed", "error": error, "server": server_result}
    finally:
        if driver is not None:
            try:
                # Session deletion ends the automation session. shouldCloseApp=false
                # explicitly protects the target application's own process/window.
                driver.quit()
            except Exception:
                pass
        server.stop()
