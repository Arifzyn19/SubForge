# PHASE 15 QA REPORT — Integration, QA & Release

**Result:** QA suite passes. **v1.2 release readiness: BLOCKED.** Do not publish as production-ready.

## Test matrix

| Area | Evidence | Result |
|---|---|---|
| Phase 00–08 regression | Full unit/integration suite | PASS; see final run below |
| Local ASR, English synthetic speech | `tests/integration/test_asr_local_model.py` | Smoke PASS; not language-quality evidence |
| Japanese → Indonesian; English → Indonesian quality | No human-reviewed reference corpus | NOT VERIFIED |
| Korean → Indonesian; Japanese → English capability | Registry has no verified declarations | UNKNOWN; not claimed |
| One source → multiple targets | Multi-target application test; independent target calls | PASS with fake engine |
| Translation failure preserves original | Partial-target test inspects original ASR artifact | PASS |
| One target fails; others complete | Multi-target partial-success test | PASS with fake engine |
| Job resume/recovery | Failed ASR resume test and SQLite recovery tests | PASS |
| Failed-target retry | Target-only retry test | PASS with fake engine |
| Bilingual output/timing | Formatter and persisted-export tests | PASS; unchanged millisecond timestamps |
| SRT / ASS / VTT / JSON | Serializer tests + Phase 14 golden SRT/JSON fixtures | PASS |
| Unicode/CJK and long transcript data | 10,000-segment JSON v2 test | PASS; data-shape test, not long-media runtime benchmark |
| Offline behavior | Local ASR integration sets offline environment and blocks socket connect; source scan finds no HTTP client/download path | PASS within tested boundary; no whole-OS network sandbox claim |
| Artifact integrity | Store verifies recorded file size/SHA-256; export rechecks transcript hash | PASS in code path; no concurrent filesystem stress test |
| Memory/long-media runtime | No sustained media benchmark or peak-RSS run in this phase | NOT VERIFIED |

## Security and compatibility checks

- No external AI API or runtime download code found by source scan. The only `download` match is an ASR safety comment.
- ASR model requires an explicit local directory; translation requires an explicit local GGUF file. Both remain disabled/configured conservatively.
- The original ASR transcript artifact remains separate from translation outputs.
- Legacy transcript JSON remains schema 1.1; multi-language JSON v2 is a separate export.
- Existing SRT/ASS/VTT/JSON serializers remain in use.
- Export refuses existing paths and writes each file atomically. Multi-file export is not a single filesystem transaction; an I/O failure midway can leave earlier files published.
- Workspace has no Git metadata, so branch diff, tracked-file status, and commit cleanliness could not be checked.

## Actual verification

- `.venv/bin/python -m pytest -ra` — PASS (103 passed; local ASR integration ran in this environment).
- `.venv/bin/ruff check src tests` — PASS.
- `.venv/bin/subforge --help`, `subforge export --help` — PASS.
- `grep -RniE 'requests\\.|urllib\\.request|httpx|https?://|snapshot_download|from_pretrained|hf_hub_download|download' src/subforge` — only safety comment match.
- Local tiny ASR results and known quality/resource limitations are documented in `docs/PHASE-00-REPORT.md`; those blockers remain open.

## Release gate

Not ready. Production-quality multilingual ASR/translation remain unapproved; Japanese/English/Korean target quality and memory/long-media runtime are unverified. Close these blockers with licensed human-reviewed reference fixtures, model capability/quality evidence, and resource benchmarks before changing this status.

See `docs/RELEASE-v1.2.md` for release notes and explicit blocked status.
