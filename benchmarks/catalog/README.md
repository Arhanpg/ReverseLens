# Pinned upstream benchmark-source catalog

See [upstream-corpus-sources.json](upstream-corpus-sources.json) for the reviewed repository revisions and repository-declared license metadata.

## Usage policy

- Treat every SHA as a source pin, not an artifact digest.
- Do not redistribute sources or binaries unless the individual source license and all bundled assets have been checked for the intended model.
- A repository-level SPDX identifier is not a per-file legal opinion.
- A source repository is not benchmark-ready until a deterministic build, artifact SHA-256, toolchain manifest, supported capability map and independently reviewed expected labels are stored.
- Do not publish precision/recall/F1 when expected labels are absent or not independently verified.
- Never run an upstream training application against a public network as part of a benchmark. Use a local disposable instance with deterministic fixtures.
- The RealWorld repository record is blocked because its GitHub license metadata is `NOASSERTION`. The MAS Crackmes record remains blocked pending LGPL distribution/notice review.

## Current benchmark readiness

The fictional Conduit Mini fixture is the only executable source-known web case currently included in the repository. Juice Shop and OVAA are pinned source candidates, not verified benchmark builds. MASTG is reference material, not an APK corpus. This catalog intentionally records these distinctions rather than claiming that upstream project pins are already validated datasets.
