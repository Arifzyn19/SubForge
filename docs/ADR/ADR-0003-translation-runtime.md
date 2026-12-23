# ADR-0003: Translation Runtime Direction

- Status: PROVISIONAL — runtime/schema verified; model quality rejected for production
- Date: 2026-12-23

## Evidence
CPU prebuilt `llama-cpp-python 0.3.38` loaded pinned Qwen2.5-0.5B-Instruct Q4_K_M GGUF. JSON Schema constrained completion returned parseable `unit_id`/`translated_text`. Smoke translations were semantically inconsistent and often not Indonesian.

## Decision
Keep llama.cpp via llama-cpp-python as the local runtime candidate. Qwen 0.5B is a runtime smoke model only, not a production translation default. Select a model only after reference-based quality and resource tests.

## Consequences
No cloud dependency; quality remains a release blocker. Keep retries/schema checks, but they cannot substitute for translation quality evaluation.
