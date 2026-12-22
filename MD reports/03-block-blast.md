# Block Blast — code-level adaptive difficulty, local models and ads

**Analyzed build:** 11.2.2 (11220) · **Package:** `com.block.juggle` · **SDK:** 25/36

![UI reference — Block Blast](https://static.inven.co.kr/column/2025/09/24/news/i1979981786.png)

*Third-party reference. Independent code research below examines older Android v10.8.2, not this APK.*

## ReverseLens v11.2.2 run
APK **173.41 MiB**, downloaded bytes **242.28 MiB**, 14 DEX, no native ELF in profile, retained **29.50 MiB**, duration **21.74 min**. Manifest packages GMA, AppLovin MAX, Unity, InMobi, Meta, Pangle, Vungle, AppsFlyer and Firebase; Billing/AD_ID. APKiD, Androguard, APKEditor, APKLeaks and Apktool succeeded; Apktool capped at 100k; JADX partial exit 3; Hermes incompatible; Ghidra/Blutter/bundletool/Exodus/MobSF not selected. Outer `completed:false`.

## Independent teardown — Android v10.8.2
Ayo Omolewa's 15 Oct 2026 investigation describes decompiling Java with JADX and native Cocos code with Ghidra, then observing cache/logcat on a clean Android 14 emulator. The author reports server-supplied trait/experiment-arm configuration and encrypted JavaScript trait modules downloaded after launch. Their install's config named about 700 traits, selected 254 and downloaded 101 after install. This shows why static package inspection can miss live logic.

### Rewarded-ad-linked difficulty
The write-up identifies `RewardHighValueAdHarvestTrait`. In the tested arm, it reportedly checked three or more prior rewarded-ad completions, current loaded rewarded-ad eCPM at least 3.5× the previous rewarded value, and score beyond previous high score plus a configured delta (tested arm 1,000; other arms reportedly 500/750).

AppLovin MAX reward callbacks recorded completions; a MAX revenue/eCPM callback supplied the loaded ad value. When these conditions matched, the trait replaced offered pieces with a so-called lethal hand.

The reported puzzle generator selected pieces such that two were individually placeable but no ordering/placement of all three fitted the board, even after line clears. This created a no-move state and revive decision. A separate `PersonalMarginBreakTrait` reportedly created similar hands around a high-score margin. These are older-build findings.

### Models the researcher identified
| Model | Reported structure | Role in the article |
|---|---|---|
| `predict_travel_difficulty_dead` | XGBoost classifier, 500 trees, 52 features | Chooses progression window for difficult/no-move sequences; reported locally executed after download. |
| `xgboost_regression_model111.json` | XGBoost regressor, 59 trees, depth <=8, 27 features (18 reportedly ad-related) | Predicts player/ad-related `finalEcpm`. |
| LightGBM | 1,000 trees, 93 features | Predicts lower next-day activity; report says ~0.69 threshold connected to an ad-free revive prompt. |

The article separates these client models from server-side churn/LTV/revive-click and xDeepFM-related models. Described architecture is hybrid: server config/remote inference plus downloaded local models/rule traits.

Other named traits include `MaturityDevelopmentV2Trait`, `FailStreakStrategyTrait`, `MultiClearBoostThenKillTrait`, `MABXiBaiTrait`, `FastHandPunishTrait` and `AdPlusMinusStrategyTrait`; article links these to player maturity, fail streaks, clears, experiment timing, pace and revive/score margins.

## Player experience
Place three shapes on an 8×8 board, clear rows/columns and continue until no offered piece fits. The game is untimed and score-driven.

Reported v10.8.2 loop:
`score approaches record → rewarded-ad history + valuable loaded ad → trait checks score/eCPM → difficult/no-move hand → revive/ad decision → continued play`

The article does not say ML generates every hand. It describes deterministic board-generation rules with model predictions guiding timing/difficulty/ad-related decisions.

## Scale and ads
Hungry Studio's January 2026 announcement says 70M DAU/300M MAU internationally by Dec 2025 and 10,000+ A/B tests during 2025, 300+ in parallel on an average day. “Block AI” is described as a pre-release behaviour simulation/testing platform, distinct from the local models above.

InMobi's provider case study reports 5% ARPDAU lift for Android full-screen inventory; vendor-reported, not audited. SocialPeta estimates 22.7M global/18.5M Google Play downloads in Nov 2026. India Play snapshot: 1B+, 4.6 stars, about 6.11M reviews. Ayo cites a secondary Sensor Tower estimate of $127M ad revenue Jan–May 2026; not audited. No title-level UA spend/CAC/profit established.

## v11.2.2 validation
Capture remote config/module hashes; identify model payload formats; trace model load→features→inference→trait; capture MAX rewarded load/revenue/reward callbacks; compare test cohorts; save deterministic boards and verify no-move state. Do not commit IDs/tokens. Until validated, v10.8.2 findings are a lead, not current-build proof.

Sources: [Ayo teardown](https://ayoships.com/breakdowns/block-blast) (Android v10.8.2), [Hungry Studio](https://www.businesswire.com/news/home/20260108572322/en/Block-Blast-Scales-to-70M-DAU-as-Hungry-Studio-Runs-Over-10000-Experiments-in-a-Single-Year), [InMobi](https://advertising.inmobi.com/case-study/hungry-studios-block-blast-enjoys-5-arpdau-lift-with-the-inmobi-sdk), [SocialPeta](https://socialpeta.com/en/blog/top-mobile-games-by-revenue-and-downloads-november-2026), [Google Play](https://play.google.com/store/apps/details?id=com.block.juggle&gl=IN), [ReverseLens run manifest](https://github.com/Arhanpg/ReverseLens/blob/main/games-outputs/Block_Blast/run-manifest.json).
