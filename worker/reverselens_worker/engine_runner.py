from __future__ import annotations

import json
import os
import platform
import signal
import subprocess
import sys
import time
from pathlib import Path

from .security import extract_apks_safely, inventory_files, safe_workspace_path, sha256_file
from .normalizer import normalize_engine_with_metadata
from .android_runtime import classify_android_apk, compatibility
from .specialist_adapters import specialist_commands

ADAPTER_VERSION = "0.4.0"
TOOL_VERSIONS = {"jadx": "1.5.7", "apktool": "3.0.3", "androguard": "4.1.4", "apkid": "3.2.0", "bundletool": "1.18.3", "apkeditor": "1.4.9", "apkleaks": "2.6.3", "hermes-dec": "0.1.8", "ghidra": "12.2", "blutter": "4a60ac648bf448c5a7596437243bcd0b9376fdf0", "mobsf": "self-hosted", "exodus-standalone": "pre-provisioned"}


def run_command(command: list[str], timeout: int, metrics_path: Path,
                extra_env: dict[str, str] | None = None,
                cpu_seconds: int | None = None) -> tuple[int, str, str, int, dict]:
    started = time.monotonic()
    wrapper_path = Path(__file__).with_name("resource_wrapper.py")
    wrapper = [sys.executable, str(wrapper_path),
               "--metrics", str(metrics_path), "--timeout", str(timeout)]
    if cpu_seconds is not None:
        wrapper.extend(["--cpu-seconds", str(cpu_seconds)])
    wrapper.extend(["--", *command])
    process = subprocess.Popen(wrapper, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, errors="replace", start_new_session=True,
                               env={"PATH": os.environ.get("PATH", "/opt/venv/bin:/usr/local/bin:/usr/bin:/bin"),
                                    "HOME": "/tmp", "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
                                    "LANG": "C.UTF-8", "PYTHONUNBUFFERED": "1",
                                    **(extra_env or {})})
    try:
        stdout, stderr = process.communicate(timeout=timeout + 20)
        code = process.returncode or 0
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        stdout, stderr = process.communicate()
        code = 124
        stderr = (stderr or "") + "\\nReverseLens: resource wrapper timed out."
    elapsed = max(0, int((time.monotonic() - started) * 1000))
    try:
        metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        metrics = {}
    return code, stdout or "", stderr or "", elapsed, metrics


def _validated_env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name)
    try:
        value = int(raw) if raw is not None else default
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def _termination_details(wrapper_exit_code: int, metrics: dict) -> dict:
    """Preserve the child termination cause hidden by the wrapper's 8-bit exit status."""
    child_exit_code = metrics.get("exit_code")
    timed_out = bool(metrics.get("timed_out")) or wrapper_exit_code == 124 or child_exit_code == 124
    termination_signal = -child_exit_code if isinstance(child_exit_code, int) and child_exit_code < 0 else metrics.get("termination_signal")
    if timed_out:
        kind = "wall_timeout"
    elif termination_signal == getattr(signal, "SIGXCPU", 24) or metrics.get("termination_reason") == "cpu_limit_exceeded":
        kind = "cpu_limit_exceeded"
    elif termination_signal is not None:
        kind = "signal_terminated"
    else:
        kind = "tool_error"

    try:
        signal_name = signal.Signals(termination_signal).name if termination_signal else None
    except ValueError:
        signal_name = f"SIG{termination_signal}" if termination_signal else None

    limits = metrics.get("limits") if isinstance(metrics.get("limits"), dict) else {}
    return {
        "kind": kind,
        "wrapper_exit_code": wrapper_exit_code,
        "process_exit_code": child_exit_code,
        "signal_number": termination_signal,
        "signal_name": signal_name or metrics.get("termination_signal_name"),
        "cpu_limit_seconds": limits.get("cpu_seconds"),
        "wall_timeout_seconds": limits.get("wall_timeout_seconds"),
        "cpu_time_ms": metrics.get("cpu_time_ms"),
    }


def _tree_has_files(root: Path, suffixes: set[str] | None = None) -> bool:
    if not root.is_dir():
        return False
    return any(
        path.is_file() and path.stat().st_size > 0
        and (suffixes is None or path.suffix.lower() in suffixes)
        for path in root.rglob("*")
    )


