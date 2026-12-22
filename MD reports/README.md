# ReverseLens — game deep-dive reports

**Research snapshot:** 22 December 2026  
**Analyzed main commit:** [20d0da1](https://github.com/Arhanpg/ReverseLens/commit/20d0da1ca79b41c86b95254f5665fcaebee63224)  
**Game-output commit:** [4ccba02](https://github.com/Arhanpg/ReverseLens/commit/4ccba02fef579c2d732b406fb398e39eedc023f5)

## Reports
1. [8 Ball Pool](01-8-ball-pool.md)
2. [BGMI](02-bgmi.md)
3. [Block Blast](03-block-blast.md)
4. [Candy Crush Saga](04-candy-crush-saga.md)
5. [Clash of Clans](05-clash-of-clans.md)
6. [Free Fire MAX](06-free-fire-max.md)
7. [Ludo King](07-ludo-king.md)
8. [Paper.io 2](08-paper-io-2.md)
9. [Roblox](09-roblox.md)
10. [Subway Surfers](10-subway-surfers.md)

Also see [MARKET_RESEARCH.md](MARKET_RESEARCH.md) and [METHODOLOGY.md](METHODOLOGY.md).

## Engine coverage — important correction
The batch requested seven engines, but not seven engines completed successfully on every game. APKiD, Androguard and APKEditor succeeded on all ten. APKLeaks was partial on Subway Surfers. Apktool succeeded but hit the 100,000-observation normalization cap on all ten. JADX was partial on all ten (8 Ball Pool hit the CPU limit; the others exited with tool code 3 but retained artifacts). Hermes was incompatible because no Hermes HBC was detected. Ghidra, Blutter, bundletool, Exodus standalone and MobSF were not selected. All ten outer manifests still say `completed:false`.

## UI images
The ten reports contain external public UI reference images. These are **not** screenshots captured by running the analyzed APKs. There was no Android emulator/platform tooling/scrcpy in the analysis environment, so the APKs were not installed or launched. The capture matrix in METHODOLOGY.md records what should be captured in a runtime pass.

## Key finding
An independent technical teardown of older Block Blast Android v10.8.2 reports encrypted remote trait modules and on-device XGBoost/LightGBM models. The ReverseLens APK is v11.2.2; this older-build finding is a valuable lead, not proof that the same trait arms are active in the current package.

Claims throughout distinguish static package evidence, public statements, independent research, modeled estimates and hypotheses. SDK presence is not proof of an ad impression or placement.
