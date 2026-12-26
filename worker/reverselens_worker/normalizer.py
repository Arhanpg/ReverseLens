from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit, urlunsplit
from pathlib import Path

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


def _observation_limit_from_env() -> int:
    raw = os.getenv("REVERSE_LENS_MAX_OBSERVATIONS", "100000")
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError("REVERSE_LENS_MAX_OBSERVATIONS must be an integer") from exc
    if not 1000 <= value <= 2_000_000:
        raise ValueError("REVERSE_LENS_MAX_OBSERVATIONS must be between 1000 and 2000000")
    return value


MAX_OBSERVATIONS = _observation_limit_from_env()


class _ObservationRows(list):
    """List of observations with explicit knowledge of output truncation."""

    def __init__(self):
        super().__init__()
        self.truncated = False


def _mark_truncated(rows: list[dict]) -> None:
    if isinstance(rows, _ObservationRows):
        rows.truncated = True


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _canonical(kind: str, value: str) -> str:
    return f"{kind}:{' '.join(value.strip().lower().split())}"


def _observation(engine: str, capability: str, item_type: str, title: str, value: str,
                 path: Path, output_root: Path, confidence: str = "medium",
                 attributes: dict | None = None) -> dict:
    relative = path.relative_to(output_root).as_posix()
    return {
        "observation_id": str(uuid.uuid4()),
        "capability_class": capability,
        "item_type": item_type,
        "title": title[:300],
        "observed_value": value[:8000],
        "canonical_key": _canonical(item_type, value),
        "evidence_path": relative,
        "evidence_sha256": _digest(path),
        "confidence": confidence,
        "attributes": {"engine_id": engine, **(attributes or {})},
    }


def _add(rows: list[dict], *args, **kwargs) -> None:
    if len(rows) >= MAX_OBSERVATIONS:
        _mark_truncated(rows)
        return
    rows.append(_observation(*args, **kwargs))


def _manifest_observations(engine: str, path: Path, root: Path, rows: list[dict],
                           capability: str = "manifest") -> None:
    try:
        tree = ET.parse(path)
        manifest = tree.getroot()
    except (ET.ParseError, OSError):
        return
    for node in manifest:
        tag = node.tag.rsplit("}", 1)[-1]
        if tag.startswith("uses-permission") or tag == "permission":
            name = node.attrib.get(ANDROID_NS + "name")
            if name:
                _add(rows, engine, capability, "permission", "Android permission", name, path, root, "high")
    app = manifest.find("application")
    if app is None:
        return
    for component_tag in ("activity", "activity-alias", "service", "receiver", "provider"):
        for node in app.findall(component_tag):
            name = node.attrib.get(ANDROID_NS + "name")
            if name:
                value = f"{component_tag}:{name}"
                _add(rows, engine, capability, "manifest_component", "Manifest component", value, path, root, "high")


def _androguard(root: Path, rows: list[dict]) -> None:
    path = root / "raw/analysis/androguard-summary.json"
    if not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    package = data.get("package")
    if package:
        _add(rows, "androguard", "apk_parsing", "package_metadata", "Package name", str(package), path, root, "high")
    for permission in data.get("permissions", []) or []:
        _add(rows, "androguard", "apk_parsing", "permission", "Android permission", str(permission), path, root, "high")
    for key, kind in (("activities", "activity"), ("services", "service"),
                      ("receivers", "receiver"), ("providers", "provider")):
        for value in data.get(key, []) or []:
            _add(rows, "androguard", "apk_parsing", "manifest_component",
                 "Android component", f"{kind}:{value}", path, root, "high")
    for entry in data.get("dex_entries", []) or []:
        name = entry.get("name")
        if name:
            _add(rows, "androguard", "dex_analysis", "dex_entry", "DEX entry", str(name), path, root, "high")


