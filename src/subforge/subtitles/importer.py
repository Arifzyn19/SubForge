from __future__ import annotations

import re

from subforge.domain.errors import InputMediaError
from subforge.domain.transcript import Transcript, TranscriptMedia, TranscriptSegment

_TIMESTAMP = re.compile(
    r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[,.](\d{1,3})"
    r"\s*-->\s*"
    r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[,.](\d{1,3})"
)
_ASS_TIMESTAMP = re.compile(r"^(\d+):(\d{2}):(\d{2})\.(\d{2})$")


def parse_srt_transcript(
    content: str,
    *,
    duration_ms: int,
    source_path: str,
    source_language: str | None,
    model_name: str,
) -> Transcript:
    segments: list[TranscriptSegment] = []
    for block in re.split(r"\n\s*\n", content.lstrip("\ufeff").replace("\r\n", "\n")):
        lines = block.splitlines()
        timing_index = next(
            (index for index, line in enumerate(lines) if _TIMESTAMP.search(line)), None
        )
        if timing_index is None:
            continue
        match = _TIMESTAMP.search(lines[timing_index])
        assert match is not None
        start_ms = _timestamp_ms(match.group(1, 2, 3, 4))
        end_ms = _timestamp_ms(match.group(5, 6, 7, 8))
        text = "\n".join(lines[timing_index + 1 :]).strip()
        text = re.sub(r"<[^>]*>", "", text)
        text = re.sub(r"\{[^}]*\}", "", text).strip()
        if not text:
            continue
        if end_ms <= start_ms or (duration_ms > 0 and end_ms > duration_ms):
            raise InputMediaError("Embedded subtitle contains invalid or out-of-range timestamps")
        segments.append(
            TranscriptSegment(
                id=f"seg-{len(segments) + 1:06}",
                start_ms=start_ms,
                end_ms=end_ms,
                source_text=text,
            )
        )
    if not segments:
        raise InputMediaError("Embedded subtitle stream contains no readable SRT cues")
    return _build_transcript(
        segments,
        duration_ms=duration_ms,
        source_path=source_path,
        source_language=source_language,
        model_name=model_name,
    )


def parse_ass_transcript(
    content: str,
    *,
    duration_ms: int,
    source_path: str,
    source_language: str | None,
    model_name: str,
) -> Transcript:
    event_format: list[str] | None = None
    segments: list[TranscriptSegment] = []
    drawing = False
    in_events = False
    for line in content.lstrip("\ufeff").splitlines():
        if line.strip().casefold() == "[events]":
            in_events = True
            continue
        if line.startswith("["):
            in_events = False
            continue
        if in_events and line.startswith("Format:"):
            event_format = [part.strip().casefold() for part in line.partition(":")[2].split(",")]
            continue
        if not in_events or not line.startswith("Dialogue:") or event_format is None:
            continue
        drawing = False
        fields = line.partition(":")[2].lstrip().split(",", len(event_format) - 1)
        if len(fields) != len(event_format):
            continue
        event = dict(zip(event_format, fields, strict=True))
        start_ms = _ass_time(event.get("start", ""))
        end_ms = _ass_time(event.get("end", ""))
        raw_text = event.get("text", "")
        if start_ms is None or end_ms is None:
            continue
        if end_ms <= start_ms or (duration_ms > 0 and end_ms > duration_ms):
            raise InputMediaError("Embedded subtitle contains invalid or out-of-range timestamps")
        chunks: list[str] = []
        cursor = 0
        for override in re.finditer(r"\{([^}]*)\}", raw_text):
            if not drawing:
                chunks.append(raw_text[cursor : override.start()])
            drawing = _ass_drawing_state(override.group(1), drawing)
            cursor = override.end()
        if not drawing:
            chunks.append(raw_text[cursor:])
        text = (
            "".join(chunks)
            .replace(r"\N", "\n")
            .replace(r"\n", "\n")
            .replace(r"\h", " ")
        )
        text = re.sub(r"\\[A-Za-z]+(?:-?\d+(?:\.\d+)?)?", "", text).strip()
        text = "\n".join(part.strip() for part in text.splitlines()).strip()
        # Ignore vector leftovers, animated watermark fragments, and full-screen cards.
        if (
            len(text) < 3
            or len(text) > 180
            or end_ms - start_ms > 18_000
            or text.casefold() in {"shridhuu", "previously"}
        ):
            continue
        segments.append(
            TranscriptSegment(
                id=f"seg-{len(segments) + 1:06}",
                start_ms=start_ms,
                end_ms=end_ms,
                source_text=text,
            )
        )
    segments.sort(key=lambda segment: (segment.start_ms, segment.end_ms))
    segments = [
        segment.model_copy(update={"id": f"seg-{index:06}"})
        for index, segment in enumerate(segments, start=1)
    ]
    return _build_transcript(
        segments,
        duration_ms=duration_ms,
        source_path=source_path,
        source_language=source_language,
        model_name=model_name,
    )


def _ass_time(value: str) -> int | None:
    match = _ASS_TIMESTAMP.fullmatch(value.strip())
    if match is None:
        return None
    hours, minutes, seconds, centiseconds = map(int, match.groups())
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + centiseconds * 10


def _ass_drawing_state(override: str, drawing: bool) -> bool:
    for command in re.finditer(r"\\p(\d+)", override):
        drawing = int(command.group(1)) > 0
    return drawing


def _build_transcript(
    segments: list[TranscriptSegment],
    *,
    duration_ms: int,
    source_path: str,
    source_language: str | None,
    model_name: str,
) -> Transcript:
    if not segments:
        raise InputMediaError("Embedded subtitle stream contains no readable text cues")
    try:
        return Transcript(
            requested_language=source_language,
            source_language=source_language,
            media=TranscriptMedia(duration_ms=duration_ms, source_path=source_path),
            model_name=model_name,
            segments=segments,
        )
    except ValueError as error:
        raise InputMediaError(f"Embedded subtitle could not be imported: {error}") from error


def _timestamp_ms(parts: tuple[str | None, ...]) -> int:
    hours, minutes, seconds, milliseconds = parts
    fraction = (milliseconds or "0").ljust(3, "0")[:3]
    return (
        (int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)) * 1000
        + int(fraction)
    )
