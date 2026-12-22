# BGMI — architecture, gameplay and monetization

**Build:** 4.7.0 (21735) · **Package:** `com.pubg.imobile` · **SDK:** 21/36

![Historical UI reference — BGMI](https://images.indianexpress.com/2021/08/Battlegrounds-Mobile-India-First-Look-1.jpg?w=1200)

*Third-party historical image (2021), not a current-build capture.*

## ReverseLens run
APK **94.18 MiB**; download total **94.18 MiB**; retained **14.83 MiB**; duration **6.17 min**. DEX **3**, **16 ARM64 ELF libraries**, ABI arm64-v8a. Java/Kotlin + native ELF. `libUE4.so` indicates Unreal Engine native code/rendering, not AI. APKiD/Androguard/APKEditor/APKLeaks succeeded; Apktool capped at 100k; JADX partial exit 3 with retained artifacts; Hermes incompatible; Ghidra/Blutter/bundletool/Exodus/MobSF not selected; outer complete=false.

## SDK / architecture
Manifest includes Google Mobile Ads, Adjust and Firebase; Billing and Advertising ID permissions. Audio recording/background voice service align with squad chat. SDK presence does not establish ad placement.

## Player loop
Lobby/squad formation → map → drop/loot → combat/survival → result → rank/season/events. Social squad/voice, rank reset, cosmetics, mission and limited-time content encourage repeat sessions.

## UX
Landscape 3D battle HUD, minimap, ammo/inventory, health, movement/aim/fire and squad context. Keep active combat unobstructed; put commercial/event density in lobby and post-match contexts.

## Monetization / market
Play India snapshot: **100M+ installs**, **4.4 stars**, **7.76M reviews**, Ads + IAP. Billing/GMA declared. Premium currency, outfits, crates and passes are likely IAP surfaces; exact offer inventory not extracted. Post-match/lobby placement is hypothesis, not proven. Do not confuse BGMI with PUBG Mobile/FLASH chart entries.

## AI / next work
No model file or local inference call established. `libRoosterNN.so` name alone does not reveal purpose. Inspect symbols/strings and call sites; capture lobby, match, result, event/store/voice states and GMA callbacks.

Sources: [Google Play](https://play.google.com/store/apps/details?id=com.pubg.imobile&gl=IN), [run manifest](https://github.com/Arhanpg/ReverseLens/blob/main/games-outputs/BGMI/run-manifest.json), [runtime profile](https://github.com/Arhanpg/ReverseLens/blob/main/games-outputs/BGMI/android-runtime-profile.json).
