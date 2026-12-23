# PHASE 06 REPORT — Subtitle Generation & Formatting

**Status:** PASS — cue generation, SRT/VTT/ASS/JSON serialization, safe atomic writes.

## Implemented
- Added immutable subtitle cue/document domain models.
- Builds subtitle cues from transcript segments, prefers translation when present, configurable source-only fallback and bilingual output.
- Groups short adjacent segments only when temporal gap, duration, and configured text limits permit.
- Applies minimum cue duration within media duration; preserves all text and marks line/duration overflow rather than truncating.
- Carries source/target text, segment IDs, and quality flags into JSON subtitle output.
- Serializes UTF-8 SRT, WebVTT, ASS, JSON using integer millisecond timestamps; no runtime dependencies.
- Atomic output file publication; refuses overwrite by default, explicit overwrite supported; validates extension.
- Adds subtitle config for source fallback.

## Verification
- `.venv/bin/python -m pytest -q` — PASS (66 tests).
- `.venv/bin/python -m ruff check src tests` — PASS.
- `.venv/bin/subforge config validate --config ./config/default.toml` — PASS.
- Tests cover timestamp serialization, bilingual/source-only cues, grouping, overflow, atomic writes and overwrite behavior.

## Limitations
- No subtitle CLI command or end-to-end job orchestration yet.
- `reading_speed_cps` remains config-only; no retiming that could desynchronize speech. Overflow is surfaced as cue flags for review.
- ASS uses a conservative fixed default style; per-user typography/styling is not configurable.
- No line-break language segmentation; wrapping uses whitespace and preserves long-token text.

## Next phase
Phase 07 — persistence/job state. See `docs/PHASE-07-REPORT.md`.
