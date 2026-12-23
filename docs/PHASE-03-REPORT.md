# PHASE 03 REPORT — ASR & Transcript Domain

**Status:** PASS (adapter + integration smoke); model quality limitations remain documented in Phase 00.

## Implemented
- Immutable Pydantic transcript domain (`TranscriptMedia`, `Transcript`, `TranscriptSegment`, `TranscriptWord`) with integer millisecond timestamps, language/model metadata, ordering/range checks.
- `ASREngine` protocol and lazy-loaded `FasterWhisperEngine` adapter.
- Local-only model path enforcement; named Hub model IDs rejected to prevent implicit downloads.
- CPU/thread/compute/language/beam/VAD/word timestamp config passed to faster-whisper.
- Segment + optional word timestamps normalized to integer milliseconds; stable `seg-000001` IDs.
- Progress callback and cancellation checks at segment boundaries.
- Atomic raw transcript JSON save with schema version.
- Optional package extra: `.[asr]`; base CLI remains independent from faster-whisper.
- Synthetic local-model integration smoke test, fake-runtime unit tests.

## Files changed
- `src/subforge/domain/transcript.py`
- `src/subforge/domain/protocols.py`
- `src/subforge/engines/__init__.py`
- `src/subforge/engines/asr/__init__.py`
- `src/subforge/engines/asr/faster_whisper.py`
- `src/subforge/config/schema.py`
- `config/default.toml`
- `pyproject.toml`
- `README.md`
- `tests/unit/test_transcript.py`
- `tests/unit/test_faster_whisper.py`
- `tests/integration/test_asr_local_model.py`
- `docs/PHASE-03-REPORT.md`

## Verification
- `.venv/bin/python -m pytest -q` — PASS (`32 passed`, includes local tiny ASR smoke test).
- `.venv/bin/python -m ruff check src tests` — PASS.
- `.venv/bin/subforge config validate --config ./config/default.toml` — PASS.
- Local model test used existing ignored `runtime/models/asr/faster-whisper-tiny`, empty temporary Hugging Face cache, CPU int8, 2 threads; returns English detection + ordered integer-ms segments.

## Limitations
- Tiny model is a smoke-test model only; Japanese quality failed prior Phase 00 fixture. See `docs/PHASE-00-REPORT.md`.
- Adapter is library API only; no `transcribe` CLI orchestration yet (pipeline/CLI integration is Phase 08).
- Cancellation is checked between yielded ASR segments; it cannot interrupt a currently executing model inference chunk.
- No ASR artifact DB registration, alignment, translation, or job resume in this phase.

## Next phase
Phase 04 — VAD & Alignment Refinement. See `docs/PHASE-04-REPORT.md`.
