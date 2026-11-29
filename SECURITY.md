# ReverseLens Security Policy

## Scope

Security reports may concern:
- control-plane, API or frontend vulnerabilities;
- worker isolation, process limits or resource-boundary failures;
- SSRF, DNS rebinding, network-egress or authorization-scope weaknesses;
- archive parsing, path traversal, decompression bombs or symlink handling;
- command injection, output rendering, secrets exposure or unsafe deletion;
- dependency and build-supply-chain issues.

Third-party analyzers have their own security policies; report upstream tool vulnerabilities to their maintainers as well.

## Reporting

Do not open public issues containing exploit details, sensitive artifacts, tokens, credentials, private captures or personal information.

Use GitHub's private vulnerability reporting feature for this repository when it is enabled. If unavailable, contact the repository maintainer through the GitHub profile and request a private channel before sending technical details.

Include, where safe:
- concise description and impact;
- affected commit, release or component;
- reproduction steps using a harmless local fixture;
- suggested mitigation;
- whether the issue affects default configuration.

## Response and disclosure

The maintainer will acknowledge reports as reasonably practicable, investigate, and coordinate remediation and disclosure with the reporter. Do not test against systems or data that you do not own or have explicit authorization to assess.

## Deployment security boundaries

- Static Android analysis workers are attached only to the internal backend network in Compose.
- Public browser capture is opt-in and uses an isolated HTTPS egress gateway. Do not attach the browser worker directly to an Internet-facing network.
- The gateway rejects non-public DNS answers and connects to numeric IP addresses; it does not decrypt TLS or inspect URL paths. Playwright scope validation remains mandatory. Add deployment-specific network/firewall policy for metadata and private ranges.
- Local training-lab browser jobs are a separate explicit mode and must use internal lab networks.
- Containers use non-root identities, read-only root filesystems, dropped capabilities, no-new-privileges and resource limits. Containers are not an adequate VM boundary for hostile binaries.
- For untrusted samples, use disposable, patched virtual machines with no sensitive shared folders, credentials or host mounts.
- Do not mount the Docker socket, host home, SSH material, cloud credentials, browser profiles or unrelated workspaces into workers.
- Set strong random POSTGRES_PASSWORD, REVERSE_LENS_WORKER_TOKEN and REVERSE_LENS_EGRESS_PROXY_TOKEN values. The public egress proxy refuses to start without a 32-character token.
- Quotas are single-installation limits, not tenant authorization. The product is a local single-user application, not a multi-tenant security boundary.
- Retention is disabled by default. Enable it only after approving backup/restore and deletion policy.
- Secret redaction is best effort and does not prove captures are free of sensitive data.

## Safe testing

Use local training targets and synthetic fixtures. Never commit third-party production data, commercial APKs, proprietary source, raw captures, credentials or private outputs. See docs/legal-and-authorization/POLICY.md and docs/threat-model/THREAT_MODEL.md.
