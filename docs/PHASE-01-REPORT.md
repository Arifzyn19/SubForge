# PHASE 01 REPORT — Project Foundation, Packaging & Configuration

**Date:** 2026-12-23
**Scope:** Phase 01 only. No ASR, no translation, no alignment/VAD, no SQLite job manager, no pipeline.

## Implemented
- `src/` layout package: `subforge` (`__init__`, `__main__`, version `0.1.0`).
- Packaging: `pyproject.toml` (setuptools build backend), editable install, entry point `subforge = subforge.cli.app:main`.
- CLI (Typer + Rich): `subforge --help`, `subforge --version/-V`, `subforge version`, `subforge config show`, `subforge config validate`.
- Config: TOML loader (`tomllib`) + environment overrides (`SUBFORGE_*` aliases + `SUBFORGE__section__key`), precedence **CLI overrides > env > TOML file > defaults**. Invalid config returns exit code 2.
- Domain: typed errors with stable exit codes (1/2/3/4/5/6/7/8) and core enums (`JobStatus/StageName/StageStatus`) for future phases.
- Pydantic v2 schema (`extra=forbid`) for app/media/asr/alignment/translation/subtitle/jobs/resources config; validates ranges and format list.
- Baseline files: `config/default.toml`, `.env.example` (no secrets), `.gitignore` (runtime/models/media/db/outputs ignored), `README.md` (dev install).
- Tests: config loader/defaults/precedence/invalid cases + CLI smoke tests (Typer CliRunner).

## Files changed/created (Phase 01)
- `subforge/pyproject.toml`
- `subforge/.gitignore`
- `subforge/.env.example`
- `subforge/README.md`
- `subforge/config/default.toml`
- `subforge/src/subforge/__init__.py`
- `subforge/src/subforge/__main__.py`
- `subforge/src/subforge/cli/app.py`
- `subforge/src/subforge/cli/render.py`
- `subforge/src/subforge/cli/commands/config_cmd.py`
- `subforge/src/subforge/config/loader.py`
- `subforge/src/subforge/config/schema.py`
- `subforge/src/subforge/domain/errors.py`
- `subforge/src/subforge/domain/enums.py`
- `subforge/tests/unit/test_config.py`
- `subforge/tests/unit/test_cli.py`
- `subforge/docs/PHASE-01-REPORT.md`

## Tests / verification (actual)
Commands run (Linux, repository root):
- `python3 -m venv .venv && .venv/bin/python -m pip install --upgrade pip` — PASS (pip 26.3.1 in venv).
- `.venv/bin/python -m pip install -e '.[dev]'` — PASS (editable install; deps installed: typer/rich/pydantic/pytest/ruff/...).
- `.venv/bin/python -m pytest -q` — PASS (`10 passed`).
- `.venv/bin/python -m ruff check src tests` — PASS (`All checks passed!`).
- `.venv/bin/subforge --help` — PASS (shows version/config commands).
- `.venv/bin/subforge version` — PASS (`subforge 0.1.0`).
- `.venv/bin/subforge config validate --config ./config/default.toml` — PASS (prints effective config JSON).

## Notes / decisions
- Used `tomllib` (Python 3.11 stdlib) for TOML reading + `tomli-w` dependency reserved for future config writing (not used yet).
- Kept config/env surface minimal and safe (no API keys/secrets). Env alias mapping is explicit to avoid accidental secret/config leakage.
- CLI error handling maps `SubforgeError` to stable exit codes; `config` subcommands return exit code 2 on invalid config.
- No network/model/runtime dependencies added.

## Known limitations / blockers
- Phase 00 blockers remain: no local ASR/LLM model+runtime spike completed (no models downloaded; needs approval). This does not affect Phase 01 foundation.
- `uv` not installed on host; used venv+pip (acceptable).
- No type-checker (mypy/pyright) configured in Phase 01 deps; can be added in Phase 02+ (ruff+pytest pass).

## Next phase
Phase 02 — Media Inspection & Audio Processing (ffprobe adapter, safe ffmpeg extraction, validation/timeouts/cleanup, tests). Do not start without user instruction.
