#!/usr/bin/env python3
"""Batch ReverseLens APK analyzer with scratch isolation, raw pruning, and resume support."""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import re
import shutil
import sys
import time
import uuid
import zipfile
import tarfile
from pathlib import Path

WORKER_ROOT = Path(__file__).resolve().parents[1] / "worker"
if str(WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKER_ROOT))

from reverselens_worker.android_runtime import classify_android_apk, compatibility  # noqa: E402
from reverselens_worker.engine_runner import ADAPTER_VERSION, TOOL_VERSIONS, execute  # noqa: E402
from reverselens_worker.normalizer import _SECRET_VALUE  # noqa: E402
from reverselens_worker.security import inventory_files, sha256_file  # noqa: E402

CORE_APK_ENGINES = [
    "apkid", "androguard", "apkleaks", "apkeditor", "apktool", "jadx", "hermes-dec",
]
NATIVE_SPECIALIST_ENGINES = ["ghidra", "blutter"]
DEFAULT_ENGINES = CORE_APK_ENGINES + NATIVE_SPECIALIST_ENGINES
OPTIONAL_ENGINES = ["bundletool", "exodus-standalone", "mobsf"]
ALL_ANDROID_ENGINES = DEFAULT_ENGINES + OPTIONAL_ENGINES
INTEGRATED_ENGINES = DEFAULT_ENGINES


def slugify_apk_name(filename: str) -> str:
    stem = Path(filename).stem
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")
    return slug or "apk_target"


