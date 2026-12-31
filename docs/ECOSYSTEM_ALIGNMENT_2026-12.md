# Ecosystem integration alignment — 30 December 2026

ReverseLens remains an evidence-first software/product intelligence workbench. This alignment extends its research outputs into creator/content intelligence without weakening its authorization, evidence or clean-room boundaries.

## Two distinct analysis modes

**Software/product analysis:** inspect applications, interfaces, public documentation and authorized test targets to understand workflows, architecture, accessibility, usability, performance and feature behavior.

**Media/content forensics:** on owned, licensed or otherwise permitted media, describe structure such as cuts, shot durations, visual composition, on-screen text, audio events, pacing, narrative beats and public-facing creative format. This may support competitor observation, but does not confer a right to reuse media.

Keep software reverse engineering and public-media observations separate in data schemas and user-facing reports.

## Evidence contract

Every conclusion should reference source/artifact IDs, capture timestamp, exact page/frame/time span, extraction version, confidence, and epistemic status:
- OBSERVED — directly visible/measured;
- CALCULATED — deterministic result from cited inputs;
- ESTIMATED — model/statistical estimate with method and uncertainty;
- INFERRED — reasoned interpretation;
- UNKNOWN — not evidenced.

Record contradictions and missing access as unknown; never fill them with invented features or metrics.

## Media-forensics pipeline

For permitted local media: FFprobe metadata → PTS-aware scene boundaries → sampled keyframes → OCR and ASR with time offsets → motion/composition/audio features → narrative/shot sequence hypotheses → human review. Save source media hashes and derived artifact lineage.

Public view, like or comment counts do not reveal CTR, retention curves, conversion, revenue or audience demographics unless the owner-authorized analytics source provides them. Label competitive insights as observation, not private performance.

## Rights firewall

Every source must carry RightsEnvelope metadata. Default public third-party media to observation-only. Block download, derivative rendering, transcription, embedding into generation contexts and training unless the relevant permission has been explicitly established. A public page or an accessible URL is not permission to acquire or republish the underlying media.

## Interface with other repositories

- Market-Presence- consumes structured public observations and their caveats.
- Youtube-Agent / Instagram-Agent supply only permitted platform metadata and owner-authorized analytics.
- Shorts-Language-Model may use only rights-cleared examples for supervised learning.
- Media-Memory-RAG (if created) may ingest only media permitted for that operation.
- Video-Editor-Agent receives only approved local assets and license metadata.

## Evaluation

Use deterministic reference clips/screens with labelled boundaries and evidence spans. Evaluate scene-boundary F1, timestamp tolerance, OCR/ASR WER where relevant, claim evidence coverage, unsupported-claim rate, repeatability and rights-filter leakage (must remain zero). Measure accuracy and throughput by media type; do not promise universal reverse engineering.

## Current status

The repository's existing engine maturity and phase status remain authoritative. This is an integration proposal, not a claim that the above creator-forensics path is already implemented.


## Independent phase execution

The repository-specific implementation sequence, upstream/downstream dependencies, standalone release gate and Boss handoff criteria are maintained in [Independent Execution Plan](INDEPENDENT_EXECUTION_PLAN_2026-12-31.md). This plan supplements the existing architecture alignment and does not mark any phase complete.
