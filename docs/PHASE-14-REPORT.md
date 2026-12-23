# PHASE 14 REPORT — Multi-Language Export System

**Status:** PASS — multilingual export from persisted transcript; no inference rerun.

## Implemented
- Added `subforge export JOB_ID --formats srt,ass,vtt,json [--bilingual]` to export completed job artifacts without rerunning ASR or translation.
- Generates source-language output, each complete successful target, optional bilingual first-target file, and versioned multi-language JSON.
- Deterministic names include sanitized source stem, language, and format. Source-language target collision receives `.translated` suffix.
- JSON v2 includes source language, target tags, segment IDs, timestamps, source text, per-target translations and media/model metadata. Legacy transcript JSON remains unchanged.
- Outputs refuse overwrite and publish atomically; files register as export artifacts. Timestamps/segment IDs are copied from stored transcript.
- Reuses SRT/ASS/VTT serializers and transcript formatter; no old exporter removed.

## Verification
- `.venv/bin/python -m pytest -ra` — PASS (101 tests, including golden SRT/JSON comparisons).
- `.venv/bin/ruff check src tests` — PASS.
- `subforge export --help` — PASS.
- Golden SRT and JSON v2 fixture comparisons — PASS.

## Limitations
- One bilingual file per export, source + first successful target.
- Export format selection applies to all languages in that invocation.
- JSON v2 is additive and separate from legacy transcript serialization.

## Next phase

Phase 15 — Integration, QA & Release. Completed; release readiness is `BLOCKED` in `docs/PHASE-15-QA-REPORT.md`.
