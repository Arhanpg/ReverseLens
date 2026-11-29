# Phase 6 license audit pointer

The current third-party notice ledger is maintained in THIRD_PARTY_NOTICES_PHASE6.md, with historical tool notes in THIRD_PARTY_NOTICES_PHASE1.md and THIRD_PARTY_NOTICES_PHASE4.md.

The release generator emits a CycloneDX inventory of **direct dependencies** declared in the frontend package manifest, Python requirements files and backend POM. Maven parent-managed versions may be unresolved; the artifact is not a complete transitive SBOM. Before redistributing a release image or offering a hosted service, generate a full SBOM from each exact image digest and review every transitive license/NOTICE.

Unresolved human-review items include:
- the APKiD GPL/commercial option for the selected distribution;
- AGPL-3.0-or-later obligations for Hermes Decompiler where enabled;
- AGPL-3.0 obligations for Exodus Standalone where enabled;
- GPL-3.0 and hosted-service obligations for MobSF where used;
- full package notices and dependency versions for the final images.

CI passing is not a license clearance. Record the reviewer, date, image digests and legal decision before distribution.
