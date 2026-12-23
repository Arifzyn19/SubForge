# MODEL_COMPATIBILITY (Phase 00 follow-up)

Status: local runtime/model smoke tests completed; quality acceptance remains blocked.

## ASR — faster-whisper tiny
- Package: `faster-whisper 1.2.1`; CTranslate2 `4.9.4`; ONNX Runtime `1.32.0`.
- Model: `Systran/faster-whisper-tiny`, pinned revision `d90ca5fe260221311c53c58e660288d3deb8d356`, MIT.
- Files and SHA256: `runtime/models/asr/faster-whisper-tiny/MANIFEST.json`.
- Runtime: CPU int8; English auto detection and segment/word timestamps worked.
- Quality: Indonesian output imperfect; Japanese synthetic fixture output poor/noisy (~10.47s for 8.9s clip). Do not use this as evidence of acceptable production ASR quality.

## Translation — llama-cpp-python + Qwen 0.5B GGUF
- Runtime: `llama-cpp-python 0.3.38`, CPU wheel.
- Model: `Qwen/Qwen2.5-0.5B-Instruct-GGUF`, revision `9217f5db79a29953eb74d5343926648285ec7e67`, Apache-2.0.
- File: `qwen2.5-0.5b-instruct-q4_k_m.gguf`, 491,400,032 bytes.
- SHA256: `runtime/models/translation/MANIFEST.json`.
- CPU config tested: `n_ctx=512`, `n_batch=128`, `n_ubatch=128`, `n_threads=2`.
- Structured JSON schema output passed; translation content was sometimes wrong or English, not Indonesian. Runtime smoke model only; not a production default.

## Host constraint
4 vCPU, 7.8 GiB RAM, no GPU. Separate model runs only; avoid simultaneous model loads. Larger-model evaluation requires resource monitoring and a reference fixture.
