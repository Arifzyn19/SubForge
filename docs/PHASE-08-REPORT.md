# PHASE 08 REPORT — CLI & End-to-End Job Orchestration

**Status:** PASS — synchronous local pipeline wired to persisted job state.

## Implemented
- Added `subforge jobs run|list|show|cancel`.
- Wired probe → audio extraction → optional VAD → local ASR → optional alignment → optional translation → subtitle export.
- Every executed/skipped stage and generated artifact is recorded in SQLite.
- Artifacts are SHA-256 checked before reuse or resume. Completed matching jobs are reused only when registered artifacts remain intact.
- `--resume JOB_ID` verifies input fingerprint, config/glossary snapshot and artifacts, then restarts from the failed stage.
- Cancellation is checked between stages and passed to cancellable engines.
- Subtitle output is no-clobber by default; `--overwrite` is explicit.
- Translation requires both config enablement and explicit `--translate`; model construction remains local-only.
- Added fake-engine pipeline tests covering artifact registration, stage outcomes, output reuse, failure persistence, validated resume and translation opt-in.

## Verification
- `.venv/bin/python -m pytest -q` — PASS (81 tests).
- `.venv/bin/python -m ruff check src tests` — PASS.
- CLI help and config validation — PASS.

## Limitations
- One job runs synchronously per CLI process; no background worker or parallel scheduler.
- Cancellation command updates persisted state; it cannot signal another process. A running process observes cancellation at stage boundaries and engine callbacks.
- Resume is available only for one persisted failed stage and validated completed-stage artifacts. Interrupted work is represented as a failed stage during recovery.
- VAD regions annotate transcript segments; current ASR adapter does not perform VAD-based chunk splitting.
- The tiny ASR and 0.5B translation model remain smoke-test-only; no automatic downloads.

## Next phase
Phase 09 requires separate user instruction.