def write_json(path: Path, data: object, *, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        text = json.dumps(data, separators=(",", ":"), sort_keys=True)
    else:
        text = json.dumps(data, indent=2, sort_keys=True)
    path.write_text(text, encoding="utf-8")


def copy_if_file(src: Path, dst: Path, max_bytes: int | None = None) -> bool:
    if not src.is_file():
        return False
    size = src.stat().st_size
    if max_bytes is not None and size > max_bytes:
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return True


def _safe_archive_filter(member: tarfile.TarInfo):
    # Do not preserve symlinks or special files from tool output.
    if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
        return None
    return member


def _write_json_gz(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, separators=(",", ":"), sort_keys=True).encode("utf-8")
    with gzip.open(path, "wb", compresslevel=6) as handle:
        handle.write(raw)


def _write_redacted_text_copy(src: Path, dst: Path, max_bytes: int | None = None) -> bool:
    if not src.is_file():
        return False
    if max_bytes is not None and src.stat().st_size > max_bytes:
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    text = src.read_text(encoding="utf-8", errors="replace")
    dst.write_text(_SECRET_VALUE.sub("[REDACTED_CANDIDATE]", text), encoding="utf-8")
    return True


def _retain_compact_raw(engine_id: str, scratch_engine_dir: Path, final_engine_dir: Path) -> list[str]:
    notes: list[str] = []
    logs_src = scratch_engine_dir / "logs"
    if logs_src.is_dir():
        for log_file in logs_src.rglob("*"):
            if log_file.is_file():
                rel = log_file.relative_to(logs_src)
                _write_redacted_text_copy(log_file, final_engine_dir / "logs" / rel)

    raw_src = scratch_engine_dir / "raw"
    raw_dst = final_engine_dir / "raw"
    raw_dst.mkdir(parents=True, exist_ok=True)
    copy_if_file(raw_src / "android-runtime-profile.json", raw_dst / "android-runtime-profile.json")

    if engine_id == "androguard":
        _write_redacted_text_copy(raw_src / "analysis" / "androguard-summary.json",
                                  raw_dst / "analysis" / "androguard-summary.json")
    elif engine_id == "apkid":
        if not _write_redacted_text_copy(raw_src / "apkid-summary.json", raw_dst / "apkid-summary.json"):
            matches_src = raw_src / "matches"
            if matches_src.is_dir():
                for candidate in matches_src.rglob("*"):
                    if candidate.is_file() and candidate.stat().st_size <= 5 * 1024 * 1024:
                        try:
                            parsed = json.loads(candidate.read_text(encoding="utf-8", errors="replace"))
                            write_json(raw_dst / "apkid-summary.json", parsed)
                            break
                        except (OSError, json.JSONDecodeError):
                            pass
    elif engine_id == "apkleaks":
        src = raw_src / "apkleaks" / "results.json"
        if src.is_file() and not _write_redacted_text_copy(src, raw_dst / "apkleaks" / "results.json", max_bytes=15 * 1024 * 1024):
            notes.append(f"Skipped retaining raw results.json ({src.stat().st_size} bytes > 15 MiB limit).")
    elif engine_id == "apktool":
        _write_redacted_text_copy(raw_src / "decoded" / "AndroidManifest.xml", raw_dst / "decoded" / "AndroidManifest.xml")
        _write_redacted_text_copy(raw_src / "decoded" / "apktool.yml", raw_dst / "decoded" / "apktool.yml")
        notes.append("Compact retention: pruned raw Smali and res/ assets after normalization; full index kept in raw-output-index.json.gz.")
    elif engine_id == "apkeditor":
        for rel in (
            "apkeditor/decoded-xml/AndroidManifest.xml",
            "apkeditor/decoded-json/AndroidManifest.json",
            "apkeditor/decoded/AndroidManifest.xml",
        ):
            _write_redacted_text_copy(raw_src / rel, raw_dst / rel)
        notes.append("Compact retention: pruned raw APKEditor decoded XML/JSON trees after normalization; full index kept in raw-output-index.json.gz.")
    elif engine_id == "jadx":
        _write_redacted_text_copy(raw_src / "decompiled" / "resources" / "AndroidManifest.xml",
                                  raw_dst / "decompiled" / "resources" / "AndroidManifest.xml")
        notes.append("Compact retention: pruned raw JADX decompiled .java and resource trees after normalization; full index kept in raw-output-index.json.gz.")
    elif engine_id == "hermes-dec":
        for fname in ("bundle.hasm", "bundle.pseudo.js"):
            src = raw_src / "hermes" / fname
            if src.is_file():
                gz_dst = raw_dst / "hermes" / f"{fname}.gz"
                gz_dst.parent.mkdir(parents=True, exist_ok=True)
                with src.open("rb") as fin, gzip.open(gz_dst, "wb", compresslevel=6) as fout:
                    shutil.copyfileobj(fin, fout, length=1024 * 1024)
                if gz_dst.stat().st_size > 15 * 1024 * 1024:
                    gz_dst.unlink(missing_ok=True)
                    notes.append(f"Skipped retaining {fname}.gz (> 15 MiB compressed limit).")
                else:
                    notes.append(f"Retained gzip-compressed {fname}.gz.")
    return notes


def retain_engine_outputs(engine_id: str, scratch_engine_dir: Path, final_engine_dir: Path,
                          result: dict, raw_retention: str = "archive") -> dict:
    """Preserve raw output, logs and generated graphs according to raw_retention."""
    if raw_retention not in {"archive", "directory", "compact"}:
        raise ValueError("raw_retention must be archive, directory, or compact")
    if final_engine_dir.exists():
        shutil.rmtree(final_engine_dir)
    final_engine_dir.mkdir(parents=True, exist_ok=True)

    compact_notes: list[str] = []
    if raw_retention == "archive":
        archive_path = final_engine_dir / "raw-output.tar.gz"
        with tarfile.open(archive_path, mode="w:gz", compresslevel=1) as archive:
            for name in ("raw", "logs", "graphs"):
                source = scratch_engine_dir / name
                if source.exists() and not source.is_symlink():
                    archive.add(source, arcname=name, recursive=True, filter=_safe_archive_filter)
    elif raw_retention == "directory":
        for name in ("raw", "logs", "graphs"):
            source = scratch_engine_dir / name
            if source.is_dir() and not source.is_symlink():
                shutil.copytree(source, final_engine_dir / name, symlinks=False, dirs_exist_ok=True)
    else:
        compact_notes = _retain_compact_raw(engine_id, scratch_engine_dir, final_engine_dir)

    obs_src = scratch_engine_dir / "normalized-observations.json"
    obs_filename = "normalized-observations.json.gz" if raw_retention == "compact" else "normalized-observations.json"
    if obs_src.is_file():
        obs_data = json.loads(obs_src.read_text(encoding="utf-8"))
        if raw_retention == "compact":
            _write_json_gz(final_engine_dir / obs_filename, obs_data)
        else:
            write_json(final_engine_dir / obs_filename, obs_data, compact=True)

    result_path = scratch_engine_dir / "engine-result.json"
    original = json.loads(result_path.read_text(encoding="utf-8")) if result_path.is_file() else dict(result or {})
    raw_index = {
        "schema_version": "1.0.0",
        "engine_id": engine_id,
        "files": original.get("artifacts", []),
        "note": "Per-file SHA-256 and size inventory recorded before raw output compression/pruning.",
    }
    index_filename = "raw-output-index.json.gz" if raw_retention == "compact" else "raw-output-index.json"
    if raw_retention == "compact":
        _write_json_gz(final_engine_dir / index_filename, raw_index)
    else:
        write_json(final_engine_dir / index_filename, raw_index, compact=True)

    inventory = inventory_files(final_engine_dir)
    retained_bytes = sum(item["size_bytes"] for item in inventory)
    pruned = {key: value for key, value in original.items() if key != "artifacts"}
    pruned["raw_output_bytes"] = original.get("output_bytes", 0)
    pruned["raw_artifact_count"] = original.get("artifact_count", 0)
    pruned["raw_retention"] = raw_retention
    pruned["raw_archive"] = "raw-output.tar.gz" if raw_retention == "archive" else None
    pruned["raw_artifact_index"] = index_filename
    pruned["observations_file"] = obs_filename
    pruned["retained_bytes"] = retained_bytes
    pruned["retained_artifact_count"] = len(inventory)
    pruned["retained_artifacts"] = inventory
    pruned["retention_notes"] = compact_notes or [
        "Complete raw tool output, logs and generated graphs are retained; no source/resource tree pruning is performed."
    ]
    write_json(final_engine_dir / "engine-result.json", pruned)
    return pruned


def cleanup_temp_leaks() -> None:
    """Clean temporary directories created by external tools (e.g. apkleaks) in /tmp and /var/tmp."""
    for tmp in (Path("/tmp"), Path("/var/tmp")):
        for pattern in ("apkleaks-*", "jadx-*"):
            for item in tmp.glob(pattern):
                try:
                    if item.is_dir():
                        shutil.rmtree(item, ignore_errors=True)
                    else:
                        item.unlink(missing_ok=True)
                except OSError:
                    pass


def record_unselected_engines(final_apk_dir: Path, selected_engines: list[str],
                             apk_sha256: str, run_id: str) -> dict[str, dict]:
    """Record engines omitted by the caller without pretending they were executed."""
    records: dict[str, dict] = {}
    for engine_id in ALL_ANDROID_ENGINES:
        if engine_id in selected_engines:
            continue
        engine_dir = final_apk_dir / "engines" / engine_id
        if engine_dir.exists():
            shutil.rmtree(engine_dir)
        engine_dir.mkdir(parents=True, exist_ok=True)
        warnings = ["Engine was not selected for this batch run."]
        result = {
            "schema_version": "1.0.0",
            "execution_id": str(uuid.uuid4()),
            "run_id": run_id,
            "engine_id": engine_id,
            "engine_version": TOOL_VERSIONS.get(engine_id, "unknown"),
            "adapter_version": ADAPTER_VERSION,
            "input_sha256": apk_sha256,
            "status": "not_selected",
            "exit_code": None,
            "duration_ms": 0,
            "cpu_time_ms": 0,
            "peak_rss_bytes": 0,
            "output_bytes": 0,
            "output_file_count": 0,
            "observation_count": 0,
            "warnings": warnings,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        write_json(engine_dir / "engine-result.json", result)
        records[engine_id] = {
            "status": "not_selected",
            "adapter_version": ADAPTER_VERSION,
            "engine_version": result["engine_version"],
            "duration_ms": 0,
            "observation_count": 0,
            "raw_output_bytes": 0,
            "raw_artifact_count": 0,
            "retained_bytes": 0,
            "warnings": warnings,
        }
    return records


def analyze_single_apk(
    apk_path: Path,
    source_label: str,
    apk_slug: str,
    output_dir: Path,
    scratch_dir: Path,
    engines: list[str],
    delete_apk: bool,
    force: bool,
    raw_retention: str = "archive",
) -> dict:
    final_apk_dir = output_dir / apk_slug
    manifest_path = final_apk_dir / "run-manifest.json"

    free_bytes = shutil.disk_usage(output_dir).free
    if free_bytes < 150 * 1024 * 1024:
        raise RuntimeError(f"Insufficient free space in {output_dir}: {free_bytes / (1024*1024):.1f} MiB remaining")

    started = time.monotonic()
    run_id = f"run-{uuid.uuid4().hex[:12]}"
    apk_sha256 = sha256_file(apk_path)
    apk_size = apk_path.stat().st_size
    profile = classify_android_apk(apk_path)

    final_apk_dir.mkdir(parents=True, exist_ok=True)
    write_json(final_apk_dir / "android-runtime-profile.json", profile.to_dict())

    apk_scratch = scratch_dir / apk_slug
    if apk_scratch.exists():
        shutil.rmtree(apk_scratch, ignore_errors=True)
    (apk_scratch / "input").mkdir(parents=True, exist_ok=True)
    scratch_apk = apk_scratch / "input" / apk_path.name
    shutil.copy2(apk_path, scratch_apk)

    engine_summaries: dict[str, dict] = {}
    print(f"[RUN]  {apk_path.name} ({apk_size / (1024*1024):.2f} MiB) | runtimes={list(profile.runtime_families)} | out={apk_slug}")

    for engine_id in engines:
        final_engine_dir = final_apk_dir / "engines" / engine_id
        existing_res_path = final_engine_dir / "engine-result.json"
        if not force and existing_res_path.is_file():
            try:
                existing_res = json.loads(existing_res_path.read_text(encoding="utf-8"))
                if (
                    existing_res.get("input_sha256") == apk_sha256
                    and existing_res.get("adapter_version") == ADAPTER_VERSION
                    and existing_res.get("engine_version") == TOOL_VERSIONS.get(engine_id, "unknown")
                    and existing_res.get("status") in {"succeeded", "incompatible"}
                    and not existing_res.get("normalization", {}).get("truncated", False)
                    and existing_res.get("raw_retention") == raw_retention
                    and (
                        (raw_retention == "archive" and (final_engine_dir / "raw-output.tar.gz").is_file())
                        or (raw_retention == "directory" and (final_engine_dir / "raw").is_dir())
                        or (raw_retention == "compact" and (final_engine_dir / "normalized-observations.json.gz").is_file())
                    )
                ):
                    engine_summaries[engine_id] = {
                        "status": existing_res.get("status"),
                        "adapter_version": existing_res.get("adapter_version"),
                        "engine_version": existing_res.get("engine_version"),
                        "exit_code": existing_res.get("exit_code"),
                        "duration_ms": existing_res.get("duration_ms", 0),
                        "observation_count": existing_res.get("observation_count", 0),
                        "normalization": existing_res.get("normalization", {}),
                        "termination": existing_res.get("termination"),
                        "raw_output_bytes": existing_res.get("raw_output_bytes", 0),
                        "raw_artifact_count": existing_res.get("raw_artifact_count", 0),
                        "retained_bytes": existing_res.get("retained_bytes", 0),
                        "warnings": existing_res.get("warnings", []),
                    }
                    print(f"       - {engine_id:10s}: status={existing_res.get('status'):12s} (resumed)")
                    continue
            except (OSError, json.JSONDecodeError):
                pass

        # A failed rerun must not leave an old success archive beside the new failure.
        if final_engine_dir.exists():
            shutil.rmtree(final_engine_dir)
        exec_id = f"{apk_slug}-{engine_id}-{uuid.uuid4().hex[:8]}"
        rel_out = f"engines/{engine_id}"
        job = {
            "executionId": exec_id,
            "runId": run_id,
            "engineId": engine_id,
            "inputFormat": "apk",
            "inputPath": f"input/{apk_path.name}",
            "inputSha256": apk_sha256,
            "outputDirectory": rel_out,
        }
        t0 = time.monotonic()
        try:
            result = execute(job, apk_scratch)
            elapsed_ms = int((time.monotonic() - t0) * 1000)

            scratch_engine_dir = apk_scratch / rel_out
            pruned = retain_engine_outputs(engine_id, scratch_engine_dir, final_engine_dir, result, raw_retention)
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            scratch_engine_dir = apk_scratch / rel_out
            fallback = {
                "schema_version": "1.0.0",
                "execution_id": exec_id,
                "run_id": run_id,
                "engine_id": engine_id,
                "engine_version": TOOL_VERSIONS.get(engine_id, "unknown"),
                "adapter_version": ADAPTER_VERSION,
                "input_sha256": apk_sha256,
                "status": "failed",
                "exit_code": 1,
                "duration_ms": elapsed_ms,
                "observation_count": 0,
                "output_bytes": 0,
                "artifact_count": 0,
                "warnings": [f"Batch runner caught {type(exc).__name__}: {exc}"],
            }
            if scratch_engine_dir.is_dir():
                try:
                    pruned = retain_engine_outputs(
                        engine_id, scratch_engine_dir, final_engine_dir, fallback, raw_retention
                    )
                    pruned["status"] = "failed"
                    pruned["exit_code"] = 1
                    pruned.setdefault("warnings", []).extend(fallback["warnings"])
                    write_json(final_engine_dir / "engine-result.json", pruned)
                except Exception as retention_exc:
                    final_engine_dir.mkdir(parents=True, exist_ok=True)
                    pruned = {
                        **fallback,
                        "retained_bytes": 0,
                        "raw_output_bytes": 0,
                        "raw_artifact_count": 0,
                        "warnings": fallback["warnings"] + [
                            f"Could not retain partial raw output: {type(retention_exc).__name__}: {retention_exc}"
                        ],
                    }
                    write_json(final_engine_dir / "engine-result.json", pruned)
            else:
                final_engine_dir.mkdir(parents=True, exist_ok=True)
                pruned = {**fallback, "retained_bytes": 0, "raw_output_bytes": 0, "raw_artifact_count": 0}
                write_json(final_engine_dir / "engine-result.json", pruned)

        # Immediately prune scratch output of this engine before next engine runs.
        shutil.rmtree(apk_scratch / rel_out, ignore_errors=True)
        cleanup_temp_leaks()

        engine_summaries[engine_id] = {
            "status": pruned.get("status"),
            "adapter_version": pruned.get("adapter_version"),
            "engine_version": pruned.get("engine_version"),
            "exit_code": pruned.get("exit_code"),
            "duration_ms": pruned.get("duration_ms", elapsed_ms),
            "observation_count": pruned.get("observation_count", 0),
            "normalization": pruned.get("normalization", {}),
            "termination": pruned.get("termination"),
            "raw_output_bytes": pruned.get("raw_output_bytes", 0),
            "raw_artifact_count": pruned.get("raw_artifact_count", 0),
            "retained_bytes": pruned.get("retained_bytes", 0),
            "warnings": pruned.get("warnings", []),
        }
        print(
            f"       - {engine_id:10s}: status={pruned.get('status'):12s} "
            f"obs={pruned.get('observation_count', 0):5d} "
            f"raw={pruned.get('raw_output_bytes', 0)/(1024*1024):6.2f}MiB "
            f"kept={pruned.get('retained_bytes', 0)/(1024*1024):5.2f}MiB "
            f"({elapsed_ms/1000:.1f}s)"
        )

    unselected = record_unselected_engines(final_apk_dir, engines, apk_sha256, run_id)
    engine_summaries.update(unselected)

    shutil.rmtree(apk_scratch, ignore_errors=True)

    total_retained = sum(v.get("retained_bytes", 0) for v in engine_summaries.values())
    manifest = {
        "schema_version": "1.0.0",
        "adapter_version": ADAPTER_VERSION,
        "completed": all(engine_summaries.get(engine_id, {}).get("status") in {"succeeded", "incompatible"} for engine_id in engines),
        "requested_engines": engines,
        "raw_retention": raw_retention,
        "run_id": run_id,
        "apk_name": apk_path.name,
        "apk_slug": apk_slug,
        "source_origin": source_label,
        "input_sha256": apk_sha256,
        "input_size_bytes": apk_size,
        "runtime_profile": profile.to_dict(),
        "engines": engine_summaries,
        "total_retained_bytes": total_retained,
        "total_duration_ms": int((time.monotonic() - started) * 1000),
        "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    write_json(manifest_path, manifest)

    # Refresh aggregate reports incrementally after every APK.
    refresh_reports(output_dir)

    batch_clean = all(
        engine_summaries.get(engine_id, {}).get("status") in {"succeeded", "incompatible"}
        for engine_id in engines
    )
    if delete_apk and apk_path.is_file() and batch_clean:
        apk_path.unlink()
        print(f"[DEL]  Deleted source APK: {apk_path.name} (freed {apk_size/(1024*1024):.1f} MiB)")
    elif delete_apk and apk_path.is_file() and not batch_clean:
        print(f"[KEEP] Retaining source APK because one or more engines failed/partial: {apk_path.name}")

    return manifest


def refresh_reports(output_dir: Path) -> list[dict]:
    all_manifests = []
    for p in sorted(output_dir.glob("*/run-manifest.json")):
        try:
            all_manifests.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            pass
    write_batch_reports(output_dir, all_manifests)
    return all_manifests


def write_batch_reports(output_dir: Path, manifests: list[dict]) -> None:
    write_json(output_dir / "batch_summary.json", {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_apks": len(manifests),
        "apks": manifests,
    })

    csv_path = output_dir / "batch_summary.csv"
    engine_cols = ALL_ANDROID_ENGINES
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "apk_name", "apk_slug", "source_origin", "input_size_bytes", "input_sha256",
            "runtime_families", "abis", "dex_count", "native_library_count",
            "total_retained_bytes", "total_duration_ms",
            *[f"{eid}_status" for eid in engine_cols],
            *[f"{eid}_obs" for eid in ALL_ANDROID_ENGINES],
            *[f"{eid}_truncated" for eid in ALL_ANDROID_ENGINES],
        ])
        for m in manifests:
            rp = m.get("runtime_profile", {})
            eng = m.get("engines", {})
            writer.writerow([
                m.get("apk_name"), m.get("apk_slug"), m.get("source_origin"),
                m.get("input_size_bytes"), m.get("input_sha256"),
                "|".join(rp.get("runtime_families", [])),
                "|".join(rp.get("abis", [])),
                rp.get("dex_count", 0),
                rp.get("native_library_count", 0),
                m.get("total_retained_bytes", 0),
                m.get("total_duration_ms", 0),
                *[eng.get(eid, {}).get("status", "missing") for eid in engine_cols],
                *[eng.get(eid, {}).get("observation_count", 0) for eid in ALL_ANDROID_ENGINES],
                *[eng.get(eid, {}).get("normalization", {}).get("truncated", False) for eid in ALL_ANDROID_ENGINES],
            ])

    lines = [
        "# ReverseLens Batch APK Analysis Report",
        "",
        f"- **Total APKs processed:** {len(manifests)}",
        f"- **Generated at:** {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        "",
        "| APK | Size (MiB) | Runtimes | " + " | ".join(ALL_ANDROID_ENGINES) + " | Kept (MiB) |",
        "|---|---:|---|" + "|".join(["---"] * len(ALL_ANDROID_ENGINES)) + "|---:|",
    ]
    for m in manifests:
        rp = m.get("runtime_profile", {})
        eng = m.get("engines", {})
        lines.append(
            f"| {m.get('apk_name')} | {m.get('input_size_bytes', 0)/(1024*1024):.1f} | "
            f"{', '.join(rp.get('runtime_families', []))} | "
            + " | ".join(str(eng.get(eid, {}).get("status", "-")) for eid in ALL_ANDROID_ENGINES)
            + f" | {m.get('total_retained_bytes', 0)/(1024*1024):.2f} |"
        )
    (output_dir / "BATCH_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--scratch-dir", default=Path("/var/tmp/reverselens_batch_scratch"), type=Path)
    parser.add_argument("--source-dir", type=Path, help="Directory of uncompressed .apk files")
    parser.add_argument("--archives", nargs="*", type=Path, default=[], help="Compressed .zip archives containing .apk files")
    parser.add_argument("--delete-apk", action="store_true", help="Delete uncompressed .apk after successful run")
    parser.add_argument("--force", action="store_true", help="Re-run even if run-manifest.json exists")
    parser.add_argument("--limit", type=int, default=0, help="Optional max number of APKs to process in this run")
    parser.add_argument("--only", nargs="*", default=[], help="Optional exact APK filenames to process")
    parser.add_argument(
        "--engines", nargs="+", default=None,
        help="Engine IDs to execute, or use --engines all for every registered Android engine. "
             "Default: seven core engines plus Ghidra and Blutter.",
    )
    parser.add_argument(
        "--raw-retention", choices=["archive", "directory", "compact"], default="archive",
        help="Preserve complete raw outputs in raw-output.tar.gz (default), expanded directories, "
             "or compact structured outputs with gzipped observations and raw file index.",
    )
    args = parser.parse_args()

    if args.engines is None:
        selected_engines = list(DEFAULT_ENGINES)
    elif args.engines == ["all"]:
        selected_engines = list(ALL_ANDROID_ENGINES)
    else:
        unknown = sorted(set(args.engines) - set(ALL_ANDROID_ENGINES))
        if unknown:
            parser.error("Unknown engine ID(s): " + ", ".join(unknown))
        selected_engines = list(dict.fromkeys(args.engines))
        if not selected_engines:
            parser.error("At least one engine must be selected.")

    os.environ["TMPDIR"] = str(args.scratch_dir.parent)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    args.scratch_dir.mkdir(parents=True, exist_ok=True)

    used_slugs: dict[str, str] = {}
    def unique_slug(name: str, origin: str) -> str:
        base = slugify_apk_name(name)
        candidate = base
        idx = 2
        while candidate in used_slugs and used_slugs[candidate] != f"{origin}::{name}":
            candidate = f"{base}_{idx}"
            idx += 1
        used_slugs[candidate] = f"{origin}::{name}"
        return candidate

    only_set = set(args.only)
    manifests: list[dict] = []
    processed_count = 0

    # 1. Process uncompressed APKs (smallest first to reclaim space rapidly)
    if args.source_dir and args.source_dir.is_dir():
        apks = sorted(args.source_dir.glob("*.apk"), key=lambda p: p.stat().st_size)
        for apk in apks:
            if only_set and apk.name not in only_set:
                continue
            if args.limit and processed_count >= args.limit:
                break
            slug = unique_slug(apk.name, args.source_dir.name)
            m = analyze_single_apk(
                apk, args.source_dir.name, slug, args.output_dir, args.scratch_dir,
                selected_engines, delete_apk=args.delete_apk, force=args.force,
                raw_retention=args.raw_retention,
            )
            manifests.append(m)
            processed_count += 1

    # 2. Process archived APKs one-by-one (smallest uncompressed entry first)
    for archive in args.archives:
        if not archive.is_file():
            continue
        with zipfile.ZipFile(archive) as zf:
            entries = sorted(
                [i for i in zf.infolist() if not i.is_dir() and i.filename.lower().endswith(".apk")],
                key=lambda i: i.file_size,
            )
            for info in entries:
                entry_name = Path(info.filename).name
                if only_set and entry_name not in only_set:
                    continue
                if args.limit and processed_count >= args.limit:
                    break
                slug = unique_slug(entry_name, archive.name)
                extract_dir = args.scratch_dir / "archive_extract"
                extract_dir.mkdir(parents=True, exist_ok=True)
                extracted_apk = extract_dir / entry_name
                extracted_apk.unlink(missing_ok=True)
                print(f"[EXT]  Extracting {entry_name} ({info.file_size/(1024*1024):.1f} MiB) from {archive.name}")
                with zf.open(info) as src, extracted_apk.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=1024 * 1024)
                try:
                    m = analyze_single_apk(
                        extracted_apk, archive.name, slug, args.output_dir, args.scratch_dir,
                        selected_engines, delete_apk=True, force=args.force,
                        raw_retention=args.raw_retention,
                    )
                    manifests.append(m)
                    processed_count += 1
                except Exception as exc:
                    print(f"[ERR]  Failed {entry_name} ({archive.name}): {type(exc).__name__}: {exc}")
                finally:
                    extracted_apk.unlink(missing_ok=True)
                    shutil.rmtree(args.scratch_dir / slug, ignore_errors=True)

    all_manifests = refresh_reports(args.output_dir)
    print(f"[DONE] Batch run finished. Total manifests in {args.output_dir}: {len(all_manifests)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
