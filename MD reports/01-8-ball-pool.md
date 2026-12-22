# 8 Ball Pool — implementation, UX and monetization

**Build:** 56.36.3 (4100) · **Package:** `com.miniclip.eightballpool` · **SDK:** 23/36

![UI reference — 8 Ball Pool](https://cdn-www.bluestacks.com/bs-images/8BP_Setup_EN_4.jpg)

*Third-party public image; not captured by running the analyzed APK.*

## ReverseLens run
APK **149.50 MiB**; downloaded split bytes **248.28 MiB**; retained **31.69 MiB**; duration **26.39 min**. DEX **18**, Android Java/Kotlin profile. APKiD, Androguard, APKEditor, APKLeaks and Apktool succeeded; Apktool capped at 100k records. JADX partial (CPU-limit exit 232, artifacts retained). Hermes incompatible/no HBC. Ghidra, Blutter, bundletool, Exodus and MobSF not selected. Outer manifest `completed:false`.

## Architecture / monetization
Decoded manifest packages GMA, AppLovin MAX, Unity, InMobi, ironSource, Meta Audience Network, Pangle, Vungle, Mintegral, AppsFlyer and Firebase; declares AD_ID, Billing, internet/network and notifications. This is broad ad-mediation infrastructure, not proof every network is active or any precise placement is live.

Google Play labels Ads + IAP. Likely revenue channels: coins/currency, cue/table cosmetics, tournament progression and ads. No live waterfall, network winner, eCPM, frequency caps or app-owned placement call were confirmed in partial static outputs.

## Core loop
Short multiplayer billiards matches: queue, aim, choose power/spin, shoot, opponent turn, result/coins/rank, rematch. Engagement comes from skill mastery, real-opponent variability, pool-coin stakes, tournaments, collection and low restart friction.

## UI design
Table-centric 3D sports visual language. Aiming line and power controls must remain precise; opponent turn and match stakes provide context. Lobby and collection are secondary to the shot area. Keep monetization away from precision input.

## Market / models
Google Play India snapshot: **1B+ installs**, **4.7 stars**, ~**32.1M reviews**, Ads + IAP. No title-specific CPI, paid UA spend, payer CAC or profit found. No standalone model or local inference path identified; DEX count does not prove ML.

## Next trace
Recover full JADX output; locate GMA/MAX app-owned initialization/load/show/reward callbacks; capture lobby, match-end, store, coin-shortage and reward states on a controlled test account.

Sources: [Google Play](https://play.google.com/store/apps/details?id=com.miniclip.eightballpool&gl=IN), [run manifest](https://github.com/Arhanpg/ReverseLens/blob/main/games-outputs/8_Ball_Pool/run-manifest.json), [decoded manifest](https://github.com/Arhanpg/ReverseLens/blob/main/games-outputs/8_Ball_Pool/engines/apktool/raw/decoded/AndroidManifest.xml).
