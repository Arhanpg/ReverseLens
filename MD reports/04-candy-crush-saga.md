# Candy Crush Saga — reverse-engineering and monetization

**Build:** 1.342.2.4 (13422040) · **Package:** `com.king.candycrushsaga` · **SDK:** 24/37

![UI reference — Candy Crush Saga](https://d1lss44hh2trtw.cloudfront.net/assets/article/2022/01/18/candy-crush-interview_feature.jpg)

*Third-party reference, not captured from this build.*

## ReverseLens
APK **90.28 MiB**, download **182.15 MiB**, 5 DEX, retained **23.84 MiB**, run **12.62 min**. Java/Kotlin. APKiD, Androguard, APKEditor, APKLeaks and Apktool succeeded; Apktool capped at 100k; JADX partial exit 3; Hermes incompatible; specialist engines not selected; outer complete=false.

Manifest packages GMA, AppLovin MAX, Unity, ironSource, Meta, Vungle, AppsFlyer and Firebase; Billing/AD_ID.

## Gameplay / retention
Match-three swaps, cascades, level objectives, move limits, blockers and boosters create the short loop. Map levels show next targets. Lives/attempt limits, extra moves, boosters, daily/seasonal events, leaderboards and new levels sustain progression.

## Ads / IAP
Play lists Ads + IAP. Manifest lists mediation SDKs but not actual network winners or placements. An official King Community discussion documents rewarded-video availability differing among players in the same country and on similar devices. Eligibility can vary by account/device/region/test group; do not assume every user has rewarded ads.

## UI
Bright candy palette, glossy pieces, cascade animation and prominent move/objective count. Keep board dominant; boosters/offers should not obstruct swaps.

## Market / AI
Play India snapshot **1B+ installs**, **4.4 stars**, ~**38.8M reviews**. SocialPeta Nov 2026 models $71.3M store revenue ($30.9M GP, $40.4M iOS), excluding ads/web shops. No title-specific UA/CAC/profit or local model/inference evidence found.

## Next work
Trace life depletion, fail/extra-move, booster purchase and reward-video callbacks. Compare controlled cohorts; capture board, failure, reward, store, map and event screens.

Sources: [Play listing](https://play.google.com/store/apps/details?id=com.king.candycrushsaga&gl=IN), [King video-ad discussion](https://community.king.com/en/candy-crush-saga/discussion/596836/video-ads), [SocialPeta](https://socialpeta.com/en/blog/top-mobile-games-by-revenue-and-downloads-november-2026), [run manifest](https://github.com/Arhanpg/ReverseLens/blob/main/games-outputs/Candy_Crush_Saga/run-manifest.json).
