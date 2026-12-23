# PHASE 04 REPORT — Alignment, VAD & Transcript Refinement

**Status:** PASS (optional VAD + ASR-word alignment adapters). Segment fallback remains available.

## Implemented
- Added `VADConfig`: enabled flag, threshold, minimum speech duration, silence separation, padding.
- Added `VADEngine` and `SileroVADEngine` using faster-whisper's bundled Silero VAD; returns integer-ms regions mapped from samples, clamped to audio duration.
- VAD disabled path avoids importing/loading runtime; no speech returns an empty region list and does not delete or mutate transcript data.
- ASR adapter now disables implicit built-in VAD; VAD is a separate inspectable stage. If legacy `asr.vad_filter=true`, output segments get a warning flag that it was not applied.
- Added `AlignmentEngine`, `ASRWordAlignmentEngine` (tightens segment boundaries to available ASR word boundaries), `SegmentFallbackAlignmentEngine` (no-op).
- Added immutable `SpeechRegion` domain value.
- Tests for region conversion/empty silence, disabled VAD, word alignment/fallback/missing words, plus real local VAD integration with generated speech and silence fixture.

## Files changed
- `src/subforge/config/schema.py`
- `config/default.toml`
- `src/subforge/domain/protocols.py`
- `src/subforge/domain/transcript.py`
- `src/subforge/engines/asr/faster_whisper.py`
- `src/subforge/engines/vad/__init__.py`
- `src/subforge/engines/vad/silero.py`
- `src/subforge/engines/alignment/__init__.py`
- `src/subforge/engines/alignment/asr_words.py`
- `tests/unit/test_vad.py`
- `tests/unit/test_alignment.py`
- `tests/unit/test_config.py`
- `tests/unit/test_faster_whisper.py`
- `tests/integration/test_vad_local.py`
- `docs/PHASE-04-REPORT.md`

## Verification
- `.venv/bin/python -m pytest -q` — PASS (`41 passed`, including local VAD integration).
- `.venv/bin/python -m ruff check src tests` — PASS (`All checks passed!`).
- Real local Silero VAD smoke: speech fixture produced `[(600, 3432)]` ms; silence-only fixture produced `[]`.
- Default config validates; full ASR/VAD inference uses local model/runtime only.

## Limitations
- Silero VAD threshold/padding are configurable; no language/speaker awareness.
- Word-boundary alignment is only available when ASR requested word timestamps; it is not forced by default because it adds compute and can have language-dependent accuracy.
- No destructive transcript filtering: VAD returns regions; a later application stage must decide how to use them while retaining raw transcript.
- No word-level correction engine, ASR retry, translation, or DB job orchestration.

## Next phase
Phase 05 — Contextual Translation Engine. See `docs/PHASE-05-REPORT.md`; the 0.5B smoke model remains unsuitable as a production default.
