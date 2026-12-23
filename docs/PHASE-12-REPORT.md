# PHASE 12 REPORT — Multi-Target Contextual Translation

**Status:** PASS — sequential local targets, target-level status, cache and retry support.

## Implemented
- Added `translation.target_languages` config and `--target-languages id,en,...` CLI option. Existing `target_language` remains the single-target fallback.
- Target tags are normalized and de-duplicated. Supplying target languages opts into translation; config must still explicitly enable the local translation engine.
- Translation runs sequentially against the same source transcript. Each result preserves segment IDs/timestamps; ASR artifact remains a separate unchanged artifact.
- Transcript schema stores `translations`, per-segment `translation_statuses`, and transcript-level target statuses/errors. Legacy `translated_text` maps to the first successful requested target for existing formatters.
- Target failures are isolated. Successful target translations remain in the transcript/export; the overall job can complete with target failures recorded.
- Added per-target translation artifacts and target export filenames. First successful target keeps legacy output filename; other targets use `<stem>.<lang>.<format>`.
- Added local cache keyed by source transcript content, target tag, model file digest(s), glossary, profile, engine and decoding/context settings. Cache records validate source segment IDs and non-empty output.
- Added `--retry-targets` to rerun only selected languages. Retry requires a prior matching source/config and a failed status for each selected target; previous target artifacts remain intact.
- No schema/database migration, network, or auto-download added.

## Verification
- `.venv/bin/python -m pytest -ra` — PASS (95 tests).
- `.venv/bin/ruff check src tests` — PASS.
- `subforge jobs run --help` — PASS; source, target, retry options present.
- `subforge config validate --config ./config/default.toml` — PASS.
- Tests cover partial success, target-only retry, cache reuse, model-content invalidation, segment/timestamp preservation and unchanged source transcript.

## Limitations
- Target execution is sequential, not parallel. This keeps local runtime memory bounded and behavior deterministic.
- Retry is a new job invocation keyed to an earlier matching job, not an in-place mutation of its stage history. Retry outputs use retry-specific artifact paths; main subtitle output can be replaced only when overwrite/retry is explicit.
- Glossary/profile remain shared across targets; language-pair settings are Phase 13 scope.
- Translation-stage overall status is completed even if a target failed; inspect transcript `translation_statuses` and target artifacts for partial status.
- Cache model identity uses full file content hashes; very large model directories incur hashing cost during cache-key generation.

## Next phase

Phase 13 — Translation Profiles, Glossary & Bilingual Subtitles. Completed in `docs/PHASE-13-REPORT.md`.
