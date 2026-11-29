# Benchmark publication rules

ReverseLens does not publish scores simply because an analyzer completed. Public accuracy claims require a source-known or otherwise independently validated dataset, the exact ground-truth revision, at least three independent repetitions, and a written limitations statement.

## Required metadata

A publication record uses the benchmark-publication JSON Schema and includes:
- dataset ID/version and source/ground-truth revision;
- SHA-256 of the exact analyzed input;
- engine ID, tool version, adapter version and configuration SHA-256;
- repetition count (minimum three);
- authorization basis and explicit authorization confirmation;
- reviewer, date and approved redistribution/license review;
- aggregate metric values and limitations.

Only aggregate metrics should be included. Do not include raw decompiler outputs, captured HTML, JavaScript, request/response headers, cookies, filesystem paths, private APK names, target URLs with query strings, or proprietary source.

## Validation and public export

Validate a draft without writing a public report:

~~~bash
python scripts/validate_benchmark_publication.py --input publication.json
~~~

Public export requires publication_status=ready_for_review, authorization.confirmed=true, license_review.status=approved, at least three repetitions, non-empty aggregate metrics, and the explicit command-line confirmation:

~~~bash
python scripts/validate_benchmark_publication.py \
  --input publication.json \
  --output benchmarks/publication/public-report.json \
  --confirm-public
~~~

The command strips known local path/raw-evidence fields and refuses credential-like strings or private filesystem paths. It is a guardrail, not a full data-loss-prevention system; a human must inspect the sanitized result before release.

## Current publication status

No benchmark scores are published by Phase 6. The checked-in fixture is fictional schema data and contains no measurements. Maintainers must run source-known Android/web fixtures and independently validate the truth set before generating any public scorecard.
