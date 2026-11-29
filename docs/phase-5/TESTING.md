# Phase 5 testing guide

## Backend

Run:

\`\`\`bash
mvn -B -f backend/pom.xml verify
\`\`\`

The dossier unit tests cover:
- default secret masking and explicit reveal behavior;
- stable source artifact SHA-256 in both modes;
- evidence-path resolution and graph edge rejection when evidence hashes do not match;
- SARIF severity mapping and secret redaction.

Flyway migration V5 creates the run-scoped dossier annotation table and indexes.

## Frontend

\`\`\`bash
npm install --prefix frontend --no-audit --no-fund
npm run lint --prefix frontend
npm run build --prefix frontend
\`\`\`

The build checks the App Router workspace page, editor component, Cytoscape renderer and React Flow architecture view.

## Contracts

\`\`\`bash
python -m pip install -r requirements-dev.txt
python scripts/validate_phase0.py
python -m pytest tests -q
\`\`\`

The Phase 5 annotation schema and sample fixture are included in the existing Phase 0 contract validator. A confirmed finding fixture must include reviewer metadata, analyst notes and assessed severity.

## Manual acceptance

Use only owned or explicitly authorized APKs and fixtures:
1. Open a completed run from the workbench and inspect raw engine outputs.
2. Confirm secret-like strings are masked in preview/search; reveal only the selected preview intentionally.
3. Open a graph and follow a node/edge to its evidence path.
4. Alter a graph evidence hash in a disposable test workspace and confirm the edge is excluded.
5. Create an observation and hypothesis, then create a finding with required reviewer/notes/severity.
6. Change/delete the linked evidence and verify it is not emitted in the SARIF report.
7. Compare two runs for the same target; verify cross-target comparisons are rejected.
8. Export JSON, Markdown and SARIF and review the stated limitations.

CI does not claim that annotations have been manually validated against customer/commercial APKs or that the graph is a complete program architecture.
