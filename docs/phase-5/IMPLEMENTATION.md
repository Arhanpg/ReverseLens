# Phase 5 — Architecture Explorer and Professional Dossier

## Scope

Phase 5 adds an evidence-first workspace for existing Android analysis runs. It does not introduce new decompilers or claim to reproduce original source. The workspace indexes the outputs already produced by the selected engines and links all analyst review to immutable run artifacts.

## Delivered

- A run workspace route at \`/runs/{runId}\`, linked from the existing Android workbench.
- Artifact browser with engine/category/path filtering and read-only Monaco code/result preview.
- Secret masking by default in text preview and search; a user must explicitly reveal the selected preview to view unmasked text.
- Cytoscape interactive graph viewer for native call/dependency style graphs and React Flow architecture view.
- Graph nodes and edges can navigate to their source evidence. An edge with an explicit evidence hash is included only if the referenced artifact exists and its SHA-256 matches.
- Normalized-observation search/filter by text, engine and confidence.
- Same-target run comparison: added/removed/changed files where a full hash is available, size-only differences where the configured hash budget is exceeded, and normalized observation additions/removals.
- Persistent analyst annotations with evidence path and SHA-256 verification, claim type, severity, confidence, review state, reviewer and notes.
- JSON and Markdown dossier exports and SARIF 2.1.0 export. SARIF includes only analyst-confirmed findings whose evidence still exists and hashes to the recorded digest.
- Dossier annotation JSON Schema and illustrative fixture are included in Phase 0 contract validation.

## Backend routes

All routes are scoped to a single stored analysis run:

| Method | Route | Purpose |
|---|---|---|
| GET | \`/api/v1/runs/{runId}/dossier\` | Run summary, file inventory, graphs and annotations |
| GET | \`/api/v1/runs/{runId}/preview?path=...\` | Bounded UTF-8 preview; secrets masked unless explicitly revealed |
| GET | \`/api/v1/runs/{runId}/observations\` | Search/filter normalized observations |
| GET | \`/api/v1/runs/{runId}/graphs\` | Graph inventory |
| GET | \`/api/v1/runs/{runId}/graph?path=...\` | Bounded graph data with evidence validation |
| GET | \`/api/v1/runs/{runId}/search?q=...\` | Bounded text search across readable artifacts |
| GET | \`/api/v1/runs/{runId}/comparison-options\` | Other runs available for comparison |
| GET | \`/api/v1/runs/{runId}/compare?against=...\` | Same-target build/run diff |
| GET/POST | \`/api/v1/runs/{runId}/annotations\` | List/create analyst annotations |
| PUT/DELETE | \`/api/v1/runs/{runId}/annotations/{annotationId}\` | Update/delete annotations |
| GET | \`/api/v1/runs/{runId}/report?format=json\` | JSON dossier |
| GET | \`/api/v1/runs/{runId}/report?format=markdown\` | Markdown dossier |
| GET | \`/api/v1/runs/{runId}/report?format=sarif\` | SARIF 2.1.0 confirmed findings |

The existing run service resolves each relative file through the run workspace boundary. Dossier APIs reuse that safe resolution and do not accept arbitrary filesystem paths.

## Data and evidence semantics

A dossier annotation is run-scoped and records:
- claim type: observation, hypothesis or finding;
- severity: informational, low, medium, high, critical or not assessed;
- confidence: low, medium, high or unknown;
- validation: unreviewed, confirmed, false positive, accepted risk or needs more evidence;
- the evidence artifact's relative path and SHA-256;
- optional engine ID, reviewer and analyst notes.

On create/update, the API verifies the file belongs to the selected run and recomputes its SHA-256. If an engine ID is supplied, it must be selected for that run and the evidence path must be inside that engine's output directory. A confirmed finding requires a reviewer, explanatory notes and an assessed severity.

Observations and hypotheses are kept distinct from confirmed findings. SARIF export includes only annotations whose claim type is finding, review state is confirmed, evidence file still exists and recomputed SHA-256 equals the stored digest. A changed/missing file is not exported as a confirmed SARIF result.

## Size and safety limits

- Text preview: 2 MiB maximum per file; invalid UTF-8 and binary files are rejected from the text viewer.
- Graph JSON: 12 MiB maximum; maximum 20,000 nodes and 50,000 edges returned.
- File inventory: maximum 10,000 entries returned.
- Per-file SHA-256 hashing: files up to 40 MiB; total hashed bytes in one dossier summary/comparison are bounded.
- Observation arrays: maximum 20 MiB each and a bounded aggregate read budget.
- Search: 512 KiB maximum per file, 24 MiB total scan budget and 100 results per query.
- Comparison: maximum 5,000 file entries and 300 MiB aggregate hashed bytes.
- Annotation evidence verification: maximum 100 MiB per artifact.

Potential secrets are masked by default in preview/search and redacted in generated report text. Explicit reveal applies only to the selected preview/search request; no unmasked copy is written back to the workspace.

## Visualization semantics

Cytoscape renders graph JSON artifacts with node/edge IDs, labels, links and evidence properties. React Flow presents the same graph as a movable architecture view. Edges are not inferred when absent from engine output. Static call/dependency edges remain labelled as static evidence and are not claimed as observed runtime behavior.

Graph viewer currently supports the node/edge formats emitted by Ghidra and compatible JSON graph exporters. Unsupported or absent graph artifacts remain an empty state rather than being synthesized into a misleading topology.

## Comparison semantics

Comparisons are allowed only between runs belonging to the same target. Files under the input and report directories are excluded from the output comparison. Files within hashing limits are compared by SHA-256. When the per-file/aggregate hashing budget is exceeded, only size differences are reported; the service does not claim identical content from equal sizes.

Normalized observations are compared by engine ID, capability class and canonical key. This is a recovery inventory diff, not a source-level semantic diff. Different engine versions/configurations can produce different artifacts from the same input.

## Known boundaries and maintainer acceptance

- The UI is designed for the existing Android run store. The web-capture workspace is not yet unified with Android runs.
- The current editor is read-only. It does not patch decompiled code or repackage applications.
- Architecture layout is a visualization of emitted graph topology; it is not a full inferred program architecture.
- The current file preview is text-based. Large/binary assets remain downloadable.
- Secret masking is best-effort pattern-based redaction, not a complete credential-detection guarantee. Protect the workspace and exported raw files.
- SARIF export intentionally excludes observations/hypotheses and only includes reviewed, hash-valid findings.
- Manual validation is still required for findings and for large real-world graph workspaces.

See [Phase 5 API](API.md), [Phase 5 testing guide](TESTING.md) and [Phase 5 checklist](../PHASE_5_CHECKLIST.md).
