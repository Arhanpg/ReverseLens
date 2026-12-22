# Subway Surfers — reverse-engineering and monetization

**Build:** 3.73.1 (99334) · **Package:** `com.kiloo.subwaysurf` · **SDK:** 24/36

![UI reference — Subway Surfers](https://cdn7.8fat.com/icon/2b/18/2b186c4bebafd147fb6606070683d5e8.jpg)

*Third-party image, not a v3.73.1 runtime capture.*

## ReverseLens
APK **240.13 MiB**, download **272.13 MiB**, 8 DEX, retained **25.12 MiB**, run **25.07 min**. Java/Kotlin profile. APKiD/Androguard/APKEditor/Apktool succeeded; Apktool capped; APKLeaks partial after CPU limit but recovered 13 redacted observations; JADX partial; Hermes incompatible; Ghidra/Blutter/bundletool/Exodus/MobSF not selected; outer completed=false.

## SDK / ads
Manifest packages GMA, AppLovin MAX, Unity, InMobi, ironSource, Meta, Pangle, Vungle, Mintegral and Firebase; Billing/AD_ID. Play lists Ads + IAP. Broad mediation footprint, not proof each adapter served an ad.

InMobi's blog (2015, updated 2019) describes an interstitial after returning home following a lost life and a daily rewarded video for two keys. Historical provider case only; not proof current v3.73.1 uses these placements.

## Gameplay / UI
`run → swipe lanes/jump/roll → dodge → collect coins/powerups → chase score/distance → fail → revive/restart`. Quick restart, visible high score, coins, characters/boards, missions and world-tour/season themes reinforce replay. Colourful 3D three-lane runner with readable hazards and central character; keep active play uncluttered.

## Market / AI
Play snapshot **1B+ installs**, **4.6 stars**, ~**41.2M reviews**. SocialPeta Nov 2026 estimates **12.4M global / 9.8M Google Play downloads**. No title spend/CPI/CAC/profit or local model evidence found.

## Next work
Capture home, run, failure, revive, reward, result, restart, daily/season event, store and settings. Trace ad events around failure/revive and return-to-home; compare test cohorts/frequency caps.

Sources: [Play listing](https://play.google.com/store/apps/details?id=com.kiloo.subwaysurf), [SocialPeta](https://socialpeta.com/en/blog/top-mobile-games-by-revenue-and-downloads-november-2026), [InMobi historical post](https://advertising.inmobi.com/blog/the-making-of-an-evergreen-title-subway-surfers), [run manifest](https://github.com/Arhanpg/ReverseLens/blob/main/games-outputs/Subway_Surfers/run-manifest.json).
