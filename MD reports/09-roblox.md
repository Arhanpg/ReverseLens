# Roblox — UGC engagement, rewarded ads and monetization

**Build:** 2.750.2046 (25104) · **Package:** `com.roblox.client` · **SDK:** 26/36

![UI reference — Roblox](https://img.tapimg.net/market/images/a97935553da30894dc0babe542d8737b.jpg)

*Third-party mobile feed; actual feed is personalized.*

## ReverseLens
APK **98.43 MiB**, download **147.50 MiB**, 3 DEX, retained **21.52 MiB**, run **6.01 min**. Java/Kotlin. APKiD/Androguard/APKEditor/APKLeaks/Apktool succeeded; Apktool capped; JADX partial exit 3; Hermes incompatible; specialist tools not selected; outer completed=false.

## Rewarded-ad components
Manifest includes GMA, Meta, AppsFlyer and Firebase. Explicit classes:
- `com.roblox.client.gmasdk.rewarded.RemoteRewardedAdActivity`
- `com.roblox.client.gmasdk.rewarded.LocalRewardedAdActivity`
- `com.roblox.client.gmasdk.rewarded.RemoteRewardedAdService`
- `com.roblox.client.gmasdk.rewarded.LocalRewardedAdService`

This is direct package evidence of local/remote rewarded-ad pathways; not exact offer placement or impression volume.

## Platform engagement
Roblox is a UGC platform, not one fixed game loop. Discovery, search, recommendations, avatars, friends, joining experiences, creator updates, virtual economy and cross-platform support form the outer loop. Each experience has creator-defined mechanics. Creator payouts are not Roblox net margin.

## UI / market
Feed with experience cards, search, avatar and social signals. Play snapshot **1B+ installs**, ~**5.5Cr reviews**, **4.4 stars**. SocialPeta models Nov global downloads at **26.8M** (21.7M Google Play) and **$128.8M** combined store revenue, excluding in-experience ads and web shops. Roblox Creator Hub platform metrics are publisher-reported, not mobile APK retention.

No local AI model file/call chain identified; personalised discovery is not proof of on-device inference.

## Next work
Capture feed/search/experience page/join, rewarded offer/reward, Robux checkout, marketplace/avatar, friends/chat and parental settings. Trace Local/Remote reward services and callbacks; do not commit user IDs.

Sources: [Google Play](https://play.google.com/store/apps/details?id=com.roblox.client&gl=IN), [Creator Hub](https://create.roblox.com/docs/monetize), [SocialPeta](https://socialpeta.com/en/blog/top-mobile-games-by-revenue-and-downloads-november-2026), [decoded manifest](https://github.com/Arhanpg/ReverseLens/blob/main/games-outputs/Roblox/engines/apktool/raw/decoded/AndroidManifest.xml).