def _has_meaningful_output(engine_id: str, raw_dir: Path, observations: list[dict]) -> bool:
    if observations:
        return True
    checks = {
        "apkid": _tree_has_files(raw_dir / "apkid") or (
            (raw_dir / "apkid-summary.json").is_file()
            and (raw_dir / "apkid-summary.json").stat().st_size > 0
        ),
        "androguard": (raw_dir / "analysis" / "androguard-summary.json").is_file(),
        "apktool": _tree_has_files(raw_dir / "decoded", {".xml", ".yml", ".smali"}),
        "apkeditor": (
            _tree_has_files(raw_dir / "apkeditor" / "decoded-xml")
            or _tree_has_files(raw_dir / "apkeditor" / "decoded-json")
        ),
        "apkleaks": (raw_dir / "apkleaks" / "results.json").is_file()
        and (raw_dir / "apkleaks" / "results.json").stat().st_size > 0,
        "jadx": _tree_has_files(raw_dir / "decompiled", {".java", ".xml"}),
        "hermes-dec": _tree_has_files(raw_dir / "hermes", {".hasm", ".js"}),
        "ghidra": _tree_has_files(raw_dir / "ghidra-export", {".json"}),
        "blutter": _tree_has_files(raw_dir / "blutter"),
        "mobsf": (raw_dir / "mobsf" / "mobsf-report.json").is_file(),
        "exodus-standalone": (raw_dir / "exodus" / "report.json").is_file(),
        "bundletool": (
            (raw_dir / "manifest.xml").is_file()
            or (raw_dir / "split-inventory.json").is_file()
        ),
    }
    if engine_id in checks:
        return bool(checks[engine_id])
    return _tree_has_files(raw_dir)


def _status_from_termination(termination: dict, has_output: bool) -> str:
    if has_output:
        return "partial"
    if termination.get("kind") == "wall_timeout":
        return "timed_out"
    return "failed"


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def select_base_split(splits: list[Path]) -> Path:
    return next((p for p in splits if "base" in p.name.lower()), splits[0])


def host_profile() -> dict:
    cpu_model = platform.processor() or platform.machine()
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("model name") and ":" in line:
                cpu_model = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    memory_bytes = None
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                memory_bytes = int(line.split()[1]) * 1024
                break
    except (OSError, ValueError, IndexError):
        pass
    return {
        "os": platform.platform(),
        "architecture": platform.machine(),
        "cpu_model": cpu_model[:200],
        "memory_bytes": memory_bytes,
        "python_version": platform.python_version(),
        "processor_count": os.cpu_count(),
        "containerized": Path("/.dockerenv").exists(),
    }


