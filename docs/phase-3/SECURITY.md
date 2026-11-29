# Phase 3 web capture security review

The Phase 3 URL-scope controls remain in place and Phase 6 adds a network-layer egress gateway for public targets.

| Threat | Control |
|---|---|
| Out-of-scope navigation/redirect | Exact hostname, allowed-port and path-prefix checks on every browser request |
| Encoded path traversal | Repeated URL decoding and dot-segment/backslash/NUL rejection |
| Private-infrastructure SSRF | Browser validation plus a proxy that checks every DNS answer against globally-routable IP policy |
| DNS rebinding | Egress proxy connects to the validated numeric IP, not a second hostname resolution |
| Direct browser Internet escape | Browser worker has no public-egress network; only the proxy has it |
| Arbitrary CONNECT tunnelling | Proxy accepts authenticated CONNECT on port 443 only and matches job-specific exact-host credentials |
| Unbounded network transfer | Header size, connection count, tunnel idle time and per-direction byte ceilings; production network policy must add aggregate/job limits |
| State-changing browser requests | Playwright permits only GET/HEAD |
| Credential persistence | No imported cookies or login; sensitive headers/query values redacted in stored evidence |
| Worker compromise | Non-root, read-only root FS, dropped capabilities, no-new-privileges, PID/CPU/memory/tmpfs limits |
| Authorization expiry/revocation | Expiry bounded at dispatch; revocation disables new captures; active job cancellation is not yet implemented |

## Network topology

- Static Android worker: backend internal network only.
- Browser worker: backend internal network plus an internal capture-egress network.
- Egress proxy: internal capture-egress plus public-egress; it does not mount workspace data or Docker socket.
- API/database/Redis do not join public-egress through this profile.

Only the proxy connects to the public Internet. The browser worker uses explicit Playwright proxy settings and public capture is HTTPS-only. Local training-lab mode does not use the proxy; it is meant for services reachable inside the internal lab network.

## Proxy semantics and residual limitations

The proxy authenticates per-job exact host lists with a shared deployment token. It accepts HTTP CONNECT only, TCP 443 only. It resolves all addresses, rejects the request if any answer is not globally routable, and connects to a numeric address. This closes the second DNS resolution window at the proxy socket.

The gateway is not a TLS-intercepting proxy: it cannot inspect the encrypted URL path, redirect body, response headers or application payload. The Playwright route handler continues to validate all request URLs and methods. Tunnel byte limits are per direction/tunnel, not a total aggregate per job. Deployment firewall/cloud network policy must still deny private, reserved, loopback, link-local, multicast and metadata networks.

## Authorization and retention

Target registration requires explicit authorization basis/reference/expiry, exact host allowlist, path prefixes, ports and bounded limits. Capture jobs inherit saved scope and clamp duration to authorization expiry. Target revocation disables future captures; it does not yet cancel an active browser process. Terminal capture deletion is explicit; retention is disabled by default and operator-configurable.

## Evidence handling

Raw HTML, JavaScript and response metadata may contain sensitive content even after best-effort redaction. Keep captures private, do not host captured HTML as executable same-origin content, and review before sharing. The HAR format remains unsupported because raw HAR commonly contains cookies and authorization headers.

## Residual risks

- Container isolation is not equivalent to a disposable VM.
- The egress gateway does not decrypt TLS or independently validate URL paths.
- Compose is a local topology declaration; enforce matching firewall/cloud egress controls in production.
- Active web capture cancellation/authorization revocation during a running capture remains a tracked follow-up.
- Local-lab targets are allowed to use internal services and must be explicitly authorized.
