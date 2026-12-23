# PHASE 10 REPORT — Local Model Capability Registry

**Status:** PASS — configured local model inspection and explicit capability checks.

## Implemented
- Added local registry inspection for configured ASR/translation models: model ID, configured path, availability, runtime availability, task and capability metadata status.
- Added opt-in adjacent/local `subforge-model.json` manifests with strict schema/task/runtime validation.
- Added source/target language capability declarations and automatic language-detection capability declaration.
- Added conservative capability results: `supported`, `unsupported`, `unknown`. Missing, malformed or unavailable model/runtime metadata never implies support.
- Added common BCP 47 casing normalization (language lowercase, script title-case, region uppercase) and malformed-tag rejection.
- Added CLI: `models list`, `models inspect [MODEL_ID]`, `languages list`, `languages check --source LANG|auto --target LANG`.
- `languages check` exits 6 when metadata explicitly says unsupported; unknown is reported without a false failure claim.
- Registry reads only local config/model manifests and checks runtime package presence; it does not load inference runtimes, contact a network, or download models.
- No default model language claims added: existing smoke models remain unapproved for production quality.

## Manifest format

Place `subforge-model.json` inside a configured model directory. For a model file, place `<filename><suffix>.subforge.json` beside it (for example `translation.gguf.subforge.json`). Fields:

```json
{
  "schema_version": 1,
  "model_id": "local-model-name",
  "task": "asr",
  "runtime": "faster-whisper",
  "supported_source_languages": ["ja", "zh-Hans"],
  "supports_language_detection": true
}
```

Translation manifests use `"task": "translation"` and `supported_target_languages`. Omit a capability field to retain `unknown`. Declarations are local metadata, not independent quality certification.

## Verification
- `.venv/bin/python -m pytest -q` — PASS (90 tests).
- `.venv/bin/python -m ruff check src tests` — PASS.
- `subforge --help`, model/language command help, default config validation — PASS.
- Default model registry check reports `unknown` capabilities; no network/model load performed.

## Limitations
- Only configured ASR and translation models are enumerated; no directory-wide scanning or model loading.
- A manifest is a user/operator declaration; the registry does not benchmark or prove quality.
- Language-tag normalization is a conservative common BCP 47 subset, not a full registry-aware canonicalizer.
- Capability checking is informational; Phase 11+ integration must decide how execution rejects unsupported/unknown inputs.

## Next phase

Phase 11 — Multi-Language Speech Recognition. Completed in `docs/PHASE-11-REPORT.md`.
