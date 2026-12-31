# ECC, Obscura and Unslop Adoption — technical-analysis

Status: proposed architecture and skill-pack adoption. This document does not assert that upstream runtime code, binaries, hooks, agents, MCP servers or providers have been installed.

## Upstream references and license boundaries

- ECC: https://github.com/affaan-m/ECC (MIT). Adapt the harness-neutral engineering patterns and skill concepts; do not claim native hook parity in every harness.
- Obscura: https://github.com/h4ckf0r0day/obscura (Apache-2.0). Treat the upstream Rust browser engine as a separate dependency to evaluate and pin, not code to paste indiscriminately into this repository.
- Unslop: https://github.com/heydamir/unslop (CC BY 4.0). Preserve attribution to Damir Sokolovsky in any copy/adaptation and retain the license notice. Create domain-specific additions here rather than silently stripping source attribution.

## Portable ECC patterns to apply in this domain

1. Research first: inspect the repository, current branch, architecture, tests and existing contracts before planning edits.
2. Plan → test → implement → review → verify → document. Keep a concise work plan and test evidence for substantial changes.
3. Prefer focused, activation-based skill units with YAML frontmatter, clear non-triggers, required tools, workflow steps, examples, anti-patterns and related skills.
4. Separate skill (knowledge), agent (delegated executor), command (explicit user action), hook (event automation) and rule (always-loaded constraint).
5. Keep shared behavior harness-neutral. Put platform-specific loading and lifecycle adaptation at the boundary; document capability gaps rather than claiming parity.
6. Continuous learning must be evidence-backed: capture sanitized observations, score candidate instincts, verify usefulness, then promote to reviewed skills. Never promote raw transcripts, secrets or unreviewed tool output.
7. Add regression fixtures for prompt injection, malicious tool output, secrets, path traversal, destructive operations and failed verification.
8. Keep context efficient: selective skill activation; avoid loading every skill or MCP tool schema into every agent session.
9. Report exact changed files, test commands, pass/fail outcomes, unresolved risks and rollback method.

## Domain-specific Obscura patterns

Use a browser capability contract, not direct ad hoc browser calls:
- Session lifecycle: create, attach, navigate, wait for explicit readiness, inspect, act, capture, persist, close.
- Extraction outputs: URL, title, HTTP status, text/markdown/links, timestamps, source identifier, capture method and evidence hash.
- Browser contexts: named identity, cookie/storage boundary, proxy policy, viewport/device profile and explicit retention.
- Safe network policy: URL parsing, private/loopback/link-local address checks, redirect revalidation, DNS rebinding defense, request interception and robots/terms policy.
- Operational bounds: navigation/script deadlines, response/body limits, per-domain concurrency, rate limits, worker recycling, process memory caps and backpressure.
- Observability: session/run IDs, navigation event stream, structured errors, metrics, screenshot/DOM artifacts and reproducible traces.
- Integrations: prefer a supported MCP server when stateful interactive browsing is genuinely required; use CLI/API wrappers for stateless extraction. Expose only tools necessary for the task.

## Domain-specific Unslop design QA

Before changing an interface, inspect the actual page in a browser and record a visual audit. State:
- Product and intended user
- Distinct character
- Product's natural visual world
- One or two high-value visual moments
- One product-specific signature detail

Then audit spacing, color, icons, copy, typography, layout, details, visuals and motion. Preserve working features and information architecture. Remove generic gradients/glows, emoji decoration, fake proof, inconsistent spacing and excessive badges where they appear. Use real data and asset provenance. Verify responsiveness, keyboard access, contrast and localization; for RTL/CJK text follow script-specific rules.

## Skill/agent responsibilities for this repository

- Author this repository's domain skills and examples; keep skill content focused and triggerable.
- Use ECC-style plan/test/review/verify behavior for every nontrivial task.
- Invoke Obscura only through an approved browser adapter/capability contract; do not expose arbitrary network or filesystem access.
- Apply Unslop visual QA only where this repository owns a UI surface.
- Boss-Agent may route to this repository's declared capability manifest; it must not invent or claim a capability that is not implemented and tested.

## Proposed roadmap extension (append-only)

- **Domain phase A — Inventory:** map existing workflows, skills, agents, hooks and verification gates; identify overlaps and gaps.
- **Domain phase B — Skills:** create small SKILL.md units for the domain's recurring work, including triggers, non-triggers, input/output contracts and evaluation cases.
- **Domain phase C — Browser capability:** define allowed origins, action allowlist, identity isolation, retention, SSRF protection and timeout/resource budgets before integration.
- **Domain phase D — Quality gates:** add deterministic fixtures and evidence-based verification for the domain's outputs.
- **Domain phase E — Continuous learning:** convert repeated verified outcomes into reviewed skills with provenance and rollback.
- **Domain phase F — Harness adapters:** publish capability status per supported harness; don't duplicate source skill content where one canonical file plus thin adapter will work.

## Adoption gate

A planned item becomes implemented only after its source file exists, the owner tests pass, security controls are exercised, and the capability manifest is updated with evidence. No credentials, personal browser profiles, session cookies, or live customer data belong in this repository.
