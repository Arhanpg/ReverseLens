# Phase 5 API contract

Base path: \`/api/v1/runs/{runId}\`

All path values are run-relative artifact paths, not operating-system paths. The service resolves them through the existing workspace boundary checks.

## Dossier and files

### GET /dossier
Returns the run, bounded file inventory, graph inventory, output byte count, observation count and annotation register.

### GET /preview?path={relativePath}&revealSecrets=false
Returns UTF-8 source/result text and its SHA-256. Files above 2 MiB or files not valid UTF-8 are rejected. Potential secrets are masked unless \`revealSecrets=true\` is explicitly requested.

### GET /search?q={term}&engineId={optional}&revealSecrets=false&limit=50
Searches readable artifacts within per-file and aggregate byte budgets. Search result excerpts are masked by default.

## Graphs and observations

- \`GET /graphs\` lists graph artifact metadata.
- \`GET /graph?path={relativePath}\` returns bounded nodes/edges. If an edge has an evidence path and hash, it is returned only when that file resolves within the run and its SHA-256 matches.
- \`GET /observations?query=&engineId=&confidence=&limit=500\` searches the stored normalized-observation JSON files.

Graph schema is normalized to \`nodes[]\` and \`edges[]\`. Node fields include id/label/type/evidence path/hash/attributes. Edge fields include source/target/label/type/evidence path/hash/validation status/attributes.

## Comparison

- \`GET /comparison-options\` returns recent alternative runs.
- \`GET /compare?against={otherRunId}\` compares files and normalized observations. Both runs must belong to the same target. File hashing has per-file and aggregate byte limits; un-hashed files are reported as size-only comparisons.

## Annotations

\`POST /annotations\` and \`PUT /annotations/{annotationId}\` accept:
- \`engineId\` (optional; if present it must belong to this run);
- \`evidencePath\` and \`evidenceSha256\` (required, verified against the current artifact);
- \`claimType\`: observation, hypothesis or finding;
- \`severity\`: informational, low, medium, high, critical or not_assessed;
- \`confidence\`: low, medium, high or unknown;
- \`validationStatus\`: unreviewed, confirmed, false_positive, accepted_risk or needs_more_evidence;
- \`title\` (required), \`notes\`, \`reviewer\`.

A confirmed finding requires a reviewer, non-empty notes and assessed severity. The annotation table is run-scoped and cascades on run deletion.

## Reports

- \`GET /report?format=json\`: evidence inventory, observations, annotations, graphs and limitations.
- \`GET /report?format=markdown\`: human-readable technical dossier.
- \`GET /report?format=sarif\`: SARIF 2.1.0 with only confirmed findings whose current evidence hash still matches the recorded digest.

Unreviewed observations and hypotheses are not silently promoted into SARIF findings.
