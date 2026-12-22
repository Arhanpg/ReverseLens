# Methodology and evidence map

## Approach
The five supplied videos informed a code-to-behaviour method: trace package/source evidence, map interactions to state transitions and callbacks, then connect player loops to monetization/retention. The examples showed code walkthroughs, UX-to-code mapping, ad/reward economics, reverse-engineering workflows and data-driven personalization.

Each dossier separates implementation evidence, behaviour interpretation and business context. A manifest or screenshot alone does not prove a code path ran. Remote configuration and account/cohort experiments may change behaviour.

## Repository snapshot
Main head inspected: `20d0da1ca79b41c86b95254f5665fcaebee63224` (merge of PR #24). Game-output commit: `4ccba02fef579c2d732b406fb398e39eedc023f5`. The ten target directories contain run manifests, runtime profiles and compact engine artifacts; no per-game Markdown dossiers for this batch were present.

## Engine status
| Engine | Status |
|---|---|
| APKiD | succeeded 10/10 |
| Androguard | succeeded 10/10 |
| APKEditor | succeeded 10/10 |
| APKLeaks | succeeded 9/10; Subway Surfers partial after CPU limit; 13 redacted observations recovered |
| Apktool | succeeded 10/10; each normalized output capped at 100,000 records |
| JADX | partial 10/10; 8 Ball Pool CPU-limit exit; others returned tool exit 3 with retained output |
| Hermes Decompiler | incompatible 10/10; no Hermes HBC magic detected |
| Ghidra, Blutter, bundletool, Exodus standalone, MobSF | not selected |

All ten run manifests still have `completed:false`. This run-level state is unreconciled even where individual tools succeeded.

## Exact APK builds
| Game | Package | Version | Code | min/target |
|---|---|---:|---:|---:|
| 8 Ball Pool | com.miniclip.eightballpool | 56.36.3 | 4100 | 23/36 |
| BGMI | com.pubg.imobile | 4.7.0 | 21735 | 21/36 |
| Block Blast | com.block.juggle | 11.2.2 | 11220 | 25/36 |
| Candy Crush Saga | com.king.candycrushsaga | 1.342.2.4 | 13422040 | 24/37 |
| Clash of Clans | com.supercell.clashofclans | 19.32.21 | 190032022 | 24/36 |
| Free Fire MAX | com.dts.freefiremax | 2.136.1 | 2019118645 | 21/36 |
| Ludo King | com.ludo.king | 10.9.0.435 | 435 | 24/36 |
| Paper.io 2 | io.voodoo.paper2 | 4.44.1 | 532 | 28/36 |
| Roblox | com.roblox.client | 2.750.2046 | 25104 | 26/36 |
| Subway Surfers | com.kiloo.subwaysurf | 3.73.1 | 99334 | 24/36 |

## Static evidence limits
Decoded manifests establish packaged components and permissions. They cannot establish the live ad network, waterfall winner, impression count, exact placement, frequency cap, experiment arm or a runtime model invocation. Advertising ID permission alone is not proof of advertising.

The retained output tree revealed no obvious standalone .tflite, .onnx, .pt/.pth, .pb, .safetensors, .mlmodel or .task model artifact. This bounded scan cannot exclude downloaded models, opaque blobs or server inference.

## Ads evidence levels
- **SDK packaged:** class/component evidence shows an adapter/library is in the build.
- **Format component:** rewarded/interstitial/full-screen activity/service indicates a format integration.
- **Placement observed:** runtime request/load/show/reward callbacks correlated with a particular screen/state.

Several SDKs can be packaged as potential mediation adapters. Do not count each adapter as an impression or claim all are active.

## Identifying local AI
A robust local-model claim connects model payload/hash, inference runtime/native symbols, model-load call site, feature construction, inference invocation and result consumed by gameplay. Runtime cache/network evidence and controlled online/offline comparison strengthen it. Keep local inference separate from server inference, server-selected trait arms, downloaded rules and developer-side simulation/testing.

## UI capture status
No Android platform tools, emulator or scrcpy were available in the analysis environment. The APKs were not installed or launched. Images in the game dossiers are third-party references, not exact-build screenshots.

### Runtime capture matrix
On an authorized test device/emulator capture: fresh install/consent, home/lobby, core gameplay, win/loss/fail, retry, rewarded offer/decline/reward, banner/native/interstitial, IAP/store, daily rewards/missions, social/tournaments/events and settings/privacy. Record package/version/hash, device/OS, country/storefront, cohort and timestamps. Do not click live ads; keep IDs and tokens out of Git.

For Block Blast v11.2.2 specifically, capture remote config and downloaded trait/module hashes, identify model payload formats, trace load→features→inference→trait, capture MAX reward/revenue callbacks and compare controlled cohorts. Save deterministic boards to verify no-move conditions without committing account identifiers.

## Reproducibility
Retain APK hash/split inventory, engine versions/config, raw artifact hashes, source class/method, runtime timestamp/state, screenshot ID, confidence and falsification test. Never commit credentials or personal data.