def _xml_resource_observations(engine: str, path: Path, root: Path,
                               rows: list[dict]) -> None:
    try:
        if path.stat().st_size > 10 * 1024 * 1024:
            return
        xml_root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return
    useful_tags = {
        "string", "plurals", "item", "bool", "integer", "dimen", "color",
        "style", "declare-styleable", "attr", "public", "array",
    }
    for element in xml_root.iter():
        tag = str(element.tag).rsplit("}", 1)[-1]
        name = element.attrib.get("name")
        if tag not in useful_tags or not name:
            continue
        value = " ".join(part.strip() for part in element.itertext() if part and part.strip())
        if not value:
            value = json.dumps(element.attrib, sort_keys=True)
        safe_value = _redact(value[:1200])
        _add(rows, engine, "android_resources", "resource_value",
             "Decoded Android resource", f"{tag}/{name}={safe_value}",
             path, root, "low", {"resource_type": tag, "resource_name": str(name)})


def _json_resource_observations(engine: str, path: Path, root: Path,
                                rows: list[dict]) -> None:
    data = _load_json(path)
    if data is None:
        return
    count = 0

    def walk(value, parent_key: str = ""):
        nonlocal count
        if count >= 20000 or len(rows) >= MAX_OBSERVATIONS:
            _mark_truncated(rows)
            return
        if isinstance(value, dict):
            name = value.get("name") or value.get("resourceName")
            item_value = value.get("value")
            if name is not None and item_value is not None and not isinstance(item_value, (dict, list)):
                _add(rows, engine, "android_resources", "resource_value",
                     "Decoded Android resource", f"{parent_key}/{name}={_redact(str(item_value)[:1200])}",
                     path, root, "low", {"resource_name": str(name)})
                count += 1
            for key, child in value.items():
                if isinstance(child, (dict, list)):
                    walk(child, f"{parent_key}/{key}".strip("/"))
        elif isinstance(value, list):
            for child in value:
                if isinstance(child, (dict, list)):
                    walk(child, parent_key)

    walk(data)


def _decoded_resource_tree(engine: str, base: Path, root: Path, rows: list[dict]) -> None:
    if not base.is_dir():
        return
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix == ".xml":
            if path.name == "AndroidManifest.xml":
                _manifest_observations(engine, path, root, rows, "manifest")
            else:
                _xml_resource_observations(engine, path, root, rows)
        elif suffix == ".json":
            _json_resource_observations(engine, path, root, rows)


def _apktool(root: Path, rows: list[dict]) -> None:
    base = root / "raw/decoded"
    manifest = base / "AndroidManifest.xml"
    if manifest.is_file():
        _manifest_observations("apktool", manifest, root, rows, "manifest")
    _decoded_resource_tree("apktool", base / "res", root, rows)
    pattern_class = re.compile(r"^\.class\s+.*?\s+(L[^;]+;)", re.MULTILINE)
    pattern_method = re.compile(r"^\.method\s+.*?\s+([A-Za-z0-9_$<>-]+)\(([^)]*)\)", re.MULTILINE)
    for path in base.rglob("*.smali"):
        if len(rows) >= MAX_OBSERVATIONS:
            _mark_truncated(rows)
            break
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = pattern_class.search(content)
        if match:
            name = match.group(1).strip("L;").replace("/", ".")
            _add(rows, "apktool", "smali", "class", "Smali class", name, path, root, "medium")
        for method in pattern_method.findall(content):
            _add(rows, "apktool", "smali", "method", "Smali method", f"{path.stem}#{method[0]}", path, root, "low")


def _jadx(root: Path, rows: list[dict]) -> None:
    base = root / "raw/decompiled"
    class_pattern = re.compile(r"\b(?:public\s+|protected\s+|private\s+|abstract\s+|final\s+)*(?:class|interface|enum|record)\s+([A-Za-z_$][\w$]*)")
    package_pattern = re.compile(r"^\s*package\s+([A-Za-z0-9_.]+)\s*;", re.MULTILINE)
    method_pattern = re.compile(r"^\s*(?:public|protected|private)\s+(?:static\s+|final\s+|abstract\s+|synchronized\s+)*(?:[A-Za-z_$][\w$<>., ?\[\]]*)\s+([A-Za-z_$][\w$]*)\s*\(", re.MULTILINE)
    for path in base.rglob("*.java"):
        if len(rows) >= MAX_OBSERVATIONS:
            _mark_truncated(rows)
            break
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        package = package_pattern.search(content)
        classes = class_pattern.findall(content)
        for class_name in classes:
            fqcn = f"{package.group(1)}.{class_name}" if package else class_name
            _add(rows, "jadx", "dex_to_source", "class", "Reconstructed Java class", fqcn, path, root, "medium")
        for method in method_pattern.findall(content):
            _add(rows, "jadx", "dex_to_source", "method", "Reconstructed Java method", f"{path.stem}#{method}", path, root, "low")


