# Shannon source review — ReverseLens — 2 January 2027

## Source identity

- Project: [KeygraphHQ/Shannon](https://github.com/KeygraphHQ/shannon)
- Supplied archive: `shannon-main.zip`
- SHA-256: `9e575c806d50c26dfe30f7ef3695741873bfecd1271f0d506eebfb79088d0fa5`
- Inventory: 410 non-directory files; approximately 12.29 MB uncompressed.
- Root license detected: AGPL-3.0.

## Decision: methodology reference only

ReverseLens already has the right architectural boundaries for analysis: authorization validation before capture, isolated engine workers, bounded network egress, immutable raw outputs, versioned normalizers and evidence-backed findings. Shannon's web-security-testing domain is related to authorized web capture, but its offensive runtime and AGPL source are not copied into ReverseLens.

## Reusable principles

- Keep target authorization separate from a scanner's technical ability to connect.
- Treat passive capture, configuration checks, authenticated testing and active scanning as distinct operation classes with separate approvals.
- Preserve exact scope, method, time window, rate/request budget and stop conditions.
- Keep raw tool output immutable; normalize it into observations; require triage before calling an observation a vulnerability.
- Store tool/adapter/model versions, evidence hashes, reproduction preconditions, confidence and reviewer decisions.
- Start non-destructively; block intrusive, credential, persistence and destructive actions unless a separate authorized test plan permits them.

## Licensing and execution

No Shannon source, prompts, exploit library, containers or dependencies were installed. Any future reuse requires deliberate AGPL compatibility review. A project README, public target or successful connection does not grant permission to test.
