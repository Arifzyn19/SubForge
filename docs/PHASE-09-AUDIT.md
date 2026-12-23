# PHASE 09 AUDIT — Repository & Compatibility

**Status:** COMPLETE — audit only; no Phase 10+ implementation started.

## Scope and verification

Inspected source tree, configuration and environment loading, SQLite store, job pipeline/CLI, ASR/VAD/alignment/translation adapters, transcript and subtitle models/exporters, ADRs, model/dependency notes, and automated tests.

- `.venv/bin/python -m pytest -ra` — **81 passed**.
- `.venv/bin/python -m ruff check src tests` — **PASS**.
- CLI help (`subforge`, `subforge jobs`) — **PASS**.
- `subforge config validate --config ./config/default.toml` — **PASS**.
- Local tiny ASR, VAD and FFmpeg integration tests ran in this environment as part of the 81 passing tests. These are smoke/fixture checks, not model-quality acceptance.
- No `.git` directory is present in the supplied workspace; commit history and user-vs-generated diff could not be audited.

## Compatibility summary

| Capability | Current implementation | v1.2 compatibility |
|---|---|---|
| Source language selection | `asr.language` accepts a string; `auto` maps to backend detection, manual value passes through. | Basic auto/manual path exists. No language-tag validation or model capability check. No per-segment language detection. |
| Detection metadata | Transcript stores `source_language` and optional `language_probability` from faster-whisper. | Useful base; requested language is not stored separately. Probability is backend-provided, not calibrated. |
| Original transcript | ASR output is saved as `transcript.asr.json` before alignment/translation; translation copies segments and preserves source text. | Translation failure does not erase the ASR artifact. Artifact file can be replaced when the ASR stage is explicitly retried; no version history/immutability guarantee. VAD annotations are added before the ASR artifact is saved. |
| Multiple target languages | `translation.target_language`, `translated_text`, one translation stage. | Not supported. Translation tasks/status/cache are not target-scoped. |
| Translation context | Context builder includes neighboring segments, glossary matches and profile; retry is bounded for malformed structured output. | Reusable base for target-specific extension; currently one target per call. |
| Glossary | JSON/CSV list of source/target terms. | No language-pair/global/project scope; documented v1.2 `language_pair`/`entries` JSON shape is not accepted. |
| Bilingual output | Existing `subtitle.bilingual` combines source + translation without another inference pass. | Partial support; order is fixed source-first. No CLI ordering option. |
| Export | SRT, ASS, VTT, JSON serializers; subtitle document has one language field. | Existing formats remain usable. No per-language filenames, multi-language package, or versioned v2 multi-target JSON schema. |
| Job/stage persistence | SQLite jobs, ordered stages, attempts, errors, artifact SHA-256. | Good base for extension; schema has no `user_version` or migration framework. Existing databases have only `CREATE TABLE IF NOT EXISTS`. |
| Resume/recovery | Explicit `--resume JOB_ID`, input/config/glossary snapshot checks, completed artifact validation, retry failed stage. | Single failed stage only. Recovery is not invoked automatically by CLI. No per-target retry/partial success. |
| Model capability registry | None. Model paths are local-only by default; adapters do not advertise language capability. | Required before claiming language support. No auto-download behavior is intended. |

## Findings and blockers

### High — address before multi-target implementation

1. **SQLite schema upgrade path absent.** `SQLiteStore._initialize()` creates tables but records no schema version and performs no migrations. A multi-target schema must be introduced with a tested migration from a copied Phase 00–08 database; do not assume `CREATE TABLE IF NOT EXISTS` upgrades existing state.
2. **Transcript schema is single-target.** `TranscriptSegment.translated_text` and `translation_status` cannot represent independent target results/statuses. Preserve v1.0 reads and existing single-target API while adding a versioned compatible representation; do not overwrite source text/artifacts.
3. **Resume startup is manual.** `recover_interrupted()` exists, but CLI commands do not call it. Jobs left RUNNING after process death remain so until an explicit caller runs recovery. Recovery ownership/locking is not defined; blindly running recovery while another process is active would be unsafe.
4. **No artifact history/immutability.** Artifact rows are append-only metadata, but files such as `transcript.asr.json` are replaced on retries. v1.2 must decide whether immutable versioned artifacts are needed before cache/retry semantics depend on them.

### Medium — scope for Phases 10–14

5. **Language capability is assumed.** Language fields are unconstrained strings; no BCP 47 normalization, supported/unknown state, or model-side capability check. Faster-whisper returns detection metadata, but mixed-language accuracy is not represented.
6. **Single-target state couples failures.** Translation is one stage in the job state machine; a failed translation fails the whole job. No independent target records, cache keys, or target-only retry exist.
7. **Glossary/profile are not language-pair scoped.** The current glossary loader expects `terms`, while the roadmap example uses `language_pair` and `entries`. Translation profile is a single config object; no per-target override exists.
8. **Subtitle language/order metadata is limited.** Bilingual output already works source-first, but has no ordering setting. Exporters operate on one `SubtitleDocument`; JSON currently serializes that v1.0 document, not the roadmap multi-target schema.
9. **Concurrency/reliability settings are mostly declarative.** `max_parallel_jobs`, `lock_timeout_seconds`, `retry_failed_stage`, and `retain_days` do not drive a scheduler, lease, automatic retry, or cleanup. Current runner is synchronous and single-process by design.
10. **Some configured behaviors are not wired end-to-end.** `resources.max_audio_minutes_per_chunk` is not used for chunking; `subtitle.reading_speed_cps` is not applied in cue formatting; `app.keep_intermediates` does not currently trigger cleanup. `asr.vad_filter` is deliberately not applied by ASR and is reported as a flag when enabled.

## Migration/extension recommendation

- Keep Phase 00–08 commands, config keys, adapters and v1 transcript/export behavior working.
- Before schema changes, add a schema version and an idempotent migration tested against a copied Phase 08 SQLite database; retain a backup/rollback strategy.
- Keep the ASR source transcript as the immutable parent artifact. Store detected/requested language metadata separately from per-target translations.
- Model each target as an independent task/artifact/status; failed targets must not invalidate completed targets or source ASR.
- Key translation cache validity to source artifact digest, target tag, model/runtime identity, glossary and profile/settings.
- Treat capability as supported/unsupported/unknown; never infer universal support from the backend name. Keep inference local and downloads explicit.
- Build bilingual and language-specific exports from persisted source/translation artifacts; preserve current serializers and filenames unless an explicit new output mode is selected.

## Blockers / decisions needed

- No production-quality ASR/translation model approved. `docs/MODEL_COMPATIBILITY.md` marks tiny ASR and Qwen 0.5B as smoke-only; Phase 00 remains quality-blocked.
- Define whether model capability metadata is user-declared, backend-derived, or verified per installed model. Do not promise language coverage until this is decided and tested.
- Decide v1 transcript compatibility policy (read legacy v1, write v1 or v2, and migration/export behavior) before changing the transcript schema.
- Decide job recovery ownership/locking before automatic startup recovery or concurrent CLI jobs.

## Phase 09 conclusion

The v1.0 architecture is a viable local-first base for incremental v1.2 work. Existing source language auto/manual behavior, original-text preservation, contextual single-target translation, bilingual source-first formatting, and four subtitle serializers are reusable. The primary breaking gaps are multi-target data/state, capability validation, schema migration/versioning, and production model quality. No code/config/database changes were made for this audit.

## Next phase

Phase 10 — Local Model Capability Registry. Implemented in `docs/PHASE-10-REPORT.md` after the audit's conservative metadata policy: no metadata means unknown; no model downloads.
