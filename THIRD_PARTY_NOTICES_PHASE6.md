# Phase 6 third-party notices and distribution considerations

ReverseLens project source remains under Apache License 2.0. Independently maintained tools retain their own licenses and conditions; an adapter or subprocess boundary does not relicense the tool. This summary is a provenance aid, **not legal advice or a formal clearance opinion**.

| Component | Recorded license note | Packaging status | Distribution action |
|---|---|---|---|
| JADX 1.5.7 | Apache-2.0 (see upstream) | Standard worker | Preserve upstream notices and dependency notices |
| Apktool 3.0.3 | Apache-2.0 (see upstream) | Standard worker | Preserve upstream notices |
| Androguard 4.1.4 | Apache-2.0 (see upstream) | Standard worker | Preserve Python dependency notices |
| APKiD 3.2.0 | Upstream records GPL/commercial licensing options | Standard worker | **Unresolved:** review exact package and dependency license terms before distributing the image or using as hosted service |
| bundletool 1.18.3 | Apache-2.0 (see upstream) | Standard worker | Preserve upstream notices |
| APKEditor 1.4.9 | Apache-2.0 noted upstream | Standard worker; SHA-256 pinned | Preserve release/JAR notices and dependencies |
| APKLeaks 2.6.3 | Apache-2.0 noted in upstream README | Standard worker | Verify full dependency notices for each image |
| Hermes Decompiler 0.1.8 | AGPL-3.0-or-later noted in Phase 4 upstream review | Optional specialist dependency | **Unresolved:** assess source/network-use and distribution obligations before enabling/distributing |
| Blutter | MIT noted for reviewed commit | Optional pre-provisioned checkout | Record exact commit and dependency notices |
| Ghidra 12.2 | Apache-2.0 | Optional separately provisioned | Preserve upstream notices and review extension dependencies |
| MobSF | GPL-3.0 noted upstream | External private service | Review hosted-service and modifications obligations; keep API key private |
| Exodus Standalone | AGPL-3.0 noted in Phase 4 upstream review | Optional pre-provisioned checkout | **Unresolved:** confirm installed revision and assess applicable obligations |
| React/Next.js/Monaco/Cytoscape/React Flow | See pinned package metadata and npm package licenses | Frontend runtime/build | Generate SBOM for exact tag; preserve package notices where required |
| Spring Boot/PostgreSQL/Redis clients | See Maven dependency metadata | Backend runtime | Generate SBOM for exact tag; preserve dependency notices |

## Release gate

Before redistributing a prebuilt image or offering a hosted service:
1. Review each upstream LICENSE, NOTICE, copyright file, transitive dependency license and source distribution requirement for the exact installed version/commit.
2. Resolve the APKiD commercial/GPL choice for the selected deployment.
3. Determine whether enabling AGPL tools or services creates source-offer obligations for the specific use case; obtain qualified legal review.
4. Store the review output with the release record. Do not infer clearance from this table or from CI.
5. Publish accurate third-party notices and a dependency SBOM for the exact release digest.

The default build does not install Hermes Decompiler into the standard worker image. Ghidra, Blutter, Exodus and MobSF are separately provisioned/hosted as described in THIRD_PARTY_NOTICES_PHASE4.md. Phase 6 egress proxy is original ReverseLens code; it does not inspect/decrypt browser TLS traffic.

Upstream references:
- https://github.com/rednaga/APKiD
- https://github.com/facebook/hermes
- https://github.com/oversecured/Exodus
- https://github.com/MobSF/Mobile-Security-Framework-MobSF
- https://github.com/anchore/syft
- https://cyclonedx.org/
