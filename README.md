# SubForge

Local-first Linux CLI for transcription and contextual subtitle translation (Bahasa Indonesia target). Includes persisted jobs, an end-to-end local pipeline, and artifact-validated resume. Translation remains explicitly opt-in.

> **Work in progress:** SubForge v1.2 is not production-ready. Multilingual output quality and long-media resource use remain unvalidated. See [`docs/PHASE-15-QA-REPORT.md`](docs/PHASE-15-QA-REPORT.md).

## Status
- Phases 00–14: implemented; see reports in `docs/`.
- Phase 15: QA completed; release gate remains blocked.
- License: MIT; see [`LICENSE`](LICENSE).

## Requirements
- Linux
- Python 3.11+ (tested with 3.11.2)
- FFmpeg/ffprobe installed (required for later phases; checked by upcoming `doctor`)

## Developer install (editable)
```bash
cd subforge
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
```

## CLI (Phase 01)
```bash
subforge --help
subforge version
subforge --version
subforge config show
subforge config validate --config ./config/default.toml
```

Environment overrides (examples): `SUBFORGE_LOG_LEVEL=DEBUG`, `SUBFORGE_DATA_DIR=...` (see `.env.example`).

## ASR development install (Phase 03)

Install the optional ASR/VAD dependency with:

```bash
python -m pip install -e '.[asr,dev]'
```

ASR model loading is local-only by default. Configure `asr.model` with an existing model directory; downloads are never automatic. VAD settings are under `[vad]` in TOML config.

## Translation (Phase 05)

The optional local GGUF adapter requires `python -m pip install -e '.[translation,dev]'`. Translation remains disabled by default; enable only with a locally validated model. The bundled 0.5B model is smoke-test-only and not recommended for production output.

An explicitly configured OpenAI-compatible API is also supported: install `python -m pip install -e '.[llm-api]'`, add a provider under `[llm.providers.<id>]`, set `translation.engine = "openai-compatible"`, and select `translation.provider`. Set `api_key_env` to an environment-variable name, never a credential value. Example:

```toml
[llm]
default_provider = "custom"

[llm.providers.custom]
name = "Custom endpoint"
base_url = "https://api.example.com/v1"
model = "translator-model"
api_key_env = "SUBFORGE_LLM_KEY"

[translation]
engine = "openai-compatible"
provider = "custom"
enabled = true
```

Local servers may use `http://localhost` or `http://127.0.0.1`; non-local endpoints require HTTPS. Remote translation sends subtitle/context text to the configured endpoint. `subforge providers list` inspects configured endpoints; `subforge providers test <id>` sends a sample sentence. Local llama.cpp remains the default; no request is sent remotely unless the remote engine is explicitly selected.

For MKV files with embedded text subtitles, skip ASR and translate an embedded stream directly:

```bash
subforge jobs run input.mkv --embedded-subtitle-stream 5 --source-language en --translate
```

Stream numbers are FFmpeg's global stream indexes (`ffprobe -v error -show_streams -of json input.mkv`). Use a text subtitle stream; image-based PGS/DVD subtitles are unsupported. If the stream has no language tag, pass `--source-language` explicitly. Output timings come from the embedded subtitle.

## Subtitle formatting (Phase 06)

Python API: `build_subtitles(transcript, config.subtitle, format="srt")`, then `write_subtitles(document, output_path, format="srt")`. Supported formats: SRT, WebVTT, ASS, JSON. Existing output files are not overwritten unless `overwrite=True`.

## Persistence (Phase 07)

SQLite state DB defaults to `~/.local/share/subforge/subforge.sqlite3`. Python API: `SQLiteStore(config.resolved_state_db())`; stores jobs, ordered stage state, restart recovery, and SHA-256 artifact metadata.

## Jobs (Phase 08)

```bash
subforge jobs run ./media.mp4 --output-dir ./subtitles
subforge jobs run ./media.mp4 --translate --glossary ./glossary.csv
subforge jobs list
subforge jobs show JOB_ID
subforge jobs cancel JOB_ID
subforge jobs run ./media.mp4 --resume JOB_ID
subforge jobs run ./anime.mkv --source-language auto
subforge jobs run ./anime.mkv --source-language ja
subforge jobs run ./anime.mkv --translate --target-languages id,en,ms,es
subforge jobs run ./anime.mkv --translate --target-languages id,en --retry-targets en
subforge jobs run ./anime.mkv --translate --target-languages id,en --profile anime-dialogue --bilingual --bilingual-order translation-first
subforge export JOB_ID --formats srt,ass,vtt,json --bilingual
```

Global glossary: set `translation.glossary_path` in config. Project `--glossary` terms override global terms. Pair-specific JSON uses `language_pair` plus `entries`; `--bilingual` combines stored source/translation text without another inference pass.

Translation requires `translation.enabled = true` and explicit `--translate`; model downloads never start automatically. Completed outputs are reused only when every registered artifact still matches its recorded size and SHA-256. Resume reuses validated artifacts and reruns the failed stage onward.

## Model capabilities (Phase 10)

```bash
subforge models list
subforge models inspect
subforge languages list
subforge languages check --source auto --target id
```

Capabilities are `supported`, `unsupported`, or `unknown`; registry never guesses model coverage. Optional local `subforge-model.json` manifests declare metadata; see `docs/PHASE-10-REPORT.md`. Inspection does not load inference runtimes, contact a network, or download models.

ASR transcripts record requested language separately from detected language and detection confidence (auto mode only). faster-whisper detection is file-level; segment-level language detection is marked unsupported. Retries save numbered ASR artifacts rather than replacing earlier ASR output. See `docs/PHASE-11-REPORT.md`.

## Tests / lint
```bash
.venv/bin/python -m pytest
.venv/bin/python -m ruff check src tests
```

## Notes / safety
- No telemetry. Local inference remains the default; custom API use is explicit. Model downloads (future) must be explicit.
- `runtime/`, models, media, and subtitle outputs are gitignored.
- See `docs/PHASE-00-REPORT.md` for feasibility/blockers.
