#!/usr/bin/env python3
"""Batch ReverseLens APK analyzer with scratch isolation, raw pruning, and resume support."""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import sys
import time
import uuid
import zipfile
from pathlib import Path

WORKER_ROOT = Path(__file__).resolve().parents[1] / "worker"
if str(WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKER_ROOT))

from reverselens_worker.android_runtime import classify_android_apk, compatibility  # noqa: E402
from reverselens_worker.engine_runner import ADAPTER_VERSION, TOOL_VERSIONS, execute  # noqa: E402
from reverselens_worker.security import inventory_files, sha256_file  # noqa: E402

INTEGRATED_ENGINES = [
    "apkid",
    "androguard",
    "apkleaks",
    "apkeditor",
    "apktool",
    "jadx",
    "hermes-dec",
]

UNPROVISIONED_OR_OTHER_ENGINES = [
    ("bundletool", "incompatible", "bundletool supports AAB and APKS inputs, not standalone APK files."),
    ("ghidra", "skipped", "Optional Ghidra 12.2 distribution is not provisioned in tooling/ghidra."),
    ("blutter", "skipped", "Optional Blutter executable is not provisioned in tooling/blutter."),
    ("exodus-standalone", "skipped", "Optional Exodus Standalone checkout is not provisioned in tooling/exodus-standalone."),
    ("mobsf", "skipped", "Optional self-hosted MobSF service (MOBSF_URL/MOBSF_API_KEY) is not configured."),
]

MAX_RETAINED_HERMES_BYTES = 25 * 1024 * 1024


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


def retain_engine_outputs(engine_id: str, scratch_engine_dir: Path, final_engine_dir: Path,
                          result: dict) -> dict:
    """Copy structured outputs and small raw evidence to final_engine_dir, pruning heavy decompiled trees."""
    if final_engine_dir.exists():
        shutil.rmtree(final_engine_dir)
    final_engine_dir.mkdir(parents=True, exist_ok=True)

    logs_src = scratch_engine_dir / "logs"
    if logs_src.is_dir():
        shutil.copytree(logs_src, final_engine_dir / "logs", dirs_exist_ok=True)

    raw_src = scratch_engine_dir / "raw"
    raw_dst = final_engine_dir / "raw"
    raw_dst.mkdir(parents=True, exist_ok=True)

    copy_if_file(raw_src / "android-runtime-profile.json", raw_dst / "android-runtime-profile.json")

    retained_raw_notes: list[str] = []
    if engine_id == "androguard":
        copy_if_file(raw_src / "analysis" / "androguard-summary.json",
                     raw_dst / "analysis" / "androguard-summary.json")
    elif engine_id == "apkid":
        # APKiD writes its JSON report to a path that can inherit the input APK
        # filename. Retain only the structured report, never the scratch input
        # artifact copied into raw/matches by the tool.
        matches_src = raw_src / "matches"
        if matches_src.is_dir():
            for candidate in sorted(matches_src.rglob("*")):
                if not candidate.is_file() or candidate.stat().st_size > 30 * 1024 * 1024:
                    continue
                try:
                    parsed = json.loads(candidate.read_text(encoding="utf-8", errors="replace"))
                except (OSError, json.JSONDecodeError):
                    continue
                if isinstance(parsed, dict) and isinstance(parsed.get("files"), list):
                    for file_record in parsed["files"]:
                        if isinstance(file_record, dict):
                            raw_name = str(file_record.get("filename") or "")
                            file_record["filename"] = Path(raw_name.replace("\\\\", "/")).name
                    write_json(raw_dst / "apkid-summary.json", parsed)
                    break
        retained_raw_notes.append(
            "Pruned APKiD raw/matches scratch file after retaining the structured JSON detection summary."
        )
    elif engine_id == "apkleaks":
        src = raw_src / "apkleaks" / "results.json"
        if src.is_file() and not copy_if_file(src, raw_dst / "apkleaks" / "results.json", max_bytes=MAX_RETAINED_HERMES_BYTES):
            retained_raw_notes.append(f"Skipped retaining raw results.json ({src.stat().st_size} bytes > 25 MiB limit).")
    elif engine_id == "apktool":
        copy_if_file(raw_src / "decoded" / "AndroidManifest.xml", raw_dst / "decoded" / "AndroidManifest.xml")
        copy_if_file(raw_src / "decoded" / "apktool.yml", raw_dst / "decoded" / "apktool.yml")
        retained_raw_notes.append("Pruned raw Smali and decoded res/ assets after normalization.")
    elif engine_id == "apkeditor":
        copy_if_file(raw_src / "apkeditor" / "decoded" / "AndroidManifest.xml",
                     raw_dst / "apkeditor" / "decoded" / "AndroidManifest.xml")
        retained_raw_notes.append("Pruned raw APKEditor decoded XML resources after normalization.")
    elif engine_id == "jadx":
        manifest = raw_src / "decompiled" / "resources" / "AndroidManifest.xml"
        copy_if_file(manifest, raw_dst / "decompiled" / "resources" / "AndroidManifest.xml")
        retained_raw_notes.append("Pruned raw JADX decompiled .java and resource trees after normalization.")
    elif engine_id == "hermes-dec":
        for fname in ("bundle.hasm", "bundle.pseudo.js"):
            src = raw_src / "hermes" / fname
            if src.is_file():
                if not copy_if_file(src, raw_dst / "hermes" / fname, max_bytes=MAX_RETAINED_HERMES_BYTES):
                    retained_raw_notes.append(f"Skipped retaining {fname} ({src.stat().st_size} bytes > 25 MiB limit).")

    # Compact normalized-observations.json to conserve limited drive space while keeping all records.
    obs_src = scratch_engine_dir / "normalized-observations.json"
    if obs_src.is_file():
        obs_data = json.loads(obs_src.read_text(encoding="utf-8"))
        write_json(final_engine_dir / "normalized-observations.json", obs_data, compact=True)

    retained_inventory = inventory_files(final_engine_dir)
    retained_bytes = sum(item["size_bytes"] for item in retained_inventory)

    # Read original engine-result.json and replace bulky raw artifact list with summary + retained list.
    orig_result = json.loads((scratch_engine_dir / "engine-result.json").read_text(encoding="utf-8"))
    pruned_result = {
        k: v for k, v in orig_result.items() if k != "artifacts"
    }
    pruned_result["raw_output_bytes"] = orig_result.get("output_bytes", 0)
    pruned_result["raw_artifact_count"] = orig_result.get("artifact_count", 0)
    pruned_result["retained_bytes"] = retained_bytes
    pruned_result["retained_artifact_count"] = len(retained_inventory)
    pruned_result["retained_artifacts"] = retained_inventory
    if retained_raw_notes:
        pruned_result["retention_notes"] = retained_raw_notes
    write_json(final_engine_dir / "engine-result.json", pruned_result)
    return pruned_result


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


