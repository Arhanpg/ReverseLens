from __future__ import annotations

import json
import os
import resource
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DEFAULT_CAPTURE_BYTES = 8 * 1024 * 1024


def _set_child_limits(cpu_seconds: int, file_bytes: int, open_files: int, processes: int) -> None:
    """Apply POSIX per-process limits before the analyzer executes."""
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (file_bytes, file_bytes))
    resource.setrlimit(resource.RLIMIT_NOFILE, (open_files, open_files))
    if hasattr(resource, "RLIMIT_NPROC"):
        resource.setrlimit(resource.RLIMIT_NPROC, (processes, processes))


def _read_bounded(stream, maximum: int) -> tuple[str, bool]:
    stream.seek(0)
    data = stream.read(maximum + 1)
    truncated = len(data) > maximum
    if truncated:
        data = data[:maximum]
    return data.decode("utf-8", errors="replace"), truncated


def main() -> int:
    args = sys.argv[1:]
    try:
        metrics_path = Path(args[args.index("--metrics") + 1])
        timeout = int(args[args.index("--timeout") + 1])
        cpu_seconds = int(args[args.index("--cpu-seconds") + 1]) if "--cpu-seconds" in args else timeout
        command = args[args.index("--") + 1:]
    except (ValueError, IndexError):
        print("resource_wrapper: invalid arguments", file=sys.stderr)
        return 2
    if not command:
        print("resource_wrapper: command is empty", file=sys.stderr)
        return 2
    if os.name != "posix":
        print("resource_wrapper: POSIX resource limits are required", file=sys.stderr)
        return 2
    if not 1 <= timeout <= 18000:
        print("resource_wrapper: wall timeout must be between 1 and 18000 seconds", file=sys.stderr)
        return 2
    if not 1 <= cpu_seconds <= 14400:
        print("resource_wrapper: CPU limit must be between 1 and 14400 seconds", file=sys.stderr)
        return 2

    max_output = int(os.getenv("REVERSE_LENS_MAX_CAPTURE_BYTES", str(DEFAULT_CAPTURE_BYTES)))
    max_file_bytes = int(os.getenv("REVERSE_LENS_MAX_FILE_BYTES", str(1024 * 1024 * 1024)))
    max_open_files = int(os.getenv("REVERSE_LENS_MAX_OPEN_FILES", "4096"))
    max_processes = int(os.getenv("REVERSE_LENS_MAX_PROCESSES", "512"))
    if not 1024 <= max_output <= 64 * 1024 * 1024:
        print("resource_wrapper: invalid stdout/stderr capture limit", file=sys.stderr)
        return 2
    if not 1024 * 1024 <= max_file_bytes <= 4 * 1024 * 1024 * 1024:
        print("resource_wrapper: invalid child file-size limit", file=sys.stderr)
        return 2
    if not 64 <= max_open_files <= 65536:
        print("resource_wrapper: invalid open-files limit", file=sys.stderr)
        return 2
    if not 16 <= max_processes <= 4096:
        print("resource_wrapper: invalid process limit", file=sys.stderr)
        return 2

    started = time.monotonic()
    timed_out = False
    with tempfile.TemporaryFile() as stdout_file, tempfile.TemporaryFile() as stderr_file:
        process = subprocess.Popen(
            command,
            stdout=stdout_file,
            stderr=stderr_file,
            start_new_session=True,
            preexec_fn=lambda: _set_child_limits(cpu_seconds, max_file_bytes, max_open_files, max_processes),
        )
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
        # Kill descendants that outlive the direct analyzer process. All commands
        # start in a dedicated session/process group and cannot outlive this job.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

        stdout, stdout_truncated = _read_bounded(stdout_file, max_output)
        stderr, stderr_truncated = _read_bounded(stderr_file, max_output)

    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    child_exit_code = 124 if timed_out else (process.returncode or 0)
    termination_signal = -process.returncode if process.returncode is not None and process.returncode < 0 else None
    if timed_out:
        termination_reason = "wall_timeout"
    elif termination_signal == getattr(signal, "SIGXCPU", 24):
        termination_reason = "cpu_limit_exceeded"
    elif termination_signal is not None:
        termination_reason = "signal_terminated"
    elif child_exit_code != 0:
        termination_reason = "nonzero_exit"
    else:
        termination_reason = "completed"
    try:
        termination_signal_name = signal.Signals(termination_signal).name if termination_signal else None
    except ValueError:
        termination_signal_name = f"SIG{termination_signal}" if termination_signal else None

    metrics = {
        "cpu_time_ms": max(0, int((usage.ru_utime + usage.ru_stime) * 1000)),
        "peak_rss_bytes": max(0, int(usage.ru_maxrss * 1024)),
        "user_cpu_ms": max(0, int(usage.ru_utime * 1000)),
        "system_cpu_ms": max(0, int(usage.ru_stime * 1000)),
        "wall_time_ms": max(0, int((time.monotonic() - started) * 1000)),
        "timed_out": timed_out,
        "stdout_truncated": stdout_truncated,
        "stderr_truncated": stderr_truncated,
        "stdout_bytes_captured": len(stdout.encode("utf-8")),
        "stderr_bytes_captured": len(stderr.encode("utf-8")),
        "exit_code": child_exit_code,
        "termination_reason": termination_reason,
        "termination_signal": termination_signal,
        "termination_signal_name": termination_signal_name,
        "limits": {
            "cpu_seconds": cpu_seconds,
            "wall_timeout_seconds": timeout,
            "file_bytes": max_file_bytes,
            "open_files": max_open_files,
            "processes": max_processes,
            "capture_bytes_per_stream": max_output,
        },
    }
    if stdout_truncated:
        stdout += "\n[ReverseLens: stdout truncated at configured capture limit]\n"
    if stderr_truncated:
        stderr += "\n[ReverseLens: stderr truncated at configured capture limit]\n"
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    if stdout:
        sys.stdout.write(stdout)
    if stderr:
        sys.stderr.write(stderr)
    return 124 if timed_out else (process.returncode or 0)


if __name__ == "__main__":
    raise SystemExit(main())
