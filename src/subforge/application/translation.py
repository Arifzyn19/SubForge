from __future__ import annotations

from collections.abc import Callable, Mapping

from subforge.context.builder import ContextBuilder, build_batches
from subforge.domain.errors import CancelledError, ModelError, TranslationOutputError
from subforge.domain.protocols import TranslationEngine
from subforge.domain.transcript import Transcript
from subforge.engines.translation.models import TranslationOptions, TranslationResult


def translate_transcript(
    transcript: Transcript,
    engine: TranslationEngine,
    *,
    target_language: str,
    context_before: int,
    context_after: int,
    max_batch_units: int,
    max_context_chars: int,
    glossary: Mapping[str, str] | None = None,
    profile: Mapping[str, str | bool] | None = None,
    scene_summary: str | None = None,
    options: TranslationOptions | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> Transcript:
    builder = ContextBuilder(
        context_before=context_before,
        context_after=context_after,
        glossary=glossary,
        profile=profile,
        scene_summary=scene_summary,
        max_context_chars=max_context_chars,
        target_language=target_language,
    )
    units, context = builder.build(transcript)
    unit_to_segment = {
        unit.unit_id: unit.segment_ids for unit in units
    }
    translated: dict[str, TranslationResult] = {}
    for batch in build_batches(units, max_batch_units):
        if is_cancelled is not None and is_cancelled():
            raise CancelledError()
        translation_options = options or TranslationOptions()
        for attempt in range(translation_options.max_retries + 1):
            try:
                results = engine.translate(batch, context, translation_options)
                break
            except TranslationOutputError:
                if attempt >= translation_options.max_retries:
                    raise
        else:  # defensive; loop either breaks or raises
            raise ModelError("Translation failed after bounded retries")
        expected = {unit.unit_id for unit in batch}
        ids = [result.unit_id for result in results]
        if len(ids) != len(expected) or set(ids) != expected or len(set(ids)) != len(ids):
            raise ModelError("Translation output has missing, duplicate, or unknown unit_id values")
        for result in results:
            translated[result.unit_id] = result

    segment_results: dict[str, TranslationResult] = {}
    for unit_id, result in translated.items():
        for segment_id in unit_to_segment[unit_id]:
            segment_results[segment_id] = result

    segments = []
    for segment in transcript.segments:
        result = segment_results.get(segment.id)
        if result is None:
            raise ModelError(f"Translation result missing for segment {segment.id}")
        text = result.translated_text.strip()
        if not text:
            raise ModelError(f"Translation result is empty for segment {segment.id}")
        segments.append(
            segment.model_copy(
                update={
                    "translated_text": text,
                    "translations": segment.translations | {target_language: text},
                    "translation_statuses": segment.translation_statuses
                    | {target_language: "completed"},
                    "translation_status": "completed",
                    "flags": list(dict.fromkeys([*segment.flags, *result.quality_flags])),
                }
            )
        )
    payload = transcript.model_dump(mode="python")
    payload["segments"] = segments
    return Transcript.model_validate(payload)
