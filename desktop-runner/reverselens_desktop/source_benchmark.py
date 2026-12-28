"""Repeatable source-recovery benchmark with per-input output validation.

The report deliberately distinguishes command status from useful emitted artifacts.
Native-engine JSON/pseudocode and string/CFG evidence are not mislabeled as source.
"""
from __future__ import annotations

import json
import platform
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from .source_recovery import SourceRecoveryError

CODE_SUFFIXES = {
    ".c", ".h", ".cpp", ".cc", ".cs", ".java", ".kt", ".py", ".smali",
    ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".swift", ".m", ".mm",
    ".php", ".rb", ".qml", ".lua", ".html", ".css",
}
FORMAT_FAMILY_BY_ENGINE = {
    "ilspy": "dotnet", "jadx": "android", "apktool": "android",
    "vineflower": "jvm", "cfr": "jvm", "procyon": "jvm",
    "pycdc": "python", "pylingual": "python",
    "pyinstxtractor-ng": "python-package",
    "pycdc-pyinstaller": "python", "pylingual-pyinstaller": "python",
    "asar": "electron", "ghidra": "native", "rizin": "native",
    "angr": "native", "reko": "native",
}
TOKEN_RE = re.compile(r"[A-Za-z_]\w*|0x[0-9A-Fa-f]+|\d+|==|!=|<=|>=|->|::|&&|\|\||[^\s]")


def _code_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path] if path.suffix.lower() in CODE_SUFFIXES else []
    if not path.is_dir():
        return []
    return [
        item for item in path.rglob("*")
        if item.is_file() and item.suffix.lower() in CODE_SUFFIXES and item.stat().st_size > 0
    ]


def _all_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path] if path.stat().st_size > 0 else []
    if not path.is_dir():
        return []
    return [item for item in path.rglob("*") if item.is_file() and item.stat().st_size > 0]