def record_unprovisioned_engines(final_apk_dir: Path, profile, apk_sha256: str, run_id: str) -> dict[str, dict]:
    records: dict[str, dict] = {}
    for engine_id, base_status, base_reason in UNPROVISIONED_OR_OTHER_ENGINES:
        engine_dir = final_apk_dir / "engines" / engine_id
        engine_dir.mkdir(parents=True, exist_ok=True)
        compat, compat_reason = compatibility(engine_id, profile)
        if engine_id in {"ghidra", "blutter"} and not compat:
            status = "incompatible"
            warnings = [compat_reason, base_reason]
        else:
            status = base_status
            warnings = [base_reason] if compat else [compat_reason, base_reason]
        res = {
            "schema_version": "1.0.0",
            "execution_id": str(uuid.uuid4()),
            "run_id": run_id,
            "engine_id": engine_id,
            "engine_version": TOOL_VERSIONS.get(engine_id, "unknown"),
            "adapter_version": ADAPTER_VERSION,
            "input_sha256": apk_sha256,
            "status": status,
            "exit_code": 0,
            "duration_ms": 0,
            "cpu_time_ms": 0,
            "peak_rss_bytes": 0,
            "output_bytes": 0,
            "output_file_count": 0,
            "observation_count": 0,
            "warnings": warnings,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        write_json(engine_dir / "engine-result.json", res)
        records[engine_id] = {
            "status": status,
            "duration_ms": 0,
            "observation_count": 0,
            "raw_output_bytes": 0,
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
) -> dict:
    final_apk_dir = output_dir / apk_slug
    manifest_path = final_apk_dir / "run-manifest.json"
    if manifest_path.is_file() and not force:
        try:
            existing = json.loads(manifest_path.read_text(encoding="utf-8"))
            existing_engines = existing.get("engines", {})
            current_results = (
                existing.get("completed") is True
                and existing.get("adapter_version") == ADAPTER_VERSION
                and all(
                    existing_engines.get(engine_id, {}).get("adapter_version") == ADAPTER_VERSION
                    and existing_engines.get(engine_id, {}).get("status") in {"succeeded", "incompatible"}
                    for engine_id in engines
                )
            )
            if current_results:
                print(f"[SKIP] {apk_path.name} -> {apk_slug} already completed with adapter {ADAPTER_VERSION}.")
                if delete_apk and apk_path.is_file():
                    apk_path.unlink()
                    print(f"[DEL]  Deleted already-completed APK: {apk_path.name}")
                return existing
        except (OSError, json.JSONDecodeError):
            pass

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
            pruned = retain_engine_outputs(engine_id, scratch_engine_dir, final_engine_dir, result)
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            pruned = {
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
                "raw_output_bytes": 0,
                "raw_artifact_count": 0,
                "retained_bytes": 0,
                "warnings": [f"Batch runner caught {type(exc).__name__}: {exc}"],
            }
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

    unprov = record_unprovisioned_engines(final_apk_dir, profile, apk_sha256, run_id)
    engine_summaries.update(unprov)

    shutil.rmtree(apk_scratch, ignore_errors=True)

    total_retained = sum(v.get("retained_bytes", 0) for v in engine_summaries.values())
    manifest = {
        "schema_version": "1.0.0",
        "adapter_version": ADAPTER_VERSION,
        "completed": True,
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

    if delete_apk and apk_path.is_file():
        apk_path.unlink()
        print(f"[DEL]  Deleted source APK: {apk_path.name} (freed {apk_size/(1024*1024):.1f} MiB)")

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
    engine_cols = INTEGRATED_ENGINES + [e[0] for e in UNPROVISIONED_OR_OTHER_ENGINES]
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "apk_name", "apk_slug", "source_origin", "input_size_bytes", "input_sha256",
            "runtime_families", "abis", "dex_count", "native_library_count",
            "total_retained_bytes", "total_duration_ms",
            *[f"{eid}_status" for eid in engine_cols],
            *[f"{eid}_obs" for eid in INTEGRATED_ENGINES],
            *[f"{eid}_truncated" for eid in INTEGRATED_ENGINES],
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
                *[eng.get(eid, {}).get("observation_count", 0) for eid in INTEGRATED_ENGINES],
                *[eng.get(eid, {}).get("normalization", {}).get("truncated", False) for eid in INTEGRATED_ENGINES],
            ])

    lines = [
        "# ReverseLens Batch APK Analysis Report",
        "",
        f"- **Total APKs processed:** {len(manifests)}",
        f"- **Generated at:** {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        "",
        "| APK | Size (MiB) | Runtimes | JADX | Apktool | Androguard | APKiD | APKEditor | APKLeaks | Hermes | Kept (MiB) |",
        "|---|---:|---|---|---|---|---|---|---|---|---:|",
    ]
    for m in manifests:
        rp = m.get("runtime_profile", {})
        eng = m.get("engines", {})
        lines.append(
            f"| {m.get('apk_name')} | {m.get('input_size_bytes', 0)/(1024*1024):.1f} | "
            f"{', '.join(rp.get('runtime_families', []))} | "
            f"{eng.get('jadx', {}).get('status', '-')} | "
            f"{eng.get('apktool', {}).get('status', '-')} | "
            f"{eng.get('androguard', {}).get('status', '-')} | "
            f"{eng.get('apkid', {}).get('status', '-')} | "
            f"{eng.get('apkeditor', {}).get('status', '-')} | "
            f"{eng.get('apkleaks', {}).get('status', '-')} | "
            f"{eng.get('hermes-dec', {}).get('status', '-')} | "
            f"{m.get('total_retained_bytes', 0)/(1024*1024):.2f} |"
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
    args = parser.parse_args()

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
                INTEGRATED_ENGINES, delete_apk=args.delete_apk, force=args.force,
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
                manifest_path = args.output_dir / slug / "run-manifest.json"
                if manifest_path.is_file() and not args.force:
                    try:
                        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
                        if existing.get("completed") is True:
                            print(f"[SKIP] {entry_name} ({archive.name}) -> {slug} already completed.")
                            manifests.append(existing)
                            processed_count += 1
                            continue
                    except (OSError, json.JSONDecodeError):
                        pass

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
                        INTEGRATED_ENGINES, delete_apk=True, force=args.force,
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