def execute(job: dict, workspace_root: Path) -> dict:
    engine_id = str(job.get("engineId", ""))
    input_path = safe_workspace_path(workspace_root, str(job.get("inputPath", "")))
    output_dir = safe_workspace_path(workspace_root, str(job.get("outputDirectory", "")))
    if not input_path.is_file():
        raise ValueError("Input artifact is missing")
    actual_hash = sha256_file(input_path)
    if actual_hash != str(job.get("inputSha256", "")):
        raise ValueError("Input SHA-256 did not match the API job manifest")
    output_dir.mkdir(parents=True, exist_ok=False)
    raw_dir, logs_dir = output_dir / "raw", output_dir / "logs"
    raw_dir.mkdir()
    logs_dir.mkdir()
    fmt = str(job.get("inputFormat", "")).lower()
    machine_profile = host_profile()
    warnings: list[str] = []
    status, exit_code, duration_ms = "succeeded", 0, 0
    cpu_time_ms, peak_rss_bytes = 0, 0
    tool_version = TOOL_VERSIONS.get(engine_id, "unknown")
    effective_input = input_path
    commands: list[list[str]] = []
    termination_details = None
    execution_configuration: dict = {}

    try:
        if engine_id == "bundletool" and fmt not in {"aab", "apks"}:
            status, exit_code = "incompatible", 0
            warnings.append("Bundletool accepts AAB/APKS inputs, not standalone APK files.")
        elif fmt == "apks" and engine_id == "bundletool":
            splits = extract_apks_safely(input_path, raw_dir / "split-inventory")
            write_json(raw_dir / "split-inventory.json", {
                "archive": input_path.name, "split_count": len(splits),
                "base_split": select_base_split(splits).name,
                "splits": [{"name": p.name, "size_bytes": p.stat().st_size} for p in splits]
            })
            warnings.append("APKS was safely unpacked for split inventory; no package was rebuilt or installed.")
        else:
            if fmt == "apks":
                splits = extract_apks_safely(input_path, raw_dir / "splits")
                effective_input = select_base_split(splits)
                warnings.append(f"Extracted {len(splits)} split APKs; only the selected base split is analyzed by this adapter.")
            profile = None
            if fmt in {"apk", "apks"}:
                profile = classify_android_apk(effective_input)
                write_json(raw_dir / "android-runtime-profile.json", profile.to_dict())
                if profile.warnings:
                    warnings.extend(profile.warnings)
            specialist_ids = {"apkeditor", "apkleaks", "hermes-dec", "blutter",
                              "ghidra", "mobsf", "exodus-standalone"}
            if engine_id in specialist_ids:
                if engine_id in {"hermes-dec", "blutter", "ghidra"}:
                    if profile is None:
                        status, exit_code = "incompatible", 0
                        warnings.append(f"{engine_id} requires an APK runtime profile; input format was {fmt}.")
                    else:
                        compatible, reason = compatibility(engine_id, profile)
                        if not compatible:
                            status, exit_code = "incompatible", 0
                            warnings.append(reason)
                        else:
                            warnings.append(reason)
                            commands = specialist_commands(engine_id, effective_input, raw_dir, profile)
                else:
                    commands = specialist_commands(engine_id, effective_input, raw_dir, profile)
            elif engine_id == "jadx":
                jadx_threads = _validated_env_int("REVERSE_LENS_JADX_THREADS", 2, 1, 16)
                commands = [[
                    "jadx", "--threads-count", str(jadx_threads),
                    "-d", str(raw_dir / "decompiled"), str(effective_input)
                ]]
            elif engine_id == "apktool":
                commands = [["apktool", "d", "-f", "-o", str(raw_dir / "decoded"), str(effective_input)]]
            elif engine_id == "androguard":
                commands = [[sys.executable, str(Path(__file__).with_name("androguard_adapter.py")),
                             str(effective_input), str(raw_dir / "analysis")]]
            elif engine_id == "apkid":
                (raw_dir / "matches").mkdir()
                commands = [["apkid", "-j", "-o", str(raw_dir / "matches"), str(effective_input)]]
            elif engine_id == "bundletool" and fmt == "aab":
                commands = [
                    ["java", "-jar", "/opt/bundletool.jar", "validate", f"--bundle={input_path}"],
                    ["java", "-jar", "/opt/bundletool.jar", "dump", "manifest",
                     f"--bundle={input_path}", "--module=base"]
                ]
            else:
                raise ValueError(f"Engine {engine_id} does not support format {fmt}")
        command_failures: list[dict] = []
        command_successes = 0
        for index, command in enumerate(commands, start=1):
            metrics_path = logs_dir / f"command-{index}.metrics.json"
            command_env = None
            if engine_id == "mobsf":
                command_env = {
                    key: os.environ[key]
                    for key in ("MOBSF_URL", "MOBSF_API_KEY", "MOBSF_ALLOWED_HOSTS")
                    if key in os.environ
                }
            if engine_id == "ghidra":
                java_home = os.environ.get("GHIDRA_JAVA_HOME", "").strip()
                command_env = {"HOME": os.environ.get("TMPDIR", "/tmp")}
                if java_home:
                    command_env["JAVA_HOME"] = java_home
                    command_env["PATH"] = str(Path(java_home) / "bin") + os.pathsep + os.environ.get("PATH", "")

            if engine_id == "jadx":
                tool_threads = _validated_env_int("REVERSE_LENS_JADX_THREADS", 2, 1, 16)
                command_cpu_limit = _validated_env_int("REVERSE_LENS_JADX_CPU_SECONDS", 1800, 1, 7200)
                command_timeout = _validated_env_int("REVERSE_LENS_JADX_WALL_TIMEOUT_SECONDS", 2400, 1, 9000)
                if command_cpu_limit > command_timeout:
                    raise ValueError("JADX CPU limit cannot exceed its wall timeout")
                execution_configuration = {
                    "threads_count": tool_threads,
                    "cpu_limit_seconds": command_cpu_limit,
                    "wall_timeout_seconds": command_timeout,
                }
            elif engine_id == "apkleaks":
                command_cpu_limit = _validated_env_int("REVERSE_LENS_APKLEAKS_CPU_SECONDS", 1800, 1, 7200)
                command_timeout = _validated_env_int("REVERSE_LENS_APKLEAKS_WALL_TIMEOUT_SECONDS", 2400, 1, 9000)
                if command_cpu_limit > command_timeout:
                    raise ValueError("APKLeaks CPU limit cannot exceed its wall timeout")
                execution_configuration = {
                    "cpu_limit_seconds": command_cpu_limit,
                    "wall_timeout_seconds": command_timeout,
                }
            elif engine_id == "apktool":
                command_cpu_limit = _validated_env_int("REVERSE_LENS_APKTOOL_CPU_SECONDS", 5400, 1, 7200)
                command_timeout = _validated_env_int("REVERSE_LENS_APKTOOL_WALL_TIMEOUT_SECONDS", 7200, 1, 9000)
                if command_cpu_limit > command_timeout:
                    raise ValueError("Apktool CPU limit cannot exceed its wall timeout")
                execution_configuration = {
                    "cpu_limit_seconds": command_cpu_limit,
                    "wall_timeout_seconds": command_timeout,
                }
            elif engine_id in {"ghidra", "blutter"}:
                prefix = "GHIDRA" if engine_id == "ghidra" else "BLUTTER"
                command_cpu_limit = _validated_env_int(f"REVERSE_LENS_{prefix}_CPU_SECONDS", 3600, 1, 14400)
                command_timeout = _validated_env_int(f"REVERSE_LENS_{prefix}_WALL_TIMEOUT_SECONDS", 5400, 1, 18000)
                if command_cpu_limit > command_timeout:
                    raise ValueError(f"{prefix} CPU limit cannot exceed its wall timeout")
                execution_configuration = {
                    "cpu_limit_seconds": command_cpu_limit,
                    "wall_timeout_seconds": command_timeout,
                }
            else:
                command_timeout = 900
                command_cpu_limit = 900

            code, stdout, stderr, elapsed, command_metrics = run_command(
                command, command_timeout, metrics_path,
                extra_env=command_env, cpu_seconds=command_cpu_limit
            )
            duration_ms += elapsed
            cpu_time_ms += int(command_metrics.get("cpu_time_ms", 0) or 0)
            peak_rss_bytes = max(peak_rss_bytes, int(command_metrics.get("peak_rss_bytes", 0) or 0))
            (logs_dir / f"command-{index}.stdout.txt").write_text(stdout, encoding="utf-8")
            (logs_dir / f"command-{index}.stderr.txt").write_text(stderr, encoding="utf-8")
            if engine_id == "bundletool" and fmt == "aab" and "manifest" in command and code == 0:
                (raw_dir / "manifest.xml").write_text(stdout, encoding="utf-8")
            if code == 0:
                command_successes += 1
                continue
            failure = {
                "command_index": index,
                "exit_code": code,
                "termination": _termination_details(code, command_metrics),
            }
            command_failures.append(failure)
            if engine_id == "apkeditor":
                warnings.append(
                    f"APKEditor command {index} exited with code {code} "
                    f"({failure['termination']['kind']}); trying remaining decode mode."
                )
                continue
            exit_code = code
            termination_details = failure["termination"]
            status = "timed_out" if termination_details["kind"] == "wall_timeout" else "failed"
            warnings.append(f"Command {index} exited with code {code} ({termination_details['kind']})")
            break

        if engine_id == "apkeditor":
            xml_root = raw_dir / "apkeditor" / "decoded-xml"
            json_root = raw_dir / "apkeditor" / "decoded-json"
            xml_has_files = xml_root.is_dir() and any(
                item.is_file() and item.stat().st_size > 0 for item in xml_root.rglob("*")
            )
            json_has_files = json_root.is_dir() and any(
                item.is_file() and item.stat().st_size > 0 for item in json_root.rglob("*")
            )
            if not (xml_has_files or json_has_files):
                status = "failed"
                exit_code = command_failures[-1]["exit_code"] if command_failures else 1
                warnings.append("APKEditor produced no non-empty decoded XML or JSON files.")
            elif command_failures or not (xml_has_files and json_has_files):
                status = "partial"
                exit_code = command_failures[-1]["exit_code"] if command_failures else 0
                execution_configuration["successful_commands"] = command_successes
                execution_configuration["command_failures"] = command_failures
                warnings.append("APKEditor retained at least one decode format; inspect per-command logs.")
            else:
                status, exit_code = "succeeded", 0
                execution_configuration["successful_commands"] = command_successes
    except Exception as exc:
        status, exit_code = "failed", 1
        warnings.append(f"{type(exc).__name__}: {exc}")

    observations, normalization_metadata = normalize_engine_with_metadata(engine_id, output_dir)
    if normalization_metadata.get("truncated"):
        warnings.append(
            "Normalization reached its observation limit; output is explicitly marked truncated."
        )
    if status in {"failed", "timed_out"} and _has_meaningful_output(engine_id, raw_dir, observations):
        status = "partial"
        warnings.append(
            f"{engine_id} did not exit cleanly (exit={exit_code}) but retained usable output artifacts."
        )
    elif status == "succeeded" and engine_id in {
        "apkid", "androguard", "apktool", "apkeditor", "apkleaks",
        "jadx", "hermes-dec", "ghidra", "blutter", "mobsf",
        "exodus-standalone", "bundletool",
    } and not _has_meaningful_output(engine_id, raw_dir, observations):
        status = "failed"
        exit_code = exit_code or 1
        warnings.append(f"{engine_id} exited successfully but produced no engine-specific analysis artifacts.")

    if termination_details is not None:
        has_partial_output = _has_meaningful_output(engine_id, raw_dir, observations)
        status = _status_from_termination(termination_details, has_partial_output)
        if status == "partial":
            warnings.append(
                f"Command terminated before clean completion; retained {len(observations)} normalized observations and partial raw evidence."
            )
    for observation in observations:
        observation["schema_version"] = "1.0.0"
        observation["execution_id"] = str(job.get("executionId"))
    (output_dir / "normalized-observations.json").write_text(
        json.dumps(observations, indent=2, sort_keys=True), encoding="utf-8"
    )
    try:
        artifacts = inventory_files(output_dir, max_files=500_000, max_total_bytes=8 * 1024 * 1024 * 1024)
        output_bytes = sum(item["size_bytes"] for item in artifacts)
        artifact_count = len(artifacts)
    except ValueError as exc:
        warnings.append(f"Artifact inventory capped: {exc}")
        artifacts = []
        output_bytes = 0
        artifact_count = 0
        for path in output_dir.rglob("*"):
            if not path.is_symlink() and path.is_file():
                artifact_count += 1
                output_bytes += path.stat().st_size
    if artifact_count == 0:
        status = "failed"
        warnings.append("Engine produced no output artifacts.")
    result = {
        "schema_version": "1.0.0", "execution_id": job.get("executionId"), "run_id": job.get("runId"),
        "engine_id": engine_id, "engine_version": tool_version, "adapter_version": ADAPTER_VERSION,
        "input_sha256": actual_hash, "status": status, "exit_code": exit_code,
        "duration_ms": duration_ms, "cpu_time_ms": cpu_time_ms, "peak_rss_bytes": peak_rss_bytes,
        "host_profile": machine_profile,
        "output_bytes": output_bytes, "output_file_count": artifact_count,
        "artifact_count": artifact_count, "observation_count": len(observations),
        "normalization": normalization_metadata,
        "termination": termination_details,
        "configuration": execution_configuration,
        "warnings": warnings, "artifacts": artifacts, "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    }
    write_json(output_dir / "engine-result.json", result)
    return {**result, "observations": observations, "host_profile": machine_profile,
            "output_directory": str(job.get("outputDirectory")),
            "toolVersion": tool_version, "errorSummary": "; ".join(warnings)[:4000]}
