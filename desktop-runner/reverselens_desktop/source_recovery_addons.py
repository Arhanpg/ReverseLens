"""Optional cross-runtime source-recovery engines added in Phase 12.

Adapters are local-only: they inspect caller-selected binaries/packages and write
only beneath the requested output directory. No target application is launched.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


SOURCE_SUFFIXES = {".java", ".cs", ".py", ".c", ".h", ".smali", ".xml", ".kt", ".ts", ".js"}
PYINSTALLER_COOKIE = b"MEI\x0c\x0b\x0a\x0b\x0e"
UNINSTALLER_TOKENS = ("unins", "uninstall", "vc_redist", "vcredist", "crashpad", "elevate")


def _slug(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in value)[:80] or "item"


def _run(command: list[str], *, timeout: int = 300, cwd: Path | None = None) -> dict[str, Any]:
    """Run without a shell; explicitly route Windows batch wrappers through cmd.exe.

    Pass a single string for .bat/.cmd wrappers so CreateProcessW preserves quotes
    around paths containing spaces without double-escaping.
    """
    invocation: list[str] | str = command
    if os.name == "nt" and command and Path(command[0]).suffix.lower() in {".bat", ".cmd"}:
        comspec = os.getenv("COMSPEC", "cmd.exe")
        invocation = f'"{comspec}" /d /s /c "{subprocess.list2cmdline(command)}"'
    started = time.perf_counter()
    try:
        result = subprocess.run(
            invocation, cwd=str(cwd) if cwd else None, stdin=subprocess.DEVNULL, capture_output=True,
            text=True, errors="replace", timeout=timeout, shell=False, check=False,
        )
        return {
            "return_code": result.returncode,
            "stdout": result.stdout[:1_000_000],
            "stderr": result.stderr[-4_000:],
            "duration_seconds": round(time.perf_counter() - started, 4),
        }
    except subprocess.TimeoutExpired:
        return {
            "return_code": None,
            "status": "timed_out",
            "stdout": "",
            "stderr": "command_timeout",
            "duration_seconds": round(time.perf_counter() - started, 4),
        }
    except OSError as exc:
        return {
            "return_code": None,
            "status": "failed",
            "stdout": "",
            "stderr": f"{type(exc).__name__}: {exc}",
            "error": f"{type(exc).__name__}: {exc}",
            "duration_seconds": round(time.perf_counter() - started, 4),
        }


def _is_native_binary(path: Path) -> bool:
    if path.suffix.lower() in {".exe", ".dll", ".sys", ".ocx", ".so", ".dylib", ".elf"}:
        return True
    try:
        with path.open("rb") as stream:
            magic = stream.read(4)
        return (
            magic == b"MZ" or magic == b"\x7fELF"
            or magic in {
                b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf",
                b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe",
            }
        )
    except OSError:
        return False


def _is_pyinstaller_candidate(path: Path) -> bool:
    suffix = path.suffix.lower()
    if suffix in {".dll", ".sys", ".ocx", ".so", ".dylib"}:
        return False
    if suffix in {".exe", ".elf"}:
        return True
    try:
        with path.open("rb") as stream:
            magic = stream.read(4)
        return magic == b"MZ" or magic == b"\x7fELF"
    except OSError:
        return False


def _has_pyinstaller_cookie(path: Path) -> bool:
    try:
        size = path.stat().st_size
        if size < len(PYINSTALLER_COOKIE):
            return False
        tail_len = min(size, 1024 * 1024)
        with path.open("rb") as stream:
            stream.seek(size - tail_len)
            return PYINSTALLER_COOKIE in stream.read(tail_len)
    except OSError:
        return False


def _prioritize_binaries(
    files: list[Path],
    predicate,
    primary_process_names: list[str] | None = None,
    *,
    limit: int,
    check_pyinstaller_cookie: bool = False,
) -> list[Path]:
    preferred = {
        n.strip().lower().removesuffix(".exe")
        for n in (primary_process_names or [])
        if n and n.strip()
    }
    candidates = [p for p in files if predicate(p)]

    def _score(path: Path) -> tuple[int, int, int, int, int, str]:
        stem = path.stem.lower()
        suffix = path.suffix.lower()
        has_cookie = 0 if (check_pyinstaller_cookie and _has_pyinstaller_cookie(path)) else 1
        is_preferred = 0 if stem in preferred else 1
        is_uninstaller = 1 if any(tok in stem for tok in UNINSTALLER_TOKENS) else 0
        is_exe = 0 if suffix in {".exe", ".elf", ""} else 1
        return (has_cookie, is_preferred, is_uninstaller, is_exe, len(path.parts), str(path).lower())

    seen: set[str] = set()
    ordered: list[Path] = []
    for p in sorted(candidates, key=_score):
        key = str(p).lower()
        if key in seen:
            continue
        seen.add(key)
        ordered.append(p)
        if len(ordered) >= limit:
            break
    return ordered


def _files(directory: Path, suffixes: set[str] | None = None) -> list[Path]:
    if not directory.exists():
        return []
    return [
        path for path in directory.rglob("*")
        if path.is_file() and (suffixes is None or path.suffix.lower() in suffixes)
    ]


def _summary(
    engine_id: str,
    rows: list[dict[str, Any]],
    *,
    available: bool,
    selected: int,
    role: str,
    detected: int | None = None,
    omitted: int = 0,
    input_limit: int | None = None,
) -> dict[str, Any]:
    statuses = [row.get("status") for row in rows]
    status = (
        "unavailable" if not available else
        "not_applicable" if selected == 0 else
        "not_applicable" if statuses and all(item == "not_applicable" for item in statuses) else
        "succeeded" if "succeeded" in statuses else
        "timed_out" if statuses and all(item == "timed_out" for item in statuses) else
        "failed" if statuses and all(item == "failed" for item in statuses) else
        "partial"
    )
    if omitted and available and rows:
        status = "partial"
    return {
        "engine_id": engine_id,
        "role": role,
        "status": status,
        "inputs_detected": detected if detected is not None else selected,
        "inputs_attempted": len(rows),
        "inputs_omitted": omitted,
        "input_limit": input_limit,
        "duration_seconds": round(sum(float(row.get("duration_seconds", 0.0)) for row in rows), 4),
        "output_file_count": sum(int(row.get("output_file_count", 0)) for row in rows),
        "output_bytes": sum(int(row.get("output_bytes", 0)) for row in rows),
        "results": rows,
    }


def _row_status(run: dict[str, Any], has_output: bool) -> str:
    if run.get("status") == "timed_out":
        return "timed_out"
    if run.get("status") == "failed":
        return "failed"
    if run.get("return_code") == 0 and has_output:
        return "succeeded"
    if run.get("return_code") != 0 and not has_output:
        return "failed"
    return "partial"


def run_additional_engines(
    files: list[Path],
    output_dir: Path,
    tools: dict[str, Any],
    *,
    native: bool = False,
    primary_process_names: list[str] | None = None,
    max_engine_inputs: int = 1000,
    max_native_inputs: int = 12,
) -> dict[str, Any]:
    """Run six complementary engine adapters with explicit per-family input budgets."""
    if not 1 <= max_engine_inputs <= 10000:
        raise ValueError("max_engine_inputs must be between 1 and 10000")
    if not 1 <= max_native_inputs <= 1000:
        raise ValueError("max_native_inputs must be between 1 and 1000")
    output_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, Any] = {}

    # 1. Apktool: Android resources, binary XML and smali (complements JADX Java output).
    apk_all = [path for path in files if path.suffix.lower() == ".apk"]
    apk_candidates = apk_all[:max_engine_inputs]
    rows: list[dict[str, Any]] = []
    for index, source in enumerate(apk_candidates if tools.get("apktool") else []):
        target = output_dir / "apktool" / f"{index + 1:02d}-{_slug(source.stem)}"
        target.mkdir(parents=True, exist_ok=True)
        run = _run([tools["apktool"], "d", "-f", "-o", str(target), str(source)], timeout=600)
        emitted = _files(target)
        smali_count = len(_files(target, {".smali"}))
        rows.append({
            "input": str(source),
            "status": _row_status(run, bool(emitted)),
            "return_code": run.get("return_code"),
            "duration_seconds": run["duration_seconds"],
            "output": str(target),
            "output_file_count": len(emitted),
            "output_bytes": sum(path.stat().st_size for path in emitted),
            "smali_file_count": smali_count,
            "stderr": run.get("stderr", ""),
        })
    results["apktool"] = _summary(
        "apktool", rows, available=bool(tools.get("apktool")), selected=len(apk_candidates),
        detected=len(apk_all), omitted=len(apk_all) - len(apk_candidates), input_limit=max_engine_inputs,
        role="android_resource_and_smali_decoder",
    )

    # 2. Procyon: an independent Java decompiler for JVM artifacts.
    java_all = [path for path in files if path.suffix.lower() in {".jar", ".class"}]
    java_candidates = java_all[:max_engine_inputs]
    rows = []
    for index, source in enumerate(java_candidates if tools.get("procyon") and tools.get("java") else []):
        target = output_dir / "procyon" / f"{index + 1:02d}-{_slug(source.stem)}"
        target.mkdir(parents=True, exist_ok=True)
        if source.suffix.lower() == ".jar":
            command = [tools["java"], "-jar", tools["procyon"], "-jar", str(source), "-o", str(target)]
            run = _run(command, timeout=300)
            emitted = _files(target, {".java"})
        else:
            run = _run([tools["java"], "-jar", tools["procyon"], str(source)], timeout=180)
            output_file = target / f"{_slug(source.stem)}.java"
            if run.get("return_code") == 0 and run.get("stdout", "").strip():
                output_file.write_text(run["stdout"], encoding="utf-8")
            emitted = [output_file] if output_file.is_file() and output_file.stat().st_size else []
        rows.append({
            "input": str(source),
            "status": _row_status(run, bool(emitted)),
            "return_code": run.get("return_code"),
            "duration_seconds": run["duration_seconds"],
            "output": str(target),
            "output_file_count": len(emitted),
            "output_bytes": sum(path.stat().st_size for path in emitted),
            "stderr": run.get("stderr", ""),
        })
    results["procyon"] = _summary(
        "procyon", rows, available=bool(tools.get("procyon") and tools.get("java")),
        selected=len(java_candidates), detected=len(java_all), omitted=len(java_all) - len(java_candidates),
        input_limit=max_engine_inputs, role="jvm_java_decompiler_alternative",
    )

    # 3. PyLingual: alternative CPython bytecode reconstruction pipeline.
    from .source_recovery import check_python_syntax, detect_pyc_version
    pyc_all = [path for path in files if path.suffix.lower() == ".pyc"]
    pyc_candidates = pyc_all[:max_engine_inputs]
    rows = []
    for index, source in enumerate(pyc_candidates if tools.get("pylingual") else []):
        pyc_meta = detect_pyc_version(source)
        target = output_dir / "pylingual" / f"{index + 1:02d}-{_slug(source.stem)}"
        target.mkdir(parents=True, exist_ok=True)
        run = _run([tools["pylingual"], "--quiet", "--out-dir", str(target), str(source)], timeout=900)
        emitted = _files(target, {".py"})
        syntax_valid = False
        syntax_error: str | None = None
        if emitted:
            try:
                sample_text = emitted[0].read_text(encoding="utf-8", errors="replace")
                syntax_valid, syntax_error = check_python_syntax(sample_text)
            except OSError as exc:
                syntax_error = str(exc)
        rows.append({
            "input": str(source),
            "status": _row_status(run, bool(emitted)),
            "return_code": run.get("return_code"),
            "duration_seconds": run["duration_seconds"],
            "pyc_magic": pyc_meta.get("pyc_magic"),
            "bytecode_version": pyc_meta.get("bytecode_version"),
            "syntax_valid": syntax_valid,
            "syntax_error": syntax_error,
            "output": str(target),
            "output_file_count": len(emitted),
            "output_bytes": sum(path.stat().st_size for path in emitted),
            "stderr": run.get("stderr", ""),
        })
    results["pylingual"] = _summary(
        "pylingual", rows, available=bool(tools.get("pylingual")),
        selected=len(pyc_candidates), detected=len(pyc_all), omitted=len(pyc_all) - len(pyc_candidates),
        input_limit=max_engine_inputs, role="python_bytecode_decompiler_alternative",
    )
    results["pylingual"]["syntax_valid_count"] = sum(1 for row in rows if row.get("syntax_valid"))

    # 4. PyInstaller Extractor NG (prioritizes MEI cookie and primary app EXEs).
    pyinstaller_detected = sum(1 for path in files if _is_pyinstaller_candidate(path))
    pyinstaller_candidates = _prioritize_binaries(
        files, _is_pyinstaller_candidate, primary_process_names,
        limit=max_engine_inputs, check_pyinstaller_cookie=True,
    )
    rows = []
    for index, source in enumerate(pyinstaller_candidates if tools.get("pyinstxtractor-ng") else []):
        stage = output_dir / "pyinstxtractor-ng" / f"{index + 1:02d}-{_slug(source.stem)}"
        stage.mkdir(parents=True, exist_ok=True)
        staged_input = stage / source.name
        try:
            shutil.copy2(source, staged_input)
            run = _run([tools["pyinstxtractor-ng"], str(staged_input)], timeout=360, cwd=stage)
            extracted = stage / f"{source.name}_extracted"
            emitted = _files(extracted)
            pyc_count = len(_files(extracted, {".pyc"}))
            status = (
                "succeeded" if run.get("return_code") == 0 and emitted else
                "not_applicable" if not emitted and run.get("status") not in {"timed_out", "failed"} else
                _row_status(run, bool(emitted))
            )
            rows.append({
                "input": str(source),
                "status": status,
                "return_code": run.get("return_code"),
                "duration_seconds": run["duration_seconds"],
                "output": str(extracted) if extracted.is_dir() else str(stage),
                "output_file_count": len(emitted),
                "output_bytes": sum(path.stat().st_size for path in emitted),
                "pyc_file_count": pyc_count,
                "stderr": run.get("stderr", ""),
            })
        except OSError as exc:
            rows.append({
                "input": str(source), "status": "failed", "return_code": None,
                "duration_seconds": 0.0, "output_file_count": 0, "output_bytes": 0, "error": str(exc),
            })
    results["pyinstxtractor-ng"] = _summary(
        "pyinstxtractor-ng", rows, available=bool(tools.get("pyinstxtractor-ng")),
        selected=len(pyinstaller_candidates), detected=pyinstaller_detected,
        omitted=pyinstaller_detected - len(pyinstaller_candidates), input_limit=max_engine_inputs,
        role="pyinstaller_package_extractor",
    )

    # Feed newly extracted PyInstaller .pyc files into both Python decompilers.
    extracted_pyc = [
        path for row in rows if row.get("status") == "succeeded" and row.get("output")
        for path in _files(Path(row["output"]), {".pyc"})
    ]
    if extracted_pyc:
        extracted_pyc_all = extracted_pyc
        extracted_pyc_selected = extracted_pyc_all[:max_engine_inputs]
        pycdc_rows = []
        for index, source in enumerate(extracted_pyc_selected):
            target = output_dir / "pycdc-pyinstaller" / f"{index + 1:02d}-{_slug(source.stem)}.py"
            run = (
                _run([tools["pycdc"], str(source)], timeout=180)
                if tools.get("pycdc")
                else {"return_code": None, "status": "unavailable", "duration_seconds": 0.0}
            )
            wrote = bool(run.get("return_code") == 0 and run.get("stdout", "").strip())
            if wrote:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(run["stdout"], encoding="utf-8")
            pycdc_rows.append({
                "input": str(source),
                "status": _row_status(run, wrote) if tools.get("pycdc") else "unavailable",
                "return_code": run.get("return_code"),
                "duration_seconds": run["duration_seconds"],
                "output": str(target) if wrote else None,
                "output_file_count": int(wrote),
                "output_bytes": target.stat().st_size if wrote else 0,
            })
        results["pycdc-pyinstaller"] = _summary(
            "pycdc-pyinstaller", pycdc_rows, available=bool(tools.get("pycdc")),
            selected=len(extracted_pyc_selected), detected=len(extracted_pyc_all),
            omitted=len(extracted_pyc_all) - len(extracted_pyc_selected), input_limit=max_engine_inputs,
            role="python_bytecode_decompiler_on_pyinstaller_payload",
        )
        pylingual_rows = []
        for index, source in enumerate(extracted_pyc_selected):
            target = output_dir / "pylingual-pyinstaller" / f"{index + 1:02d}-{_slug(source.stem)}"
            target.mkdir(parents=True, exist_ok=True)
            run = (
                _run([tools["pylingual"], "--quiet", "--out-dir", str(target), str(source)], timeout=900)
                if tools.get("pylingual")
                else {"return_code": None, "status": "unavailable", "duration_seconds": 0.0}
            )
            emitted = _files(target, {".py"})
            pylingual_rows.append({
                "input": str(source),
                "status": _row_status(run, bool(emitted)) if tools.get("pylingual") else "unavailable",
                "return_code": run.get("return_code"),
                "duration_seconds": run["duration_seconds"],
                "output": str(target),
                "output_file_count": len(emitted),
                "output_bytes": sum(path.stat().st_size for path in emitted),
            })
        results["pylingual-pyinstaller"] = _summary(
            "pylingual-pyinstaller", pylingual_rows, available=bool(tools.get("pylingual")),
            selected=len(extracted_pyc_selected), detected=len(extracted_pyc_all),
            omitted=len(extracted_pyc_all) - len(extracted_pyc_selected), input_limit=max_engine_inputs,
            role="pylingual_on_pyinstaller_payload",
        )

    # 5. angr: control-flow graph and bounded function pseudocode in a child process.
    native_detected = sum(1 for path in files if _is_native_binary(path))
    native_candidates = _prioritize_binaries(
        files, _is_native_binary, primary_process_names, limit=max_native_inputs
    )
    rows = []
    if native and tools.get("angr"):
        script = r'''
import json, pathlib, sys, traceback
source = pathlib.Path(sys.argv[1])
out = pathlib.Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
payload = {"input": str(source), "functions": [], "errors": [], "function_count": 0}
try:
    import angr
    project = angr.Project(str(source), auto_load_libs=False)
    cfg = project.analyses.CFGFast(normalize=True, data_references=False)
    functions = sorted(cfg.kb.functions.values(), key=lambda item: item.addr)[:5000]
    payload["function_count"] = len(cfg.kb.functions)
    payload["architecture"] = str(project.arch)
    payload["entry"] = hex(project.entry)
    emitted = 0
    attempted = 0
    skipped_large = 0
    for function in functions:
        block_count = len(function.block_addrs_set) if function.block_addrs_set else 0
        row = {"name": function.name, "address": hex(function.addr), "size": function.size, "blocks": block_count}
        if (function.size and function.size > 65536) or block_count > 256:
            row["decompilation_status"] = "skipped_large"
            skipped_large += 1
        elif attempted < 120 and emitted < 80:
            try:
                attempted += 1
                decomp = project.analyses.Decompiler(function, cfg=cfg.model, fail_fast=False)
                if decomp.codegen and decomp.codegen.text:
                    safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in function.name)[:60]
                    target = out / (hex(function.addr)[2:] + "-" + safe + ".c")
                    code = decomp.codegen.text[:20000]
                    target.write_text(code, encoding="utf-8", errors="replace")
                    row["pseudocode_file"] = str(target)
                    row["pseudocode_truncated"] = len(decomp.codegen.text) > 20000
                    row["decompilation_status"] = "succeeded"
                    emitted += 1
                else:
                    row["decompilation_status"] = "no_pseudocode"
            except Exception as ex:
                row["decompilation_status"] = "failed"
                row["decompiler_error"] = type(ex).__name__ + ": " + str(ex)[:300]
        else:
            row["decompilation_status"] = "decompilation_limit_reached"
        payload["functions"].append(row)
    payload["decompilation_attempted"] = attempted
    payload["functions_skipped_large"] = skipped_large
    payload["pseudocode_files_written"] = emitted
except Exception as ex:
    payload["errors"].append(type(ex).__name__ + ": " + str(ex)[:1000])
    payload["traceback_tail"] = traceback.format_exc()[-4000:]
(out / "angr-analysis.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
'''
        for index, source in enumerate(native_candidates):
            target = output_dir / "angr" / f"{index + 1:02d}-{_slug(source.stem)}"
            target.mkdir(parents=True, exist_ok=True)
            run = _run([sys.executable, "-c", script, str(source), str(target)], timeout=600)
            emitted = _files(target, {".c"})
            report = target / "angr-analysis.json"
            try:
                analysis = json.loads(report.read_text(encoding="utf-8")) if report.is_file() else {}
            except (OSError, json.JSONDecodeError):
                analysis = {}
            cfg_functions = int(analysis.get("function_count", 0) or 0)
            analysis_errors = analysis.get("errors", [])
            if run.get("status") == "timed_out":
                status = "timed_out"
            elif run.get("return_code") == 0 and report.is_file() and cfg_functions > 0:
                status = "succeeded"
            elif analysis_errors and cfg_functions == 0:
                status = "failed"
            else:
                status = _row_status(run, bool(emitted))
            rows.append({
                "input": str(source),
                "status": status,
                "return_code": run.get("return_code"),
                "duration_seconds": run["duration_seconds"],
                "output": str(target),
                "output_file_count": len(emitted) + int(report.is_file()),
                "output_bytes": sum(path.stat().st_size for path in emitted) + (report.stat().st_size if report.is_file() else 0),
                "function_count": cfg_functions,
                "decompilation_attempted": int(analysis.get("decompilation_attempted", 0) or 0),
                "pseudocode_file_count": len(emitted),
                "errors": analysis_errors,
                "stderr": run.get("stderr", ""),
            })
    results["angr"] = _summary(
        "angr", rows, available=bool(tools.get("angr")), selected=len(native_candidates) if native else 0,
        detected=native_detected if native else 0,
        omitted=max(0, native_detected - len(native_candidates)) if native else 0,
        input_limit=max_native_inputs, role="native_cfg_symbolic_and_pseudocode_analysis",
    )
    if not native:
        results["angr"]["status"] = "not_requested"

    # 6. Reko: a second native decompiler with an independent analysis pipeline.
    # Reko writes <input>.reko/ beside the input file, so stage a disposable copy
    # inside target to keep the application directory strictly read-only.
    rows = []
    if native and tools.get("reko"):
        for index, source in enumerate(native_candidates):
            target = output_dir / "reko" / f"{index + 1:02d}-{_slug(source.stem)}"
            target.mkdir(parents=True, exist_ok=True)
            staged_input = target / source.name
            try:
                shutil.copy2(source, staged_input)
                run = _run([tools["reko"], "decompile", str(staged_input)], timeout=900, cwd=target)
            except OSError as exc:
                rows.append({
                    "input": str(source), "status": "failed", "return_code": None,
                    "duration_seconds": 0.0, "output": str(target),
                    "output_file_count": 0, "output_bytes": 0, "c_source_count": 0,
                    "transcript": None, "error": str(exc),
                })
                continue
            finally:
                try:
                    if staged_input.exists():
                        staged_input.unlink()
                except OSError:
                    pass
            emitted = _files(target, {".c", ".h"})
            transcript = None
            if run.get("stdout", "").strip():
                transcript = target / "reko-output.txt"
                transcript.write_text(run["stdout"], encoding="utf-8", errors="replace")
            has_output = bool(emitted or transcript)
            rows.append({
                "input": str(source),
                "status": _row_status(run, has_output),
                "return_code": run.get("return_code"),
                "duration_seconds": run["duration_seconds"],
                "output": str(target),
                "output_file_count": len(emitted) + int(transcript is not None),
                "output_bytes": sum(path.stat().st_size for path in emitted) + (transcript.stat().st_size if transcript else 0),
                "c_source_count": len(emitted),
                "transcript": str(transcript) if transcript else None,
                "note": "Reko runs against a disposable staged copy so its <name>.reko output never mutates the target install.",
                "stderr": run.get("stderr", ""),
            })
    results["reko"] = _summary(
        "reko", rows, available=bool(tools.get("reko")), selected=len(native_candidates) if native else 0,
        detected=native_detected if native else 0,
        omitted=max(0, native_detected - len(native_candidates)) if native else 0,
        input_limit=max_native_inputs, role="native_multi_architecture_decompiler",
    )
    if not native:
        results["reko"]["status"] = "not_requested"
    return results