def _tokens(paths: list[Path]) -> Counter[str]:
    result: Counter[str] = Counter()
    for path in paths:
        try:
            if path.stat().st_size > 20 * 1024 * 1024:
                continue
            result.update(TOKEN_RE.findall(path.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            continue
    return result


def lexical_similarity(output_paths: list[Path], reference_root: Path) -> dict[str, Any]:
    """Compare token multisets by matching extensions; this is not semantic validation."""
    predicted_by_suffix: dict[str, list[Path]] = {}
    reference_by_suffix: dict[str, list[Path]] = {}
    for path in output_paths:
        predicted_by_suffix.setdefault(path.suffix.lower(), []).append(path)
    for path in _code_files(reference_root):
        reference_by_suffix.setdefault(path.suffix.lower(), []).append(path)
    comparable = sorted(set(predicted_by_suffix) & set(reference_by_suffix))
    if not comparable:
        return {"status": "not_comparable", "reason": "No matching source-language file extensions."}
    predicted = _tokens([p for s in comparable for p in predicted_by_suffix[s]])
    reference = _tokens([p for s in comparable for p in reference_by_suffix[s]])
    predicted_total, reference_total = sum(predicted.values()), sum(reference.values())
    overlap = sum((predicted & reference).values())
    precision = overlap / predicted_total if predicted_total else 0.0
    recall = overlap / reference_total if reference_total else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "status": "scored", "metric": "token-multiset precision/recall/F1",
        "matching_extensions": comparable, "predicted_tokens": predicted_total,
        "reference_tokens": reference_total, "overlap_tokens": overlap,
        "precision": round(precision, 6), "recall": round(recall, 6), "f1": round(f1, 6),
        "interpretation": "Lexical overlap only; it does not establish semantic correctness, buildability, or original-source recovery.",
    }


def _records(node: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if isinstance(node.get("results"), list):
            found.extend(item for item in node["results"] if isinstance(item, dict))
        nested = node.get("engines")
        if isinstance(nested, dict):
            for value in nested.values():
                found.extend(_records(value))
    return found


def _output_paths(row: dict[str, Any]) -> list[Path]:
    found: list[Path] = []
    for key in ("output", "output_directory", "output_file", "artifact", "pseudocode_json", "transcript"):
        raw = row.get(key)
        if not isinstance(raw, str) or not raw:
            continue
        path = Path(raw)
        if path.exists():
            found.append(path)
    return found


def _artifact_inventory(paths: list[Path]) -> dict[str, Any]:
    files: set[Path] = set()
    for path in paths:
        files.update(_all_files(path))
    ordered = sorted(files, key=lambda item: str(item).lower())
    source = [p for p in ordered if p.suffix.lower() in CODE_SUFFIXES and p.stat().st_size > 0]
    evidence = [p for p in ordered if p.suffix.lower() not in CODE_SUFFIXES]
    return {
        "files": ordered,
        "source": source,
        "evidence": evidence,
        "nonempty_file_count": len(ordered),
        "nonempty_bytes": sum(p.stat().st_size for p in ordered),
        "zero_byte_files_excluded": True,
    }


def _aggregate_engine(engine_id: str, value: Any, reference: Path | None) -> dict[str, Any]:
    if not isinstance(value, dict):
        value = {}
    records = _records(value)
    output_paths = [p for record in records for p in _output_paths(record)]
    inventory = _artifact_inventory(output_paths)
    if value.get("engine_id") == engine_id:
        total_duration = value.get("duration_seconds")
        input_count = int(value.get("inputs_detected", value.get("inputs_attempted", len(records))) or 0)
        status = value.get("status", "unknown")
    else:
        durations = [r.get("duration_seconds") for r in records if r.get("duration_seconds") is not None]
        total_duration = sum(float(d) for d in durations) if durations else None
        input_count = int(value.get("inputs_detected", len(records)) or 0)
        status = value.get("status", "unknown")

    outcomes = []
    is_native_engine = FORMAT_FAMILY_BY_ENGINE.get(engine_id) == "native"
    for record in records:
        row_paths = _output_paths(record)
        row_inventory = _artifact_inventory(row_paths)
        row_status = str(record.get("status", "unknown"))
        emitted = row_inventory["nonempty_file_count"]
        source_files = 0 if is_native_engine else len(row_inventory["source"])
        pseudocode_files = len(row_inventory["source"]) if is_native_engine else 0
        evidence_files = len(row_inventory["evidence"]) + pseudocode_files
        if source_files:
            verified_status = "succeeded" if row_status == "succeeded" else "partial"
        elif evidence_files and row_status == "succeeded":
            verified_status = "evidence_only"
        elif row_status == "succeeded":
            verified_status = "empty"
        else:
            verified_status = row_status
        outcomes.append({
            "input": Path(str(record.get("input", ""))).name if record.get("input") else None,
            "reported_status": row_status,
            "verified_status": verified_status,
            "nonempty_output_files": emitted,
            "source_files": source_files,
            "pseudocode_files": pseudocode_files,
            "evidence_files": evidence_files,
            "output_bytes": row_inventory["nonempty_bytes"],
        })

    if outcomes:
        statuses = [row["verified_status"] for row in outcomes]
        source_inputs = sum(1 for row in outcomes if row["source_files"] > 0)
        evidence_inputs = sum(1 for row in outcomes if row["evidence_files"] > 0)
        if source_inputs == len(outcomes):
            quality_status = "usable_output"
        elif source_inputs:
            quality_status = "partial_output"
        elif evidence_inputs == len(outcomes):
            quality_status = "evidence_only"
        elif evidence_inputs:
            quality_status = "partial_output"
        elif all(s == "empty" for s in statuses):
            quality_status = "empty"
        elif all(s == "timed_out" for s in statuses):
            quality_status = "timed_out"
        elif all(s in {"failed", "error"} for s in statuses):
            quality_status = "failed"
        elif all(s in {"unavailable", "not_applicable", "not_requested"} for s in statuses):
            quality_status = "not_run"
        else:
            quality_status = "no_usable_output"
    else:
        quality_status = (
            "usable_output" if inventory["source"] and not is_native_engine else
            "evidence_only" if inventory["source"] or inventory["evidence"] else
            "no_usable_output" if input_count else "not_run"
        )

    unique_source = [] if is_native_engine else inventory["source"]
    pseudocode_paths = inventory["source"] if is_native_engine else []
    source_bytes = sum(p.stat().st_size for p in unique_source)
    pseudocode_bytes = sum(p.stat().st_size for p in pseudocode_paths)
    all_paths = inventory["files"]
    row = {
        "engine_id": engine_id,
        "format_family": FORMAT_FAMILY_BY_ENGINE.get(engine_id, "other"),
        "status": status,
        "quality_status": quality_status,
        "inputs": input_count,
        "inputs_with_usable_output": sum(1 for o in outcomes if o["source_files"] > 0 or o["evidence_files"] > 0),
        "inputs_with_no_usable_output": sum(1 for o in outcomes if o["source_files"] == 0 and o["evidence_files"] == 0),
        "duration_seconds": round(float(total_duration), 4) if total_duration is not None else None,
        "source_files_emitted": len(unique_source),
        "source_bytes_emitted": source_bytes,
        "pseudocode_files_emitted": len(pseudocode_paths),
        "pseudocode_bytes_emitted": pseudocode_bytes,
        "evidence_files_emitted": len(inventory["evidence"]) + len(pseudocode_paths),
        "all_output_files": int(value.get("output_file_count", len(all_paths))) if value.get("engine_id") == engine_id else len(all_paths),
        "all_output_bytes": int(value.get("output_bytes", inventory["nonempty_bytes"])) if value.get("engine_id") == engine_id else inventory["nonempty_bytes"],
        "outputs": [str(p) for p in unique_source[:200]],
        "evidence_outputs": [str(p) for p in inventory["evidence"][:200]],
        "input_outcomes": outcomes,
    }
    row["ground_truth_lexical_similarity"] = (
        lexical_similarity(unique_source, reference) if reference else {"status": "not_measured"}
    )
    return row


def build_benchmark(
    source_manifest: dict[str, Any],
    source_output: Path,
    *,
    ground_truth: Path | None = None,
) -> dict[str, Any]:
    reference = ground_truth.expanduser().resolve() if ground_truth else None
    if reference is not None and not reference.is_dir():
        raise SourceRecoveryError(f"Ground-truth path must be a directory: {reference}")
    if reference is not None and (
        source_output.resolve() == reference
        or source_output.resolve() in reference.parents
        or reference in source_output.resolve().parents
    ):
        raise SourceRecoveryError("Ground-truth and source-output directories must not overlap.")
    engines = source_manifest.get("decompilers", {})
    rows = [
        _aggregate_engine(engine_id, details, reference)
        for engine_id, details in sorted(engines.items())
        if isinstance(details, dict)
    ]
    rows.sort(key=lambda row: (
        row["format_family"],
        -(row["ground_truth_lexical_similarity"].get("f1", -1.0)
          if row["ground_truth_lexical_similarity"].get("status") == "scored" else -1.0),
        -row["source_files_emitted"],
    ))
    triage_raw = source_manifest.get("binary_triage")
    triage_summary = (
        {
            k: {
                "status": v.get("status"),
                "inputs_detected": v.get("inputs_detected", len(v.get("results", []))),
            }
            for k, v in triage_raw.items()
            if isinstance(v, dict)
        }
        if isinstance(triage_raw, dict) else {}
    )
    quality_counts: dict[str, int] = {}
    for row in rows:
        key = row["quality_status"]
        quality_counts[key] = quality_counts.get(key, 0) + 1
    return {
        "schema_version": "1.1.0",
        "benchmark_type": "local-source-recovery",
        "input": source_manifest.get("input"),
        "source_recovery_status": source_manifest.get("status"),
        "source_revision": source_manifest.get("source_revision", {"status": "not_recorded"}),
        "source_output_directory": str(source_output),
        "ground_truth_directory": str(reference) if reference else None,
        "ground_truth_scoring": "token-overlap proxy only" if reference else "not measured",
        "files_inventoried": source_manifest.get("files_inventoried", 0),
        "bytes_scanned": source_manifest.get("bytes_scanned", 0),
        "original_source_detected": source_manifest.get("original_source_detected", 0),
        "original_source_copied": source_manifest.get("original_source_copied", 0),
        "archive_files_extracted": source_manifest.get("archive_files_extracted", 0),
        "archive_bytes_extracted": source_manifest.get("archive_bytes_extracted", 0),
        "reconstructed_source_files": source_manifest.get("reconstructed_source_files", 0),
        "reconstruction_status": source_manifest.get("reconstruction_status", "unknown"),
        "reconstruction": source_manifest.get("reconstruction", {}),
        "scan_completeness": source_manifest.get("scan_completeness", {"status": "unknown"}),
        "max_engine_inputs": source_manifest.get("max_engine_inputs", 1000),
        "max_native_inputs": source_manifest.get("max_native_inputs", 12),
        "kind_counts": source_manifest.get("kind_counts", {}),
        "runtime": {"platform": platform.platform(), "python": sys.version.split()[0]},
        "engine_count": len(rows),
        "engine_quality_counts": quality_counts,
        "engines": rows,
        "binary_triage": triage_summary,
        "limitations": [
            "Wall-clock times depend on machine, OS, power mode, tool version and concurrent load.",
            "File count and byte count measure output volume, not correctness.",
            "Zero-byte outputs are excluded from usable artifacts; an exit code alone is never a successful recovery.",
            "Engine quality status is derived per input and is separate from the process-reported status.",
            "Native JSON, CFG, strings and pseudocode artifacts are evidence, not original or reconstructed application source.",
            "Token overlap is lexical only; it does not establish semantic correctness or buildability.",
            "Only engines supporting the same format family can be meaningfully compared.",
        ],
    }


def run_source_benchmark(
    input_path: Path,
    output_dir: Path,
    *,
    ground_truth: Path | None = None,
    max_files: int = 20_000,
    max_total_mb: int = 4_096,
    max_engine_inputs: int = 1000,
    max_native_inputs: int = 12,
    native: bool = False,
    analysis: bool = False,
    primary_process_names: list[str] | None = None,
) -> dict[str, Any]:
    from .source_recovery import run_source_recovery

    output = output_dir.expanduser().resolve()
    source_output = output / "source-recovery"
    if source_output.exists() and any(source_output.iterdir()):
        raise SourceRecoveryError(
            f"Source-recovery benchmark output already exists: {source_output}. Use a fresh --out directory."
        )
    started = time.perf_counter()
    manifest = run_source_recovery(
        input_path, source_output, max_files=max_files,
        max_total_mb=max_total_mb, max_engine_inputs=max_engine_inputs,
        max_native_inputs=max_native_inputs, native=native, analysis=analysis,
        primary_process_names=primary_process_names,
    )
    report = build_benchmark(manifest, source_output, ground_truth=ground_truth)
    report["total_duration_seconds"] = round(time.perf_counter() - started, 4)
    output.mkdir(parents=True, exist_ok=True)
    (output / "engine-benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = [
        "# ReverseLens source-recovery benchmark",
        "",
        f"- **Input:** `{report.get('input')}`",
        f"- **Total time:** {report['total_duration_seconds']:.4f} seconds",
        f"- **Files inventoried:** {report['files_inventoried']} ({report['bytes_scanned']} bytes)",
        f"- **Original source detected / copied:** {report['original_source_detected']} / {report['original_source_copied']}",
        f"- **Archive files / bytes extracted:** {report['archive_files_extracted']} / {report.get('archive_bytes_extracted', 0)}",
        f"- **Reconstructed source files:** {report['reconstructed_source_files']}",
        f"- **Reconstruction outcome:** {report.get('reconstruction_status', 'unknown')}",
        f"- **Scan completeness:** {report.get('scan_completeness', {}).get('status', 'unknown')}",
        f"- **Engines reported:** {report['engine_count']}",
        f"- **Per-engine input budget:** {report.get('max_engine_inputs', 1000)}",
        f"- **Native analysis input budget:** {report.get('max_native_inputs', 12)}",
        f"- **Ground truth:** {report.get('ground_truth_directory') or 'not supplied'}",
        "",
        "| Format Family | Engine | Process Status | Output Quality | Inputs | Usable inputs | Source files | Pseudocode | Evidence files | Source bytes | Token F1 |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in report["engines"]:
        score = row["ground_truth_lexical_similarity"]
        f1 = f"{score['f1']:.4f}" if score.get("status") == "scored" else "—"
        lines.append(
            f"| {row['format_family']} | {row['engine_id']} | {row['status']} | {row['quality_status']} | "
            f"{row['inputs']} | {row['inputs_with_usable_output']} | {row['source_files_emitted']} | "
            f"{row['pseudocode_files_emitted']} | {row['evidence_files_emitted']} | "
            f"{row['source_bytes_emitted']} | {f1} |"
        )
    if report.get("binary_triage"):
        lines.extend(["", "## Binary Triage (non-decompilation)", "", "| Tool | Status | Inputs |", "|---|---|---:|"])
        for tool_id, info in sorted(report["binary_triage"].items()):
            lines.append(f"| {tool_id} | {info.get('status')} | {info.get('inputs_detected', 0)} |")
    lines.extend([
        "", "## Interpretation", "",
        "File volume/runtime are operational metrics. Output Quality checks non-empty artifacts per input.",
        "A native analysis artifact is evidence, not source. Token F1 is a lexical proxy only.",
        "Only compare engines within a matching format family.", "",
    ])
    (output / "engine-benchmark.md").write_text("\n".join(lines), encoding="utf-8")
    return report
