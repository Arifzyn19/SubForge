# PHASE 13 REPORT — Translation Profiles, Glossary & Bilingual Subtitles

**Status:** PASS — local profile selection, pair-aware glossary merge and bilingual ordering.

## Implemented
- Added six CLI translation profiles: `natural`, `literal`, `anime-dialogue`, `formal`, `casual`, `documentary`. Profiles only modify existing prompt configuration; no extra inference pass.
- Added optional `translation.glossary_path` for global glossary plus existing `--glossary` for project glossary. Project entries override global terms case-insensitively.
- Added roadmap JSON glossary support (`language_pair`, `entries`, `source`, `translation`, `notes`) while retaining existing `terms` JSON and CSV formats.
- Pair-scoped glossaries apply only to matching source-target pair; unscoped glossary applies to all targets. Pair comparison is case-insensitive.
- Added `subtitle.bilingual_order` and `--bilingual/--no-bilingual`, `--bilingual-order source-first|translation-first`. Composition uses stored source + target texts; timestamps unchanged.
- Config/profile/glossary settings are captured in job config and translation cache identity.

## Verification
- `.venv/bin/python -m pytest -ra` — PASS (99 tests).
- `.venv/bin/ruff check src tests` — PASS.
- CLI help and default config validation — PASS.

## Limitations
- Profiles map to generic tone/formality prompt guidance; no model-specific tuning or profile file format added.
- Each run accepts one project glossary file; directory discovery and global glossary path are explicit configuration only.
- `--bilingual` remains output formatting; it does not trigger inference. Existing single-target API behavior is unchanged.

## Next phase

Phase 14 — Multi-Language Export System. Implemented in `docs/PHASE-14-REPORT.md`.
