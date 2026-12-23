# PHASE 00 REPORT — Repository Audit, Feasibility & Technical Decisions

**Date:** 2026-12-23 (initial audit + user-approved model/runtime spikes)
**Scope:** Audit and feasibility spikes only. No production pipeline/features implemented.
**Workspace:** local development checkout.

## Environment
- Python 3.11.2; Python 3.12 absent. `venv` works; system pip is PEP 668 managed.
- FFmpeg/ffprobe 5.1.9; git 2.39.5; SQLite 3.40.1.
- 4 vCPU, AMD EPYC 7642 VM; 7.8 GiB RAM; no NVIDIA GPU; 84 GiB disk available.
- `uv`, `pipx`, `poetry`, `cmake`, `pkg-config` absent. CPU llama.cpp wheel avoided source build.
- Initial available RAM was limited; unrelated development services were stopped by the operator. Available RAM later varied between ~1.6–3.6 GiB.
- PyPI/Hugging Face reachable. Downloads below were explicit, pinned, and approved. Runtime must still avoid network access.

## Runtime installation
Installed only in project `.venv`:
- `faster-whisper==1.2.1`
- `ctranslate2==4.9.4`
- `onnxruntime==1.32.0`
- `llama-cpp-python==0.3.38` (prebuilt CPU wheel)
- `huggingface-hub==2.8.0`

Package metadata reports MIT for faster-whisper, CTranslate2, llama-cpp-python; Apache-2.0 for huggingface-hub; MIT for ONNX Runtime.

## Models downloaded (runtime files are gitignored)

### ASR
- Repo: `Systran/faster-whisper-tiny`
- Revision: `d90ca5fe260221311c53c58e660288d3deb8d356`
- License: MIT (Hub model metadata)
- Directory: `runtime/models/asr/faster-whisper-tiny/`
- File SHA256s and sizes: `runtime/models/asr/faster-whisper-tiny/MANIFEST.json`

### Translation
- Repo: `Qwen/Qwen2.5-0.5B-Instruct-GGUF`
- Revision: `9217f5db79a29953eb74d5343926648285ec7e67`
- File: `qwen2.5-0.5b-instruct-q4_k_m.gguf`, 491,400,032 bytes
- License: Apache-2.0 (Hub model metadata)
- SHA256 and metadata: `runtime/models/translation/MANIFEST.json`

## Feasibility spikes

### FFmpeg/ffprobe — PASS
Synthetic lavfi 2s tone + MP4 fixture probed and extracted. Confirmed output `pcm_s16le`, 16 kHz, mono, duration 2.020125s.

### faster-whisper tiny — runtime PASS; quality insufficient for production
Fixtures generated locally with espeak-ng (synthetic speech, not copyrighted media). CPU, `int8`, 2 threads, beam size 1, VAD off:

| Fixture | Result | Elapsed | Peak RSS |
|---|---|---:|---:|
| English, auto detect | detected `en`, probability 0.895; non-empty segment with valid timestamps | 1.10s | 276 MiB |
| English, word timestamps | non-empty word-level timestamps | 1.18s | 276 MiB |
| Indonesian, explicit | language metadata `id`; output non-empty but imperfect | 0.70s | 255 MiB |
| Japanese, explicit | language metadata `ja`; output poor/noisy | 10.47s | 307 MiB |

Conclusion: local ASR and timestamps work. Tiny model Japanese recognition failed this smoke test; do not claim production quality. These are small synthetic fixtures, not a representative benchmark.

### llama.cpp / llama-cpp-python + Qwen 0.5B — runtime/schema PASS; translation quality insufficient
- CPU-only load: `n_ctx=512`, `n_batch=128`, `n_ubatch=128`, `n_threads=2`.
- Model load ~0.47s; schema-constrained JSON completion ~1.4–2.1s; peak RSS ~635–642 MiB in isolated process.
- `response_format` JSON Schema produced parseable object with `unit_id` and `translated_text`.
- Translation checks were inconsistent: outputs sometimes English rather than Indonesian, or semantically wrong. JSON validity did not ensure translation validity.

Conclusion: local inference is feasible, but this 0.5B model is a runtime smoke model only; **not a production translation default**.

## Decisions (provisional)
- Python 3.11, `src/` layout, `pyproject.toml`, isolated venv.
- FFmpeg/ffprobe subprocess arg lists (already verified in Phase 02).
- ASR candidate: faster-whisper/CTranslate2; runtime validated, model quality needs larger-model benchmark.
- Translation candidate: llama.cpp via llama-cpp-python/GGUF; runtime validated, model quality needs stronger model/reference evaluation.
- Alignment initial path: segment-level ASR timestamps; word alignment deferred.
- Do not load ASR and LLM simultaneously on this constrained host unless memory headroom is verified.

## Blockers / limitations
1. Tiny ASR quality is poor on Japanese fixture; larger model/resource tradeoff unmeasured.
2. Qwen 0.5B translation quality is inadequate/inconsistent; no production translation model selected.
3. No human-reviewed multilingual dialogue fixture with Indonesian references; no valid quality benchmark yet.
4. 7.8 GiB RAM host remains constrained; inference tests were run in separate processes.
5. No offline/telemetry audit of full application yet (no production inference path implemented).

## Status
**BLOCKED (runtime feasibility PASS; production-quality acceptance BLOCKED).**

Minimal local ASR and LLM paths ran; ASR returned timestamps, LLM returned schema-constrained JSON. Quality criteria remain unmet. Do not mark model choices as production-ready.

## Next actions
1. Add legal, human-reviewed JA/KO/EN/ZH audio/dialog fixtures and Indonesian references.
2. Evaluate one larger ASR model and one stronger GGUF model separately; measure quality, peak RSS, and latency.
3. Pin approved revisions, licenses, and checksums for any default model.
4. Promote provisional ADRs only when quality/resource criteria pass.

Phase 01 is implemented; see `docs/PHASE-01-REPORT.md`. This follow-up made no production code changes.
