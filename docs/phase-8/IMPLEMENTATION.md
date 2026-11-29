# Phase 8 — Product expansion and research-grade web benchmark foundation

## Objective

Phase 8 expands ReverseLens' web intelligence path without weakening the authorization, isolation or evidence model. This first release slice adds local-only analyzers for captured assets, explicitly opt-in redacted HAR export, a versioned source-known fixture and statistically reproducible repeated-run summaries.

## Delivered in this PR

### Redacted HAR export

- A web capture request can set `includeHar=true`; the UI checkbox is off by default.
- Playwright records a minimal HAR with response bodies omitted.
- On browser-context close, the raw HAR is scrubbed: URLs lose user-info, query strings and fragments; request/response cookies and secret-bearing headers are removed or redacted; query parameter records and request post bodies are removed; response body text is omitted; response server IP and private extension fields are discarded.
- The temporary raw HAR is deleted after export.
- A dedicated API route returns only `logs/redacted-capture.har`; clients cannot select an arbitrary workspace path.
- Without the checkbox, no HAR file is created.

### Offline Web Intelligence

The capture request can set `runAnalyzers=true`. The Web Lab enables this for new captures, while the API default remains false for compatibility with existing integrations.

The browser worker analyzes only saved in-scope DOM and JavaScript assets. It never gives an analyzer a URL and does not issue analyzer network requests.

Pinned tools in the web-worker image:
- Wappalyzergo v0.3.12 — passive fingerprinting of captured HTML and redacted response headers; no URL fetch.
- Retire.js 6.1.1 — scans captured local JS with a pinned local signature repository at upstream commit `da66c52a5a5a60f949d19adc04c0bd8ea38a24b9`; no run-time database update.
- Webcrack 2.16.0 — local JS unminification/deobfuscation/bundle inspection.
- Wakaru CLI 1.17.0 — local bundle decompilation/unpacking.
- Oxc parser 0.160.0 — local JS/TS syntax/module inventory.

Each tool has a separate report/output folder and a status. Missing tools, invalid inputs and timeouts are reported rather than treated as clean scans. Technology and vulnerability matches are candidate observations for human verification, not confirmed security findings.

Web-Check and Lighthouse are not enabled in the offline analyzer path: their broader live-host metadata/performance workflows require controlled network and measurement conditions. They remain candidates. This slice also does not include a true full-web source reconstruction engine.

### Source-known benchmark corpus

Adds the fictional Conduit Mini source-known test case, including HTML, JavaScript modules and expected routes/API paths/DOM identifiers. Corpus metadata records version, license, source revision and limitations. No third-party production site or vendored library bundle is copied.

### Repeated-run statistics

`worker/reverselens_worker/benchmark_stats.py` and `scripts/summarize_web_benchmarks.py` require at least three successful independent repetitions with stable dataset/input/configuration identity. They report median, min/max, quartiles, median absolute deviation, sample standard deviation, deterministic bootstrap 95% interval of the median, output footprint, nullable verified-ground-truth metrics and pairwise observation-set Jaccard stability. Failed attempts remain listed but do not contaminate numeric summaries. The report explicitly records uncontrolled cache state and hardware provenance.

## Run the offline analyzers

Queue a capture from the Web Lab and leave “Run offline Web Intelligence analyzers” selected. Inspect:

```text
web/<target>/run-<id>/engines/playwright/analysis/
  analysis-manifest.json
  wappalyzer-page-*.json
  retirejs.json
  webcrack/...
  wakaru/...
  oxc/...
```

The analyzers are installed in the isolated web-capture image. No extra service or remote scan target is needed.

## HAR export endpoint

`GET /api/v1/web-captures/{captureId}/har` returns an attachment only when an explicitly requested and successfully scrubbed HAR exists. It does not expose raw capture HAR or arbitrary file paths.

## Benchmark summary

```bash
python scripts/summarize_web_benchmarks.py \
  --input path/to/repeated-web-runs.json \
  --output path/to/summary.json
```

See [benchmark protocol](BENCHMARK_PROTOCOL.md) and [testing guide](TESTING.md).

## Explicit boundaries and deferred acceptance

- The HAR is a deliberately lossy, privacy-oriented representation, not a byte-for-byte traffic archive. Bodies, cookies, query values and sensitive headers are intentionally unavailable.
- The temporary raw HAR may contain sensitive browser data while capture is executing; it remains inside the isolated worker workspace and is removed after redaction. A process/power failure may leave a temporary file for operator cleanup.
- The browser capture authorization and egress controls remain mandatory. Offline analyzers do not broaden capture scope.
- Full Juice Shop/RealWorld fixtures with exact upstream commit, build artifact hashes, license/redistribution review and reproducible Compose deployment remain a separate corpus acceptance item. This PR adds the initial fictional source-known case only.
- Web-Check and Lighthouse are not marked integrated.
- Source-known fixture results are test evidence, not public benchmark scores.
- The local stack and worker images still require maintainer-side Compose integration and deployment firewall acceptance.
