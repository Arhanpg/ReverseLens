from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path


def _run(command: list[str], timeout: int, cwd: Path | None = None,
         metrics_path: Path | None = None, heartbeat_check=None) -> dict:
    """Run tools through the resource wrapper and renew the owning capture lease."""
    started = time.monotonic()
    wrapper = Path(__file__).with_name("resource_wrapper.py")
    metrics = metrics_path or Path("/tmp") / ("reverselens-" + str(os.getpid()) + ".metrics.json")
    wrapped = [sys.executable, str(wrapper), "--metrics", str(metrics),
               "--timeout", str(timeout), "--", *command]
    env = {
        "PATH": os.environ.get("PATH", "/opt/reverselens-web-tools/node_modules/.bin:/usr/local/bin:/usr/bin:/bin"),
        "HOME": "/tmp", "LANG": "C.UTF-8", "PYTHONUNBUFFERED": "1",
        "NODE_OPTIONS": "--max-old-space-size=512",
    }
    process = None
    try:
        process = subprocess.Popen(wrapped, cwd=cwd, text=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   start_new_session=True, env=env)
        deadline = started + timeout + 20
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                stdout, stderr = process.communicate()
                return {"status": "timed_out", "exit_code": 124,
                        "duration_ms": int((time.monotonic()-started)*1000),
                        "stdout_tail": (stdout or "")[-2000:],
                        "stderr_tail": "Analyzer wrapper timed out."}
            try:
                stdout, stderr = process.communicate(timeout=min(1.0, remaining))
                break
            except subprocess.TimeoutExpired:
                if heartbeat_check is None:
                    continue
                try:
                    cancelled = bool(heartbeat_check())
                except Exception as exc:
                    stop_status = "control_unavailable"
                    stop_reason = type(exc).__name__
                else:
                    stop_status = "cancelled" if cancelled else None
                    stop_reason = "Capture cancellation was requested." if cancelled else ""
                if stop_status:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    stdout, stderr = process.communicate()
                    return {"status": stop_status, "exit_code": 124,
                            "duration_ms": int((time.monotonic()-started)*1000),
                            "stdout_tail": (stdout or "")[-2000:],
                            "stderr_tail": stop_reason}
        code = process.returncode or 0
        return {"status": "succeeded" if code == 0 else ("timed_out" if code == 124 else "failed"),
                "exit_code": code, "duration_ms": int((time.monotonic()-started)*1000),
                "stdout_tail": (stdout or "")[-2000:], "stderr_tail": (stderr or "")[-2000:]}
    except OSError as exc:
        return {"status": "unavailable", "exit_code": None,
                "duration_ms": int((time.monotonic()-started)*1000),
                "stdout_tail": "", "stderr_tail": type(exc).__name__}


def _safe_inputs(engine_root: Path) -> list[Path]:
    root = (engine_root / "responses").resolve()
    if not root.is_dir():
        return []
    files = []
    for path in sorted(root.glob("*.js")):
        try:
            real = path.resolve(strict=True)
            real.relative_to(root)
            if path.is_symlink() or not real.is_file() or real.stat().st_size > 5 * 1024 * 1024:
                continue
            files.append(real)
        except (OSError, ValueError):
            continue
        if len(files) >= 20:
            break
    return files


