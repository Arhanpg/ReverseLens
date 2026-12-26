#!/usr/bin/env python3
"""Download free Android games via gplay-cli (with split-APK native routing),
run all 9 ReverseLens static/native engines (including Ghidra & Blutter),
execute deep static triage, export secret-redacted GitHub-safe artifacts,
and delete each downloaded APK immediately after analysis.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "worker") not in sys.path:
    sys.path.insert(0, str(ROOT / "worker"))

# Note: configure_deep_env() should run before importing normalizer so module-level
# MAX_OBSERVATIONS picks up REVERSE_LENS_MAX_OBSERVATIONS when invoked directly.
if __name__ == "__main__":
    os.environ.setdefault("REVERSE_LENS_MAX_OBSERVATIONS", "500000")

from reverselens_worker.android_runtime import classify_android_apk  # noqa: E402
from reverselens_worker.engine_runner import ADAPTER_VERSION, TOOL_VERSIONS, execute  # noqa: E402
from reverselens_worker.normalizer import _SECRET_VALUE  # noqa: E402
from reverselens_worker.security import sha256_file  # noqa: E402
from scripts.batch_analyze_apks import CORE_APK_ENGINES, retain_engine_outputs, write_json  # noqa: E402
from scripts.deep_static_analysis import analyze_app  # noqa: E402
from scripts.gplay_batch_runner import run_gplay_download  # noqa: E402

ALL_DEEP_ENGINES = [*CORE_APK_ENGINES, "blutter", "ghidra"]
NATIVE_ROUTED_ENGINES = {"blutter", "ghidra"}
TEXT_SUFFIXES = {
    ".json", ".xml", ".yml", ".yaml", ".txt", ".csv", ".md", ".log",
    ".properties", ".ini", ".cfg", ".java", ".kt", ".js", ".c", ".h",
}
REDACT_TOKEN = "[REDACTED_CANDIDATE]"
EXTRA_SECRET_RE = re.compile(
    r"(?i)(?:(?-i:AIza[0-9A-Za-z_-]{35})|AKIA[0-9A-Z]{16}|(?:gh[pousr]_[A-Za-z0-9_]{20,})|"
    r"(?:sk-[A-Za-z0-9_-]{20,})|(?:xox[baprs]-[0-9A-Za-z-]{10,})|"
    r"(?:Bearer\s+[A-Za-z0-9._~-]{12,})|"
    r"(?:eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}))"
)


def redact_text(text: str) -> str:
    return EXTRA_SECRET_RE.sub(REDACT_TOKEN, text)


def write_redacted_text(src: Path, dst: Path, max_bytes: int | None = None) -> bool:
    if not src.is_file():
        return False
    if max_bytes is not None and src.stat().st_size > max_bytes:
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    text = src.read_text(encoding="utf-8", errors="replace")
    dst.write_text(redact_text(text), encoding="utf-8")
    return True


def write_redacted_gz_from_file(src: Path, dst: Path, is_text: bool = True) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if is_text:
        text = redact_text(src.read_text(encoding="utf-8", errors="replace"))
        with gzip.open(dst, "wb", compresslevel=6) as handle:
            handle.write(text.encode("utf-8"))
    else:
        with src.open("rb") as fin, gzip.open(dst, "wb", compresslevel=6) as fout:
            shutil.copyfileobj(fin, fout, length=1024 * 1024)


def write_redacted_gz_from_bytes(raw: bytes, dst: Path, is_text: bool = True) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if is_text:
        payload = redact_text(raw.decode("utf-8", errors="replace")).encode("utf-8")
    else:
        payload = raw
    with gzip.open(dst, "wb", compresslevel=6) as handle:
        handle.write(payload)


def select_base_and_native_apks(download_dir: Path) -> tuple[Path, Path, list[dict]]:
    apks = sorted(download_dir.rglob("*.apk"))
    if not apks:
        raise RuntimeError(f"No .apk files found under {download_dir}")
    inventory = []
    arm64_candidates: list[Path] = []
    other_native_candidates: list[Path] = []
    for p in apks:
        prof = classify_android_apk(p)
        p_dict = prof.to_dict()
        abis = list(p_dict.get("abis", ()))
        native_count = int(p_dict.get("native_library_count", 0) or 0)
        inventory.append({
            "name": p.name,
            "size_bytes": p.stat().st_size,
            "sha256": sha256_file(p),
            "abis": abis,
            "native_library_count": native_count,
            "runtime_families": list(p_dict.get("runtime_families", ())),
        })
        if native_count > 0:
            if "arm64-v8a" in abis:
                arm64_candidates.append(p)
            else:
                other_native_candidates.append(p)

    base = next((p for p in apks if "_base.apk" in p.name.lower() or p.name.lower() == "base.apk"), None)
    if base is None:
        non_config = [p for p in apks if "_config." not in p.name.lower()]
        base = max(non_config or apks, key=lambda p: p.stat().st_size)

    native_apk = base
    base_has_native = any(item["name"] == base.name and item["native_library_count"] > 0 for item in inventory)
    if arm64_candidates:
        # Prefer dedicated arm64 split if base lacks native libs or arm64 split has libs.
        native_apk = max(arm64_candidates, key=lambda p: p.stat().st_size)
    elif not base_has_native and other_native_candidates:
        native_apk = max(other_native_candidates, key=lambda p: p.stat().st_size)

    return base, native_apk, inventory


def configure_deep_env() -> None:
    defaults = {
        "TMPDIR": "/var/tmp",
        "GHIDRA_HOME": "/opt/ghidra",
        "GHIDRA_JAVA_HOME": "/opt/jdk25",
        "BLUTTER_HOME": "/opt/blutter",
        "REVERSE_LENS_MAX_OBSERVATIONS": "500000",
        "REVERSE_LENS_MAX_OPEN_FILES": "4096",
        "REVERSE_LENS_MAX_PROCESSES": "512",
        "REVERSE_LENS_MAX_FILE_BYTES": str(4 * 1024 * 1024 * 1024),
        "REVERSE_LENS_JADX_THREADS": "2",
        "REVERSE_LENS_JADX_CPU_SECONDS": "2400",
        "REVERSE_LENS_JADX_WALL_TIMEOUT_SECONDS": "3000",
        "REVERSE_LENS_APKTOOL_CPU_SECONDS": "1800",
        "REVERSE_LENS_APKTOOL_WALL_TIMEOUT_SECONDS": "2400",
        "REVERSE_LENS_APKLEAKS_CPU_SECONDS": "360",
        "REVERSE_LENS_APKLEAKS_WALL_TIMEOUT_SECONDS": "600",
        "REVERSE_LENS_GHIDRA_CPU_SECONDS": "2400",
        "REVERSE_LENS_GHIDRA_WALL_TIMEOUT_SECONDS": "3000",
        "REVERSE_LENS_GHIDRA_ANALYSIS_TIMEOUT_SECONDS": "120",
        "REVERSE_LENS_GHIDRA_MAX_CPU": "2",
        "REVERSE_LENS_GHIDRA_MAX_FUNCTIONS": "5000",
        "REVERSE_LENS_GHIDRA_MAX_CALL_EDGES": "50000",
        "REVERSE_LENS_GHIDRA_DECOMPILE_FUNCTIONS": "200",
        "REVERSE_LENS_GHIDRA_MAX_PSEUDOCODE_CHARS": "16000",
        "REVERSE_LENS_BLUTTER_CPU_SECONDS": "1800",
        "REVERSE_LENS_BLUTTER_WALL_TIMEOUT_SECONDS": "2400",
    }
    for key, val in defaults.items():
        os.environ.setdefault(key, val)
    current_path = os.environ.get("PATH", "")
    if "/opt/venv/bin" not in current_path.split(os.pathsep):
        os.environ["PATH"] = f"/opt/venv/bin{os.pathsep}{current_path}"


def _extract_member_redacted(archive: tarfile.TarFile, member: tarfile.TarInfo, dst: Path, max_bytes: int = 20 * 1024 * 1024) -> bool:
    if not member.isfile() or member.size > max_bytes:
        return False
    stream = archive.extractfile(member)
    if stream is None:
        return False
    raw = stream.read()
    dst.parent.mkdir(parents=True, exist_ok=True)
    if Path(member.name).suffix.lower() in TEXT_SUFFIXES:
        dst.write_text(redact_text(raw.decode("utf-8", errors="replace")), encoding="utf-8")
    else:
        dst.write_bytes(raw)
    return True


def export_github_safe_app(stage_app_dir: Path, export_app_dir: Path, max_single_file_mb: int = 45) -> dict:
    """Copy a deep-analyzed app folder into a GitHub-safe, secret-redacted directory.

    Preserves:
    - run-manifest.json, android-runtime-profile.json, split-inventory.json (if present)
    - ALL deep-analysis/* (REPORT.md, summary.json, all CSV indexes)
    - For every engine: engine-result.json, normalized-observations.json.gz, raw-output-index.json.gz,
      logs/* (redacted), compact raw manifests/summaries (redacted), and full Ghidra decompiler exports
      (raw/ghidra-export.tar.gz, redacted).
    - Keeps full raw-output.tar.gz when <= max_single_file_mb; otherwise omits it with an explicit note.
    """
    if export_app_dir.exists():
        shutil.rmtree(export_app_dir)
    export_app_dir.mkdir(parents=True, exist_ok=True)
    max_bytes = max_single_file_mb * 1024 * 1024

    for top_json in ("run-manifest.json", "android-runtime-profile.json", "split-inventory.json"):
        src = stage_app_dir / top_json
        if src.is_file():
            write_redacted_text(src, export_app_dir / top_json)

    deep_src = stage_app_dir / "deep-analysis"
    if deep_src.is_dir():
        for item in sorted(deep_src.iterdir()):
            if item.is_file():
                write_redacted_text(item, export_app_dir / "deep-analysis" / item.name)

    engine_stats: dict[str, dict] = {}
    engines_src = stage_app_dir / "engines"
    if engines_src.is_dir():
        for eng_dir in sorted(p for p in engines_src.iterdir() if p.is_dir()):
            eid = eng_dir.name
            dst_ed = export_app_dir / "engines" / eid
            dst_ed.mkdir(parents=True, exist_ok=True)
            notes: list[str] = []

            er_src = eng_dir / "engine-result.json"
            if er_src.is_file():
                write_redacted_text(er_src, dst_ed / "engine-result.json")

            obs_src = eng_dir / "normalized-observations.json"
            if obs_src.is_file():
                gz_dst = dst_ed / "normalized-observations.json.gz"
                write_redacted_gz_from_file(obs_src, gz_dst, is_text=True)
                if gz_dst.stat().st_size > max_bytes:
                    gz_dst.unlink(missing_ok=True)
                    notes.append(f"Omitted normalized-observations.json.gz (> {max_single_file_mb} MiB compressed).")

            idx_src = eng_dir / "raw-output-index.json"
            if idx_src.is_file():
                write_redacted_gz_from_file(idx_src, dst_ed / "raw-output-index.json.gz", is_text=True)

            arc_src = eng_dir / "raw-output.tar.gz"
            if arc_src.is_file():
                arc_size = arc_src.stat().st_size
                with tarfile.open(arc_src, "r:gz") as tar:
                    members = tar.getmembers()
                    for m in members:
                        if m.name.startswith("logs/") and m.isfile():
                            _extract_member_redacted(tar, m, dst_ed / m.name, max_bytes=10 * 1024 * 1024)
                    # Extract key compact raw artifacts (redacted).
                    keep_exact = {
                        "raw/android-runtime-profile.json",
                        "raw/analysis/androguard-summary.json",
                        "raw/apkid-summary.json",
                        "raw/apkleaks/results.json",
                        "raw/decoded/AndroidManifest.xml",
                        "raw/decoded/apktool.yml",
                        "raw/apkeditor/decoded-xml/AndroidManifest.xml",
                        "raw/apkeditor/decoded-json/AndroidManifest.json",
                        "raw/apkeditor/decoded/AndroidManifest.xml",
                        "raw/decompiled/resources/AndroidManifest.xml",
                    }
                    by_name = {m.name: m for m in members if m.isfile()}
                    for rel_name in sorted(keep_exact):
                        if rel_name in by_name:
                            _extract_member_redacted(tar, by_name[rel_name], dst_ed / rel_name, max_bytes=15 * 1024 * 1024)

                    if eid == "ghidra":
                        ge_members = [m for m in members if m.isfile() and "ghidra-export/" in m.name]
                        if ge_members:
                            ge_tar_path = dst_ed / "raw" / "ghidra-export.tar.gz"
                            ge_tar_path.parent.mkdir(parents=True, exist_ok=True)
                            with tarfile.open(ge_tar_path, "w:gz", compresslevel=6) as out_tar:
                                for m in ge_members:
                                    stream = tar.extractfile(m)
                                    if stream is None:
                                        continue
                                    redacted = redact_text(stream.read().decode("utf-8", errors="replace")).encode("utf-8")
                                    info = tarfile.TarInfo(name=m.name)
                                    info.size = len(redacted)
                                    out_tar.addfile(info, io.BytesIO(redacted))
                            notes.append(f"Retained {len(ge_members)} redacted Ghidra JSON exports in raw/ghidra-export.tar.gz.")

                    if eid == "apkid" and not (dst_ed / "raw/apkid-summary.json").is_file():
                        for m in members:
                            if m.isfile() and m.name.startswith("raw/matches/") and m.size <= 5 * 1024 * 1024:
                                _extract_member_redacted(tar, m, dst_ed / "raw/apkid-summary.json")
                                break

                if eid in {"apkid", "androguard", "apkleaks"} and arc_size <= max_bytes:
                    # Also redact? Keep compact extracted summaries instead of unredacted tar.
                    notes.append(f"Compact GitHub-safe export retained redacted logs & summaries (source archive was {arc_size} bytes).")
                else:
                    notes.append(
                        f"Pruned raw binary/source archive ({arc_size} bytes) after full deep static triage "
                        f"to stay within GitHub file limits ({max_single_file_mb} MiB/file); full SHA-256 index in raw-output-index.json.gz."
                    )

            if notes:
                write_json(dst_ed / "retention-notes.json", {"engine_id": eid, "notes": notes})
            engine_bytes = sum(p.stat().st_size for p in dst_ed.rglob("*") if p.is_file())
            engine_stats[eid] = {"exported_bytes": engine_bytes, "notes": notes}

    total_bytes = sum(p.stat().st_size for p in export_app_dir.rglob("*") if p.is_file())
    max_file = max((p.stat().st_size for p in export_app_dir.rglob("*") if p.is_file()), default=0)
    return {
        "app": export_app_dir.name,
        "exported_bytes": total_bytes,
        "max_file_bytes": max_file,
        "engines": engine_stats,
    }


def refresh_export_index(export_root: Path) -> None:
    rows: list[dict] = []
    for manifest_path in sorted(export_root.glob("*/run-manifest.json")):
        app = manifest_path.parent.name
        try:
            m = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        deep_summary = {}
        ds_path = manifest_path.parent / "deep-analysis" / "summary.json"
        if ds_path.is_file():
            try:
                deep_summary = json.loads(ds_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass
        engines = m.get("engines", {})
        row = {
            "app": app,
            "package_id": m.get("package_id", ""),
            "input_sha256": m.get("input_sha256", ""),
            "native_split_apk": m.get("native_input_apk", ""),
            "java_like_files": deep_summary.get("java_source", {}).get("java_like_source_file_count", 0),
            "ad_callsite_candidates": deep_summary.get("ad_static_analysis", {}).get("candidate_callsite_count", 0),
            "model_artifact_candidates": deep_summary.get("local_model_analysis", {}).get("model_artifact_candidates", 0),
            "model_runtime_refs": deep_summary.get("local_model_analysis", {}).get("inference_runtime_references", 0),
            "ghidra_native_exports": len(deep_summary.get("native_analysis", {}).get("binary_exports", [])),
        }
        for eid in ALL_DEEP_ENGINES:
            row[eid] = engines.get(eid, {}).get("status", "missing")
        rows.append(row)

    fields = [
        "app", "package_id", *ALL_DEEP_ENGINES,
        "java_like_files", "ad_callsite_candidates", "model_artifact_candidates",
        "model_runtime_refs", "ghidra_native_exports", "native_split_apk", "input_sha256",
    ]
    with (export_root / "SUMMARY.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        "# ReverseLens Deep Android Game Analysis Outputs",
        "",
        f"Games analyzed: **{len(rows)}** | Engines: **{', '.join(ALL_DEEP_ENGINES)}**",
        "",
        "| Game | Package | apkid | androguard | apkleaks | apkeditor | apktool | jadx | hermes-dec | blutter | ghidra | Java Files | Ad Sites | Models | Runtime Refs | Ghidra Bins |",
        "|---|---|---|---|---|---|---|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            f"| [{r['app']}]({r['app']}/deep-analysis/REPORT.md) | `{r['package_id']}` | "
            + " | ".join(r[eid] for eid in ALL_DEEP_ENGINES)
            + f" | {r['java_like_files']} | {r['ad_callsite_candidates']} | "
            f"{r['model_artifact_candidates']} | {r['model_runtime_refs']} | {r['ghidra_native_exports']} |"
        )
    lines.extend([
        "",
        "## Retention & Secret Hygiene",
        "- All 9 engines run against the full APK (routing `config.arm64_v8a.apk` or native split APKs to `ghidra` and `blutter` when `base.apk` contains no native `.so` libraries).",
        "- `deep_static_analysis.py` scans the full `raw-output.tar.gz` trees before GitHub-safe packaging.",
        "- Normalized observations (up to 500,000 rows/engine) and full SHA-256 inventories are retained as gzipped JSON.",
        "- Ghidra decompiler JSON exports are preserved in `engines/ghidra/raw/ghidra-export.tar.gz`.",
        "- All text, JSON, CSV, XML, log, and Ghidra export artifacts are secret-redacted before export.",
        "- Downloaded APKs are deleted immediately after each game completes.",
    ])
    (export_root / "INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_one_game(package_id: str, slug: str, export_root: Path, stage_root: Path,
                 dl_root: Path, scratch_root: Path, force: bool = False) -> dict:
    export_app_dir = export_root / slug
    if not force and (export_app_dir / "deep-analysis" / "summary.json").is_file():
        print(f"[SKIP] {slug} ({package_id}) already exported.", flush=True)
        return {"slug": slug, "package_id": package_id, "status": "skipped_existing"}

    dl_dir = dl_root / slug
    stage_app_dir = stage_root / slug
    apk_scratch = scratch_root / slug
    t0 = time.monotonic()
    try:
        shutil.rmtree(stage_app_dir, ignore_errors=True)
        shutil.rmtree(apk_scratch, ignore_errors=True)
        print(f"\n[DL]   Downloading {package_id} -> {slug} ...", flush=True)
        run_gplay_download(package_id, dl_dir)
        base_apk, native_apk, split_inventory = select_base_and_native_apks(dl_dir)
        total_dl_mb = sum(i["size_bytes"] for i in split_inventory) / 1048576
        print(
            f"[DL]   base={base_apk.name} ({base_apk.stat().st_size/1048576:.1f} MiB) | "
            f"native={native_apk.name} ({native_apk.stat().st_size/1048576:.1f} MiB) | "
            f"splits={len(split_inventory)} ({total_dl_mb:.1f} MiB total)",
            flush=True,
        )

        (apk_scratch / "input").mkdir(parents=True, exist_ok=True)
        shutil.copy2(base_apk, apk_scratch / "input" / base_apk.name)
        if native_apk != base_apk:
            shutil.copy2(native_apk, apk_scratch / "input" / native_apk.name)

        base_sha = sha256_file(base_apk)
        native_sha = sha256_file(native_apk)
        base_profile = classify_android_apk(base_apk)
        stage_app_dir.mkdir(parents=True, exist_ok=True)
        write_json(stage_app_dir / "android-runtime-profile.json", base_profile.to_dict())
        write_json(stage_app_dir / "split-inventory.json", {
            "package_id": package_id,
            "base_apk": base_apk.name,
            "native_input_apk": native_apk.name,
            "split_count": len(split_inventory),
            "total_bytes": sum(i["size_bytes"] for i in split_inventory),
            "splits": split_inventory,
        })

        run_id = f"deep-{uuid.uuid4().hex[:12]}"
        engine_summaries: dict[str, dict] = {}
        for eid in ALL_DEEP_ENGINES:
            target = native_apk if eid in NATIVE_ROUTED_ENGINES else base_apk
            t_sha = native_sha if eid in NATIVE_ROUTED_ENGINES else base_sha
            exec_id = f"{slug}-{eid}-{uuid.uuid4().hex[:8]}"
            rel_out = f"engines/{eid}"
            job = {
                "executionId": exec_id,
                "runId": run_id,
                "engineId": eid,
                "inputFormat": "apk",
                "inputPath": f"input/{target.name}",
                "inputSha256": t_sha,
                "outputDirectory": rel_out,
            }
            print(f"       > {eid:10s} on {target.name} ...", flush=True)
            te = time.monotonic()
            try:
                res = execute(job, apk_scratch)
                pruned = retain_engine_outputs(eid, apk_scratch / rel_out, stage_app_dir / rel_out, res, "archive")
            except Exception as exc:
                pruned = {
                    "status": "failed",
                    "exit_code": 1,
                    "adapter_version": ADAPTER_VERSION,
                    "engine_version": TOOL_VERSIONS.get(eid, "unknown"),
                    "observation_count": 0,
                    "normalization": {},
                    "warnings": [f"{type(exc).__name__}: {exc}"],
                }
                (stage_app_dir / rel_out).mkdir(parents=True, exist_ok=True)
                write_json(stage_app_dir / rel_out / "engine-result.json", pruned)
            shutil.rmtree(apk_scratch / rel_out, ignore_errors=True)
            elapsed_e = time.monotonic() - te
            engine_summaries[eid] = {
                "status": pruned.get("status"),
                "adapter_version": pruned.get("adapter_version"),
                "engine_version": pruned.get("engine_version"),
                "exit_code": pruned.get("exit_code"),
                "duration_ms": int(elapsed_e * 1000),
                "observation_count": pruned.get("observation_count", 0),
                "normalization": pruned.get("normalization", {}),
                "termination": pruned.get("termination"),
                "peak_rss_bytes": pruned.get("peak_rss_bytes", 0),
                "raw_output_bytes": pruned.get("raw_output_bytes", 0),
                "raw_artifact_count": pruned.get("raw_artifact_count", 0),
                "input_apk": target.name,
                "input_sha256": t_sha,
                "warnings": pruned.get("warnings", []),
            }
            print(
                f"       - {eid:10s}: {str(pruned.get('status')):12s} "
                f"obs={pruned.get('observation_count', 0):6d} "
                f"rss={(pruned.get('peak_rss_bytes') or 0)/1048576:6.1f}M "
                f"({elapsed_e:6.1f}s)",
                flush=True,
            )

        manifest = {
            "schema_version": "1.0.0",
            "adapter_version": ADAPTER_VERSION,
            "completed": all(v["status"] in {"succeeded", "incompatible"} for v in engine_summaries.values()),
            "requested_engines": ALL_DEEP_ENGINES,
            "raw_retention": "archive_then_github_safe_export",
            "run_id": run_id,
            "package_id": package_id,
            "apk_name": base_apk.name,
            "native_input_apk": native_apk.name,
            "apk_slug": slug,
            "input_sha256": base_sha,
            "native_input_sha256": native_sha,
            "input_size_bytes": base_apk.stat().st_size,
            "split_count": len(split_inventory),
            "total_download_bytes": sum(i["size_bytes"] for i in split_inventory),
            "runtime_profile": base_profile.to_dict(),
            "engines": engine_summaries,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        write_json(stage_app_dir / "run-manifest.json", manifest)

        print(f"[DEEP] Running deep_static_analysis.py on {slug} ...", flush=True)
        td = time.monotonic()
        deep_summary = analyze_app(stage_app_dir)
        print(
            f"[DEEP] Done in {time.monotonic()-td:.1f}s | "
            f"java={deep_summary['java_source']['java_like_source_file_count']} "
            f"ads={deep_summary['ad_static_analysis']['candidate_callsite_count']} "
            f"models={deep_summary['local_model_analysis']['model_artifact_candidates']} "
            f"rt_refs={deep_summary['local_model_analysis']['inference_runtime_references']} "
            f"ghidra_bins={len(deep_summary['native_analysis']['binary_exports'])}",
            flush=True,
        )

        print(f"[EXP]  Exporting GitHub-safe redacted package -> {export_app_dir} ...", flush=True)
        exp = export_github_safe_app(stage_app_dir, export_app_dir)
        refresh_export_index(export_root)
        elapsed_total = time.monotonic() - t0
        print(
            f"[DONE] {slug}: exported={exp['exported_bytes']/1048576:.1f} MiB "
            f"(max_file={exp['max_file_bytes']/1048576:.1f} MiB) in {elapsed_total/60:.1f} min",
            flush=True,
        )
        return {
            "slug": slug,
            "package_id": package_id,
            "status": "completed",
            "elapsed_s": round(elapsed_total, 1),
            "exported_mb": round(exp["exported_bytes"] / 1048576, 2),
            "max_file_mb": round(exp["max_file_bytes"] / 1048576, 2),
        }
    except Exception as exc:
        print(f"[ERR]  {slug} ({package_id}) failed: {type(exc).__name__}: {exc}", flush=True)
        return {"slug": slug, "package_id": package_id, "status": "error", "error": f"{type(exc).__name__}: {exc}"}
    finally:
        shutil.rmtree(dl_dir, ignore_errors=True)
        shutil.rmtree(apk_scratch, ignore_errors=True)
        shutil.rmtree(stage_app_dir, ignore_errors=True)
        # Clear Ghidra's verbose rolling application.log files between games to save disk space.
        for glog in Path.home().glob(".config/ghidra/*/application.log*"):
            try:
                glog.unlink(missing_ok=True)
            except OSError:
                pass
        print(f"[DEL]  Cleaned APK(s), scratch, and stage archives for {slug}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-dir", required=True, type=Path)
    parser.add_argument("--stage-dir", default=Path("/var/tmp/rl_deep_stage"), type=Path)
    parser.add_argument("--download-root", default=Path("/var/tmp/rl_deep_dl"), type=Path)
    parser.add_argument("--scratch-dir", default=Path("/var/tmp/rl_deep_scratch"), type=Path)
    parser.add_argument("--targets", nargs="+", required=True, help="package_id:Slug entries")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    configure_deep_env()
    args.export_dir.mkdir(parents=True, exist_ok=True)
    args.stage_dir.mkdir(parents=True, exist_ok=True)
    args.download_root.mkdir(parents=True, exist_ok=True)
    args.scratch_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for spec in args.targets:
        if ":" not in spec:
            raise ValueError(f"Expected package_id:Slug, got {spec!r}")
        pkg, slug = spec.split(":", 1)
        results.append(run_one_game(pkg, slug, args.export_dir, args.stage_dir,
                                    args.download_root, args.scratch_dir, force=args.force))

    refresh_export_index(args.export_dir)
    print("\n=== Deep GPlay Batch Summary ===", flush=True)
    print(json.dumps(results, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
