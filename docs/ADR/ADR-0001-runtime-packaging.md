# ADR-0001: Phase 00 Baseline Runtime & Packaging

- Status: ACCEPTED (environment) / PROVISIONAL (ASR+LLM runtime choice)
- Date: 2026-12-23

## Context
SubForge v1 is a local-first Linux CLI (spec v1.0). Phase 00 must verify environment and pick feasible runtime directions without building production features.

## Evidence
- Python 3.11.2 available; 3.12 not installed. `venv` works. System pip is PEP 668 managed.
- FFmpeg/ffprobe 5.1.9 available; probe+WAV mono 16k extraction smoke passed on synthetic fixture.
- No uv/pipx/poetry; no ASR/LLM runtimes or models installed.
- Host: 4 vCPU, 7.8GiB RAM, no GPU, ~0.75GiB free.

## Decision
- Use **Python 3.11** for initial development (compatible with spec; already present).
- Use **src/ layout + pyproject.toml + venv + pip** for packaging/dev (no uv dependency required).
- Use **FFmpeg/ffprobe via subprocess arg list** as media backend (already verified).
- Keep runtime CPU-only baseline; GPU optional/undetected.

## Consequences
- Low setup friction on this host.
- All Python deps must be installed inside venv (not system pip).
- Performance will be constrained; configs must expose threads/batch/context limits.
