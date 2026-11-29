# Phase 5 review checklist

## Implemented
- [x] Run-scoped architecture/dossier APIs.
- [x] Artifact index with file categories, sizes and bounded SHA-256.
- [x] Read-only Monaco code/result preview with secret masking by default.
- [x] Explicit per-preview reveal action.
- [x] Cytoscape graph visualization and React Flow architecture view.
- [x] Graph node/edge links to run-contained source evidence.
- [x] Evidence-hash verification for graph edges.
- [x] Normalized observation search/filter by engine, capability and confidence.
- [x] Same-target build/run comparison with file and observation diffs.
- [x] Run-scoped analyst annotations with verified evidence hash.
- [x] Claim type, severity, confidence, validation state, reviewer and notes.
- [x] JSON and Markdown dossier export.
- [x] SARIF 2.1.0 export restricted to hash-valid analyst-confirmed findings.
- [x] Dossier annotation schema/fixture in Phase 0 validation.
- [x] Backend and frontend CI workflow.

## Maintainer acceptance still required
- [ ] Review the workspace on a real completed Android run with a range of selected Phase 1–4 engines.
- [ ] Inspect a real Ghidra graph and verify all visible edge links resolve to the expected evidence.
- [ ] Review secret masking against the team's supported credential formats and adjust patterns if needed.
- [ ] Verify Markdown/JSON/SARIF exports in the downstream reporting toolchain.
- [ ] Validate the UI on a small-screen viewport and on a workspace containing several thousand files.
- [ ] Confirm annotation retention, reviewer identity policy and workspace data-retention policy for the intended deployment.

The editor remains read-only. The workspace visualizes engine-produced evidence; it does not promise original-source recovery or complete inferred architecture.
