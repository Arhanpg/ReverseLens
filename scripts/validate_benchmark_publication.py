#!/usr/bin/env python3
"""Validate and explicitly sanitize a reproducible public benchmark metadata record."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schemas" / "benchmark-publication.schema.json"
SECRET = re.compile(
    r"(?i)(?:bearer\s+[A-Za-z0-9._~+/-]+=*|(?:api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*[^,\s]+)"
)
PRIVATE_KEYS = {
    "workspace_path", "absolute_path", "artifact_paths", "evidence_path",
    "raw_evidence", "raw_output", "source_code", "html", "headers",
    "cookies", "authorization_header", "local_path", "private_path", "capture_manifest",
}


def sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: sanitize(item)
            for key, item in value.items()
            if key.lower() not in PRIVATE_KEYS
        }
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, str):
        if SECRET.search(value):
            raise ValueError("Record contains a credential-like value; remove it before publication.")
        if re.search(r"(?i)(?:^|[\s\"'])/(?:workspace|home|tmp|private|captures)(?:/|[\s\"']|$)", value):
            raise ValueError("Record contains a local/private filesystem path.")
        return value
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Metrics must be finite numbers.")
    return value


def validate_record(value: dict[str, Any]) -> list[str]:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    return [error.message for error in sorted(validator.iter_errors(value), key=lambda item: list(item.path))]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Benchmark publication JSON record.")
    parser.add_argument("--output", type=Path, help="Destination for the sanitized public record.")
    parser.add_argument("--confirm-public", action="store_true",
                        help="Explicitly confirm authorization and license review for public publication.")
    args = parser.parse_args()

    try:
        record = json.loads(args.input.read_text(encoding="utf-8"))
        if not isinstance(record, dict):
            raise ValueError("Benchmark record must be a JSON object.")
        sanitized = sanitize(record)
        errors = validate_record(sanitized)
        if errors:
            raise ValueError("Schema validation failed: " + "; ".join(errors))
        if args.confirm_public:
            if sanitized.get("publication_status") != "ready_for_review":
                raise ValueError("Only ready_for_review records can be explicitly published.")
            if sanitized["authorization"]["confirmed"] is not True:
                raise ValueError("Public publication requires confirmed authorization.")
            if sanitized["license_review"]["status"] != "approved":
                raise ValueError("Public publication requires an approved license/redistribution review.")
            if sanitized["repetitions"] < 3 or not sanitized["metrics"]:
                raise ValueError("Public publication requires at least three repetitions and measured metrics.")
            sanitized["publication_status"] = "published"
            if not args.output:
                raise ValueError("--output is required with --confirm-public.")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(sanitized, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            print("Sanitized publication written to " + str(args.output))
        else:
            if args.output:
                raise ValueError("Writing a public artifact requires the explicit --confirm-public flag.")
            print("Benchmark metadata is schema-valid. No public artifact was written.")
            print("Use --confirm-public only after human authorization/license review and measured repetitions.")
        return 0
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print("benchmark-publication: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
