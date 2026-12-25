#!/usr/bin/env python3
"""Evidence-linked static deep scan over ReverseLens raw APK analysis artifacts.

This scanner never executes the target APK. It reads retained JADX, Apktool,
Ghidra and Blutter artifacts and reports candidate call sites and model assets.
Static matches are not proof of runtime execution.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import tarfile
from pathlib import Path, PurePosixPath
from typing import Iterator

MAX_SOURCE_BYTES = 8 * 1024 * 1024
MAX_BINARY_BYTES = 256 * 1024 * 1024
MAX_FILES_PER_ENGINE = 200_000
MAX_MATCHES_PER_APP = 25_000
SOURCE_SUFFIXES = {
    ".java", ".kt", ".kts", ".smali", ".xml", ".js", ".mjs", ".json",
    ".c", ".cc", ".cpp", ".h", ".hpp", ".mm", ".m", ".txt", ".properties",
}
MODEL_SUFFIXES = {
    ".tflite", ".lite", ".onnx", ".pt", ".pth", ".pb", ".safetensors",
    ".mlmodel", ".mlpackage", ".task", ".gguf", ".mnn", ".param",
    ".params", ".weights", ".model", ".xgboost", ".ubj",
}
MODEL_NAME_HINT = re.compile(
    r"(?:^|[/_.-])(model|models|weights?|checkpoint|xgboost|lightgbm|"
    r"predict|inference|classifier|regressor|embedding|neural)(?:[/_.-]|$)",
    re.I,
)
AD_TERMS = [
    "RewardedAd", "RewardedInterstitialAd", "InterstitialAd", "BannerAd",
    "NativeAd", "AppLovin", "MaxAdView", "MaxRewardedAd", "LevelPlay",
    "IronSource", "UnityAds", "AudienceNetwork", "Pangle", "InMobi",
    "Mintegral", "Vungle", "AdMob", "MobileAds", "onAdLoaded",
    "onAdImpression", "onAdShowedFullScreenContent", "onUserEarnedReward",
    "onAdFailedToLoad", "onAdFailedToShow", "onAdRevenuePaid",
    "loadAd(", "showAd(", "showRewarded", "setAdUnitId", "AdRevenue",
]
AD_RE = re.compile("|".join(re.escape(x) for x in sorted(AD_TERMS, key=len, reverse=True)), re.I)
MODEL_RUNTIME_TERMS = [
    "org.tensorflow.lite", "tensorflowlite", "libtensorflowlite",
    "ai.onnxruntime", "onnxruntime", "org.pytorch", "pytorch",
    "executorch", "ncnn", "libncnn", "libMNN", "MNN::Interpreter",
    "xgboost", "lightgbm", "tflite", "LiteRT", "Interpreter.run",
    "Session.run", "MediaPipe", "QNN", "SNPE", "PaddleLite",
]
MODEL_RUNTIME_RE = re.compile(
    "|".join(re.escape(x) for x in sorted(MODEL_RUNTIME_TERMS, key=len, reverse=True)), re.I
)
SECRET_RE = re.compile(
    r"(?i)(?:(?-i:AIza[0-9A-Za-z_-]{35})|AKIA[0-9A-Z]{16}|(?:gh[pousr]_[A-Za-z0-9_]{20,})|"
    r"(?:sk-[A-Za-z0-9_-]{20,})|(?:xox[baprs]-[0-9A-Za-z-]{10,})|"
    r"(?:eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,})|"
    r"\b(bearer\s+)[A-Za-z0-9._~+/-]{8,}|"
    r"\b(password|passwd|token|secret|api[_-]?key)\s*[:=]\s*[\"']?[^\"'\s,;]{6,})"
)
URL_QUERY_RE = re.compile(r"(https?://[^\s\"'<>?]+)\?[^\s\"'<>]+")


def safe_snippet(value: str, limit: int = 360) -> str:
    value = SECRET_RE.sub("[REDACTED]", value)
    value = URL_QUERY_RE.sub(r"\1?[REDACTED]", value)
    return re.sub(r"\s+", " ", value).strip()[:limit]


def _safe_member_path(name: str) -> bool:
    if "\\" in name or "\x00" in name:
        return False
    p = PurePosixPath(name)
    return not p.is_absolute() and ".." not in p.parts


def _entry_limit(path: str) -> int:
    suffix = Path(path).suffix.lower()
    if "ghidra-export" in path.lower() and suffix == ".json":
        return 256 * 1024 * 1024
    return MAX_BINARY_BYTES if suffix == ".so" or suffix in MODEL_SUFFIXES or suffix == ".bin" else MAX_SOURCE_BYTES


SOURCE_INDEX_SUFFIXES = {
    ".java", ".kt", ".kts", ".smali", ".cpp", ".cc", ".c", ".h", ".hpp", ".mm", ".m",
}
SKIP_MEDIA_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico", ".svg",
    ".mp3", ".ogg", ".wav", ".aac", ".m4a", ".flac", ".mp4", ".webm",
    ".ttf", ".otf", ".woff", ".woff2", ".dex", ".arsc",
}


def _needs_entry_read(rel: str) -> bool:
    suffix = Path(rel).suffix.lower()
    lower_path = rel.lower()
    if suffix == ".so":
        return True
    if suffix == ".json" and "ghidra-export" in lower_path:
        return True
    if suffix in MODEL_SUFFIXES or (suffix == ".bin" and MODEL_NAME_HINT.search(rel)):
        return True
    if suffix in SOURCE_INDEX_SUFFIXES:
        return True
    if suffix in SKIP_MEDIA_SUFFIXES:
        return False
    # Probe unknown/data files with model-related names, or small non-source files for model magic headers.
    return bool(MODEL_NAME_HINT.search(rel)) or suffix in {"", ".dat", ".bytes", ".asset", ".assets", ".bundle", ".unity3d"}


def iter_engine_entries(engine_dir: Path) -> Iterator[tuple[str, bytes, int, bool]]:
    """Yield safe files from a retained directory or raw-output.tar.gz without extraction."""
    archive_path = engine_dir / "raw-output.tar.gz"
    if archive_path.is_file():
        with tarfile.open(archive_path, "r:gz") as archive:
            count = 0
            for member in archive:
                if not member.isfile() or not _safe_member_path(member.name):
                    continue
                name = member.name
                if not name.startswith("raw/"):
                    continue
                count += 1
                if count > MAX_FILES_PER_ENGINE:
                    break
                rel = name[4:]
                if not _needs_entry_read(rel):
                    continue
                limit = _entry_limit(name)
                suffix = Path(rel).suffix.lower()
                is_source_or_model = (
                    suffix == ".so"
                    or suffix in SOURCE_INDEX_SUFFIXES
                    or suffix in MODEL_SUFFIXES
                    or (suffix == ".bin" and bool(MODEL_NAME_HINT.search(rel)))
                    or (suffix == ".json" and "ghidra-export" in rel.lower())
                )
                read_limit = limit if is_source_or_model else 16
                stream = archive.extractfile(member)
                if stream is None:
                    continue
                data = stream.read(read_limit + 1)
                truncated = is_source_or_model and (len(data) > read_limit or member.size > read_limit)
                yield rel, data[:read_limit], member.size, truncated
        return

    raw_dir = engine_dir / "raw"
    if not raw_dir.is_dir():
        return
    count = 0
    for path in sorted(raw_dir.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            rel = path.relative_to(raw_dir).as_posix()
            if not _safe_member_path(rel):
                continue
            size = path.stat().st_size
            limit = _entry_limit(rel)
            with path.open("rb") as stream:
                data = stream.read(limit + 1)
            count += 1
            if count > MAX_FILES_PER_ENGINE:
                break
            yield rel, data[:limit], size, len(data) > limit or size > limit
        except OSError:
            continue


def _model_magic(path: str, data: bytes) -> list[str]:
    evidence: list[str] = []
    if len(data) >= 8 and data[4:8] == b"TFL3":
        evidence.append("TensorFlow Lite TFL3 identifier")
    if data.startswith(b"GGUF"):
        evidence.append("GGUF header")
    if data.startswith(b"MNN"):
        evidence.append("MNN header candidate")
    if data.startswith(b"PK\x03\x04") and Path(path).suffix.lower() in {".pt", ".pth"}:
        evidence.append("PyTorch ZIP serialization candidate")
    return evidence


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _engine_status(app_dir: Path, engine_id: str) -> str:
    try:
        manifest = json.loads((app_dir / "run-manifest.json").read_text(encoding="utf-8"))
        return str(manifest.get("engines", {}).get(engine_id, {}).get("status", "missing"))
    except (OSError, json.JSONDecodeError):
        return "missing"


def analyze_app(app_dir: Path) -> dict:
    source_files: list[dict] = []
    ad_sites: list[dict] = []
    model_files: list[dict] = []
    runtime_refs: list[dict] = []
    native_summary: list[dict] = []
    files_scanned = 0
    bytes_scanned = 0
    truncated_files: list[str] = []
    match_limit_hit = False
    engine_ids = ["jadx", "apktool", "apkeditor", "ghidra", "blutter"]

    for engine_id in engine_ids:
        engine_dir = app_dir / "engines" / engine_id
        if not engine_dir.exists():
            continue
        for rel, data, declared_size, was_truncated in iter_engine_entries(engine_dir):
            files_scanned += 1
            bytes_scanned += len(data)
            if was_truncated:
                truncated_files.append(f"{engine_id}:{rel}")
            suffix = Path(rel).suffix.lower()
            lower_path = rel.lower()
            digest = _digest(data)

            magic = _model_magic(rel, data)
            model_name_match = bool(MODEL_NAME_HINT.search(rel))
            if suffix in MODEL_SUFFIXES or (suffix == ".bin" and model_name_match) or magic:
                model_files.append({
                    "engine": engine_id,
                    "path": rel,
                    "size_bytes": declared_size,
                    "sha256": digest,
                    "candidate_evidence": "; ".join(magic) or (
                        f"recognized model-like extension {suffix}" if suffix in MODEL_SUFFIXES
                        else "model/weight-related filename or directory"
                    ),
                    "confidence": "format_signature" if magic else "artifact_candidate",
                    "scan_truncated": was_truncated,
                })

            if suffix == ".so":
                printable = re.findall(rb"[\x20-\x7e]{5,240}", data)
                strings_text = "\n".join(x.decode("ascii", errors="ignore") for x in printable)
                for match in MODEL_RUNTIME_RE.finditer(strings_text):
                    if len(runtime_refs) >= MAX_MATCHES_PER_APP:
                        match_limit_hit = True
                        break
                    runtime_refs.append({
                        "engine": engine_id, "path": rel,
                        "term": match.group(0)[:120],
                        "evidence_type": "native_binary_string",
                    })
                continue

            if suffix == ".json" and "ghidra-export" in lower_path:
                try:
                    doc = json.loads(data.decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    doc = {}
                functions = doc.get("functions", []) if isinstance(doc, dict) else []
                edges = doc.get("call_edges", []) if isinstance(doc, dict) else []
                native_summary.append({
                    "engine": engine_id,
                    "binary": doc.get("binary_name", Path(rel).name) if isinstance(doc, dict) else Path(rel).name,
                    "language_id": doc.get("language_id") if isinstance(doc, dict) else None,
                    "function_count_exported": len(functions) if isinstance(functions, list) else 0,
                    "call_edge_count_exported": len(edges) if isinstance(edges, list) else 0,
                    "pseudocode_function_count": sum(
                        1 for f in functions
                        if isinstance(f, dict) and f.get("pseudocode")
                    ) if isinstance(functions, list) else 0,
                    "export_limits": doc.get("limits", {}) if isinstance(doc, dict) else {},
                })
                if isinstance(functions, list):
                    for fn in functions:
                        if not isinstance(fn, dict):
                            continue
                        pseudo = fn.get("pseudocode", "")
                        if not isinstance(pseudo, str) or not pseudo:
                            continue
                        for line_no, line in enumerate(pseudo.splitlines(), start=1):
                            for match in AD_RE.finditer(line):
                                if len(ad_sites) >= MAX_MATCHES_PER_APP:
                                    match_limit_hit = True
                                    break
                                ad_sites.append({
                                    "app": app_dir.name, "engine": "ghidra",
                                    "path": f"{rel}:{fn.get('name', 'function')}",
                                    "line": line_no, "term": match.group(0),
                                    "evidence_type": "decompiled_native_callsite",
                                    "snippet": safe_snippet(line),
                                })
                continue

            if suffix not in SOURCE_SUFFIXES:
                continue
            if suffix in {".java", ".kt", ".kts", ".smali", ".cpp", ".cc", ".c", ".h", ".hpp", ".mm", ".m"}:
                text = data.decode("utf-8", errors="replace")
                if suffix in {".java", ".kt", ".kts"}:
                    classes = re.findall(r"\b(?:class|interface|enum|record|object)\s+([A-Za-z_$][\w$]*)", text)
                    package_match = re.search(r"(?m)^\s*package\s+([A-Za-z0-9_.]+)", text)
                    source_files.append({
                        "engine": engine_id, "path": rel, "size_bytes": declared_size,
                        "package": package_match.group(1) if package_match else "",
                        "classes": ";".join(classes[:10]),
                        "class_count": len(classes), "scan_truncated": was_truncated,
                    })
                has_ad = len(ad_sites) < MAX_MATCHES_PER_APP and bool(AD_RE.search(text))
                has_rt = len(runtime_refs) < MAX_MATCHES_PER_APP and bool(MODEL_RUNTIME_RE.search(text))
                if not has_ad and not has_rt:
                    continue
                for line_no, line in enumerate(text.splitlines(), start=1):
                    if has_ad:
                        for match in AD_RE.finditer(line):
                            if len(ad_sites) >= MAX_MATCHES_PER_APP:
                                match_limit_hit = True
                                has_ad = False
                                break
                            ad_sites.append({
                                "app": app_dir.name, "engine": engine_id, "path": rel,
                                "line": line_no, "term": match.group(0),
                                "evidence_type": "static_source_callsite",
                                "snippet": safe_snippet(line),
                            })
                    if has_rt:
                        for match in MODEL_RUNTIME_RE.finditer(line):
                            if len(runtime_refs) >= MAX_MATCHES_PER_APP:
                                match_limit_hit = True
                                has_rt = False
                                break
                            runtime_refs.append({
                                "engine": engine_id, "path": rel,
                                "term": match.group(0)[:120],
                                "evidence_type": "source_runtime_reference",
                            })

    source_engine_status = _engine_status(app_dir, "jadx")
    native_engine_status = _engine_status(app_dir, "ghidra")
    if model_files and runtime_refs:
        model_assessment = "model_artifact_and_inference_runtime_candidates"
    elif model_files:
        model_assessment = "model_artifact_candidate_runtime_unconfirmed"
    elif runtime_refs:
        model_assessment = "inference_runtime_reference_without_model_artifact"
    else:
        model_assessment = "no_obvious_local_model_evidence_in_retained_artifacts"

    summary = {
        "schema_version": "1.0.0",
        "app": app_dir.name,
        "engine_status": {engine_id: _engine_status(app_dir, engine_id) for engine_id in engine_ids},
        "java_source": {
            "reconstruction_status": source_engine_status,
            "java_like_source_file_count": len(source_files),
            "note": "JADX output is reconstructed Java-like source, not original source code.",
        },
        "ad_static_analysis": {
            "candidate_callsite_count": len(ad_sites),
            "note": "Static SDK/call-site matches are leads only; they do not prove an ad was requested, shown, or counted as an impression.",
            "runtime_placement": "not_established_by_static_analysis",
        },
        "local_model_analysis": {
            "assessment": model_assessment,
            "model_artifact_candidates": len(model_files),
            "inference_runtime_references": len(runtime_refs),
            "note": "A local-model claim requires connecting payload/hash, runtime, load site, feature construction, inference call and consumed result. Downloaded or server-side models may not appear in this scan.",
        },
        "native_analysis": {
            "ghidra_status": native_engine_status,
            "binary_exports": native_summary,
            "note": "Ghidra output is decompiler pseudocode and a static call-reference graph, not original C/C++ source or proof of runtime execution.",
        },
        "scan": {
            "files_scanned": files_scanned,
            "bytes_scanned": bytes_scanned,
            "truncated_file_count": len(truncated_files),
            "truncated_file_examples": truncated_files[:100],
            "match_limit_hit": match_limit_hit,
        },
    }

    out_dir = app_dir / "deep-analysis"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    def write_csv(name: str, rows: list[dict], fields: list[str]) -> None:
        with (out_dir / name).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

    write_csv("java-source-index.csv", source_files, [
        "engine", "path", "size_bytes", "package", "classes", "class_count", "scan_truncated"
    ])
    write_csv("ad-callsite-candidates.csv", ad_sites, [
        "app", "engine", "path", "line", "term", "evidence_type", "snippet"
    ])
    write_csv("model-artifact-candidates.csv", model_files, [
        "engine", "path", "size_bytes", "sha256", "candidate_evidence",
        "confidence", "scan_truncated"
    ])
    write_csv("model-runtime-references.csv", runtime_refs, [
        "engine", "path", "term", "evidence_type"
    ])
    write_csv("native-function-index.csv", [
        {
            "engine": row["engine"], "binary": row["binary"],
            "language_id": row.get("language_id"),
            "function_count_exported": row["function_count_exported"],
            "call_edge_count_exported": row["call_edge_count_exported"],
            "pseudocode_function_count": row["pseudocode_function_count"],
            "export_limits": json.dumps(row["export_limits"], sort_keys=True),
        } for row in native_summary
    ], [
        "engine", "binary", "language_id", "function_count_exported",
        "call_edge_count_exported", "pseudocode_function_count", "export_limits"
    ])

    report = [
        f"# Deep static analysis — {app_dir.name}", "",
        f"- JADX result: **{source_engine_status}**; Java-like files indexed: **{len(source_files)}**.",
        f"- Static ad-related call-site candidates: **{len(ad_sites)}** (not runtime placements).",
        f"- Model assessment: **{model_assessment}**; artifact candidates: **{len(model_files)}**; runtime references: **{len(runtime_refs)}**.",
        f"- Ghidra result: **{native_engine_status}**; native binary exports: **{len(native_summary)}**.",
        f"- Files scanned: **{files_scanned}**; truncated files: **{len(truncated_files)}**.",
        "",
        "## Evidence boundary",
        "JADX produces reconstructed Java-like source, and Ghidra produces decompiler pseudocode. Neither recreates the original source exactly. Static ad call sites do not prove screen placement, frequency, impression, or revenue. Static model assets/runtime strings do not prove inference executes during gameplay.",
        "",
        "## Output files",
        "- java-source-index.csv — package/class inventory from retained Java-like source.",
        "- ad-callsite-candidates.csv — candidate ad SDK and load/show/reward call sites.",
        "- model-artifact-candidates.csv — model-like files with size and SHA-256 prefix.",
        "- model-runtime-references.csv — model runtime references in source/native strings.",
        "- native-function-index.csv — Ghidra binary/function/call-edge export coverage.",
    ]
    (out_dir / "REPORT.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path,
                        help="Root containing one directory per APK and each run-manifest.json.")
    parser.add_argument("--only", nargs="*", default=[],
                        help="Optional exact app output directory names.")
    args = parser.parse_args()
    manifests = sorted(args.output_dir.glob("*/run-manifest.json"))
    if args.only:
        selected = set(args.only)
        manifests = [p for p in manifests if p.parent.name in selected]
    if not manifests:
        parser.error(f"No app run-manifests found in {args.output_dir}")
    errors = 0
    for manifest in manifests:
        try:
            summary = analyze_app(manifest.parent)
            print(
                f"[DEEP] {manifest.parent.name}: ad_candidates="
                f"{summary['ad_static_analysis']['candidate_callsite_count']} "
                f"models={summary['local_model_analysis']['model_artifact_candidates']} "
                f"native_bins={len(summary['native_analysis']['binary_exports'])}"
            )
        except Exception as exc:
            errors += 1
            print(f"[ERROR] {manifest.parent.name}: {type(exc).__name__}: {exc}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
