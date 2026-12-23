# PHASE 02 REPORT — Media Inspection & Audio Processing

**Date:** 2026-12-23
**Scope:** Phase 02 only. No ASR, no alignment/VAD, no translation, no SQLite job manager, no pipeline orchestration.

## Implemented
- `media.probe` (`ffprobe` adapter):
  - Validates input path (exists/file/readable/non-empty/size limit).
  - Runs `ffprobe` via `subprocess.run` with **argument list**, `shell=False`, timeout, and safe stderr handling.
  - Parses JSON output into typed `MediaInfo`/`AudioStreamInfo` (duration ms, format, audio stream fields).
  - Rejects files with no audio stream (`InputMediaError`, exit code 3). Missing ffprobe -> `DependencyError` (4).
- `media.ffmpeg` (audio extraction):
  - Builds safe ffmpeg command (arg list, no shell) for WAV mono 16kHz PCM (`pcm_s16le`) per config.
  - Validates input exists, checks ffmpeg binary, checks disk space (estimate + margin).
  - Runs ffmpeg with timeout; captures stderr; maps failures to safe `InputMediaError`.
  - Uses unique job/workspace output path and temp-file + atomic replace; cleans temp file on failure/timeout.
  - Optional normalize flag supported in command builder (off by default).
- `media.workspace`: creates per-job unique workspace dirs (`audio/`, `work/`, `logs/`) using safe stem.
- `utils.paths`: safe filename stem + ensure_dir helpers.
- Tests:
  - Unit: probe parsing/validation/errors/timeout mapping; ffmpeg command safety, missing binary, temp cleanup on failure, success rename.
  - Integration (real ffmpeg/ffprobe, synthetic legal fixtures): probe+extract real MP4 -> WAV 16k mono pcm_s16le; no-audio media rejected.

## Files changed/created
- `subforge/src/subforge/media/__init__.py`
- `subforge/src/subforge/media/probe.py`
- `subforge/src/subforge/media/ffmpeg.py`
- `subforge/src/subforge/media/workspace.py`
- `subforge/src/subforge/utils/__init__.py`
- `subforge/src/subforge/utils/paths.py`
- `subforge/tests/integration/__init__.py`
- `subforge/tests/unit/test_probe.py`
- `subforge/tests/unit/test_ffmpeg.py`
- `subforge/tests/integration/test_media_ffmpeg.py`
- `subforge/pyproject.toml` (ruff per-file ignore for tests E501 only)
- `subforge/docs/PHASE-02-REPORT.md`

## Tests / verification (actual)
Commands run (Linux, project virtual environment):
- `.venv/bin/python -m pytest -q` — PASS (`22 passed`, includes real ffmpeg/ffprobe integration tests)
- `.venv/bin/python -m ruff check src tests` — PASS (`All checks passed!`)

Runtime verification (integration tests exercised real binaries):
- ffprobe parsed synthetic MP4 (H.264 + AAC sine) and detected audio/duration.
- ffmpeg extracted to WAV; ffprobe confirmed output `pcm_s16le`, `16000`, `1`.
- No-audio synthetic MP4 rejected by probe with clear error.
- Failure-path unit test confirms temp `.tmp.wav` cleaned after ffmpeg non-zero exit.

## Notes / safety
- All subprocess calls use arg lists with `shell=False` + timeout.
- No source media mutation; output goes to workspace/output dir only.
- Temp output uses `.tmp.wav` (keeps extension so ffmpeg can infer format) then atomic replace.
- Errors mapped to stable domain errors/exit-code categories (dependency/input).

## Known limitations
- No CLI command yet exposes probe/extract (pipeline commands come in later phases); module-level APIs/tests only.
- Disk-space estimate is heuristic (duration-based/size fallback + margin), not a hard guarantee.
- No DB job persistence/retry/resume yet (Phase 07).
- No model download/ASR/translation work done.

## Next phase
Phase 03 — ASR & Transcript Domain (ASR protocol, faster-whisper adapter per Phase 00, transcript schema/ms timestamps, artifact save, tests with fake engine). Blocked on Phase 00 model/runtime approval for real-model spike.