def _safe_endpoint(value: str) -> str | None:
    try:
        parsed = urlsplit(value)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            return None
        host = parsed.hostname.lower()
        port = parsed.port
        netloc = host if port is None else f"{host}:{port}"
        path = parsed.path or "/"
        # Query, fragment and user-info are intentionally removed to avoid copying tokens.
        return urlunsplit((parsed.scheme.lower(), netloc, path, "", ""))
    except ValueError:
        return None


def _source_strings(root: Path, rows: list[dict]) -> None:
    base = root / "raw/decompiled"
    if not base.exists():
        return
    url_pattern = re.compile(r"https?://[^\s\"'<>]{4,1024}", re.IGNORECASE)
    literal_pattern = re.compile(r'"((?:[^"\\]|\\.){4,256})"')
    secret_pattern = re.compile(r"(password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|cookie)", re.IGNORECASE)
    for path in base.rglob("*.java"):
        if len(rows) >= MAX_OBSERVATIONS:
            _mark_truncated(rows)
            break
        try:
            if path.stat().st_size > 5 * 1024 * 1024:
                continue
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        seen_endpoints: set[str] = set()
        for match in url_pattern.findall(content):
            safe = _safe_endpoint(match.rstrip(").,;"))
            if safe and safe not in seen_endpoints:
                seen_endpoints.add(safe)
                _add(rows, "jadx", "dex_to_source", "endpoint", "Client-visible URL string", safe, path, root, "medium")
        seen_strings: set[str] = set()
        for match in literal_pattern.finditer(content):
            value = match.group(1).strip()
            line_start = content.rfind("\n", 0, match.start()) + 1
            context = content[line_start:match.start()]
            if len(value) < 4 or value in seen_strings or secret_pattern.search(context) or secret_pattern.search(value):
                continue
            if "://" in value or re.fullmatch(r"[A-Za-z0-9+/=_-]{40,}", value):
                continue
            seen_strings.add(value)
            _add(rows, "jadx", "dex_to_source", "string_literal", "Reconstructed string literal", value, path, root, "low")


def _apkid(root: Path, rows: list[dict]) -> None:
    """Normalize APKiD's files[].matches category arrays from retained or live raw output."""
    summary = root / "raw/apkid-summary.json"
    matches_root = root / "raw/matches"
    candidates: list[Path] = []
    if summary.is_file():
        candidates.append(summary)
    if matches_root.is_dir():
        # APKiD versions have emitted JSON at paths without a .json suffix. Ignore
        # non-JSON APK/temp files after a bounded parse attempt.
        candidates.extend(path for path in matches_root.rglob("*") if path.is_file())

    capability_by_category = {
        "compiler": "compiler_detection",
        "packer": "packer_detection",
        "protector": "protector_detection",
        "anti_debug": "anti_analysis_detection",
        "anti_vm": "anti_analysis_detection",
        "anti_emulator": "anti_analysis_detection",
        "obfuscator": "obfuscation_detection",
        "yara_issue": "tool_diagnostic",
    }
    seen: set[tuple[str, str, str]] = set()
    seen_paths: set[str] = set()

    for path in candidates:
        relative = path.relative_to(root).as_posix()
        if relative in seen_paths:
            continue
        seen_paths.add(relative)
        try:
            if path.stat().st_size > 30 * 1024 * 1024:
                continue
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            continue

        if isinstance(data, dict) and isinstance(data.get("files"), list):
            file_records = data["files"]
        elif isinstance(data, list):
            file_records = data
        elif isinstance(data, dict) and isinstance(data.get("matches"), dict):
            file_records = [data]
        else:
            continue

        for file_record in file_records:
            if not isinstance(file_record, dict):
                continue
            matches = file_record.get("matches")
            if not isinstance(matches, dict):
                continue
            raw_filename = str(file_record.get("filename") or file_record.get("file") or "unknown")
            source_file = Path(raw_filename.replace("\\", "/")).name or "unknown"

            for raw_category, raw_signatures in matches.items():
                category = re.sub(r"[^a-z0-9]+", "_", str(raw_category).lower()).strip("_")
                signatures = raw_signatures if isinstance(raw_signatures, list) else [raw_signatures]
                for signature in signatures:
                    if signature is None or isinstance(signature, (dict, list)):
                        continue
                    value = str(signature).strip()
                    if not value:
                        continue
                    key = (source_file, category, value)
                    if key in seen:
                        continue
                    seen.add(key)

                    capability = capability_by_category.get(category, "apkid_detection")
                    confidence = "low" if category == "yara_issue" or value.lower().startswith("unknown") else "medium"
                    _add(
                        rows, "apkid", capability, "fingerprint",
                        f"APKiD {category.replace('_', ' ').title()} match",
                        f"{category}: {value}", path, root, confidence,
                        {
                            "detection_category": category,
                            "source_file": source_file,
                            "validation_status": "tool_signature_match",
                        },
                    )


