# Clash of Clans — reverse-engineering and monetization

**Build:** 19.32.21 (190032022) · **Package:** `com.supercell.clashofclans` · **SDK:** 24/36

![UI reference — Clash of Clans](https://media.pocketgamer.com/artwork/na-qbg/clash_of_clans1.png)

*Third-party village image, not live-captured.*

## ReverseLens
APK **48.13 MiB**, total split/asset download field **841.44 MiB**, 3 DEX, retained **16.05 MiB**, run **8.01 min**. Java/Kotlin. APKiD/Androguard/APKEditor/APKLeaks/Apktool succeeded (Apktool capped); JADX partial exit 3; Hermes incompatible; specialist engines not selected; outer completed=false. The 841 MiB total is not installed app size.

## IAP-led signal
Play lists In-app purchases, not Contains ads. Decoded manifest includes Billing, AppsFlyer and Firebase but no recognizable ad-network class family. Supports IAP-led positioning; not absolute absence of promotions or branded surfaces.

## Core loop / retention
`collect → upgrade/arrange village → train → raid/defend → loot/trophies → clan/league progress → repeat`. Long timers, resource sinks, asynchronous PvP, clan wars/donations, events and persistent village investment create daily reasons to return.

## UI
Isometric village canvas, building placement, resource counters and upgrade timers; battle, clan, event and shop surfaces. Persistent world state makes progress visible; clan/event deadlines create social/time-based retention.

## Market
Play snapshot **500M+ installs**, **4.5 stars**, ~**61M reviews**. Supercell FY2025 revenue (~$3.01B) and EBITDA (~$1.06B) are portfolio figures, not this game's P&L; EBITDA is not net profit. No title-level UA/CAC/profit found.

No local AI model identified. No recognizable ad SDK in retained manifest; that does not rule out promotions/server analytics.

## Next work
Trace Billing, gem/resource sinks, offer rotation, timers, event config and clan-war scheduling. Capture village, attack, builder completion, clan, pass, shop and offers.

Sources: [Play listing](https://play.google.com/store/apps/details?id=com.supercell.clashofclans&gl=IN), [Supercell results](https://supercell.com/en/news/the-best-games-havent-been-made-yet/), [run manifest](https://github.com/Arhanpg/ReverseLens/blob/main/games-outputs/Clash_of_Clans/run-manifest.json).