def _page_technology(engine_root: Path, page_records: list[dict], response_records: list[dict],
                     output_dir: Path, wappalyzer_bin: str, heartbeat_check=None) -> dict:
    reports = []
    tool = shutil.which(wappalyzer_bin)
    if not tool:
        return {"status": "unavailable", "reason": "wappalyzergo binary is not installed", "pages": []}
    response_by_page = {}
    for response in response_records:
        if response.get("url"):
            page_key = response.get("page_url") or response["url"]
            # Prefer the main document response over incidental script/image responses.
            if page_key not in response_by_page or response.get("resource_type") == "document":
                response_by_page[page_key] = response
    for index, page in enumerate(page_records[:20]):
        dom_file = page.get("dom_file")
        if not dom_file:
            continue
        source = (engine_root / dom_file).resolve()
        try:
            source.relative_to(engine_root.resolve())
            body = source.read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            continue
        response = response_by_page.get(page.get("url"), {})
        header_values = response.get("headers", {})
        payload = {
            "headers": {str(name): [str(value)] for name, value in header_values.items()},
            "body": body[:2_000_000],
        }
        input_file = output_dir / f"wappalyzer-input-{index}.json"
        report_file = output_dir / f"wappalyzer-page-{index}.json"
        input_file.write_text(json.dumps(payload), encoding="utf-8")
        result = _run([tool, str(input_file), str(report_file)], timeout=20,
                      metrics_path=output_dir / ".metrics" / f"wappalyzer-{index}.json",
                      heartbeat_check=heartbeat_check)
        if report_file.is_file() and result["status"] == "succeeded":
            try:
                reports.append(json.loads(report_file.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                result["status"] = "invalid_output"
        result.pop("stdout_tail", None)
        result.pop("stderr_tail", None)
        reports.append({"page": index, "run": result})
        if result["status"] in {"cancelled", "control_unavailable"}:
            return {"status": result["status"], "pages": reports}
    successful = any(
        isinstance(item, dict) and item.get("run", {}).get("status") == "succeeded"
        for item in reports
    )
    status = "succeeded" if successful else ("failed" if reports else "no_eligible_pages")
    return {"status": status, "pages": reports}


def run_offline_web_analyzers(engine_root: Path, page_records: list[dict],
                              response_records: list[dict], output_root: Path,
                              heartbeat_check=None) -> dict:
    """Analyze captured local artifacts only; never fetch targets or permit stale workers."""
    output_root.mkdir(parents=True, exist_ok=True)
    inputs = _safe_inputs(engine_root)
    tools_dir = Path(os.getenv("REVERSE_LENS_WEB_TOOLS", "/opt/reverselens-web-tools"))
    binaries = tools_dir / "node_modules" / ".bin"
    reports: dict[str, dict] = {}
    interrupted_status = None

    def interrupted(result: dict) -> bool:
        return result.get("status") in {"cancelled", "control_unavailable"}

    wappalyzer = _page_technology(
        engine_root, page_records, response_records, output_root,
        os.getenv("WAPPALYZERGO_BIN", "wappalyzergo"), heartbeat_check
    )
    reports["wappalyzergo"] = wappalyzer
    if interrupted(wappalyzer):
        interrupted_status = wappalyzer["status"]

    retire = shutil.which("retire", path=str(binaries) + os.pathsep + os.environ.get("PATH", ""))
    repository = Path(os.getenv("REVERSE_LENS_RETIREJS_DB", "/opt/reverselens-data/jsrepository-master.json"))
    if interrupted_status:
        reports["retirejs"] = {"status": "skipped_after_control_stop"}
    elif retire and repository.is_file() and inputs:
        raw_dir = engine_root / "responses"
        result = _run([retire, "--path", str(raw_dir), "--jsrepo", str(repository),
                       "--outputformat", "json", "--outputpath", str(output_root / "retirejs.json"),
                       "--nocache"], timeout=90,
                      metrics_path=output_root / ".metrics" / "retirejs.json",
                      heartbeat_check=heartbeat_check)
        # Retire.js can return 13 when findings are present; the report is still valid.
        if result.get("exit_code") == 13 and (output_root / "retirejs.json").is_file():
            result["status"] = "succeeded_with_findings"
        result.pop("stdout_tail", None)
        result.pop("stderr_tail", None)
        reports["retirejs"] = result
        if interrupted(result):
            interrupted_status = result["status"]
    else:
        reports["retirejs"] = {"status": "unavailable", "reason": "pinned local signature database or CLI missing"}

    for tool_name, binary_name, extra_args in (
        ("webcrack", "webcrack", ["-f"]),
        ("wakaru", "wakaru", ["--unpack"]),
    ):
        if interrupted_status:
            reports[tool_name] = {"status": "skipped_after_control_stop", "assets": []}
            continue
        tool = shutil.which(binary_name, path=str(binaries) + os.pathsep + os.environ.get("PATH", ""))
        tool_reports = []
        if tool:
            for index, source in enumerate(inputs):
                destination = output_root / tool_name / f"asset-{index:02d}"
                destination.parent.mkdir(parents=True, exist_ok=True)
                command = [tool, str(source), *extra_args, "-o", str(destination)]
                result = _run(command, timeout=90, cwd=output_root,
                              metrics_path=output_root / ".metrics" / f"{tool_name}-{index}.json",
                              heartbeat_check=heartbeat_check)
                result.pop("stdout_tail", None)
                result.pop("stderr_tail", None)
                tool_reports.append({
                    "input_sha256": __import__("hashlib").sha256(source.read_bytes()).hexdigest(),
                    "status": result["status"],
                    "exit_code": result["exit_code"],
                    "duration_ms": result["duration_ms"],
                    "output_directory": str(destination.relative_to(output_root)),
                })
                if interrupted(result):
                    interrupted_status = result["status"]
                    break
        tool_status = (
            "cancelled" if interrupted_status == "cancelled"
            else "control_unavailable" if interrupted_status == "control_unavailable"
            else "succeeded" if any(x["status"] == "succeeded" for x in tool_reports)
            else "unavailable" if not tool else "no_successful_assets"
        )
        reports[tool_name] = {"status": tool_status, "assets": tool_reports}

    if interrupted_status:
        reports["oxc"] = {"status": "skipped_after_control_stop", "assets": []}
    else:
        oxc = shutil.which("node")
        parser_script = Path(__file__).resolve().parent.parent / "tools" / "oxc-analyze.mjs"
        parser_reports = []
        if oxc and parser_script.is_file():
            for index, source in enumerate(inputs):
                out = output_root / "oxc" / f"asset-{index:02d}.json"
                out.parent.mkdir(parents=True, exist_ok=True)
                result = _run([oxc, str(parser_script), str(source), str(out)], timeout=30,
                              metrics_path=output_root / ".metrics" / f"oxc-{index}.json",
                              heartbeat_check=heartbeat_check)
                result.pop("stdout_tail", None)
                result.pop("stderr_tail", None)
                parser_reports.append({
                    "input": source.name,
                    "status": result["status"],
                    "exit_code": result["exit_code"],
                    "report": str(out.relative_to(output_root)) if out.is_file() else None,
                })
                if interrupted(result):
                    interrupted_status = result["status"]
                    break
        else:
            parser_reports.append({"status": "unavailable", "reason": "Node.js or Oxc parser script missing"})
        reports["oxc"] = {
            "status": interrupted_status or (
                "succeeded" if any(x.get("status") == "succeeded" for x in parser_reports)
                else "unavailable"
            ),
            "assets": parser_reports,
        }

    manifest = {
        "schema_version": "1.0.0",
        "status": interrupted_status or "completed",
        "analysis_mode": "offline_captured_artifacts_only",
        "network_access": False,
        "input_asset_count": len(inputs),
        "tools": reports,
        "limitations": [
            "All analyzers receive only files already captured in the run workspace; no URL or network access is passed to them.",
            "Technology and vulnerability matches are candidates requiring human verification.",
            "Retire.js uses a pinned local signature database; freshness is tied to the documented database revision.",
            "Webcrack and Wakaru output is reconstructed code, not original source.",
            "Lighthouse and network-active Web-Check are not run in the isolated offline analyzer path.",
            "Worker cancellation/control is polled while third-party analyzer subprocesses execute.",
        ],
    }
    (output_root / "analysis-manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
    )
    return manifest