def _bundletool(root: Path, rows: list[dict]) -> None:
    manifest = root / "raw/manifest.xml"
    if manifest.is_file():
        _manifest_observations("bundletool", manifest, root, rows, "aab_processing")
    inventory = root / "raw/split-inventory.json"
    if inventory.is_file():
        try:
            data = json.loads(inventory.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
        for split in data.get("splits", []) or []:
            name = split.get("name")
            if name:
                _add(rows, "bundletool", "split_apk_processing", "apk_split", "APK split",
                     str(name), inventory, root, "high", {"size_bytes": split.get("size_bytes")})



_SECRET_VALUE = re.compile(
    r"(?i)(?:(?-i:AIza[0-9A-Za-z_-]{35})|AKIA[0-9A-Z]{16}|(?:gh[pousr]_[A-Za-z0-9_]{20,})|"
    r"(?:sk-[A-Za-z0-9_-]{20,})|(?:xox[baprs]-[0-9A-Za-z-]{10,})|(?:Bearer\s+[A-Za-z0-9._~-]{12,})|"
    r"(?:eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}))"
)


def _redact(value: object) -> str:
    return _SECRET_VALUE.sub("[REDACTED_CANDIDATE]", str(value)[:8000])


def _load_json(path: Path):
    try:
        if not path.is_file() or path.stat().st_size > 30 * 1024 * 1024:
            return None
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return None


def _specialist(engine: str, root: Path, rows: list[dict]) -> None:
    if engine == "apkeditor":
        output = root / "raw/apkeditor"
        _decoded_resource_tree(engine, output / "decoded-xml", root, rows)
        _decoded_resource_tree(engine, output / "decoded-json", root, rows)

    elif engine == "hermes-dec":
        for path in (root / "raw/hermes/bundle.pseudo.js", root / "raw/hermes/bundle.hasm"):
            if not path.is_file():
                continue
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            line_count = content.count("\n") + (1 if content else 0)
            _add(rows, engine, "hermes_bytecode", "reconstruction_summary",
                 "Hermes reconstructed artifact", f"{path.name}: {line_count} lines",
                 path, root, "medium", {"line_count": line_count,
                 "note": "Reconstructed output is approximate and is not source-equivalence proof."})

    elif engine == "blutter":
        base = root / "raw/blutter"
        files = [item for item in base.rglob("*") if item.is_file()] if base.is_dir() else []
        by_extension: dict[str, int] = {}
        total_bytes = 0
        for item in files:
            suffix = item.suffix.lower() or "[no-extension]"
            by_extension[suffix] = by_extension.get(suffix, 0) + 1
            total_bytes += item.stat().st_size
        if files:
            inventory_path = root / "raw/blutter-output-inventory.json"
            inventory_path.write_text(json.dumps({
                "file_count": len(files), "total_bytes": total_bytes,
                "extensions": dict(sorted(by_extension.items())),
                "files": [
                    {"path": item.relative_to(root).as_posix(), "size_bytes": item.stat().st_size}
                    for item in sorted(files)
                ],
            }, indent=2, sort_keys=True), encoding="utf-8")
            _add(rows, engine, "flutter_aot", "reconstruction_inventory",
                 "Blutter Flutter AOT output inventory",
                 f"{len(files)} files, {total_bytes} bytes",
                 inventory_path, root, "medium",
                 {"file_count": len(files), "total_bytes": total_bytes,
                  "extensions": by_extension})
        for name in ("pp.txt", "objs.txt", "blutter_frida.js"):
            path = base / name
            if not path.is_file():
                continue
            try:
                line_count = sum(1 for _ in path.open("r", encoding="utf-8", errors="replace"))
            except OSError:
                continue
            _add(rows, engine, "dart_object_pool", "object_pool_summary",
                 "Blutter generated artifact", f"{name}: {line_count} lines",
                 path, root, "medium", {"line_count": line_count})

    elif engine == "ghidra":
        functions, edges = [], []
        base = root / "raw/ghidra-export"
        for path in sorted(base.glob("*.json")):
            data = _load_json(path)
            if not isinstance(data, dict) or not isinstance(data.get("functions"), list):
                continue
            function_items = data.get("functions", [])
            if isinstance(function_items, list) and len(function_items) > MAX_OBSERVATIONS:
                _mark_truncated(rows)
            for item in function_items[:MAX_OBSERVATIONS] if isinstance(function_items, list) else []:
                if not isinstance(item, dict) or not item.get("entry"):
                    continue
                name, entry = str(item.get("name") or "FUN_"), str(item["entry"])
                functions.append({
                    "id": entry, "name": name, "binary": data.get("binary_name"),
                    "pseudocode": str(item.get("pseudocode") or ""),
                    "pseudocode_available": bool(item.get("pseudocode")),
                })
                _add(rows, engine, "native_pseudocode", "native_function",
                     "Ghidra native function", f"{name}@{entry}", path, root, "medium",
                     {"binary": data.get("binary_name"), "language_id": data.get("language_id")})
            for edge in data.get("call_edges", [])[:50000]:
                if isinstance(edge, dict) and edge.get("caller") and edge.get("callee"):
                    edges.append({
                        "from": str(edge["caller"]), "to": str(edge["callee"]),
                        "caller_name": str(edge.get("caller_name", "")),
                        "callee_name": str(edge.get("callee_name", "")),
                        "evidence_path": path.relative_to(root).as_posix(),
                        "evidence_sha256": _digest(path),
                        "validation_status": "static_reference",
                    })
        if functions or edges:
            graph_dir = root / "graphs"
            graph_dir.mkdir(exist_ok=True)
            graph_path = graph_dir / "call-graph.json"
            graph_path.write_text(json.dumps({
                "schema_version": "1.0.0", "graph_type": "native_call_graph",
                "nodes": functions, "edges": edges,
                "limitations": [
                    "Static disassembler references are not proof of runtime execution.",
                    "Only functions and edges emitted by configured Ghidra runs are shown.",
                ],
            }, indent=2, sort_keys=True), encoding="utf-8")
            _add(rows, engine, "native_call_graph", "call_graph_summary",
                 "Native static call graph", f"{len(functions)} functions, {len(edges)} call edges",
                 graph_path, root, "medium",
                 {"function_count": len(functions), "edge_count": len(edges)})

    elif engine == "apkleaks":
        path = root / "raw/apkleaks/results.json"
        data = _load_json(path)
        candidates = (
            data if isinstance(data, list)
            else data.get("results", data.get("findings", [])) if isinstance(data, dict)
            else None
        )
        if data is not None and isinstance(candidates, list):
            if len(candidates) > MAX_OBSERVATIONS:
                _mark_truncated(rows)
            for item in candidates[:MAX_OBSERVATIONS]:
                value = _redact(item if isinstance(item, str) else json.dumps(item, sort_keys=True))
                _add(rows, engine, "uri_extraction", "apk_candidate",
                     "APKLeaks URI/string candidate", value, path, root, "low",
                     {"validation_status": "unverified_candidate"})
        else:
            stdout_path = root / "logs/command-1.stdout.txt"
            if stdout_path.is_file():
                ansi_re = re.compile(r"\x1b\[[0-9;]*m")
                section = None
                for raw_line in stdout_path.read_text(encoding="utf-8", errors="replace").splitlines()[:5000]:
                    line = ansi_re.sub("", raw_line).strip()
                    if not line:
                        continue
                    sec_match = re.fullmatch(r"\[([A-Za-z0-9_.-]+)\]", line)
                    if sec_match:
                        section = sec_match.group(1)
                        continue
                    if section and line.startswith("- "):
                        value = _redact(f"[{section}] {line[2:].strip()}")
                        _add(rows, engine, "uri_extraction", "apk_candidate",
                             "APKLeaks partial stdout candidate", value, stdout_path, root, "low",
                             {"validation_status": "unverified_candidate", "category": section,
                              "source": "stdout_fallback"})

    elif engine == "exodus-standalone":
        path = root / "raw/exodus/report.json"
        data = _load_json(path)
        trackers = data.get("trackers", []) if isinstance(data, dict) else []
        if isinstance(trackers, list) and len(trackers) > MAX_OBSERVATIONS:
            _mark_truncated(rows)
        for tracker in trackers[:MAX_OBSERVATIONS] if isinstance(trackers, list) else []:
            if isinstance(tracker, dict) and tracker.get("name"):
                _add(rows, engine, "tracker_signature_matching", "tracker",
                     "Exodus tracker signature", str(tracker["name"]), path, root, "medium",
                     {"tracker_id": tracker.get("id"),
                      "validation_status": "signature_match_not_runtime_confirmation"})

    elif engine == "mobsf":
        path = root / "raw/mobsf/mobsf-report.json"
        data = _load_json(path)
        if isinstance(data, dict):
            summary = {
                "manifest_analysis_sections": len(data.get("manifest_analysis", {}))
                if isinstance(data.get("manifest_analysis"), dict) else 0,
                "code_analysis_sections": len(data.get("code_analysis", {}))
                if isinstance(data.get("code_analysis"), dict) else 0,
                "file_analysis_sections": len(data.get("file_analysis", {}))
                if isinstance(data.get("file_analysis"), dict) else 0,
            }
            _add(rows, engine, "mobile_static_analysis", "mobsf_summary",
                 "MobSF static-analysis report", json.dumps(summary, sort_keys=True),
                 path, root, "medium",
                 {"validation_status": "tool_report_requires_analyst_review"})

def normalize_engine_with_metadata(engine_id: str, output_root: Path) -> tuple[list[dict], dict]:
    rows = _ObservationRows()
    if engine_id == "androguard":
        _androguard(output_root, rows)
    elif engine_id == "apktool":
        _apktool(output_root, rows)
    elif engine_id == "jadx":
        _jadx(output_root, rows)
        _source_strings(output_root, rows)
    elif engine_id == "apkid":
        _apkid(output_root, rows)
    elif engine_id == "bundletool":
        _bundletool(output_root, rows)
    elif engine_id in {"apkeditor", "hermes-dec", "blutter", "ghidra",
                       "apkleaks", "exodus-standalone", "mobsf"}:
        _specialist(engine_id, output_root, rows)

    metadata = {
        "limit": MAX_OBSERVATIONS,
        "emitted": len(rows),
        "truncated": rows.truncated,
        "omitted_count": None if rows.truncated else 0,
        "omitted_count_exact": not rows.truncated,
        "truncation_reason": "max_observations_reached" if rows.truncated else None,
    }
    return list(rows), metadata


def normalize_engine(engine_id: str, output_root: Path) -> list[dict]:
    """Backward-compatible observations-only interface."""
    observations, _ = normalize_engine_with_metadata(engine_id, output_root)
    return observations
