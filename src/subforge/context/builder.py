from __future__ import annotations

from collections.abc import Mapping, Sequence

from subforge.domain.transcript import Transcript
from subforge.engines.translation.models import TranslationContext, TranslationUnit


class ContextBuilder:
    def __init__(
        self,
        *,
        context_before: int = 8,
        context_after: int = 4,
        glossary: Mapping[str, str] | None = None,
        profile: Mapping[str, str | bool] | None = None,
        scene_summary: str | None = None,
        max_context_chars: int = 12000,
        target_language: str = "id",
    ) -> None:
        self.context_before = context_before
        self.context_after = context_after
        self.glossary = dict(glossary or {})
        self.profile = dict(profile or {})
        self.scene_summary = scene_summary
        self.max_context_chars = max_context_chars
        self.target_language = target_language

    def build(self, transcript: Transcript) -> tuple[list[TranslationUnit], TranslationContext]:
        source_texts = [segment.source_text for segment in transcript.segments]
        units: list[TranslationUnit] = []
        for index, segment in enumerate(transcript.segments):
            start = max(0, index - self.context_before)
            end = min(len(source_texts), index + self.context_after + 1)
            before = source_texts[start:index]
            after = source_texts[index + 1 : end]
            matches = {
                source: target
                for source, target in self.glossary.items()
                if source and source.casefold() in segment.source_text.casefold()
            }
            units.append(
                TranslationUnit(
                    unit_id=f"u-{index + 1:06d}",
                    segment_ids=[segment.id],
                    start_ms=segment.start_ms,
                    end_ms=segment.end_ms,
                    source_text=segment.source_text,
                    context_before=before,
                    context_after=after,
                    glossary_matches=matches,
                )
            )
        context = TranslationContext(
            source_language=transcript.source_language,
            target_language=self.target_language,
            scene_summary=self.scene_summary,
            profile=self.profile,
            glossary=self.glossary,
            max_context_chars=self.max_context_chars,
        )
        return units, context


def build_batches(
    units: Sequence[TranslationUnit], max_batch_units: int
) -> list[list[TranslationUnit]]:
    if max_batch_units < 1:
        raise ValueError("max_batch_units must be >= 1")
    return [
        list(units[index : index + max_batch_units])
        for index in range(0, len(units), max_batch_units)
    ]
