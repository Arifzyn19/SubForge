# ADR-0002: ASR Engine Direction

- Status: PROVISIONAL — runtime verified; model quality not accepted
- Date: 2026-12-23

## Evidence
faster-whisper 1.2.1/CTranslate2 4.9.4 with pinned `Systran/faster-whisper-tiny` ran CPU int8 and produced segment/word timestamps. English auto detection passed a synthetic smoke test. Japanese output was poor and slow; Indonesian output imperfect.

## Decision
Keep faster-whisper as the Phase 03 adapter candidate. Do not select `tiny` as a production default. Compare a larger model against human-reviewed legal fixtures and measure peak RSS/latency before choosing a default.

## Consequences
Runtime integration is feasible; language quality and deployment resource requirements remain unproven.
