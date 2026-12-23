from __future__ import annotations

import re
from dataclasses import dataclass

from subforge.config.schema import SubtitleConfig
from subforge.domain.transcript import Transcript, TranscriptSegment
from subforge.subtitles.models import SubtitleCue, SubtitleDocument


@dataclass(frozen=True)
class _Candidate:
    segment: TranscriptSegment
    text: str


def build_subtitles(
    transcript: Transcript,
    config: SubtitleConfig,
    *,
    format: str,
    language: str = "id",
    bilingual_order: str | None = None,
) -> SubtitleDocument:
    if format not in config.formats:
        raise ValueError(f"Subtitle format not enabled in config: {format}")
    bilingual_order = bilingual_order or config.bilingual_order
    if bilingual_order not in {"source-first", "translation-first"}:
        raise ValueError(f"Unsupported bilingual order: {bilingual_order}")
    candidates = _make_candidates(transcript.segments, config, bilingual_order)
    grouped = _group_candidates(candidates, config)
    cues = [
        _format_group(
            group, index, config, transcript.media.duration_ms, bilingual_order
        )
        for index, group in enumerate(grouped, start=1)
    ]
    return SubtitleDocument(format=format, language=language, cues=cues)


def _make_candidates(
    segments: list[TranscriptSegment], config: SubtitleConfig, bilingual_order: str
) -> list[_Candidate]:
    candidates: list[_Candidate] = []
    for segment in segments:
        target = (segment.translated_text or "").strip()
        source = segment.source_text.strip()
        if target:
            first, second = (
                (source, target)
                if bilingual_order == "source-first"
                else (target, source)
            )
            text = f"{first}\n{second}" if config.bilingual and source else target
        elif config.include_source_when_untranslated:
            text = source
        else:
            continue
        if text:
            candidates.append(_Candidate(segment=segment, text=text))
    return candidates


def _group_candidates(
    candidates: list[_Candidate], config: SubtitleConfig
) -> list[list[_Candidate]]:
    groups: list[list[_Candidate]] = []
    current: list[_Candidate] = []
    for candidate in candidates:
        if not current or _can_join(current, candidate, config):
            current.append(candidate)
        else:
            groups.append(current)
            current = [candidate]
    if current:
        groups.append(current)
    return groups


def _can_join(
    current: list[_Candidate], candidate: _Candidate, config: SubtitleConfig
) -> bool:
    first = current[0].segment
    previous = current[-1].segment
    duration = candidate.segment.end_ms - first.start_ms
    combined = " ".join(item.text for item in [*current, candidate])
    return (
        candidate.segment.start_ms <= previous.end_ms + 150
        and duration <= config.max_duration_ms
        and len(combined) <= config.max_chars_per_line * config.max_lines
        and _line_count(combined, config.max_chars_per_line) <= config.max_lines
    )


def _format_group(
    group: list[_Candidate],
    index: int,
    config: SubtitleConfig,
    media_duration_ms: int,
    bilingual_order: str,
) -> SubtitleCue:
    first = group[0].segment
    last = group[-1].segment
    start_ms = max(0, first.start_ms)
    end_ms = last.end_ms
    min_end = start_ms + config.min_duration_ms
    if end_ms < min_end:
        end_ms = max(end_ms, min(min_end, media_duration_ms)) if media_duration_ms else min_end
    if end_ms <= start_ms:
        end_ms = start_ms + 1

    source = " ".join(item.segment.source_text.strip() for item in group).strip()
    target = " ".join(
        (item.segment.translated_text or "").strip()
        for item in group
        if (item.segment.translated_text or "").strip()
    ).strip()
    if config.bilingual and target:
        raw_text = (
            f"{source}\n{target}"
            if bilingual_order == "source-first"
            else f"{target}\n{source}"
        )
    else:
        raw_text = " ".join(item.text.replace("\n", " ") for item in group)
    text = _wrap_text(raw_text, config.max_chars_per_line, config.max_lines)
    flags = list(dict.fromkeys(flag for item in group for flag in item.segment.flags))
    if any(not (item.segment.translated_text or "").strip() for item in group):
        flags.append("source-only")
    if end_ms - start_ms > config.max_duration_ms:
        flags.append("duration-overflow")
    if any(len(line) > config.max_chars_per_line for line in text.splitlines()):
        flags.append("line-overflow")
    if len(text.splitlines()) > config.max_lines:
        flags.append("line-count-overflow")
    return SubtitleCue(
        index=index,
        start_ms=start_ms,
        end_ms=end_ms,
        text=text,
        source_text=source or None,
        target_text=target or None,
        segment_ids=[item.segment.id for item in group],
        quality_flags=flags,
    )


def _line_count(text: str, width: int) -> int:
    return sum(max(1, (len(line) + width - 1) // width) for line in text.splitlines())


def _wrap_text(text: str, width: int, max_lines: int) -> str:
    output: list[str] = []
    for paragraph in text.splitlines():
        words = re.findall(r"\S+", paragraph)
        line = ""
        for word in words:
            if len(word) > width:
                if line:
                    output.append(line)
                    line = ""
                output.extend(word[i : i + width] for i in range(0, len(word), width))
                continue
            proposed = f"{line} {word}" if line else word
            if len(proposed) > width:
                output.append(line)
                line = word
            else:
                line = proposed
        if line:
            output.append(line)
    return "\n".join(output)
