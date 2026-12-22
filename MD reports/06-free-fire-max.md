# Free Fire MAX — reverse-engineering and monetization

**Build:** 2.136.1 (2019118645) · **Package:** `com.dts.freefiremax` · **SDK:** 21/36

![UI reference — Free Fire MAX](https://www.ibeegame.com/uploads/attach/2024/04/20240402/4a61c220772d125f8f0c86cab3ee5895.jpg)

*Third-party reference, not runtime capture.*

## ReverseLens
APK **14.71 MiB**, download field **440.09 MiB**, 3 DEX, retained **15.52 MiB**, run **5.11 min**. Java/Kotlin profile. APKiD/Androguard/APKEditor/APKLeaks/Apktool succeeded (Apktool capped); JADX partial exit 3; Hermes incompatible; specialist tools not selected; outer complete=false.

## Package signal
Manifest contains AppsFlyer, Firebase, Billing and AD_ID. It also includes `com.bytedance.sdk.open.tiktok.ui.TikTokWebAuthorizeActivity`—a TikTok authorization activity, **not evidence of Pangle Ads**. No conventional ad mediation stack was clearly identified. Google Play lists IAP without Contains ads, supporting IAP-led positioning (currency, skins, passes/events), not proving no promotion elsewhere.

Do not attribute Free Fire India chart data to this separate `com.dts.freefiremax` package.

## Player loop / UI
Lobby/squad → battle royale → loot/combat/survival → rank/result → missions/events/collection. Squads, seasonal ranks, cosmetics and timed events create return goals. High-contrast 3D battle HUD and lobby/store layers; keep live combat input unobstructed.

## Market / models
Play snapshot **500M+ installs**, **4.3 stars**, about **3.26Cr reviews**. No local model file/inference chain identified. Profile native count of zero is a classifier result, not proof no native code exists.

## Next work
Trace Billing and offers, skins/pass/mission/event flows; verify current ad/promotional surfaces on a fresh regional Play install before assigning an ad format.

Sources: [Play listing](https://play.google.com/store/apps/details?id=com.dts.freefiremax&gl=IN), [run manifest](https://github.com/Arhanpg/ReverseLens/blob/main/games-outputs/Free_Fire_MAX/run-manifest.json).
