# ReverseLens: authorized product intelligence and tool-benchmark architecture

**Status:** architecture extension and benchmark plan. Preserve the current local-first, evidence-led workbench and its audited adapters.

## 1. Responsibility boundary

ReverseLens inspects software and product artifacts for which the operator has authorization: Android packages, web applications, Windows desktop apps, native binaries, and project/media formats. It produces reproducible observations, not claims that reconstructed output equals original source. A screenshot proves a visual state only; a decompiler output proves a tool's interpretation, not authorship.

Keep capture, extraction, analysis, runtime observation and reporting as separate evidence stages.

## 2. Five analysis architectures

| Candidate | Method | Strength | Weakness |
|---|---|---|---|
| R1 static package inspection | Manifest/resources/dependency/package parsers, hashes and metadata | Cheap, deterministic, broad initial inventory | Cannot prove runtime behavior or server-side logic |
| R2 multi-tool static analysis | Disassembler/decompiler/resource tools with normalized outputs | Triangulates implementation clues | Tool/version differences and false confidence from reconstructed code |
| R3 dynamic black-box testing | UI automation, network observation in authorized lab, runtime traces and state transitions | Reveals actual behavior and failure cases | Coverage depends on test accounts, environment and actions |
| R4 hybrid evidence graph | Join package symbols, dependency/call graph, UI flows, runtime events, assets and version IDs | Cross-layer traceability and comparison | Entity resolution and graph maintenance cost |
| R5 hypothesis-driven reproduction | Start from a specific claim; run minimal reproduction/controlled UI scenario; collect differential evidence | Highest confidence when a question is testable | Slower and cannot prove behavior outside tested conditions |

**Provisional choice:** R4 as the evidence backbone with R1/R2 for breadth and R3/R5 for claims needing runtime proof.

## 3. Evidence model

Every observation needs artifact hash, app/product identity, package/build/version, target environment, collection time, tool/version/config, authorization basis, operation performed, source location (file/symbol/route/screen/time), confidence and limitations.

Evidence classes:
- direct static observation;
- tool-derived reconstruction;
- runtime observation;
- user-provided documentation;
- public vendor statement;
- independent external source;
- analyst inference;
- unverified hypothesis.

Do not merge these classes into one unlabelled summary. Contradictions remain linked and visible.

## 4. Workflow

1. Confirm ownership/authorization and exact target identity.
2. Snapshot input files and hash them; do not mutate the source archive.
3. Identify format, platform, architecture and dependencies.
4. Select the minimal safe toolchain based on format and question.
5. Run static inspection in a restricted workspace.
6. For runtime claims, create a test plan and run in isolated emulator/VM/browser profile.
7. Capture before/after screenshots, logs and test result with exact build identity.
8. Normalize evidence; link artifacts to observations and claims.
9. Reproduce critical findings independently or label them lower confidence.
10. Publish sanitized dossier with explicit limitations.

Third-party code, binaries and package scripts are untrusted; no arbitrary execution on the host. Use sandbox/VM for untrusted builds. Do not publish tokens, personal data, private app binaries or proprietary code fragments to GitHub.

## 5. Five test strategies for reverse-engineering tools

- Unit tests for file parsers and normalizers.
- Golden corpus with known package structures and expected metadata.
- Cross-tool differential checks (e.g. manifest parser vs platform build tools).
- Runtime scenario tests with expected state and verified build identity.
- Reproducibility tests: same input hash + tool versions -> same normalized output, where deterministic.

Track false positives/negatives, parser coverage, crash rate, time, memory, license compatibility and human verification burden. Distinguish unsupported format from tool failure and incomplete evidence.

## 6. Clean-room and licensing

Study public workflows and open-source code only within license and terms. Record exact upstream repository, commit, license file, dependencies and modifications. Do not copy proprietary source, assets, templates or undocumented APIs. For commercial reuse, require a license and patent/notice review. A source repository's license does not automatically cover embedded model weights, sample data, fonts or binaries.

## 7. App and game intelligence handoff

App-Analysis-Final- receives a dossier of verified observations, source references, screenshots and limitations. Top-Open-Source-repos receives reusable patterns only after source/license/security review. BUSINESS- receives product-level implications as hypotheses, never as measured commercial truth. ReverseLens does not decide customer demand or revenue.

## 8. Acceptance

A report is publishable only when the exact app/build identity, evidence manifest, authorization, tools/versions, reproducible steps and limitation section are present. High-confidence findings require direct evidence or independent reproduction.
