# Phase 7 acceptance matrix

This matrix separates repository evidence, automated CI and deployment/maintainer sign-off.

| Gate | Automated evidence | State | Human evidence still required |
|---|---|---|---|
| Phase 0 contracts | schema/registry validator + pytest | CI | PR-head workflow result |
| Worker isolation | worker security suite + image build | CI | disposable-VM hostile-sample assessment |
| Backend | Maven verify | CI | real deployment against supported DB/Redis |
| Frontend | TypeScript + production build | CI | accessibility, small-screen and large-workspace review |
| Compose topology | validators + compose config + image builds | CI | platform firewall/metadata egress verification |
| Local readiness | static smoke in CI | CI | Compose smoke on maintainer host |
| Full artifact workflow | no CI claim | Manual | authorized synthetic fixture through UI/API/worker/DB to evidence workspace |
| Data recovery | documented procedure | Manual | backup/restore including workspace volume |
| Retention/deletion | code/tests | Partial | operational exercise with recoverable test data |
| Supply chain | direct dependency CycloneDX + manifest | Partial | full transitive/container SBOM and license review |
| Benchmark integrity | publication contract | Partial | source-known corpus, independent labels, at least three repetitions |
| Vulnerability response | SECURITY.md | Partial | private reporting and response contact |

## Evidence capture

For each manual gate, record exact commit SHA and platform; date/time and operator; fixture provenance and authorization basis (do not upload private samples); commands/configuration with secrets redacted; expected/actual result; log/report hashes; and exceptions with remediation/retest owner.

Do not mark a gate complete based only on a code change or synthetic unit test.
