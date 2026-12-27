"""Repeatable source-recovery engine benchmark and optional ground-truth scoring.

The benchmark reports wall-clock time, emitted source volume and output coverage.
When a reference source tree is supplied it adds a token-overlap score. That score
is a lexical proxy, not a semantic-correctness measurement.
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
    ".php", ".rb", ".qml", ".lua", ".xml", ".html", ".css",
}
FORMAT_FAMILY_BY_ENGINE = {
    "ilspy": "dotnet",
    "jadx": "android",
    "apktool": "android",
    "vineflower": "jvm",
    "cfr": "jvm",
    "procyon": "jvm",
    "pycdc": "python",
    "pylingual": "python",
    "pyinstxtractor-ng": "python-package",
    "pycdc-pyinstaller": "python",
    "pylingual-pyinstaller": "python",
    "asar": "electron",
    "ghidra": "native",
    "rizin": "native",
    "angr": "native",
    "reko": "native",
}
TOKEN_RE = re.compile(r"[A-Za-z_]\w*|0x[0-9A-Fa-f]+|\d+|==|!=|<=|>=|->|::|&&|\|\||[^\s]")


def _code_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path] if path.suffix.lower() in CODE_SUFFIXES else []
    if not path.is_dir():
        return []
    return [item for item in path.rglob("*") if item.is_file() and item.suffix.lower() in CODE_SUFFIXES]


def _tokens(paths: list[Path]) -> Counter[str]:
    result: Counter[str] = Counter()
    for path in paths:
        try:
            if path.stat().st_size > 20 * 1024 * 1024:
                continue
            content = path.read_text(encoding="utf-8", errors="replace")
            result.update(TOKEN_RE.findall(content))
        except OSError:
            continue
    return result


def lexical_similarity(output_paths: list[Path], reference_root: Path) -> dict[str, Any]:
    """Compare token multisets by matching extensions; never implies semantic equivalence."""
    predicted_by_suffix: dict[str, list[Path]] = {}
    reference_by_suffix: dict[str, list[Path]] = {}
    for path in output_paths:
        predicted_by_suffix.setdefault(path.suffix.lower(), []).append(path)
    for path in _code_files(reference_root):
        reference_by_suffix.setdefault(path.suffix.lower(), []).append(path)

    comparable = sorted(set(predicted_by_suffix) & set(reference_by_suffix))
    if not comparable:
        return {"status": "not_comparable", "reason": "No matching source-language file extensions."}

    predicted = _tokens([path for suffix in comparable for path in predicted_by_suffix[suffix]])
    reference = _tokens([path for suffix in comparable for path in reference_by_suffix[suffix]])
    predicted_total, reference_total = sum(predicted.values()), sum(reference.values())
    overlap = sum((predicted & reference).values())
    precision = overlap / predicted_total if predicted_total else 0.0
    recall = overlap / reference_total if reference_total else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "status": "scored",
        "metric": "token-multiset precision/recall/F1",
        "matching_extensions": comparable,
        "predicted_tokens": predicted_total,
        "reference_tokens": reference_total,
        "overlap_tokens": overlap,
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
        "interpretation": "Lexical overlap only. It does not establish semantic correctness, buildability, or original-source recovery.",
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
    values = []
    for key in ("output", "output_directory", "output_file", "artifact", "pseudocode_json"):
        raw = row.get(key)
        if not isinstance(raw, str) or not raw:
            continue
        path = Path(raw)
        if path.exists():
            values.append(path)
    return values


def _aggregate_engine(engine_id: str, value: Any, reference: Path | None) -> dict[str, Any]:
    if not isinstance(value, dict):
        value = {}
    records = _records(value)
    paths = [path for row in records for path in _output_paths(row)]
    if value.get("engine_id") == engine_id:
        total_duration = value.get("duration_seconds")
        input_count = value.get("inputs_detected", value.get("inputs_attempted", len(records)))
        if int(value.get("inputs_attempted", 0) or 0) == 0:
            total_duration = None
        status = value.get("status", "unknown")
    else:
        measured_times = [row.get("duration_seconds") for row in records]
        total_duration = (
            sum(float(item) for item in measured_times)
            if measured_times and all(item is not None for item in measured_times)
            else None
        )
        input_count = int(value.get("inputs_detected", len(records)))
        status = value.get("status", "unknown")

    source_paths: list[Path] = []
    all_paths: set[Path] = set()
    for path in paths:
        source_paths.extend(_code_files(path))
        if path.is_file():
            all_paths.add(path)
        elif path.is_dir():
            all_paths.update(item for item in path.rglob("*") if item.is_file())
    unique_paths = sorted(set(source_paths), key=lambda item: str(item).lower())
    all_output_paths = sorted(all_paths, key=lambda item: str(item).lower())
    output_bytes = 0
    all_output_bytes = 0
    for path in unique_paths:
        try:
            output_bytes += path.stat().st_size
        except OSError:
            pass
    for path in all_output_paths:
        try:
            all_output_bytes += path.stat().st_size
        except OSError:
            pass
    row = {
        "engine_id": engine_id,
        "format_family": FORMAT_FAMILY_BY_ENGINE.get(engine_id, "other"),
        "status": status,
        "inputs": input_count,
        "duration_seconds": round(float(total_duration), 4) if total_duration is not None else None,
        "source_files_emitted": len(unique_paths),
        "source_bytes_emitted": output_bytes,
        "all_output_files": int(value.get("output_file_count", len(all_output_paths))) if value.get("engine_id") == engine_id else len(all_output_paths),
        "all_output_bytes": int(value.get("output_bytes", all_output_bytes)) if value.get("engine_id") == engine_id else all_output_bytes,
        "outputs": [str(path) for path in unique_paths[:200]],
    }
    row["ground_truth_lexical_similarity"] = (
        lexical_similarity(unique_paths, reference) if reference else {"status": "not_measured"}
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
        if isinstance(triage_raw, dict)
        else {}
    )
    return {
        "schema_version": "1.0.0",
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
        "kind_counts": source_manifest.get("kind_counts", {}),
        "runtime": {"platform": platform.platform(), "python": sys.version.split()[0]},
        "engine_count": len(rows),
        "engines": rows,
        "binary_triage": triage_summary,
        "limitations": [
            "Wall-clock times depend on machine, OS, power mode, tool version and concurrent load.",
            "File count and byte count measure output volume, not correctness.",
            "Token overlap is lexical only; identifier renaming and different control-flow representations affect the score.",
            "Use the same corpus, tool versions, configuration, hardware and timeouts when comparing runs.",
            "Only engines that support the same input format family can be meaningfully compared.",
        ],
    }


def run_source_benchmark(
    input_path: Path,
    output_dir: Path,
    *,
    ground_truth: Path | None = None,
    max_files: int = 20_000,
    max_total_mb: int = 4_096,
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
        max_total_mb=max_total_mb, native=native, analysis=analysis,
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
        f"- **Ground truth:** {report.get('ground_truth_directory') or 'not supplied'}",
        "",
        "| Format Family | Engine | Status | Inputs | Seconds | Source files | Source bytes | All files | All bytes | Token F1 |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in report["engines"]:
        score = row["ground_truth_lexical_similarity"]
        f1 = f"{score['f1']:.4f}" if score.get("status") == "scored" else "—"
        seconds = f"{row['duration_seconds']:.4f}" if row["duration_seconds"] is not None else "n/a"
        lines.append(
            f"| {row['format_family']} | {row['engine_id']} | {row['status']} | {row['inputs']} | {seconds} | "
            f"{row['source_files_emitted']} | {row['source_bytes_emitted']} | "
            f"{row['all_output_files']} | {row['all_output_bytes']} | {f1} |"
        )
    if report.get("binary_triage"):
        lines.extend(["", "## Binary Triage (non-decompilation)", "", "| Tool | Status | Inputs |", "|---|---|---:|"])
        for tool_id, info in sorted(report["binary_triage"].items()):
            lines.append(f"| {tool_id} | {info.get('status')} | {info.get('inputs_detected', 0)} |")
    lines.extend([
        "",
        "## Interpretation",
        "",
        "File volume and runtime are operational metrics. Token F1 is a lexical similarity proxy, not a semantic-equivalence score.",
        "Only compare engines within the same format family.",
        "",
    ])
    (output / "engine-benchmark.md").write_text("\n".join(lines), encoding="utf-8")
    return report
