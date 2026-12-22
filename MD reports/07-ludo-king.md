# Ludo King — reverse-engineering and monetization

**Build:** 10.9.0.435 (435) · **Package:** `com.ludo.king` · **SDK:** 24/36

![UI reference — Ludo King](https://androidguias.com/wp-content/uploads/2025/08/Ludo-King-en-Android.png)

*Third-party UI reference, not runtime screenshot.*

## ReverseLens
APK **105.44 MiB**, download **285.59 MiB**, 8 DEX, retained **24.51 MiB**, run **19.17 min**. Java/Kotlin. APKiD/Androguard/APKEditor/APKLeaks/Apktool succeeded; Apktool cap 100k; JADX partial exit 3; Hermes incompatible; specialists not selected; outer completed=false.

## SDKs / ads
Manifest includes GMA, AppLovin MAX, Unity, InMobi, Meta, Vungle, Mintegral and Firebase; AD_ID/Billing. Play lists Ads + IAP. Broad mediation package, not proof of active adapters or a particular UI placement.

## Core loop / engagement
`join/invite → roll → move → capture/block → finish → result → rematch/tournament`. Familiarity lowers onboarding, dice uncertainty adds replay, social/family multiplayer, chat, tournaments and seasons create return reasons. Coins, dice, themes and avatars add collection goals.

## UI
Four-colour board, large dice interaction, token positions, avatars and turn status. Active turn must be unmistakable; social context should not cover the board.

## Market / AI
Play snapshot **1B+ installs**, ~**10.3M reviews**, **4.1 stars**. SocialPeta Nov 2026 estimates ~**9.9M** global downloads. No title UA spend/CAC/profit or local model evidence found.

## Next work
Trace match-end/rematch/room and reward/currency callbacks; capture offline/online, tournaments, chat, board, result and store; identify ad callbacks/frequency caps.

Sources: [Google Play](https://play.google.com/store/apps/details?id=com.ludo.king&gl=IN), [SocialPeta](https://socialpeta.com/en/blog/top-mobile-games-by-revenue-and-downloads-november-2026), [run manifest](https://github.com/Arhanpg/ReverseLens/blob/main/games-outputs/Ludo_King/run-manifest.json).
