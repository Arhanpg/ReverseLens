# Phase 3 review checklist

## Implemented first milestone
- [x] Dedicated web capture worker module and separate browser image.
- [x] Exact authorized-host and path-prefix gate.
- [x] HTTP/HTTPS-only URL validation and URL credential rejection.
- [x] DNS validation across all returned IPv4/IPv6 addresses.
- [x] Reject private, loopback, link-local, reserved, multicast and metadata destinations (except explicit local-lab loopback).
- [x] Browser request interception revalidates navigations and redirects.
- [x] Request/page/saved-JavaScript-byte/wall-clock budgets (the JS byte limit is not a total network-transfer cap).
- [x] Fresh unauthenticated browser context.
- [x] DOM, screenshots, console/page errors, redacted request/response metadata and bounded JS assets.
- [x] Per-run Playwright workspace and SHA-256 inventory (excluding the manifest's self-hash).
- [x] Scope and redaction unit tests.
- [x] Implementation/security documentation.

## Remaining Phase 3 exit criteria
- [x] Persist web authorization basis/reference/expiry, exact host/path/port scope and web-target registration API.
- [x] Queue capture jobs through Redis after DB commit; clamp job duration to authorization expiry and recheck expiry before navigation.
- [x] Persist worker status and manifest through the token-protected internal API.
- [x] Add target disable/revoke and active-job cancel controls, including durable cancel_requested/cancelled transitions and worker acknowledgement.
- [x] Keep the Compose web-capture worker opt-in and on the internal-only backend network (local lab services only).
- [ ] Deploy production browser-worker egress firewall/network policy before remote capture.
- [x] Safe redacted HAR export with explicit opt-in; all request/response header values, cookies, query strings, request bodies and response bodies are omitted.
- [ ] Web-Check adapter (deferred; requires a separately controlled network-enabled integration).
- [x] Wappalyzergo adapter for already-captured page HTML and response headers (offline only).
- [x] Webcrack, Wakaru and Oxc adapters with pinned runtimes, local-only input routing and source-known JS fixture.
- [x] Retire.js adapter with pinned local signature database.
- [ ] Lighthouse adapter (deferred; measurement requires a controlled browser/network profile).
- [x] Evidence-backed route/dependency/network graph extraction from browser observations (heuristic library matches remain unverified).
- [x] Initial fictional Conduit Mini source-known web fixture with repository license and expected client-visible structures.
- [ ] Full Juice Shop and RealWorld benchmark fixtures with exact upstream commits, builds, hashes and separate redistribution review.
- [x] Add an end-to-end authorized local web app smoke script and isolated internal-only Compose fixture for capture, HAR, offline analysis and cancellation (CI execution must pass on the PR head).
- [x] Add cancellation transition, worker-poll and slow-route in-flight cancellation tests.
- [ ] Complete expanded DNS rebinding/redirect/quota threat tests for all supported deployment platforms.

Manual acceptance still requires production firewall policy and maintainer deployment evidence. CI now exercises the disposable Compose fixture; a passing CI job is not proof that a cloud egress firewall is deployed.
