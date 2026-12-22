# Paper.io 2 — reverse-engineering and monetization

**Build:** 4.44.1 (532) · **Package:** `io.voodoo.paper2` · **SDK:** 28/36

![UI reference — Paper.io 2](https://images.igdb.com/igdb/image/upload/t_1080p_2x/sco58b.jpg)

*Third-party reference, not a current APK capture.*

## ReverseLens
APK **152.49 MiB**, download **204.61 MiB**, 9 DEX, retained **22.24 MiB**, run **21.60 min**. Java/Kotlin. APKiD/Androguard/APKEditor/APKLeaks/Apktool succeeded; Apktool capped; JADX partial exit 3; Hermes incompatible; specialist tools not selected; outer completed=false.

## SDK / monetization
Manifest includes GMA, AppLovin MAX, Unity, InMobi, ironSource, Meta, Pangle, Vungle, Mintegral, Adjust and Firebase; Billing/AD_ID. Play lists Ads + IAP. This indicates broad mediation capacity, not live network fill or exact placement.

## Gameplay / UI
Move within territory → leave vulnerable trail → close loop → claim land → avoid rival trail cuts. Risk/reward, territory percentage, rival proximity and quick restart are the hook. Minimalist grid/map, bright colour territories, exposed trail and score keep the state legible.

## Monetization hypotheses
Post-run/lobby/reward placements are candidates for testing, not observed code facts. Capture request/show/reward callbacks around result, restart and cosmetics. No title-level spend, CPI, payer CAC or profit established.

## Market / AI
Play snapshot **500M+ installs**, **4.1 stars**, ~**2.58M reviews**. SocialPeta Nov 2026 estimates **14.1M global / 11.7M Google Play downloads**. No local model evidence found.

Sources: [Google Play](https://play.google.com/store/apps/details?id=io.voodoo.paper2&gl=IN), [SocialPeta](https://socialpeta.com/en/blog/top-mobile-games-by-revenue-and-downloads-november-2026), [run manifest](https://github.com/Arhanpg/ReverseLens/blob/main/games-outputs/Paper_io_2/run-manifest.json).
