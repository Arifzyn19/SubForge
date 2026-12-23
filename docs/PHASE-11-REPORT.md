# PHASE 11 REPORT — Multi-Language Speech Recognition

**Status:** PASS — configurable file-level language selection and metadata preservation.

## Implemented
- Added `--source-language auto|TAG` to `subforge jobs run`; absent option preserves `asr.language` config behavior.
- Configured/manual tags are validated and normalized for job snapshots. BCP 47 script/region tags remain in metadata; faster-whisper receives its base language code.
- Transcript schema 1.1 adds `requested_language`, `detected_language`, `detection_confidence`, `transcription_status`, and `segment_language_detection`. Existing `source_language` and `language_probability` remain for compatibility.
- Auto mode records backend-reported detected language/confidence. Manual mode records the requested tag and backend source-language field; detection-only fields remain null.
- faster-whisper returns file-level detection only. Segment-level detection is explicitly recorded as `unsupported`.
- ASR retry attempts write `transcript.asr.attempt-N.json`; initial artifact keeps the legacy `transcript.asr.json` name. Stage artifact history retains earlier attempts.
- Fake/injected ASR engines without language metadata are enriched by the job layer. Existing pipeline behavior remains compatible.

## Verification
- `.venv/bin/python -m pytest -q` — PASS (93 tests).
- `.venv/bin/ruff check src tests` — PASS.
- `subforge jobs run --help` — PASS; includes `--source-language`.
- Auto/manual metadata, legacy transcript loading, retry artifact naming — covered by passing unit tests.
- Local tiny-model integration test available in suite; reports model behavior only, not language-quality certification.

## Limitations
- Detection is at file level and uses the backend's first-window detection. Mixed-language or per-segment correctness is not claimed.
- faster-whisper accepts base language codes; script/region tags are preserved as requested metadata but reduced to the base code for the backend.
- Manual runs have no detection confidence; backend confidence when a language was forced is not presented as a detection score.
- Existing consumers can keep reading `source_language` and `language_probability`; schema version identifies new serialized fields.

## Next phase

Phase 12 — Multi-Target Contextual Translation. Completed in `docs/PHASE-12-REPORT.md`.
