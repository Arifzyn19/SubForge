# SubForge v1.2 Release Notes

**Release status: NOT READY — QA gate blocked.** This document records intended v1.2 functionality; it is not an approval to publish or a production-quality claim.

## Included roadmap functionality

- File-level source-language metadata and local model capability declarations.
- Contextual multi-target translation with per-target status, cache, failure isolation, and retry.
- Translation profiles, pair-aware global/project glossary, and configurable bilingual ordering.
- Deterministic per-language SRT/ASS/VTT plus versioned multi-language JSON export from persisted transcripts.
- Local-only inference policy; no automatic model download or external AI API.

## Compatibility

- Existing transcript schema 1.1 and subtitle serializers remain supported.
- Multi-language JSON schema v2 is additive; existing transcript JSON is not migrated or replaced.
- Local inference remains disabled/configured explicitly; model capability without metadata remains unknown.

## Known blockers

- Tiny ASR and Qwen 0.5B translation are smoke-test models, not approved for production quality (`docs/PHASE-00-REPORT.md`).
- No human-reviewed multilingual benchmark establishes Japanese, English, or Korean translation quality.
- No sustained long-media runtime or peak-memory benchmark completed.
- Phase 15 integration tests use fake translation engines for deterministic multi-target behavior; that does not verify model translation quality.

## Required before release

1. Add licensed human-reviewed multilingual audio/reference fixtures and score representative local models.
2. Verify model capability declarations against those evaluations.
3. Measure peak RSS, latency, cancellation, and recovery on long media.
4. Rerun the release suite on a clean, version-controlled checkout; record exact commands/results.
5. Obtain explicit release approval; update package version only as part of that release.
