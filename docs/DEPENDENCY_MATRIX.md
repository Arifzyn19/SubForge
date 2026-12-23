# DEPENDENCY_MATRIX (Phase 00 follow-up)

| Component | Status | Verified version/evidence | Notes |
|---|---|---|---|
| Python | PRESENT | 3.11.2 | venv used; 3.12 absent. |
| FFmpeg / ffprobe | PRESENT | 5.1.9-0+deb12u1 | Probe/extract passed in Phase 00 and 02. |
| SQLite | PRESENT | 3.40.1 | stdlib. |
| faster-whisper | INSTALLED | 1.2.1 | CPU model inference passed; tiny quality insufficient for production. |
| CTranslate2 | INSTALLED | 4.9.4 | faster-whisper backend. |
| ONNX Runtime | INSTALLED | 1.32.0 | Faster-whisper dependency. |
| llama-cpp-python | INSTALLED | 0.3.38 | Prebuilt CPU wheel, import and GGUF inference passed. |
| huggingface-hub | INSTALLED | 2.8.0 | Used for explicitly pinned downloads. |
| ASR model | DOWNLOADED | Systran/faster-whisper-tiny @ `d90ca5fe260221311c53c58e660288d3deb8d356` | MIT; checksums in runtime manifest. Tiny Japanese quality poor. |
| Translation model | DOWNLOADED | Qwen/Qwen2.5-0.5B-Instruct-GGUF @ `9217f5db79a29953eb74d5343926648285ec7e67` | Apache-2.0; Q4_K_M; checksums in runtime manifest. Translation quality inadequate. |
| Host | CONSTRAINED | 4 vCPU, 7.8 GiB RAM, no GPU | Tests ran separately; do not load both models concurrently without monitoring. |
| cmake / pkg-config | MISSING | command not found | CPU prebuilt llama wheel avoided source build. |
| GPU/CUDA | MISSING | no `nvidia-smi` | CPU-only. |

## Decision
Runtime install and local inference verified. **No production-quality ASR/translation model approved.** Phase 00 remains blocked pending human-reviewed multilingual fixtures and stronger model quality/resource tests.
