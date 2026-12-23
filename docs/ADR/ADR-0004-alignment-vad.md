# ADR-0004: Alignment & VAD Initial Strategy

- Status: ACCEPTED (initial strategy)
- Date: 2026-12-23

## Context
Spec makes alignment pluggable and optional; VAD configurable. Phase 04 must not make pipeline fail when optional alignment unavailable.

## Evidence
- No alignment/VAD packages installed; no compatibility spike performed.
- ASR baseline itself not yet validated on this host.
- Resource budget is tight (CPU-only, limited RAM).

## Decision
- **Alignment default for v1 pipeline:** segment-level timestamps from ASR (fallback/initial).
- Word-level alignment adapter only after a compatibility+resource spike proves value on target host.
- VAD: optional, configurable threshold/padding, can be disabled; must not drop speech silently.

## Consequences
- Lower dependency/risk; simpler initial pipeline.
- Timestamp precision may be coarser until word-level alignment is proven.
